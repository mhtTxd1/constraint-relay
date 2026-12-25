"""Build opt-in, per-project host packages. Never enable a plugin or contact a service."""

from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
import re
from secrets import token_hex
import shlex
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import NamedTuple
from zipfile import ZipFile, ZipInfo

from . import __version__
from .engine import DEFAULT_BUDGET, project_key
from .hosts import EVENTS, PACKAGED
from .installer import _command_args, _managed, command, hook_argv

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


def _capture(bridge):
    if os.name == "nt":
        return {"capture.cmd": ("@echo off\r\nsetlocal DisableDelayedExpansion\r\n"
                                "chcp 65001 >nul\r\n" + bridge + "\r\n").encode()}
    return {"capture.sh": ("#!/bin/sh\nexec " + bridge + "\n").encode()}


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
    handler = {
        "type": "command", "timeout": 4,
        "command": 'sh "$PLUGIN_ROOT/com.doubao/hooks/scripts/dispatch.sh"',
        "commandWindows": r'"%PLUGIN_ROOT%\com.doubao\hooks\scripts\dispatch.cmd"',
    }
    files = {
        **_capture(bridge),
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


# SHA-256 of the bytes shipped by v0.7.0's builders (UTF-8, normalized LF).
# The manifest version alone doesn't distinguish changes to a bundled adapter.
_V070 = {
    "deepseek": ("package.json", "index.js",
                 "2487c6a671d42d6804f67f1a398e8ff4be1f993217dbea0cc786c502cfa00e35"),
    "doubao": ("plugin/plugin.json", "plugin/skills/constraint-relay/SKILL.md",
               "b1ef59e8341c75c0e3ffd59c7754ccd4c538a960e79b921505765df0939c3788"),
}


def _dsh_launcher(launcher):
    """Check the two known launcher forms lexically. DSH uses shell=False."""
    if len(launcher) not in (1, 3):
        return False
    for value in launcher[::2]:
        path = PurePath(value)
        if not path.is_absolute() or ".." in path.parts or str(path) != value:
            return False
        if os.name == "nt" and (re.search(r'[\x00-\x1f"<>|?*]', value)
                                or any(":" in p or p.endswith((" ", ".")) for p in path.parts[1:])):
            return False
    exe = PurePath(launcher[0])
    frozen = getattr(sys, "frozen", False)
    if len(launcher) == 1:
        return exe.name.lower() in ("constraintrelay.exe", "constraintrelay") or (
            frozen and launcher[0] == sys.executable)
    # Keep the interpreter names in sync with installer._managed.
    python = ((not frozen and launcher[0] == sys.executable) or
              re.fullmatch(r'(?:pythonw?|pypy)(?:\d+(?:\.\d+)*t?d?)?(?:-32|-64|_d)?(?:\.exe)?',
                           exe.name, re.I))
    return (bool(python) and launcher[1] == "-I"
            and PurePath(launcher[2]).parts[-2:] == ("constraint_relay", "runner.py"))


def _generated(old, files, agent, project, home):
    """Reconstruct a known package. Only its launcher and budget may have moved."""
    expected = files.copy()
    manifest, resource, digest = _V070[agent]
    if old[manifest] != files[manifest] or old[resource] != files[resource]:
        if sha256(old[resource]).hexdigest() != digest:
            return False
        expected[resource] = old[resource]
        expected[manifest] = _json({**json.loads(files[manifest]), "version": "0.7.0"})

    # Never resolve or run an executable found in the previous package.
    event = "UserPromptSubmit"
    try:
        if agent == "deepseek":
            args = json.loads(old["relay.json"])["commands"][event]
            if not isinstance(args, list) or not all(isinstance(a, str) and "\0" not in a for a in args):
                return False
        else:
            if os.name == "nt":
                line = old["capture.cmd"].decode().split("\r\n")[3]
                args = _command_args(line, PureWindowsPath)
            else:
                line = old["capture.sh"].decode().split("\n")[1].removeprefix("exec ")
                args = _command_args(line, PurePosixPath)
            if not _managed({"command": line}, agent, event, mixed=False):
                return False
        launcher = args[:args.index("--home")]
        if agent == "deepseek" and not _dsh_launcher(launcher):
            return False
        size = args[args.index("--budget") + 1]
        if not re.fullmatch("[0-9]{3,5}", size) or not 900 <= int(size) <= 32768:
            return False
        budget = int(size)
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        return False

    def previous(trigger):
        current = hook_argv(agent, trigger, home, budget, project)
        return launcher + current[current.index("--home"):]

    if agent == "deepseek":
        # Compare the complete serialized argv for every event, including the
        # exact home, marker, project binding and the same launcher and budget.
        expected["relay.json"] = _json({
            "project": str(project),
            "commands": {e: previous(e) for e in EVENTS[agent]},
        })
    else:
        join = subprocess.list2cmdline if os.name == "nt" else shlex.join
        expected.update(_capture(join(previous(event))))
    return budget if old == expected else False


class PackageChanged(ValueError):
    """An ordinary build will not replace differing files."""


class PackageSnapshot(NamedTuple):
    """The recognized package shown to the user before upgrade confirmation."""
    budget: int
    directory: Path
    identity: tuple[int, int]
    digests: tuple[tuple[str, bytes], ...]


_RETRY = "Local package changed. Review it again before upgrading."
# A review of a missing package returns None. Keep this distinct from an
# explicit command that did not read a prior package to infer its budget.
UNREVIEWED = object()


def _review_package(root, original, old, files, agent, project, home):
    _unchanged(root, original)
    size = _generated(old, files, agent, project, home)
    if not size:
        raise ValueError(f"Unrecognized local package. Move it aside before rebuilding: {root}")
    digests = tuple((name, sha256(old[name]).digest()) for name in sorted(old))
    return PackageSnapshot(size, root, (original.st_dev, original.st_ino), digests)


def previous_package(project, home, agent):
    """Return a snapshot for prepare(expected=...), or None for a missing package."""
    if agent not in _V070:
        raise ValueError("Only DeepSeek and Doubao packages support explicit upgrade.")
    project, home = _upgrade_path(project), _upgrade_path(home)
    root = destination(project, home, agent)
    original = _directory(root)
    if original is None:
        return None
    _, files, _, _ = _plan(project, home, agent, DEFAULT_BUDGET)
    old = _snapshot(root, files, original.st_dev)
    return _review_package(root, original, old, files, agent, project, home)


def previous_budget(project, home, agent):
    """Read the previous limit only from a complete, recognized local package."""
    previous = previous_package(project, home, agent)
    return previous.budget if previous is not None else None


def _plain(path, *, directory, device=None):
    info = path.lstat()
    # is_symlink() alone misses Windows junctions and other reparse points,
    # including on Python versions without Path.is_junction().
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (device is not None and info.st_dev != device)
            or (directory and not stat.S_ISDIR(info.st_mode))
            or (not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))):
        raise ValueError(f"Refusing a linked, special or cross-device package path: {path}")
    return info


