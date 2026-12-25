"""Explicit package upgrades use disposable projects and never run the old hooks."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from constraint_relay import installer, integrations as packages
from constraint_relay.integrations import prepare, prepared_status


AGENTS = ("deepseek", "doubao")


def tree(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")}


class PackageUpgradeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="pk")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base / "测试 project"
        self.project.mkdir()
        self.home = self.base / "local state"

    def build(self, agent="deepseek", budget=1800, **options):
        return prepare(self.project, self.home, agent, budget, **options)

    def original(self, agent="deepseek"):
        return Path(self.build(agent, 900)["directory"])

    def test_default_behavior_keyword_only_and_scope(self):
        args = self.project, self.home, "deepseek", 1800
        with self.assertRaises(TypeError):
            prepare(*args, True)
        for value in (1, "false", None):
            with self.assertRaises(ValueError):
                prepare(*args, upgrade=value)
        for agent in ("workbuddy", "codex"):
            with self.assertRaises(ValueError):
                self.build(agent, upgrade=True)
        self.assertFalse(self.home.exists())
        built = self.build("workbuddy")
        self.assertNotIn("backup", built)
        self.assertIn("sha256", built)
        skill = Path(built["entry"])
        skill.write_bytes(b"my own zip")
        for upgrade in (False, True):
            with self.assertRaises(ValueError):
                self.build("workbuddy", upgrade=upgrade)
        self.assertEqual(skill.read_bytes(), b"my own zip")

    def test_create_and_repeat_do_not_make_backups(self):
        for agent in AGENTS:
            built = self.build(agent, upgrade=True)
            self.assertTrue(built["changed"])
            self.assertIsNone(built["backup"])
            repeat = self.build(agent, upgrade=True)
            self.assertEqual(repeat, dict(self.build(agent), backup=None))
            self.assertFalse(repeat["changed"])
            root = Path(repeat["directory"])
            self.assertEqual(list(root.parent.iterdir()), [root])

    def test_multiple_budget_changes_preserve_separate_original_directories(self):
        for agent in AGENTS:
            root = self.original(agent)
            previous = {}
            for budget in (1800, 32768):
                args = self.project, self.home, agent, budget
                old = tree(root)
                identity = root.stat()
                self.assertEqual(prepared_status(*args), "different")
                with self.assertRaisesRegex(ValueError, "Move it aside"):
                    prepare(*args)
                self.assertEqual(tree(root), old)
                built = prepare(*args, upgrade=True)
                backup = Path(built["backup"])
                self.assertEqual(backup.parent, root.parent)
                self.assertNotIn(backup, previous)
                self.assertTrue(os.path.samestat(identity, backup.stat()))
                previous[backup] = old
                self.assertTrue(built["changed"])
                self.assertEqual(built["host_activation"], "not_checked")
                self.assertTrue(Path(built["entry"]).exists())
                self.assertEqual(prepared_status(*args), "prepared")
                self.assertFalse(prepare(*args, upgrade=True)["changed"])
                self.assertEqual(set(root.parent.iterdir()), {root, *previous})
                for folder, expected in previous.items():
                    self.assertEqual(tree(folder), expected)

    def test_moved_source_and_portable_launchers_need_not_exist(self):
        for agent in AGENTS:
            for portable in (False, True):
                self.home = self.base / f"home {portable}"
                launcher = self.base / "old build"
                exe = launcher / ("ConstraintRelay.exe" if os.name == "nt" else "ConstraintRelay")
                with (patch.object(installer, "__file__", str(launcher / "constraint_relay/installer.py")),
                      patch.object(sys, "frozen", portable, create=True),
                      patch.object(sys, "executable", str(exe) if portable else sys.executable)):
                    root = Path(self.build(agent)["directory"])
                old = tree(root)
                built = self.build(agent, upgrade=True)
                self.assertEqual(tree(Path(built["backup"])), old)
                self.assertFalse(launcher.exists())

    @unittest.skipUnless(shutil.which("git"), "No Git to read the local release resources")
    def test_v070_release_resources_and_manifest(self):
        # A shallow checkout or source archive may not have the release tag.
        # Read only the two blobs, never fetch or execute historical code.
        resources = self.base / "old"
        for name in ("deepseek.mjs", "constraint-relay/SKILL.md"):
            blob = subprocess.run(
                ["git", "cat-file", "blob", "refs/tags/v0.7.0:constraint_relay/adapters/" + name],
                cwd=Path(__file__).resolve().parents[1], capture_output=True,
                env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL=""))
            if blob.returncode:
                self.skipTest("Local v0.7.0 tag unavailable")
            target = resources / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob.stdout)
        for agent in AGENTS:
            with patch.object(packages, "RESOURCES", resources), patch.object(packages, "__version__", "0.7.0"):
                root = self.original(agent)
            old = tree(root)
            if agent == "deepseek":
                # The adapter also changed between builds carrying the same version.
                with patch.object(packages, "__version__", "0.7.0"):
                    result = self.build(agent, 900, upgrade=True)
                    self.assertEqual(tree(Path(result["backup"])), old)
                self.home = self.base / "second state"
                with patch.object(packages, "RESOURCES", resources), patch.object(packages, "__version__", "0.7.0"):
                    root = self.original(agent)
                old = tree(root)
            with patch.object(packages, "__version__", "0.8.0"):
                result = self.build(agent, upgrade=True)
                self.assertEqual(tree(Path(result["backup"])), old)
                self.assertEqual(prepared_status(self.project, self.home, agent, 1800), "prepared")

    def test_edits_in_any_generated_file_and_incomplete_or_extra_entries_fail_closed(self):
        for agent in AGENTS:
            root = self.original(agent)
            for name, body in tree(root).items():
                if body is None:
                    continue
                path = root / name
                with self.subTest(agent=agent, name=name):
                    path.write_bytes(body + b"\n")
                    with self.assertRaises(ValueError):
                        self.build(agent, upgrade=True)
                    self.assertEqual(path.read_bytes(), body + b"\n")
                    path.unlink()
                    with self.assertRaises(ValueError):
                        self.build(agent, upgrade=True)
                    self.assertFalse(path.exists())
                    path.write_bytes(body)
            (root / ".mine").mkdir()
            for extra in (None, b"personal file"):
                if extra:
                    (root / ".mine" / "note").write_bytes(extra)
                before = tree(root)
                with self.assertRaises(ValueError):
                    self.build(agent, upgrade=True)
                self.assertEqual(tree(root), before)
            self.assertEqual(list(root.parent.iterdir()), [root])

    def test_reject_foreign_binding_bad_launcher_and_partial_json(self):
        for agent in AGENTS:
            root = self.original(agent)
            name = "relay.json" if agent == "deepseek" else ("capture.cmd" if os.name == "nt" else "capture.sh")
            binding = root / name
            old = binding.read_bytes()
            foreign = self.base / "another state"
            other = Path(prepare(self.project, foreign, agent, 900)["directory"])
            key = packages.project_key(self.project).encode()
            for body in ((other / name).read_bytes(), old.replace(key, b"0" * 64),
                         old.replace(b"runner.py", b"custom.py"), b"{", b"\xff"):
                self.assertNotEqual(body, old)
                binding.write_bytes(body)
                with self.assertRaises(ValueError):
                    self.build(agent, upgrade=True)
                self.assertEqual(binding.read_bytes(), body)
            if agent == "deepseek":
                data = json.loads(old)
                data["commands"]["SessionStart"][0] = str(self.base / "other.exe")
                binding.write_bytes(packages._json(data))
                with self.assertRaises(ValueError):
                    self.build(agent, upgrade=True)

    def test_empty_relative_root_and_traversal_paths_do_not_create_packages(self):
        for bad in ("", None, ".", " ", Path(), self.base.anchor, self.base / ".." / "other"):
            for project, home in ((bad, self.home), (self.project, bad)):
                with self.assertRaises(ValueError):
                    prepare(project, home, "deepseek", 1800, upgrade=True)
        self.assertFalse(self.home.exists())

    def test_even_identical_hard_links_and_symlinks_are_refused(self):
        root = self.original()
        path = root / "index.js"
        outside = self.base / "outside"
        path.rename(outside)
        body = outside.read_bytes()
        path.hardlink_to(outside)
        with self.assertRaises(ValueError):
            self.build(upgrade=True)
        self.assertTrue(path.samefile(outside))
        path.unlink()
        try:
            path.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"Symlink creation unavailable: {exc}")
        with self.assertRaises(ValueError):
            self.build(upgrade=True)
        self.assertTrue(path.is_symlink())
        self.assertEqual(outside.read_bytes(), body)

    def test_redirects_at_home_parents_root_and_nested_plugin_are_refused(self):
        root = self.original("doubao")
        old = tree(root)
        for folder in (self.project, self.home, root.parent.parent, root.parent, root, root / "plugin"):
            with self.subTest(folder=folder):
                outside = self.base / "redirect target"
                folder.rename(outside)
                if os.name == "nt":
                    import _winapi
                    _winapi.CreateJunction(str(outside), str(folder))
                else:
                    folder.symlink_to(outside, target_is_directory=True)
                try:
                    with self.assertRaises(ValueError):
                        self.build("doubao", upgrade=True)
                finally:
                    if os.name == "nt":
                        folder.rmdir()
                    else:
                        folder.unlink()
                    outside.rename(folder)
                self.assertEqual(tree(root), old)

    def test_device_change_is_refused(self):
        root = self.original("doubao")
        old = tree(root)
        real = Path.lstat

        def lstat(path):
            info = real(path)
            if path == root / "plugin":
                return SimpleNamespace(st_mode=info.st_mode, st_dev=info.st_dev + 1,
                                       st_file_attributes=getattr(info, "st_file_attributes", 0))
            return info

        with patch.object(Path, "lstat", lstat), self.assertRaises(ValueError):
            self.build("doubao", upgrade=True)
        self.assertEqual(tree(root), old)
        self.assertEqual(list(root.parent.iterdir()), [root])

    def test_empty_folder_or_plain_file_at_destination_is_never_claimed(self):
        root = packages.destination(self.project, self.home, "deepseek")
        root.mkdir(parents=True)
        with self.assertRaises(ValueError):
            self.build(upgrade=True)
        self.assertEqual(tree(root), {})
        root.rmdir()
        root.write_bytes(b"not a package")
        with self.assertRaises(ValueError):
            self.build(upgrade=True)
        self.assertEqual(root.read_bytes(), b"not a package")

    def test_stage_write_failure_leaves_original_in_place(self):
        root = self.original("doubao")
        old = tree(root)
        real = Path.open

        def fail(path, mode="r", *args, **kwargs):
            if "x" in mode and path.name == "hooks.json":
                raise OSError("disk full")
            return real(path, mode, *args, **kwargs)

        with patch.object(Path, "open", fail), self.assertRaisesRegex(OSError, "disk full"):
            self.build("doubao", upgrade=True)
        self.assertEqual(tree(root), old)
        self.assertEqual(list(root.parent.iterdir()), [root])

    def test_backup_collision_preserves_even_an_empty_directory(self):
        root = self.original()
        old = tree(root)
        collision = root.with_name(root.name + ".backup-occupied")
        collision.mkdir()
        identity = collision.stat()
        with patch.object(packages, "token_hex", return_value="occupied"), self.assertRaises(OSError):
            self.build(upgrade=True)
        self.assertTrue(os.path.samestat(identity, collision.stat()))
        self.assertEqual(tree(root), old)
        self.assertEqual(set(root.parent.iterdir()), {root, collision})

    def test_publish_failure_restores_exact_original(self):
        root = self.original()
        old = tree(root)
        identity = root.stat()
        rename = packages._rename_new

        def fail(source, target):
            if target == root and source.name.startswith(".build-"):
                raise PermissionError("publish failed")
            rename(source, target)

        with patch.object(packages, "_rename_new", fail), self.assertRaisesRegex(PermissionError, "publish failed"):
            self.build(upgrade=True)
        self.assertTrue(os.path.samestat(root.stat(), identity))
        self.assertEqual(tree(root), old)
        self.assertEqual(list(root.parent.iterdir()), [root])

    def test_interruption_on_return_from_backup_rename_still_restores(self):
        root = self.original()
        old = tree(root)
        rename = packages._rename_new

        def interrupt(source, target):
            rename(source, target)
            if source == root:
                raise KeyboardInterrupt

        with patch.object(packages, "_rename_new", interrupt), self.assertRaises(KeyboardInterrupt):
            self.build(upgrade=True)
        self.assertEqual(tree(root), old)
        self.assertEqual(list(root.parent.iterdir()), [root])

    def test_new_occupant_blocks_publish_and_rollback_and_error_identifies_backup(self):
        root = self.original()
        old = tree(root)
        rename = packages._rename_new

        def race(source, target):
            rename(source, target)
            if source == root:
                root.mkdir()

        with patch.object(packages, "_rename_new", race), self.assertRaises(OSError) as error:
            self.build(upgrade=True)
        backup, = set(root.parent.iterdir()) - {root}
        self.assertIn(str(backup), str(error.exception))
        self.assertEqual(tree(backup), old)
        self.assertEqual(tree(root), {})

    def test_edit_while_renaming_is_restored_instead_of_published_over(self):
        root = self.original()
        old = tree(root)
        rename = packages._rename_new

        def race(source, target):
            if source == root:
                (root / "note").write_bytes(b"concurrent edit")
            rename(source, target)

        with patch.object(packages, "_rename_new", race), self.assertRaises(ValueError):
            self.build(upgrade=True)
        self.assertEqual(tree(root), {**old, Path("note"): b"concurrent edit"})
        self.assertEqual(list(root.parent.iterdir()), [root])

    def test_conflicting_stage_edit_survives_rollback(self):
        root = self.original()
        old = tree(root)
        stage = root.with_name(".build-" + root.name)
        rename = packages._rename_new

        def race(source, target):
            rename(source, target)
            if source == root:
                (stage / "index.js").write_bytes(b"changed")
                (stage / "extra").write_bytes(b"unrelated")

        with patch.object(packages, "_rename_new", race), self.assertRaises(ValueError):
            self.build(upgrade=True)
        self.assertEqual(tree(root), old)
        self.assertEqual(tree(stage), {Path("index.js"): b"changed", Path("extra"): b"unrelated"})

    def test_concurrent_upgrade_cannot_publish_during_the_rename_gap(self):
        root = self.original()
        old = tree(root)
        rename = packages._rename_new
        attempted = []

        def race(source, target):
            rename(source, target)
            if source == root:
                attempted.append(True)
                with self.assertRaises(FileExistsError):
                    self.build(budget=3200, upgrade=True)

        with patch.object(packages, "_rename_new", race):
            result = self.build(upgrade=True)
        self.assertEqual(attempted, [True])
        self.assertEqual(tree(Path(result["backup"])), old)
        self.assertFalse(self.build()["changed"])
