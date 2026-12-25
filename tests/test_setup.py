from io import StringIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from constraint_relay import installer, setup


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "示例 project"
        self.project.mkdir()
        self.home = Path(tmp.name) / "state"
        args = SimpleNamespace(project=None, agent="codex", budget=3600)
        with patch.object(setup.Launcher, "render"):
            self.app = setup.Launcher(Mock(), args, self.home)
        self.addCleanup(self.app.close)

    def test_run_renders_without_starting_services_or_installing(self):
        args = SimpleNamespace(project=self.project, agent="claude", budget=2400)
        tk = MagicMock()
        tk.Tk.return_value.winfo_fpixels.return_value = 620
        tk.Tk.return_value.winfo_screenwidth.return_value = 1280
        tk.Tk.return_value.winfo_screenheight.return_value = 720
        tk.Frame.return_value.winfo_reqheight.return_value = 600
        with patch.dict("sys.modules", tkinter=tk), patch.object(
                setup.dashboard, "server") as server, patch.object(setup.installer, "apply") as apply:
            self.assertEqual(setup.run(args, self.home), 0)
            tk.Tk.return_value.mainloop.assert_called_once()
            labels = [call.kwargs["text"] for call in tk.Button.call_args_list]
            self.assertIn("启用项目钩子", labels)
            self.assertIn("English", labels)
            apply.assert_not_called()
            server.assert_not_called()

    def test_no_tk_or_display(self):
        args = SimpleNamespace(agent="claude")
        broken = SimpleNamespace(Tk=Mock(side_effect=RuntimeError("no display")), TclError=RuntimeError)
        for module in (None, broken):
            with patch.dict("sys.modules", tkinter=module), patch("sys.stderr", new_callable=StringIO) as err:
                self.assertEqual(setup.run(args, self.home), 1)
                self.assertIn("doctor --agent claude", err.getvalue())
                self.assertIn("DISPLAY", err.getvalue())

    def test_gemini_review_and_stored_counts(self):
        self.app.project = self.project
        self.app.agent = "gemini"
        report = dict(project_hooks="match", sessions=17, handoffs=29)
        with patch.object(setup.diagnostics, "check", return_value=report):
            for english in (False, True):
                self.app.english = english
                message = self.app.perform("check")
                self.assertNotIn("/hooks", message)
                self.assertIn("PreCompress", message)
                self.assertIn("next prompt" if english else "下一条提示词", message)
                self.assertIn("17", message)
                self.assertIn("29", message)

    def test_withdrawn_scaled_short_screen(self):
        try:
            import tkinter as tk
        except ImportError as exc:
            self.skipTest(str(exc))
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        root.withdraw()
        self.addCleanup(root.destroy)
        root.tk.call("tk", "scaling", 2.0)  # 144 dpi
        args = SimpleNamespace(project=self.project, agent="gemini", budget=3600)
        with patch.object(root, "winfo_screenheight", return_value=420), patch.object(
                root, "winfo_screenwidth", return_value=580):
            app = setup.Launcher(root, args, self.home)
        self.addCleanup(app.close)
        root.update_idletasks()
        self.assertEqual(root.state(), "withdrawn")
        self.assertEqual(app.scrollbar.winfo_manager(), "grid")
        self.assertLess(app.canvas.yview()[1], 1)
        app.switch()
        app.act("check")
        root.update_idletasks()
        self.assertNotIn("/hooks", " ".join(label.cget("text") for label in app.labels))
        self.assertIn("Stored sessions: 0", app.status.cget("text"))
        self.assertGreater(app.canvas.yview()[0], 0)
        app.canvas.yview_moveto(1)
        root.update_idletasks()
        self.assertEqual(app.canvas.yview()[1], 1)
        self.assertEqual(root.state(), "withdrawn")

    def test_no_implicit_project(self):
        with patch.object(setup.installer, "apply") as apply:
            for action in ("enable", "remove", "inspect", "check"):
                with self.assertRaisesRegex(ValueError, "项目"):
                    self.app.perform(action)
            apply.assert_not_called()
        with patch.object(self.app, "render"):
            self.app.switch()
        with self.assertRaisesRegex(ValueError, "existing project"):
            self.app.perform("enable")

    def test_check_enable_and_confirm_disconnect(self):
        self.app.project = self.project
        self.app.english = True
        for agent in ("codex", "claude", "gemini"):
            with self.subTest(agent=agent):
                self.app.agent = agent
                target = installer.config_path(self.project, agent)
                self.assertIn("No project hooks", self.app.perform("check"))
                self.assertFalse(target.exists())
                self.assertIn("Hooks match", self.app.perform("enable"))
                installed = target.read_bytes()
                self.assertIn(installer.MARKER.encode(), installed)
                with patch.object(self.app, "confirm", return_value=False):
                    self.app.perform("remove")
                self.assertEqual(installed, target.read_bytes())
                with patch.object(self.app, "confirm", return_value=True):
                    self.app.perform("remove")
                self.assertNotIn(installer.MARKER.encode(), target.read_bytes())
        self.assertFalse(self.home.exists())

    def test_private_previews_and_cleanup(self):
        listeners = []
        create = setup.dashboard.server

        def listen(workspace, port):
            self.assertEqual(port, 0)
            listeners.append(create(workspace, port))
            return listeners[-1]

        with patch.object(setup.dashboard, "server", listen), patch.object(
                setup.webbrowser, "open", return_value=True) as browser:
            self.app.perform("demo")
            self.app.perform("demo")
            self.app.project = self.project
            self.app.perform("inspect")
            demo, inspector = listeners
            self.assertTrue(demo.workspace.demo)
            self.assertTrue(demo.workspace.home.is_dir())
            self.assertFalse(inspector.workspace.demo)
            self.assertEqual(inspector.workspace.project, self.project.resolve())
            browser.assert_called_with(f"http://{inspector.authority}/#{inspector.key}")
            self.assertTrue(self.app.demo.worker.daemon)
            self.app.close()
            self.assertFalse(self.app.demo.worker.is_alive())
            self.assertFalse(self.app.inspector.worker.is_alive())
            self.assertFalse(demo.workspace.home.exists())
            self.assertFalse(self.home.exists())
            self.assertFalse(list(self.project.iterdir()))
