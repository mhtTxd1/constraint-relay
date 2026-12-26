"""A renamed portable launcher is a reason to review a hook, never to own it."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import cli, installer
from constraint_relay.hosts import EVENTS, PROJECT_CONFIGS


def old_command(agent="codex", event="SessionStart", exe=r"C:\旧 目录\Relay-0.7.0.exe"):
    args = [exe, "--home", r"C:\PRIVATE_FIXTURE\old data", "hook", "--agent", agent,
            "--event", event, "--budget", "4096", "--managed-hook", "constraint-relay-v1"]
    if agent == "workbuddy":
        args.extend(["--only-project", "a" * 64])
    return subprocess.list2cmdline(args)


def group(*commands):
    return {"hooks": [{"type": "command", "command": command} for command in commands]}


class SuspectedHooks(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        self.home = self.project / "new state"

    def write(self, agent, hooks):
        path = installer.config_path(self.project, agent)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"hooks": hooks, "theme": "dark"}), encoding="utf-8-sig")
        return path

    def test_cli_blocks_preview_install_and_doctor_without_disclosing_saved_commands(self):
        hooks = {event: [group(old_command("codex", event))] for event in EVENTS["codex"]}
        path = self.write("codex", hooks)
        before = path.read_bytes()
        for action in (["install", "--dry-run"], ["install", "--budget", "4096"], ["doctor"]):
            args = ["relay", "--home", str(self.home), *action, "--agent", "codex", "--project", str(self.project)]
            out, err = StringIO(), StringIO()
            with self.subTest(action=action):
                with (patch.object(sys, "argv", args), redirect_stdout(out), redirect_stderr(err),
                      self.assertRaises(SystemExit) as stop):
                    cli.main()
                self.assertEqual(stop.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("Review", err.getvalue())
                self.assertIn(PROJECT_CONFIGS["codex"], err.getvalue())
                self.assertIn("SessionStart", err.getvalue())
                self.assertNotIn("PRIVATE_FIXTURE", err.getvalue())
                self.assertNotIn("Relay-0.7.0.exe", err.getvalue())
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(list(path.parent.iterdir()), [path])
        self.assertFalse(self.home.exists())

    def test_bundle_also_checks_for_a_conflicting_project_hook(self):
        path = self.write("codex", {"SessionStart": [group(old_command())]})
        before = path.read_bytes()
        target = self.project / "market"
        with self.assertRaisesRegex(ValueError, "manual resolution required"):
            installer.bundle(target, self.project, self.home, 3600)
        self.assertFalse(target.exists())
        self.assertEqual(path.read_bytes(), before)

    def test_personal_executable_is_known_only_while_running_that_copy(self):
        old = self.project / "旧 目录" / "Personal.EXE"
        new = self.project / "new" / "ConstraintRelay.exe"
        args = self.project, "codex", self.home, 4096
        with patch.object(sys, "frozen", True, create=True):
            with patch.object(sys, "executable", str(old)):
                path = Path(installer.apply(*args)["config"])
                before = path.read_bytes()
                self.assertFalse(installer.apply(*args)["changed"])
            with patch.object(sys, "executable", str(new)):
                with self.assertRaisesRegex(ValueError, "manual resolution required"):
                    installer.apply(*args)
                self.assertFalse(installer.apply(*args, remove=True)["changed"])
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(list(path.parent.iterdir()), [path])

    def test_unknown_launcher_never_confers_ownership_even_in_a_shared_group(self):
        for agent in PROJECT_CONFIGS:
            event = EVENTS[agent][-1]
            command = old_command(agent, event, r"D:\工具\Custom.EXE")
            for suspect in (group(command), group("echo keep", command)):
                with self.subTest(agent=agent, count=len(suspect["hooks"])):
                    path = self.write(agent, {event: [suspect]})
                    before = path.read_bytes()
                    self.assertFalse(installer.ours(suspect, agent, event))
                    args = self.project, agent, self.home
                    with self.assertRaisesRegex(ValueError, "manual resolution required"):
                        installer.apply(*args)
                    preview = installer.review(*args, remove=True)
                    self.assertFalse(preview.previous)
                    self.assertEqual(preview.hook_counts["removed"], 0)
                    self.assertFalse(installer.apply(*args, remove=True)["changed"])
                    self.assertEqual(path.read_bytes(), before)
                    self.assertEqual(list(path.parent.iterdir()), [path])

    def test_existing_match_cannot_mask_an_orphan_and_only_known_hooks_are_removed(self):
        args = self.project, "codex", self.home
        current = installer.review(*args).proposed["hooks"]
        orphan = group(old_command())
        current["SessionStart"].insert(0, orphan)
        path = self.write("codex", current)
        with self.assertRaisesRegex(ValueError, "manual resolution required"):
            installer.review(*args)
        self.assertTrue(installer.apply(*args, remove=True)["changed"])
        self.assertEqual(json.loads(path.read_bytes()), {"theme": "dark", "hooks": {"SessionStart": [orphan]}})
        with self.assertRaisesRegex(ValueError, "manual resolution required"):
            installer.review(*args)

    def test_marker_mentions_wrappers_and_noncanonical_options_do_not_block_install(self):
        command = old_command()
        other = [
            "echo --managed-hook constraint-relay-v1", "echo " + command,
            old_command(exe="other-tool.exe"), old_command(agent="claude"),
            old_command(event="UserPromptSubmit"), command + " --extra",
            command.replace("4096", "04096"), command.replace("4096", "899"),
            command.replace(" --home ", " --other "), command + " --only-project bad",
            command.replace(" --home ", " -I C:\\old\\constraint_relay\\runner.py --home "),
            command.replace(" --home ", "  --home "),
        ]
        original = [group(c) for c in other] + [{"hooks": [{"type": "prompt", "command": command}]}]
        path = self.write("codex", {"SessionStart": original})
        args = self.project, "codex", self.home
        self.assertTrue(installer.apply(*args)["changed"])
        self.assertEqual(json.loads(path.read_bytes())["hooks"]["SessionStart"][:-1], original)
        self.assertTrue(installer.apply(*args, remove=True)["changed"])
        self.assertEqual(json.loads(path.read_bytes())["hooks"]["SessionStart"], original)
