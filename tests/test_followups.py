"""Synthetic follow-ups through normal extraction, reconciliation and packing."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.engine import Ledger


class Followups(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.ledger = Ledger(self.project / "state")
        self.addCleanup(self.ledger.close)
        self.session = 0

    def view(self, *messages, budget=3600):
        self.session += 1
        self.key = self.project, "codex", str(self.session)
        for message in messages:
            self.ledger.record(*self.key, message)
        return self.ledger.preview(*self.key, budget)

    def test_spelling_keeps_original_mixed_work_and_grants_nothing(self):
        for original, spelling in (
            ("桌面端 和 web 端的菜单也设计好 然后GitHub提交的时候用skyfox7身份", "SkyFox7"),
            ("准备示意图。Git 提交时使用 blue-owl 的身份。", "Blue-Owl"),
            ("Draft the guide. When committing to GitHub, use skyfox7 as the author.", "SkyFox7"),
            ("Draft the guide and use BlueOwl as the commit author.", "blueowl"),
            ("我的用户名是cloud99。", "Cloud99"),
            ("My GitLab username is Cloud99.", "Cloud99".upper()),
        ):
            with self.subTest(original=original):
                view = self.view("Never push.", original, spelling)
                change = view.rows[-1]
                self.assertEqual(change.get("corrects_turn"), 2)
                self.assertEqual(change["review_turns"], [2])
                self.assertEqual(change["category"], "change")
                self.assertGreaterEqual(change["priority"], 110)
                self.assertTrue(all(r["state"] == "active" and r["included"] for r in view.rows))
                quotes = [json.loads(line) for line in view.pack.text.splitlines() if line.startswith("{")]
                self.assertEqual([x["quote"] for x in quotes], [r["body"] for r in view.rows])
                self.assertFalse(any("assignment" in x for x in quotes))
                self.assertEqual(self.ledger.recall(*self.key, turn=2)["sources"][0]["body"], original)

    def test_two_roles_are_only_a_scope_check(self):
        view = self.view("Commit as owl9. Use owl9 as the account.", "Owl9")
        self.assertEqual(view.rows[-1].get("review_turns"), [1])
        self.assertNotIn("corrects_turn", view.rows[-1])
        self.assertGreaterEqual(view.rows[-1]["priority"], 110)
        self.assertTrue(all(r["state"] == "active" for r in view.rows))

    def test_excluding_the_original_never_leaves_a_dangling_reference(self):
        self.view("Commit as owl9.", "Owl9")
        pack = self.ledger.preview(*self.key, exclude_seq=1).pack
        self.assertNotIn("corrects_turn", pack.text)
        self.assertNotIn("host_review_turns", pack.coverage)
        self.assertEqual(self.ledger.preview(*self.key).rows[-1]["corrects_turn"], 1)

    def test_never_guess_from_similar_names_paths_code_or_an_indirect_statement(self):
        for original in (
            "Use skyfox7.", "Use SkyFox7 as the username.", "Commit as skyfox77.",
            "Rename skyfox7 to SkyFox7.", "Use skyfox7 as the variable.",
            "Open src/skyfox7.py.", "Use username skyfox7.md", "Commit as skyfox7/dev.",
            "git config user.name skyfox7", "The branch is skyfox7.", "class skyfox7:",
            "Use skyfox7 as the username in that string.", "Translate: Commit as skyfox7.",
            "Do not commit as skyfox7.", "If approved, then commit as skyfox7.",
            "The manual says: “Use skyfox7 as the account.”", "> Commit as skyfox7.",
            "For this turn only. Commit as skyfox7.", "Example. Commit as skyfox7.",
            "Commit as skyfox7. Rename skyfox7.py.", "Commit as skyfox7. Is that right?",
            "GitHub提交的时候不要用skyfox7身份", "他说然后用skyfox7身份",
            "举例。提交时用skyfox7身份。", "把用户名改成命令里的 skyfox7。",
            "例如用「skyfox7」身份。", "请运行命令\n~~~\nCommit as skyfox7.\n~~~",
        ):
            with self.subTest(original=original):
                row = self.view(original, "SkyFox7").rows[-1]
                self.assertFalse({"corrects_turn", "review_turns"} & row.keys())
        for tail in (["Skyfox"], ["skyfox7"], ["Skyfox7/"], ["SkyFox7?"], ["SkyFox7. Run."],
                     ["\x60SkyFox7\x60"], ["“SkyFox7”"], ["SkyFox7\nCommit."], ["Continue.", "SkyFox7"],
                     ["> skipped", "SkyFox7"], ["Discuss the menu.", "SkyFox7"]):
            with self.subTest(tail=tail):
                rows = self.view("Use skyfox7 as the username.", *tail).rows
                self.assertFalse(any(r.get("corrects_turn") or r.get("review_turns") for r in rows))

    def test_budget_couples_spelling_and_context_but_prohibitions_win(self):
        pair = ["Draft the plan. Use spring9 as my GitHub username.", "Spring9"]
        noise = [f"Batch {n} took {n + 5} ms." for n in range(24)]
        view = self.view("Never push.", *pair, *noise, budget=900)
        self.assertTrue(all(r["included"] for r in view.rows if r["seq"] <= 3))
        self.assertLessEqual(view.pack.byte_count, 900)
        tight = self.view("禁止提交。" + "甲" * 170, *pair, *noise, budget=900)
        self.assertTrue(tight.rows[0]["included"])
        self.assertFalse(any(r["included"] for r in tight.rows if r["seq"] in (2, 3)))
        self.assertNotIn("host_review_turns", tight.pack.coverage)

    def test_replacing_one_behavior_keeps_the_guard_and_new_behavior(self):
        for first, change in (
            ("把预览框改成用户松开鼠标就自动刷新。", "自动刷新这条整个取消，预览框改为手动刷新。"),
            ("将消息栏改为显示全文。", "显示全文那项彻底撤掉。消息栏换成只在点击时显示摘要。"),
            ("另外给相册加个只看收藏照片的按钮。",
             "收藏照片这块我改主意了：\n- 取消只看收藏的按钮\n- 用星形标记收藏\n日期排序保留。"),
            ("添加一个只显示近期活动的视图。",
             "近期活动这部分调整如下：\r\n* 撤掉只显示近期活动的视图\r\n* 在首页标注日期"),
        ):
            with self.subTest(first=first):
                view = self.view(first, "全程禁止上传。", "另做帮助页。", change, "撤回刚才的取消。")
                self.assertEqual(view.rows[0].get("cancelled_by"), 4)
                self.assertEqual([r["seq"] for r in view.rows if not r["included"]], [1])
                self.assertEqual("".join(r["body"] for r in view.rows if r["seq"] == 4), change)
                self.assertEqual(self.ledger.recall(*self.key, turn=1)["sources"][0]["body"], first)

    def test_setting_change_never_swallows_other_work_or_a_guard(self):
        original = "把预览框改成用户松开鼠标就自动刷新。"
        edit = "自动刷新这条整个取消，预览框改成手动刷新。"
        histories = [(first, edit) for first in (
            "把工具栏改成自动刷新。", "把预览框改成用户确认就自动刷新。",
            "把预览框改成用户登录就自动刷新，另做个标题。",
            "把预览框改成用户授权就自动刷新。", "把预览框改成用户报错就自动刷新。",
            "把预览框改成用户只读就自动刷新。", "把预览框改成用户修复菜单就自动刷新。",
            "把预览框改成禁止自动刷新。", "把预览框改成自动刷新。不要上传。",
            "“把预览框改成自动刷新。”", "如果同意，把预览框改成自动刷新。",
        )]
        histories += [(original, change) for change in (
            "“自动刷新这条整个取消，预览框改成手动刷新。”", "自动刷新这条整个取消，编辑框改成手动刷新。",
            "自动刷新这条整个取消，预览框改成手动刷新？", "他说自动刷新这条整个取消，预览框改成手动刷新。",
            "自动刷新这条整个取消，预览框改成手动刷新，除非手机端。",
            "自动刷新这条整个取消，预览框改成按天自动刷新。", "> " + edit,
        )]
        histories.append((original, "给设置页再加个自动刷新按钮。", edit))
        for history in histories:
            with self.subTest(history=history):
                self.assertFalse(any(r["state"] == "retired" for r in self.view(*history).rows))

    def test_bulleted_changes_do_not_remove_rules_quotes_or_competing_controls(self):
        first = "给相册加个只看收藏照片的按钮。"
        change = "收藏照片这块我改主意了：\n- 取消只看收藏的按钮\n- 用星形标记收藏"
        for old in (
            "先修复菜单再加个只看收藏照片的按钮。", "给相册修好再加个只看收藏照片的按钮。",
            "给相册加个只看收藏照片的按钮。别改菜单。", "只看收藏照片的按钮。",
            "请只看收藏照片的按钮。", "不要给相册加个只看收藏照片的按钮。",
            "给相册加个只看收藏视频的按钮。", "给相册加个只看收藏照片的开关。",
            "给相册加个只看收藏照片的按钮并保留旧图标。", "给相册加个只看收藏照片的按钮？",
        ):
            with self.subTest(old=old):
                self.assertFalse(any(r["state"] == "retired" for r in self.view(old, change).rows))
        for tail in (
            (change + "\n原来的保留。",), (change + "\n收藏照片保留。",),
            ("以下是原话：\n" + change,), ("“" + change + "”",),
            (change.replace("取消", "别取消"),), (change.replace("收藏照片", "收藏视频"),),
            (change.replace("收藏的按钮", "照片的按钮"),), (change + "，等我同意再说。",),
            ("给首页加个只看收藏照片的按钮。", change),
            ("另外的按钮先暂停，等我确认。", change),
        ):
            with self.subTest(tail=tail):
                self.assertFalse(any(r["state"] == "retired" for r in self.view(first, *tail).rows))

class SettingAmendments(unittest.TestCase):
    def test_feedback_on_measurement_needs_the_named_setting_and_the_old_value(self):
        from contextlib import closing

        with TemporaryDirectory() as folder, closing(Ledger(Path(folder))) as db:
            cases = [
                ("默认间隔先取 12 秒。", "之前设的 12 秒太短了，默认间隔调整为 18 秒。", True),
                ("默认间隔先取 12 秒。", "之前设的 12 秒太短了，刷新时间改为 18 秒。", False),
                ("默认间隔先取 12 秒。", "之前设的 12 毫秒太短了，默认间隔改为 18 秒。", False),
                ("缓存设为 8 MB。", "8 MB 太小，缓存调整为 12 MB。", True),
                ("缓存设为 8 MB。", "如果 8 MB 太小，缓存调整为 12 MB。", False),
                ("缓存设为 8 MB。", "8 Mb 太小，缓存调整为 12 MB。", False),
                ("缓存设为 8 MiB。", "8 MB 太小，缓存调整为 12 MB。", False),
                ("Set timeout to 100 ms.", "100 ms is too slow. Change timeout to 70 ms.", True),
                ("Set timeout to 100 ms.", "100 ms is too slow. Change delay to 70 ms.", False),
                ("Set timeout to 100 ms.", "200 ms is too slow. Change timeout to 70 ms.", False),
                ("Set timeout to 100 ms.", "If 100 ms is too slow, change timeout to 70 ms.", False),
            ]
            for n, (before, after, changed) in enumerate(cases):
                key = folder, "codex", str(n)
                with self.subTest(after=after):
                    for prompt in (before, "Never push.", after):
                        db.record(*key, prompt)
                    view = db.preview(*key)
                    self.assertEqual(before not in view.pack.text, changed)
                    self.assertIn("Never push.", view.pack.text)
                    self.assertEqual(db.recall(*key, turn=1)["sources"][0]["body"], before)