def _directory(path):
    # Inspect components before resolve() can discard a redirect.
    for part in (*reversed(path.parents), path):
        try:
            info = _plain(part, directory=True)
        except FileNotFoundError:
            return None
    return info


def _upgrade_path(value):
    if not isinstance(value, (str, os.PathLike)):
        raise ValueError("Choose absolute local project and state directories for upgrade.")
    path = Path(value)
    if (not path.is_absolute() or not path.name or ".." in path.parts
            or any(not p.strip() or "\0" in p for p in path.parts)
            or (os.name == "nt" and (len(path.drive) != 2 or any(
                ":" in p or p.endswith((" ", ".")) or Path(p).is_reserved()
                for p in path.parts[1:])))):
        raise ValueError("Choose absolute local project and state directories for upgrade.")
    _directory(path)
    resolved = path.resolve()
    if resolved != path:
        raise ValueError("Refusing a redirected upgrade path.")
    return resolved


def _snapshot(root, files, device):
    """Read only the exact expected tree. Reject even extra empty directories."""
    tree = {}
    for name in files:
        node = tree
        for part in name.split("/"):
            node = node.setdefault(part, {})
    contents = {}

    def visit(folder, required):
        _plain(folder, directory=True, device=device)
        if {child.name for child in folder.iterdir()} != required.keys():
            raise ValueError(f"Unexpected or incomplete local package: {root}")
        for name, children in required.items():
            path = folder / name
            if children:
                visit(path, children)
                continue
            info = _plain(path, directory=False, device=device)
            key = path.relative_to(root).as_posix()
            limit = max(len(files[key]), 256 * 1024)
            if info.st_size > limit:
                raise ValueError(f"Unexpected package file size: {path}")
            with path.open("rb") as source:
                if not os.path.samestat(os.fstat(source.fileno()), info):
                    raise ValueError(f"Package file changed during upgrade: {path}")
                contents[key] = source.read(limit + 1)
            if len(contents[key]) != info.st_size:
                raise ValueError(f"Package file changed during upgrade: {path}")

    visit(root, tree)
    return contents


