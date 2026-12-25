import http.client
from io import StringIO
from pathlib import Path
import shlex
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
        # Keep diagnostic databases and disposable demo data inside this case, too.
        scratch = patch.object(tempfile, "tempdir", tmp.name)
        scratch.start()
        self.addCleanup(scratch.stop)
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
        with (patch.dict("sys.modules", tkinter=tk), patch.object(setup.dashboard, "server") as server,
              patch.object(setup.installer, "apply") as apply, patch.object(setup, "prepare") as prepare):
            self.assertEqual(setup.run(args, self.home), 0)
            tk.Tk.return_value.mainloop.assert_called_once()
            labels = [call.kwargs["text"] for call in tk.Button.call_args_list]
            self.assertIn("启用项目钩子", labels)
            self.assertIn("管理交接偏好", labels)
            self.assertIn("English", labels)
            apply.assert_not_called()
            prepare.assert_not_called()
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

    def test_headless_plugin_fallback_source_and_portable(self):
        for frozen, command in ((False, "python -m constraint_relay"), (True, '"Relay App.exe"')):
            with (self.subTest(frozen=frozen), fail_tk_startup("root", TK_MISMATCH),
                  patch("sys.frozen", frozen, create=True), patch("sys.executable", "Relay App.exe"),
                  patch("sys.stderr", new_callable=StringIO) as err):
                self.assertEqual(setup.run(SimpleNamespace(agent="doubao"), self.home), 1)
                self.assertIn(command + ' prepare --agent doubao --project "PROJECT_PATH"', err.getvalue())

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
        with (patch.object(setup.installer, "apply") as apply, patch.object(setup, "prepare") as prepare,
              patch.object(setup, "_open_folder") as opened, patch.object(setup.dashboard, "server") as server):
            for action in ("enable", "remove", "inspect", "manage", "check", "prepare", "open"):
                with self.assertRaisesRegex(ValueError, "项目"):
                    self.app.perform(action)
            server.assert_not_called()
            apply.assert_not_called()
            prepare.assert_not_called()
            opened.assert_not_called()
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

    def test_prepare_and_open_only_the_selected_host_files(self):
        app = self.app
        app.project, app.english = self.project.resolve(), True
        entries = {"deepseek": "local.patch.yml", "doubao": "plugin", "workbuddy": "constraint-relay.zip"}
        with (patch.object(setup, "_open_folder") as opened,
              patch.object(setup, "prepare", wraps=setup.prepare) as build,
              patch.object(installer, "apply") as apply, patch.object(setup.diagnostics, "check") as check):
            for agent, name in entries.items():
                with self.subTest(agent=agent):
                    app.agent = agent
                    directory = setup.destination(app.project, app.home, agent)
                    entry = directory / name
                    with self.assertRaisesRegex(ValueError, "Build"):
                        app.perform("open")
                    self.assertFalse(directory.exists())
                    message = app.perform("prepare")
                    build.assert_called_with(app.project, app.home, agent, app.budget)
                    self.assertIn(str(entry), message)
                    self.assertTrue(entry.exists())
                    self.assertNotIn("enabled", message.lower())
                    self.assertIn("up to date", app.perform("prepare"))
                    opened.assert_not_called()
                    app.perform("open")
                    opened.assert_called_once_with(entry if agent == "doubao" else directory)
                    opened.reset_mock()
            apply.assert_not_called()
            check.assert_not_called()
        self.assertEqual(list(self.project.iterdir()), [])

    def test_plugin_checks_never_install_or_claim_activation(self):
        app = self.app
        app.project = self.project.resolve()
        with (patch.object(installer, "apply") as apply, patch.object(app, "confirm") as confirm,
              patch.object(setup.diagnostics, "check", wraps=setup.diagnostics.check) as check):
            for agent in ("deepseek", "doubao"):
                with self.subTest(agent=agent):
                    app.agent, app.english, app.budget = agent, True, 3600
                    for action in ("enable", "remove"):
                        with self.assertRaisesRegex(ValueError, "host"):
                            app.perform(action)
                    self.assertIn("No local plugin files", app.perform("check"))
                    app.perform("prepare")
                    message = app.perform("check")
                    check.assert_called_with(app.project, app.home, agent, app.budget)
                    self.assertIn("Check activation in the host", message)
                    self.assertNotIn("installed", message.lower())
                    self.assertNotIn("enabled", message.lower())
                    self.assertNotIn("/hooks", message)
                    app.english = False
                    self.assertIn("确认启用状态", app.perform("check"))
                    app.budget = 2400
                    self.assertIn("预算不同", app.perform("check"))
                    app.english = True
                    self.assertIn("budget differ", app.perform("check"))
            apply.assert_not_called()
            confirm.assert_not_called()
        self.assertEqual(list(self.project.iterdir()), [])

    def test_launcher_checks_the_selected_ledger_before_writing_config_or_plugins(self):
        app = self.app
        app.project = self.project.resolve()
        self.home.mkdir()
        (self.home / "ledger.sqlite3").mkdir()
        for app.agent, action in (("deepseek", "prepare"), ("codex", "enable")):
            with self.subTest(host=app.agent), self.assertRaisesRegex(ValueError, "ledger.sqlite3"):
                app.perform(action)
        self.assertFalse((self.home / "plugins").exists())
        self.assertFalse((app.project / ".codex").exists())

    def test_accepting_code_cli_storage_keeps_the_desktop_zip_in_place(self):
        app = self.app
        app.project, app.agent, app.english = self.project.resolve(), "workbuddy", True
        existing = (self.project.parent / "previous ledger").resolve()
        installer.apply(app.project, app.agent, existing, 1830)
        app.perform("prepare")
        output = app.package_folder()
        zip_file = output / "constraint-relay.zip"
        original = zip_file.read_bytes()
        with patch("tkinter.messagebox.askyesnocancel", return_value=True):
            app.perform("enable")
        self.assertEqual((app.home, app.budget), (existing, 1830))
        self.assertEqual(app.package_folder(), output)
        with patch.object(setup, "_open_folder") as opened:
            app.perform("open")
            opened.assert_called_once_with(output)
        self.assertIn("up to date", app.perform("prepare"))
        self.assertEqual(zip_file.read_bytes(), original)
        self.assertFalse((existing / "plugins").exists())

    def test_workbuddy_cli_hooks_are_independent_of_desktop_skill(self):
        app = self.app
        app.project, app.agent, app.english = self.project.resolve(), "workbuddy", True
        config = app.project / ".codebuddy" / "settings.local.json"
        archive = setup.destination(app.project, app.home, app.agent) / "constraint-relay.zip"
        self.assertIn("Skills > Upload skill", app.perform("prepare"))
        before = archive.read_bytes()
        self.assertIn("No Code CLI hooks", app.perform("check"))
        self.assertFalse(config.exists())
        with (patch.object(installer, "apply", wraps=installer.apply) as apply,
              patch.object(setup.diagnostics, "check", wraps=setup.diagnostics.check) as check):
            self.assertIn("Code CLI hooks match", app.perform("enable"))
            apply.assert_called_once_with(app.project, "workbuddy", app.home, app.budget, expected=frozenset())
            check.assert_called_once_with(app.project, app.home, "workbuddy", app.budget)
            installed = config.read_bytes()
            self.assertIn(installer.MARKER.encode(), installed)
            with patch.object(app, "confirm", return_value=False):
                app.perform("remove")
            self.assertEqual(config.read_bytes(), installed)
            with patch.object(app, "confirm", return_value=True):
                self.assertIn("Code CLI hooks removed", app.perform("remove"))
            apply.assert_called_with(app.project, "workbuddy", app.home, app.budget, remove=True)
        self.assertNotIn(installer.MARKER.encode(), config.read_bytes())
        self.assertEqual(archive.read_bytes(), before)

    def test_open_folder_never_uses_a_shell(self):
        directory = self.project.resolve() / "插件 & $(example) 'space'"
        directory.mkdir()
        with (patch.object(setup.os, "startfile", create=True) as startfile,
              patch.object(setup.subprocess, "Popen") as popen, patch.object(setup.threading, "Thread") as thread):
            with patch("sys.platform", "win32"):
                setup._open_folder(directory)
                startfile.assert_called_once_with(str(directory))
                popen.assert_not_called()
            for platform, opener in (("darwin", "open"), ("linux", "xdg-open")):
                with self.subTest(platform=platform), patch("sys.platform", platform):
                    setup._open_folder(directory)
                    popen.assert_called_with([opener, str(directory)])
                    thread.assert_called_with(target=popen.return_value.wait, daemon=True)
            startfile.assert_called_once()

    def test_dsh_display_command_quotes_the_patch_as_one_argument(self):
        path = "/示例/O'Brien & O’Neill $sample/local.patch.yml"
        with patch("sys.platform", "win32"):
            self.assertEqual(setup._dsh_command(path), "dsh web --patch '/示例/O''Brien & O’’Neill $sample/local.patch.yml'")
        with patch("sys.platform", "linux"):
            self.assertEqual(shlex.split(setup._dsh_command(path)), ["dsh", "web", "--patch", path])

    def test_each_agent_keeps_its_own_preview_and_inspection_scope(self):
        app = self.app
        app.project = self.project.resolve()
        with (patch.object(app.demo, "open", return_value=True) as demo,
              patch.object(app.inspector, "open", return_value=True) as inspect,
              patch.object(app.manager, "open", return_value=True) as manage):
            for agent in setup.HOSTS:
                app.agent = agent
                for english in (False, True):
                    app.english = english
                    hint = "memory list" if english else "记忆清单"
                    self.assertNotIn(hint, app.perform("demo"))
                    self.assertNotIn(hint, app.perform("inspect"))
                    message = app.perform("manage")
                    self.assertIn(hint, message)
                    self.assertIn("quote details" if english else "原话详情", message)
                demo.assert_called_with(app.project, app.home, agent, app.budget, demo=True)
                inspect.assert_called_with(app.project, app.home, agent, app.budget, demo=False)
                manage.assert_called_with(app.project, app.home, agent, app.budget, manage_memory=True)

    def test_preferences_have_separate_credentials_and_stop_on_close(self):
        app = self.app
        app.project = self.project.resolve()
        with (patch.object(setup.webbrowser, "open", return_value=True) as browser,
              patch.object(setup.dashboard, "Workspace", wraps=setup.dashboard.Workspace) as workspace):
            app.perform("inspect")
            self.assertFalse(workspace.call_args.kwargs["manage_memory"])
            reader = app.inspector.url
            app.perform("manage")
            self.assertTrue(workspace.call_args.kwargs["manage_memory"])
            manager = app.manager.url
            app.perform("inspect")
            browser.assert_called_with(reader)
            app.perform("manage")
            browser.assert_called_with(manager)
            self.assertEqual(workspace.call_count, 2)

        origin, token = manager.split("/#")
        read_origin, read_token = reader.split("/#")
        self.assertNotEqual(origin, read_origin)
        self.assertNotEqual(token, read_token)
        client = http.client.HTTPConnection(origin.removeprefix("http://"), timeout=4)
        self.addCleanup(client.close)

        def view(key):
            client.request("POST", "/api", "{}", {"Origin": origin, "X-Relay": key})
            response = client.getresponse()
            response.read()
            return response.status

        self.assertEqual(view(read_token), 403)
        self.assertEqual(view(token), 200)
        app.close()
        self.assertFalse(app.manager.worker.is_alive())
        self.assertFalse(app.inspector.worker.is_alive())
        # A browser may keep an authenticated TCP connection open past shutdown.
        self.assertEqual(view(token), 403)
        self.assertFalse(self.home.exists())
        self.assertEqual(list(self.project.iterdir()), [])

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
            self.assertTrue(demo.workspace.manage_memory)
            self.assertTrue(demo.workspace.home.is_dir())
            self.assertFalse(inspector.workspace.demo)
            self.assertFalse(inspector.workspace.manage_memory)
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

    def withdrawn_launcher(self, project=None, agent="codex", scale=2.0, screen=(580, 420)):
        try:
            root = setup._tk_root()
        except setup._TkUnavailable as exc:
            self.skipTest(str(exc))
        root.withdraw()
        self.addCleanup(root.destroy)
        root.tk.call("tk", "scaling", scale)
        args = SimpleNamespace(project=project, agent=agent, budget=3600)
        with patch.object(root, "winfo_screenheight", return_value=screen[1]), patch.object(
                root, "winfo_screenwidth", return_value=screen[0]), patch.object(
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

    def test_reveal_follows_latest_focus_on_a_short_screen(self):
        root, app = self.withdrawn_launcher(self.project, scale=192 / 72)
        first, last = app.controls["language"], app.controls["demo"]
        # Deliver the bindings without giving the withdrawn window OS focus.
        for old, new in ((first, last), (last, first)):
            old.event_generate("<FocusIn>")
            new.event_generate("<FocusIn>")
            root.update_idletasks()
            top = new.winfo_rooty() - app.body.winfo_rooty()
            self.assertGreaterEqual(top, app.canvas.canvasy(0))
            self.assertLessEqual(top + new.winfo_height(), app.canvas.canvasy(app.canvas.winfo_height()))

    def test_pending_reveal_cancelled_on_rebuild_and_close(self):
        root, app = self.withdrawn_launcher(self.project)

        def pending():
            return set(root.tk.splitlist(root.tk.call("after", "info")))

        with patch.object(app, "perform", return_value="Done"):
            for change in (app.switch, lambda: app.select("gemini"), app.close):
                root.update_idletasks()
                before = pending()
                app.controls["check"].event_generate("<FocusIn>")
                app.act("check")
                jobs = pending() - before
                self.assertEqual(len(jobs), 1)
                change()
                self.assertFalse(jobs & pending())

    def test_destroy_cancels_focus_before_launcher_close(self):
        root, app = self.withdrawn_launcher(self.project)
        before = root.tk.call("after", "info")
        app.controls["demo"].event_generate("<FocusIn>")
        self.assertNotEqual(root.tk.call("after", "info"), before)
        app.body.destroy()
        self.assertEqual(root.tk.call("after", "info"), before)

    def test_onboarding_shortcuts_and_project_actions(self):
        root, app = self.withdrawn_launcher()
        with (patch.object(app.demo, "open", return_value=True) as demo,
              patch.object(setup.installer, "apply") as apply,
              patch.object(setup, "prepare") as build,
              patch("tkinter.filedialog.askdirectory", return_value=str(self.project))):
            self.assertEqual(list(app.host_buttons), ["codex", "claude", "gemini", "deepseek", "doubao", "workbuddy"])
            for agent in reversed(app.host_buttons):
                app.host_buttons[agent].invoke()
                actions = [button for row in app.button_rows[1:] for button in row.winfo_children()]
                self.assertIn(app.controls["manage"], actions)
                self.assertTrue(all(str(b["state"]) == "disabled" for b in actions))
                self.assertTrue(all(not root.tk.getboolean(b["takefocus"]) for b in actions))
            self.assertEqual(app.controls["browse"]["bg"], "#1869d7")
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
            actions = [button for row in app.button_rows[1:] for button in row.winfo_children()]
            self.assertTrue(all(str(b["state"]) == "normal" for b in actions))
            self.assertNotEqual(app.controls["browse"]["bg"], setup.BLUE)
            self.assertEqual([b["text"] for b in actions if b["bg"] == setup.BLUE],
                             ["Enable project hooks"])
            apply.assert_not_called()
            build.assert_not_called()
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
            # Size for exactly three columns even under different system fonts.
            width = (app.host_width + 1) * 3 + app.px(60) + 4
            app.canvas.event_generate("<Configure>", width=width, height=344)
            root.update_idletasks()
            self.assertEqual(app.host_columns, 3)
            for key, agent in (("<Left>", "workbuddy"), ("<Up>", "gemini"), ("<Right>", "deepseek"),
                               ("<Down>", "codex"), ("<Right>", "claude"), ("<Down>", "doubao"),
                               ("<End>", "workbuddy"), ("<Home>", "codex")):
                press(app.controls["host"], key)
                self.assertEqual(app.agent, agent)
                self.assertEqual(app.host_choice.get(), agent)
                self.assertIs(app.controls["host"], app.host_buttons[agent])
                focusable = [a for a, b in app.host_buttons.items() if root.tk.getboolean(b["takefocus"])]
                self.assertEqual(focusable, [agent])
                target = (setup.destination(app.project, app.home, agent) if agent in ("deepseek", "doubao")
                          else installer.config_path(app.project, agent))
                self.assertIn(str(target), app.config_label["text"])
                self.assertEqual(app.host_columns, 3)
            app.canvas.event_generate("<Configure>", width=width - app.host_width, height=344)
            root.update_idletasks()
            self.assertEqual(app.host_columns, 2)
            press(app.controls["host"], "<Down>")
            self.assertEqual(app.agent, "gemini")
            act.assert_not_called()
            press(app.controls["check"], "<Return>")
            act.assert_called_once_with("check")
            act.reset_mock()
            press(app.controls["inspect"], "<KP_Enter>")
            act.assert_called_once_with("inspect")
            app.select("workbuddy")
            root.update_idletasks()
            for key in ("prepare", "open", "enable", "check", "remove", "manage"):
                act.reset_mock()
                press(app.controls[key], "<Return>")
                act.assert_called_once_with(key)
        self.assertEqual(root.state(), "withdrawn")

    def test_preferences_follow_the_selected_project_and_agent(self):
        root, app = self.withdrawn_launcher(self.project, scale=96 / 72, screen=(1280, 720))
        other = self.project / "other"
        other.mkdir()
        with (patch.object(app.manager, "open", return_value=True) as manage,
              patch.object(app.manager, "close") as stop,
              patch.object(app.inspector, "open", return_value=True) as inspect,
              patch("tkinter.filedialog.askdirectory", side_effect=["", str(self.project), str(other)])):
            for english in (False, True):
                if english:
                    app.switch()
                for agent in setup.HOSTS:
                    with self.subTest(english=english, agent=agent):
                        app.select(agent)
                        root.update_idletasks()
                        reader, prefs = app.controls["inspect"], app.controls["manage"]
                        self.assertEqual(reader["text"], "Inspect project · read only" if english else "只读查看项目")
                        self.assertEqual(prefs["text"], "Handoff preferences" if english else "管理交接偏好")
                        self.assertEqual(prefs["bg"], setup.PAPER)
                        self.assertTrue(root.tk.getboolean(prefs["takefocus"]))
                        self.assertEqual(reader.winfo_rooty(), prefs.winfo_rooty())
                        self.assertLess(reader.winfo_rootx() + reader.winfo_width(), prefs.winfo_rootx())
            manage.assert_not_called()
            inspect.assert_not_called()
            stop.reset_mock()
            app.controls["manage"].invoke()
            manage.assert_called_once_with(app.project, app.home, app.agent, app.budget, manage_memory=True)
            self.assertIn("quote details", app.status["text"])
            app.controls["inspect"].invoke()
            inspect.assert_called_once_with(app.project, app.home, app.agent, app.budget, demo=False)
            self.assertNotIn("quote details", app.status["text"])
            app.browse()  # Cancel, then reselect the same folder.
            app.browse()
            stop.assert_not_called()
            app.browse()
            stop.assert_called_once_with()
            app.controls["manage"].invoke()
            manage.assert_called_with(other.resolve(), app.home, app.agent, app.budget, manage_memory=True)
            stop.reset_mock()
            app.select("codex")
            stop.assert_called_once_with()
        self.assertFalse(self.home.exists())

    def test_bilingual_package_actions_and_copy_on_720p(self):
        root, app = self.withdrawn_launcher(self.project, scale=96 / 72, screen=(1280, 720))
        names = {"deepseek": ("生成本地插件", "Build local plugin"),
                 "doubao": ("准备个人插件", "Prepare personal plugin"),
                 "workbuddy": ("生成桌面技能", "Build desktop skill")}
        with (patch.object(installer, "apply") as apply, patch.object(setup, "_open_folder") as opened,
              patch.object(root, "clipboard_clear") as clear, patch.object(root, "clipboard_append") as copy):
            for english in (False, True):
                if english:
                    app.switch()
                for agent in names:
                    with self.subTest(english=english, agent=agent):
                        app.host_buttons[agent].invoke()
                        root.update_idletasks()
                        self.assertIn("Doubao" if english else "豆包", app.host_buttons["doubao"]["text"])
                        self.assertEqual(app.controls["prepare"]["text"], names[agent][english])
                        self.assertEqual(app.controls["prepare"]["bg"], setup.BLUE)
                        self.assertNotIn("copy", app.controls)
                        self.assertNotIn("/hooks", app.review_label["text"])
                        if agent == "workbuddy":
                            self.assertIn("Code CLI", app.controls["enable"]["text"])
                            self.assertIn("Code CLI", app.controls["check"]["text"])
                            self.assertIn("Code CLI", app.controls["remove"]["text"])
                            self.assertIn(".codebuddy", app.config_label["text"])
                            desktop = app.controls["prepare"]
                            self.assertGreater(app.controls["enable"].winfo_rooty(),
                                               desktop.winfo_rooty() + desktop.winfo_height())
                            self.assertIn("Skills > Upload skill" if english else "技能 > 上传技能",
                                          app.review_label["text"])
                        else:
                            self.assertNotIn("enable", app.controls)
                            self.assertNotIn("remove", app.controls)
                        if agent == "doubao":
                            self.assertTrue(app.config_label["text"].endswith("plugin"))
                            for term in ("dbx", "plugin/", "UserPromptSubmit", "parent" if english else "上级目录",
                                         "Export or copy" if english else "导出或复制"):
                                self.assertIn(term, app.review_label["text"])
                        app.controls["prepare"].invoke()
                        root.update_idletasks()
                        self.assertEqual(app.status["fg"], setup.SUCCESS, app.status["text"])
                        if agent == "deepseek":
                            self.assertIn("dsh web --patch", app.status["text"])
                            self.assertIn("local.patch.yml", app.status["text"])
                        clear.assert_not_called()
                        copy.assert_not_called()
                        opened.assert_not_called()
                        app.controls["copy"].invoke()
                        clear.assert_called_once()
                        copy.assert_called_once_with(app.status["text"].splitlines()[-1])
                        app.controls["open"].invoke()
                        opened.assert_called_once_with(app.package_folder())
                        self.assertNotIn("copy", app.controls)
                        clear.reset_mock()
                        copy.reset_mock()
                        opened.reset_mock()
                        self.assertEqual(root.state(), "withdrawn")
            apply.assert_not_called()
        self.assertEqual(list(self.project.iterdir()), [])

    def test_narrow_project_actions_stack_even_when_both_labels_fit(self):
        root, app = self.withdrawn_launcher(self.project, scale=96 / 72)
        reader, prefs = app.controls["inspect"], app.controls["manage"]
        # Reproduce compact font metrics without relying on a particular system font.
        reader.configure(text="查看")
        prefs.configure(text="偏好")
        for width in (343, 480, 343):
            with self.subTest(width=width):
                app.canvas.event_generate("<Configure>", width=width, height=344)
                root.update_idletasks()
                self.assertEqual(root.state(), "withdrawn")
                self.assertLessEqual(reader.winfo_reqwidth() + app.px(8) + prefs.winfo_reqwidth(),
                                     reader.master.winfo_width())
                if width == 343:
                    self.assertGreater(prefs.winfo_rooty(), reader.winfo_rooty() + reader.winfo_height())
                    self.assertEqual(reader.winfo_width(), reader.master.winfo_width())
                    self.assertEqual(prefs.winfo_width(), reader.master.winfo_width())
                else:
                    self.assertEqual(reader.winfo_rooty(), prefs.winfo_rooty())
                    self.assertLess(reader.winfo_rootx() + reader.winfo_width(), prefs.winfo_rootx())

    def test_withdrawn_resize_both_languages_at_double_scale(self):
        root, app = self.withdrawn_launcher(self.project, scale=192 / 72)
        for english in (False, True):
            if english:
                app.switch()
            for agent in ("codex", "deepseek", "doubao", "workbuddy"):
                app.select(agent)
                if agent in setup.PACKAGED:
                    app.controls["prepare"].invoke()
                widths = (343, 1350, 360, 392, 405) if agent == "codex" else (343, 1350, 540)
                for width in widths:
                    with self.subTest(english=english, agent=agent, width=width):
                        app.canvas.event_generate("<Configure>", width=width, height=344)
                        root.update_idletasks()
                        self.assertEqual(app.body.winfo_width(), width)
                        self.assertGreater(app.path.winfo_width(), 150)
                        reader, prefs = app.controls["inspect"], app.controls["manage"]
                        if width == 343:
                            self.assertGreater(prefs.winfo_rooty(), reader.winfo_rooty() + reader.winfo_height())
                        elif width == 1350:
                            self.assertEqual(reader.winfo_rooty(), prefs.winfo_rooty())
                        controls = [control for control, _ in app.inline.values()]
                        for row in app.button_rows:
                            controls.extend(row.winfo_children())
                        for widget in controls + app.labels:
                            self.assertLessEqual(widget.winfo_reqwidth(), widget.winfo_width(), widget["text"])
                            self.assertLessEqual(widget.winfo_reqheight(), widget.winfo_height(), widget["text"])
                        self.assertEqual(root.state(), "withdrawn")

    def test_empty_folder_hint_fits_at_double_scale(self):
        self.check_empty_folder_hint(192)

    def test_empty_folder_hint_fits_at_triple_scale(self):
        self.check_empty_folder_hint(288)

    def check_empty_folder_hint(self, dpi):
        root, app = self.withdrawn_launcher(scale=dpi / 72)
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
