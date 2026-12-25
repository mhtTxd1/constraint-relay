"""Project settings and local marketplaces, always in disposable directories."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from constraint_relay import cli, installer
from constraint_relay.hosts import PROJECT_CONFIGS


class InstallerPreservation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="relay preserve ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "项目"
        self.project.mkdir()
        self.home = self.base / "state"
        self.market = self.base / "new parent" / "market"
        self.args = self.project, "codex", self.home

    def test_duplicate_members_at_any_depth_refuse_both_plans_and_writes(self):
        examples = (
            r'{"hooks": {}, "h\u006foks": {}}',
            '{"hooks":{"SessionStart":[],"SessionStart":[]}}',
            '{"hooks":{"SessionStart":[{"hooks":[],"hooks":[]}]}}',
            '{"hooks":{"SessionStart":[{"hooks":[{"command":"a","command":"b"}]}]}}',
            r'{"other":[{"env":{"PRIVATE_FIXTURE":null,"\u0050RIVATE_FIXTURE":2}}]}',
        )
        for agent in PROJECT_CONFIGS:
            path = installer.config_path(self.project, agent)
            path.parent.mkdir()
            for text in examples:
                raw = (text + "\r\n").encode("utf-8-sig")
                path.write_bytes(raw)
                for action in (installer.review, installer.plan, installer.apply):
                    for remove in (False, True):
                        with self.subTest(agent=agent, text=text, action=action.__name__, remove=remove):
                            with self.assertRaisesRegex(ValueError, "duplicate JSON key") as error:
                                action(self.project, agent, self.home, remove=remove)
                            self.assertNotIn("PRIVATE_FIXTURE", str(error.exception))
                            self.assertEqual(path.read_bytes(), raw)
                            self.assertEqual(list(path.parent.iterdir()), [path])
        self.assertFalse(self.home.exists())

    def test_cli_rejects_ambiguous_live_settings_without_touching_first_backup(self):
        path = installer.config_path(self.project, "codex")
        path.parent.mkdir()
        path.write_bytes(b'{"theme":"blue"}')
        backup = Path(installer.apply(*self.args)["backup"])
        # A manual merge added a second hooks map after the first backup.
        extra = '{"hooks":{"Stop":[{"hooks":[{"command":"echo PRIVATE_FIXTURE"}]}]},'
        raw = (extra + path.read_text("utf8")[1:]).encode("utf-8-sig")
        path.write_bytes(raw)
        for command in (["install", "--dry-run"], ["install"], ["uninstall", "--dry-run"],
                        ["uninstall"], ["doctor"], ["bundle", "--output", str(self.market)]):
            with self.subTest(command=command[0:2]):
                argv = ["relay", "--home", str(self.home), *command, "--project", str(self.project)]
                if command[0] != "bundle":
                    argv.extend(["--agent", "codex"])
                out, err = StringIO(), StringIO()
                with (patch.object(sys, "argv", argv), redirect_stdout(out), redirect_stderr(err),
                      self.assertRaises(SystemExit) as stop):
                    cli.main()
                self.assertEqual(stop.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("duplicate JSON key", err.getvalue())
                self.assertNotIn("PRIVATE_FIXTURE", err.getvalue())
                self.assertEqual(path.read_bytes(), raw)
                self.assertEqual(backup.read_bytes(), b'{"theme":"blue"}')
                self.assertEqual(set(path.parent.iterdir()), {path, backup})
                self.assertFalse(self.home.exists() or self.market.parent.exists())

    def test_duplicate_in_backup_is_ignored_like_other_damaged_backups(self):
        path = Path(installer.apply(*self.args)["config"])
        backup = path.with_name(path.name + ".constraint-relay-backup")
        raw = b'{"hooks":{"SessionStart":[{}],"SessionStart":[]}}'
        backup.write_bytes(raw)
        self.assertEqual(installer.plan(*self.args, remove=True)[1], {})
        installer.apply(*self.args, remove=True)
        self.assertEqual(json.loads(path.read_bytes()), {})
        self.assertEqual(backup.read_bytes(), raw)

    def test_names_can_repeat_in_separate_objects_and_differ_in_case(self):
        path = installer.config_path(self.project, "codex")
        path.parent.mkdir()
        original = {"other": [{"label": 1}, {"label": 2, "Label": 3}], "hooks": {"Stop": []}}
        path.write_text(json.dumps(original), encoding="utf-8-sig")
        installer.apply(*self.args)
        installer.apply(*self.args, remove=True)
        self.assertEqual(json.loads(path.read_bytes()), original)

    def build(self):
        return installer.bundle(self.market, self.project, self.home, 3600)

    def test_command_failure_creates_nothing_and_same_destination_can_retry(self):
        with (patch.object(installer, "command", side_effect=["first", ValueError("bad path")]),
              self.assertRaisesRegex(ValueError, "bad path")):
            self.build()
        self.assertFalse(self.market.parent.exists())
        self.assertFalse(self.build()["enabled"])
        hooks = self.market / "plugins/constraint-relay/hooks/hooks.json"
        self.assertEqual(set(json.loads(hooks.read_bytes())["hooks"]), {"SessionStart", "UserPromptSubmit"})

    def test_copied_native_hooks_keep_their_project_scope_when_refreshed(self):
        self.build()
        source = self.market / "plugins/constraint-relay/hooks/hooks.json"
        target = installer.config_path(self.project, "codex")
        target.parent.mkdir()
        target.write_bytes(source.read_bytes())
        self.assertFalse(installer.review(*self.args).changed)
        preview = installer.review(*self.args, budget=1900)
        self.assertEqual(target.read_bytes(), source.read_bytes())
        self.assertTrue(installer.apply(*self.args, budget=1900)["changed"])
        self.assertEqual(json.loads(target.read_bytes()), preview.proposed)
        for event, groups in preview.proposed["hooks"].items():
            self.assertEqual(groups[0]["hooks"][0]["command"],
                             installer.command("codex", event, self.home, 1900, self.project))
        self.assertTrue(installer.apply(*self.args, remove=True)["changed"])

    def test_only_missing_codex_events_inherit_scope(self):
        self.build()
        source = self.market / "plugins/constraint-relay/hooks/hooks.json"
        native = json.loads(source.read_bytes())["hooks"]
        ordinary = installer.review(*self.args).proposed["hooks"]
        target = installer.config_path(self.project, "codex")
        target.parent.mkdir()
        for present, missing in (("SessionStart", "UserPromptSubmit"), ("UserPromptSubmit", "SessionStart")):
            with self.subTest(present=present):
                hooks = {present: native[present]}
                target.write_bytes(json.dumps({"hooks": hooks}).encode("utf-8"))
                self.assertEqual(installer.review(*self.args).proposed["hooks"], native)
                hooks[missing] = ordinary[missing]
                target.write_bytes(json.dumps({"hooks": hooks}).encode("utf-8"))
                self.assertFalse(installer.apply(*self.args)["changed"])

    def test_foreign_native_scope_cannot_be_silently_rebound(self):
        self.build()
        other = self.base / "other"
        target = installer.config_path(other, "codex")
        target.parent.mkdir(parents=True)
        original = (self.market / "plugins/constraint-relay/hooks/hooks.json").read_bytes()
        target.write_bytes(original)
        for action in (installer.review, installer.apply):
            with self.assertRaisesRegex(ValueError, "another project"):
                action(other, "codex", self.home)
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(list(target.parent.iterdir()), [target])

    @contextmanager
    def interrupt_write(self, number, before):
        """Intervene at a particular output, independent of the manifest order."""
        original = Path.open
        writes = []

        def intercept(path, mode="r", *args, **kwargs):
            if path.is_relative_to(self.market) and ("x" in mode or "w" in mode):
                if len(writes) + 1 == number:
                    before(path, writes)
                writes.append(path)
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", intercept):
            yield writes

    def test_partial_writes_roll_back_new_directories_only(self):
        original = Path.open

        @contextmanager
        def partial(path, mode="r", *args, **kwargs):
            with original(path, mode, *args, **kwargs) as file:
                if path.is_relative_to(self.market) and ("x" in mode or "w" in mode):
                    writes.append(path)
                    if len(writes) == number:
                        def fail(data):
                            written = file.write(data[:7])
                            if short_write:
                                return written
                            raise OSError("disk full")
                        writer = Mock(wraps=file)
                        writer.write.side_effect = fail
                        yield writer
                        return
                yield file

        for number in (1, 2, 3):
            for short_write in (False, True):
                with self.subTest(number=number, short_write=short_write):
                    writes = []
                    error = "Incomplete" if short_write else "disk full"
                    with patch.object(Path, "open", partial), self.assertRaisesRegex(OSError, error):
                        self.build()
                    self.assertFalse(self.market.parent.exists())
                    self.assertTrue(self.project.is_dir())

    def test_existing_directory_and_concurrent_files_survive_failure(self):
        self.market.parent.mkdir()
        original = self.market.parent.stat()
        opened = Path.open

        def add_user_files(path, previous):
            (self.market / "notes").mkdir()
            with opened(path, "xb") as file:
                file.write(b"user file")

        with self.interrupt_write(3, add_user_files) as writes, self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual(writes[-1].read_bytes(), b"user file")
        self.assertTrue((self.market / "notes").is_dir())
        self.assertTrue(all(not path.exists() for path in writes[:-1]))
        self.assertTrue(os.path.samestat(original, self.market.parent.stat()))
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual(writes[-1].read_bytes(), b"user file")

    def test_interrupted_build_retains_in_place_edits_and_identical_replacements(self):
        opened = Path.open
        saved = self.base / "saved"

        def edit(path, previous):
            first, second = previous
            with opened(first, "wb") as file:
                file.write(b"edited")
            second.rename(saved)
            with opened(second, "xb") as file:
                file.write(saved.read_bytes())
            raise KeyboardInterrupt

        with self.interrupt_write(3, edit) as writes, self.assertRaises(KeyboardInterrupt):
            self.build()
        self.assertEqual(writes[0].read_bytes(), b"edited")
        self.assertEqual(writes[1].read_bytes(), saved.read_bytes())

    def test_replaced_empty_directory_is_not_ours_to_remove(self):
        def replace(path, previous):
            folder = previous[0].parent
            folder.rename(self.base / "saved")
            folder.mkdir()
            raise OSError("interrupted")

        with self.interrupt_write(2, replace) as writes, self.assertRaisesRegex(OSError, "interrupted"):
            self.build()
        self.assertEqual(list(writes[0].parent.iterdir()), [])
        self.assertTrue((self.base / "saved" / writes[0].name).is_file())

    def test_directory_failure_preserves_the_existing_parent_and_empty_target(self):
        self.market.parent.mkdir()
        sibling = self.market.parent / "notes"
        sibling.write_bytes(b"keep")
        mkdir = Path.mkdir

        def fail(path, *args, **kwargs):
            if path == self.market / ".agents/plugins":
                raise PermissionError("cannot create index directory")
            mkdir(path, *args, **kwargs)

        with patch.object(Path, "mkdir", fail), self.assertRaisesRegex(PermissionError, "index directory"):
            self.build()
        self.assertEqual(list(self.market.parent.iterdir()), [sibling])
        self.assertEqual(sibling.read_bytes(), b"keep")
        self.market.mkdir()
        identity = self.market.stat()
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertTrue(os.path.samestat(identity, self.market.stat()))
        self.assertEqual(list(self.market.iterdir()), [])

    def test_edit_during_rollback_read_is_kept(self):
        original = Path.open
        created = []

        @contextmanager
        def intervene(path, mode="r", *args, **kwargs):
            if path.is_relative_to(self.market) and "x" in mode:
                if created:
                    raise OSError("second file failed")
                created.append(path)
            with original(path, mode, *args, **kwargs) as file:
                yield file
            if path in created and mode == "rb":
                with original(path, "wb") as file:
                    file.write(b"updated during cleanup")

        with patch.object(Path, "open", intervene), self.assertRaisesRegex(OSError, "second file failed"):
            self.build()
        self.assertEqual(created[0].read_bytes(), b"updated during cleanup")
