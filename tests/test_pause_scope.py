"""Exercise real ledger replays, including the small-budget wire format."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from constraint_relay import holds
from constraint_relay.engine import Ledger


class PauseScope(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.db = Ledger(self.project / "state")
        self.addCleanup(self.db.close)
        self.session = 0

    def replay(self, *messages, budget=3600):
        self.session += 1
        self.key = self.project, "codex", str(self.session)
        for message in messages:
            self.db.record(*self.key, message)
        return self.db.preview(*self.key, budget)

    def test_publish_withdrawal_survives_named_and_generic_resume(self):
        for request, stop, resume in (
            ("请立即发布网站。", "先别发布。", "继续发布。"),
            ("把网站发布到线上。", "发布先暂停。", "恢复发布。"),
            ("立即发布网页。", "暂时不要发布。", "继续。"),
            ("现在发布网站。", "先别发布了。继续写指南。", "继续。"),
            ("直接发布。", "先暂停发布，等我确认。", "继续发布。"),
            ("Publish the site now.", "Hold off on publishing.", "Resume publishing."),
            ("Publish the site.", "Pause publishing the site.", "Resume publishing the site."),
            ("Please publish the package.", "Cancel publishing.", "Continue."),
            ("Publish to production.", "Don't publish yet.", "Resume the guide."),
        ):
            with self.subTest(stop=stop):
                view = self.replay(request, "Write the guide.", stop, resume, "继续")
                self.assertEqual(view.rows[0]["replaced_by"], 3)
                entries = (json.loads(line) for line in view.pack.text.splitlines() if line.startswith("{"))
                self.assertEqual("".join(e["quote"] for e in entries if e["turn"] == 3), stop)
                self.assertIn("Write the guide.", view.pack.text)
                self.assertNotIn(request, view.pack.text)
                self.assertEqual(self.db.recall(*self.key, turn=1)["sources"][0]["body"], request)
                for event in ("compact", "resume"):
                    self.assertEqual(self.db.restore_for_turn(*self.key, 3600, event).text, view.pack.text)

    def test_nested_pauses_and_corrections(self):
        for a, b, hold_a, hold_b, resume_a, resume_b in (
            ("开发首页。", "撰写指南。", "暂停首页。", "指南先暂停。", "继续首页。", "恢复指南。"),
            ("Build the home page.", "Please write the guide.", "Pause the home page.",
             "Put the guide on hold.", "Resume the home page.", "Continue the guide."),
        ):
            with self.subTest(hold=hold_a):
                messages = [a, b, hold_a, hold_b, "继续", "Continue."]
                view = self.replay(*messages)
                self.assertEqual([r["paused_by"] for r in view.rows[:2]], [3, 4])
                view = self.replay(*messages, resume_a)
                self.assertNotIn("paused_by", view.rows[0])
                self.assertEqual(view.rows[1]["paused_by"], 4)
                self.assertNotIn(hold_a, view.pack.text)
                self.assertIn(hold_b, view.pack.text)
                view = self.replay(*messages, resume_a, hold_a, resume_b)
                self.assertEqual(view.rows[0]["paused_by"], 8)
                self.assertNotIn("paused_by", view.rows[1])
                self.assertNotIn(resume_a, view.pack.text)
                self.assertNotIn(hold_b, view.pack.text)
                self.assertIn('"paused_by_turn":8', view.pack.text)

    def test_withdrawal_now_and_future_approval_are_separate(self):
        for start, stop in (
            ("直接发布网站。", "先别发布，等我明确确认后再说。"),
            ("部署到生产。", "不要部署，除非我明确同意。"),
            ("立即推送。", "取消推送，先给我看变更清单。"),
            ("发布当前版本。", "先别发布，我还要核对版本号。"),
            ("推送当前分支。", "取消推送，等我审完代码再决定。"),
            ("Publish the site.", "Do not publish until I approve."),
            ("Publish the app.", "Do not publish, I need to check the build."),
            ("Deploy to staging.", "Don't deploy to staging without my approval."),
        ):
            with self.subTest(stop=stop):
                view = self.replay(start, "Never commit.", stop, "继续")
                self.assertEqual(view.rows[0].get("replaced_by"), 3)
                self.assertNotIn(start, view.pack.text)
                self.assertIn(stop, view.pack.text)
                self.assertIn("Never commit.", view.pack.text)
                self.assertEqual(self.db.recall(*self.key, turn=1)["sources"][0]["body"], start)
        for stop in ("Cancel publish if tests fail.", "Do not publish to staging until I approve.",
                     "Do not publish if tests fail.", "Do not publish until I approve?",
                     "Do not publish, except to production.", "Do not publish, to staging only.",
                     "Do not publish to production.example.org.", "取消发布，如果预检没过。",
                     "不要发布，仅限测试环境。"):
            self.assertTrue(self.replay("Publish to production.", stop).rows[0]["included"])

    def test_repeated_stops_only_parse_new_operations(self):
        messages = ["Never push." if i % 5 == 0 else f"Fix module {i}." for i in range(125)]
        messages.extend(("Push to staging.", "Never push.", "Push to production."))
        # Count parser work instead of asserting wall-clock times on CI.
        with patch.object(holds, "_action", wraps=holds._action) as parse:
            view = self.replay(*messages)
        self.assertLessEqual(parse.call_count, 2 * len(messages))
        self.assertEqual(view.rows[-3]["replaced_by"], len(messages) - 1)
        self.assertEqual(view.rows[-1]["conflict_with_turn"], len(messages) - 1)
        self.assertEqual(view.pack.text.count("Never push."), 1)

    def test_scoped_stops_update_the_remaining_candidates(self):
        view = self.replay("Push to staging.", "Push to production.", "Never push.",
                           "Do not push to staging.", "Never push.", "Push.")
        self.assertEqual(view.rows[0]["replaced_by"], 4)
        self.assertEqual(view.rows[1]["replaced_by"], 5)
        self.assertEqual(view.rows[-1]["conflict_with_turn"], 5)
        view = self.replay("立即发布。", "原任务已结束。", "发布网站。", "取消发布。")
        self.assertEqual(view.rows[0]["replaced_by"], 2)
        self.assertEqual(view.rows[2]["replaced_by"], 4)

    def test_polite_corrections_and_explicit_return(self):
        for task, hold, resume in (
            ("请帮我写指南。", "更正，暂停写指南。", "继续写指南。"),
            ("开发首页。", "先把首页暂停。", "更正：继续首页。"),
            ("Please write the guide.", "Actually, pause writing the guide.", "Resume writing the guide."),
        ):
            with self.subTest(hold=hold):
                self.assertEqual(self.replay(task, hold).rows[0]["paused_by"], 2)
                view = self.replay(task, hold, resume)
                self.assertNotIn("paused_by", view.rows[0])
                self.assertEqual(view.rows[1]["replaced_by"], 3)
        view = self.replay("开发首页。", "暂停首页。", "整理指南。", "指南已完成，回到首页。")
        self.assertNotIn("paused_by", view.rows[0])
        self.assertEqual(view.rows[-1]["reported_done"], 3)
        self.assertEqual(view.rows[2]["replaced_by"], 4)

    def test_cancel_paused_goal_never_revives_it(self):
        for messages in (("整理安装指南。", "暂停安装指南。", "取消安装指南。", "继续安装指南。"),
                         ("Draft the install guide.", "Pause the install guide.",
                          "Cancel the install guide.", "Resume the install guide.")):
            with self.subTest(messages=messages):
                view = self.replay(*messages)
                self.assertEqual([r["replaced_by"] for r in view.rows[:2]], [3, 3])
                self.assertIn(messages[2], view.pack.text)
                self.assertNotIn(messages[0], view.pack.text)

    def test_actions_require_a_whole_imperative_and_matching_scope(self):
        for request, cancel in (
            ("整理发布说明。", "取消发布。"), ("写发布计划。", "暂停发布。"),
            ("发布页面需要修复。", "取消发布。"), ("发布记录需要一直保留。", "先别发布。"),
            ("发布页面显示异常。", "暂停发布。"), ("发布需验证。", "取消发布。"),
            ("Publish is disabled.", "Cancel publishing."),
            ("发布到测试环境。", "不要发布到生产环境。"),
            ("发布网站，保留日志。", "取消发布。"), ("发布网站。保留日志。", "取消发布。"),
            ("审核通过后发布。", "暂停发布。"), ("开会后再发布。", "取消发布。"),
            ("Write publish instructions.", "Cancel publish."), ("Push notifications.", "Cancel push."),
            ("Publish the site after approval.", "Do not publish."),
            ("Publish to production on Friday.", "Cancel publish."),
            ("Publish to staging.", "Do not publish to production."),
            ("Publish the site and write the guide.", "Cancel publishing."),
            ("Publish. Keep the changelog.", "Cancel publish."),
            ("Publish.", "Cancel publish if tests fail."), ("发布。", "取消发布吗？"),
            ("发布。", "如果测试不通过，取消发布。"), ("发布。", "如果需要，先讨论发布方案。"),
        ):
            with self.subTest(request=request, cancel=cancel):
                view = self.replay(request, cancel)
                self.assertTrue(all(r["state"] == "active" for r in view.rows))
                self.assertNotIn("paused_by_turn", view.pack.text)
                self.assertNotIn("possible_conflict", view.pack.text)

    def test_no_token_matching_or_unqualified_resume(self):
        for request, change in (
            ("设计登录页面。", "暂停登录。"), ("开发登录页。", "取消登录。"),
            ("开发首页和搜索页。", "取消首页和搜索页。"),
            ("Build the install guide.", "Pause the guide."),
            ("Draft a guide and FAQ.", "Cancel the guide and FAQ."),
            ("Write the guide.", "Pause the guide?"),
            ("写文档。", "例如，暂停文档。"), ("写文档。", "文档先暂停，除非审核通过。"),
            ("请保留审批限制。", "取消审批限制。"), ("Never publish.", "Cancel publishing."),
            ("保护隐私。", "取消保护隐私。"), ("Preserve backups.", "Cancel preserve backups."),
        ):
            with self.subTest(change=change):
                view = self.replay(request, change)
                self.assertTrue(view.rows[0]["included"])
                self.assertNotIn("paused_by", view.rows[0])
        view = self.replay("开发登录页。", "暂停登录页。", "回到登录。", "继续", "暂停。")
        self.assertEqual(view.rows[0]["paused_by"], 2)

    def test_repeated_goals_are_ambiguous(self):
        for a, b, change in (
            ("开发首页。", "设计首页。", "暂停首页。"),
            ("Write the guide.", "Draft a guide.", "Cancel the guide."),
            ("Publish the app.", "Publish the site.", "Cancel publishing."),
        ):
            view = self.replay(a, b, change)
            self.assertTrue(all(r["included"] and "paused_by" not in r for r in view.rows))

    def test_tight_budget_favors_the_hold_and_protects_restrictions(self):
        view = self.replay("Never push.", "Publish the website now.", "Pause publishing.",
                           *(f"Write guide number {i}." for i in range(30)), "Continue.", budget=900)
        self.assertTrue(view.pack.coverage["omitted_turns"])
        turns = [json.loads(line)["turn"] for line in view.pack.text.splitlines() if line.startswith("{")]
        self.assertIn(1, turns)
        self.assertIn(3, turns)
        self.assertNotIn(2, turns)
        self.assertLessEqual(view.pack.byte_count, 900)
        view = self.replay("Publish.", "Pause publishing.", "Resume publishing.")
        self.assertLess(view.rows[2]["priority"], view.rows[1]["priority"])

    def test_mixed_redirect_and_prohibition_stay_intact(self):
        view = self.replay("编写指南。", "开发首页。", "暂停首页，继续指南。", "全程不要发布。",
                           "暂停指南，继续首页。", "继续", "发布。")
        self.assertEqual(view.rows[0]["paused_by"], 5)
        self.assertNotIn("paused_by", view.rows[1])
        self.assertIn("暂停首页，继续指南。", view.pack.text)
        self.assertIn("全程不要发布。", view.pack.text)
        self.assertEqual(view.rows[-1]["conflict_with_turn"], 4)
