"""Native project setup. Importing this module never creates a Tk interpreter."""
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import threading
import webbrowser

from . import __version__, dashboard, diagnostics, installer


PAPER, INK, MUTED = "#fcfbf9", "#202734", "#57657c"
BLUE, HOVER, WASH = "#1869d7", "#1157bb", "#e6f0ff"
LINE, TINT, DISABLED = "#dce2eb", "#f2f5f9", "#79869a"
SUCCESS, ERROR = "#107356", "#af3838"
HOSTS = {"codex": "Codex", "claude": "Claude Code", "gemini": "Gemini CLI"}


def _lighthouse(tk, root, size):
    """Small Tk image for both the wordmark and the window icon, in icon.svg units."""
    image = tk.PhotoImage(master=root, width=size, height=size)
    for row in range(size):
        y = (row + .5) * 40 / size
        edge = max(0, abs(y - 20) - 9)
        inset = round((11 - (121 - edge * edge) ** .5) * size / 40)
        colors = []
        for col in range(inset, size - inset):
            x = abs((col + .5) * 40 / size - 20)
            shade = .8 * y / 40 + .2 * col / size
            color = "#%02x%02x%02x" % (105 - round(81 * shade), 184 - round(103 * shade), 255 - round(52 * shade))
            if 6 < x < 15 and abs(y - 13.7) < .9 + .3 * (x - 6):
                color = "#bfdeff"
            if (5 + .8 * x <= y < 11 or (x < 3.5 and 12 <= y < 16)
                    or (x < 6 and 15 <= y < 18) or (x < 4 + .29 * (y - 18) and 18 <= y < 27 + .28 * x)
                    or (x < 13 and abs(y - 28.7 - min(2.2, .03 * x * x)) < 1.2)):
                color = "#ffffff"
            if x < 1.3 and 21 < y < 25:
                color = "#184fb6"
            colors.append(color)
        image.put("{" + " ".join(colors) + "}", to=(inset, row))
    return image


class Preview:
    """Reuse a private listener until its workspace changes or the demo stops."""

    def __init__(self):
        self.resources = ExitStack()
        self.key = None

    def close(self):
        self.key = None
        self.resources.close()

    def open(self, project, home, agent, budget, demo=False):
        key = (None if demo else project, home, agent, budget, demo)
        if key != self.key or not self.worker.is_alive():
            self.close()
            with ExitStack() as stack:
                if demo:
                    tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="relay-demo-")))
                    project, home = tmp / "atlas-web", tmp / "state"
                ws = dashboard.Workspace(project, home, agent, budget, demo)
                httpd = stack.enter_context(dashboard.server(ws, 0))
                self.worker = threading.Thread(target=httpd.serve_forever, args=(0.1,), daemon=True)
                self.worker.start()
                stack.callback(self.worker.join)
                stack.callback(httpd.shutdown)
                self.url = f"http://{httpd.authority}/#{httpd.key}"
                self.resources = stack.pop_all()
                self.key = key
        try:
            opened = webbrowser.open(self.url)
        except Exception:
            self.close()
            raise
        if not opened:
            self.close()
        return opened


