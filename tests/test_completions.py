"""Synthetic user excerpts, with the same split points as a ledger replay."""
from collections import Counter
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.brief import entry
from constraint_relay.completions import link_completed
from constraint_relay.continuity import _classify
from constraint_relay.engine import Ledger, clauses


def evidence(*messages):
    sources = {seq: dict(seq=seq, body=text) for seq, text in enumerate(messages, 1)}
    rows = []
    for seq, source in sources.items():
        for start, stop, body, kind, slot, value, turn_only in clauses(source["body"]):
            row = dict(seq=seq, source_id=seq, start=start, stop=stop, body=body, kind=kind,
                       slot=slot, value=value, turn_only=turn_only, state="active")
            row["category"] = _classify(row)
            rows.append(row)
    return rows, sources, Counter(r["seq"] for r in rows)


class SelfCompletions(unittest.TestCase):
    def assert_unchanged(self, *messages):
        args = evidence(*messages)
        before = deepcopy(args)
        link_completed(*args)
        self.assertEqual(args, before)

    def test_one_named_subtask_and_original_quote(self):
        for task, report in (
            ("Add an export link to the footer.", "I did the export link myself; mark that off."),
            ("Make a small date picker for the gallery.", "I did the date picker myself; mark that off."),
            ("Write the travel summary.", "I've written the travel summary on my own."),
            ("Build a calendar.", "I already finished the calendar myself, so cross it off the list."),
            ("给工具栏加一个导出按钮。", "导出按钮这部分我自己弄好了，划掉吧。"),
            ("请写一份安装说明。", "我自己把安装说明写好了。划掉吧。"),
            ("制作一个时区选择器。", "时区选择器这部分我自己弄好了，划掉吧。"),
            ("开发登录页。", "我自己已经完成了登录页。"),
        ):
            with self.subTest(report=report):
                args = evidence("Draft a menu.", task, "Never push.", "整理待办清单。", report)
                rows, sources, counts = args
                before = deepcopy(args)
                link_completed(*args)
                self.assertEqual((sources, counts), before[1:])
                expected = before[0][:4]
                expected[1].update(state="retired", closed_by_user=5, replaced_by=5, repeated=False)
                self.assertEqual(rows[:4], expected)
                self.assertEqual([r.get("reported_done") for r in rows[4:]], [2] + [None] * (counts[5] - 1))
                for r in rows[4:]:
                    self.assertEqual((r["state"], r["category"]), ("active", "change"))
                    self.assertEqual(entry(r)["quote"], report[r["start"]:r["stop"]])
                self.assertEqual(entry(rows[4])["user_reports_done_turn"], 2)
                self.assertNotIn("verified", entry(rows[4]))
                linked = deepcopy(rows)
                link_completed(*args)
                self.assertEqual(rows, linked)

    def test_preview_preserves_evidence_and_a_later_request(self):
        with TemporaryDirectory() as home, closing(Ledger(Path(home) / "state")) as ledger:
            key = Path(home), "codex", "synthetic"
            task = "Build a calendar."
            report = "I did the calendar myself; mark that off."
            for text in (task, "Never publish.", report, task):
                ledger.record(*key, text)
            view = ledger.preview(*key)
            self.assertEqual(ledger.preview(*key).pack.text, view.pack.text)
            self.assertEqual(ledger.recall(*key, turn=1)["sources"][0]["body"], task)
            entries = [json.loads(line) for line in view.pack.text.splitlines() if line.startswith("{")]
            self.assertEqual([e["turn"] for e in entries], [2, 3, 3, 4])
            self.assertEqual(entries[1]["user_reports_done_turn"], 1)
            self.assertEqual(entries[1]["quote"] + entries[2]["quote"], report)
            self.assertIn("Progress unverified.", view.pack.text)

    def test_disambiguate_only_with_a_matching_location(self):
        for first, second, short, specific, wrong in (
            ("Add a print button to the sidebar.", "Add a print button to the footer.",
             "I did the print button myself.", "I did the print button in the sidebar myself.",
             "I did the print button in the header myself."),
            ("给页脚加一个打印按钮。", "给页眉加一个打印按钮。", "打印按钮这部分我自己弄好了，划掉吧。",
             "页脚的打印按钮我自己完成了，划掉吧。", "工具栏的打印按钮我自己完成了，划掉吧。"),
        ):
            with self.subTest(first=first):
                self.assert_unchanged(first, second, short)
                self.assert_unchanged(first, second, wrong)
                args = evidence(first, second, specific)
                link_completed(*args)
                self.assertEqual([r.get("closed_by_user") for r in args[0]], [3, None, None])

    def test_no_deictic_generic_or_partial_closures(self):
        for task, report in (
            ("Write the guide.", "I did the guide myself; mark that off."),
            ("Add a button to the sidebar.", "I did the button myself."),
            ("Build a simple widget.", "I did the simple widget myself."),
            ("Add an icon to the calendar.", "I did the calendar myself."),
            ("Build a customer export.", "I did the admin export myself."),
            ("Design the reading list.", "I wrote the reading list myself."),
            ("Build a calendar prototype.", "I did the calendar myself."),
            ("写一份说明。", "这部分我自己弄好了，划掉吧。"),
            ("给工具栏加一个新的功能。", "新的功能这部分我自己弄好了，划掉吧。"),
            ("创建一个小工具。", "小工具我自己做好了。"),
            ("实现导出。", "导出这部分我自己弄好了。"),
            ("制作订单导出原型。", "订单导出这部分我自己弄好了，划掉吧。"),
            ("开发登录页。", "登录页我自己写好了。"),
        ):
            with self.subTest(report=report):
                self.assert_unchanged(task, report)

    def test_no_status_notes_quotations_or_qualified_reports(self):
        for report in (
            "Status: I did the calendar myself; mark that off.", "The calendar is finished.",
            "Agent notes:\nI did the calendar myself; mark that off.",
            "Pasted log: I did the calendar myself; mark that off.",
            '"I did the calendar myself; mark that off."', "If I did the calendar myself; mark that off.",
            "I did not do the calendar myself.", "I will do the calendar myself; mark that off.",
            "I did the calendar myself?", "I did the calendar myself; mark that off if approved.",
            "I did the calendar myself. Redo it.", "I did the calendar and newsletter myself.",
            "工具输出：日历页面这部分我自己弄好了，划掉吧。", "日历页面还没做好。",
            "假如日历页面我自己弄好了，划掉吧。", "日历页面我自己弄好了，划掉吧，但先等确认。",
            "日历页面我自己弄好了，划掉吧？", "日历页面已完成。", "日历页面是助手自己弄好的。",
        ):
            with self.subTest(report=report):
                self.assert_unchanged("Build the calendar.", "开发日历页面。", report)

    def test_never_remove_conditions_guards_or_mixed_requests(self):
        for task, name in (
            ("Never remove the calendar.", "calendar"), ("Build the calendar if approved.", "calendar"),
            ("Add a calendar to the sidebar upon request.", "calendar"),
            ("Add a calendar to the sidebar once ready.", "calendar"),
            ("Build a calendar. Keep the drafts.", "calendar"), ("Build a calendar and gallery.", "calendar"),
            ("Build the calendar.\n> extra context", "calendar"), ("Agent: Build the calendar.", "calendar"),
            ("Add a rate limit to the form.", "rate limit"), ("Write a backup plan.", "backup plan"),
            ("Run the security checks.", "security checks"), ("Deploy the calendar.", "calendar"),
            ("如果获批就开发日历页面。", "日历页面"), ("开发日历页面。不要推送。", "日历页面"),
            ("在每次运行成功后给用户加打印按钮。", "打印按钮"),
            ("给达标后的用户加打印按钮。", "打印按钮"),
            ("添加隐私保护。", "隐私保护"), ("添加权限检查。", "权限检查"),
        ):
            report = (f"I did the {name} myself; mark that off." if task.isascii()
                      else f"{name}这部分我自己弄好了，划掉吧。")
            with self.subTest(task=task):
                self.assert_unchanged(task, report)

    def test_ineligible_or_previously_resolved_evidence(self):
        for index in (0, 1, 2):
            for field, value in (("paused_by", 3), ("state", "filtered"), ("turn_only", True),
                                 ("slot", "theme"), ("category", "note"), ("reported_done", 4),
                                 ("role", "assistant"), ("review_turns", [1])):
                with self.subTest(index=index, field=field):
                    args = evidence("Build a calendar.", "I did the calendar myself; mark that off.")
                    args[0][index][field] = value
                    before = deepcopy(args)
                    link_completed(*args)
                    self.assertEqual(args, before)

    def test_duplicates_and_chronology(self):
        task, report = "Build a calendar.", "I did the calendar myself."
        self.assert_unchanged(report, task)
        self.assert_unchanged(task, task, report)
        self.assert_unchanged(task, task + " Keep it local.", report)
        self.assert_unchanged("Add a print button to the toolbar.", "Add a print button to the footer if approved.",
                              "I did the print button myself; mark that off.")
        self.assert_unchanged("给页眉加一个打印按钮。", "如果获批就给页脚加一个打印按钮。",
                              "打印按钮这部分我自己弄好了，划掉吧。")
        self.assert_unchanged(task, *(["Other notes."] * 140), task, report)
        self.assert_unchanged(task, *(["Other notes."] * 140), report)
        args = evidence(task, task, report)
        args[0][0]["paused_by"] = 2
        before = deepcopy(args)
        link_completed(*args)
        self.assertEqual(args, before)
        args = evidence(task, report, task, report)
        link_completed(*args)
        self.assertEqual([r.get("reported_done") for r in args[0]], [None, 1, None, 3])
