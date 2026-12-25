"""Host assist settings in disposable ledgers, with no host or network access."""
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from constraint_relay.adaptive import ChangedMemory, Profile, session_stamp, update
from constraint_relay.cli import main
from constraint_relay.engine import Ledger, project_key


DEFAULT = dict(mode="adaptive", votes=0, patterns=0)
ENABLED = dict(DEFAULT, assist="host")


class AssistPreferences(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "sample project"
        self.home = Path(tmp.name) / "state"
        self.scope = self.project, "codex"

    def cli(self, *options, agent="codex", reject=False):
        args = ["constraint-relay", "--home", str(self.home), "preferences",
                "--project", str(self.project), "--agent", agent, *options]
        out, err = StringIO(), StringIO()
        with patch.object(sys, "argv", args), redirect_stdout(out), redirect_stderr(err):
            if reject:
                with self.assertRaises(SystemExit) as failure:
                    main()
                self.assertEqual(failure.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                return
            self.assertEqual(main(), 0)
        return json.loads(out.getvalue())

    def test_default_and_cli_round_trip_preserve_legacy_json(self):
        self.assertEqual(Profile(), Profile(assist="off"))
        self.assertEqual(Profile().summary(), DEFAULT)
        self.assertEqual(Profile(assist="host").summary(), ENABLED)
        self.assertEqual(self.cli(), DEFAULT)
        self.assertFalse(self.home.exists())
        self.assertEqual(self.cli("--assist", "host"), ENABLED)
        self.assertEqual(self.cli(), ENABLED)
        self.assertEqual(self.cli("--mode", "classic"), dict(ENABLED, mode="classic"))
        self.assertEqual(self.cli("--assist", "off"), dict(DEFAULT, mode="classic"))
        self.assertEqual(self.cli(), dict(DEFAULT, mode="classic"))

    def test_cli_rejects_invalid_combinations_before_creating_a_ledger(self):
        for args in (("--assist", "on"), ("--assi", "host"), ("--assist", "host", "--session", "a"),
                     ("--assist", "off", "--turn", "1"), ("--assist", "off", "--mode", "classic"),
                     ("--assist", "host", "--reset"), ("--assist", "host", "--rate", "more",
                                                       "--session", "a", "--turn", "1")):
            with self.subTest(args=args):
                self.cli(*args, reject=True)
        self.cli("--assist", "host", agent="doubao", reject=True)
        self.assertFalse(self.home.exists())
        self.assertEqual(self.cli("--assist", "off", agent="doubao"), DEFAULT)

    def test_only_enabled_project_agent_pairs_are_stored_and_shared_across_sessions(self):
        other_project = self.project.parent / "other", "codex"
        other_agent = self.project, "claude"
        with closing(Ledger(self.home)) as ledger:
            for session in ("one", "two"):
                ledger.record(*self.scope, session, "Draw a map.")
            for _ in range(2):
                self.assertEqual(update(ledger, *self.scope, "one", "assist", value="host"), ENABLED)
            sid = ledger.session(*self.scope, "two")
            self.assertEqual(ledger.preferences(*self.scope, sid).assist, "host")
            for scope in (other_project, other_agent):
                self.assertEqual(ledger.preferences(*scope).assist, "off")
                update(ledger, *scope, None, "assist", value="host")
            update(ledger, *self.scope, None, "assist", value="off")
            rows = {tuple(row) for row in ledger.db.execute("SELECT * FROM memory_assist")}
            self.assertEqual(rows, {(project_key(p), a) for p, a in (other_project, other_agent)})

    def test_feedback_mode_and_assist_are_independent(self):
        key = *self.scope, "one"
        with closing(Ledger(self.home)) as ledger:
            turn = ledger.record(*key, "Draft a map.")
            update(ledger, *key, "rate", value="more", turn=turn)
            rated = update(ledger, *key, "mode", value="classic")
            self.assertEqual(rated, dict(DEFAULT, mode="classic", votes=1))
            self.assertEqual(update(ledger, *key, "assist", value="host"), dict(rated, assist="host"))
            self.assertEqual(update(ledger, *key, "assist", value="off"), rated)
            update(ledger, *key, "assist", value="host")
            self.assertEqual(update(ledger, *key, "reset"), dict(ENABLED, mode="classic"))
            self.assertEqual(update(ledger, *key, "mode", value="adaptive"), ENABLED)

    def test_invalid_actions_preserve_preferences_and_revision(self):
        with closing(Ledger(self.home)) as ledger:
            update(ledger, *self.scope, None, "assist", value="host")
            before = ledger.preferences(*self.scope)
            for value, turn in [(None, None), (True, None), (["host"], None), ("HOST", None),
                                ("classic", None), ("off", 1), ("host", False)]:
                with self.subTest(value=value, turn=turn), self.assertRaises(ValueError):
                    update(ledger, *self.scope, None, "assist", value=value, turn=turn)
            self.assertEqual(ledger.preferences(*self.scope), before)
            doubao = self.project, "doubao"
            original = ledger.preferences(*doubao)
            with self.assertRaisesRegex(ValueError, "capture-only"):
                update(ledger, *doubao, None, "assist", value="host")
            self.assertEqual(ledger.preferences(*doubao), original)

    def test_stamped_edits_expire_across_sessions_and_after_new_input(self):
        key = *self.scope, "one"
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*key, "Plan a route.")
            ledger.record(*self.scope, "two", "Check the map.")
            update(ledger, *key, "mode", value="adaptive")
            sid = ledger.session(*key)

            def stamp():
                return session_stamp(ledger.db, ledger.preferences(*self.scope).stamp, sid)

            old = stamp()
            with closing(Ledger(self.home)) as peer:
                update(peer, *self.scope, "two", "assist", value="host")
            enabled = stamp()
            self.assertNotEqual(old, enabled)
            with self.assertRaises(ChangedMemory):
                update(ledger, *key, "mode", value="classic", stamp=old)
            update(ledger, *key, "assist", value="off", stamp=enabled)
            disabled = stamp()
            self.assertNotIn(disabled, (old, enabled))
            with self.assertRaises(ChangedMemory):
                update(ledger, *key, "assist", value="host", stamp=enabled)
            ledger.record(*key, "Add a legend.")
            with self.assertRaises(ChangedMemory):
                update(ledger, *key, "assist", value="host", stamp=disabled)
            self.assertEqual(ledger.preferences(*self.scope).summary(), DEFAULT)

    def test_failed_revision_write_rolls_back_both_directions(self):
        with closing(Ledger(self.home)) as ledger:
            for initial, target in (("off", "host"), ("host", "off")):
                update(ledger, *self.scope, None, "assist", value=initial)
                before = ledger.preferences(*self.scope)
                ledger.db.execute("""CREATE TEMP TRIGGER reject_revision AFTER UPDATE ON memory_modes
                                     BEGIN SELECT RAISE(ABORT, 'revision failure'); END""")
                with self.assertRaisesRegex(sqlite3.IntegrityError, "revision failure"):
                    update(ledger, *self.scope, None, "assist", value=target)
                self.assertFalse(ledger.db.in_transaction)
                self.assertEqual(ledger.preferences(*self.scope), before)
                ledger.db.execute("DROP TRIGGER reject_revision")

    def test_read_only_legacy_ledger_keeps_mode_and_stamp_without_migration(self):
        with closing(Ledger(self.home)) as ledger:
            update(ledger, *self.scope, None, "mode", value="classic")
            before = ledger.preferences(*self.scope)
            ledger.db.execute("DROP TABLE memory_assist")
        self.assertEqual(self.cli(), dict(DEFAULT, mode="classic"))
        with Ledger.inspect(self.home) as reader:
            self.assertEqual(reader.preferences(*self.scope), before)
            self.assertIsNone(reader.db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_assist'").fetchone())
        self.assertEqual(self.cli("--assist", "host"), dict(ENABLED, mode="classic"))
