"""Opt-in quote formatting in local, disposable preference stores."""
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import engine
from constraint_relay.adaptive import ChangedMemory, Profile, update
from constraint_relay.cli import main
from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger, project_key
from constraint_relay.hooks import handle


DEFAULT = dict(mode="adaptive", votes=0, patterns=0)
COMPACT = dict(DEFAULT, quotes="compact")
QUOTE_TABLE = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_quotes'"


class QuotePreferences(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="relay-quotes-")
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "demo"
        self.project.mkdir()
        self.home = Path(tmp.name) / "state"
        self.scope = self.project, "codex"
        self.key = *self.scope, "one"

    def cli(self, *options, reject=False):
        argv = ["constraint-relay", "--home", str(self.home), "preferences",
                "--project", str(self.project), "--agent", "codex", *options]
        out, err = StringIO(), StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(out), redirect_stderr(err):
            if reject:
                with self.assertRaises(SystemExit) as error:
                    main()
                self.assertEqual(error.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                return
            self.assertEqual(main(), 0)
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def test_positional_profile_and_cli_round_trip(self):
        legacy = Profile("classic", "stamp", {}, {}, (), "host")
        self.assertEqual(legacy.quotes, "standard")
        self.assertEqual(legacy.summary(), dict(DEFAULT, mode="classic", assist="host"))
        self.assertEqual(Profile(quotes="compact").summary(), COMPACT)
        self.assertEqual(self.cli(), DEFAULT)
        self.assertFalse(self.home.exists())
        self.assertEqual(self.cli("--quotes", "compact"), COMPACT)
        self.assertEqual(self.cli(), COMPACT)
        self.assertEqual(self.cli("--assist", "host"), dict(COMPACT, assist="host"))
        self.assertEqual(self.cli("--mode", "classic"), dict(COMPACT, mode="classic", assist="host"))
        self.assertEqual(self.cli("--quotes", "standard"), legacy.summary())
        self.assertEqual(self.cli(), legacy.summary())

    def test_cli_rejects_invalid_or_combined_actions_before_initialization(self):
        for options in (("--quotes", "short"), ("--quo", "compact"), ("--quotes", "compact", "--reset"),
                        ("--quotes", "compact", "--mode", "classic"),
                        ("--quotes", "standard", "--assist", "off"),
                        ("--quotes", "compact", "--session", "one"), ("--quotes", "standard", "--turn", "1"),
                        ("--quotes", "compact", "--rate", "more", "--session", "one", "--turn", "1")):
            with self.subTest(options=options):
                self.cli(*options, reject=True)
        self.assertFalse(self.home.exists())

    def test_only_compact_scopes_are_stored_and_feedback_and_forget_are_independent(self):
        others = [(self.project.parent, "codex"), (self.project, "claude"), (self.project, "doubao")]
        with closing(Ledger(self.home)) as ledger:
            turn = ledger.record(*self.key, "Draft a map.")
            ledger.record(*self.scope, "two", "Plan the route.")
            update(ledger, *self.key, "rate", turn=turn, value="more")
            update(ledger, *self.key, "assist", value="host")
            update(ledger, *self.key, "mode", value="classic")
            expected = dict(COMPACT, mode="classic", assist="host")
            self.assertEqual(update(ledger, *self.key, "quotes", value="compact"), dict(expected, votes=1))
            self.assertEqual(update(ledger, *self.key, "reset"), expected)
            ledger.forget(*self.key)
            sid = ledger.session(*self.scope, "two")
            self.assertEqual(ledger.preferences(*self.scope, sid).summary(), expected)
            for scope in others:
                self.assertEqual(ledger.preferences(*scope).quotes, "standard")
                self.assertEqual(update(ledger, *scope, None, "quotes", value="compact"), COMPACT)
            update(ledger, *self.scope, None, "quotes", value="standard")
            rows = {tuple(row) for row in ledger.db.execute("SELECT * FROM memory_quotes")}
            self.assertEqual(rows, {(project_key(path), agent) for path, agent in others})

    def test_old_ledger_reads_restarts_and_ordinary_hooks_do_not_initialize_quotes(self):
        with closing(Ledger(self.home)) as ledger:
            update(ledger, *self.key, "mode", value="classic")
            before = ledger.preferences(*self.scope)
        self.assertEqual(self.cli(), before.summary())
        payload = dict(cwd=str(self.project), session_id="one", turn_id="t", prompt="Draft a map.")
        self.assertFalse(handle("codex", "UserPromptSubmit", payload, self.home))
        self.assertNotIn("quotes", Workspace(self.project, self.home, "codex", 3600).snapshot()["memory"])
        with closing(Ledger(self.home)) as ledger:
            self.assertEqual(ledger.preferences(*self.scope), before)
            self.assertIsNone(ledger.db.execute(QUOTE_TABLE).fetchone())
        self.assertEqual(self.cli("--quotes", "compact"), dict(COMPACT, mode="classic"))
        with Ledger.inspect(self.home) as reader:
            after = reader.preferences(*self.scope)
        self.assertNotEqual(before.stamp, after.stamp)
        self.assertFalse(handle("codex", "UserPromptSubmit", payload, self.home))
        with closing(Ledger(self.home)) as ledger:
            self.assertEqual(ledger.preferences(*self.scope), after)
            self.assertEqual(ledger.db.total_changes, 0)

    def test_dashboard_requires_management_and_a_fresh_session_stamp(self):
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*self.key, "Draft a map.")
            ledger.record(*self.scope, "two", "Plan a route.")
        reader = Workspace(self.project, self.home, "codex", 3600)
        editor = Workspace(self.project, self.home, "codex", 3600, manage_memory=True)
        initial = editor.snapshot("one")
        other = editor.snapshot("two")
        change = dict(session="one", op="quotes", value="compact", stamp=initial["memory"]["stamp"])
        with self.assertRaises(PermissionError):
            reader.preferences(change)
        with self.assertRaises(ValueError):
            editor.preferences(dict(change, stamp=""))
        editor.preferences(change)
        fresh = editor.snapshot("one", initial["revision"])
        self.assertEqual(fresh["memory"]["quotes"], "compact")
        self.assertNotEqual(fresh["memory"]["stamp"], change["stamp"])
        self.assertEqual(reader.snapshot("two")["memory"]["quotes"], "compact")
        with self.assertRaises(ChangedMemory):
            editor.preferences(dict(change, session="two", value="standard", stamp=other["memory"]["stamp"]))
        with self.assertRaises(ChangedMemory):
            editor.preferences(dict(change, op="assist", value="host"))
        editor.preferences(dict(change, value="standard", stamp=fresh["memory"]["stamp"]))
        final = editor.snapshot("one")
        self.assertNotIn("quotes", final["memory"])
        self.assertNotIn(final["memory"]["stamp"], (change["stamp"], fresh["memory"]["stamp"]))

    def test_empty_workspace_retains_opt_in_and_only_managers_may_edit_defaults(self):
        editor = Workspace(self.project, self.home, "codex", 3600, manage_memory=True)
        reader = Workspace(self.project, self.home, "codex", 3600)
        self.cli("--quotes", "compact")
        memory = editor.snapshot()["memory"]
        self.assertEqual(memory["quotes"], "compact")
        self.assertTrue(memory["editable"])
        self.assertTrue(memory["stamp"])
        self.assertEqual(reader.snapshot()["memory"], dict(COMPACT, editable=False, stamp=""))
        with closing(Ledger(self.home)) as ledger:
            before = ledger.preferences(*self.scope)
            update(ledger, *self.scope, None, "quotes", value="compact")
            self.assertNotEqual(ledger.preferences(*self.scope).stamp, before.stamp)
            ledger.record(*self.key, "Draft a map.")
            self.assertTrue(editor.snapshot()["memory"]["editable"])
            ledger.forget(*self.key)
        fresh = editor.snapshot()["memory"]
        self.assertNotEqual(fresh["stamp"], memory["stamp"])
        self.assertEqual(fresh, dict(memory, stamp=fresh["stamp"]))
        self.assertEqual(reader.snapshot()["memory"], dict(COMPACT, editable=False, stamp=""))

    def test_invalid_actions_and_failed_revision_writes_leave_no_partial_preference(self):
        with closing(Ledger(self.home)) as ledger:
            before = ledger.preferences(*self.scope)
            for value, turn in ((None, None), (True, None), (["compact"], None), ("COMPACT", None),
                                ("compact", 1), ("standard", False)):
                with self.subTest(value=value, turn=turn), self.assertRaises(ValueError):
                    update(ledger, *self.key, "quotes", value=value, turn=turn)
            self.assertEqual(ledger.preferences(*self.scope), before)
            for value in ("compact", "standard"):
                before = ledger.preferences(*self.scope)
                ledger.db.execute("""CREATE TEMP TRIGGER reject_revision BEFORE INSERT ON memory_modes
                                    BEGIN SELECT RAISE(ABORT, 'revision failure'); END""")
                with self.assertRaisesRegex(sqlite3.IntegrityError, "revision failure"):
                    update(ledger, *self.key, "quotes", value=value)
                self.assertFalse(ledger.db.in_transaction)
                self.assertEqual(ledger.preferences(*self.scope), before)
                if value == "compact":
                    self.assertIsNone(ledger.db.execute(QUOTE_TABLE).fetchone())
                ledger.db.execute("DROP TRIGGER reject_revision")
                update(ledger, *self.key, "quotes", value=value)

    def test_mid_handoff_edit_invalidates_the_prepared_profile(self):
        with closing(Ledger(self.home)) as ledger, closing(Ledger(self.home)) as peer:
            ledger.record(*self.key, "Keep the original wording.")
            render = engine.render
            formats = []

            def change_during_render(*args):
                view = render(*args)
                formats.append(view.pack.coverage["memory"].get("quotes", "standard"))
                if len(formats) == 1:
                    update(peer, *self.key, "quotes", value="compact")
                return view

            with patch.object(engine, "render", change_during_render):
                pack = ledger.restore_for_turn(*self.key, 3600, "compact")
            self.assertEqual(formats, ["standard", "compact"])
            self.assertEqual(pack.coverage["memory"]["quotes"], "compact")
            self.assertEqual(ledger.db.execute("SELECT count(*) FROM deliveries").fetchone()[0], 1)
