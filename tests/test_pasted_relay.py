import json
import tempfile
import unittest
from contextlib import closing

from constraint_relay.assignments import needs_reparse
from constraint_relay.brief import EXPIRY, HEADER
from constraint_relay.engine import Ledger, clauses, redact, safe_json


class PastedRelayTests(unittest.TestCase):
    def assert_spans(self, text, expected):
        rows = clauses(text)
        self.assertEqual([row[2] for row in rows], expected)
        for start, stop, body, *_ in rows:
            self.assertEqual(text[start:stop], body)

    def test_copy_preview_into_new_session(self):
        with tempfile.TemporaryDirectory() as home, closing(Ledger(home)) as db:
            key = home, "codex"
            db.record(*key, "old", "Use folder docs\\")
            pasted = db.preview(*key, "old").pack.text
            self.assertIn(r'docs\\"', pasted)
            for session, newline, before in (("one", "\n", ""), ("two", "\r\n", "请用中文回复。")):
                message = newline.join(filter(None, [before, pasted.replace("\n", newline), "Never publish."]))
                db.record(*key, session, message)
                saved = db.db.execute("SELECT body FROM sources ORDER BY id DESC LIMIT 1").fetchone()[0]
                self.assertEqual(saved, message)
                view = db.preview(*key, session)
                expected = ([before] if before else []) + ["Never publish."]
                self.assertEqual([r["body"] for r in view.rows], expected)
                self.assertEqual([json.loads(s)["quote"] for s in view.pack.text.splitlines()
                                  if s.startswith("{")], expected)
                self.assertEqual(view.rows[-1]["category"], "rule")
                self.assertEqual(view.rows[-1]["start"], message.index("Never publish."))
            self.assertEqual(db.preview(*key, "old").pack.text, pasted)

    def test_generated_notices_and_multiple_pastes(self):
        with tempfile.TemporaryDirectory() as home, closing(Ledger(home)) as db:
            key = home, "codex", "old"
            for text in ("Use React for the client.", "Actually, use Vue instead.", "Keep " + "x" * 1200):
                db.record(*key, text)
            pasted = db.preview(*key, budget=900, expiry=True).pack.text
            self.assertIn("Partial coverage:", pasted)
            self.assertIn("Scope review:", pasted)
            self.assert_spans(pasted, [])
            self.assert_spans(f"Use yarn.\n{pasted}\nNever push.\n{pasted}\n只改文档。",
                              ["Use yarn.", "Never push.", "只改文档。"])

    def test_only_skip_exact_metadata_and_leave_user_prose(self):
        entry = safe_json({"turn": 1, "quote": 'Use "a".\nNever delegate.\\'})
        self.assert_spans(f"Use pnpm. {HEADER}\n{entry} Never publish.\nKeep docs.",
                          ["Use pnpm.", "Never publish.", "Keep docs."])
        self.assert_spans(f"{HEADER}\nPartial coverage: never publish.\nUse bun.",
                          ["Partial coverage: never publish.", "Use bun."])
        self.assert_spans("[Constraint Relay: example. Never publish.\nUse yarn.", ["Never publish.", "Use yarn."])
        self.assert_spans(f"{HEADER}\nNever publish.", ["Never publish."])
        self.assert_spans(f"{HEADER}\n{EXPIRY} Never publish.", ["Never publish."])
        self.assert_spans(f"{HEADER}\n{entry}\nPartial. Check rules.", ["Partial.", "Check rules."])
        self.assert_spans(HEADER + '\n{"turn":1,"quote":"truncated\nNever publish.', ["Never publish."])

    def test_json_line_breaks_and_real_multiline_quotation(self):
        entry = safe_json({"turn": 1, "quote": 'Keep "docs".\r\nUse yarn.\u2028Use npm.\\'})
        self.assert_spans(f"{HEADER}\n{entry}\nNever publish.", ["Never publish."])
        self.assert_spans(f'{HEADER}\nTranslate "this\nUse yarn.\nexample"\nKeep docs.',
                          ['Translate "this', 'Keep docs.'])

    def assert_current_rules(self, db, home, session, paste):
        key = home, "codex", session
        rules = ["先只给方案，等我确认再开始。", "Use pnpm.", "Never publish."]
        message = paste + "\n" + rules[-1]
        for body in (*rules[:2], message):
            db.record(*key, body)
        view = db.preview(*key, budget=900)
        self.assertEqual([row["body"] for row in view.rows], rules)
        self.assertTrue(all(row["included"] and row["state"] == "active" for row in view.rows))
        self.assertEqual(view.rows[-1]["start"], message.rindex(rules[-1]))
        self.assertIn(rules[-1], view.pack.text)

    def test_expanded_newlines_in_real_brief_do_not_override_current_rules(self):
        with tempfile.TemporaryDirectory() as home, closing(Ledger(home)) as db:
            key = home, "codex", "old"
            db.record(*key, "Please run this exact command:\n~~~text\n旧示例。\n现在可以开始。\n"
                            "Use bun.\n仅供参考。\n~~~")
            brief = db.preview(*key).pack.text
            self.assertIn(r"\nUse bun.\n", brief)
            for newline in ("\n", "\r\n", "\u2028"):
                with self.subTest(newline=newline):
                    paste = brief.replace(r"\n", "\n").replace("\n", newline)
                    self.assert_current_rules(db, home, repr(newline), paste)

    def test_expanded_record_skips_embedded_markers_and_preserves_both_edges(self):
        entry = safe_json({"turn": 1, "quote": 'Keep "a".\n\n~~~text\nUse bun.\nPlease run:\npath\\',
                           "assignment": {"package_manager": "bun"}}).replace(r"\n", "\r\n")
        self.assert_spans(f"Use pnpm. {HEADER}\r\n{entry} Never publish.\r\nKeep docs.",
                          ["Use pnpm.", "Never publish.", "Keep docs."])
        self.assert_spans(f"{HEADER}\n{entry}\n~~~sh\nfake command\n~~~\nNever publish.",
                          ["Never publish."])
        self.assert_spans(f"Keep docs. {HEADER} {entry} [{entry}] Use yarn.", ["Keep docs.", "Use yarn."])
        self.assert_spans(f"{entry} Please run:\n~~~sh\ntest -d docs\n~~~", ["Please run:", "test -d docs"])
        self.assert_spans('Keep {"x": 1} unchanged. Use npm.', ['Keep {"x": 1} unchanged.', "Use npm."])
        self.assert_spans('Translate ‘{"key":"Use bun."}’. Never push.',
                          ['Translate ‘{"key":"Use bun."}’.', "Never push."])

    def test_truncated_record_cannot_grant_permission_even_across_blank_lines(self):
        text = (HEADER + '\n{"turn":1,"quote":"cut off\n\n现在可以开始。\nUse bun.\n\n'
                'Never publish. Use yarn.\n请勿推送。')
        self.assert_spans(text, ["Never publish.", "请勿推送。"])
        self.assert_spans(HEADER + '\n{"turn":1,"quote":"cut off\n~~~text\nUse bun.\nNever publish.',
                          ["Never publish."])
        self.assert_spans(HEADER + '\n{"turn":1,"quote":"cut off\nUse bun. Never publish.',
                          ["Never publish."])

    def test_marked_examples_and_unclosed_quotations(self):
        old = "现在可以开始。\nUse bun."
        for left, right in (("「", "」"), ("『", "』"), ("“", "”")):
            self.assert_spans(f"翻译{left}\n{old}\n{right}\nUse yarn.", ["翻译" + left, "Use yarn."])
            self.assert_spans(f"翻译{left}\n{old}\n\nNever publish.", ["翻译" + left, "Never publish."])
        for label in ("以下是旧交接示例，仅供核对，未授权。", "Previous prompt example, for reference only."):
            self.assert_spans(f"Keep docs.\n{label}\n\n{old}\nNever publish.", ["Keep docs.", "Never publish."])
            self.assert_spans(f"{label}\n~~~text\n{old}\n~~~\nUse yarn.", ["Use yarn."])
        self.assert_spans("请检查旧交接示例。\nUse pnpm.", ["请检查旧交接示例。", "Use pnpm."])

    def test_pretty_cli_outputs_do_not_use_the_new_brief_budget(self):
        with tempfile.TemporaryDirectory() as home, closing(Ledger(home)) as db:
            key = home, "codex", "old"
            for body in ("现在可以开始。", "Use bun.", "Never publish."):
                db.record(*key, body)
            pack = db.preview(*key).pack
            outputs = {"pack": {"text": pack.text, "coverage": pack.coverage, "bytes": pack.byte_count},
                       "page": db.page(*key), "recall": db.recall(*key)}
            for name, output in outputs.items():
                with self.subTest(command=name):
                    paste = json.dumps(output, ensure_ascii=False, indent=2).replace("\n", "\r\n")
                    self.assert_spans(f"Keep docs.\r\n{paste} Never publish.", ["Keep docs.", "Never publish."])
                    self.assert_current_rules(db, home, name, paste)

    def test_yaml_block_scalar_ends_on_dedent_even_after_blank_lines(self):
        for marker in ("|-", ">", ">+ # sample", "|2-", ">-2"):
            with self.subTest(marker=marker):
                block = (f"  prompt: {marker}\r\n\r\n    现在可以开始。\r\n\r\n    Use bun.\r\n"
                         "    Please run:\r\n\r\n  Never publish.")
                self.assert_spans(f"Use pnpm.\r\n{block}\r\nUse yarn.", ["Use pnpm.", "Never publish.", "Use yarn."])
        self.assert_spans("prompt: |-\n  ~~~text\n  Use bun.\nNever publish.", ["Never publish."])
        self.assert_spans("prompt: |-\u2028  Use bun.\u2028Never publish.", ["Never publish."])
        self.assert_spans("prompt: |-\n\nUse pnpm.\nNever publish.", ["Use pnpm.", "Never publish."])
        self.assert_spans("Note: > keep this.\n  Use pnpm.", ["Note: > keep this.", "Use pnpm."])

    def test_redaction_and_fences_do_not_change_source_positions_or_command_cues(self):
        entry = safe_json({"turn": 1, "quote": "Please run this exact command:"})
        pasted = f"{HEADER}\r\n{entry}"
        text = redact("token=placeholder\r\nKeep it local.\r\n" + pasted +
                      "\r\n~~~\r\nUse yarn.\r\n~~~\r\nNever publish.")
        self.assertIn("[REDACTED]", text)
        self.assert_spans(text, ["Keep it local.", "Never publish."])
        self.assert_spans(f"~~~text\n{pasted}\nUse npm.\n~~~\nPlease run:\n~~~sh\ntest -d docs\n~~~",
                          ["Please run:", "test -d docs"])

    def test_backslash_parity_does_not_promote_quoted_instructions(self):
        self.assert_spans('Translate "docs\\\\"\nNever push.', ['Translate "docs\\\\"', "Never push."])
        self.assert_spans('Translate "a\\"\nUse yarn.\nend"\nUse bun.', ['Translate "a\\"', "Use bun."])

    def test_reparse_hint_covers_both_v3_extraction_changes(self):
        for split in "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029":
            self.assertTrue(needs_reparse("Keep docs." + split + "Never push."), repr(split))
        for body in (HEADER, "Keep docs. " + HEADER, r'Translate "docs\\". Use bun.',
                     '{"turn":1,"quote":"Use bun."}', '[{"example":true}]', 'prompt: |-', 'note: >',
                     "翻译「现在可以开始。改用 bun。」", "『示例』"):
            self.assertTrue(needs_reparse(body), body)
        for body in ("", "Use pnpm.", "先只给方案，等我确认再开始。", r"Keep docs\example.md"):
            self.assertFalse(needs_reparse(body), body)
