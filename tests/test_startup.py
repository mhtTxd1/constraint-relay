from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from constraint_relay.engine import Ledger


class StartupTests(unittest.TestCase):
    def test_concurrent_fresh_sessions_and_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            for n in range(3):
                home = project / str(n)
                if n == 2:
                    home.mkdir()
                    with closing(sqlite3.connect(home / "ledger.sqlite3")) as db:
                        db.execute("""CREATE TABLE sources(id INTEGER PRIMARY KEY,session_id INTEGER,
                                   seq INTEGER,event_key TEXT,body TEXT,digest TEXT,created REAL,
                                   UNIQUE(session_id,event_key),UNIQUE(session_id,seq))""")
                barrier = Barrier(8)

                def capture(i):
                    barrier.wait(timeout=10)
                    with closing(Ledger(home)) as ledger:
                        return ledger.record(project, "codex", "s", f"Request {i}", f"id-{i}")

                with ThreadPoolExecutor(max_workers=8) as pool:
                    self.assertEqual(sorted(pool.map(capture, range(8))), list(range(1, 9)))
                with closing(Ledger(home)) as ledger:
                    self.assertEqual(ledger.status(project, "codex", "s")["sources"], 8)
                    self.assertEqual(ledger.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_busy_rolls_back_and_retries_with_new_connection(self):
        calls = []
        original = Ledger._initialize

        def interrupted(ledger):
            calls.append(ledger.db)
            if len(calls) == 1:
                ledger.db.executescript("BEGIN IMMEDIATE; CREATE TABLE interrupted(x);")
                raise sqlite3.OperationalError("database is locked")
            original(ledger)

        with tempfile.TemporaryDirectory() as folder, patch.object(Ledger, "_initialize", interrupted):
            with closing(Ledger(folder)) as ledger:
                self.assertEqual(len(calls), 2)
                self.assertIsNot(calls[0], calls[1])
                self.assertIsNone(ledger.db.execute("SELECT 1 FROM sqlite_master WHERE name='interrupted'").fetchone())

    def test_other_errors_are_never_retried(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
                Ledger, "_initialize", side_effect=sqlite3.OperationalError("disk I/O error")) as init:
            with self.assertRaisesRegex(sqlite3.OperationalError, "disk I/O"):
                Ledger(folder)
            init.assert_called_once()
