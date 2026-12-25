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
