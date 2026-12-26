from __future__ import annotations
from hashlib import sha256
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
from typing import NamedTuple
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

from .hosts import EVENTS, PROJECT_CONFIGS

MARKER='constraint-relay-v1'
_WINDOWS_UNSAFE = '"\r\n%&|<>^!'


def config_path(project, agent):
    if agent not in PROJECT_CONFIGS:
        raise ValueError("This host uses a separate plugin. Use prepare --agent " + agent)
    return Path(project) / PROJECT_CONFIGS[agent]


def _hook_options(agent,event,home,budget):
    return ['--home',str(home),'hook','--agent',agent,'--event',event,'--budget',str(budget),'--managed-hook',MARKER]


def hook_argv(agent,event,home,budget,only_project=None):
    launcher = Path(__file__).resolve().with_name("runner.py")
    args = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-I", str(launcher)]
    args += _hook_options(agent,event,Path(home).resolve(),budget)
    if only_project:
        from .engine import project_key
        args += ["--only-project", project_key(only_project)]
    return args


def command(agent,event,home,budget,only_project=None):
    args = hook_argv(agent,event,home,budget,only_project)
    if os.name == "nt":
        # A host may pass the command through cmd.exe. Refuse paths with
        # expansion / control characters that list2cmdline alone won't quote.
        if any(any(ch in arg for ch in _WINDOWS_UNSAFE) for arg in args):
            raise ValueError("Move Relay and its state to a path without shell metacharacters.")
        return subprocess.list2cmdline(args)
    return shlex.join(args)


def _command_args(text, path):
    """Accept only a command that round-trips through the installer's quoting."""
    try:
        args = shlex.split(text, posix=path is PurePosixPath)
    except ValueError:
        return []
    if path is PureWindowsPath:
        # Embedded quotes are forbidden by command(). list2cmdline doubles
        # trailing backslashes before a closing quote, e.g. a UNC share root.
        for i, arg in enumerate(args):
            if arg.startswith('"'):
                value = arg[1:-1]
                end = len(value.rstrip('\\'))
                args[i] = value[:end] + value[end::2]
        if (any(ch in arg for arg in args for ch in _WINDOWS_UNSAFE)
                or subprocess.list2cmdline(args) != text):
            return []
    elif shlex.join(args) != text:
        return []
    return args


class Binding(NamedTuple):
    """Paths read from a project are display-only until explicitly chosen."""
    home: PurePath
    budget: int

    def summary(self):
        return dict(home=str(self.home), budget=self.budget)


def _managed(handler, agent, event, mixed, *, check_launcher=False):
    if not isinstance(handler, dict) or handler.get('type', 'command') != 'command':
        return False
    text = handler.get('command')
    if not isinstance(text, str) or MARKER not in text or '\0' in text:
        return False
    # Copied configurations may use either platform. Never resolve old paths.
    path = PurePosixPath if text.startswith(("/", "'/")) else PureWindowsPath
    args = _command_args(text, path)
    if len(args) >= 2 and args[-2] == '--only-project' and re.fullmatch('[0-9a-f]{64}', args[-1]):
        args = args[:-2]
    if args[-2:] != ['--managed-hook', MARKER]:
        return False
    exe = path(args[0])
    frozen = getattr(sys, 'frozen', False)
    python = ((not frozen and args[0] == sys.executable) or
              re.fullmatch(r'(?:pythonw?|pypy)(?:\d+(?:\.\d+)*t?d?)?(?:-32|-64|_d)?(?:\.exe)?',
                           exe.name, re.I))
    # Ambiguous legacy invocations in a shared group still need manual review.
    if mixed and python and (args[1:2] == ['constraint_relay'] or args[1:3] == ['-m', 'constraint_relay']):
        return True
    if not exe.is_absolute():
        return False
    if python and args[1] == '-I':
        runner = path(args[2])
        if not runner.is_absolute() or runner.parts[-2:] != ('constraint_relay', 'runner.py'):
            return False
        args = args[3:]
    elif exe.name.lower() in ('constraintrelay.exe', 'constraintrelay') or (frozen and args[0] == sys.executable):
        args = args[1:]
    else:
        # A renamed portable launcher may still run the old hook. A direct
        # invocation with our exact options warrants review, never ownership.
        if check_launcher and exe.name and _option_binding(args[1:], path, agent, event):
            raise ValueError(
                "Possible renamed Constraint Relay launcher (manual resolution required). "
                f"Review the existing {event} hook in {PROJECT_CONFIGS[agent]}. "
                "Back up the file and remove only confirmed obsolete Relay hooks before retrying.")
        return False
    return _option_binding(args, path, agent, event)


