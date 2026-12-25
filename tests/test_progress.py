import unittest

from constraint_relay.progress import completion_target


def goal(body, **fields):
    return {"category": "goal", "body": body, "seq": 1, "slot": None, **fields}


class CompletionTests(unittest.TestCase):
    def test_whole_deliverable(self):
        for request, report in (
            ("开发登录页。", "登录页已经做完了。"),
            ("编写安装说明。", "安装说明已经写好了，不用再做。"),
            ("请实现订单导出。", "订单导出已完成。"),
            ("Write the install guide.", "The install guide is done."),
            ("Perform the migration.", "Finished the migration."),
            ("Please build a login page.", "I completed the login page."),
        ):
            with self.subTest(report=report):
                row = goal(request)
                previous = [goal("Create the dashboard."), row]
                self.assertIs(completion_target(report, previous), row)
                self.assertEqual(row, goal(request))

    def test_casual_single_deliverable(self):
        for request, report in (
            ("先把我们的安装指南写好。", "安装指南已经写好了，不用再做。"),
            ("请先帮我把安装指南写完。", "我们的安装指南已写完。"),
            ("帮我写好我们的安装指南。", "安装指南已完成。"),
            ("把登录页做好。", "登录页已经做好了。"),
            ("First, write our installation guide.",
             "The installation guide is already written, no need to redo it."),
            ("Please write our installation guide first.",
             "The installation guide is already done, no need to do it again."),
            ("Please first draft the install guide.", "Our install guide has already been written."),
            ("Write our install guide.", "I've already finished the install guide."),
            ("Write the install guide first.", "We already wrote our install guide."),
            ("First, please write our guide.", "We've already written the guide."),
        ):
            with self.subTest(request=request, report=report):
                row = goal(request)
                self.assertIs(completion_target(report, [goal("设计首页。"), row]), row)
                self.assertEqual(row, goal(request))

    def test_casual_variants_can_conflict_with_direct_requests(self):
        for direct, casual, report in (
            ("编写安装指南。", "先把我们的安装指南写好。", "安装指南已经写好了。"),
            ("Write the guide.", "First, write our guide.", "The guide is done."),
        ):
            rows = [goal(direct), goal(casual, seq=2)]
            for previous in (rows, rows[::-1]):
                with self.subTest(previous=previous):
                    self.assertIsNone(completion_target(report, previous))

    def test_casual_requests_still_require_exact_safe_completion(self):
        for request, report in (
            ("先把我们的安装指南写好。", "指南已经写好了。"),
            ("先把他们的安装指南写好。", "安装指南已经写好了。"),
            ("先把安装指南写好再发布。", "安装指南已经写好了。"),
            ("先把安装指南做好。", "安装指南已经写好了。"),
            ("先把安装指南写好。", "如果安装指南已经写好了，不用再做。"),
            ("先把安装指南写好。", "安装指南已经写好了，不用再做，等我批准。"),
            ("先把安装指南写好。", "安装指南已经写好了，不用再做？"),
            ("Please write our installation guide first.", "The guide is already done."),
            ("First, write their guide.", "Our guide is done."),
            ("First, design our guide.", "The guide is already written."),
            ("Build our guide first.", "We wrote the guide."),
            ("First, write our guide if approved.", "The guide is done."),
            ("Write our guide first.", "The guide is already done, no need to redo it unless it fails."),
            ("Write our guide first.", "The guide is already done, no need to redo it?"),
            ("Write our guide first.", "I haven't finished the guide."),
        ):
            with self.subTest(request=request, report=report):
                self.assertIsNone(completion_target(report, [goal(request)]))

    def test_subject_limits_with_framing(self):
        for size in (64, 65, 12000):
            subject = "a" * size
            row = goal(f"Please write our {subject} first.")
            report = f"The {subject} has already been written, so no need to do it again."
            with self.subTest(size=size):
                self.assertIs(completion_target(report, [row]), row if size == 64 else None)

    def test_repeated_unsafe_subject_is_never_enough(self):
        for subject in ("安装指南和首页", "安装指南以及首页", "安装指南跟首页", "安装指南或首页", "安装指南审批",
                        "权限确认", "验收测试", "安装指南待确认", "部署脚本", "获批后的指南"):
            with self.subTest(subject=subject):
                self.assertIsNone(completion_target(
                    f"{subject}已经写好了。", [goal(f"先把我们的{subject}写好。")]))
        for subject in ("guide and faq", "guide plus faq", "guide as well as faq", "guide or faq",
                        "guide if approved", "guide pending feedback", "publish instructions",
                        "approval request", "sign-off", "unit tests", "security check", "deployment plan"):
            with self.subTest(subject=subject):
                self.assertIsNone(completion_target(
                    f"The {subject} is already done.", [goal(f"Write our {subject} first.")]))

    def test_ambiguous_or_ineligible(self):
        row = goal("开发登录页。")
        report = "登录页已经做完了。"
        self.assertIsNone(completion_target(report, [row, goal("实现登录页。", seq=2)]))
        for fields in ({"category": "rule"}, {"category": "permission"}, {"category": "check"},
                       {"category": "note"}, {"slot": "theme"}, {"paused_by": 3},
                       {"turn_only": True}, {"state": "cancelled"}):
            with self.subTest(fields=fields):
                self.assertIsNone(completion_target(report, [{**row, **fields}]))

    def test_no_inference(self):
        for request, report in (
            ("开发登录页。", "登录页已经做完了吗？"),
            ("开发登录页。", "如果登录页已经做完了。"),
            ("开发登录页。", "登录页还没做完。"),
            ("开发登录页。", "登录页不用再做了。"),
            ("开发登录页。", "登录页已经做完了，但需要重做。"),
            ("开发登录页和首页。", "登录页和首页已经做完了。"),
            ("开发登录页，添加测试。", "登录页已经做完了。"),
            ("开发登录页。", "登录页已经写好了。"),
            ("开发登录页原型。", "登录页已经做完了。"),
            ("实现权限检查。", "权限检查已完成。"),
            ("Write the install guide.", "The guide is done."),
            ("Write the guide.", "The guide is not done."),
            ("Write the guide.", "The guide is done?"),
            ("Write the guide.", "If the guide is done."),
            ("Write the guide.", "The guide is done. Cancel the rest."),
            ("Write the guide and FAQ.", "The guide and FAQ is done."),
            ("Write the guide; build the site.", "The guide is done."),
            ("Cancel the migration.", "Finished the migration."),
            ("Run the tests.", "Finished the tests."),
            ("Perform the security check.", "Finished the security check."),
            ("Do the task.", "Finished the task."),
        ):
            with self.subTest(request=request, report=report):
                self.assertIsNone(completion_target(report, [goal(request)]))
