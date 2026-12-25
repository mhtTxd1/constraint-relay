"""Invented placeholders only. No commands run and no remote service is used."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import engine
from constraint_relay.brief import HEADER
from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger, redact, safe_json


LEGACY = (
    "Cookie: [REDACTED]; second=DEMO_EXTRA",
    "Cookie: [REDACTED] ; second=DEMO_EXTRA",
    "Authorization: [REDACTED] DEMO_EXTRA",
    'Authorization: [REDACTED] label="DEMO_ONE", response="DEMO_EXTRA"',
    "Authorization: [REDACTED] Credential=DEMO_ONE/test, SignedHeaders=host, Signature=DEMO_EXTRA",
    "Server=example.invalid;PWD=[REDACTED];DEMO_EXTRA};Encrypt=yes",
    "password: [REDACTED]\n  DEMO_EXTRA\n  not a new request",
)


class PrivacyBoundaryTests(unittest.TestCase):
    def test_older_partial_masks_do_not_end_the_scan_early(self):
        for example in (*LEGACY, "Cookie: first=DEMO_ONE ; second=DEMO_EXTRA", "X-Auth: DEMO_EXTRA",
                        "Authorization: Bearer\r\n   DEMO_EXTRA", "PWD=[REDACTED];x}}DEMO_EXTRA};ok=1"):
            with self.subTest(example=example):
                clean = redact(example + "\nNever publish.")
                self.assertNotIn("DEMO_", clean)
                self.assertIn("[REDACTED]", clean)
                self.assertTrue(clean.endswith("\nNever publish."))
                self.assertEqual(redact(clean), clean)

    def test_old_database_is_protected_on_read_without_editing_sources(self):
        with TemporaryDirectory() as root:
            key = root, "codex", "example"
            home = Path(root) / "local"
            with closing(Ledger(home)) as db:
                with patch.object(engine, "redact", lambda text: text):
                    for example in LEGACY:
                        db.record(*key, example)
                db.record(*key, "Never publish.")
                self.assertFalse(db.recall(*key, query="DEMO_")["sources"])
                pack = db.restore_for_turn(*key, 3600, "compact")
                self.assertIn("Never publish.", pack.text)
                self.assertNotIn("DEMO_", pack.text)
                rows = db.db.execute("SELECT body FROM sources ORDER BY seq")
                self.assertEqual([r[0] for r in rows], [*LEGACY, "Never publish."])
            workspace = Workspace(Path(root), home, "codex", 3600)
            self.assertFalse(workspace.find("DEMO_")["matches"])
            self.assertNotIn("DEMO_", str(workspace.snapshot("example")))

    def test_block_values_and_escaped_quotes(self):
        for content in (
            'tool --password "DEMO_ONE DEMO_EXTRA"',
            'tool --user "example:DEMO_EXTRA"',
            'tool --password "space \\"DEMO_EXTRA\\" end"',
            'field: password="DEMO_ONE DEMO_EXTRA"',
        ):
            with self.subTest(content=content):
                pasted = HEADER + "\n" + safe_json({"turn": 4, "quote": content})
                clean = redact(pasted + "\r\nNever publish.")
                self.assertNotIn("DEMO_", clean)
                self.assertIn("[REDACTED]", clean)
                self.assertTrue(clean.endswith("\r\nNever publish."))
                self.assertEqual(redact(clean), clean)
        for newline in ("\n", "\r\n"):
            for mark in ("|-", ">", ">2-", "|+ # note"):
                text = newline.join(["  password: " + mark, "    DEMO_ONE", "", "      DEMO_EXTRA",
                                     "    Use bun.", "  Never publish."])
                clean = redact(text)
                self.assertNotIn("DEMO_", clean)
                self.assertNotIn("Use bun.", clean)
                self.assertIn("[REDACTED]", clean)
                self.assertTrue(clean.endswith(newline + "  Never publish."))
                self.assertEqual(redact(clean), clean)

    def test_long_lists_of_stable_placeholders(self):
        for sample in ("PWD=[REDACTED];", "password: [REDACTED]\r\n"):
            text = sample * 10000
            self.assertEqual(redact(text), text)

    def test_empty_fields_do_not_take_the_next_instruction(self):
        for text in ("DB_PASS=", "Authorization: ApiKey\n", "Authorization: Bearer",
                     'example -H "Authorization: Bearer " https://example.invalid/',
                     HEADER + "\n" + safe_json({"turn": 1, "quote": "Use folder DB_PASS="}),
                     HEADER + "\n" + safe_json({"turn": 1, "quote": "DB_PASS=", "kind": "rule"})):
            with self.subTest(text=text):
                clean = redact(text + "\nNever publish.")
                self.assertTrue(clean.endswith("\nNever publish."), clean)
                self.assertEqual(redact(clean), clean)
                self.assertIn("Never publish.", [row[2] for row in engine.clauses(clean)])
