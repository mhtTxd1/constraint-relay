"""Exercise parallel format assignments through the same history used by hooks."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.engine import Ledger


class ParallelFormats(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.db = Ledger(self.path / "data")
        self.addCleanup(self.db.close)
        self.session = 0

    def history(self, *messages):
        self.session += 1
        self.key = self.path, "codex", str(self.session)
        for message in messages:
            self.db.record(*self.key, message)
        return self.db.preview(*self.key)

    def test_only_the_named_export_changes_and_the_source_is_immutable(self):
        for first, second, change, label in [
            ("报表导出为 CSV。", "存档导出为 CSV。", "只把报表改成 JSON，存档保持不变。", "报表"),
            ("Export the Report as CSV.", "Export the archive as CSV.",
             "Change only the report to JSON, keep the archive unchanged.", "Report"),
            ("Use CSV for the report.", "Use CSV for the archive.",
             "Only switch the archive to JSON and leave the report unchanged.", "archive"),
        ]:
            with self.subTest(change=change):
                original = 2 if label == "archive" else 1
                messages = [first, second, change]
                view = self.history(*messages)
                self.assertEqual(view.rows[original - 1]["replaced_by"], 3)
                self.assertEqual(view.rows[-1]["category"], "change")
                self.assertNotIn("review_turns", view.rows[-1])
                items = [json.loads(s) for s in view.pack.text.splitlines() if s.startswith("{")]
                self.assertEqual([item["quote"] for item in items], [messages[2 - original], change])
                self.assertEqual(items[-1]["subject"], {"turn": original, "quote": label})
                self.assertEqual(self.db.recall(*self.key, turn=original)["sources"][0]["body"],
                                 messages[original - 1])
                self.assertEqual(self.db.preview(*self.key).pack.text, view.pack.text)

    def test_english_variants_and_preserved_source_spans(self):
        for edit in [
            "Change only the report to JSON; keep the archive unchanged.",
            "Switch the report to JSON. Leave the archive as CSV.",
            "Switch only the report to JSON, keeping the archive in CSV.",
            "Use JSON for the report instead.", "Switch to JSON for the report.",
        ]:
            with self.subTest(edit=edit):
                view = self.history("Export the report as CSV.", "Export the archive as CSV.", edit)
                self.assertEqual(view.rows[0]["replaced_by"], 3)
                self.assertTrue(view.rows[1]["included"])
                self.assertEqual(view.rows[2]["subject"], {"turn": 1, "quote": "report"})
                self.assertEqual("".join(r["body"] for r in view.rows[2:] if r["included"]), edit)

    def test_reversal_tracks_the_named_chain_and_only_its_current_value(self):
        for first, second, edit, reverse, label in [
            ("报表导出为 CSV。", "存档导出为 CSV。", "把报表从 CSV 改为 JSON。", "报表改回 CSV。", "报表"),
            ("Report format: CSV.", "Archive format: CSV.", "Switch the report from CSV to JSON.",
             "Change the report back to CSV.", "Report format"),
        ]:
            with self.subTest(edit=edit):
                rows = self.history(first, second, edit, reverse, "Replace JSON with XML.").rows
                self.assertEqual([r.get("replaced_by") for r in rows], [3, None, 4, None, None])
                for row in rows[2:4]:
                    self.assertEqual(row["subject"], {"turn": 1, "quote": label})
                self.assertNotIn("subject", rows[-1])
                self.assertNotIn("review_turns", rows[-1])

    def test_exact_label_with_no_old_value(self):
        for a, b, edit, label in [
            ("交付格式使用 PDF。", "输出格式使用 PDF。", "交付格式改为 Markdown。", "交付格式"),
            ("订单格式使用 CSV。", "报告格式使用 CSV。", "把订单格式改成 JSON。", "订单格式"),
            ("Output Format: PDF.", "Report format: PDF.", "Change the output format to HTML.", "Output Format"),
        ]:
            with self.subTest(edit=edit):
                rows = self.history(a, b, edit).rows
                self.assertEqual([r["state"] for r in rows], ["retired", "active", "active"])
                self.assertEqual(rows[-1]["subject"], {"turn": 1, "quote": label})

    def test_implicit_switch_cannot_skip_a_competing_format(self):
        for other in [
            "The archive must stay CSV.", "Use CSV only in web/.", "You may export the archive as CSV.",
            "If approved, export CSV.", "Never upload CSV.", "仅在前端使用 CSV。", "必须保留 CSV。",
            "Archive format: CSV.", "Export CSV and keep all headers.", "Export CSV. Write a guide.",
        ]:
            for messages in [(other, "Output format: PDF."), ("Output format: PDF.", other)]:
                with self.subTest(messages=messages):
                    rows = self.history(*messages, "Actually, use Markdown.").rows
                    self.assertTrue(all(r["included"] for r in rows))
                    self.assertNotIn("subject", rows[-1])
        rows = self.history("报表导出为CSV。", "报表导出为CSV先暂停。", "输出格式使用 PDF。", "改用 Markdown。").rows
        self.assertEqual(rows[0]["paused_by"], 2)
        self.assertTrue(all(r["included"] for r in rows))
        self.assertNotIn("subject", rows[-1])

    def test_scoped_reversal_repeats_the_retention_request(self):
        rows = self.history("报表导出为 CSV。", "存档导出为 CSV。", "只把报表改成 JSON，存档保持不变。",
                            "把报表改回 CSV，存档保持不变。").rows
        self.assertEqual([r.get("replaced_by") for r in rows], [3, None, 4, None])
        self.assertEqual(rows[-1]["subject"], {"turn": 1, "quote": "报表"})

    def test_retained_name_does_not_become_a_second_target(self):
        rows = self.history("报表导出为 CSV。", "存档导出为 CSV。", "只把报表改成 JSON，存档保持不变。",
                            "把存档改成 XML。").rows
        self.assertEqual([r.get("replaced_by") for r in rows], [3, 4, None, None])
        self.assertEqual(rows[-1]["subject"], {"turn": 2, "quote": "存档"})

    def test_retained_instructions_cannot_be_retired_with_the_format(self):
        for change in ["Replace CSV with JSON, keep headings.", "把 CSV 改成 JSON，保留表头。"]:
            with self.subTest(change=change):
                rows = self.history("Report format: CSV.", change, "Change the report to XML.").rows
                self.assertTrue(rows[1]["included"])
                self.assertNotIn("subject", rows[-1])

    def test_value_replacement_cannot_drop_the_item_it_also_preserves(self):
        for source, edit in [
            ("Export the report as CSV.", "Replace CSV with JSON, keep the report unchanged."),
            ("Archive format: CSV.", "Replace CSV with JSON, keep the archive as is."),
            ("报表导出为 CSV。", "把 CSV 改成 JSON，保留报表格式。"),
            ("Export the report as CSV.", "Change the report to JSON, keep the format unchanged."),
            ("报表导出为 CSV。", "把报表改成 JSON，格式不变。"),
        ]:
            with self.subTest(edit=edit):
                rows = self.history(source, edit).rows
                self.assertTrue(all(r["included"] and "subject" not in r for r in rows))

    def test_scope_guards_do_not_need_to_repeat_both_the_name_and_value(self):
        for source, guard, edit in [
            ("Export the report as CSV.", "Do not change the report.", "Change the report to JSON."),
            ("Export the report as CSV.", "Only use CSV.", "Change the report to JSON."),
            ("Export the report as CSV.", "Do not use JSON.", "Change the report to JSON."),
            ("Export the report as CSV.", "If approved, use JSON.", "Change the report to JSON."),
            ("报表导出为 CSV。", "未经批准禁止改动报表格式。", "把报表改成 JSON。"),
            ("报表导出为 CSV。", "只允许使用 CSV。", "把报表改成 JSON。"),
        ]:
            for prior in ((source, guard), (guard, source)):
                with self.subTest(prior=prior):
                    rows = self.history(*prior, edit).rows
                    self.assertTrue(all(r["included"] and "subject" not in r for r in rows))
                    self.assertNotIn("review_turns", rows[-1])

    def test_unrelated_change_can_still_mention_a_format(self):
        for source, edit, label in [
            ("Theme is light.", "Replace light with dark, keep JSON output.", "Theme"),
            ("主题使用浅色。", "把浅色改成深色，保留 JSON 输出。", "主题"),
        ]:
            with self.subTest(edit=edit):
                rows = self.history(source, edit).rows
                self.assertEqual(rows[0]["replaced_by"], 2)
                self.assertEqual(rows[1]["subject"], {"turn": 1, "quote": label})

    def test_later_edits_cannot_silently_resolve_an_earlier_ambiguous_change(self):
        for messages in [
            ("Export the report as CSV.", "Export the archive as CSV.", "Replace CSV with JSON.",
             "Change the report to PDF.", "Replace CSV with XML."),
            ("报表导出为 CSV。", "存档导出为 CSV。", "把 CSV 改成 JSON。",
             "把报表改成 PDF。", "把 CSV 改成 XML。"),
        ]:
            with self.subTest(messages=messages):
                rows = self.history(*messages).rows
                self.assertEqual(rows[2]["review_turns"], [1, 2])
                self.assertTrue(all(r["included"] and "subject" not in r for r in rows))

    def test_cannot_discard_a_second_goal_or_a_boundary(self):
        for source in [
            "报表导出为 CSV，并保留表头。", "报表导出为 CSV。不要推送。", "报表和存档导出为 CSV。",
            "如果审批通过，报表导出为 CSV。", "允许报表导出为 CSV。", "报表只能导出为 CSV。",
            "报表导出为 CSV 后发布。", "不要把报表导出为 CSV。", "先写报表。",
        ]:
            with self.subTest(source=source):
                view = self.history(source, "存档导出为 CSV。", "把报表改成 JSON。")
                self.assertTrue(all(r["included"] for r in view.rows))
                self.assertNotIn("subject", view.rows[-1])
                self.assertEqual("".join(r["body"] for r in view.rows if r["seq"] == 1), source)

    def test_no_edit_on_unsupported_scope_or_contradictory_retention(self):
        for edit in [
            "Change the report to JSON if approved.", "Do not change the report to JSON.",
            "Change the report to JSON. Never deploy.", "Change only the report to JSON for web/.",
            "Change the report to JSON, keep the archive as PDF.", "Change the report to JSON or XML.",
            "Change the report to JSON, leave the report format unchanged.", "Change the format to JSON.",
            "Change the report and archive to JSON.", "May I change the report to JSON?",
            "Replace report with JSON after approval.", "Change the report to JSON, keep the archive safe.",
        ]:
            with self.subTest(edit=edit):
                rows = self.history("Export the report as CSV.", "Export the archive as CSV.", edit).rows
                self.assertTrue(all(r["included"] and "subject" not in r for r in rows))

    def test_unresolved_or_qualified_edit_cannot_fall_back_to_word_replacement(self):
        for edit in [
            "把报表改成 JSON，如果获得批准。", "把报表改成 JSON 或 XML。", "把报表改成 JSON。不要部署。",
            "把报表改成 JSON，允许推送。", "把报表改成 JSON，报表保持不变。",
            "把报表从 PDF 改成 JSON。", "只把报表改成 JSON 吗？", "把存档改成 JSON。",
            "把报表和存档改为 JSON。", "把报表改成 JSON，存档改成 XML。",
        ]:
            with self.subTest(edit=edit):
                rows = self.history("报表导出为 CSV。", edit).rows
                self.assertTrue(all(r["included"] and "subject" not in r for r in rows))

    def test_duplicate_or_scoped_names_are_not_unique(self):
        for other in ["报表导出为 CSV。", "报表导出为 PDF。", "如果批准，报表导出为 CSV。",
                      "仅在前端把报表导出为 CSV。", "报表导出为 CSV，并附上签名。", "报表输出格式使用 CSV。"]:
            with self.subTest(other=other):
                rows = self.history("报表导出为 CSV。", other, "把报表改成 JSON。").rows
                self.assertTrue(all(r["included"] for r in rows))
                self.assertNotIn("subject", rows[-1])