def _rename_new(source, target):
    """Atomic, same-parent rename. Even an empty new destination must win."""
    if source.parent != target.parent:
        raise ValueError("An upgrade must stay in one directory.")
    if os.name == "nt":
        source.rename(target)  # Windows rename never replaces an existing target.
        return
    # POSIX rename silently replaces empty directories. Use the platform's
    # exclusive operation or fail closed, including when rolling back.
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    src, dst = os.fsencode(source), os.fsencode(target)
    if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        result = libc.renameat2(-100, src, -100, dst, 1)  # AT_FDCWD, RENAME_NOREPLACE
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        result = libc.renamex_np(src, dst, 4)  # RENAME_EXCL
    else:
        raise OSError("Exclusive directory rename is unavailable. Move the package aside manually.")
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(target))


def _unchanged(path, original):
    current = _directory(path)
    if current is None or not os.path.samestat(current, original):
        raise ValueError(f"Directory changed during upgrade: {path}")


def _discard_stage(stage, created, files):
    # Never recursively remove a staging path that might have been swapped,
    # or remove entries inserted by another writer.
    for path, info in reversed(created.items()):
        if path.parent not in created:
            continue
        try:
            _unchanged(path.parent, created[path.parent])
            directory = stat.S_ISDIR(info.st_mode)
            if not os.path.samestat(_plain(path, directory=directory, device=info.st_dev), info):
                continue
            if directory:
                path.rmdir()
            else:
                body = files[path.relative_to(stage).as_posix()]
                with path.open("rb") as source:
                    if (not os.path.samestat(os.fstat(source.fileno()), info)
                            or source.read(len(body) + 1) != body):
                        continue
                path.unlink()
        except (OSError, ValueError):
            pass


def _write_stage(stage, files, created):
    for name, body in files.items():
        target = stage / name
        folder = stage
        for part in Path(name).parts[:-1]:
            folder = folder / part
            if folder not in created:
                _unchanged(folder.parent, created[folder.parent])
                folder.mkdir()
                created[folder] = _plain(folder, directory=True, device=created[stage].st_dev)
        _unchanged(target.parent, created[target.parent])
        with target.open("xb") as out:
            created[target] = os.fstat(out.fileno())
            out.write(body)


def _verify(path, identity, expected):
    _unchanged(path, identity)
    if _snapshot(path, expected, identity.st_dev) != expected:
        raise ValueError(f"Package changed during upgrade: {path}")


def _restore(root, backup, parent, original):
    _unchanged(root.parent, parent)
    current = _directory(root)
    if current is not None and os.path.samestat(current, original):
        return  # The initial rename failed before moving the original.
    _unchanged(backup, original)
    _rename_new(backup, root)


