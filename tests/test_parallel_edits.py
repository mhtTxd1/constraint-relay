"""Exercise parallel choices through the same history used by hooks."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.continuity import reconcile
from constraint_relay.engine import Ledger, clauses, package_scope, scope_contains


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

    def test_exact_project_names_survive_parallel_edits_and_final_decisions(self):
        for first, other, change, final, label in [
            ("Use SVG for the Header Icons.", "Use SVG for the footer icons.",
             "Change just the header icons to PNG.", "Final decision, use WebP for the header icons.", "Header Icons"),
            ("Write the tax calculator in Python.", "Write the tax calculator tests in Python.",
             "Switch the tax calculator from Python to Rust.", "Switch the tax calculator back to Python.", "tax calculator"),
            ("Use pytest for the loader tests.", "Use pytest for the writer tests.",
             "Switch the loader tests to unittest.", "Final decision, use pytest for the loader tests.", "loader tests"),
            ("Use React for the metrics view.", "Use React for the metrics view tests.",
             "Switch to Vue for the metrics view.", "Use Svelte for the metrics view instead.", "metrics view"),
            ("用 Python 编写数据清洗器。", "用 Python 编写数据检查器。",
             "把数据清洗器从 Python 改为 Go。", "最终决定数据清洗器用 Rust。", "数据清洗器"),
            ("将季度明细保存为 JSON。", "将月度明细也保存为 JSON。",
             "只把季度明细的格式改成 CSV。", "季度明细改回 JSON。", "季度明细"),
            ("月报导出用 HTML。", "周报导出用 HTML。",
             "月报导出改为纯文本。", "最终决定月报导出为 Markdown。", "月报导出"),
        ]:
            with self.subTest(first=first):
                view = self.history(first, other, "Never deploy.", change, final)
                self.assertEqual([r.get("replaced_by") for r in view.rows], [4, None, None, 5, None])
                for r in view.rows[3:]:
                    self.assertEqual(r["subject"], {"turn": 1, "quote": label})
                self.assertEqual([r["body"] for r in view.rows if r["included"]], [other, "Never deploy.", final])
                self.assertEqual(self.db.recall(*self.key, turn=1)["sources"][0]["body"], first)
                self.assertEqual(self.db.preview(*self.key).pack.text, view.pack.text)

    def test_independent_sentence_keeps_its_original_offsets(self):
        for first, sibling, change in [
            ("Render the badge as PNG. ", "Add a link to the sidebar.", "Switch the badge to SVG."),
            ("侧栏背景用白色。", "给菜单加一个关闭按钮。", "侧栏背景改成蓝色。"),
        ]:
            with self.subTest(first=first):
                rows = self.history(first + sibling, change).rows
                self.assertEqual(rows[0].get("replaced_by"), 2)
                self.assertEqual([r["body"] for r in rows if r["included"]], [sibling, change])
                self.assertEqual(rows[1]["start"], len(first))

    def test_explicit_withdrawal_must_name_the_live_choice_and_stays_visible(self):
        first = "用 SQLite 存浏览记录。"
        other = "用 SQLite 存收藏记录。"
        change = "浏览记录改成用内存存储，取消原来的 SQLite 方案。"
        rows = self.history(first, other, change, "浏览记录改用 Redis。").rows
        self.assertEqual([r.get("replaced_by") for r in rows], [3, None, None, None])
        self.assertEqual(rows[2]["subject"], {"turn": 1, "quote": "浏览记录"})
        rows = self.history(first, other, change.replace("SQLite", "Redis")).rows
        self.assertTrue(all(r["included"] and "subject" not in r for r in rows))

    def test_unscoped_swap_preserves_all_alternatives_for_review(self):
        for messages in [
            ("Use Redis for the search cache.", "Use Redis for the job queue too.", "Swap Redis for an in-memory store."),
            ("接口说明用 YAML。", "部署清单也用 YAML。", "把 YAML 换成 TOML 吧。"),
            ("Use SQLite for the indexer.", "Use SQLite for the catalog.", "Replace SQLite with Redis."),
            ("用 SQLite 存收藏记录。", "用 SQLite 存观看历史。", "把 SQLite 改成 Redis。"),
            ("Use React for the sidebar.", "Use React for the sidebar.", "Switch the sidebar to Vue."),
        ]:
            with self.subTest(edit=messages[-1]):
                view = self.history(*messages)
                self.assertTrue(all(r["included"] and "subject" not in r for r in view.rows))
                self.assertEqual(view.rows[-1].get("review_turns"), [1, 2])
                self.assertEqual(view.pack.coverage.get("host_review_turns"), [3])

    def test_unknown_pair_is_for_review_and_a_veto_cannot_spill_into_another_subject(self):
        rows = self.history("Use Figma for the diagrams.", "Use Figma for the toolbar.",
                            "Switch the diagrams to Inkscape.").rows
        self.assertEqual(rows[-1]["review_turns"], [1])
        self.assertTrue(all(r["included"] and "subject" not in r for r in rows))
        rows = self.history("Use React for the widget 1.", "Use React for the widget 10.",
                            "Never change the widget 10.", "Never deploy service 1.",
                            "Only change the widget 10 to Vue.", "Change the widget 1 to Vue.").rows
        self.assertEqual([r.get("replaced_by") for r in rows], [6, None, None, None, None, None])

    def test_never_infer_a_choice_from_a_guard_scope_or_mixed_request(self):
        for first, change in [
            ("Use Redis for the search cache only in staging.", "Switch the search cache to SQLite."),
            ("You may use Ruby for the importer.", "Switch the importer from Ruby to Python."),
            ("Write the importer in Ruby if approved.", "Switch the importer to Python."),
            ("Write the importer in Ruby and keep tests offline.", "Switch the importer to Python."),
            ("Use React for the dashboard and sidebar.", "Change the dashboard and sidebar to Vue."),
            ("Use React for the dashboard.", "Switch the dashboard to Vue after approval."),
            ("Use React for the dashboard.", "Switch the dashboard to Vue. Publish it."),
            ("Use React for the dashboard.", "Switch the dashboard from Angular to Vue."),
            ("Use React for the dashboard.", "Switch the dashboard to CSV."),
            ("Use React for the dashboard.", "Switch the dashboard widgets to Vue."),
            ("You may use Redis for the cache.", "Replace Redis with SQLite."),
            ("Keep secrets in the vault.", "Replace vault with cloud."),
            ("Use Redis for network access.", "Change network access to SQLite."),
            ("Render the cover as PNG. Never upload it.", "Switch the cover to JPEG."),
            ("允许用 SQLite 存收藏记录。", "把收藏记录改用 Redis。"),
            ("仅在本地用 SQLite 存浏览记录。", "把浏览记录改成 Redis。"),
            ("侧栏背景用蓝色，按钮也用蓝色。", "把侧栏背景改成白色。"),
            ("把订单流水保存为 JSON。", "把订单流水改成 CSV，如果获批。"),
            ("启动参数用 JSON。", "把启动参数改成 YAML 并推送。"),
        ]:
            with self.subTest(first=first, change=change):
                rows = self.history(first, change).rows
                self.assertTrue(all(r["included"] and "subject" not in r for r in rows))

    def test_vetoes_ambiguity_and_current_value_are_respected(self):
        for rule in ("Do not change the loader tests.", "Never use MSTest.", "Keep the loader tests unchanged.",
                     "Don’t touch the loader tests.", "Pause the loader tests.", "The loader tests are locked.",
                     "If approved, use NUnit for the loader tests.", "Use NUnit for the loader tests in prod/."):
            with self.subTest(rule=rule):
                rows = self.history("Use NUnit for the loader tests.", rule, "Switch the loader tests to MSTest.").rows
                self.assertTrue(all(r["included"] and "subject" not in r for r in rows))
        rows = self.history("Use NUnit for the loader tests.", "Don't change the loader itself.",
                            "Switch the loader tests to MSTest.", "Switch the loader tests from NUnit to xUnit.").rows
        self.assertEqual([r.get("replaced_by") for r in rows], [3, None, None, None])
        rows = self.history("用 SQLite 存搜索记录。", "搜索记录别动。", "把搜索记录改为 Redis。").rows
        self.assertTrue(all(r["included"] and "subject" not in r for r in rows))
        rows = self.history("Render the badge as PNG.", "Switch the badge from PNG to WebP.",
                            "Output format: PNG.", "Replace PNG with HTML.").rows
        self.assertEqual(rows[-1]["subject"], {"turn": 3, "quote": "Output format"})

    def test_ten_thousand_turns_preserve_early_veto_and_exact_subjects(self):
        # Exercise the replay without timing the disk or making 10,000 commits.
        messages = (["Never change the widget 0."] + [f"Never deploy service {i}." for i in range(4999)]
                    + [f"Use React for the widget {i}." for i in range(2500)]
                    + [f"Change the widget {i} to Vue." for i in range(2500)])
        sources, rows = [], []
        for seq, body in enumerate(messages, 1):
            sources.append(dict(seq=seq, body=body))
            for start, stop, text, kind, slot, value, temp in clauses(body):
                rows.append(dict(seq=seq, body=text, start=start, stop=stop, kind=kind,
                                 slot=slot, value=value, turn_only=temp))
        reconcile(sources, rows, False, None, package_scope, scope_contains)
        self.assertEqual(rows[5000]["state"], "active")
        self.assertNotIn("subject", rows[7500])
        self.assertEqual(sum(r["state"] == "retired" for r in rows), 2499)
        for i in range(1, 2500):
            self.assertEqual(rows[7500 + i]["subject"], {"turn": 5001 + i, "quote": f"widget {i}"})
