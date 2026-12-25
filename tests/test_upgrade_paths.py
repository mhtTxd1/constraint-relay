"""Inspect package bytes only. No plugin, launcher or captured command is run."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import installer, integrations as packages


def tree(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


class UpgradePaths(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="up")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "测试 project"
        self.project.mkdir()
        self.home = self.base / "state"

    def old_package(self, args, folder="old-build", portable=False):
        source = self.base / folder
        exe = source / "ConstraintRelay.exe" if portable else self.base / "python.exe"
        with (patch.object(installer, "__file__", str(source / "constraint_relay/installer.py")),
              patch.object(sys, "executable", str(exe)), patch.object(sys, "frozen", portable, create=True)):
            return Path(packages.prepare(*args, 1850)["directory"])

    def check_refresh(self, args, root):
        before = tree(root)
        previous = packages.previous_package(*args)
        self.assertEqual(previous.budget, 1850)
        result = packages.prepare(*args, previous.budget, upgrade=True, expected=previous)
        self.assertEqual(tree(Path(result["backup"])), before)
        self.assertEqual(packages.previous_budget(*args), 1850)
        self.assertEqual(packages.prepared_status(*args, 1850), "prepared")

    @unittest.skipUnless(shutil.which("git"), "No Git to read the local release resource")
    def test_original_v070_direct_argv_with_literal_state_path(self):
        # Read only the shipped adapter bytes. Never fetch or run release code.
        blob = subprocess.run(
            ["git", "cat-file", "blob", "refs/tags/v0.7.0:constraint_relay/adapters/deepseek.mjs"],
            cwd=Path(__file__).resolve().parents[1], capture_output=True,
            env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL=""))
        if blob.returncode:
            self.skipTest("Local v0.7.0 tag unavailable")
        (self.base / "deepseek.mjs").write_bytes(blob.stdout)
        args = self.project, self.base / "State R&D ! %TEMP%", "deepseek"
        with patch.object(packages, "RESOURCES", self.base), patch.object(packages, "__version__", "0.7.0"):
            root = Path(packages.prepare(*args, 1850)["directory"])
        for name in ("index.js", "package.json"):
            path = root / name
            original = path.read_bytes()
            path.write_bytes(original + b"\n")
            self.assert_unrecognized(args, root)
            path.write_bytes(original)
        self.check_refresh(args, root)

    def test_direct_argv_accepts_literal_paths_without_shell_parsing(self):
        for index, (state, folder, portable) in enumerate((
            ("State R&D", "old", False), ("State !", "old", False), ("State %", "old", False),
            ("plain", "R&D ! %", False), ("plain", "R&D ! %", True),
        )):
            with self.subTest(state=state, folder=folder, portable=portable):
                args = self.project, self.base / f"{index} {state}", "deepseek"
                root = self.old_package(args, folder, portable)
                with patch.object(packages, "_managed", side_effect=AssertionError("shell command")):
                    self.check_refresh(args, root)
                self.assertFalse((self.base / folder).exists())

    def assert_unrecognized(self, args, root):
        before = tree(root.parent)
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            packages.previous_package(*args)
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            packages.prepare(*args, 2350, upgrade=True)
        self.assertEqual(tree(root.parent), before)

    def test_direct_argv_still_requires_exact_launchers_and_bindings(self):
        args = self.project, self.base / "State R&D", "deepseek"
        root = self.old_package(args, "old-build !%")
        file = root / "relay.json"
        original = file.read_bytes()
        for index, replacement in (
            (0, "python.exe"), (0, str(self.base / "other.exe")), (1, "-c"),
            (2, "constraint_relay/runner.py"), (2, str(self.base / "foreign/runner.py")),
            (2, str(self.base / "bad\0path/constraint_relay/runner.py")),
            ("--home", str(self.home)), ("--agent", "doubao"), ("--event", "SessionStart"),
            ("--budget", "899"), ("--budget", "32769"), ("--budget", "01850"), ("--budget", 1850),
            ("--managed-hook", "other"), ("--only-project", "0" * 64),
        ):
            with self.subTest(index=index, replacement=replacement):
                data = json.loads(original)
                for argv in data["commands"].values():
                    argv[index if isinstance(index, int) else argv.index(index) + 1] = replacement
                file.write_bytes(packages._json(data))
                self.assert_unrecognized(args, root)
        data = json.loads(original)
        data["commands"]["SessionStart"][0] = str(self.base / "another/python.exe")
        file.write_bytes(packages._json(data))
        self.assert_unrecognized(args, root)

    @unittest.skipUnless(os.name == "nt", "Windows command processor")
    def test_doubao_shell_paths_are_still_refused(self):
        args = self.project, self.home, "doubao"
        root = self.old_package(args)
        file = root / "capture.cmd"
        original = file.read_bytes()
        for char in "&!%":
            with self.subTest(char=char):
                file.write_bytes(original.replace(b"old-build", f"old{char}build".encode()))
                self.assert_unrecognized(args, root)
                with self.assertRaisesRegex(ValueError, "shell metacharacters"):
                    packages.prepare(self.project, self.base / f"state{char}", "doubao", 1850)

    def test_package_created_during_planning_must_win(self):
        for agent in ("deepseek", "doubao"):
            args = self.project, self.home, agent
            self.assertIsNone(packages.previous_package(*args))
            plan = packages._plan

            def after_check(*params):
                with patch.object(packages, "_plan", plan):
                    packages.prepare(*args, 2350, upgrade=True)
                return plan(*params)

            with patch.object(packages, "_plan", side_effect=after_check):
                with self.assertRaisesRegex(ValueError, "changed"):
                    packages.prepare(*args, 3600, upgrade=True, expected=None)
            self.assertEqual(packages.previous_budget(*args), 2350)
            folder = packages.destination(*args)
            self.assertEqual(list(folder.parent.iterdir()), [folder])

    def test_new_budget_wins_even_if_it_matches_the_requested_target(self):
        for agent in ("deepseek", "doubao"):
            args = self.project, self.home, agent
            self.assertIsNone(packages.previous_package(*args))
            root = self.old_package(args)
            previous = packages.previous_package(*args)
            # Another writer upgraded while the confirmation dialog was open.
            packages.prepare(*args, 2350, upgrade=True)
            before = tree(root.parent)
            for target in (1850, 2350, 3000):
                with self.subTest(agent=agent, target=target), self.assertRaisesRegex(ValueError, "changed"):
                    packages.prepare(*args, target, upgrade=True, expected=previous)
                self.assertEqual(tree(root.parent), before)
                self.assertEqual(packages.previous_budget(*args), 2350)
            fresh = packages.previous_package(*args)
            self.assertFalse(packages.prepare(*args, 2350, upgrade=True, expected=fresh)["changed"])

    def test_in_place_change_with_same_budget_invalidates_confirmation(self):
        for agent in ("deepseek", "doubao"):
            args = self.project, self.home, agent
            root = self.old_package(args)
            previous = packages.previous_package(*args)
            file = root / ("relay.json" if agent == "deepseek" else
                           "capture.cmd" if os.name == "nt" else "capture.sh")
            file.write_bytes(file.read_bytes().replace(b"old-build", b"new-build"))
            self.assertEqual(packages.previous_budget(*args), previous.budget)
            before = tree(root.parent)
            with self.assertRaisesRegex(ValueError, "changed"):
                packages.prepare(*args, 2350, upgrade=True, expected=previous)
            self.assertEqual(tree(root.parent), before)
            self.check_refresh(args, root)

    def test_removed_or_replaced_directory_invalidates_confirmation(self):
        for agent in ("deepseek", "doubao"):
            args = self.project, self.home, agent
            root = self.old_package(args)
            previous = packages.previous_package(*args)
            moved = self.base / agent
            root.rename(moved)
            for copied in (False, True):
                if copied:
                    shutil.copytree(moved, root)
                before = tree(root.parent)
                with self.assertRaisesRegex(ValueError, "changed"):
                    packages.prepare(*args, 2350, upgrade=True, expected=previous)
                self.assertEqual(tree(root.parent), before)

    def test_review_is_bound_to_an_explicit_upgrade_of_the_selected_package(self):
        args = self.project, self.home, "deepseek"
        root = self.old_package(args)
        previous = packages.previous_package(*args)
        before = tree(self.home)
        with self.assertRaises(ValueError):
            packages.prepare(*args, 2350, expected=previous)
        with self.assertRaises(ValueError):
            packages.prepare(*args, 2350, upgrade=True, expected=1850)
        with self.assertRaisesRegex(ValueError, "changed"):
            packages.prepare(self.project, self.home, "doubao", 2350, upgrade=True, expected=previous)
        self.assertEqual(tree(self.home), before)
        self.assertEqual(list(root.parent.iterdir()), [root])
