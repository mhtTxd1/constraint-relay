"""A v3 ledger may be shared with older hooks after installing a new launcher."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import engine
from constraint_relay.brief import HEADER
from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger, safe_json


class SpanUpgradeTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.home = self.project / "state"
        self.key = self.project, "codex", "same"
        self.workspace = Workspace(self.project, self.home, "codex", 3600)

    def legacy(self, db, *, original_schema=False):
        old = "Use bun."
        # The old extractor retained the header, missed the actual next
        # instruction, and could promote a command inside expanded JSON.
        broken = safe_json({"turn": 1, "quote": "Old notes\nUse bun.\nEnd"}).replace("\\n", "\n")
        pasted = "\r\n".join([HEADER, broken, "Never publish."])
        def old_clauses(body):
            for text in ("Current user/host rules win.", old):
                start = body.index(text)
                slot, value = ("package_manager", "bun") if text == old else (None, None)
                yield start, start + len(text), text, "requirement", slot, value, False
        db.record(*self.key, "Use pnpm.")
        with patch.object(engine, "clauses", old_clauses), patch.object(engine, "needs_reparse", return_value=False):
            db.record(*self.key, pasted)
        if original_schema:
            db.db.execute("DROP TABLE span_versions")
        return pasted

    def check_corrected(self, db):
        view = db.preview(*self.key)
        self.assertIn("Use pnpm.", view.pack.text)
        self.assertNotIn("Use bun.", view.pack.text)
        self.assertIn("Never publish.", view.pack.text)
        self.assertEqual([r["body"] for r in view.rows], ["Use pnpm.", "Never publish."])

    def test_read_only_before_upgrade_then_writable_keeps_sources_and_old_offsets(self):
        with closing(Ledger(self.home)) as db:
            pasted = self.legacy(db, original_schema=True)
            before = db.db.execute("SELECT count(*) FROM snippets").fetchone()[0]
        with Ledger.inspect(self.home) as db:
            self.check_corrected(db)
            self.assertEqual(db.db.total_changes, 0)
        self.assertNotIn("Use bun.", self.workspace.snapshot("same")["brief"])
        self.assertFalse(self.workspace.find("rules win")["matches"])
        self.assertFalse(self.workspace.find("bun")["matches"])
        self.assertEqual(self.workspace.find("Never")["matches"],
                         [dict(session="same", seq=2, body="Never publish.")])
        with closing(Ledger(self.home)) as db:
            self.check_corrected(db)
            handoff = db.restore_for_turn(*self.key, 900, "compact")
            self.assertIn("Never publish.", handoff.text)
            self.assertEqual(db.db.execute("SELECT count(*) FROM snippets").fetchone()[0], before)
            self.assertEqual(db.db.execute("SELECT body FROM sources WHERE seq=2").fetchone()[0], pasted)
            self.assertEqual(handoff.coverage["spans"][-1], [2, pasted.index("Never"), len(pasted)])

    def test_legacy_writers_after_upgrade_and_new_writer_fast_path(self):
        with closing(Ledger(self.home)) as db:
            self.legacy(db)
            self.check_corrected(db)
            self.assertTrue(db.forget(*self.key)["forgot_session"])
            db.record(*self.key, "A short task.\nWork offline.")
            with patch.object(engine, "clauses", side_effect=AssertionError("new spans already indexed")):
                self.assertIn("Work offline.", db.preview(*self.key).pack.text)
            self.assertTrue(db.forget(*self.key)["forgot_session"])
            self.assertFalse(db.db.execute("SELECT 1 FROM span_versions").fetchall())