def _option_binding(args, path, agent, event):
    if len(args) != 11:
        return False
    home, host, trigger, size = args[1], args[4], args[6], args[8]
    if (path(home).is_absolute() and trigger in EVENTS.get(host, ())
            and re.fullmatch('[0-9]{3,5}', size) and 900 <= int(size) <= 32768
            and args == _hook_options(agent or host, event or trigger, home, int(size))):
        return Binding(path(home), int(size))
    return False


def _binding(item, agent, event, *, check_launcher=False):
    hooks = item.get('hooks') if isinstance(item, dict) else None
    if isinstance(hooks, list):
        for handler in hooks:
            if settings := _managed(handler, agent, event, len(hooks) > 1, check_launcher=check_launcher):
                return settings
    return None


def ours(item, agent=None, event=None):
    return bool(_binding(item, agent, event))


def _has_local_scope(group, project):
    # Only called for a recognized, single managed command. Both command
    # encoders leave the validated --only-project suffix unquoted.
    _, option, key = group["hooks"][0]["command"].rsplit(" ", 2)
    if option != "--only-project":
        return False
    from .engine import project_key
    if key != project_key(project):
        raise ValueError("An existing hook is scoped to another project. Review it before reinstalling.")
    return True


def _unique_object(pairs):
    # The decoder calls this for every object, including objects inside arrays.
    # Don't echo the key: unrelated host settings can contain private data.
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Refusing duplicate JSON keys in project settings. Resolve them and retry.")
    return data


def _original_hooks(backup):
    # The first backup can distinguish explicit empty containers from missing
    # ones. Never restore commands or other settings from this older snapshot.
    try:
        data, _ = _read_config(backup)
        if isinstance(data, dict) and isinstance(data.get("hooks"), dict):
            return data["hooks"]
    except (OSError,ValueError,RecursionError):
        pass
    return None


class Review(NamedTuple):
    target: Path
    data: dict
    changed: bool
    previous: frozenset[Binding]
    proposed: dict
    hook_counts: dict[str, int]
    resolved_target: Path
    fingerprint: tuple[int, int, bytes] | None


_RETRY = "Project settings changed. Review this project again and retry."


def _unchanged_since_read(path, before):
    after = path.lstat()
    return (os.path.samestat(before, after) and before.st_size == after.st_size
            and before.st_mtime_ns == after.st_mtime_ns)


def _config_snapshot(target):
    """Bind the review to one regular file and its exact bytes, including any BOM."""
    try:
        info = target.lstat()
    except FileNotFoundError:
        return None, None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Refusing a linked or non-file hook configuration.")
    raw = target.read_bytes()
    fingerprint = (info.st_dev, info.st_ino, sha256(raw).digest())
    if not _unchanged_since_read(target, info):
        raise ValueError(_RETRY)
    return raw, fingerprint


def _read_config(target):
    raw, fingerprint = _config_snapshot(target)
    if raw is None:
        return {}, None
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object)
    return data, fingerprint


def _verify_target(changes):
    # Do not follow a replacement link or read a redirected project directory.
    target = changes.target
    try:
        if (not target.is_symlink() and target.resolve() == changes.resolved_target
                and _config_snapshot(target)[1] == changes.fingerprint):
            return
    except (OSError, RuntimeError, ValueError):
        pass
    raise ValueError(_RETRY)


