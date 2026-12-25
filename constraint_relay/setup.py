"""Native project setup. Importing this module never creates a Tk interpreter."""
from contextlib import ExitStack
import os
from pathlib import Path, PurePath
import secrets
import shlex
import subprocess
import sys
import tempfile
import threading
import webbrowser

from . import __version__, dashboard, diagnostics, installer
from .hosts import HOSTS, PACKAGED, PROJECT_CONFIGS
from .integrations import PackageChanged, destination, prepare, prepared_status, previous_package
from .path_inputs import validate_storage


PAPER, INK, MUTED = "#fcfbf9", "#202734", "#57657c"
BLUE, HOVER, WASH = "#1869d7", "#1157bb", "#e6f0ff"
LINE, TINT, DISABLED = "#dce2eb", "#f2f5f9", "#79869a"
SUCCESS, ERROR = "#107356", "#af3838"


def _open_folder(directory):
    """Pass a single absolute directory to the platform file manager."""
    if sys.platform == "win32":
        os.startfile(str(directory))
    else:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        process = subprocess.Popen([opener, str(directory)])
        # xdg-open may stay alive with the file manager. Never block Tk on it.
        threading.Thread(target=process.wait, daemon=True).start()


def _dsh_command(entry):
    """For display and explicit copying only. The launcher never runs DSH."""
    if sys.platform == "win32":
        # PowerShell treats typographic single quotes as delimiters too.
        quotes = str.maketrans({q: q * 2 for q in "'‘’‚‛"})
        argument = "'" + entry.translate(quotes) + "'"
    else:
        argument = shlex.quote(entry)
    return "dsh web --patch " + argument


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

    def open(self, project, home, agent, budget, demo=False, *, manage_memory=False):
        key = (None if demo else project, home, agent, budget, demo, manage_memory)
        if key != self.key or not self.worker.is_alive():
            self.close()
            with ExitStack() as stack:
                if demo:
                    tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="relay-demo-")))
                    project, home = tmp / "atlas-web", tmp / "state"
                ws = dashboard.Workspace(project, home, agent, budget, demo, manage_memory=manage_memory)
                httpd = stack.enter_context(dashboard.server(ws, 0))
                self.worker = threading.Thread(target=httpd.serve_forever, args=(0.1,), daemon=True)
                self.worker.start()
                stack.callback(self.worker.join)
                stack.callback(httpd.shutdown)
                # Existing HTTP/1.1 connections can outlive the listening socket.
                stack.callback(setattr, httpd, "key", secrets.token_urlsafe(24))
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
        self.initial = installer.Binding(self.home, self.budget)
        self.explicit_budget = getattr(args, "explicit_budget", False)
        self.english = False
        self._reveal_id = self._reveal_target = None
        self._revealing = False
        self.demo, self.inspector, self.manager = Preview(), Preview(), Preview()
        root.title(f"Constraint Relay  {__version__}")
        root.configure(bg=PAPER)
        root.resizable(True, True)
        self.render()

    def tr(self, zh, en):
        return en if self.english else zh

    def review(self):
        if self.agent == "deepseek":
            return self.tr("用 dsh web --patch 加载 local.patch.yml，然后在 DSH 中启用插件。请勿分享本地目录。",
                           "Use dsh web --patch to load local.patch.yml. "
                           "Enable the plugin in DSH and keep the folder private.")
        if self.agent == "doubao":
            return self.tr("在豆包 PC 端用 dbx 仅加载 plugin/。上级目录含私有启动器，切勿上传。"
                           "本地桥接程序仅记录本项目的 UserPromptSubmit，恢复时请手动导出或复制。",
                           "In Doubao PC, use dbx to load only plugin/. Keep the parent folder and launcher private. "
                           "The local bridge captures only UserPromptSubmit for this project. "
                           "Export or copy to resume.")
        if self.agent == "workbuddy":
            return self.tr("桌面端请在「技能 > 上传技能」导入 ZIP。上下文需手动导入和导出，桌面技能不使用钩子。",
                           "In WorkBuddy Desktop, import the ZIP via Skills > Upload skill. "
                           "Import and export context manually. The desktop skill uses no hooks.")
        if self.agent == "gemini":
            return self.tr("请在 Gemini CLI 中手动审核钩子。PreCompress 后要等到下一条提示词才会恢复上下文。",
                           "Review hooks manually in Gemini CLI. Context returns on the next prompt after PreCompress.")
        name = HOSTS[self.agent]
        return self.tr(f"请在 {name} 中用 /hooks 手动审核。", f"Review /hooks in {name}.")

    def action_groups(self):
        t = self.tr
        views = [("inspect", t("只读查看项目", "Inspect project · read only")),
                 ("manage", t("管理交接偏好", "Handoff preferences"))]
        check = t("自检", "Self-test")
        if self.agent in PACKAGED:
            build = {
                "deepseek": t("生成本地插件", "Build local plugin"),
                "doubao": t("准备个人插件", "Prepare personal plugin"),
                "workbuddy": t("生成桌面技能", "Build desktop skill"),
            }[self.agent]
            folder = t("打开 plugin/", "Open plugin/") if self.agent == "doubao" else t("打开文件夹", "Open folder")
            actions = [("prepare", build), ("open", folder)]
            if self.agent == "workbuddy":
                cli = [
                    ("enable", t("启用 Code CLI 钩子", "Enable Code CLI hooks")),
                    ("check", t("Code CLI 自检", "Test Code CLI")),
                    ("remove", t("断开 Code CLI", "Disconnect Code CLI")),
                ]
                return actions, cli, views
            return actions + [("check", check)], views
        hooks = [("enable", t("启用项目钩子", "Enable project hooks")), ("check", check),
                 ("remove", t("断开连接", "Disconnect"))]
        return hooks, views

    def switch(self):
        self.english = not self.english
        self.render()

    def select(self, agent):
        if agent != self.agent:
            self.manager.close()
            self.use_settings(self.initial)
            self.agent = agent
            self.host_choice.set(agent)
            self.refresh_host()
            self.reflow(self.layout_width)
        self.host_buttons[agent].focus_set()
        return "break"

    def move_host(self, key):
        agents = list(HOSTS)
        stride = self.host_columns if self.host_columns < len(agents) else 1
        index = agents.index(self.agent)
        delta = {"Left": -1, "Right": 1, "Up": -stride, "Down": stride,
                 "Home": -index, "End": len(agents) - 1 - index}
        return self.select(agents[(index + delta[key]) % len(agents)])

    def package_settings(self):
        # The desktop ZIP has no connection to Code CLI's ledger. Its output
        # location must stay put when someone adopts a different hook binding.
        if self.agent == "workbuddy":
            return self.initial
        return installer.Binding(self.home, self.budget)

    def package_folder(self):
        folder = destination(self.project, self.package_settings().home, self.agent)
        # The Doubao parent contains the private, machine-specific capture launcher.
        return folder / "plugin" if self.agent == "doubao" else folder

    def refresh_host(self):
        import tkinter as tk
        self._cancel_reveal()
        t = self.tr
        for agent, button in self.host_buttons.items():
            chosen = agent == self.agent
            button.configure(text=("✓  " if chosen else "") + self.host_names[agent], takefocus=chosen,
                             font=(self.family, 10, "bold" if chosen else "normal"),
                             fg=BLUE if chosen else MUTED, highlightbackground=WASH if chosen else "white")
        self.controls["host"] = self.host_buttons[self.agent]
        guidance = self.review()
        if self.agent in PACKAGED:
            target = (str(self.package_folder()) if self.project else
                      t("选择项目后显示", "Choose a project to see the destination"))
            config = (t("导入目录    ", "Import folder    ") if self.agent == "doubao" else
                      t("输出目录    ", "Output folder    ")) + target
            if self.agent == "workbuddy":
                config += "\nCode CLI    " + str(installer.config_path(self.project or Path("."), self.agent))
                hint = t("Code CLI 钩子记录提示词，在压缩或恢复会话时还原上下文。自检仅检查 Code CLI。",
                         "Code CLI hooks capture prompts and restore context on compact or resume. "
                         "The self-test checks Code CLI only.")
            else:
                hint = t("仅生成本地文件。请在助手中启用或停用插件。",
                         "This only prepares local files. Enable or disable the plugin in the host.")
        else:
            config = t("配置文件    ", "Config    ") + str(installer.config_path(self.project or Path("."), self.agent))
            guidance = t("已启用 Relay 原生插件时，请勿重复安装。",
                         "Skip installation if the native Relay plugin is active. ") + guidance
            hint = t("仅在启用或确认断开时修改配置。启用后会自动检查。",
                     "Only enabling or confirming disconnect changes configuration. Enabling runs a self-test.")
        self.config_label.configure(text=config)
        self.review_label.configure(text=guidance)
        self.clear_copy()
        self.status.configure(text=hint, fg=MUTED)

        # Replace just the action buttons. Keep the project entry and radio group intact.
        for key in self.action_insets:
            self.controls.pop(key)
        for group in self.button_rows[1:]:
            group.destroy()
        del self.button_rows[1:]
        self.action_insets = {}
        for actions in self.action_groups():
            group = tk.Frame(self.actions, bg=PAPER)
            group.pack(fill="x", pady=(self.px(5) if self.action_insets else 0, 0))
            self.button_rows.append(group)
            for key, text in actions:
                button = self.button(group, key, text, lambda k=key: self.act(k), primary=not self.action_insets,
                                     enabled=self.ready, quiet=key in ("inspect", "manage", "remove"))
                # Measure before wrapping so narrow windows can use all available text space.
                text_width = int(self.root.tk.call("font", "measure", button["font"], text))
                self.action_insets[key] = int(button.winfo_reqwidth()) - text_width

    def browse(self):
        from tkinter import filedialog
        path = filedialog.askdirectory(parent=self.root, mustexist=True,
                                       title=self.tr("选择项目文件夹", "Choose project folder"),
                                       initialdir=self.project)
        if path:
            project = Path(path).resolve()
            if project != self.project:
                self.manager.close()
                self.use_settings(self.initial)
            self.project = project
            self.render()
            self.host_buttons[self.agent].focus_set()

    def confirm(self):
        from tkinter import messagebox
        cli = self.agent == "workbuddy"
        return messagebox.askyesno(
            self.tr("断开 Code CLI", "Disconnect Code CLI") if cli else self.tr("断开项目连接", "Disconnect project"),
            (self.tr("移除以下文件中的 Code CLI 钩子？桌面技能和已保存的提示词会保留。",
                     "Remove Code CLI hooks from this file? The desktop skill and saved prompts will remain.")
             if cli else self.tr("移除以下文件中的 Relay 钩子？已保存的提示词会保留。",
                                 "Remove Relay hooks from this file? Saved prompts will remain."))
            + f"\n\n{installer.config_path(self.project, self.agent)}",
            parent=self.root, default=messagebox.NO, icon="warning")

    def update_storage_label(self):
        if hasattr(self, "storage_label"):
            self.storage_label.configure(text=self.tr("本地记录    ", "Storage    ") +
                                         str(self.home / "ledger.sqlite3") + f"    ·    {self.budget:,} B")

    def use_settings(self, settings):
        if (self.home, self.budget) != settings:
            self.inspector.close()
            self.manager.close()
            self.home, self.budget = Path(settings.home).resolve(), settings.budget
            self.update_storage_label()

    def choose_settings(self, previous):
        current = installer.Binding(self.home, self.budget)
        if not previous or previous == {current}:
            return current
        from tkinter import messagebox
        t = self.tr
        title = t("项目设置与启动器不同", "Project and launcher settings differ")
        def describe(binding):
            return f"{binding.home}    ·    {binding.budget:,} B"
        old = next(iter(previous))
        local = (len(previous) == 1 and isinstance(old.home, type(PurePath()))
                 and ".." not in old.home.parts and str(old.home).isprintable()
                 and not str(old.home).startswith(("//", "\\\\")))
        if not local:
            warning = t("原配置包含多个位置或无法在本机直接使用。改用以下设置？旧记录不会移动。",
                        "The saved settings conflict or are not local. Use these settings? Old records won't move.")
            accept = messagebox.askyesno(title, warning + "\n\n" + describe(current),
                                         parent=self.root, default=messagebox.NO, icon="warning")
            return current if accept else None
        ask = t("沿用项目原来的存储位置和预算吗？请先确认路径可信。",
                "Keep the project's storage and budget? Check that you trust the path first.")
        ask += "\n\n" + t("是 · 沿用项目设置", "Yes · Keep project settings") + "\n" + describe(old)
        ask += "\n\n" + t("否 · 使用启动器设置", "No · Use launcher settings") + "\n" + describe(current)
        ask += "\n\n" + t("更换位置后，旧记录留在原处，不会自动迁移。", "Switching storage leaves old records in place.")
        choice = messagebox.askyesnocancel(title, ask, parent=self.root, default=messagebox.CANCEL)
        return None if choice is None else old if choice else current

    def build_package(self, params):
        validate_storage(params[1])
        try:
            return self.prepared_message(prepare(*params))
        except PackageChanged:
            pass
        from tkinter import messagebox
        t = self.tr
        snapshot = previous_package(*params[:3])
        if snapshot is None:
            raise ValueError(t("插件目录已变更，请重试。", "Plugin directory changed. Try again."))
        old = snapshot.budget
        budget = self.budget if self.explicit_budget else old
        if budget == old and prepared_status(*params[:3], old) == "prepared":
            result = prepare(*params[:3], old)
            self.use_settings(installer.Binding(self.home, old))
            return self.prepared_message(result)
        message = t("备份旧目录并更新本地文件？请先停用插件，完成后在助手内重新加载。",
                    "Back up the previous directory and update local files? Disable the plugin first, then reload it in the host.")
        message += f"\n\n{destination(*params[:3])}\n{old:,} B  →  {budget:,} B"
        if not messagebox.askyesno(t("更新本地插件", "Update local plugin"), message,
                                   parent=self.root, default=messagebox.NO):
            return t("已取消，文件未更改。", "Cancelled. Files unchanged.")
        result = prepare(*params[:3], budget, upgrade=True, expected=snapshot)
        self.use_settings(installer.Binding(self.home, budget))
        return self.prepared_message(result)

    def perform(self, action):
        t = self.tr
        if action != "demo" and (not self.project or not self.project.is_dir()):
            raise ValueError(t("请选择已有的项目文件夹。", "Choose an existing project folder."))
        if action in ("enable", "inspect", "manage") and self.agent in PROJECT_CONFIGS:
            try:
                previous = installer.review(self.project, self.agent, self.home, self.budget).previous
            except (OSError, ValueError):
                # An unrelated broken host config must not block the inspector.
                if action == "enable":
                    raise
                previous = frozenset()
            settings = self.choose_settings(previous)
            if settings is None:
                return t("已取消，配置未更改。", "Cancelled. Configuration unchanged.")
            if action == "enable":
                validate_storage(settings.home)
                installer.apply(self.project, self.agent, settings.home, settings.budget, expected=previous)
            self.use_settings(settings)
        params = self.project, self.home, self.agent, self.budget
        if action in ("demo", "inspect", "manage"):
            if action == "manage":
                opened = self.manager.open(*params, manage_memory=True)
            else:
                preview = self.demo if action == "demo" else self.inspector
                opened = preview.open(*params, demo=action == "demo")
            if not opened:
                raise RuntimeError(t("无法打开默认浏览器。", "Could not open the default browser."))
            message = t("已打开本机私密链接。请勿分享，关闭启动器即停止服务。",
                        "Private local link opened. Keep it private. Closing the launcher stops the server.")
            if action == "manage":
                message += t("\n在「记忆清单」中点开原话详情，选择「优先带入」或「减少带入」即可反馈。",
                             "\nOpen quote details in the memory list to give feedback on that turn.")
            return message
        if action == "prepare" and self.agent in PACKAGED:
            binding = self.package_settings()
            return self.build_package((self.project, binding.home, self.agent, binding.budget))
        if action == "open" and self.agent in PACKAGED:
            directory = self.package_folder()
            if not directory.is_dir():
                raise ValueError(t("请先生成本地文件，再打开文件夹。", "Build the local files before opening the folder."))
            if directory.resolve() != directory:
                raise ValueError(t("目录已重定向，请检查路径。", "The folder is redirected. Check its location."))
            _open_folder(directory)
            return t("正在打开文件夹    ", "Opening folder    ") + str(directory)
        if action in ("enable", "remove") and self.agent not in PROJECT_CONFIGS:
            raise ValueError(t("请在助手中启用或停用插件。", "Enable or disable the plugin in the host."))
        if action == "remove":
            if not self.confirm():
                return t("已取消，配置未更改。", "Cancelled. Configuration unchanged.")
            result = installer.apply(self.project, self.agent, self.home, self.budget, remove=True)
            if self.agent == "workbuddy":
                return (t("已移除 Code CLI 钩子，保留了桌面技能和本地记录。",
                          "Code CLI hooks removed. Desktop skill and local records retained.")
                        if result["changed"] else t("没有需要移除的 Code CLI 钩子。", "No Code CLI hooks to remove."))
            return (t("已移除项目钩子，保留了本地记录。", "Project hooks removed. Local records retained.")
                    if result["changed"] else t("没有需要移除的钩子。", "No hooks to remove."))
        if action not in ("enable", "check"):
            raise ValueError(action)
        return self.check(action == "enable")

    def prepared_message(self, result):
        t = self.tr
        status = (t("已生成本地文件。", "Local files built. ") if result["changed"] else
                  t("本地文件已是最新。", "Local files are up to date. "))
        self.copy_value = result["entry"]
        if self.agent == "deepseek":
            self.copy_value = _dsh_command(result["entry"])
            terminal = "PowerShell" if sys.platform == "win32" else t("终端", "your terminal")
            step = t(f"在 {terminal} 中运行以下命令，然后在 DSH 中启用插件。",
                     f"Run this in {terminal}, then enable the plugin in DSH.")
        elif self.agent == "doubao":
            step = t("豆包 PC 端用 dbx 仅加载此 plugin/ 文件夹，切勿上传上级目录。",
                     "Load only this plugin/ folder via dbx in Doubao PC. Keep the parent folder private.")
        else:
            step = t("在 WorkBuddy 桌面端通过「技能 > 上传技能」导入此 ZIP。",
                     "Import this ZIP in WorkBuddy Desktop via Skills > Upload skill.")
        backup = "\n" + t("原目录备份    ", "Previous files    ") + result["backup"] if result.get("backup") else ""
        return status + step + "\n" + self.copy_value + backup

    def check(self, applied):
        t = self.tr
        try:
            report = diagnostics.check(self.project, self.home, self.agent, self.budget)
        except Exception as exc:
            if applied:
                raise RuntimeError(t("配置已应用，但自检失败。", "Configuration applied. Check failed.")
                                   + f" {exc}") from exc
            raise
        hooks = report["project_hooks"]
        if self.agent not in PROJECT_CONFIGS:
            status = {
                "prepared": t("本地插件文件已就绪。请在助手中确认启用状态。",
                              "Local plugin files are ready. Check activation in the host."),
                "different": t("本地文件、版本或预算不同。重新生成前请检查现有文件和预算。",
                               "Local files, version or budget differ. Review the package and budget before rebuilding."),
                "absent": t("未找到本地插件文件，请先生成。", "No local plugin files found. Prepare them first."),
            }[hooks]
        elif self.agent == "workbuddy":
            status = {
                "match": t("Code CLI 钩子配置匹配。请在项目目录重启 WorkBuddy Code CLI。",
                           "Code CLI hooks match. Restart WorkBuddy Code CLI in this folder."),
                "different": t("Code CLI 配置不同，请检查路径和预算。", "Code CLI hooks differ. Check paths and budget."),
                "absent": t("尚未安装 Code CLI 钩子。", "No Code CLI hooks installed."),
            }[hooks]
        else:
            status = {
                "match": t("配置匹配。请在项目目录重启助手。",
                           "Hooks match. Restart the agent in this folder. ") + self.review(),
                "different": t("配置不同，请检查路径和预算。", "Hooks differ. Check paths and budget."),
                "absent": t("尚未安装项目钩子。", "No project hooks installed."),
            }[hooks]
        counts = t("已存储 {sessions} 个会话，{handoffs} 次交接。",
                   "Stored sessions: {sessions}    Handoffs: {handoffs}").format(**report)
        return t("隔离自检通过。", "Isolated test passed. ") + status + "\n" + counts

    def clear_copy(self):
        if "copy" in self.controls:
            self.controls.pop("copy").destroy()
            del self.inline[self.status]
        self.copy_value = None

    def copy_output(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.copy_value)
        except Exception as exc:
            self.status.configure(text=str(exc), fg=ERROR)
        else:
            self.controls["copy"].configure(text=self.tr("已复制", "Copied"))
            self.reflow(self.layout_width)

    def act(self, action):
        self.clear_copy()
        try:
            message = self.perform(action)
        except Exception as exc:
            self.status.configure(text=str(exc), fg=ERROR)
        else:
            self.status.configure(text=message, fg=SUCCESS)
            if self.copy_value:
                text = (self.tr("复制命令", "Copy command") if self.agent == "deepseek" else
                        self.tr("复制路径", "Copy path"))
                copy = self.button(self.status.master, "copy", text, self.copy_output, side="right")
                copy.pack_configure(before=self.status)
                self.inline[self.status] = copy, "right"
        self.reflow(self.layout_width)
        self._queue_reveal(self.status)

    def _queue_reveal(self, widget):
        self._reveal_target = widget
        if self._reveal_id is None and not self._revealing:
            self._reveal_id = self.root.after_idle(self._flush_reveal)

    def _cancel_reveal(self):
        if self._reveal_id is not None:
            self.root.after_cancel(self._reveal_id)
            self._reveal_id = None
        self._reveal_target = None

    def _flush_reveal(self):
        self._reveal_id = None
        # Layout can run other idle handlers, including a rebuild or close.
        # Let them replace or clear the target without nesting another update.
        self._revealing = True
        try:
            self.root.update_idletasks()
        finally:
            self._revealing = False
            widget, self._reveal_target = self._reveal_target, None
        if widget is not None:
            self.reveal(widget)

    def reveal(self, widget):
        if not widget.winfo_exists():
            return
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
        width = min(self.px(720), int(root.winfo_screenwidth() * .9))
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
        self.body.bind("<Destroy>", lambda e: self._cancel_reveal())
        root.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-3 if e.delta > 0 else 3, "units"))
        if self.platform == "x11":
            root.bind("<Button-4>", lambda e: canvas.yview_scroll(-3, "units"))
            root.bind("<Button-5>", lambda e: canvas.yview_scroll(3, "units"))
        root.bind("<Prior>", lambda e: canvas.yview_scroll(-1, "pages"))
        root.bind("<Next>", lambda e: canvas.yview_scroll(1, "pages"))
        root.bind("<FocusIn>", lambda e: self._queue_reveal(e.widget)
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
        gap = self.px(8)
        limits = {}
        path_insets = 2 * self.px(10) + 2 + self.px(4) + int(self.folder_hint.winfo_reqwidth())
        compact = available < self.px(205)
        self.brand.configure(font=(self.family, 10 if compact else 13, "bold"))
        for item, (control, side) in self.inline.items():
            control.configure(wraplength=button_wrap)
            space = available - int(control.winfo_reqwidth()) - gap
            # Leave room for the path itself after padding, focus ring and shortcut.
            minimum = self.px(190) if item is self.brand else 0
            if item is self.path.master:
                minimum = max(154, self.px(188)) + path_insets
            stacked = space < max(available / 2, minimum)
            left = side == "left"
            pad = (0, gap) if left else (gap, 0)
            if stacked:
                control.pack_configure(side="top" if left else "bottom", padx=0, pady=pad)
            else:
                control.pack_configure(side=side, padx=pad, pady=0)
                limits[item] = space
        if not self.project:
            room = limits.get(self.path.master, available) - path_insets - 4
            hints = (self.tr("选择你平时启动助手的文件夹", "Your agent’s working folder"),
                     self.tr("助手工作目录", "Agent folder"), self.tr("目录", "Folder"))
            for hint in hints:
                if int(self.root.tk.call("font", "measure", self.path["font"], hint)) <= room:
                    break
            else:
                hint = "…"
            self.path_text.set(hint)
        for item in self.labels:
            space = limits.get(item, available)
            if item is self.brand:
                space -= int(self.logo.width())
            elif item.master is self.details:
                space -= 2 * self.px(14)
            item.configure(wraplength=max(1, space))
        hosts = self.button_rows[0]
        for button in self.host_buttons.values():
            button.configure(wraplength=button_wrap)
        for key, inset in self.action_insets.items():
            self.controls[key].configure(wraplength=max(1, available - inset))
        # Measure every *selected* name once, so picking a longer one never moves the grid.
        self.host_columns = next((n for n in (6, 3, 2) if (self.host_width + 1) * n + 1 <= available), 1)
        for col in range(len(HOSTS)):
            active = col < self.host_columns
            hosts.grid_columnconfigure(col, weight=1 if active else 0, uniform="agents" if active else "")
        for i, choice in enumerate(self.host_buttons.values()):
            row, col = divmod(i, self.host_columns)
            choice.grid(row=row, column=col, sticky="nsew",
                        padx=(1 if col else 0, 0), pady=(1 if row else 0, 0))

        def fits(buttons):
            return sum(int(b.winfo_reqwidth()) for b in buttons) + gap * (len(buttons) - 1) <= available

        # Short labels can fit even in a compact window. Keep the project actions
        # full-width there, with a 320 px row minimum even when Tk reports low DPI.
        stack_views = compact or available < 320
        for group in self.button_rows[1:]:
            buttons = group.winfo_children()
            rows = [buttons]
            if not fits(buttons) or (stack_views and group is self.controls["manage"].master):
                rows = ([buttons[:1], buttons[1:]] if len(buttons) == 3 and fits(buttons[1:])
                        else [[b] for b in buttons])
            columns = len(rows[-1])
            for col in range(len(buttons)):
                group.grid_columnconfigure(col, weight=int(col < columns))
            for i, row in enumerate(rows):
                for j, button in enumerate(row):
                    button.grid(row=i, column=j, columnspan=columns if len(row) == 1 else 1, sticky="ew",
                                padx=(gap if j else 0, 0), pady=(self.px(5) if i else 0, 0))

    @staticmethod
    def activate(event):
        event.widget.invoke()
        return "break"

    def button(self, parent, key, text, command, primary=False, enabled=True, quiet=False, side=None):
        import tkinter as tk
        px, family = self.px, self.family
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
                         padx=px(5 if quiet else 12), pady=px(6), cursor="hand2" if enabled else "",
                         font=(family, 10, "bold" if primary else "normal"),
                         state="normal" if enabled else "disabled")
        if side:
            item.pack(side=side, fill="x")
        self.controls[key] = item
        if enabled and self.platform == "win32":
            # Windows Tk only applies active colors while the button is pressed.
            item.bind("<Enter>", lambda e: item.configure(bg=hover_bg, fg=hover_fg))
            item.bind("<Leave>", lambda e: item.configure(bg=bg, fg=fg))
        item.bind("<Return>", self.activate)
        item.bind("<KP_Enter>", self.activate)
        return item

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
            tk.Frame(body, bg=LINE, height=1).pack(fill="x", pady=px(10))

        def label(parent, text, size=10, color=INK, weight="normal"):
            item = tk.Label(parent, text=text, font=(family, size, weight), fg=color,
                            bg=parent["bg"], anchor="w", justify="left", bd=0, padx=0, pady=0)
            item.pack(fill="x", expand=True)
            self.labels.append(item)
            return item

        header = row()
        language = self.button(header, "language", t("English", "中文"), self.switch, quiet=True, side="right")
        self.brand = label(header, "  Constraint Relay", 13, INK, "bold")
        self.brand.configure(image=self.logo, compound="left")
        self.inline[self.brand] = language, "right"
        label(row(2), t("在本机保留项目目标和约束，供后续会话使用。",
                        "Keep project goals and constraints on this device for future sessions."), color=MUTED)
        rule()
        self.ready = ready = bool(self.project and self.project.is_dir())
        label(row(), t("项目文件夹", "Project folder"), weight="bold")
        folder = row(5)
        browse = self.button(folder, "browse", t("选择文件夹…", "Browse…"), self.browse,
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
        label(row(12), t("选择助手", "Choose an agent"), weight="bold")
        hosts = row(5, LINE)
        hosts.configure(padx=1, pady=1)
        self.host_choice = tk.StringVar(master=body, value=self.agent)
        self.host_buttons = {}
        self.host_names = dict(HOSTS, doubao=t("豆包", HOSTS["doubao"]))
        for agent, name in self.host_names.items():
            choice = tk.Radiobutton(hosts, text="✓  " + name, variable=self.host_choice, value=agent,
                                    command=lambda a=agent: self.select(a),
                                    indicatoron=False, relief="flat", offrelief="flat", bd=0,
                                    bg="white", selectcolor=WASH, activebackground=WASH, activeforeground=HOVER,
                                    highlightcolor=HOVER, highlightthickness=1, cursor="hand2",
                                    font=(family, 10, "bold"), padx=px(8), pady=px(6))
            choice.bind("<Return>", self.activate)
            choice.bind("<KP_Enter>", self.activate)
            for key in ("Left", "Up", "Right", "Down", "Home", "End"):
                choice.bind(f"<{key}>", lambda e, k=key: self.move_host(k))
            self.host_buttons[agent] = choice
        self.host_width = max(int(b.winfo_reqwidth()) for b in self.host_buttons.values())

        self.details = row(10, TINT)
        self.details.configure(padx=px(14), pady=px(8))
        self.config_label = label(self.details, "", 9, MUTED)
        self.storage_label = label(self.details, "", 9, MUTED)
        self.update_storage_label()
        self.storage_label.pack_configure(pady=(px(4), 0))
        label(row(8), t("提示词以明文保存在本机，部分内容可能发送给模型。脱敏可能遗漏，请勿输入密钥。",
                         "Prompts are stored locally without encryption. Excerpts may go to your model. "
                         "Redaction can miss secrets."), 9, MUTED)
        self.review_label = label(row(5), "", 10)
        self.actions = row(10)
        self.button_rows = [hosts]
        self.action_insets = {}
        self.status = label(row(9), "", 9, MUTED)
        rule()
        demo = row()
        preview = self.button(demo, "demo", t("体验临时演示", "Try disposable demo") + f"   {shortcut}D",
                              lambda: self.act("demo"), side="left")
        hint = label(demo, t("仅使用本机示例，不调用模型，不修改配置。",
                             "Local examples only. No model calls or configuration changes."), 9, MUTED)
        self.inline[hint] = preview, "left"
        self.refresh_host()
        self.reflow(width)
        if initial:
            self.root.update_idletasks()
            height = min(max(self.body.winfo_reqheight(), px(570)), int(self.canvas.cget("height")))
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
        self._cancel_reveal()
        with ExitStack() as stack:
            stack.callback(self.demo.close)
            stack.callback(self.inspector.close)
            stack.callback(self.manager.close)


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
        prepare_hint = (f' To prepare local files, run {command} prepare --agent {args.agent} --project "PROJECT_PATH".'
                        if args.agent in PACKAGED else "")
        print(f"Setup requires tkinter and a graphical desktop ({exc}). "
              f"{exc.advice} For a terminal self-test, run "
              f'{command} doctor --agent {args.agent} --project "PROJECT_PATH".{prepare_hint}', file=sys.stderr)
        return 1
    launcher = Launcher(root, args, home)
    try:
        root.mainloop()
    finally:
        launcher.close()
    return 0
