"""Exercise path parsing and installation against disposable projects only."""
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
from itertools import product
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from constraint_relay import cli, diagnostics, installer, integrations, setup
from constraint_relay.engine import DEFAULT_BUDGET, Ledger
from constraint_relay.hosts import HOSTS, PACKAGED, PROJECT_CONFIGS
from constraint_relay.path_inputs import validate_storage


class StorageInputs(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="relay storage ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "本机 project"
        self.project.mkdir()
        self.home = self.root / "new folder" / "个人 state"
        self.ledger = self.home / "ledger.sqlite3"
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.project)
        default = patch.object(cli, "storage_home", return_value=self.root / "default")
        default.start()
        self.addCleanup(default.stop)

    def tree(self):
        return {p.relative_to(self.root): p.read_bytes() if p.is_file() else None
                for p in self.root.rglob("*")}

    def command(self, *args, error=None):
        out, err = StringIO(), StringIO()
        with (patch.object(sys, "argv", ["relay", *map(str, args)]),
              redirect_stdout(out), redirect_stderr(err)):
            if error:
                with self.assertRaises(SystemExit) as stopped:
                    cli.main()
                self.assertEqual(stopped.exception.code, 2)
                self.assertIn(error, err.getvalue().splitlines()[-1])
                self.assertEqual(out.getvalue(), "")
                return
            self.assertEqual(cli.main(), 0)
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def test_empty_arguments_cannot_rebind_or_remove_hooks_but_dot_is_explicit(self):
        install = ("install", "--agent", "codex", "--project", ".")
        self.command("--home", self.home, *install)
        self.assertEqual(self.command(*install, "--dry-run")["required_options"], ["--home"])
        before = self.tree()
        for blank in ("", "   "):
            self.command("--home", blank, *install, error="--home: path cannot be empty")
            self.command("uninstall", "--agent", "codex", "--project", blank,
                         error="--project: path cannot be empty")
            self.command("bundle", "--output", blank, error="--output: path cannot be empty")
        self.command("forget", "--agent", "codex", "--session", "s", "--project=",
                     error="--project: path cannot be empty")
        self.command("--home", "bad\0name", *install, error="--home: path cannot contain")
        self.assertEqual(self.tree(), before)
        relative = "  state with spaces"
        choice = self.command("--home", relative, *install, "--dry-run")
        self.assertEqual(choice["requested"]["home"], str(self.project / relative))
        self.assertTrue(self.command("--home", ".", *install)["changed"])
        view = self.command("--home", ".", *install, "--dry-run")
        self.assertEqual(view["previous"], [{"home": str(self.project), "budget": 3600}])
        self.assertFalse((self.project / "ledger.sqlite3").exists())

    def test_invalid_storage_fails_before_preview_install_prepare_or_sample_capture(self):
        file = self.root / "ordinary file"
        file.write_bytes(b"keep")
        self.ledger.mkdir(parents=True)
        before = self.tree()
        with patch.object(diagnostics, "_isolated_self_test", side_effect=AssertionError("unexpected sample")):
            for home in (file, file / "missing" / "state", self.home):
                args = ("--home", home)
                error = "ledger.sqlite3" if home == self.home else "--home"
                for agent in PROJECT_CONFIGS:
                    with self.subTest(home=home, install=agent):
                        self.command(*args, "install", "--agent", agent, "--dry-run", error=error)
                        self.command(*args, "install", "--agent", agent, error=error)
                for agent in PACKAGED:
                    with self.subTest(home=home, prepare=agent):
                        self.command(*args, "prepare", "--agent", agent, error=error)
                for agent in HOSTS:
                    with self.subTest(home=home, doctor=agent):
                        self.command(*args, "doctor", "--agent", agent, error=error)
                self.command(*args, "bundle", "--output", self.root / "market", error=error)
        self.assertEqual(self.tree(), before)

    def test_bad_ledger_blocks_upgrade_but_not_uninstall(self):
        args = ("--home", self.home)
        self.command(*args, "install", "--agent", "codex")
        self.command(*args, "prepare", "--agent", "deepseek")
        self.ledger.mkdir()
        before = self.tree()
        for flags in ((), ("--budget", 1800)):
            self.command(*args, "prepare", "--agent", "deepseek", "--upgrade", *flags, error="ledger.sqlite3")
        self.assertEqual(self.tree(), before)
        self.assertTrue(self.command(*args, "uninstall", "--agent", "codex")["changed"])
        self.assertTrue(self.ledger.is_dir())

    def test_implicit_upgrade_cannot_overwrite_a_concurrent_budget_change(self):
        previous = integrations.previous_package
        for agent, initial in product(("deepseek", "doubao"), (None, 1850)):
            with self.subTest(agent=agent, initial=initial):
                home = self.home / str(initial)
                args = ("--home", home, "prepare", "--agent", agent, "--project", ".", "--upgrade")
                if initial is not None:
                    first = self.command(*args)
                    self.assertEqual((first["budget"], first["backup"]), (DEFAULT_BUDGET, None))
                after = {}

                def competing_upgrade(*params):
                    snapshot = previous(*params)
                    self.assertEqual(snapshot.budget if snapshot else None, initial)
                    integrations.prepare(*params, 2350, upgrade=True)
                    after.update(self.tree())
                    return snapshot

                with patch.object(integrations, "previous_package", side_effect=competing_upgrade) as review:
                    if initial is not None:
                        self.assertEqual(self.command(*args, "--budget", initial)["budget"], initial)
                        review.assert_not_called()
                    self.command(*args, error="changed")
                    review.assert_called_once()
                self.assertEqual(previous(self.project, home, agent).budget, 2350)
                self.assertEqual(self.tree(), after)

    def test_launcher_checks_selected_storage_before_writing(self):
        # Retain one old binding so enabling would normally rewrite the file.
        old = installer.review(self.project, "codex", self.home, 1800)
        del old.data["hooks"]["SessionStart"]
        old.target.parent.mkdir()
        old.target.write_text(json.dumps(old.data), encoding="utf-8")
        self.ledger.mkdir(parents=True)
        args = SimpleNamespace(project=self.project, agent="codex", budget=3600)
        with patch.object(setup.Launcher, "render"):
            app = setup.Launcher(Mock(), args, self.root / "initial")
        self.addCleanup(app.close)
        before = self.tree()
        with self.subTest(action="enable"), patch.object(app, "choose_settings",
                                                        side_effect=lambda previous: next(iter(previous))):
            with self.assertRaisesRegex(ValueError, "ledger.sqlite3"):
                app.perform("enable")
        with self.subTest(action="prepare"):
            app.agent, app.home = "deepseek", self.home
            with self.assertRaisesRegex(ValueError, "ledger.sqlite3"):
                app.perform("prepare")
        self.assertEqual(self.tree(), before)

    def test_missing_storage_is_not_initialized_and_real_counts_are_read_only(self):
        args = ("--home", self.home, "doctor", "--agent", "codex")
        report = self.command(*args)
        self.assertEqual((report["isolated_self_test"], report["storage"]), ("pass", "not_initialized"))
        self.assertFalse(self.home.parent.exists())
        with closing(Ledger(self.home)) as db:
            db.record(self.project, "codex", "local", "Use blue headings.")
        before = self.tree()
        with patch.object(sqlite3, "connect", side_effect=AssertionError("unexpected database open")):
            self.assertEqual(validate_storage(self.home), self.ledger)
            self.command("--home", self.home, "install", "--agent", "codex", "--dry-run")
        report = self.command(*args)
        self.assertEqual((report["storage"], report["sessions"]), ("readable", 1))
        self.assertEqual(self.tree(), before)

    def test_doctor_rejects_unreadable_database_without_running_sample_or_creating_sidecars(self):
        self.home.mkdir(parents=True)
        self.ledger.write_bytes(b"not a SQLite database")
        before = self.tree()
        with patch.object(diagnostics, "_isolated_self_test", side_effect=AssertionError("unexpected sample")):
            self.command("--home", self.home, "doctor", "--agent", "codex", error="ledger unavailable")
        self.assertEqual(self.tree(), before)

    def test_linked_ledger_is_not_an_unused_name_or_a_regular_file(self):
        self.home.mkdir(parents=True)
        target = self.root / "other"
        try:
            self.ledger.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("File symlinks are unavailable")
        with self.assertRaisesRegex(ValueError, "ledger.sqlite3"):
            validate_storage(self.home)
        self.assertFalse(target.exists())
        target.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "ledger.sqlite3"):
            validate_storage(self.home)
        self.assertEqual(target.read_bytes(), b"keep")

    def test_runtime_hook_storage_failure_still_allows_the_host_to_continue(self):
        self.home.parent.mkdir()
        self.home.write_bytes(b"keep")
        before = self.tree()
        runner = Path(cli.__file__).with_name("runner.py")
        args = [sys.executable, "-B", "-X", "utf8", "-I", str(runner), "--home", str(self.home),
                "hook", "--agent", "codex", "--event", "UserPromptSubmit"]
        data = dict(cwd=str(self.project), session_id="demo", prompt="PRIVATE_FIXTURE")
        result = subprocess.run(args, input=json.dumps(data).encode(), capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout), (0, b""))
        self.assertIn(b"continuing without added context", result.stderr)
        self.assertNotIn(b"PRIVATE_FIXTURE", result.stderr)
        self.assertEqual(self.tree(), before)
