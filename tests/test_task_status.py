"""Whole-turn lifecycle changes, with independent goals and immutable evidence."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.engine import Ledger
from constraint_relay.holds import HoldState, hold_transition
from constraint_relay.progress import completion_target


class TaskStatus(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Ledger(self.root / "data")
        self.addCleanup(self.db.close)
        self.session = 0

    def replay(self, *messages):
        self.session += 1
        self.key = self.root, "codex", str(self.session)
        for message in messages:
            self.db.record(*self.key, message)
        return self.db.preview(*self.key)

    def test_partial_status_and_protected_subject_cannot_bypass_whole_turn_check(self):
        for request, report in (
            ("开发导出链接。", "导出链接已完成，但需要重做。"),
            ("开发导出链接。", "导出链接已完成。现在要重做。"),
            ("开发导出链接。", "导出链接已完成，接下来还要重做。"),
            ("实现安全限制。", "安全限制已完成。"),
            ("实现安全限制。", "安全限制已完成，回到指南。"),
            ("整理文档。", "原任务已完成，但需要重做。"),
            ("整理文档。", "文档已经处理，除非有问题。"),
        ):
            with self.subTest(report=report):
                view = self.replay(request, report)
                self.assertTrue(view.rows[0]["included"])
                self.assertNotIn("closed_by_user", view.rows[0])
                self.assertNotIn("user_reports_done_turn", view.pack.text)

    def test_positive_deliverable_followed_by_new_task(self):
        for report in ("首页已完成，接下来整理错误日志。", "首页已经结束。"):
            view = self.replay("优化首页。", report)
            self.assertEqual(view.rows[0].get("closed_by_user"), 2)
            self.assertEqual(view.rows[-1].get("reported_done"), 1)

    def test_change_one_object_in_one_location(self):
        for messages in (
            ("Add an export link to the footer.", "Add an export link to the header.",
             "Add an import link to the footer.", "Never push.",
             "I've finished the export link in the footer.",
             "Drop the request for an import link on the footer."),
            ("给页脚加一个导出链接。", "给页眉加一个导出链接。", "在页脚添加一个导入链接。", "禁止推送。",
             "页脚的导出链接我已经做完了。", "取消页脚导入链接这个需求。"),
        ):
            with self.subTest(done=messages[4]):
                view = self.replay(*messages, "Continue.")
                self.assertEqual([r.get("replaced_by") for r in view.rows[:4]], [5, None, 6, None])
                self.assertEqual(view.rows[0]["closed_by_user"], 5)
                self.assertEqual(view.rows[4]["reported_done"], 1)
                self.assertNotIn("reported_done", view.rows[5])
                entries = [json.loads(s) for s in view.pack.text.splitlines() if s.startswith("{")]
                self.assertEqual([r["turn"] for r in entries], [2, 4, 5, 6])
                self.assertEqual(entries[2]["user_reports_done_turn"], 1)
                self.assertEqual(self.db.recall(*self.key, turn=3)["sources"][0]["body"], messages[2])

    def test_pause_and_resume_need_the_same_scope(self):
        for a, b, pause, other, resume in (
            ("Add an archive button to the activity panel.", "Add an archive button to the toolbar.",
             "Pause work on the archive button in the activity panel.",
             "Resume the archive button for the toolbar.", "Resume adding the archive button to the activity panel."),
            ("实现批量移动标签。", "实现批量移动文件。", "暂停批量移动标签的工作。",
             "恢复批量移动文件的工作。", "恢复批量移动标签的工作。"),
        ):
            with self.subTest(pause=pause):
                messages = (a, b, pause, other, "继续。", "Keep going.")
                view = self.replay(*messages)
                self.assertEqual(view.rows[0].get("paused_by"), 3)
                self.assertNotIn("paused_by", view.rows[1])
                view = self.replay(*messages, resume)
                self.assertEqual(view.rows[2].get("replaced_by"), 7)
                self.assertTrue(all("paused_by" not in r and r["included"] for r in view.rows[:2]))

    def test_option_name_must_be_unique_across_locations(self):
        first = "给消息列表加一个按来源分组的选项。"
        second = "给联系人列表加一个按来源分组的选项。"
        for edit in ("我已经完成了按来源分组的选项。", "取消按来源分组的需求。"):
            with self.subTest(edit=edit):
                self.assertEqual(self.replay(first, edit).rows[0].get("replaced_by"), 2)
                rows = self.replay(first, second, edit).rows
                self.assertTrue(all(r["included"] for r in rows))
        rows = self.replay(first, "取消按来源的需求。", "取消分组的需求。").rows
        self.assertTrue(rows[0]["included"])
        rows = self.replay("给工具栏加一个新的功能。", "取消新的需求。", "取消新的功能的需求。").rows
        self.assertTrue(rows[0]["included"])

    def test_duplicate_including_paused_copy_blocks_resolution(self):
        goal = "Add an export link to the footer."
        view = self.replay(goal, "Pause the export link in the footer.", "Add the export link for the footer.",
                           "Resume the export link on the footer.", "Cancel the export link in the footer.",
                           "I've finished the export link in the footer.")
        self.assertTrue(all(r["included"] for r in view.rows))
        self.assertEqual(view.rows[0].get("paused_by"), 2)
        self.assertNotIn("reported_done", view.rows[-1])

    def test_compound_duplicate_is_a_competitor_but_never_a_target(self):
        single = "Add a preview tab to the sidebar."
        mixed = "Add a preview tab to the sidebar. Keep the keyboard shortcuts."
        for first, second in ((single, mixed), (mixed, single)):
            rows = self.replay(first, second, "Pause the preview tab in the sidebar.",
                               "Cancel the preview tab on the sidebar.",
                               "I've finished the preview tab for the sidebar.").rows
            self.assertTrue(all(r["included"] and "paused_by" not in r for r in rows))

    def test_retirement_invalidates_old_names(self):
        goal = "Add a print button to the toolbar."
        view = self.replay(goal, "I've completed the print button on the toolbar.", goal,
                           "Pause the print button in the toolbar.",
                           "I withdraw my request to add the print button to the toolbar.",
                           "Resume the print button in the toolbar.")
        self.assertEqual([r.get("replaced_by") for r in view.rows], [2, None, 5, 5, None, None])
        self.assertIn(view.rows[4]["body"], view.pack.text)

    def test_authority_does_not_return_on_resume(self):
        for action, sibling, withdrawal, restart in (
            ("Push the release branch to the mirror.", "Push the feature branch to the mirror.",
             "I withdraw permission to push the release branch.", "Resume pushing the release branch."),
            ("Upload the debug archive to staging.", "Upload the debug archive to production.",
             "I revoke your permission to upload the debug archive to staging.", "Resume uploading."),
            ("把演示包上传到共享目录。", "把演示包上传到临时目录。",
             "撤回刚才上传演示包到共享目录的授权。", "继续上传。"),
            ("推送文档分支到远端。", "推送修复分支到远端。",
             "我收回之前推送文档分支的许可。", "恢复推送。"),
        ):
            with self.subTest(withdrawal=withdrawal):
                view = self.replay(action, sibling, "Never commit.", withdrawal, "Okay.", "继续。", restart)
                self.assertEqual(view.rows[0].get("replaced_by"), 4)
                self.assertNotIn("paused_by", view.rows[0])
                self.assertNotIn(action, view.pack.text)
                self.assertTrue(all(r["included"] for r in view.rows[1:4]))
                self.assertEqual(view.rows[3]["category"], "rule")
                self.assertEqual(self.db.restore_for_turn(*self.key, 3600, "resume").text, view.pack.text)

    def test_no_guessing_the_destination(self):
        a, b = "Push the docs branch to staging.", "Push the docs branch to production."
        revoke = "I withdraw permission to push the docs branch."
        rows = self.replay(a, b, revoke, "I withdraw permission to push the docs branch to staging.", revoke).rows
        self.assertEqual([r.get("replaced_by") for r in rows[:2]], [4, 5])

    def test_named_permission_preserves_case_and_the_entire_identifier(self):
        rows = self.replay("Push refs/heads/Docs to origin.", "Push refs/heads/docs to origin.",
                           "I’m withdrawing permission to push refs/heads/DOCS.",
                           "You no longer have permission to push refs/heads/Docs.").rows
        self.assertEqual(rows[0].get("replaced_by"), 4)
        self.assertTrue(rows[1]["included"])

    def test_quoted_negated_conditional_and_partial_edits(self):
        for goal, edits in (
            ("Add an export link to the footer.", (
                '"Cancel the export link in the footer."', "Do not cancel the export link in the footer.",
                "Cancel the export link in the footer if the tests fail.", "Cancel the link for the footer.",
                "Cancel the export link in the footer, check if the tests pass.",
                "Pause the export link.", "I've finished the export link in the site footer.",
                "I haven't finished the export link in the footer.", "The export link in the footer is done?",
                "I've finished the export link in the footer. Wait for approval.")),
            ("给工具栏加收藏按钮。", ("例如，取消工具栏收藏按钮的需求。", "“暂停工具栏收藏按钮的工作。”",
                           "不要取消工具栏收藏按钮的需求。", "工具栏收藏按钮我还没做完。", "取消工具栏收藏的需求。")),
            ("Push the release branch to the mirror.", (
                "I did not withdraw permission to push the release branch.",
                "I withdraw permission to push the release branch if the build fails.",
                "I withdraw permission to push the release branch to another mirror.",
                "I withdraw permission to push the release.", "Should I withdraw permission to push?")),
            ("把演示包上传到共享目录。", ("撤回上传演示包到别的目录的授权。", "我没有撤回上传演示包的授权。",
                           "如果失败，撤回上传演示包的授权。", "撤回上传演示包的授权吗？")),
        ):
            with self.subTest(goal=goal):
                rows = self.replay(goal, *edits).rows
                self.assertTrue(rows[0]["included"])
                self.assertNotIn("paused_by", rows[0])

    def test_protected_or_compound_requests_stay_intact(self):
        for request, edit in (
            ("Add a security check to the editor.", "Cancel the security check in the editor."),
            ("Add a rate limit to the login form.", "Cancel the rate limit on the login form."),
            ("Add an approval gate to the editor.", "I've finished the approval gate for the editor."),
            ("Design the install guide.", "Cancel writing the install guide."),
            ("Add a button and a link to the editor.", "Cancel the button and a link in the editor."),
            ("Add a link to the editor. Keep the menu.", "I've finished the link in the editor."),
            ("Write a guide to the editor.", "I've finished the guide in the editor."),
            ("If approved, add a link to the editor.", "Cancel the link in the editor."),
            ("添加权限检查。", "取消权限检查的需求。"), ("给界面加安全提示。", "界面的安全提示我已经做完了。"),
            ("给表单加脱敏功能。", "取消表单脱敏功能这个需求。"),
            ("检查通过后上传演示包。", "撤回上传演示包的授权。"),
            ("Push the release branch after review.", "I withdraw permission to push."),
            ("Push notifications.", "I withdraw permission to push."),
            ("Upload progress stalled.", "I withdraw permission to upload."),
            ("Prepare upload instructions.", "I withdraw permission to upload."),
        ):
            with self.subTest(request=request):
                rows = self.replay(request, edit).rows
                self.assertTrue(all(r["included"] and "paused_by" not in r for r in rows))

    def test_ordinary_turns_and_named_holds_do_not_scan_the_history(self):
        class NoScan:
            def __iter__(self):
                raise AssertionError("unexpected history scan")

        holds = HoldState()
        for seq in range(1, 10001):
            text = f"Add a bookmark button to the panel{seq}."
            self.assertIsNone(completion_target(text, NoScan()))
            row = dict(body=text, category="goal", state="active", seq=seq, slot=None, turn_only=False)
            holds.update(row, {seq: row}, {seq: 1})
            if seq == 1:
                first = row
        for seq, text in enumerate(("Pause the bookmark button on the panel1.",
                                    "Resume the bookmark button in the panel1."), 10001):
            row = dict(body=text, category="goal", state="active", seq=seq, start=0, turn_only=False)
            hold_transition(NoScan(), row, {seq: row}, {seq: 1}, holds)
            self.assertEqual(first.get("paused_by"), 10001 if seq == 10001 else None)