def review(project,agent,home,budget=3600,remove=False):
    if agent not in EVENTS:raise ValueError('unsupported agent')
    if not isinstance(budget,int) or not 900<=budget<=32768:raise ValueError('budget must be 900..32768 bytes')
    target=config_path(project,agent)
    if not remove and not Path(project).is_dir():raise ValueError("Project directory does not exist.")
    backup=target.with_name(target.name+'.constraint-relay-backup')
    if target.is_symlink() or backup.is_symlink():
        raise ValueError('Refusing a linked or out-of-project hook configuration.')
    resolved = target.resolve()
    if not resolved.is_relative_to(Path(project).resolve()):
        raise ValueError('Refusing a linked or out-of-project hook configuration.')
    data, fingerprint = _read_config(target)
    if not isinstance(data,dict) or not isinstance(data.get('hooks',{}),dict):raise ValueError('existing config must contain an object hooks map')
    original=json.dumps(data,ensure_ascii=False,sort_keys=True);mapping=data.get('hooks',{})
    emptied=[]
    previous_settings=set()
    proposed = {}
    counts = dict(added=0, updated=0, removed=0, unchanged=0)
    groups = {}
    scoped = set()
    for event in EVENTS[agent]:
        existing=mapping.get(event,[])
        if not isinstance(existing,list):raise ValueError('existing event must be a hook list')
        preserved=[]
        for group in existing:
            binding = _binding(group, agent, event, check_launcher=not remove)
            if not binding:preserved.append(group)
            elif len(group['hooks'])!=1:raise ValueError('managed command mixed with another command; manual resolution required')
            else:
                previous_settings.add(binding)
                if not remove and agent != "workbuddy" and _has_local_scope(group, project):
                    scoped.add(event)
        groups[event] = existing, preserved

    for event, (existing, preserved) in groups.items():
        # Count groups here, before replacing them. Several can share a binding.
        managed = len(existing) - len(preserved)
        if remove:
            counts["removed"] += managed
        else:
            matcher='resume|compact' if event=='SessionStart' else ''
            # A missing event in a partially copied Codex plugin inherits its
            # project restriction. Don't narrow an existing unscoped event.
            inherit = agent == "codex" and not managed and bool(scoped)
            scope = project if agent == "workbuddy" or event in scoped or inherit else None
            handler={'type':'command','command':command(agent,event,home,budget,scope),'timeout':3}
            if agent=='codex':handler['additionalContextLimit']=5000
            if agent=='gemini':
                matcher = ''
                handler['timeout'] = 3000
                handler['name'] = 'constraint-relay-' + event
            group={'hooks':[handler]}
            if matcher:group['matcher']=matcher
            proposed[event] = [group]
            if managed:
                counts["unchanged" if existing[-1] == group else "updated"] += 1
                counts["removed"] += managed - 1
            else:
                counts["added"] += 1
            preserved.append(group)
        if preserved:mapping[event]=preserved
        elif existing:
            emptied.append(event)
            del mapping[event]
    if emptied:
        previous=_original_hooks(backup)
        for event in emptied:
            if previous and previous.get(event)==[]:mapping[event]=[]
        if not mapping and previous!={}:data.pop('hooks',None)
    if mapping:data['hooks']=mapping
    changed = original != json.dumps(data,ensure_ascii=False,sort_keys=True)
    return Review(target, data, changed, frozenset(previous_settings),
                  {"hooks": proposed}, counts, resolved, fingerprint)


def plan(project,agent,home,budget=3600,remove=False):
    return review(project, agent, home, budget, remove)[:3]


