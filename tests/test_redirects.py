"""Regression tests for reversible edits. All quotes are synthetic user messages."""
import json
from pathlib import Path
import tempfile
import unittest

from constraint_relay.engine import Ledger


class CourseChanges(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name)
        self.ledger = Ledger(self.project / "local")
        self.addCleanup(self.ledger.close)
        self.session = 0

    def view(self, *turns, budget=3600):
        self.session += 1
        self.key = self.project, "codex", str(self.session)
        for text in turns:
            self.ledger.record(*self.key, text)
        return self.ledger.preview(*self.key, budget)

    def test_negative_evidence_wins_over_overlapping_names(self):
        for first, later in (
            ("Build a customer export.", "Cancel the admin export entirely. Start the newsletter."),
            ("Add the orange selector to the toolbar.", "Drop the blue selector from the spec."),
            ("Add search to the header.", "Drop search from the footer completely."),
            ("添加页眉的导入链接。", "页脚的导入链接这个需求砍掉。"),
            ("给桌面端加导出选项。", "移动端加导出选项这个需求整个砍掉。"),
            ("给表单加绿色按钮。", "红色按钮整个撤掉。"),
            ("Build the sidebar and a footer.", "Drop the sidebar completely."),
            ("Build the sidebar. Add a footer.", "Drop the sidebar completely."),
            ("Build the sidebar.", "Cancel the sidebar altogether unless the trial passes."),
            ("Build the sidebar.", "Do not cancel the sidebar."),
            ("Build the sidebar.", "Cancel the sidebar. Add it back if approved."),
            ("Build the sidebar.", "Drop the sidebar from the spec, but keep the sections."),
            ("Build the sidebar.", "Cancel the sidebar, except on the settings screen."),
            ("开发侧边栏。", "如果可以就把侧边栏整个撤掉。"),
            ("开发侧边栏。", "他说侧边栏整个撤掉。"),
            ("开发侧边栏。", "侧边栏整个撤掉，但保留按钮。"),
            ("开发侧边栏。", "侧边栏整个撤掉，只在首页显示。"),
            ("做个搜索工具。", "取消搜索工具这个需求，不包含离线版。"),
            ("加上脱敏功能。", "脱敏功能整个撤掉。"),
            ("Always keep the charts private.", "Drop the charts completely."),
        ):
            with self.subTest(first=first, later=later):
                view = self.view(first, later)
                self.assertTrue(all(r["included"] for r in view.rows if r["seq"] == 1))

    def test_never_cancel_two_independent_tasks_with_one_edit(self):
        for pair, command in (
            (("Build the picker in the editor.", "Add the picker to the library."),
             "Ditch the picker altogether and put a list there."),
            (("给工具条加收藏按钮。", "给页头加收藏按钮。"), "收藏按钮这个需求砍掉吧。")
        ):
            with self.subTest(command=command):
                view = self.view(*pair, command)
                self.assertTrue(all(r["included"] for r in view.rows))

    def test_restore_requires_a_matching_reversible_change(self):
        old = "Build a red selector."
        stop = "Cancel the red selector."
        for instruction in ("Restore the original blue selector.", "Don't undo that cancellation.",
                            "Restore the original red selector if we can.", "Continue."):
            with self.subTest(instruction=instruction):
                v = self.view(old, stop, instruction)
                self.assertFalse(v.rows[0]["included"])
                self.assertTrue(v.rows[1]["included"])
        for instruction in ("Restore the original red selector.", "Undo that cancellation."):
            v = self.view(old, stop, instruction)
            self.assertTrue(v.rows[0]["included"])
            self.assertEqual(v.rows[0]["restored_by"], 3)
            self.assertEqual(v.rows[1]["reversed_by"], 3)

    def test_a_policy_can_be_restored_by_condition_and_replaced_value(self):
        for first, change, undo in (
            ("登录时先显示最近打开的目录。", "登录时那套旧流程不要了，直接开欢迎页。", "撤回开欢迎页的改动，登录时还是恢复第一版流程。"),
            ("Use the recent workspace for the welcome screen.", "Replace the welcome screen with a gallery.",
             "Undo the gallery change. Restore the original welcome screen."),
        ):
            with self.subTest(undo=undo):
                interim = self.view(first, change)
                self.assertFalse(interim.rows[0]["included"])
                final = self.view(first, change, undo)
                self.assertEqual(final.rows[0].get("restored_by"), 3)
                self.assertFalse(final.rows[1]["included"])

    def test_undo_must_not_restore_a_stopped_operation(self):
        view = self.view("Deploy to production.", "Cancel deployment.", "Undo that cancellation.")
        self.assertFalse(view.rows[0]["included"])
        self.assertTrue(view.rows[1]["included"])

    def test_historical_cancellation_stays_recallable_after_reinstatement(self):
        goal, drop, restore = "开发搜索建议。", "取消搜索建议。", "恢复原来的搜索建议。"
        before = self.view(goal, "全程不要上传搜索内容。", drop)
        self.assertEqual(before.rows[0]["cancelled_by"], 3)
        self.assertNotIn(goal, before.pack.text)
        self.ledger.record(*self.key, restore)
        view = self.ledger.preview(*self.key)
        self.assertEqual(view.rows[0]["prior_cancellation"], 3)
        self.assertIn(goal, view.pack.text)
        self.assertNotIn(drop, view.pack.text)
        self.assertEqual(self.ledger.recall(*self.key, turn=3)["sources"][0]["body"], drop)

    def test_where_space_is_tight_only_restore_with_the_original(self):
        messages = ["Build the calendar overlay.", "Cancel the calendar overlay.",
                    "Restore the original calendar overlay.", "Never publish." + "x" * 645]
        seen = set()
        self.view(*messages)
        for budget in range(900, 1240, 20):
            rows = self.ledger.preview(*self.key, budget).rows
            self.assertEqual(rows[0]["included"], rows[2]["included"])
            self.assertFalse(rows[1]["included"])
            self.assertTrue(rows[3]["included"])
            seen.add(rows[0]["included"])
        self.assertEqual(seen, {True, False})

    def test_numeric_run_preserves_exception_and_explicit_requests(self):
        progress = [f"Batch {n} took {100+n*5} ms." for n in range(1, 34)]
        progress[9] = "Batch 10 failed after 150 ms."
        progress[18] = "For batch 19, please output 4 totals."
        view = self.view("Find where the delay starts.", *progress, "Never push.", budget=900)
        entries = [json.loads(s) for s in view.pack.text.splitlines() if s.startswith("{")]
        self.assertTrue({1, 11, 20, 35} <= {e["turn"] for e in entries})
        self.assertLessEqual(len(entries), 6)
        self.assertTrue(all(r["state"] == "active" for r in view.rows))
        self.assertEqual(self.ledger.preview(*self.key, 32768).pack.coverage["selected"], 35)
