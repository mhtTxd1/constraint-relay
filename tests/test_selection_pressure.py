"""Keep real work and its evidence when numeric reports compete for space."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.engine import Ledger
from constraint_relay.selection import _ranks, _serial_reports, select


def readings(count):
    for i in range(count):
        # Independent counters, non-monotone durations and split observations.
        lane = chr(65 + i % 26)
        yield (f"Trial #{90 + i // 4} finished. Channel {lane} is idle.",
               f"Latency on channel {lane}: {11 * i % 83}.5ms.",
               f"通道 {lane} 这次耗时 {i * 29 % 157} 毫秒。还在采样。",
               f"Counter {lane} reads {i * 7 % 23}.")[i % 4]


def groups_for(messages):
    return {i: [{"body": text, "category": "goal"}] for i, text in enumerate(messages, 1)}


def reports(groups):
    return _serial_reports(groups, _ranks(groups, dict.fromkeys(groups, 60)))


class ReportDetection(unittest.TestCase):
    def test_interleaved_single_readings_do_not_require_a_shared_counter(self):
        groups = groups_for([*readings(16), "72", "19", "6.25 ms", "31"])
        self.assertEqual(reports(groups), set(groups))

    def test_sparse_or_unrelated_numbers_do_not_make_a_series(self):
        sparse = {i * 10: group for i, group in groups_for(readings(12)).items()}
        self.assertFalse(reports(sparse))
        self.assertFalse(reports(groups_for(readings(3))))
        self.assertFalse(reports(groups_for([
            "The title uses 16 points.", "Columns span 17 cells.", "Font weight is 18.",
            "Margins are 19 pixels.", "The fixture path is abc/20.", "Schema version 21.4.",
        ])))

    def test_intervening_work_does_not_become_a_report(self):
        work = [
            "Test it at 320 pixels.", "Run 3 backups.", "Validate the response in 16 ms.",
            "Trial 8 took 17 ms. Check the retry count.", "For run 9, set the limit to 12.",
            "Retry latency must stay below 80 ms.", "第 2 轮用时 17 毫秒，改成并行执行。",
            "第 4 次耗时 20 毫秒。请补一个测试。", "Batch 19 timed out after 150 ms.",
            "The counter reads 3. Never clear it.", "Sample 20 failed after 16 ms.",
        ]
        for text in work:
            with self.subTest(text=text):
                groups = groups_for(readings(9))
                groups[5][0]["body"] = text
                self.assertEqual(reports(groups), set(groups) - {5})

    def test_matching_the_counter_is_insufficient_for_a_specification(self):
        groups = groups_for(f"Trial {i} took {13 * i} ms." for i in range(1, 10))
        for text in ("Run 5 checks.", "Each page has 5 rows and 3 columns.",
                     "Default delay: 5 ms.", "Pause for 5 seconds.", "第 5 页显示 30 行。",
                     "每隔 5 毫秒触发一次。", "The counter reads 5. Archive the trace."):
            with self.subTest(text=text):
                groups[5][0]["body"] = text
                self.assertEqual(reports(groups), set(groups) - {5})

    def test_interleaved_counter_can_be_confirmed_without_a_timer(self):
        groups = groups_for([
            "Trial 51 is ready.", "Test it at 52 pixels.", "Batch 53 is ready.",
            "Never reset the counter.", "Round 55 is ready.", "Provide 56 examples.",
            "Cycle 57 is ready.",
        ])
        self.assertEqual(reports(groups), {1, 3, 5, 7})

    def test_linked_or_non_goal_turns_do_not_join_the_series(self):
        for key, value in (("review_turns", [2]), ("restores", [2]), ("restored_by", 8),
                           ("paused_by", 8), ("conflict_with_turn", 2), ("turn_only", True),
                           ("category", "change"), ("category", "rule"), ("category", "note")):
            with self.subTest(key=key, value=value):
                groups = groups_for(readings(9))
                groups[5][0][key] = value
                self.assertNotIn(5, reports(groups))

    def test_tight_budget_never_selects_a_change_without_its_comparison(self):
        groups = groups_for(readings(16))
        groups[10][0].update(category="change", body="Use the other setting.", review_turns=[2])
        priorities = dict.fromkeys(groups, 60)
        priorities[10] = 110
        sizes = dict.fromkeys(groups, 30)
        self.assertEqual(select(groups, priorities, sizes, 60), {2, 10})
        self.assertFalse(select(groups, priorities, sizes, 59))


class PressureHandoff(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.db = Ledger(root / "state")
        self.addCleanup(self.db.close)
        self.key = root, "codex", "pressure"

    def capture(self, *prompts):
        return [self.db.record(*self.key, prompt) for prompt in prompts]

    def view(self, budget=900):
        pack = self.db.preview(*self.key, budget).pack
        self.assertEqual(pack.byte_count, len(pack.text.encode()))
        self.assertLessEqual(pack.byte_count, budget)
        turns = {}
        for line in pack.text.splitlines():
            if line.startswith("{"):
                row = json.loads(line)
                turns[row["turn"]] = turns.get(row["turn"], "") + row["quote"]
        return turns

    def test_earlier_work_survives_repeated_compactions_and_remains_verbatim(self):
        early = ["Diagnose the import delay.", "The column order follows the source sheet.",
                 "Never upload the workbook.", "Test it at 320 pixels."]
        expected = dict(zip(self.capture(*early), early))
        self.capture(*readings(36))
        self.assertLessEqual(expected.items(), self.view().items())
        follow_up = "第 7 次解析失败。补一条中文回归用例。"
        expected[self.capture(follow_up)[0]] = follow_up
        self.capture(*readings(64))
        compact = self.view()
        self.assertLessEqual(expected.items(), compact.items())
        self.assertLessEqual(len(compact), len(expected) + 2)
        self.assertEqual(len(self.view(32768)), 105)

    def test_repeated_multi_clause_observations_leave_room_for_a_distinct_goal(self):
        self.capture("Review the form.", "Names go above the inputs.")
        self.capture(*(f"Pane {n} is open. Panel {n % 9} is on the right." for n in range(40)))
        self.assertIn(2, self.view())

    def test_numbered_specs_are_not_limited_to_two_samples(self):
        self.capture("Build an accessibility preview.")
        specs = [f"Test it at {n} pixels." for n in range(318, 325)]
        required = set(self.capture(*specs))
        self.capture(*readings(40))
        self.assertLessEqual(required, self.view().keys())

    def test_later_clause_and_repeated_specs_outrank_unclassified_chatter(self):
        self.capture("Diagnose rendering.")
        required = self.capture("The preview took 32 ms. Check the final layout.",
                                "Test it at 320 pixels.", "Test it at 720 pixels.")
        self.capture(*readings(28))
        self.capture(*(f"Panel {letter} is in the background." for letter in "ABCDEFGHIJKLMNO"))
        self.assertLessEqual(set(required), self.view().keys())

    def test_polite_request_and_qualifier_survive_unrelated_prose(self):
        goal = "Could you put a progress indicator on the profile page?"
        rule = "The progress indicator has to be hidden from speech output."
        second = "I also need a plain text description."
        self.capture(goal)
        self.capture(*(f"My notes about the {word} were in a different folder."
                       for word in ("weather", "route", "lunch", "garden")))
        self.capture(rule, second)
        self.capture(*(f"Page {letter} was easier to read with the blinds open."
                       for letter in "ABCDEFGHIJKLMNOP"))
        selected = self.view()
        for text in (goal, rule, second):
            self.assertIn(text, selected.values())

    def test_chinese_limits_and_late_request_are_not_treated_as_progress(self):
        key = "把联系人列表移到右侧。"
        limits = ["移位置时要保留现有快捷操作。", "联系人别设为必填。", "旧页面这项先暂停，等我通知。"]
        self.capture(key, *limits)
        self.capture(*(f"翻到第 {n} 页以后看得更清楚了。" for n in range(28)))
        next_step = "另外，给注册页写一个简短的错误提示。"
        self.capture(next_step)
        self.capture(*(f"我在对比窗口里看到了第 {n} 张图片。" for n in range(24)))
        selected = self.view()
        for text in [key, *limits, next_step]:
            self.assertIn(text, selected.values())
        self.assertEqual(len(self.view(32768)), 57)

    def test_permission_words_never_override_a_prohibition(self):
        first = "Never publish the package."
        quote = "Translate the label “you have my go-ahead now” into Spanish."
        self.capture(first, quote, *(f"Section {n} has a new heading." for n in range(28)))
        selected = self.view()
        self.assertEqual(selected[1], first)
        self.assertEqual(selected[2], quote)

    def test_early_support_survives_even_when_some_measurements_are_unrecognized(self):
        required = self.capture("Map the invoice columns.", "The code follows the name.",
                                "Never overwrite the input sheet.")
        self.capture(*readings(20))
        required += self.capture("Add a narrow layout.", "第 3 列放 4 位编码。")
        self.capture(*readings(20))
        # These numbers could also be specifications. The selector should
        # favor context next to known work without calling these reports.
        tail = [f"Bin {letter} has {7 * n % 23} items." for n, letter in enumerate("ABCDEFGHIJKLMNOP")]
        self.assertFalse(reports(groups_for(tail)))
        self.capture(*tail)
        self.assertLessEqual(set(required), self.view().keys())
