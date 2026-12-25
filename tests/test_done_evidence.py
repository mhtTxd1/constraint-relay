"""Replay explicit first-person reports through the ordinary ledger."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay.engine import Ledger


class DoneEvidence(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.ledger = Ledger(self.root / "state")
        self.addCleanup(self.ledger.close)
        self.session = 0

    def replay(self, *messages):
        self.session += 1
        self.key = self.root, "codex", str(self.session)
        for text in messages:
            self.ledger.record(*self.key, text)
        return self.ledger.preview(*self.key)

    def assert_open(self, *messages):
        view = self.replay(*messages)
        self.assertTrue(view.rows[0]["included"])
        self.assertFalse(any("closed_by_user" in r or "reported_done" in r for r in view.rows))

    def test_clear_first_person_result_identifies_one_whole_request(self):
        for task, report in (
            ("Add an export link to the header.", "I took care of the export link, you can cross it off."),
            ("Add a date picker to the form.", "I've already added the date picker myself."),
            ("Fix the calendar widget.", "I fixed the calendar widget on my own."),
            ("Build the meal planner.", "I've built the meal planner myself, no need to redo it."),
            ("Implement the meal planner.", "I implemented the meal planner, you can mark it as done."),
            ("Create the staff schedule.", "I just wrapped up the staff schedule."),
            ("Write the route summary.", "I’ve just written the route summary and checked it locally."),
            ("Write the README.", "我自己把README写好了。"),
            ("Write the README.", "我这边把 README 写好了。"),
            ("写一份安装手册。", "我这边把安装手册写完了，不用再做了。"),
            ("给工具栏加一个导出按钮。", "导出按钮我自己加好也测过了，这项可以划掉了。"),
            ("给页脚加个反馈入口。", "反馈入口我已经加上了，也验过了，不用再跟了。"),
            ("开发日历页面。", "我把日历页面做完了。"),
            ("制作时区选择器。", "我这边已经搞定了时区选择器。"),
            ("修复消息列表。", "我刚把消息列表修好了。"),
        ):
            with self.subTest(report=report):
                view = self.replay(task, "Never publish.", "Design the library.", report)
                self.assertEqual([r.get("closed_by_user") for r in view.rows], [4, None, None, None])
                self.assertEqual(view.rows[-1].get("reported_done"), 1)
                self.assertEqual(view.rows[-1]["body"], report)
                self.assertTrue(all(r["included"] for r in view.rows[1:]))

    def test_compaction_keeps_the_exact_receipt_guard_and_new_request(self):
        for task, report in (
            ("Please add a copy button next to the invoice number on the receipt page.",
             "I did the invoice number button myself and tested it on mobile. That one's done, you can cross it off."),
            ("帮我把报表的时间换成北京时间显示。", "北京时间我已经自己改完测过了，这项结了。"),
        ):
            with self.subTest(task=task):
                guard = "Never push."
                self.replay(task, guard, report, task)
                for _ in range(2):
                    pack = self.ledger.restore_for_turn(*self.key, 900, "compact")
                    entries = [json.loads(line) for line in pack.text.splitlines() if line.startswith("{")]
                    self.assertEqual({r["turn"] for r in entries}, {2, 3, 4})
                    self.assertEqual(entries[0]["quote"], guard)
                    self.assertEqual(entries[-1]["quote"], task)
                    self.assertEqual("".join(r["quote"] for r in entries if r["turn"] == 3), report)
                    self.assertEqual([r["user_reports_done_turn"] for r in entries
                                      if "user_reports_done_turn" in r], [1])
                    self.assertIn("Progress unverified.", pack.text)
                self.assertEqual(self.ledger.recall(*self.key, turn=1)["sources"][0]["body"], task)

    def test_long_competitors_and_saturation(self):
        task, report = "Build a calendar widget.", "I took care of the calendar widget."
        other = "A local observation " + "about the weather " * 16
        view = self.replay(task, other, report)
        self.assertEqual(view.rows[0].get("closed_by_user"), 3)
        self.assert_open(task, other + "or perhaps a calendar-widget on the homepage?", report)
        self.assert_open(task, "local " * 150, report)  # Saturated prefix bucket.

    def test_an_exact_title_cannot_hide_a_competing_request(self):
        for other in ("Build another calendar widget in Settings.",
                      "Add a calendar-widget to the toolbar.",
                      "Or will we need a calendar widget for guests?",
                      "If approved, build a second Calendar  Widget for staff."):
            for tasks in (["Build the calendar widget.", other],
                          [other, "Build the calendar widget."]):
                with self.subTest(tasks=tasks):
                    self.assert_open(*tasks, "I finished the calendar widget.")
        self.assert_open("开发登录页。", "如果用户同意，就开发登录页。", "登录页已经做完了。")
        self.assert_open("Add a date picker to the sidebar.", "Add another date-picker on the sidebar.",
                         "The date picker in the sidebar is done.")
        self.assert_open("Write the guide. For this turn only, omit part two.", "The guide is done.")

    def test_distinct_title_or_complete_location_can_still_win(self):
        for tasks in (("Write the guide.", "Draft the guidelines.", "The guide is done."),
                      ("Add a date picker to the sidebar.", "Add a date picker to the toolbar.",
                       "The date picker in the sidebar is done.")):
            view = self.replay(*tasks)
            self.assertEqual(view.rows[0].get("closed_by_user"), 3)
            self.assertTrue(view.rows[1]["included"])

    def test_already_resolved_reports_do_not_build_a_second_index(self):
        task, exact = "Build a calendar widget.", "I finished the calendar widget."
        with patch("constraint_relay.completions._index") as index:
            view = self.replay(task, exact)
            self.assertEqual(view.rows[0].get("closed_by_user"), 2)
            index.assert_not_called()
        view = self.replay(task, exact, task, "I took care of the calendar widget.")
        self.assertEqual([r.get("reported_done") for r in view.rows], [None, 1, None, 3])

    def test_no_inference_from_evaluation_plans_or_reported_speech(self):
        for report in (
            "I checked the calendar widget myself.", "I'll take care of the calendar widget.",
            "I almost finished the calendar widget.", "I haven't fixed the calendar widget.",
            "I fixed the calendar widget if the tests pass.", "I fixed the calendar widget?",
            "I fixed the calendar widget. Please redo it.", "I fixed the calendar widget and the footer.",
            "I fixed the calendar widget, you can cross it off after review.",
            '"I fixed the calendar widget."', "Example: I fixed the calendar widget.",
            "Agent notes:\nI fixed the calendar widget.", "> I fixed the calendar widget.",
            "我这边测过消息列表了。", "我自己会把消息列表修好。", "消息列表我还没修好。",
            "消息列表我这边修好了一半。", "我把消息列表修好了，等确认再划掉。",
            "假如我把消息列表修好了。", "消息列表我自己修好了，这项结了？",
            "“我把消息列表修好了。”", "他说我把消息列表修好了。", "我把消息列表修好了。现在重做。",
        ):
            with self.subTest(report=report):
                self.assert_open("Fix the calendar widget.", "修复消息列表。", report)

    def test_same_noun_different_action_scope_or_competitor(self):
        button = "Add a copy button beside the order number."
        done = "I did the order number button myself; you can cross it off."
        for messages in (
            ("Design the calendar widget.", "I fixed the calendar widget."),
            ("Design the calendar widget.", "I built the calendar widget myself."),
            ("Design the README.", "我这边把 README 写好了。"),
            ("Fix the calendar widget.", "I added the calendar widget."),
            ("Add a label to the calendar widget.", "I took care of the calendar widget."),
            ("Add the calendar widget if approved.", "I took care of the calendar widget."),
            ("Add the calendar widget for next week.", "I took care of the calendar widget."),
            ("Run the calendar widget.", "I took care of the calendar widget."),
            ("Refactor the calendar widget.", "I took care of the calendar widget."),
            ("Add the calendar widget. Keep the toolbar.", "I took care of the calendar widget."),
            ("Build a calendar widget.", "Pause the calendar widget.", "I took care of the calendar widget."),
            ("Build a calendar widget.", "Or should we add a calendar widget?", "I took care of the calendar widget."),
            ("Build a calendar widget.", "Build a calendar widget.", "I took care of the calendar widget."),
            ("Write the security policy.", "I've just written the security policy."),
            (button, "I did the order number button myself."),
            (button, "Add a link next to the order number.", done),
            (button, "Add an order number button if approved.", done),
            (button, "Maybe add an order-number button instead.", done),
            (button, "Or a link by the order  number?", done),
            (button, "Consider " + "another " * 24 + "order number button.", done),
            ("Add a copy button beside the ticket number.", done),
            ("Add a copy link beside the order number.", done),
            ("Add a copy button beside the order number if approved.", done),
            ("Add a copy button beside the order number on success.", done),
            ("Add a copy button beside the order number in an emergency.", done),
            ("Add a copy button beside the order number in case of failure.", done),
            ("Add a copy button beside the order number and a label.", done),
            ("开发消息列表。", "我刚把消息列表修好了。"),
            ("给消息列表加个图标。", "我这边把消息列表做好了。"),
            ("如果获批就给工具栏加个导出按钮。", "我把导出按钮加好了。"),
            ("给下周的报告加个导出按钮。", "我把导出按钮加好了。"),
            ("给已登录的用户添加导出按钮。", "我把导出按钮加好了。"),
            ("给工具栏加个导出按钮。", "给页脚加个导出按钮。", "我把导出按钮加好了。"),
            ("帮我把北京时间换成相对时间显示。", "北京时间我自己改完测过了，这项结了。"),
            ("帮我把每个活动的时间换成北京时间显示。", "北京时间我自己改完测过了，这项结了。"),
            ("帮我把时间换成北京时间显示并加个图标。", "北京时间我自己改完测过了，这项结了。"),
        ):
            with self.subTest(messages=messages):
                self.assert_open(*messages)
