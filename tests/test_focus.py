"""Only change low-signal ties in a crowded, adaptive handoff."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger


CHAT = [
    "I caught up with the group in the garden.",
    "I skimmed a magazine by the lake this morning.",
    "I just finished my breakfast in the lobby.",
    "I was looking at a bird outside while waiting.",
    "I moved the car into the garage before lunch.",
    "The paper copy arrived in a blue envelope.",
    "I saw a new cafe beside the park on my way here.",
    "I stopped by the bakery for a loaf.",
    "I walked along the waterfront after dinner.",
    "I just took a break to watch the rain.",
    "I reread a book on the couch this afternoon.",
    "I was looking for the kettle by the sink.",
    "I got back from a long walk by the river.",
    "I left my coffee cup on the desk.",
]


class FocusTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.db = Ledger(self.project / "state")
        self.addCleanup(self.db.close)
        self.n = 0

    def record(self, target, *, first="Write the setup guide.", tail=()):
        self.n += 1
        key = self.project, "codex", f"s{self.n}"
        # Keep all writes local. There is no preexisting usage profile.
        messages = [first, "Never change the original package.", CHAT[0], target, *CHAT[1:], *tail]
        for message in messages:
            self.db.record(*key, message)
        return key

    def view(self, key, budget=900):
        view = self.db.preview(*key, budget)
        self.assertLessEqual(view.pack.byte_count, budget)
        self.assertEqual(view.pack.byte_count, len(view.pack.text.encode()))
        marked = {r["seq"] for r in view.rows if r.get("memory_focus")}
        self.assertEqual(len(marked), view.pack.coverage["memory"].get("prioritized", 0))
        self.assertTrue(all(r["included"] for r in view.rows if r.get("memory_focus")))
        return view, marked

    def test_qualifiers_fit_without_changing_text_or_sending_an_extra_prompt(self):
        for quote in ("Here a star means a completed step.", "page_size=40", "timeout_ms=500",
                      "The phone has 30 MB remaining.", "原始文件只读，所有空行原样照旧。"):
            with self.subTest(quote=quote):
                key = self.record(quote, first="Write the setup guide for the project.")
                before = self.db.db.total_changes
                view, marked = self.view(key)
                self.assertEqual(marked, {4})
                self.assertNotIn("assist", view.pack.coverage)
                sent = [json.loads(line)["quote"] for line in view.pack.text.splitlines() if line.startswith("{")]
                self.assertIn("Never change the original package.", sent)
                self.assertEqual("".join(r["body"] for r in view.rows if r["seq"] == 4 and r["included"]), quote)
                self.assertNotIn("memory_focus", view.pack.text)
                ample, marked = self.view(key, 3600)
                self.assertFalse(marked)
                self.assertEqual(self.db.db.total_changes, before)
                update(self.db, *key, "mode", value="classic")
                classic, marked = self.view(key)
                self.assertFalse(marked)
                self.assertNotIn(4, {r["seq"] for r in classic.rows if r["included"]})
                self.assertEqual(self.view(key, 3600)[0].pack.text, ample.pack.text)
                update(self.db, *key, "mode", value="adaptive")

    def test_undeclared_or_sensitive_values_and_measurements_are_not_prioritized(self):
        for quote in ("allow_publish=1", "DEPLOY_APPROVED=1", "flag=1", "The default was 15s.",
                      "Timeout 75s is obsolete.", "The default timeout is 2s or 5s.",
                      "超时默认五秒，最长 10 秒，可以发版了。", "本地预览延迟显示 379 毫秒。",
                      "The latest reading shows 40 MB available.",
                      "For this turn only, a star means start here.",
                      "A star means done.\n> This part is pasted."):
            with self.subTest(quote=quote):
                self.assertFalse(self.view(self.record(quote))[1])

    def test_newer_values_or_uncertainty_veto_the_old_setting(self):
        for later in ("timeout_ms=700", "The timeout is two seconds.", "Ignore the timeout.",
                      "I haven't decided on the timeout yet."):
            with self.subTest(later=later):
                self.assertNotIn(4, self.view(self.record("timeout_ms=500", tail=[later]))[1])

    def test_a_setting_that_fits_normally_needs_no_special_handling(self):
        view, marked = self.view(self.record("page_size=40"))
        self.assertFalse(marked)
        self.assertIn("page_size=40", view.pack.text)

    def test_never_trade_away_an_explicit_vote_or_data_collection(self):
        target = "timeout_ms=500"
        self.assertFalse(self.view(self.record(target, first="Collect every message for the dataset."))[1])
        key = self.record(target)
        update(self.db, *key, "rate", turn=10, value="more")
        view, _ = self.view(key)
        self.assertIn(10, {r["seq"] for r in view.rows if r["included"]})

    def test_do_not_fill_around_a_missing_guard(self):
        key = self.record("timeout_ms=500", tail=["Never rewrite these sections: " + "detail, " * 120])
        view, marked = self.view(key)
        self.assertFalse(marked)
        self.assertGreater(view.pack.coverage["omitted_required"], 0)

    def observations(self, definition, *tail, first="Work on the recording screen."):
        self.n += 1
        key = self.project, "codex", f"measure-{self.n}"
        samples = [f"Trial {i} took {300 + i * 3} milliseconds." for i in range(1, 26)]
        for text in (first, "Always keep the recordings on this device.", *samples[:7],
                     definition, *samples[7:], *tail):
            self.db.record(*key, text)
        return key

    def test_numbered_definition_in_a_run_of_measurements_uses_only_spare_space(self):
        for quote in ("The counter value 0 means no clips have been chosen.", "计数为 0 表示没有选中任何条目。"):
            with self.subTest(quote=quote):
                key = self.observations(quote)
                standard, focused = self.view(key)
                self.assertIn(10, focused)
                self.assertIn(quote, standard.pack.text)
                self.assertIn("Always keep", standard.pack.text)
                self.assertNotIn("memory_focus", standard.pack.text)
                update(self.db, *key, "mode", value="classic")
                classic, focused = self.view(key)
                self.assertFalse(focused)
                self.assertNotIn(quote, classic.pack.text)
                self.assertLessEqual({r["seq"] for r in classic.rows if r["included"]},
                                     {r["seq"] for r in standard.rows if r["included"]})
                update(self.db, *key, "mode", value="adaptive")
                update(self.db, *key, "assist", value="host")
                reviewed = self.db.pack(*key, 900, "compact", include_turn_only=False)
                self.assertIn(quote, reviewed.text)
                self.assertLessEqual(reviewed.byte_count, 900 + reviewed.coverage["assist"]["added_bytes"])
                update(self.db, *key, "assist", value="off")

    def test_do_not_refill_a_measurement_disguised_as_a_rule(self):
        definition = "The counter value 0 means no clips have been chosen."
        for key in (
            self.observations("The counter value 0 means we can publish."),
            self.observations("The counter value 0 means no clips, maybe."),
            self.observations("The counter reads 0 when none are playing."),
            self.observations(definition, first="Collect every reading for the dataset."),
            self.observations(definition, "Actually, the counter value 0 means all clips."),
            self.observations(definition, "Never change the recordings. " + "Protected section " * 70),
        ):
            with self.subTest(key=key[-1]):
                self.assertNotIn(10, self.view(key)[1])
