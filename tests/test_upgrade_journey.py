"""Upgrade prompts and CLI decisions only ever use disposable projects."""
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from constraint_relay import cli, installer, integrations, setup
from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger


class UpgradeJourney(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "测试 Project"
        self.project.mkdir()
        self.old = self.base / "previous state"
        self.home = self.base / "fresh"
        args = SimpleNamespace(project=self.project, agent="codex", budget=3600)
        with patch.object(setup.Launcher, "render"):
            self.app = setup.Launcher(Mock(), args, self.home)
        self.addCleanup(self.app.close)
        self.app.english = True
        self.box = Mock()
        fake_tk = patch.dict("sys.modules", tkinter=SimpleNamespace(messagebox=self.box))
        fake_tk.start()
        self.addCleanup(fake_tk.stop)

    def command(self, *args, error=None):
        out, err = StringIO(), StringIO()
        argv = ["relay", *map(str, args), "--project", str(self.project)]
        with (patch.object(sys, "argv", argv), patch.object(cli, "storage_home", return_value=self.home),
              redirect_stdout(out), redirect_stderr(err)):
            if error:
                with self.assertRaises(SystemExit) as stopped:
                    cli.main()
                self.assertEqual(stopped.exception.code, 2)
                self.assertIn(error, err.getvalue())
                self.assertEqual(out.getvalue(), "")
                return
            self.assertEqual(cli.main(), 0)
        return json.loads(out.getvalue())

    def install(self, home=None, budget=4096):
        return Path(installer.apply(self.project, "codex", home or self.old, budget)["config"])

    def test_defaults_cannot_redirect_an_existing_installation(self):
        path = self.install()
        before = path.read_bytes()
        args = ("install", "--agent", "codex")
        view = self.command(*args, "--dry-run")
        self.assertEqual(view["previous"], [{"home": str(self.old), "budget": 4096}])
        self.assertEqual(view["requested"], {"home": str(self.home), "budget": 3600})
        self.assertEqual(view["required_options"], ["--home", "--budget"])
        for prefix, suffix, missing in (
            ([], [], "--home and --budget"),
            (["--home", self.home], [], "Choose --budget explicitly"),
            ([], ["--budget", 4096], "Choose --home explicitly"),
        ):
            self.command(*prefix, *args, *suffix, error=missing)
        self.assertFalse(self.command("--home", self.old, *args, "--budget", 4096)["changed"])
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(self.command("--home", self.home, *args, "--budget", 3600)["changed"])
        self.assertNotIn(str(self.old).encode(), path.read_bytes())
        self.assertFalse(self.home.exists() or self.old.exists())

    def test_unchanged_defaults_do_not_prompt_and_an_intervening_rebind_wins(self):
        path = self.install(self.home, 3600)
        self.assertIn("Hooks match", self.app.perform("enable"))
        self.box.askyesnocancel.assert_not_called()
        self.assertEqual(self.command("install", "--agent", "codex", "--dry-run")["required_options"], [])
        prior = installer.review(self.project, "codex", self.home).previous
        self.install()
        latest = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "settings changed"):
            installer.apply(self.project, "codex", self.home, expected=prior)
        self.assertEqual(path.read_bytes(), latest)

    def test_launcher_cancel_keep_then_choose_new_state_without_moving_history(self):
        path = self.install()
        key = self.project, "codex", "draft"
        with closing(Ledger(self.old)) as db:
            db.record(*key, "Keep this draft local.")
            update(db, *key, "assist", value="host")
        self.box.askyesnocancel.return_value = None
        before = path.read_bytes()
        self.assertIn("Cancelled", self.app.perform("enable"))
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.home.exists())
        self.box.askyesnocancel.return_value = True
        self.assertIn("Hooks match", self.app.perform("enable"))
        self.assertEqual((self.app.home, self.app.budget), (self.old, 4096))
        self.assertIn(str(self.old), self.box.askyesnocancel.call_args.args[1])
        with patch.object(self.app.manager, "open", return_value=True) as panel:
            self.app.perform("manage")
            panel.assert_called_once_with(self.project, self.old, "codex", 4096, manage_memory=True)
        self.app.use_settings(self.app.initial)
        self.box.askyesnocancel.return_value = False
        self.assertIn("Hooks match", self.app.perform("enable"))
        self.assertEqual((self.app.home, self.app.budget), (self.home, 3600))
        self.assertFalse(self.home.exists())
        with Ledger.inspect(self.old) as db:
            self.assertEqual(db.preferences(*key[:2]).assist, "host")
            self.assertIn("Keep this draft local.", db.preview(*key).pack.text)

    def test_disagreeing_events_cannot_silently_pick_a_storage_location(self):
        path = self.install()
        data = json.loads(path.read_bytes())
        data["hooks"]["SessionStart"][0]["hooks"][0]["command"] = installer.command(
            "codex", "SessionStart", self.base / "third", 3600)
        path.write_text(json.dumps(data), encoding="utf-8")
        self.box.askyesno.return_value = False
        before = path.read_bytes()
        self.assertIn("Cancelled", self.app.perform("enable"))
        self.box.askyesnocancel.assert_not_called()
        self.assertEqual(before, path.read_bytes())
        self.assertEqual(len(installer.review(self.project, "codex", self.home).previous), 2)

    def test_portable_package_refresh_keeps_the_budget_and_backs_up_exactly_once(self):
        for host in ("deepseek", "doubao"):
            with self.subTest(host=host):
                self.app.agent = host
                self.app.use_settings(self.app.initial)
                # A previous installation with a different runner and budget.
                with patch.object(sys, "executable", str(self.base / "old" / "python")):
                    result = integrations.prepare(self.project, self.home, host, 1740)
                folder = Path(result["directory"])
                self.box.askyesno.return_value = False
                self.assertIn("Cancelled", self.app.perform("prepare"))
                self.assertEqual(list(folder.parent.iterdir()), [folder])
                self.box.askyesno.return_value = True
                message = self.app.perform("prepare")
                backups = list(folder.parent.glob(folder.name+".backup-*"))
                self.assertEqual(len(backups), 1)
                self.assertIn(str(backups[0]), message)
                self.assertEqual(self.app.budget, 1740)
                self.assertIn("up to date", self.app.perform("prepare"))
                self.app.use_settings(self.app.initial)
                self.box.askyesno.reset_mock()
                self.assertIn("up to date", self.app.perform("prepare"))
                self.box.askyesno.assert_not_called()
                self.assertEqual(self.app.budget, 1740)
                self.assertNotIn(".backup-", self.app.copy_value)
                args = ("--home", self.home, "prepare", "--agent", host, "--upgrade")
                again = self.command(*args)
                self.assertEqual((again["budget"], again["backup"], again["changed"]), (1740, None, False))
                changed = self.command(*args, "--budget", 2900)
                self.assertEqual(changed["budget"], 2900)
                self.assertTrue(Path(changed["backup"]).is_dir())
                self.assertEqual(integrations.previous_budget(self.project, self.home, host), 2900)

    def test_confirmation_does_not_overwrite_an_intervening_budget_change(self):
        for host in ("deepseek", "doubao"):
            with self.subTest(host=host):
                self.app.agent = host
                with patch.object(sys, "executable", str(self.base / "old" / "python")):
                    result = integrations.prepare(self.project, self.home, host, 1740)
                folder = Path(result["directory"])

                def upgrade_elsewhere(*args, **kwargs):
                    integrations.prepare(self.project, self.home, host, 2350, upgrade=True)
                    return True

                self.box.askyesno.side_effect = upgrade_elsewhere
                with self.assertRaisesRegex(ValueError, "changed"):
                    self.app.perform("prepare")
                self.assertEqual(integrations.previous_budget(self.project, self.home, host), 2350)
                self.assertEqual(len(list(folder.parent.glob(folder.name+".backup-*"))), 1)

    def test_modified_package_is_not_replaced_or_implicitly_repaired(self):
        self.app.agent = "deepseek"
        package = integrations.prepare(self.project, self.home, self.app.agent, 1800)
        path = Path(package["directory"]) / "index.js"
        path.write_text("// my local edits", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            self.app.perform("prepare")
        self.box.askyesno.assert_not_called()
        self.command("--home", self.home, "prepare", "--agent", "deepseek", "--upgrade",
                     error="Unrecognized")
        self.command("--home", self.home, "prepare", "--agent", "workbuddy", "--upgrade",
                     error="Only DeepSeek and Doubao")
        self.assertEqual(path.read_text("utf-8"), "// my local edits")
