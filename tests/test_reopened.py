"""Closing or suspending a reopened task must supersede the request to restart."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


RED = ("Build a red selector.", "Cancel the red selector.", "Restore the original red selector.")
SEARCH = ("开发搜索建议。", "取消搜索建议。", "恢复原来的搜索建议。")
CASES = (
    (RED, "Pause the red selector.", "Resume the red selector.",
     "The red selector is done.", "I built the red selector."),
    (SEARCH, "暂停搜索建议。", "继续搜索建议。", "搜索建议已完成。", "我把搜索建议做完了。"),
)


class ReopenedTasks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "store"
        self.ledger = Ledger(self.home)
        self.addCleanup(self.ledger.close)
        self.session = 0

    def replay(self, *turns):
        self.session += 1
        self.key = self.root, "codex", str(self.session)
        for msg in turns:
            self.ledger.record(*self.key, msg)
        return self.ledger.preview(*self.key).rows

    def packets(self):
        for source in ("resume", "compact"):
            for budget in (900, 3600):
                request = dict(cwd=str(self.root), session_id=self.key[-1], source=source)
                reply = handle("codex", "SessionStart", request, self.home, budget)
                text = reply["hookSpecificOutput"]["additionalContext"]
                self.assertLessEqual(len(text.encode()), budget)
                yield [json.loads(s) for s in text.splitlines() if s.startswith("{")]

    def test_completion_retires_restart_without_claiming_verified_success(self):
        for chain, _, _, plain, personal in CASES:
            for report in (plain, personal):
                with self.subTest(report=report):
                    rows = self.replay(*chain, report, "Never publish.")
                    self.assertEqual(rows[0]["closed_by_user"], 4)
                    self.assertEqual(rows[2]["replaced_by"], 4)
                    self.assertEqual(rows[3]["reported_done"], 1)
                    for entries in self.packets():
                        self.assertEqual([r["quote"] for r in entries], [report, "Never publish."])
                        self.assertEqual(entries[0]["user_reports_done_turn"], 1)
                    rows = self.replay(*chain, report, chain[1], "Undo that cancellation.")
                    self.assertEqual(rows[0]["state"], "retired")
                    self.assertEqual(rows[0]["closed_by_user"], 4)
                    self.assertNotIn("cancelled_by", rows[0])

    def test_repeated_pauses_use_the_latest_marker_and_resume_closes_it(self):
        for chain, pause, resume, report, _ in CASES:
            with self.subTest(chain=chain):
                rows = self.replay(*chain, pause, pause)
                self.assertEqual(rows[0]["paused_by"], 5)
                for entries in self.packets():
                    self.assertEqual([r["turn"] for r in entries], [1, 5])
                    self.assertEqual(entries[0]["paused_by_turn"], 5)
                rows = self.replay(*chain, pause, resume)
                self.assertNotIn("paused_by", rows[0])
                self.assertEqual([r["seq"] for r in rows if r["state"] == "active"], [1, 5])
                rows = self.replay(*chain, pause, resume, report)
                self.assertEqual(rows[0]["closed_by_user"], 6)
                self.assertEqual([r["seq"] for r in rows if r["state"] == "active"], [6])

    def test_cancelling_while_paused_does_not_leave_the_pause_in_later_cycles(self):
        for chain, pause, resume, _, report in CASES:
            for controls in ((pause,), (pause, resume)):
                with self.subTest(controls=controls):
                    rows = self.replay(*chain, *controls, chain[1])
                    self.assertEqual([r["body"] for r in rows if r["state"] == "active"], [chain[1]])
                    rows = self.replay(*chain, *controls, chain[1], chain[2], report)
                    self.assertEqual([r["body"] for r in rows if r["state"] == "active"], [report])
                    self.assertNotIn("paused_by", rows[0])

    def test_only_identified_controls_are_retired(self):
        for chain, pause, done, sibling, undo in (
            (RED, CASES[0][1], CASES[0][3], "add a map.", "Restore the original red selector and add a map."),
            (SEARCH, CASES[1][1], CASES[1][4], "编写词汇表。", "恢复原来的搜索建议，编写词汇表。"),
        ):
            for later in (pause, done):
                with self.subTest(later=later):
                    active = self.replay(*chain[:2], undo, later)
                    self.assertEqual([r["body"] for r in active if r["seq"] >= 3 and r["state"] == "active"],
                                     [sibling, later])
                    for entries in self.packets():
                        self.assertIn(sibling, [r["quote"] for r in entries])
                        self.assertNotIn(undo, [r["quote"] for r in entries])

    def test_earlier_compound_edit_still_owns_its_own_scope(self):
        for chain, pause, _, report, _ in CASES:
            edit = "Cancel the red selector and add a map." if chain == RED else "取消搜索建议，添加地图。"
            for later in (pause, report):
                with self.subTest(edit=edit, later=later):
                    rows = self.replay(chain[0], edit, chain[2], later)
                    self.assertEqual(rows[0]["restored_by"], 3)
                    self.assertEqual(rows[0]["paused_by" if later == pause else "closed_by_user"], 4)
                    self.assertEqual([r["body"] for r in rows if r["seq"] == 2 and r["state"] == "active"],
                                     ["add a map." if chain == RED else "添加地图。"])

    def test_qualifiers_namesakes_and_other_actions_never_close_or_pause(self):
        for later in (("The red selector is done?",), ("I wrote the red selector.",),
                      ("I built the blue selector.",), ("Pause the selector.",),
                      ("Pause the red selector if the test fails.",),
                      ("Add a red selector in the toolbar.", "Pause the red selector."),
                      ("Build a red selector with a border.", "The red selector is done."),
                      ("I built the red selector but it needs work.",)):
            with self.subTest(later=later):
                rows = self.replay(*RED, *later)
                self.assertEqual(rows[0]["state"], "active")
                self.assertNotIn("paused_by", rows[0])
                self.assertNotIn("reported_done", rows[-1])
                self.assertEqual(rows[2]["state"], "active")

    def test_a_report_before_restoration_is_not_a_later_completion(self):
        for chain, _, _, _, report in CASES:
            with self.subTest(chain=chain):
                rows = self.replay(*chain[:2], report, chain[2])
                self.assertNotIn("closed_by_user", rows[0])
                self.assertNotIn("reported_done", rows[2])

    def test_a_prior_report_does_not_compete_with_a_new_request(self):
        for chain, pause, resume, _, report in CASES:
            with self.subTest(chain=chain):
                rows = self.replay(*chain, report, *chain, pause, resume, report)
                self.assertEqual(rows[0]["closed_by_user"], 4)
                self.assertEqual(rows[4]["closed_by_user"], 10)
                self.assertEqual([r["reported_done"] for r in rows if r["state"] == "active"], [1, 5])

    def test_a_complete_two_part_report_keeps_its_exact_text(self):
        report = "I built the red selector. No need to redo it."
        rows = self.replay(*RED, report)
        self.assertEqual(rows[0]["closed_by_user"], 4)
        for entries in self.packets():
            self.assertEqual("".join(r["quote"] for r in entries), report)
            self.assertEqual(entries[0]["user_reports_done_turn"], 1)

    def test_successive_controls_after_a_compound_edit_preserve_its_other_task(self):
        for chain, pause, resume, report, _ in CASES:
            control = ("Cancel the red selector and add a map." if chain == RED else "取消搜索建议，添加地图。")
            for end in ((pause, resume, report), (chain[1], chain[2], report)):
                with self.subTest(end=end):
                    rows = self.replay(chain[0], control, chain[2], pause, *end)
                    self.assertEqual([r["body"] for r in rows if r["state"] == "active"],
                                     ["add a map." if chain == RED else "添加地图。", report])