class Launcher:
    def __init__(self, root, args, home):
        self.root = root
        self.home = home.resolve()
        self.project = args.project.resolve() if args.project else None
        self.agent, self.budget = args.agent, args.budget
        self.english = False
        self.demo, self.inspector = Preview(), Preview()
        root.title(f"Constraint Relay  {__version__}")
        root.configure(bg=PAPER)
        root.resizable(True, True)
        self.render()

    def tr(self, zh, en):
        return en if self.english else zh

    def review(self):
        if self.agent == "gemini":
            return self.tr("请在 Gemini CLI 中手动审核钩子。PreCompress 后要等到下一条提示词才会恢复上下文。",
                           "Review hooks manually in Gemini CLI. Context returns on the next prompt after PreCompress.")
        name = HOSTS[self.agent]
        return self.tr(f"请在 {name} 中用 /hooks 手动审核。", f"Review /hooks in {name}.")

    def switch(self):
        self.english = not self.english
        self.render()

    def select(self, agent):
        if agent != self.agent:
            self.agent = agent
            self.host_choice.set(agent)
            self.refresh_host()
            self.reflow(self.layout_width)
        self.host_buttons[agent].focus_set()
        return "break"

    def refresh_host(self):
        t = self.tr
        for agent, button in self.host_buttons.items():
            chosen = agent == self.agent
            button.configure(text=("✓  " if chosen else "") + HOSTS[agent], takefocus=chosen,
                             font=(self.family, 10, "bold" if chosen else "normal"),
                             fg=BLUE if chosen else MUTED, highlightbackground=WASH if chosen else "white")
        self.controls["host"] = self.host_buttons[self.agent]
        target = installer.config_path(self.project or Path("."), self.agent)
        self.config_label.configure(text=t("配置文件    ", "Config    ") + str(target))
        self.review_label.configure(text=t("已启用 Relay 原生插件时，请勿重复安装。",
                                           "Skip installation if the native Relay plugin is active. ") + self.review())
        self.status.configure(text=t("仅在启用或确认断开时修改配置。启用后会自动检查。",
                                     "Only enabling or confirming disconnect changes configuration. "
                                     "Enabling also runs a self-test."), fg=MUTED)

    def browse(self):
        from tkinter import filedialog
        path = filedialog.askdirectory(parent=self.root, mustexist=True,
                                       title=self.tr("选择项目文件夹", "Choose project folder"),
                                       initialdir=self.project)
        if path:
            self.project = Path(path).resolve()
            self.render()
            self.host_buttons[self.agent].focus_set()

    def confirm(self):
        from tkinter import messagebox
        return messagebox.askyesno(
            self.tr("断开项目连接", "Disconnect project"),
            self.tr("移除以下文件中的 Relay 钩子？已保存的提示词会保留。",
                    "Remove Relay hooks from this file? Saved prompts will remain.")
            + f"\n\n{installer.config_path(self.project, self.agent)}",
            parent=self.root, default=messagebox.NO, icon="warning")

    def perform(self, action):
        t = self.tr
        if action != "demo" and (not self.project or not self.project.is_dir()):
            raise ValueError(t("请选择已有的项目文件夹。", "Choose an existing project folder."))
        params = self.project, self.home, self.agent, self.budget
        if action in ("demo", "inspect"):
            demo = action == "demo"
            preview = self.demo if demo else self.inspector
            if not preview.open(*params, demo=demo):
                raise RuntimeError(t("无法打开默认浏览器。", "Could not open the default browser."))
            return t("已打开本机私密链接。请勿分享，关闭启动器即停止服务。",
                     "Private local link opened. Keep it private. Closing the launcher stops the server.")
        if action == "remove":
            if not self.confirm():
                return t("已取消，配置未更改。", "Cancelled. Configuration unchanged.")
            result = installer.apply(self.project, self.agent, self.home, self.budget, remove=True)
            return (t("已移除项目钩子，保留了本地记录。", "Project hooks removed. Local records retained.")
                    if result["changed"] else t("没有需要移除的钩子。", "No hooks to remove."))
        if action == "enable":
            installer.apply(self.project, self.agent, self.home, self.budget)
        elif action != "check":
            raise ValueError(action)
        try:
            report = diagnostics.check(*params)
        except Exception as exc:
            if action == "enable":
                raise RuntimeError(t("配置已应用，但自检失败。", "Configuration applied. Check failed.")
                                   + f" {exc}") from exc
            raise
        status = {
            "match": t("配置匹配。请在项目目录重启助手。",
                       "Hooks match. Restart the agent in this folder. ") + self.review(),
            "different": t("配置不同，请检查路径和预算。", "Hooks differ. Check paths and budget."),
            "absent": t("尚未安装项目钩子。", "No project hooks installed."),
        }[report["project_hooks"]]
        counts = t("已存储 {sessions} 个会话，{handoffs} 次交接。",
                   "Stored sessions: {sessions}    Handoffs: {handoffs}").format(**report)
        return t("隔离自检通过。", "Isolated test passed. ") + status + "\n" + counts

    def act(self, action):
        try:
            message = self.perform(action)
        except Exception as exc:
            self.status.configure(text=str(exc), fg=ERROR)
        else:
            self.status.configure(text=message, fg=SUCCESS)
        self.root.after_idle(self.reveal, self.status)

    def reveal(self, widget):
        if not widget.winfo_exists():
            return
        self.root.update_idletasks()
        top = widget.winfo_rooty() - self.body.winfo_rooty()
        height = self.canvas.winfo_height()
        bottom = top + widget.winfo_height()
        if top < self.canvas.canvasy(0) or bottom > self.canvas.canvasy(height):
            self.canvas.yview_moveto(min(top, bottom - height + 8) / self.body.winfo_reqheight())

    def px(self, pixels):
        return max(1, round(pixels * self.scale))

    def viewport(self, tk):
        root = self.root
        self.platform = root.tk.call("tk", "windowingsystem")
        self.scale = root.winfo_fpixels("72p") / 96
        self.logo = _lighthouse(tk, root, min(80, self.px(32)))
        width = min(self.px(680), int(root.winfo_screenwidth() * .9))
        height = int(root.winfo_screenheight() * .85)
        root.minsize(min(360, width), min(230, height))
        root.grid_rowconfigure(0, weight=1)
        root.grid_columnconfigure(0, weight=1)
        self.canvas = canvas = tk.Canvas(root, width=width, height=height, bg=PAPER,
                                         highlightthickness=0, bd=0)
        canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar = bar = tk.Scrollbar(root, command=canvas.yview)
        bar.grid(row=0, column=1, sticky="ns")
        self.body = tk.Frame(canvas, bg=PAPER, pady=self.px(16))
        window = canvas.create_window(0, 0, anchor="nw", window=self.body, width=width)
        self.layout_width = width

        def resize(event):
            if event.width == self.layout_width:
                return
            canvas.itemconfigure(window, width=event.width)
            self.reflow(event.width)

        def scroll(first, last):
            bar.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                bar.grid_remove()
            else:
                bar.grid()

        canvas.configure(yscrollcommand=scroll)
        canvas.bind("<Configure>", resize)
        self.body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        root.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-3 if e.delta > 0 else 3, "units"))
        if self.platform == "x11":
            root.bind("<Button-4>", lambda e: canvas.yview_scroll(-3, "units"))
            root.bind("<Button-5>", lambda e: canvas.yview_scroll(3, "units"))
        root.bind("<Prior>", lambda e: canvas.yview_scroll(-1, "pages"))
        root.bind("<Next>", lambda e: canvas.yview_scroll(1, "pages"))
        root.bind("<FocusIn>", lambda e: root.after_idle(self.reveal, e.widget)
                  if isinstance(e.widget, (tk.Button, tk.Radiobutton, tk.Entry)) else None)
        shortcuts = {"o": self.browse, "d": lambda: self.act("demo"), "l": self.switch}
        for key, command in shortcuts.items():
            root.bind(f"<Control-{key}>", lambda e, run=command: run() or "break")
            if self.platform == "aqua":
                root.bind(f"<Command-{key}>", lambda e, run=command: run() or "break")

    def reflow(self, width):
        self.layout_width = width
        margin = min(self.px(30), width // 18)
        self.body.configure(padx=margin)
        available = max(1, width - 2 * margin)
        # Reserve room for Tk's platform-specific button insets at high DPI.
        button_wrap = max(1, available - max(64, self.px(48)))
        gap = self.px(10)
        limits = {}
        compact = available < self.px(205)
        self.brand.configure(font=(self.family, 10 if compact else 13, "bold"))
        for item, (control, side) in self.inline.items():
            control.configure(wraplength=button_wrap)
            space = available - int(control.winfo_reqwidth()) - gap
            # Leave room for the path itself after padding, focus ring and shortcut.
            minimum = self.px(190) if item is self.brand else 0
            if item is self.path.master:
                minimum = max(154, self.px(188)) + 2 * self.px(10) + self.px(4) + int(self.folder_hint.winfo_reqwidth())
            stacked = space < max(available / 2, minimum)
            left = side == "left"
            pad = (0, gap) if left else (gap, 0)
            if stacked:
                control.pack_configure(side="top" if left else "bottom", padx=0, pady=pad)
            else:
                control.pack_configure(side=side, padx=pad, pady=0)
                limits[item] = space
        if not self.project:
            self.path_text.set(self.tr("助手工作目录", "Agent folder") if available < self.px(260) else
                               self.tr("选择你平时启动助手的文件夹", "Your agent’s working folder"))
        for item in self.labels:
            space = limits.get(item, available)
            if item is self.brand:
                space -= int(self.logo.width())
            elif item.master is self.details:
                space -= 2 * self.px(14)
            item.configure(wraplength=max(1, space))
        hosts, actions = self.button_rows
        for row in (hosts, actions):
            for button in row.winfo_children():
                button.configure(wraplength=button_wrap)
        # Equal-width segments need room for the check mark on any of the three agents.
        minimum = max(self.px(132), *(int(b.winfo_reqwidth()) for b in self.host_buttons.values()))
        stacked = (minimum + 1) * len(HOSTS) + 2 > available
        for i, choice in enumerate(self.host_buttons.values()):
            divider = (1, 0) if i else 0
            choice.grid(row=i if stacked else 0, column=0 if stacked else i, sticky="ew",
                        columnspan=len(HOSTS) if stacked else 1,
                        padx=0 if stacked else divider, pady=divider if stacked else 0)
        buttons = actions.winfo_children()
        stacked = sum(b.winfo_reqwidth() + gap for b in buttons) > available
        for i, button in enumerate(buttons):
            side = "right" if button is self.controls["remove"] else "left"
            button.pack_configure(side="top" if stacked else side,
                                  padx=0 if stacked or not i else (gap, 0),
                                  pady=(self.px(5), 0) if stacked and i else 0)

    def render(self):
        import tkinter as tk
        t, px = self.tr, self.px
        initial = not hasattr(self, "canvas")
        focus_key = None
        if initial:
            self.viewport(tk)
        else:
            focused = self.root.focus_get()
            focus_key = next((key for key, widget in self.controls.items() if widget is focused), None)
        body = self.body
        for child in body.winfo_children():
            child.destroy()
        self.labels, self.inline, self.controls = [], {}, {}
        if self.platform == "win32":
            family = "Segoe UI" if self.english else "Microsoft YaHei UI"
        else:
            family = self.root.tk.call("font", "actual", "TkDefaultFont", "-family")
        self.family = family
        shortcut = "⌘" if self.platform == "aqua" else "Ctrl+"
        width = int(self.canvas.cget("width")) if initial else self.layout_width

        def row(gap=0, bg=PAPER):
            frame = tk.Frame(body, bg=bg)
            frame.pack(fill="x", pady=(px(gap) if gap else 0, 0))
            return frame

        def rule():
            tk.Frame(body, bg=LINE, height=1).pack(fill="x", pady=px(14))

        def label(parent, text, size=10, color=INK, weight="normal"):
            item = tk.Label(parent, text=text, font=(family, size, weight), fg=color,
                            bg=parent["bg"], anchor="w", justify="left", bd=0, padx=0, pady=0)
            item.pack(fill="x", expand=True)
            self.labels.append(item)
            return item

        def activate(event):
            event.widget.invoke()
            return "break"

        def button(parent, key, text, command, primary=False, enabled=True, quiet=False, side="left"):
            primary = primary and enabled
            bg, fg = (PAPER, MUTED) if quiet else ("#e9eef5" if enabled else TINT, INK)
            hover_bg, hover_fg = WASH, HOVER
            if primary:
                bg, fg, hover_bg, hover_fg = BLUE, "white", HOVER, "white"
            elif key == "remove":
                hover_bg, hover_fg = "#fff0ee", ERROR
            item = tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                             activebackground=hover_bg, activeforeground=hover_fg,
                             disabledforeground=DISABLED, highlightthickness=1,
                             highlightbackground=bg if primary or quiet else LINE,
                             highlightcolor=HOVER, relief="flat", bd=0, takefocus=enabled,
                             padx=px(6 if quiet else 12), pady=px(6), cursor="hand2" if enabled else "",
                             font=(family, 10, "bold" if primary else "normal"),
                             state="normal" if enabled else "disabled")
            item.pack(side=side, fill="x")
            self.controls[key] = item
            if enabled and self.platform == "win32":
                # Windows Tk only applies active colors while the button is pressed.
                item.bind("<Enter>", lambda e: item.configure(bg=hover_bg, fg=hover_fg))
                item.bind("<Leave>", lambda e: item.configure(bg=bg, fg=fg))
            item.bind("<Return>", activate)
            item.bind("<KP_Enter>", activate)
            return item

        header = row()
        language = button(header, "language", t("English", "中文"), self.switch, quiet=True, side="right")
        self.brand = label(header, "  Constraint Relay", 13, INK, "bold")
        self.brand.configure(image=self.logo, compound="left")
        self.inline[self.brand] = language, "right"
        rule()
        label(row(), t("接入你的项目", "Connect your project"), 18, INK, "bold")
        label(row(4), t("会话压缩或恢复时，让编程助手找回你的目标和约束。",
                        "Restore your goals and constraints when a session resumes or gets compacted."),
              color=MUTED)

        ready = bool(self.project and self.project.is_dir())
        label(row(20), t("项目文件夹", "Project folder"), weight="bold")
        folder = row(7)
        browse = button(folder, "browse", t("选择文件夹…", "Browse…"), self.browse,
                        primary=not ready, side="right")
        field = tk.Frame(folder, bg="white", padx=px(10), highlightthickness=1, highlightbackground=LINE)
        field.pack(fill="both", expand=True)
        self.inline[field] = browse, "right"
        self.folder_hint = tk.Label(field, text=shortcut + "O", font=(family, 9), fg=MUTED,
                                    bg="white", bd=0, cursor="hand2")
        self.folder_hint.pack(side="right", padx=(px(4), 0))
        self.folder_hint.bind("<Button-1>", lambda e: self.browse() or "break")
        self.path_text = tk.StringVar(master=body, value=str(self.project) if self.project else "")
        self.path = path = tk.Entry(field, textvariable=self.path_text, state="readonly", takefocus=ready,
                                    relief="flat", readonlybackground="white", bd=0,
                                    fg=INK if self.project else MUTED, font=(family, 10), width=1,
                                    highlightthickness=0, selectbackground=BLUE, selectforeground="white")
        self.controls["path"] = path
        path.pack(fill="both", expand=True, ipady=px(7))
        path.bind("<FocusIn>", lambda e: field.configure(highlightbackground=BLUE))
        path.bind("<FocusOut>", lambda e: field.configure(highlightbackground=LINE))
        path.bind("<Return>", lambda e: self.browse() or "break")
        path.bind("<KP_Enter>", lambda e: self.browse() or "break")
        if self.project:
            path.bind("<Configure>", lambda e: path.xview_moveto(1))
        else:
            path.configure(cursor="hand2")
            path.bind("<Button-1>", lambda e: self.browse() or "break")
        label(row(18), t("编程助手", "Coding agent"), weight="bold")
        hosts = row(7, LINE)
        hosts.configure(padx=1, pady=1)
        self.host_choice = tk.StringVar(master=body, value=self.agent)
        self.host_buttons = {}
        agents = list(HOSTS)
        for i, (agent, name) in enumerate(HOSTS.items()):
            choice = tk.Radiobutton(hosts, text=name, variable=self.host_choice, value=agent,
                                    command=lambda a=agent: self.select(a),
                                    indicatoron=False, relief="flat", offrelief="flat", bd=0,
                                    bg="white", selectcolor=WASH, activebackground=WASH, activeforeground=HOVER,
                                    highlightcolor=HOVER, highlightthickness=1, cursor="hand2",
                                    padx=px(10), pady=px(7))
            hosts.grid_columnconfigure(i, weight=1, uniform="agents")
            choice.bind("<Return>", activate)
            choice.bind("<KP_Enter>", activate)
            for key, delta in (("Left", -1), ("Up", -1), ("Right", 1), ("Down", 1)):
                adjacent = agents[(i + delta) % len(agents)]
                choice.bind(f"<{key}>", lambda e, a=adjacent: self.select(a))
            self.host_buttons[agent] = choice

        self.details = row(12, TINT)
        self.details.configure(padx=px(14), pady=px(10))
        self.config_label = label(self.details, "", 9, MUTED)
        storage = label(self.details, t("本地记录    ", "Storage    ") + str(self.home / "ledger.sqlite3"), 9, MUTED)
        storage.pack_configure(pady=(px(4), 0))
        label(row(12), t("提示词以明文保存在本机，部分内容会发送给模型。脱敏可能遗漏，请勿输入密钥。",
                         "Prompts are stored locally without encryption. Excerpts go to your model. "
                         "Redaction can miss secrets."), 9, MUTED)
        self.review_label = label(row(4), "", 9, MUTED)
        actions = row(18)
        button(actions, "enable", t("启用项目钩子", "Enable project hooks"), lambda: self.act("enable"), True, ready)
        button(actions, "check", t("自检", "Self-test"), lambda: self.act("check"), enabled=ready)
        button(actions, "inspect", t("只读查看项目", "Inspect project · read only"),
               lambda: self.act("inspect"), enabled=ready, quiet=True)
        button(actions, "remove", t("断开连接", "Disconnect"), lambda: self.act("remove"),
               enabled=ready, quiet=True)
        self.status = label(row(9), "", 9, MUTED)
        rule()
        demo = row()
        preview = button(demo, "demo", t("体验临时演示", "Try disposable demo") + f"   {shortcut}D",
                         lambda: self.act("demo"))
        hint = label(demo, t("仅使用本机示例，不调用模型，不修改配置。",
                             "Local examples only. No model calls or configuration changes."), 9, MUTED)
        self.inline[hint] = preview, "left"
        self.refresh_host()
        self.button_rows = [hosts, actions]
        self.reflow(width)
        if initial:
            self.root.update_idletasks()
            height = min(self.body.winfo_reqheight(), int(self.canvas.cget("height")))
            self.canvas.configure(height=height)
            # Keep the window steady when a longer message needs a scrollbar.
            self.root.geometry(f"{width}x{height}")
            # On Windows iconphoto creates the native window, so set it after measuring.
            try:
                self.root.iconphoto(False, self.logo)
            except tk.TclError:
                pass  # Some window managers do not support application icons.
        self.controls.get(focus_key, self.host_buttons[self.agent] if ready else browse).focus_set()

    def close(self):
        try:
            self.inspector.close()
        finally:
            self.demo.close()


