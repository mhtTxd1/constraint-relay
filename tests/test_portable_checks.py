"""Exercise the release checks without building, opening windows or starting hosts."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("portable", ROOT / "packaging/portable.py")
portable = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portable)


class PortableChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def archive(self, omit=None):
        archive = self.root / "relay.zip"
        files = ["ConstraintRelay.exe", "_internal/_tk_data/tk.tcl", "_internal/_tcl_data/init.tcl",
                 "_internal/_tkinter.pyd"]
        files.extend("_internal/constraint_relay/static/" + name for name in
                     ["LUCIDE-LICENSE.txt", *(name for name, _ in portable.FILES.values())])
        with ZipFile(archive, "w") as bundle:
            for name in files:
                if Path(name).name != omit:
                    bundle.writestr("ConstraintRelay/" + name, b"original")
        return archive

    def test_extracted_cli_then_hidden_default_entry_with_disposable_profile(self):
        archive = self.archive()
        before = archive.read_bytes()
        extracted = []

        def check_cli(exe):
            extracted.append(exe)
            self.assertEqual(exe.read_bytes(), b"original")
            self.assertEqual((exe.parent / "_internal/_tk_data/tk.tcl").read_bytes(), b"original")

        def check_gui(argv, *, cwd, env, stdin, creationflags, timeout):
            exe, = extracted
            self.assertEqual(argv, [str(exe)])
            self.assertEqual(cwd.parent, exe.parent.parent)
            self.assertEqual(list(cwd.iterdir()), [])
            for key in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "CODEX_HOME", "TEMP", "TMP"):
                self.assertEqual(env[key], str(cwd))
            self.assertEqual(env["CONSTRAINT_RELAY_HOME"], str(cwd / "state"))
            self.assertIs(stdin, subprocess.DEVNULL)
            self.assertEqual(creationflags, subprocess.CREATE_NO_WINDOW)
            self.assertGreater(timeout, 0)
            script = (exe.parent / "_internal/_tk_data/tk.tcl").read_bytes()
            self.assertIn(b"wm withdraw .", script)
            self.assertIn(b"destroy .", script)
            return f"Constraint Relay  {portable.__version__}\r\n".encode()

        with (patch.object(portable, "verify", side_effect=check_cli),
              patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True),
              patch.object(subprocess, "check_output", side_effect=check_gui)):
            portable.verify_archive(archive)
        self.assertFalse(extracted[0].exists())
        self.assertEqual(archive.read_bytes(), before)

    def test_missing_assets_fail_before_running_the_exe(self):
        with patch.object(portable, "verify") as verify, patch.object(subprocess, "check_output") as run:
            for name in ("ConstraintRelay.exe", "tk.tcl", "init.tcl", "_tkinter.pyd", "ui.js"):
                with self.subTest(name=name), self.assertRaisesRegex(RuntimeError, name):
                    portable.verify_archive(self.archive(omit=name))
            verify.assert_not_called()
            run.assert_not_called()

    def test_no_gui_receipt_fails_even_on_zero_exit(self):
        with (patch.object(portable, "verify"),
              patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True),
              patch.object(subprocess, "check_output", return_value=b""),
              self.assertRaisesRegex(RuntimeError, "launcher")):
            portable.verify_archive(self.archive())

    def test_bundled_docs_follow_build_tag_and_keep_local_and_external_links(self):
        repo = "https://github.com/mhtTxd1/constraint-relay"
        other = "https://github.com/another/project/archive/refs/heads/main.zip"
        source = self.root / "README.md"
        source.write_text(f"""[Source]({repo}/archive/refs/heads/main.zip)
[Releases]({repo}/releases)
[Tagged release]({repo}/releases/tag/v0.7.0) [Tagged source]({repo}/archive/refs/tags/v0.7.0.zip)
<a href="{repo}/releases/download/v0.7.0/ConstraintRelay-0.7.0-windows-x64.zip.sha256">SHA</a>
[Skill]({repo}/releases/download/v0.7.0/ConstraintRelay-0.7.0-workbuddy-skill.zip)
[Online]({repo}/blob/v0.7.0/docs/guide.md#cli)
[CI](../.github/workflows/ci.yml) [Local](docs/guide.md#cli) [Other]({other})
""", encoding="utf-8")
        package = self.root / "package"
        with patch.object(portable, "ROOT", self.root), patch.object(portable, "__version__", "1.2.3"):
            portable.copy_document(source.name, package)
        page = (package / source.name).read_text("utf-8")
        self.assertNotIn("0.7.0", page)
        for link in ("archive/refs/tags/v1.2.3.zip", "releases/tag/v1.2.3",
                     "releases/download/v1.2.3/ConstraintRelay-1.2.3-windows-x64.zip.sha256",
                     "releases/download/v1.2.3/ConstraintRelay-1.2.3-workbuddy-skill.zip",
                     "blob/v1.2.3/docs/guide.md#cli", "blob/v1.2.3/.github/workflows/ci.yml"):
            self.assertIn(f"{repo}/{link}", page)
        self.assertIn("[Local](docs/guide.md#cli)", page)
        self.assertIn(other, page)

    def test_demo_uses_same_isolated_interpreter_selection_as_setup(self):
        setup = (ROOT / "Launch.cmd").read_text("utf-8")
        demo = (ROOT / "Launch-Demo.cmd").read_text("utf-8")
        selection = setup[setup.index("where py"):setup.index("\n)\n") + 2]
        self.assertIn(selection.replace("runner.py setup", "runner.py dashboard --demo"), demo)
