"""Exercise project hook planning and writes without running a host or a hook."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from constraint_relay import cli, installer
from constraint_relay.hosts import EVENTS, PROJECT_CONFIGS


def group(*commands):
    return {"hooks": [{"type": "command", "command": text} for text in commands]}


class InstallerSafetyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="relay safety ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "本机 state"
        self.project = self.root / "sample project"
        self.project.mkdir()

    def write(self, agent, data):
        target = installer.config_path(self.project, agent)
        target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8-sig")
        return target

    def test_missing_project_is_rejected_by_cli_preview_and_install(self):
        missing = self.root / "mistyped" / "project"
        for flags in (["--dry-run"], []):
            with self.subTest(flags=flags):
                args = ["constraint-relay", "--home", str(self.home), "install", "--agent",
                        "codex", "--project", str(missing), *flags]
                error = StringIO()
                with patch.object(sys, "argv", args), redirect_stderr(error), redirect_stdout(StringIO()):
                    with self.assertRaises(SystemExit) as stopped:
                        cli.main()
                self.assertEqual(stopped.exception.code, 2)
                self.assertIn("Project directory does not exist.", error.getvalue())
                self.assertFalse(missing.parent.exists())
                self.assertFalse(self.home.exists())

    def test_installer_requires_an_existing_directory(self):
        file = self.root / "file"
        file.write_text("keep", encoding="utf8")
        for agent in PROJECT_CONFIGS:
            for project in (file, self.root / "missing"):
                with self.subTest(agent=agent, project=project.name):
                    with self.assertRaisesRegex(ValueError, "Project directory does not exist"):
                        installer.apply(project, agent, self.home)
                    self.assertFalse((self.root / "missing").exists())
                    self.assertEqual(file.read_text("utf8"), "keep")

    def test_uninstall_without_relay_is_byte_preserving_and_does_not_block_bundle(self):
        for i, hooks in enumerate(({}, {"SessionStart": []}, {"SessionStart": [], "Unknown": []})):
            with self.subTest(hooks=hooks):
                data = {"theme": "蓝", "hooks": hooks}
                path = self.write("codex", data)
                before = path.read_bytes()
                args = self.project, "codex", self.home
                self.assertEqual(installer.plan(*args, remove=True), (path, data, False))
                self.assertFalse(installer.apply(*args, remove=True)["changed"])
                installer.bundle(self.root / f"market{i}", self.project, self.home, 3600)
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(list(path.parent.iterdir()), [path])

    def test_round_trip_keeps_empty_slots_unknown_events_and_later_edits(self):
        for agent in PROJECT_CONFIGS:
            with self.subTest(agent=agent):
                args = self.project, agent, self.home
                text = installer.command(agent, "SessionStart", self.home, 3600)
                data = {"theme": "initial", "hooks": {
                    "SessionStart": [], "Unknown": [group(text)], "Future": [],
                }}
                path = self.write(agent, data)
                self.assertTrue(installer.apply(*args)["changed"])
                self.assertFalse(installer.apply(*args)["changed"])
                installed = json.loads(path.read_bytes())
                self.assertEqual(installed["hooks"]["Unknown"], [group(text)])
                self.assertEqual(installed["hooks"]["Future"], [])
                installed["theme"] = data["theme"] = "changed later"
                installed["hooks"]["Later"] = data["hooks"]["Later"] = [group("echo keep")]
                self.write(agent, installed)
                self.assertEqual(installer.plan(*args, remove=True)[1], data)
                self.assertTrue(installer.apply(*args, remove=True)["changed"])
                self.assertEqual(json.loads(path.read_bytes()), data)
                self.assertFalse(installer.apply(*args, remove=True)["changed"])

    def test_explicit_empty_hooks_map_round_trips(self):
        data = {"hooks": {}}
        path = self.write("codex", data)
        installer.apply(self.project, "codex", self.home)
        installer.apply(self.project, "codex", self.home, remove=True)
        self.assertEqual(json.loads(path.read_bytes()), data)

    def test_partial_install_does_not_consume_another_events_empty_list(self):
        text = installer.command("codex", "SessionStart", self.home, 3600)
        path = self.write("codex", {"hooks": {"SessionStart": [group(text)], "UserPromptSubmit": []}})
        installer.apply(self.project, "codex", self.home, remove=True)
        self.assertEqual(json.loads(path.read_bytes()), {"hooks": {"UserPromptSubmit": []}})

    def test_missing_damaged_or_stale_backup_never_replaces_live_settings(self):
        for agent, saved in (("codex", None), ("claude", b"not JSON"),
                             ("gemini", b'{"old":1,"hooks":{"SessionStart":[{"old":1}]}}')):
            with self.subTest(agent=agent):
                args = self.project, agent, self.home
                installer.apply(*args)
                path = installer.config_path(self.project, agent)
                backup = path.with_name(path.name + ".constraint-relay-backup")
                if saved is not None:
                    backup.write_bytes(saved)
                data = json.loads(path.read_bytes())
                data["current"] = True
                data["hooks"]["SessionStart"].append(group("echo later"))
                self.write(agent, data)
                installer.apply(*args, remove=True)
                self.assertEqual(json.loads(path.read_bytes()), {
                    "current": True, "hooks": {"SessionStart": [group("echo later")]}})
                if saved is not None:
                    self.assertEqual(backup.read_bytes(), saved)

    def test_marker_mentions_and_other_commands_are_never_claimed(self):
        cmd = installer.command("codex", "SessionStart", self.home, 3600)
        marker = "--managed-hook constraint-relay-v1"
        other = [
            cmd + "0", cmd + "-beta", cmd.replace("--managed-hook", "--not--managed-hook"),
            cmd.replace(marker, "--managed-hook anything constraint-relay-v1"),
            cmd.replace(marker, f'"{marker}"'), cmd.replace(marker, f"'{marker}'"),
            cmd.replace(marker, f"--note {marker}"), cmd + " && echo keep",
            cmd.replace("runner.py", "different.py"), cmd + " --only-project invalid",
            cmd.replace("--budget 3600", "--budget 36000"), cmd.replace("SessionStart", "Future"),
            "echo " + cmd, f'echo "{marker}"', f"printf '%s' '{marker}'",
            f"other-tool {marker}", f'python -c "print(\'{marker}\')"',
            "other-tool --home /tmp hook --agent codex --event SessionStart --budget 3600 " + marker,
            "/bin/echo -I /old/constraint_relay/runner.py --home /state hook --agent codex "
            "--event SessionStart --budget 3600 " + marker,
            '"' + cmd, cmd + ' "', "echo --managed-hook=constraint-relay-v1",
        ]
        for text in other:
            with self.subTest(text=text):
                self.assertFalse(installer.ours(group(text)))
        data = {"hooks": {"SessionStart": [group(text) for text in other] + [group(*other)]}}
        path = self.write("codex", data)
        args = self.project, "codex", self.home
        self.assertFalse(installer.apply(*args, remove=True)["changed"])
        installer.apply(*args)
        self.assertEqual(json.loads(path.read_bytes())["hooks"]["SessionStart"][:-1],
                         data["hooks"]["SessionStart"])
        installer.apply(*args, remove=True)
        self.assertEqual(json.loads(path.read_bytes()), data)

    def test_different_agent_event_or_handler_type_is_left_alone(self):
        claude = installer.command("claude", "SessionStart", self.home, 3600)
        prompt = installer.command("codex", "UserPromptSubmit", self.home, 3600)
        text = installer.command("codex", "SessionStart", self.home, 3600)
        data = {"hooks": {"SessionStart": [
            group(claude), group(prompt), {"hooks": [{"type": "prompt", "command": text}]}]}}
        path = self.write("codex", data)
        args = self.project, "codex", self.home
        self.assertFalse(installer.apply(*args, remove=True)["changed"])
        installer.apply(*args)
        installer.apply(*args, remove=True)
        self.assertEqual(json.loads(path.read_bytes()), data)

    def test_windows_quoted_share_root_is_recognized_without_path_access(self):
        text = subprocess.list2cmdline([
            r"C:\Relay App\ConstraintRelay.exe", "--home", "\\\\example\\shared state\\",
            "hook", "--agent", "codex", "--event", "SessionStart", "--budget", "3600",
            "--managed-hook", "constraint-relay-v1"])
        self.assertTrue(installer.ours(group(text)))

    def test_previous_source_and_portable_commands_are_replaced_on_all_hosts(self):
        for agent in PROJECT_CONFIGS:
            with self.subTest(agent=agent):
                hooks = {}
                for event in EVENTS[agent]:
                    tail = ["--home", r"C:\旧 数据", "hook", "--agent", agent, "--event", event,
                            "--budget", "4096", "--managed-hook", "constraint-relay-v1"]
                    if agent == "workbuddy":
                        tail += ["--only-project", "a" * 64]
                    win = subprocess.list2cmdline([r"C:\Old Python\python.exe", "-I",
                                                  r"C:\Old App\constraint_relay\runner.py", *tail])
                    frozen = subprocess.list2cmdline([r"C:\旧 目录\ConstraintRelay.exe", *tail])
                    tail[1] = "/old state/O'Neil"
                    posix = shlex.join(["/usr/bin/python3.12", "-I",
                                        "/old app/constraint_relay/runner.py", *tail])
                    hooks[event] = [group(win), group(frozen), group(posix)]
                    self.assertTrue(all(installer.ours(g) for g in hooks[event]))
                path = self.write(agent, {"hooks": hooks})
                args = self.project, agent, self.home
                installer.apply(*args)
                current = json.loads(path.read_bytes())["hooks"]
                for event in EVENTS[agent]:
                    self.assertEqual(len(current[event]), 1)
                    self.assertTrue(installer.ours(current[event][0]))
                self.assertFalse(installer.apply(*args)["changed"])
                installer.apply(*args, remove=True)
                self.assertEqual(json.loads(path.read_bytes()), {})

    def test_mixed_group_refuses_both_operations_without_writing(self):
        text = installer.command("codex", "SessionStart", self.home, 3600)
        path = self.write("codex", {"hooks": {"SessionStart": [group(text, "echo keep")]}})
        before = path.read_bytes()
        for remove in (False, True):
            with self.assertRaisesRegex(ValueError, "manual resolution required"):
                installer.apply(self.project, "codex", self.home, remove=remove)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(path.parent.iterdir()), [path])
