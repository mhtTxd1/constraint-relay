"""Check what the assistant actually receives when the handoff is tight."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.engine import Ledger


class HandoffSelection(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.db = Ledger(root / "home")
        self.key = (root, "codex", "active")
        self.addCleanup(self.db.close)

    def capture(self, *messages):
        for prompt in messages:
            self.db.record(*self.key, prompt)

    def view(self, budget=900):
        pack = self.db.preview(*self.key, budget).pack
        self.assertLessEqual(pack.byte_count, budget)
        self.assertEqual(pack.byte_count, len(pack.text.encode()))
        lines = [json.loads(line) for line in pack.text.splitlines() if line.startswith("{")]
        return pack, {line["turn"] for line in lines}

    def test_dense_activity_does_not_displace_the_original_active_work(self):
        self.capture("修复照片上传时的闪退。", "全程不要记录用户文件名。", "加上回归测试。",
                     *(f"检查组件 {n} 的耗时为 {n+3} 毫秒。" for n in range(101)),
                     "同时提供一份能复现的样例。")
        pack, selected = self.view()
        self.assertTrue({1, 2, 3, 105}.issubset(selected))
        self.assertTrue(pack.coverage["omitted"])
        self.assertEqual(pack.coverage["eligible"], 105)
        _, all_turns = self.view(32768)
        self.assertEqual(len(all_turns), 105)

    def test_numbered_work_remains_callable_and_does_not_hide_distinct_goals(self):
        self.capture("Implement a portable CSV importer.", "Could you add an offline example?",
                     *(f"Fix handler {i}." for i in range(80)),
                     "Build a recovery command.", "Never overwrite an existing file.")
        _, turns = self.view()
        self.assertTrue({1, 2, 82, 83, 84}.issubset(turns))
        self.assertGreater(len(turns), 5)
        self.assertTrue(self.db.recall(*self.key, turn=10)["sources"])

    def test_pressure_group_preserves_scope_and_its_comparison(self):
        self.capture("生成 CSV 报表。", "存档也要输出 CSV。", "全程不要推送。",
                     *(f"整理子项目 {i} 的说明。" for i in range(60)), "把 CSV 改为 JSON。")
        pack, turns = self.view()
        self.assertTrue({1, 2, 3, 64}.issubset(turns))
        self.assertEqual(pack.coverage.get("host_review_turns"), [64])
        self.assertIn("#64 vs #1, #2", pack.text)

    def test_scoped_edit_never_outlives_only_half_its_support(self):
        self.capture("生成 CSV 报表。", "存档也要输出 CSV。", "把 CSV 改为 JSON。",
                     "不要登录。" + "甲" * 190 + "。", *(f"讨论方案 {i}。" for i in range(25)))
        absent = present = False
        for budget in range(900, 1290, 17):
            pack, turns = self.view(budget)
            if 3 in turns:
                present = True
                self.assertTrue({1, 2, 4}.issubset(turns))
            else:
                absent = True
                self.assertNotIn("host_review_turns", pack.coverage)
        self.assertTrue(absent and present)

    def test_oversized_guard_blocks_changes_as_well_as_imperatives(self):
        self.capture("Never publish without approval. " + "x" * 900, "Actually publish it.",
                     "Deploy to preview.")
        pack, turns = self.view()
        self.assertEqual(turns, set())
        self.assertEqual(pack.coverage["omitted_turns"], [1, 2, 3])

    def test_retired_first_task_remains_retired(self):
        self.capture("交付格式使用 PDF。", "算了，还是用 Markdown 吧。",
                     *(f"进度更新 {i}。" for i in range(80)))
        _, turns = self.view()
        self.assertNotIn(1, turns)
        self.assertIn(2, turns)

    def test_approval_condition_survives_alternating_status_templates(self):
        self.capture("Prepare the announcement.", "Wait for my approval before posting it.",
                     "Show the reduced price in the announcement.")
        for i in range(8):
            self.capture(*(f"Sample {i} in window {name} took {14+i} ms." for name in "ABCDEFGHIJ"))
        _, turns = self.view(900)
        self.assertTrue({1, 2, 3}.issubset(turns))

    def test_absent_explicit_approval_guard_blocks_even_a_positive_must(self):
        self.capture("You must publish the report now.",
                     "Wait for my approval before posting it, because " + "x" * 950)
        pack, turns = self.view(900)
        self.assertNotIn(1, turns)
        self.assertIn("Partial coverage", pack.text)

    def test_near_miss_keeps_a_whole_prohibition_instead_of_example_ids(self):
        from constraint_relay.adaptive import update
        for i, rule in enumerate((
            "这批原材料别删除，清单如下，" + "木板、" * 75,
            "Don’t overwrite the original files in this list. " + "x" * 650,
        )):
            self.key = *self.key[:2], f"tight-{i}"
            self.capture(rule, "Please publish the report and make it available to every vendor.",
                         "The table on the veranda is covered in snow.")
            for mode in ("classic", "adaptive"):
                with self.subTest(rule=rule[:20], mode=mode):
                    update(self.db, *self.key, "mode", value=mode)
                    pack, turns = self.view()
                    self.assertEqual(turns, {1})
                    quotes = [json.loads(line)["quote"] for line in pack.text.splitlines()
                              if line.startswith("{")]
                    self.assertEqual("".join(quotes), rule)
                    self.assertEqual(pack.coverage["omitted_turns"], [2, 3])
                    self.assertIn("Partial. Check rules.", pack.text)

    def test_under_pressure_only_the_pause_is_delivered_until_resume(self):
        self.capture("Build the editor.", "Pause work on the editor.",
                     *(f"Run {n} took {n * 3} ms." for n in range(35)))
        _, turns = self.view()
        self.assertIn(2, turns)
        self.assertNotIn(1, turns)
        _, full = self.view(32768)
        self.assertTrue({1, 2}.issubset(full))
        self.capture("Resume work on the editor.")
        _, turns = self.view()
        self.assertIn(1, turns)
        self.assertNotIn(2, turns)