class _TkUnavailable(Exception):
    def __init__(self, cause, advice="Install Tk or check DISPLAY."):
        super().__init__(str(cause))
        self.advice = advice


def _tk_root():
    """Keep environment failures separate from errors in the launcher itself."""
    try:
        try:
            import tkinter as tk
        except ImportError as exc:
            raise _TkUnavailable(exc) from exc
        try:
            return tk.Tk()
        except tk.TclError as exc:
            raise _TkUnavailable(exc) from exc
    except RuntimeError as exc:
        if str(exc) != "tk.h version (8.5) doesn't match libtk.a version (8.6)":
            raise
        raise _TkUnavailable(exc, "Use a Python distribution with a matching Tk runtime.") from exc


def run(args, home):
    try:
        root = _tk_root()
    except _TkUnavailable as exc:
        command = f'"{Path(sys.executable).name}"' if getattr(sys, "frozen", False) else "python -m constraint_relay"
        print(f"Setup requires tkinter and a graphical desktop ({exc}). "
              f"{exc.advice} For a terminal self-test, run "
              f'{command} doctor --agent {args.agent} --project "PROJECT_PATH"', file=sys.stderr)
        return 1
    launcher = Launcher(root, args, home)
    try:
        root.mainloop()
    finally:
        launcher.close()
    return 0
