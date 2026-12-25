"""Lexical shortcuts must preserve the evidence for a compound question."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from constraint_relay import question


def select(prompt, *texts):
    sources = [dict(id=n, seq=n, body=text) for n, text in enumerate(texts, 1)]
    rows = [dict(seq=s["seq"], source_id=s["id"], body=s["body"], state="active", category="goal")
            for s in sources]
    prefs = SimpleNamespace(votes={}, learned={})
    return question._select(prompt, sources, rows, len(sources), [], prefs, 512)


class QuestionTokens(unittest.TestCase):
    def test_order_and_boundaries_after_folding(self):
        self.assertEqual(list(question._keys("ＬＡＮＴＥＲＮＳ　painted 这里屋顶，灯光颜色。")), [
            "lantern", "paint", "里屋", "屋顶", "灯光", "光颜", "颜色",
            "这里屋", "里屋顶", "灯光颜", "光颜色", ("lanterns", "painted")])
        words = "Echo echo only Foxtrot, 5alps _desk one-field alpha_beta"
        self.assertEqual(list(question._keys(words)), [
            "echo", "echo", "foxtrot", "alps", "desk", "one-field", "alpha_beta",
            ("one-field", "alpha_beta")])

    def test_unicode_and_malformed_boundaries(self):
        self.assertEqual(list(question._keys("“ﬁrst café” 牌号\ud800木架\x00标记１２３４５")),
                         ["first", "caf", "牌号", "木架", "标记", ("first", "caf")])
        for value in (None, b"abc", 42):
            with self.assertRaises(TypeError):
                list(question._keys(value))

    def test_pairs_survive_when_every_stem_is_too_short(self):
        prompt = "What were “Swing Thing” and “Sling Thing”?"
        self.assertEqual(list(question._keys(prompt)), [("swing", "thing"), ("sling", "thing")])
        quotes = ["“ＳＷＩＮＧ Thing”", "「Sling Thing」"]
        text, turns = select(prompt, *quotes, "Swing, Thing. Sling/Thing.")
        self.assertEqual(turns, [1, 2])
        self.assertEqual([json.loads(line)["quote"] for line in text.splitlines()[1:]], quotes)

    def test_substrings_only_admit_candidates_for_exact_matching(self):
        prompt = "What were the lanterns and carrots?"
        with patch.object(question, "_HAN_SEP", wraps=question._HAN_SEP) as han:
            result = select(prompt, "Lantern A.", "Carrot B.",
                            "Lanternlight and carrotsoup.", "无关的花园记录。")
        self.assertEqual(result[1], [1, 2])
        han.split.assert_not_called()

    def test_long_question_keeps_all_terms(self):
        names = " ".join(f"item{i}" for i in range(24))
        prompt = f"What were the {names} and the lanterns and carrots?"
        self.assertEqual(select(prompt, "Lantern A.", "Carrot B.")[1], [1, 2])

    def test_no_overlap_still_allows_a_revision_or_withdrawal_to_veto(self):
        history = ("What were the lanterns and carrots?", "Lantern A.", "Carrot B.")
        self.assertEqual(select(*history, "Skip this.")[1], [1])
        self.assertIsNone(select(*history, "Scratch both."))