def _upgrade(root, files, agent, project, home, expected):
    # Check the volume before creating anything under plugins/ or the host.
    replacing = isinstance(expected, PackageSnapshot)
    if not replacing:
        home.mkdir(parents=True, exist_ok=True)
    parent = _directory(home)
    if parent is None:
        raise ValueError("State directory disappeared during upgrade.")
    device = parent.st_dev
    for path in (root.parent.parent, root.parent):
        _unchanged(path.parent, parent)
        if not replacing:
            path.mkdir(exist_ok=True)
        parent = _plain(path, directory=True, device=device)
    original = _directory(root)
    if expected is None and original is not None:
        raise ValueError(_RETRY)
    if replacing and (original is None or (original.st_dev, original.st_ino) != expected.identity):
        raise ValueError(_RETRY)
    if original is not None:
        old = _snapshot(root, files, device)
        # Compare the same bytes that will be verified again before and after
        # the backup rename, even if another writer already built our target.
        if old != files or replacing:
            current = _review_package(root, original, old, files, agent, project, home)
            if replacing and current != expected:
                raise ValueError(_RETRY)
        if old == files:
            return False, None

    # Exclusive staging directory also prevents concurrent upgrades of this slug.
    stage = root.with_name(".build-" + root.name)
    stage.mkdir(mode=0o700)
    created = {root.parent: parent, stage: _plain(stage, directory=True, device=device)}
    backup = None
    try:
        _write_stage(stage, files, created)
        _unchanged(root.parent, parent)
        _verify(stage, created[stage], files)
        if original is not None:
            _verify(root, original, old)
            backup = root.with_name(root.name + ".backup-" + token_hex(8))
        try:
            if backup is not None:
                _rename_new(root, backup)
                _verify(backup, original, old)
                _verify(stage, created[stage], files)
            _unchanged(root.parent, parent)
            _unchanged(stage, created[stage])
            _rename_new(stage, root)
        except BaseException:
            if backup is not None:
                try:
                    _restore(root, backup, parent, original)
                except (OSError, ValueError) as exc:
                    raise OSError(f"Upgrade failed. Could not restore the original from {backup}") from exc
            raise
        return True, str(backup) if backup is not None else None
    except BaseException:
        _discard_stage(stage, created, files)
        raise


def prepare(project, home, agent, budget, *, upgrade=False, expected=UNREVIEWED):
    """Stage a local package. Explicit upgrades require absolute local paths.

    Only recognized DeepSeek/Doubao packages can be moved to a sibling backup.
    Pass the result of previous_package to bind an upgrade to a review.
    Passing None explicitly means the destination must still be absent.
    No host is contacted or activated.
    """
    if type(upgrade) is not bool or (upgrade and agent not in _V070):
        raise ValueError("Only DeepSeek and Doubao packages support explicit upgrade.")
    valid_snapshot = expected is None or isinstance(expected, PackageSnapshot)
    if expected is not UNREVIEWED and (not upgrade or not valid_snapshot):
        raise ValueError("A package snapshot requires an explicit upgrade.")
    if upgrade:
        project, home = _upgrade_path(project), _upgrade_path(home)
        planned = destination(project, home, agent)
        original = _directory(planned)
        if expected is None and original is not None:
            raise ValueError(_RETRY)
        if isinstance(expected, PackageSnapshot) and (original is None or planned != expected.directory):
            raise ValueError(_RETRY)
    root, files, entry, hint = _plan(project, home, agent, budget)
    changed = not root.exists()
    if upgrade:
        if root != planned:
            raise ValueError("The package destination changed while planning the upgrade.")
        changed, backup = _upgrade(root, files, agent, project, home, expected)
    elif changed:
        root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root.parent, prefix=".build-") as tmp:
            stage = Path(tmp) / "ready"
            for name, body in files.items():
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
            stage.rename(root)
    elif not _matches(root, files):
        if agent in _V070:
            raise PackageChanged(f"Local package differs. Move it aside or use prepare --upgrade "
                                 f"to back it up before rebuilding: {root}")
        raise ValueError(f"Local package differs. Move it aside before rebuilding: {root}")
    result = dict(agent=agent, directory=str(root), entry=str(root / entry), changed=changed,
                  host_activation="not_checked", next=hint)
    if upgrade:
        result["backup"] = backup
    if agent == "workbuddy":
        result["sha256"] = sha256(files[entry]).hexdigest()
    return result
