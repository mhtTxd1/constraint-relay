"""Distinguish actual limits from questions, preserving original punctuation."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.engine import Ledger
from constraint_relay.selection import _ranks


class QuestionLimits(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Ledger(Path(tmp.name) / "state")
        self.addCleanup(self.db.close)
        self.key = (tmp.name, "codex", "book")

    def inspect(self, message):
        self.db.record(*self.key, message)
        row = self.db.preview(*self.key).rows[-1]
        self.assertEqual(row["body"], message)
        return row, _ranks({1: [row]}, {1: row["priority"]})[1]

    def test_a_not_a_request_is_not_a_prohibition(self):
        for message in ("能不能另出一张明细？", "有一件事，你能不能加个目录",
                        "要不要多画一张图", "请问我们可不可以先看样稿？"):
            with self.subTest(message=message):
                row, rank = self.inspect(message)
                self.assertEqual(row["category"], "note")
                self.assertLess(row["priority"], 80)
                self.assertEqual(rank, 90)

    def test_apostrophe_style_does_not_change_a_prohibition_or_its_conflict(self):
        for mark in ("'", "’"):
            with self.subTest(mark=mark):
                project, agent, _ = self.key
                self.key = (project, agent, f"style-{ord(mark)}")
                text = f"Don{mark}t push."
                row, rank = self.inspect(text)
                self.assertTrue(row["hard_stop"])
                self.assertEqual(rank, 130)
                later, _ = self.inspect("Push.")
                self.assertEqual(later["conflict_with_turn"], 1)
                self.assertIn(text, self.db.preview(*self.key).pack.text)
                for message in (f"You mustn{mark}t change settings.",
                                f"We can{mark}t overwrite the release."):
                    _, rank = self.inspect(message)
                    self.assertEqual(rank, 130)

    def test_negative_after_a_noun_or_inside_the_question_remains_protected(self):
        for message in ("性能不能下降。", "查找功能不能删。", "摘要不要发出去。",
                        "你能不能先试一下，不能碰源文件？", "能不能不要自动发布？",
                        "要不要换个方案，禁止离线时清空缓存？", "你能不能不提交？"):
            with self.subTest(message=message):
                row, rank = self.inspect(message)
                self.assertGreaterEqual(row["priority"], 110)
                self.assertEqual(rank, 130)

    def test_a_long_series_of_polite_questions_cannot_displace_a_real_rule(self):
        self.db.record(*self.key, "不要修改数据库。")
        for n in range(20):
            self.db.record(*self.key, f"能不能给第 {n} 张表也加个自适应布局？")
        packet = self.db.pack(*self.key, budget=900, event="compact", include_turn_only=False)
        self.assertEqual(packet.coverage["status"], "partial")
        self.assertEqual(packet.coverage["omitted_required"], 0)
        quotes = [json.loads(line)["quote"] for line in packet.text.splitlines() if line.startswith("{")]
        self.assertIn("不要修改数据库。", quotes)
        self.assertTrue(any("能不能" in quote for quote in quotes))
