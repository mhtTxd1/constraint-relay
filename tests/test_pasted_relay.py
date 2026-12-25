import json
import tempfile
import unittest
from contextlib import closing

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
