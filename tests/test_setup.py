from io import StringIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from constraint_relay import installer, setup


TK_MISMATCH = "tk.h version (8.5) doesn't match libtk.a version (8.6)"


def fail_tk_startup(stage, message):
    if stage == "import":
        original = __import__

        def import_module(name, *args, **kwargs):
            if name == "tkinter":
                raise RuntimeError(message)
            return original(name, *args, **kwargs)

        return patch("builtins.__import__", import_module)
    tk = SimpleNamespace(Tk=Mock(side_effect=RuntimeError(message)), TclError=OSError)
    return patch.dict("sys.modules", tkinter=tk)


class LauncherFixture(unittest.TestCase):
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


class LauncherTests(LauncherFixture):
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

    def test_tk_version_mismatch_reports_recovery_and_skips_native_window(self):
        args = SimpleNamespace(agent="gemini")
        for stage in ("import", "root"):
            with self.subTest(stage=stage), fail_tk_startup(stage, TK_MISMATCH):
                with patch("sys.stderr", new_callable=StringIO) as err:
                    self.assertEqual(setup.run(args, self.home), 1)
                self.assertIn(TK_MISMATCH, err.getvalue())
                self.assertIn("matching Tk runtime", err.getvalue())
                self.assertIn("python -m constraint_relay doctor --agent gemini", err.getvalue())
                with self.assertRaises(unittest.SkipTest) as skipped:
                    NativeWindowTests().withdrawn_launcher()
                self.assertEqual(str(skipped.exception), TK_MISMATCH)

    def test_other_tk_runtime_errors_propagate(self):
        for stage in ("import", "root"):
            for message in ("main thread is not in main loop", TK_MISMATCH + " (unrelated)"):
                with self.subTest(stage=stage, message=message), fail_tk_startup(stage, message):
                    with self.assertRaises(RuntimeError) as error:
                        setup.run(SimpleNamespace(agent="codex"), self.home)
                    self.assertEqual(str(error.exception), message)
                    with self.assertRaises(RuntimeError) as error:
                        NativeWindowTests().withdrawn_launcher()
                    self.assertEqual(str(error.exception), message)

    def test_frozen_tk_failure_suggests_portable_executable(self):
        with (fail_tk_startup("root", TK_MISMATCH), patch("sys.frozen", True, create=True),
              patch("sys.executable", "ConstraintRelay.exe"), patch("sys.stderr", new_callable=StringIO) as err):
            self.assertEqual(setup.run(SimpleNamespace(agent="claude"), self.home), 1)
        self.assertIn('"ConstraintRelay.exe" doctor --agent claude', err.getvalue())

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


