"""Build opt-in, per-project host packages. Never enable a plugin or contact a service."""

from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

from . import __version__
from .engine import project_key
from .hosts import EVENTS, PACKAGED
from .installer import command, hook_argv

RESOURCES = Path(__file__).with_name("adapters")


def destination(project, home, agent):
    if agent not in PACKAGED:
        raise ValueError("Use install for this host.")
    return Path(home).resolve() / "plugins" / agent / project_key(project)[:16]


def _json(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def _skill():
    return (RESOURCES / "constraint-relay" / "SKILL.md").read_text("utf-8").encode()


def skill_zip():
    """One portable skill, independent of machine, language, project and clock."""
    buffer = BytesIO()
    with ZipFile(buffer, "w") as package:
        package.writestr(ZipInfo("constraint-relay/SKILL.md"), _skill())
    return buffer.getvalue()


def _deepseek(project, home, budget, slug):
    # DSH loads a Cordis overlay by path or a bundle by its package name.
    # Keep relay.json local. It contains paths, but no conversation data.
    package = "dsh-plugin-constraint-relay-" + slug
    def patch(name):
        return f"- insert:\n    - id: relay-{slug}\n      name: {name}\n".encode()

    files = {
        "package.json": _json({
            "name": package, "version": __version__, "private": True,
            "type": "module", "main": "index.js",
            "description": "Restore selected user excerpts after a session resumes or compacts.",
            "files": ["index.js", "relay.json", "cordis.patch.yml"],
            "dsh": {"bundle": {"patch": "./cordis.patch.yml"}},
        }),
        "cordis.patch.yml": patch(package),
        "local.patch.yml": patch("./index.js"),
        "index.js": (RESOURCES / "deepseek.mjs").read_text("utf-8").encode(),
        "relay.json": _json({
            "project": str(project),
            "commands": {e: hook_argv("deepseek", e, home, budget, project) for e in EVENTS["deepseek"]},
        }),
    }
    return files, "local.patch.yml", "DSH Web: start with --patch pointing to this file. Keep the folder private."


def _doubao(project, home, budget, slug):
    # The personal plugin can be synced by its owner. Never put a user name,
    # executable path, project path or saved prompts inside the upload folder.
    # The private local launcher is the only file that knows the invocation.
    bridge = command("doubao", "UserPromptSubmit", home, budget, project)
    relative = "plugins/doubao/" + slug
    win = relative.replace("/", "\\")
    dispatch_sh = ('#!/bin/sh\n'
                   'state="${CONSTRAINT_RELAY_HOME:-${XDG_STATE_HOME:-$HOME/.local/state}/constraint-relay}"\n'
                   f'exec /bin/sh "$state/{relative}/capture.sh"\n')
    dispatch_cmd = (
        '@echo off\r\nsetlocal DisableDelayedExpansion\r\n'
        'set "state=%CONSTRAINT_RELAY_HOME%"\r\n'
        'if not defined state set "state=%LOCALAPPDATA%\\ConstraintRelay"\r\n'
        f'"%state%\\{win}\\capture.cmd"\r\n'
    )
    local = {"capture.cmd": ("@echo off\r\nsetlocal DisableDelayedExpansion\r\n"
                              "chcp 65001 >nul\r\n" + bridge + "\r\n").encode()} if os.name == "nt" else {
        "capture.sh": ("#!/bin/sh\nexec " + bridge + "\n").encode()}
    handler = {
        "type": "command", "timeout": 4,
        "command": 'sh "$PLUGIN_ROOT/com.doubao/hooks/scripts/dispatch.sh"',
        "commandWindows": r'"%PLUGIN_ROOT%\com.doubao\hooks\scripts\dispatch.cmd"',
    }
    files = {
        **local,
        "plugin/project.json": _json({"publicationType": "PERSONAL", "resourceType": "plugin"}),
        "plugin/plugin.json": _json({
            "name": "constraint-relay-" + slug, "version": __version__,
            "description": "在已选项目本机记录新输入。通过 Relay 面板导出交接。"
                           "Capture prompts locally for the selected project. Resume with a manual handoff.",
        }),
        "plugin/skills/constraint-relay/SKILL.md": _skill(),
        "plugin/com.doubao/hooks/hooks.json": _json({
            "hooks": {"UserPromptSubmit": [{"hooks": [handler]}]},
        }),
        "plugin/com.doubao/hooks/scripts/dispatch.sh": dispatch_sh.encode(),
        "plugin/com.doubao/hooks/scripts/dispatch.cmd": dispatch_cmd.encode(),
    }
    return files, "plugin", "Doubao PC personal plugin only. Load just plugin/. Capture only. Export to resume."


def _plan(project, home, agent, budget):
    project, home = Path(project).resolve(), Path(home).resolve()
    if not project.is_dir() or type(budget) is not int or not 900 <= budget <= 32768:
        raise ValueError("Choose an existing project and a budget of 900..32768 bytes.")
    root = destination(project, home, agent)
    # Refuse redirects before creating or replacing any integration files.
    for path in (root.parent.parent, root.parent, root):
        if path.is_symlink() or path.resolve() != path:
            raise ValueError("Refusing a linked integration directory.")
    if agent == "workbuddy":
        name = "constraint-relay.zip"
        return root, {name: skill_zip()}, name, "WorkBuddy desktop: Skills > Upload skill. Manual handoff only."
    build = _deepseek if agent == "deepseek" else _doubao
    files, entry, hint = build(project, home, budget, root.name)
    return root, files, entry, hint


def _matches(root, files):
    for name, body in files.items():
        path = root / name
        if (path.is_symlink() or path.resolve() != path or not path.is_file()
                or path.stat().st_size != len(body) or path.read_bytes() != body):
            return False
    return True


def prepared_status(project, home, agent, budget):
    root, files, _, _ = _plan(project, home, agent, budget)
    return "absent" if not root.exists() else "prepared" if _matches(root, files) else "different"


def prepare(project, home, agent, budget):
    """Install nothing into a host. Stage an entire package before exposing it."""
    root, files, entry, hint = _plan(project, home, agent, budget)
    changed = not root.exists()
    if changed:
        root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root.parent, prefix=".build-") as tmp:
            stage = Path(tmp) / "ready"
            for name, body in files.items():
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
            stage.rename(root)
    elif not _matches(root, files):
        raise ValueError(f"Local package differs. Move it aside before rebuilding: {root}")
    result = dict(agent=agent, directory=str(root), entry=str(root / entry), changed=changed,
                  host_activation="not_checked", next=hint)
    if agent == "workbuddy":
        result["sha256"] = sha256(files[entry]).hexdigest()
    return result