def apply(project,agent,home,budget=3600,remove=False,*,expected=None):
    changes = review(project, agent, home, budget, remove)
    target = changes.target
    if expected is not None and changes.previous != expected:
        raise ValueError("Project settings changed. Review this project again before installing.")
    backup=None
    if changes.changed:
        target.parent.mkdir(exist_ok=True)
        if target.exists():
            backup=target.with_name(target.name+'.constraint-relay-backup')
            if not backup.exists():shutil.copy2(target,backup)
        descriptor,path=tempfile.mkstemp(prefix='.constraint-relay-',dir=target.parent)
        try:
            with os.fdopen(descriptor,'w',encoding='utf-8',newline='\n') as f:
                json.dump(changes.data, f, ensure_ascii=False, indent=2)
                f.write('\n')
                f.flush()
                os.fsync(f.fileno())
            _verify_target(changes)
            os.replace(path, target)
        finally:
            if os.path.exists(path):os.unlink(path)
    return {
        'config': str(changes.resolved_target), 'changed': changes.changed,
        'backup': str(backup) if backup else None,
        'trust': ('Codex command hooks may require native /hooks approval before they run. '
                  'This installer does not bypass trust.' if agent == 'codex' and not remove else None),
    }


def _discard_bundle(created, writing):
    """Undo only our own writes. Never walk the destination or remove a nonempty folder."""
    for path, (identity, expected) in reversed(created.items()):
        try:
            if path.resolve() != path:
                continue
            before = path.lstat()
            if not os.path.samestat(before, identity):
                continue
            if expected is None:
                path.rmdir()
                continue
            with path.open("rb") as source:
                if not os.path.samestat(os.fstat(source.fileno()), identity):
                    continue
                actual = source.read(len(expected) + 1)
            # A failed write can leave just a prefix. Completed files must still match exactly.
            if actual != expected and not (path == writing and expected.startswith(actual)):
                continue
            if _unchanged_since_read(path, before):
                path.unlink()
        except (OSError, RuntimeError):
            # Leave conflicting entries alone and propagate the original build error.
            pass


def _write_bundle(root, files):
    created = {}
    writing = None
    try:
        for path, body in files.items():
            for folder in reversed(path.parents):
                if folder in created:
                    if not os.path.samestat(folder.lstat(), created[folder][0]):
                        raise ValueError("Marketplace directory changed during creation.")
                elif folder.is_relative_to(root) or not folder.exists():
                    # Only ancestors above the marketplace may already exist.
                    folder.mkdir()
                    created[folder] = (folder.lstat(), None)
            writing = path
            with path.open("xb") as output:
                created[path] = (os.fstat(output.fileno()), body)
                if output.write(body) != len(body):
                    raise OSError("Incomplete marketplace file write.")
            writing = None
    except BaseException:
        _discard_bundle(created, writing)
        raise


def bundle(target, project, home, budget):
    """Generate a local Codex marketplace bound to one exact working directory."""
    from . import __version__
    if not project.is_dir() or not 900 <= budget <= 32768:
        raise ValueError("Choose an existing project and a budget of 900..32768 bytes.")
    if review(project, "codex", home, budget).previous:
        raise ValueError("Remove existing Constraint Relay project hooks before using a plugin.")
    root = target.parent.resolve() / target.name
    plugin = root / "plugins" / "constraint-relay"
    files = {}

    def include(path, content):
        text = json.dumps(content, indent=2) + "\n"
        files[path] = text.replace("\n", os.linesep).encode("utf8")

    include(plugin / ".codex-plugin/plugin.json", {
        "name": "constraint-relay", "version": __version__,
        "description": "Restore source-linked user goals after compaction for one local project.",
        "hooks": "./hooks/hooks.json"})
    hooks = {}
    for event in EVENTS["codex"]:
        group = {"hooks": [{"type": "command", "timeout": 3,
                            "command": command("codex", event, home, budget, project),
                            "additionalContextLimit": 5000}]}
        if event == "SessionStart":
            group["matcher"] = "resume|compact"
        hooks[event] = [group]
    include(plugin / "hooks/hooks.json", {"hooks": hooks})
    # Finish validation and serialization before creating anything. Publish the index last.
    include(root / ".agents/plugins/marketplace.json", {
        "name": "relay-local", "plugins": [{
            "name": "constraint-relay", "source": {"source": "local", "path": "./plugins/constraint-relay"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Productivity"}]})
    result = {"marketplace": str(root), "project": str(project.resolve()),
              "plugin": "constraint-relay@relay-local", "enabled": False}
    _write_bundle(root, files)
    return result
