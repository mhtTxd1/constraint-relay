"""The first direct question after a Gemini compaction uses the existing budget."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import lookback
from constraint_relay.adaptive import update
from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


FACT = "The cache ceiling is 147 MB."
ASK = "What was the cache ceiling we agreed on earlier?"
ARCHIVE = "Never edit the archived experiment folder sample_{} from the previous sprint."


class InlineLookback(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.ledger = Ledger(self.project / "store")
        self.addCleanup(self.ledger.close)
        self.index = 0

    def fire(self, event, identifier, **fields):
        payload = dict(cwd=str(self.project), session_id=self.key[2], event_id=identifier, **fields)
        out = handle("gemini", event, payload, self.ledger.home, 900)
        return out.get("hookSpecificOutput", {}).get("additionalContext", "")

    def start(self, fact=FACT, *later):
        self.index += 1
        self.key = self.project, "gemini", str(self.index)
        for text in (fact, *(ARCHIVE.format(i) for i in range(12)), *later):
            self.ledger.record(*self.key, text)
        preview = self.ledger.preview(*self.key, 900)
        baseline = [r["body"] for r in preview.rows if r["included"]]
        self.assertNotIn(fact, baseline)
        self.assertFalse(self.fire("PreCompress", "compression", trigger="manual"))
        return baseline

    def check(self, prompt, expected=None):
        text = self.fire("BeforeAgent", "event", prompt=prompt)
        self.assertTrue(text)
        quotes = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
        status = self.ledger.status(*self.key)
        coverage = json.loads(status["last_delivery"]["coverage"])
        self.assertEqual(coverage.get("requested_turn"), expected)
        self.assertEqual([r["turn"] for r in quotes], [r[0] for r in coverage["spans"]])
        self.assertEqual(status["last_delivery"]["bytes"], len(text.encode()))
        self.assertLessEqual(len(text.encode()), coverage["budget"])
        self.assertEqual(coverage["compacted_through"], status["sources"] - 1)
        self.assertNotIn(prompt, text)
        self.assertFalse(status.get("last_assisted_question"))
        self.assertFalse(self.fire("BeforeAgent", "event", prompt=prompt))
        self.assertFalse(self.fire("BeforeAgent", "continue", prompt="Continue."))
        return [r["quote"] for r in quotes]

    def test_first_question_fits_without_removing_a_single_guard_or_extra_request(self):
        for quote, ask in ((FACT, ASK), ("缓存上限是 147 MB。", "之前定的缓存上限是多少？"),
                           (FACT, "What did I say in turn #1?")):
            with self.subTest(ask=ask):
                base = self.start(quote)
                self.assertEqual(self.check(ask, 1), [quote, *base])
                # A later direct lookup sees the fact as already handed off.
                self.assertFalse(self.fire("BeforeAgent", "another", prompt="What did I say in turn #1?"))
        self.assertEqual(self.ledger.db.execute("SELECT count(*) FROM deliveries").fetchone()[0], 3)
        self.assertEqual(self.ledger.db.execute("SELECT count(*) FROM memory_votes").fetchone()[0], 0)

    def test_ordinary_prompt_does_not_search_history(self):
        base = self.start()
        with patch.object(lookback, "inline_turn", side_effect=AssertionError("irrelevant lookup")):
            self.assertEqual(self.check("Draft the glossary for our guide."), base)

    def test_read_only_history_identifies_the_extra_turn_without_copying_its_text(self):
        self.start()
        self.check(ASK, 1)
        view = Workspace(self.project, self.ledger.home, "gemini", 900)
        record, = view.snapshot(self.key[2])["history"]
        self.assertEqual(record["requestedTurn"], 1)
        self.assertNotIn(FACT, str(record))
        self.assertNotIn(ASK, str(record))

    def test_no_override_on_ambiguity_permissions_corrections_or_insufficient_space(self):
        for fact, ask, later in (
            (FACT, ASK, ["The cache ceiling is 80 MB."]),
            (FACT, ASK, ["Correction, use the new value instead."]),
            ("The user avatar border is red.", "What border size was chosen for the avatar earlier?", []),
            ("I approve the deployment.", "What did I say in turn #1?", []),
            ("The exact conference room label is " + "North" * 34 + ".", "What did I say in turn #1?", []),
        ):
            with self.subTest(fact=fact, later=later):
                base = self.start(fact, *later)
                self.assertEqual(self.check(ask), base)

    def test_classic_and_local_limits_are_respected(self):
        update(self.ledger, self.project, "gemini", None, "mode", value="classic")
        base = self.start()
        self.assertEqual(self.check(ASK), base)
        update(self.ledger, self.project, "gemini", None, "mode", value="adaptive")
        base = self.start()
        with patch("constraint_relay.mcp._MAX_SOURCES", 8):
            self.assertEqual(self.check(ASK), base)

    def test_explicit_lookup_respects_a_negative_rating(self):
        base = self.start("随记｜茶杯还温着。")
        update(self.ledger, *self.key, "rate", turn=1, value="less")
        self.assertEqual(self.check("我第 1 轮说了什么？"), base)

    def test_host_check_does_not_charge_twice_for_the_same_turn(self):
        update(self.ledger, self.project, "gemini", None, "assist", value="host")
        self.start()
        quotes = self.check(ASK, 1)
        self.assertEqual(quotes.count(FACT), 1)
        report = self.ledger.status(*self.key)
        detail = json.loads(report["last_delivery"]["coverage"])["assist"]
        self.assertNotIn(1, detail["turns"])
        self.assertLessEqual(report["last_delivery"]["bytes"], 900 + detail["added_bytes"])

    def test_turn_after_the_compression_boundary_cannot_win(self):
        base = self.start("The maple tree is next to the station.")
        self.ledger.record(*self.key, FACT)
        text = self.fire("BeforeAgent", "late", prompt=ASK)
        coverage = json.loads(self.ledger.status(*self.key)["last_delivery"]["coverage"])
        self.assertEqual(coverage["compacted_through"], 13)
        self.assertNotIn("requested_turn", coverage)
        self.assertNotIn(FACT, text)
        self.assertTrue(all(quote in text for quote in base))

    def test_preference_change_during_lookup_discards_the_unpublished_selection(self):
        base = self.start()
        original = lookback.inline_turn

        def disable(*args):
            answer = original(*args)
            self.assertEqual(answer, 1)
            update(self.ledger, self.project, "gemini", None, "mode", value="classic")
            return answer

        with patch.object(lookback, "inline_turn", disable):
            self.assertEqual(self.check(ASK), base)
