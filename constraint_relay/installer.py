from __future__ import annotations
from pathlib import Path
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

from .hosts import EVENTS, PROJECT_CONFIGS

MARKER='constraint-relay-v1'


def config_path(project, agent):
    if agent not in PROJECT_CONFIGS:
        raise ValueError("This host uses a separate plugin. Use prepare --agent " + agent)
    return Path(project) / PROJECT_CONFIGS[agent]


def hook_argv(agent,event,home,budget,only_project=None):
    launcher = Path(__file__).resolve().with_name("runner.py")
    args = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-I", str(launcher)]
    args += ['--home',str(Path(home).resolve()),'hook','--agent',agent,'--event',event,'--budget',str(budget),'--managed-hook',MARKER]
    if only_project:
        from .engine import project_key
        args += ["--only-project", project_key(only_project)]
    return args


def command(agent,event,home,budget,only_project=None):
    args = hook_argv(agent,event,home,budget,only_project)
    if os.name == "nt":
        # A host may pass the command through cmd.exe. Refuse paths with
        # expansion / control characters that list2cmdline alone won't quote.
        if any(any(ch in arg for ch in '"\r\n%&|<>^!') for arg in args):
            raise ValueError("Move Relay and its state to a path without shell metacharacters.")
        return subprocess.list2cmdline(args)
    return shlex.join(args)


def ours(item):
    if not isinstance(item,dict):return False
    hooks=item.get('hooks',[])
    return isinstance(hooks,list) and any(isinstance(x,dict) and isinstance(x.get('command'),str) and MARKER in x['command'] and '--managed-hook' in x['command'] for x in hooks)


def plan(project,agent,home,budget=3600,remove=False):
    if agent not in EVENTS:raise ValueError('unsupported agent')
    if not isinstance(budget,int) or not 900<=budget<=32768:raise ValueError('budget must be 900..32768 bytes')
    target=config_path(project,agent)
    if (not target.resolve().is_relative_to(Path(project).resolve()) or target.is_symlink()
            or target.with_name(target.name + '.constraint-relay-backup').is_symlink()):
        raise ValueError('Refusing a linked or out-of-project hook configuration.')
    data=json.loads(target.read_text(encoding='utf-8-sig')) if target.exists() else {}
    if not isinstance(data,dict) or not isinstance(data.get('hooks',{}),dict):raise ValueError('existing config must contain an object hooks map')
    original=json.dumps(data,ensure_ascii=False,sort_keys=True);mapping=data.setdefault('hooks',{})
    for event in EVENTS[agent]:
        existing=mapping.get(event,[])
        if not isinstance(existing,list):raise ValueError('existing event must be a hook list')
        if any(ours(x) and len(x.get('hooks',[]))!=1 for x in existing):raise ValueError('managed command mixed with another command; manual resolution required')
        preserved=[x for x in existing if not ours(x)]
        if not remove:
            matcher='resume|compact' if event=='SessionStart' else ''
            scope = project if agent == "workbuddy" else None
            handler={'type':'command','command':command(agent,event,home,budget,scope),'timeout':3}
            if agent=='codex':handler['additionalContextLimit']=5000
            if agent=='gemini':
                matcher = ''
                handler['timeout'] = 3000
                handler['name'] = 'constraint-relay-' + event
            group={'hooks':[handler]}
            if matcher:group['matcher']=matcher
            preserved.append(group)
        if preserved:mapping[event]=preserved
        else:mapping.pop(event,None)
    if not mapping:data.pop('hooks',None)
    return target,data,original!=json.dumps(data,ensure_ascii=False,sort_keys=True)


def apply(project,agent,home,budget=3600,remove=False):
    target,data,changed=plan(project,agent,home,budget,remove);backup=None
    if changed:
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():
            backup=target.with_name(target.name+'.constraint-relay-backup')
            if not backup.exists():shutil.copy2(target,backup)
        descriptor,path=tempfile.mkstemp(prefix='.constraint-relay-',dir=target.parent)
        try:
            with os.fdopen(descriptor,'w',encoding='utf-8',newline='\n') as f:
                json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
            os.replace(path,target)
        finally:
            if os.path.exists(path):os.unlink(path)
    return {'config':str(target.resolve()),'changed':changed,'backup':str(backup) if backup else None,'trust':'Codex command hooks may require native /hooks approval before they run. This installer does not bypass trust.' if agent=='codex' and not remove else None}


def bundle(target, project, home, budget):
    """Generate a local Codex marketplace bound to one exact working directory."""
    from . import __version__
    if not project.is_dir() or not 900 <= budget <= 32768:
        raise ValueError("Choose an existing project and a budget of 900..32768 bytes.")
    if plan(project, "codex", home, budget, remove=True)[2]:
        raise ValueError("Remove existing Constraint Relay project hooks before using a plugin.")
    root = target.resolve()
    root.mkdir(parents=True, exist_ok=False)
    plugin = root / "plugins" / "constraint-relay"

    def write(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf8")

    write(root / ".agents/plugins/marketplace.json", {
        "name": "relay-local", "plugins": [{
            "name": "constraint-relay", "source": {"source": "local", "path": "./plugins/constraint-relay"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Productivity"}]})
    write(plugin / ".codex-plugin/plugin.json", {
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
    write(plugin / "hooks/hooks.json", {"hooks": hooks})
    return {"marketplace": str(root), "project": str(project.resolve()),
            "plugin": "constraint-relay@relay-local", "enabled": False}
