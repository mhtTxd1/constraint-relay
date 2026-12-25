"""Native project setup. Importing this module never creates a Tk interpreter."""
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import threading
import webbrowser

from . import __version__, dashboard, diagnostics, installer


PAPER, INK, FOREST = "#f8f8f5", "#202320", "#205442"
MUTED, TINT = "#525e57", "#e7eee8"
HOSTS = {"codex": "Codex", "claude": "Claude Code", "gemini": "Gemini CLI"}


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
        root.title("Constraint Relay")
        root.configure(bg=PAPER)
        root.resizable(True, True)
        self.render()

    def tr(self, zh, en):
        return en if self.english else zh

    def review(self):
        if self.agent == "gemini":
            return self.tr("请在 Gemini CLI 中手动审核钩子。PreCompress 后要等到下一条提示词才会恢复上下文。",
                           "Review hooks manually in Gemini CLI. Context returns on the next prompt after PreCompress.")
        return self.tr("请在宿主中用 /hooks 手动审核。", "Review /hooks manually in the host.")

    def switch(self):
        self.english = not self.english
        self.render()

    def select(self, agent):
        self.agent = agent
        self.render()

    def browse(self):
        from tkinter import filedialog
        path = filedialog.askdirectory(parent=self.root, mustexist=True,
                                       title=self.tr("选择项目文件夹", "Choose project folder"),
                                       initialdir=self.project)
        if path:
            self.project = Path(path).resolve()
            self.render()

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
            "match": t("配置匹配。", "Hooks match. ") + self.review(),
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
            self.status.configure(text=str(exc), fg="#903729")
        else:
            self.status.configure(text=message, fg=FOREST)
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

    def viewport(self, tk):
        root = self.root
        width = min(int(root.winfo_fpixels("465p")) + 56, int(root.winfo_screenwidth() * .9))
        height = int(root.winfo_screenheight() * .82)
        root.minsize(min(360, width), min(230, height))
        root.grid_rowconfigure(0, weight=1)
        root.grid_columnconfigure(0, weight=1)
        self.canvas = canvas = tk.Canvas(root, width=width, height=height, bg=PAPER,
                                         highlightthickness=0, bd=0)
        canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar = bar = tk.Scrollbar(root, command=canvas.yview)
        bar.grid(row=0, column=1, sticky="ns")
        self.body = tk.Frame(canvas, bg=PAPER, padx=28, pady=20)
        window = canvas.create_window(0, 0, anchor="nw", window=self.body, width=width)

        def resize(event):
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
        root.bind("<Prior>", lambda e: canvas.yview_scroll(-1, "pages"))
        root.bind("<Next>", lambda e: canvas.yview_scroll(1, "pages"))
        root.bind("<FocusIn>", lambda e: root.after_idle(self.reveal, e.widget)
                  if isinstance(e.widget, tk.Button) else None)

    def reflow(self, width):
        available = max(1, width - 56)
        for item in self.labels:
            item.configure(wraplength=available)
        for row in self.button_rows:
            buttons = row.winfo_children()
            stacked = sum(b.winfo_reqwidth() + 6 for b in buttons) > available
            for button in buttons:
                button.pack_configure(side="top" if stacked else "left", pady=2 if stacked else 0)

    def render(self):
        import tkinter as tk
        t = self.tr
        initial = not hasattr(self, "canvas")
        if initial:
            self.viewport(tk)
        body = self.body
        for child in body.winfo_children():
            child.destroy()
        self.labels, self.button_rows = [], []
        family = "Segoe UI" if self.english else "Microsoft YaHei UI"
        width = int(self.canvas.cget("width")) if initial else self.canvas.winfo_width()

        def row(gap=0):
            frame = tk.Frame(body, bg=PAPER)
            frame.pack(fill="x", pady=(gap, 0))
            return frame

        def label(parent, text, size=10, color=INK, weight="normal", **options):
            item = tk.Label(parent, text=text, font=(family, size, weight), fg=color,
                            bg=PAPER, anchor="w", justify="left", wraplength=max(1, width - 56), **options)
            item.pack(side="left", fill="x", expand=True)
            self.labels.append(item)
            return item

        def button(parent, text, command, primary=False, enabled=True, grow=False, side="left"):
            bg, fg = (FOREST, "white") if primary else (TINT, FOREST)
            item = tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                             activebackground="#173f32", activeforeground="white",
                             relief="flat", bd=0, padx=12, pady=8, cursor="hand2",
                             font=(family, 10, "bold"), state="normal" if enabled else "disabled")
            item.pack(side=side, padx=(0, 6), fill="x", expand=grow)

        header = row()
        button(header, t("English", "中文"), self.switch, side="right")
        label(header, f"Constraint Relay    /    {__version__}", 10, FOREST, "bold")
        label(row(8), t("连接项目", "Connect a project"), 21, INK, "bold")
        label(row(), t("在会话压缩或恢复后，找回之前的目标与约束。",
                       "Restore goals and constraints after compaction or resume."), color=MUTED)
        label(row(16), t("01    项目文件夹", "01    Project folder"), 10, FOREST, "bold")
        folder = row(5)
        button(folder, t("选择文件夹…", "Browse…"), self.browse)
        path = tk.Entry(folder, relief="flat", readonlybackground=PAPER, fg=INK,
                        font=(family, 10), width=24)
        path.insert(0, str(self.project) if self.project else t("未选择项目", "No project selected"))
        path.configure(state="readonly")
        path.pack(side="left", fill="x", expand=True)
        path.xview_moveto(1)
        label(row(13), t("02    编程助手", "02    Coding agent"), 10, FOREST, "bold")
        hosts = row(6)
        for agent, name in HOSTS.items():
            button(hosts, name, lambda a=agent: self.select(a), agent == self.agent, grow=True)

        ready = bool(self.project and self.project.is_dir())
        target = installer.config_path(self.project or Path("."), self.agent)
        label(row(12), t("配置文件  ", "Config   ") + str(target), 9, MUTED)
        label(row(), t("本地记录  ", "Storage   ") + str(self.home / "ledger.sqlite3"), 9, MUTED)
        label(row(9), t("提示词会以明文保存在本机，脱敏可能不完整。请勿输入密钥等敏感信息。",
                        "Prompts are stored locally without encryption. Redaction may miss secrets."), 10)
        label(row(3), t("若已启用 Relay 原生插件，请勿重复安装。",
                        "Skip installation if the native Relay plugin is active. ") + self.review(), 10)
        actions = row(15)
        button(actions, t("启用项目钩子", "Enable project hooks"), lambda: self.act("enable"), True, ready, True)
        button(actions, t("自检", "Self-test"), lambda: self.act("check"), enabled=ready)
        button(actions, t("断开连接", "Disconnect"), lambda: self.act("remove"), enabled=ready)
        self.status = label(row(8), t("仅在点击启用或确认断开后修改配置。",
                                       "Only enabling or confirming disconnect changes configuration."), 9, MUTED)
        tk.Frame(body, bg="#d5ddd6", height=1).pack(fill="x", pady=13)
        previews = row()
        button(previews, t("体验临时演示", "Try disposable demo"), lambda: self.act("demo"), grow=True)
        button(previews, t("只读查看项目", "Inspect project · read only"),
               lambda: self.act("inspect"), enabled=ready, grow=True)
        self.button_rows = [hosts, actions, previews]
        self.reflow(width)
        if initial:
            self.root.update_idletasks()
            self.canvas.configure(height=min(self.body.winfo_reqheight(), int(self.canvas.cget("height"))))

    def close(self):
        try:
            self.inspector.close()
        finally:
            self.demo.close()


def _unavailable(args, exc):
    command = f'"{Path(sys.executable).name}"' if getattr(sys, "frozen", False) else "python -m constraint_relay"
    print(f"Setup requires tkinter and a graphical desktop ({exc}). "
          "Install Tk or check DISPLAY. For a terminal self-test, run "
          f'{command} doctor --agent {args.agent} --project "PROJECT_PATH"', file=sys.stderr)
    return 1


def run(args, home):
    try:
        import tkinter as tk
    except ImportError as exc:
        return _unavailable(args, exc)
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        return _unavailable(args, exc)
    launcher = Launcher(root, args, home)
    try:
        root.mainloop()
    finally:
        launcher.close()
    return 0
