"""Configuration previews and diagnostic reads in disposable project directories."""
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import cli, installer
from constraint_relay.engine import Ledger
from constraint_relay.hosts import EVENTS, PROJECT_CONFIGS


class PreviewPrivacy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="relay preview ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "项目"
        self.project.mkdir()
        self.home = self.root / "relay state"

    def command(self, action, agent, *flags, error=None):
        argv = ["relay", action, "--agent", agent, "--project", str(self.project), *flags]
        out, err = StringIO(), StringIO()
        with (patch.object(sys, "argv", argv), patch.object(cli, "storage_home", return_value=self.home),
              redirect_stdout(out), redirect_stderr(err)):
            if error:
                with self.assertRaises(SystemExit) as stopped:
                    cli.main()
                self.assertEqual(stopped.exception.code, 2)
            else:
                self.assertEqual(cli.main(), 0)
        self.assertNotIn("PRIVATE_FIXTURE", out.getvalue() + err.getvalue())
        if error:
            self.assertIn(error, err.getvalue())
            self.assertEqual(out.getvalue(), "")
            return
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def write(self, agent, data):
        path = installer.config_path(self.project, agent)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8-sig")
        return path

    def test_only_generated_groups_are_printed_while_install_preserves_host_settings(self):
        for agent in PROJECT_CONFIGS:
            with self.subTest(agent=agent):
                foreign = {"matcher": "PRIVATE_FIXTURE", "hooks": [{
                    "type": "command", "command": "echo PRIVATE_FIXTURE --managed-hook constraint-relay-v1"}]}
                original = {"env": {"TOKEN": "PRIVATE_FIXTURE"}, "path": "/PRIVATE_FIXTURE/file",
                            "hooks": {"Other_PRIVATE_FIXTURE": [foreign],
                                      **{event: [foreign] for event in EVENTS[agent]}}}
                path = self.write(agent, original)
                before = path.read_bytes()
                view = self.command("install", agent, "--dry-run")
                self.assertFalse(view["applied"])
                self.assertEqual(view["hook_counts"], dict(added=len(EVENTS[agent]), updated=0,
                                                           removed=0, unchanged=0))
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(list(path.parent.iterdir()), [path])
                self.assertTrue(self.command("install", agent)["changed"])
                installed = json.loads(path.read_bytes())
                expected = {event: [installed["hooks"][event][-1]] for event in EVENTS[agent]}
                self.assertEqual(view["proposed"], {"hooks": expected})
                merged = json.loads(before)
                for event, groups in expected.items():
                    self.assertTrue(installer.ours(groups[0], agent, event))
                    merged["hooks"][event].extend(groups)
                self.assertEqual(installed, merged)
                again = self.command("install", agent, "--dry-run")
                self.assertFalse(again["changed"])
                self.assertEqual(again["hook_counts"]["unchanged"], len(expected))
                self.assertFalse(self.command("install", agent)["changed"])
                report = self.command("doctor", agent)
                self.assertEqual(report["isolated_self_test"], "pass")
                self.assertEqual(report["project_hooks"], "match")
                self.assertEqual(report["sessions"], 0)
                self.assertEqual(self.command("doctor", agent, "--budget", "1800")["project_hooks"], "different")
                before = path.read_bytes()
                removal = self.command("uninstall", agent, "--dry-run")
                self.assertEqual(removal["proposed"], {"hooks": {}})
                self.assertEqual(removal["hook_counts"]["removed"], len(expected))
                self.assertIsNone(removal["requested"])
                self.assertEqual(path.read_bytes(), before)
                self.assertTrue(self.command("uninstall", agent)["changed"])
                self.assertEqual(json.loads(path.read_bytes()), original)
                self.assertFalse(self.command("uninstall", agent, "--dry-run")["changed"])
                self.assertFalse(self.command("uninstall", agent)["changed"])
                self.assertEqual(self.command("doctor", agent)["project_hooks"], "absent")
        self.assertFalse(self.home.exists())

    def test_count_partial_install_and_duplicate_groups_without_echoing_old_commands(self):
        agent = "gemini"
        old = self.root / "old state"
        prior = installer.review(self.project, agent, old, 4096).data["hooks"]["SessionStart"][0]
        prior["hooks"][0]["env"] = {"PRIVATE_FIXTURE": "old value"}
        current = installer.review(self.project, agent, self.home).data["hooks"]
        path = self.write(agent, {"hooks": {"SessionStart": [prior, prior],
                                           "BeforeAgent": current["BeforeAgent"]}})
        before = path.read_bytes()
        view = self.command("install", agent, "--dry-run")
        self.assertEqual(view["proposed"], {"hooks": current})
        self.assertEqual(view["hook_counts"], dict(added=1, updated=1, removed=1, unchanged=1))
        self.assertIn({"home": str(old), "budget": 4096}, view["previous"])
        self.assertEqual(view["requested"], {"home": str(self.home), "budget": 3600})
        self.assertEqual(view["required_options"], ["--home", "--budget"])
        self.command("install", agent, error="Choose --home and --budget explicitly")
        self.assertEqual(self.command("uninstall", agent, "--dry-run")["hook_counts"]["removed"], 3)
        self.assertEqual(path.read_bytes(), before)

    def test_preview_uses_one_read_even_if_the_host_changes_settings_after_review(self):
        review = installer.review
        old = review(self.project, "codex", self.home, 4096).data["hooks"]["SessionStart"]
        replacement = b'{"env":{"TOKEN":"PRIVATE_FIXTURE"},"hooks":{}}'
        open_path = Path.open

        def observe_open(file, mode="r", *args, **kwargs):
            if file == path and "r" in mode:
                reads.append(file)
            return open_path(file, mode, *args, **kwargs)

        def host_edit(*args, **kwargs):
            result = review(*args, **kwargs)
            path.write_bytes(replacement)
            return result

        for action, counts in (
            ("install", dict(added=1, updated=1, removed=1, unchanged=0)),
            ("uninstall", dict(added=0, updated=0, removed=2, unchanged=0)),
        ):
            with self.subTest(action=action):
                path = self.write("codex", {"hooks": {"SessionStart": old * 2}})
                reads = []
                with patch.object(Path, "open", observe_open), patch.object(installer, "review", host_edit):
                    view = self.command(action, "codex", "--dry-run")
                self.assertEqual(reads, [path])
                self.assertEqual(view["hook_counts"], counts)
                self.assertEqual(view["previous"], [{"home": str(self.home), "budget": 4096}])
                self.assertEqual(path.read_bytes(), replacement)

    def assert_staged_conflict(self, path, change, action="install"):
        sync = os.fsync

        def after_write(fd):
            sync(fd)
            change()

        with patch.object(installer.os, "fsync", side_effect=after_write) as staged:
            self.command(action, "codex", error="retry")
        staged.assert_called_once()
        self.assertEqual(list(path.parent.glob(".constraint-relay-*")), [])

    def test_staged_install_rejects_same_size_edits_and_retry_keeps_host_changes(self):
        path = self.write("codex", {"theme": "light", "secret": "PRIVATE_FIXTURE"})
        before = path.read_bytes()
        stamp = path.stat()
        edited = before.replace(b"light", b"green")

        def host_edit():
            path.write_bytes(edited)
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))

        self.assert_staged_conflict(path, host_edit)
        self.assertEqual(path.read_bytes(), edited)
        self.assertTrue(self.command("install", "codex")["changed"])
        self.assertEqual(json.loads(path.read_bytes())["theme"], "green")
        self.assertEqual(path.with_name(path.name + ".constraint-relay-backup").read_bytes(), before)

    def test_staged_install_rejects_reformatting_of_identical_json(self):
        path = self.write("codex", {"theme": "light"})
        reformatted = b'{\r\n  "theme": "light"\r\n}\r\n'
        self.assertEqual(json.loads(path.read_bytes()), json.loads(reformatted))
        self.assert_staged_conflict(path, lambda: path.write_bytes(reformatted))
        self.assertEqual(path.read_bytes(), reformatted)

    def test_host_edit_during_final_read_is_preserved(self):
        path = self.write("codex", {"theme": "light"})
        edited = b'{"host":"PRIVATE_FIXTURE"}'
        read = Path.read_bytes

        def read_then_edit(file):
            raw = read(file)
            if file == path:
                file.write_bytes(edited)
            return raw

        during_check = patch.object(Path, "read_bytes", read_then_edit)
        self.addCleanup(during_check.stop)
        self.assert_staged_conflict(path, during_check.start)
        self.assertEqual(read(path), edited)

    def test_staged_install_and_uninstall_reject_creation_and_deletion(self):
        path = installer.config_path(self.project, "codex")
        created = b'{"host":"PRIVATE_FIXTURE"}'
        self.assert_staged_conflict(path, lambda: path.write_bytes(created))
        self.assertEqual(path.read_bytes(), created)
        self.assertTrue(self.command("install", "codex")["changed"])
        self.assert_staged_conflict(path, path.unlink, "uninstall")
        self.assertFalse(path.exists())

    def test_staged_install_rejects_same_content_replacement(self):
        path = self.write("codex", {"host": "PRIVATE_FIXTURE"})
        replacement = self.project / "replacement"
        replacement.write_bytes(path.read_bytes())
        stamp = replacement.stat()
        self.assert_staged_conflict(path, lambda: replacement.replace(path))
        self.assertTrue(os.path.samestat(path.stat(), stamp))
        self.assertEqual(json.loads(path.read_bytes()), {"host": "PRIVATE_FIXTURE"})

    def test_staged_install_rejects_a_symlink_to_identical_settings(self):
        path = self.write("codex", {"host": "PRIVATE_FIXTURE"})
        other = self.project / "other.json"
        before = path.read_bytes()
        link = self.project / "link"
        try:
            link.symlink_to(other)
        except (OSError, NotImplementedError):
            self.skipTest("File symlinks are unavailable")

        def redirect():
            path.rename(other)
            link.rename(path)

        self.assert_staged_conflict(path, redirect)
        self.assertTrue(path.is_symlink())
        self.assertEqual(path.resolve(), other)
        self.assertEqual(other.read_bytes(), before)

    def test_sensitive_previous_path_and_mixed_group_errors(self):
        previous = self.root / "token=PRIVATE_FIXTURE"
        data = installer.review(self.project, "codex", previous).data
        self.write("codex", data)
        for action in ("install", "uninstall"):
            view = self.command(action, "codex", "--dry-run")
            self.assertEqual(view["previous"], [{"home": "[REDACTED]", "budget": 3600}])
        data["hooks"]["SessionStart"][0]["hooks"].append({"command": "echo PRIVATE_FIXTURE"})
        self.write("codex", data)
        for action in ("install", "uninstall"):
            self.command(action, "codex", "--dry-run", error="manual resolution required")
        self.assertFalse(previous.exists())

    def test_prepare_does_not_print_modified_package_data(self):
        result = self.command("prepare", "deepseek")
        path = Path(result["directory"]) / "relay.json"
        path.write_text('{"commands":{"UserPromptSubmit":["PRIVATE_FIXTURE"]}}', encoding="utf-8")
        before = path.read_bytes()
        self.command("prepare", "deepseek", error="Local package differs")
        self.command("prepare", "deepseek", "--upgrade", error="Unrecognized")
        self.assertEqual(path.read_bytes(), before)

    def test_doctor_reads_live_and_quiet_wal_without_creating_sidecars(self):
        key = self.project, "codex", "PRIVATE_FIXTURE"
        path = self.home / "ledger.sqlite3"
        self.assertEqual(self.command("doctor", "codex")["sessions"], 0)
        self.assertFalse(self.home.exists())
        with closing(Ledger(self.home)) as db:
            db.record(*key, "Keep PRIVATE_FIXTURE local.")
            db.restore_for_turn(*key, 3600, "compact")
            db.record(self.project, "claude", "other", "PRIVATE_FIXTURE")
            self.assertTrue(Path(str(path) + "-wal").is_file())
            live = self.command("doctor", "codex")
            self.assertEqual((live["sessions"], live["handoffs"]), (1, 1))
        self.assertEqual(list(self.home.iterdir()), [path])
        before = path.stat().st_mtime_ns, path.read_bytes()
        self.assertEqual(self.command("doctor", "codex"), live)
        self.assertEqual(list(self.home.iterdir()), [path])
        self.assertEqual((path.stat().st_mtime_ns, path.read_bytes()), before)
        wal = Path(str(path) + "-wal")
        wal.write_bytes(b"PRIVATE_FIXTURE")
        self.command("doctor", "codex", error="ledger is busy")
        self.assertEqual(wal.read_bytes(), b"PRIVATE_FIXTURE")
        self.assertFalse(Path(str(path) + "-shm").exists())