class NativeWindowTests(LauncherFixture):
    """Exercise live Tk widgets in a disposable main-thread interpreter."""

    def withdrawn_launcher(self, project=None, agent="codex", scale=2.0):
        try:
            root = setup._tk_root()
        except setup._TkUnavailable as exc:
            self.skipTest(str(exc))
        root.withdraw()
        self.addCleanup(root.destroy)
        root.tk.call("tk", "scaling", scale)
        args = SimpleNamespace(project=project, agent=agent, budget=3600)
        with patch.object(root, "winfo_screenheight", return_value=420), patch.object(
                root, "winfo_screenwidth", return_value=580), patch.object(
                root, "bind", wraps=root.bind) as bind:
            app = setup.Launcher(root, args, self.home)
        self.bindings = {call.args[0]: call.args[1] for call in bind.call_args_list}
        self.addCleanup(app.close)
        root.update_idletasks()
        return root, app

    def test_withdrawn_scaled_short_screen(self):
        root, app = self.withdrawn_launcher(self.project, "gemini")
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

    def test_onboarding_shortcuts_and_project_actions(self):
        root, app = self.withdrawn_launcher()
        with (patch.object(app.demo, "open", return_value=True) as demo,
              patch.object(setup.installer, "apply") as apply,
              patch("tkinter.filedialog.askdirectory", return_value=str(self.project))):
            actions = app.button_rows[-1].winfo_children()
            self.assertTrue(all(str(b["state"]) == "disabled" for b in actions))
            self.assertEqual(app.controls["browse"]["bg"], "#1869d7")
            self.assertTrue(all(not root.tk.getboolean(b["takefocus"]) for b in actions))
            self.bindings["<Control-d>"](None)
            demo.assert_called_once_with(None, app.home, "codex", 3600, demo=True)
            self.bindings["<Control-l>"](None)
            self.assertTrue(app.english)
            self.bindings["<Control-o>"](None)
            self.assertEqual(app.path.get(), str(self.project.resolve()))
            self.assertEqual(str(app.path["state"]), "readonly")
            path = app.path
            app.host_buttons["gemini"].invoke()
            root.update_idletasks()
            self.assertIs(app.path, path)
            self.assertEqual(app.host_choice.get(), "gemini")
            # Windows CI can expose an 8.3 alias in TEMP. The launcher expands it.
            expected = installer.config_path(self.project.resolve(), "gemini")
            self.assertEqual(app.config_label["text"], "Config    " + str(expected))
            self.assertIn("PreCompress", " ".join(label["text"] for label in app.labels))
            actions = app.button_rows[-1].winfo_children()
            self.assertTrue(all(str(b["state"]) == "normal" for b in actions))
            self.assertNotEqual(app.controls["browse"]["bg"], setup.BLUE)
            self.assertEqual([b["text"] for b in actions if b["bg"] == setup.BLUE],
                             ["Enable project hooks"])
            apply.assert_not_called()
        self.assertFalse(self.home.exists())
        self.assertEqual(root.state(), "withdrawn")

    def test_keyboard_navigation_and_focused_action(self):
        root, app = self.withdrawn_launcher(self.project)

        def press(widget, key):
            # Dispatch the actual binding without giving a withdrawn window OS focus.
            script = widget.bind(key)
            self.assertTrue(script)
            widget.bind("<<TestKey>>", script)
            widget.event_generate("<<TestKey>>")
            root.update_idletasks()

        with patch.object(app, "act") as act:
            for key, agent in (("<Left>", "gemini"), ("<Down>", "codex"),
                               ("<Right>", "claude"), ("<Up>", "codex")):
                press(app.controls["host"], key)
                self.assertEqual(app.agent, agent)
                self.assertEqual(app.host_choice.get(), agent)
                self.assertIs(app.controls["host"], app.host_buttons[agent])
                focusable = [a for a, b in app.host_buttons.items() if root.tk.getboolean(b["takefocus"])]
                self.assertEqual(focusable, [agent])
                self.assertIn(str(installer.config_path(self.project.resolve(), agent)), app.config_label["text"])
            act.assert_not_called()
            press(app.controls["check"], "<Return>")
            act.assert_called_once_with("check")
            act.reset_mock()
            press(app.controls["inspect"], "<KP_Enter>")
            act.assert_called_once_with("inspect")
        self.assertEqual(root.state(), "withdrawn")

    def test_withdrawn_resize_both_languages_at_double_scale(self):
        root, app = self.withdrawn_launcher(self.project, scale=192 / 72)
        for english in (False, True):
            if english:
                app.switch()
            for width in (343, 1350, 360, 392, 405):
                with self.subTest(english=english, width=width):
                    app.canvas.event_generate("<Configure>", width=width, height=344)
                    root.update_idletasks()
                    self.assertEqual(app.body.winfo_width(), width)
                    self.assertGreater(app.path.winfo_width(), 150)
                    controls = [control for control, _ in app.inline.values()]
                    for row in app.button_rows:
                        controls.extend(row.winfo_children())
                    for widget in controls + app.labels:
                        self.assertLessEqual(widget.winfo_reqwidth(), widget.winfo_width(), widget["text"])
                        self.assertLessEqual(widget.winfo_reqheight(), widget.winfo_height(), widget["text"])
                    self.assertEqual(root.state(), "withdrawn")

    def test_empty_folder_hint_fits_at_double_scale(self):
        root, app = self.withdrawn_launcher(scale=192 / 72)
        for _ in range(2):
            for width in (343, 1350, 405):
                with self.subTest(english=app.english, width=width):
                    app.canvas.event_generate("<Configure>", width=width, height=344)
                    root.update_idletasks()
                    self.assertEqual(app.body.winfo_width(), width)
                    self.assertTrue(app.path.get().strip())
                    self.assertEqual(app.path.xview(), (0.0, 1.0))
                    self.assertEqual(root.state(), "withdrawn")
            app.switch()
