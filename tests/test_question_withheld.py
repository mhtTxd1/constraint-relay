"""A hidden answer may rule out an old match, but cannot support a new one."""
import json
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from constraint_relay import lookback, question
from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


AGENTS = ("codex", "claude", "gemini")
EN = ("The gallery badge color is violet.", "The gallery badge color is now cyan.",
      "The archive icon color is amber.", "The cabinet width is 34 centimeters.")
ZH = ("画廊徽章颜色是紫色。", "画廊徽章颜色现在是青色。", "档案图标颜色是橙色。", "储物柜宽度是34厘米。")
# Different wording avoids relying on recognition of an exact field revision.
REPHRASED = (EN[0], "The badge for the gallery is now cyan.", *EN[2:])
ASK = "What is the gallery badge color and what is its size?"
MIXED = "What was the gallery badge color and what was the archive icon color?"
OTHER = "What is the archive icon color and what is the cabinet width?"
VETO = "Do not quote turn 2."
RULE = "Never modify these sample folders " + ", ".join(f"tile-{i:02d}" for i in range(72)) + "."


class WithheldLookup(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name)
        self.db = Ledger(self.project / "store")
        self.addCleanup(self.db.close)
        self.number = 0

    def fire(self, event, **fields):
        project, agent, session = self.key
        payload = dict(cwd=str(project), session_id=session, **fields)
        result = handle(agent, event, payload, self.db.home, 900)
        return result.get("hookSpecificOutput", {}).get("additionalContext", "")

    def ask(self, prompt):
        return self.fire("BeforeAgent" if self.key[1] == "gemini" else "UserPromptSubmit", prompt=prompt)

    def prepare(self, facts, agent="codex", *, inline=False, assist="host", veto=VETO):
        self.number += 1
        self.key = self.project, agent, str(self.number)
        update(self.db, *self.key, "assist", value=assist)
        for body in (*facts, RULE):
            self.db.record(*self.key, body)
        if inline:
            self.db.record(*self.key, veto)
            self.assertFalse(self.fire("PreCompress", trigger="manual"))
        else:
            packet = self.db.pack(*self.key, 900, "compact", include_turn_only=False)
            self.assertEqual([s[0] for s in packet.coverage["spans"]], [len(facts) + 1])
            if veto:
                self.assertFalse(self.ask(veto))

    def test_hidden_revision_does_not_spend_the_followup(self):
        for agent in AGENTS:
            for facts, query, other in (
                (EN, ASK, OTHER), (REPHRASED, ASK, OTHER),
                (ZH, "画廊徽章的颜色和尺寸分别是什么？", "档案图标颜色和储物柜宽度分别是什么？"),
            ):
                with self.subTest(agent=agent, facts=facts):
                    self.prepare(facts, agent, veto="不要引用第2轮。" if facts == ZH else VETO)
                    self.assertFalse(self.ask(query))
                    self.assertFalse(self.ask(query))  # A prior question adds no evidence.
                    self.assertNotIn("last_assisted_question", self.db.status(*self.key))
                    extra = self.ask(other)
                    self.assertEqual([json.loads(line)["quote"] for line in extra.splitlines()[1:]],
                                     list(facts[2:]))
                    receipt = self.db.status(*self.key)["last_assisted_question"]
                    self.assertEqual(receipt["turns"], [3, 4])
                    self.assertEqual(receipt["bytes"], len(extra.encode()))
                    self.assertFalse(self.ask(other))

    def test_answer_and_veto_both_after_compaction_leave_other_facts_available(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.prepare((EN[0], *EN[2:]), agent, veto=None)
                self.assertFalse(self.ask(REPHRASED[1]))  # Turn 5, after the compacted rule.
                self.assertFalse(self.ask("Never quote turn 5."))
                self.assertFalse(self.ask("What did I say in turn #1?"))
                self.assertFalse(self.ask(ASK))
                self.assertNotIn("last_assisted_question", self.db.status(*self.key))
                self.assertIn(EN[2], self.ask(OTHER))
                self.assertEqual(self.db.status(*self.key)["last_assisted_question"]["turns"], [2, 3])

    def test_shared_property_is_not_a_substitute_for_the_hidden_subject(self):
        for alternative in (EN[2], "The archive badge color is amber."):
            with self.subTest(alternative=alternative):
                self.prepare((*EN[:2], alternative, EN[3]))
                reply = self.ask("What is the gallery badge color and what is the cabinet width?")
                self.assertIn(EN[3], reply)
                self.assertNotIn(alternative, reply)
                self.assertEqual(self.db.status(*self.key)["last_assisted_question"]["turns"], [4])

    def test_many_hidden_subjects_have_a_per_query_comparison_limit(self):
        # 999 hits before 1,000 unrelated hidden fields would cost nearly
        # a million comparisons. Count calls independently of machine speed.
        texts = [EN[3], *(f"The gallery badge color for panel{i} is violet." for i in range(999)),
                 *(f"The station{i} label is linen." for i in range(1000))]
        sources = [dict(id=n, seq=n, body=body) for n, body in enumerate(texts, 1)]
        rows = [dict(seq=s["seq"], source_id=s["id"], body=s["body"], category="goal",
                     state="filtered" if s["seq"] > 1000 else "active", withheld=s["seq"] > 1000)
                for s in sources]
        prefs = SimpleNamespace(votes={}, learned={})
        calls = 0

        def count(older, newer):
            nonlocal calls
            calls += 1
            if calls > question._MAX_WITHHELD_CHECKS:
                self.fail("Exceeded the per-query comparison limit")
            return lookback._same_detail(older, newer)

        with patch.object(question, "_same_detail", count):
            self.assertIsNone(question._select(ASK, sources, rows, len(sources), (), prefs, 512))
        # The same long history still permits a narrow, independent lookup.
        reply = question._select("What were the cabinet width and height?", sources, rows,
                                 len(sources), (), prefs, 512)
        self.assertEqual(reply[1], [1])

    def test_exhausted_weak_match_checks_do_not_charge_the_allowance(self):
        self.prepare(EN)
        # Two eligible answers, one excluded property shared with the query.
        with patch.object(question, "_MAX_WITHHELD_CHECKS", 1):
            self.assertFalse(self.ask(OTHER))
        self.assertNotIn("last_assisted_question", self.db.status(*self.key))
        self.assertIn(EN[2], self.ask(OTHER))
        self.assertEqual(self.db.status(*self.key)["last_assisted_question"]["turns"], [3, 4])

    def test_alternate_wording_does_not_revive_an_old_value(self):
        for old, new, query in (
            (EN[0], "The gallery badge colour is now cyan.", ASK),
            (EN[0], "I was wrong, the gallery badge hue is cyan.", ASK),
            (EN[0], "Now the gallery badge is cyan.", ASK),
            ("The old request timeout was 25.", "The new request timeout is 30.",
             "What were our request timeout and retry limit?"),
            ("Badge-color: violet.", "Badge-color: cyan.", "What were the badge-color and size?"),
            (ZH[0], "画廊徽章的颜色现在是青色。", "画廊徽章的颜色和尺寸分别是什么？"),
            (ZH[0], "画廊徽章配色是青色。", "画廊徽章的颜色和尺寸分别是什么？"),
            ("The screen title text should use bright violet in the header.",
             "The screen title text is now cyan.", "What are the screen title text and font size?"),
        ):
            with self.subTest(old=old):
                self.prepare((old, new))
                self.assertFalse(self.ask("What did I say in turn #1?"))
                self.assertFalse(self.ask(query))
                self.assertNotIn("last_assisted_question", self.db.status(*self.key))

    def test_lookup_by_old_value_cannot_skip_a_reworded_correction(self):
        self.prepare((*REPHRASED[:2], EN[3]))
        reply = self.ask("What was violet and what was the cabinet width?")
        self.assertIn(EN[3], reply)
        self.assertNotIn(EN[0], reply)
        self.assertEqual(self.db.status(*self.key)["last_assisted_question"]["turns"], [3])

    def test_ambiguous_name_is_not_enough_to_pick_a_different_older_badge(self):
        archive = "The archive badge color is violet."
        self.prepare((archive, EN[1], EN[3]))
        self.assertFalse(self.ask("What is the badge color and what is its size?"))
        self.assertIn(archive, self.ask("What is the archive badge color and what is its size?"))
        for subject, expected in (("badge color", False), ("archive badge color", True)):
            self.prepare((archive, EN[1], EN[3]), assist="off")
            reply = self.ask(f"What was the {subject} earlier?")
            self.assertEqual(bool(reply), expected)
            if expected:
                self.assertIn(archive, reply)

    def test_strict_turn_and_subject_cannot_bypass_a_newer_hidden_answer(self):
        for agent in AGENTS:
            for facts, ask in ((EN, "What was the gallery badge color we chose earlier?"),
                               (REPHRASED, "What was the gallery badge color we chose earlier?"),
                               (ZH, "画廊徽章颜色之前是什么？"),
                               (("timeout_ms = 15.", "timeout_ms = 24.", EN[2]), "What was timeout_ms earlier?")):
                with self.subTest(agent=agent, facts=facts):
                    self.prepare(facts, agent, assist="off")
                    self.assertFalse(self.ask("What did I say in turn #2?"))
                    self.assertFalse(self.ask("What did I say in turn #1?"))
                    self.assertFalse(self.ask(ask))
                    self.assertIn(facts[2], self.ask("What did I say in turn #3?"))

    def test_gemini_inline_is_silent_on_blocked_facts_and_can_answer_the_other_part(self):
        prompts = (ASK, "What did I say in turn #1?", "What did I say in turn #2?", MIXED)
        for facts, query in product((EN, REPHRASED), prompts):
            with self.subTest(facts=facts, query=query):
                self.prepare(facts, "gemini", inline=True)
                reply = self.ask(query)
                self.assertIn(VETO, reply)
                for fact in facts[:2]:
                    self.assertNotIn(fact, reply)
                status = self.db.status(*self.key)
                self.assertNotIn("requested_turn", json.loads(status["last_delivery"]["coverage"]))
                if query == MIXED:
                    self.assertIn(EN[2], reply)
                    receipt = status["last_assisted_question"]
                    self.assertEqual(receipt["turns"], [3])
                    self.assertEqual(receipt["bytes"], len(reply[reply.index("\n[Possible matches"):].encode()))
                else:
                    self.assertNotIn("last_assisted_question", status)
                    self.assertIn(EN[2], self.ask(OTHER))

    def test_a_visible_dependency_is_not_evidence_even_when_still_active(self):
        self.prepare(EN)
        sid = self.db.session(*self.key)
        sources, rows = self.db._history(sid, False, None)
        prefs = self.db.preferences(*self.key[:2], sid)
        self.assertTrue(any(r["seq"] == 1 and r["state"] == "filtered"
                            and r.get("withheld_dependency") for r in rows))
        self.assertTrue(any(r["seq"] == 2 and r.get("withheld") for r in rows))
        # Simulate a visible dependent independently of the reconciliation rules.
        linked = next(r for r in rows if r["seq"] == 3)
        self.assertEqual(linked["state"], "active")
        linked["withheld_dependency"] = True
        prompt = "What did I say in turn #3?"
        seq = sources[-1]["seq"] + 1
        through = len(EN) + 1
        history = [*sources, dict(seq=seq, body=prompt)]
        self.assertIsNone(lookback._match(3, prompt, seq, history, rows, prefs, through, ()))
        result = question._select(OTHER, sources, rows, through, (), prefs, 512)
        self.assertEqual(result[1], [4])

    def test_hidden_earlier_value_cannot_compete_with_a_later_public_answer(self):
        fresh = "The gallery badge color is green."
        self.prepare((EN[2], EN[0], fresh))
        self.assertIn(fresh, self.ask("What was the gallery badge color we chose earlier?"))

    def test_distinct_subjects_and_later_public_answers_survive(self):
        for facts, query, turn in (
            (("The badge color is violet.", "The icon color is amber."),
             "What were the badge color and icon color?", 1),
            (("The gallery badge size is 32 pixels.", EN[1]), ASK, 1),
            (("The blue badge color is violet.", "The violet badge color is blue."),
             "What were the blue badge color and violet badge color?", 1),
            (("Header: The color is blue.", "Footer: The color is orange."),
             "What were the header and footer colors?", 1),
            (("The quiet zone label is maple.", "The guest zone label is oak."),
             "What were the quiet zone label and guest zone label?", 1),
            (("桌面端徽章颜色是紫色。", "移动端徽章颜色是青色。"),
             "桌面端徽章的颜色和尺寸分别是什么？", 1),
            ((EN[0], EN[1], "The gallery badge color is now green."), ASK, 3),
        ):
            with self.subTest(facts=facts):
                self.prepare(facts)
                self.assertIn(facts[turn - 1], self.ask(f"What did I say in turn #{turn}?"))
                extra = self.ask(query)
                self.assertIn(facts[turn - 1], extra)
                self.assertNotIn(facts[1], extra)
                self.assertEqual(self.db.status(*self.key)["last_assisted_question"]["turns"], [turn])
