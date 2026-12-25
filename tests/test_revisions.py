import json
from pathlib import Path
import tempfile
import unittest

from constraint_relay.engine import Ledger


class FormatRevisions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.db = Ledger(self.path / "state")
        self.addCleanup(self.db.close)

    def history(self, *messages, session="s"):
        self.key = self.path, "codex", session
        for message in messages:
            self.db.record(*self.key, message)
        return self.db.preview(*self.key).rows

    def test_implicit_change_preserves_exact_source_and_other_rules(self):
        first = "交付格式使用 PDF。"
        last = "算了，还是用 Markdown 吧。"
        rows = self.history(first, "全程不要修改源代码。", last, "继续")
        self.assertEqual([r["state"] for r in rows], ["retired", "active", "active", "continuation"])
        self.assertEqual(rows[0]["replaced_by"], 3)
        self.assertEqual(rows[2]["subject"], {"turn": 1, "quote": "交付格式"})
        self.assertEqual(rows[2]["category"], "change")
        self.assertFalse(any("review_turns" in r for r in rows))
        pack = self.db.restore_for_turn(*self.key, 3600, "compact")
        self.assertNotIn("PDF", pack.text)
        item = json.loads(pack.text.splitlines()[-1])
        self.assertEqual(item["quote"], last)
        self.assertEqual(item["subject"], rows[2]["subject"])
        self.assertEqual(self.db.recall(*self.key, turn=1)["sources"][0]["body"], first)
        self.assertEqual(self.db.preview(*self.key).pack.text, pack.text)

    def test_mixed_chain_carries_first_label_through_reversal(self):
        rows = self.history("Never deploy.", "Output Format: PDF.", "Actually, use Markdown instead.",
                            "把 Markdown 改成 HTML。", "还是用 CSV 吧。", "Replace CSV with XML.",
                            "Switch to PDF.", "Use JSON instead.")
        for turn, row in enumerate(rows[1:-1], 2):
            self.assertEqual(row["state"], "retired")
            self.assertEqual(row["replaced_by"], turn + 1)
        for row in rows[2:]:
            self.assertEqual(row["subject"], {"turn": 2, "quote": "Output Format"})
            self.assertNotIn("review_turns", row)
        self.assertEqual([r["seq"] for r in rows if r["included"]], [1, 8])

    def test_ambiguous_changes_mark_only_the_new_row(self):
        cases = [
            (["先写文档，输出成 PDF 就行。", "全程不要修改源代码。", "算了，还是用 Markdown 吧。"], [1]),
            (["生成 CSV 报表。", "存档也要输出 CSV。", "把 CSV 改为 JSON。"], [1, 2]),
            (["Report format: PDF.", "Export as CSV.", "Actually, use Markdown."], [1, 2]),
            (["Export as PDF. Write the guide.", "Use Markdown instead."], [1]),
            (["Export CSV and keep headings.", "Replace CSV with JSON."], [1]),
            (["导出 CSV。输出 CSV。", "把 CSV 改为 XML。"], [1]),
        ]
        for messages, turns in cases:
            with self.subTest(messages=messages):
                rows = self.history(*messages, session=messages[0])
                self.assertTrue(all(r["state"] == "active" for r in rows))
                self.assertFalse(any("review_turns" in r for r in rows[:-1]))
                self.assertEqual(rows[-1]["review_turns"], turns)
                self.assertEqual(rows[-1]["category"], "change")
                self.assertNotIn("subject", rows[-1])

    def test_never_truncate_competing_turns(self):
        for edit in ("Replace CSV with JSON.", "Actually, use Markdown."):
            for count in (4, 5):
                with self.subTest(edit=edit, count=count):
                    rows = self.history(*(["Export as CSV."] * count), edit, session=edit + str(count))
                    self.assertTrue(all(r["state"] == "active" for r in rows))
                    self.assertEqual(rows[-1]["category"], "change")
                    if count == 4:
                        self.assertEqual(rows[-1]["review_turns"], [1, 2, 3, 4])
                    else:
                        self.assertNotIn("review_turns", rows[-1])

    def test_explicit_edit_uses_only_the_current_value(self):
        rows = self.history("Export as PDF.", "Actually, use Markdown.", "Replace Markdown with CSV.",
                            "Report format: Markdown.", "Replace Markdown with HTML.")
        self.assertEqual([r["seq"] for r in rows if r["included"]], [3, 5])
        self.assertEqual(rows[2]["subject"], {"turn": 1, "quote": "Export"})
        self.assertEqual(rows[4]["subject"], {"turn": 4, "quote": "Report format"})

    def test_file_extension_does_not_compete_with_an_output_format(self):
        rows = self.history("Write README.md.", "Use PDF for the Output Format.",
                            "On second thought, use Markdown.", "Use CSV instead of Markdown.")
        self.assertEqual([r["seq"] for r in rows if r["included"]], [1, 4])
        self.assertEqual(rows[-1]["subject"], {"turn": 2, "quote": "Output Format"})

    def test_ambiguous_chain_cannot_acquire_an_invented_subject(self):
        rows = self.history("先写文档，输出成 PDF 就行。", "算了，还是用 Markdown 吧。", "把 Markdown 改为 XML。")
        self.assertTrue(all(r["state"] == "active" and "subject" not in r for r in rows))
        self.assertEqual(rows[1]["review_turns"], [1])
        self.assertEqual(rows[2]["review_turns"], [2])

    def test_permissions_and_constraints_are_never_targets(self):
        for edit in ("Replace PDF with JSON.", "Actually, use Markdown."):
            rows = self.history("You may publish the PDF.", "必须使用 PDF。", "允许提交 PDF。",
                                "Never upload the PDF.", edit, session=edit)
            self.assertTrue(all(r["state"] == "active" for r in rows))
            self.assertNotIn("subject", rows[-1])
            self.assertNotIn("review_turns", rows[-1])

    def test_no_change_from_questions_examples_or_qualified_edits(self):
        for edit in ("还是用 Markdown 吧？", "Use Markdown instead?", "“算了，还是用 Markdown 吧。”",
                     "If approved, use Markdown instead.", "Use Markdown.", "Actually, use Markdown and HTML.",
                     "Replace PDF with HTML if approved.", "先问我。算了，还是用 Markdown 吧。",
                     "把 PDF 改成 JSON，保留 PDF。", "仅这次改用 Markdown。"):
            with self.subTest(edit=edit):
                rows = self.history("交付格式使用 PDF。", edit, session=edit)
                self.assertTrue(rows[0]["included"])
                self.assertFalse(any("review_turns" in r or "subject" in r for r in rows))

    def test_non_format_edits_keep_existing_behavior(self):
        rows = self.history("Theme is light.", "Replace light with dark.", "Actually, use Markdown.")
        self.assertEqual(rows[0]["replaced_by"], 2)
        self.assertEqual(rows[1]["subject"], {"turn": 1, "quote": "Theme"})
        self.assertTrue(rows[1]["included"])
        self.assertNotIn("review_turns", rows[2])
