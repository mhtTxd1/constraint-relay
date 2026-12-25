"""Build a Windows folder bundle and smoke-test what will go into the archive."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay import __version__
from constraint_relay.integrations import skill_zip


def verify(exe):
    with tempfile.TemporaryDirectory(prefix="relay 中文 smoke ") as folder:
        project = Path(folder).resolve()
        cmd = [str(exe), "--home", str(project / "state")]
        for agent in ("codex", "claude", "gemini", "workbuddy"):
            def run(action):
                out = subprocess.check_output(cmd + [action, "--agent", agent, "--project", "."],
                                              cwd=project, timeout=20)
                return json.loads(out)

            target = Path(run("install")["config"])
            hooks = json.loads(target.read_text("utf-8"))["hooks"]
            if run("doctor")["project_hooks"] != "match":
                raise RuntimeError("Configuration does not match")

            def fire(name, **fields):
                payload = dict(cwd=str(project), session_id="example", hook_event_name=name, **fields)
                command = hooks[name][0]["hooks"][0]["command"]
                return subprocess.check_output(command, shell=True, cwd=project,
                    input=json.dumps(payload).encode(), timeout=10).decode()

            if agent == "gemini":
                fire("BeforeAgent", prompt="Never deploy.")
                fire("PreCompress", trigger="manual")
                text = fire("BeforeAgent", prompt="Continue.")
            else:
                fire("UserPromptSubmit", prompt="Never deploy.")
                text = fire("SessionStart", source="compact")
            if "Never deploy." not in text or run("doctor")["handoffs"] != 1:
                raise RuntimeError("Portable hook failed for " + agent)
            run("uninstall")
            if run("doctor")["project_hooks"] != "absent":
                raise RuntimeError("Removal failed")
            print("Verified portable commands:", agent)
        verify_adapters(cmd, project)


def write_digest(path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    # Standard two-space sha256sum file. Publish only the filename, never local paths.
    path.with_name(path.name + ".sha256").write_bytes(f"{digest}  {path.name}\n".encode("ascii"))
    print(path.name, digest)


def verify_adapters(cmd, project):
    """Exercise each packaged entry from a path containing spaces and non-ASCII."""
    def prepare(agent):
        args = [*cmd, "prepare", "--agent", agent, "--project", "."]
        result = json.loads(subprocess.check_output(args, cwd=project, timeout=20))
        return Path(result["entry"])

    skill = prepare("workbuddy")
    if skill.read_bytes() != skill_zip():
        raise RuntimeError("Desktop skill differs from the standalone ZIP")

    patch = prepare("deepseek")
    commands = json.loads((patch.parent / "relay.json").read_text("utf-8"))["commands"]
    if not patch.is_file() or not (patch.parent / "index.js").is_file():
        raise RuntimeError("Missing DSH entry files")

    def fire(event, **fields):
        raw = dict(cwd=str(project), session_id="frozen", hook_event_name=event, **fields)
        return subprocess.check_output(commands[event], cwd=project, input=json.dumps(raw).encode(), timeout=10)

    fire("UserPromptSubmit", prompt="Keep the lighthouse.")
    if b"Keep the lighthouse." not in fire("SessionStart", source="compact"):
        raise RuntimeError("Packaged DSH invocation failed")

    plugin = prepare("doubao")
    hooks = json.loads((plugin / "com.doubao/hooks/hooks.json").read_text("utf-8"))["hooks"]
    dispatch = hooks["UserPromptSubmit"][0]["hooks"][0]["commandWindows"]
    env = dict(os.environ, PLUGIN_ROOT=str(plugin), CONSTRAINT_RELAY_HOME=str(project / "state"))
    event = dict(cwd=str(project), session_id="personal", prompt="Never send this report.",
                 agent_type="main_agent", agent_id="owner", hook_event_name="UserPromptSubmit")
    output = subprocess.check_output(dispatch, cwd=project, shell=True, env=env,
                                     input=json.dumps(event).encode(), timeout=10)
    args = [*cmd, "pack", "--agent", "doubao", "--project", ".", "--session", "personal"]
    packet = json.loads(subprocess.check_output(args, cwd=project, timeout=10))
    if output or event["prompt"] not in packet["text"]:
        raise RuntimeError("Doubao must capture locally without automatic context output")
    print("Verified DSH commands, Doubao dispatch and WorkBuddy desktop skill")


def copy_document(name, package):
    """Keep bundled images and guides local. Link source-only files to this release."""
    target = package / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix != ".md":
        shutil.copyfile(ROOT / name, target)
        return
    source = (ROOT / name).read_text("utf-8")
    base = f"https://github.com/mhtTxd1/constraint-relay/blob/v{__version__}/"
    source = re.sub(r"\]\((?:\.\./)?((?:evaluation|\.github)/[^)]+)\)", rf"]({base}\1)", source)
    target.write_text(source, encoding="utf-8", newline="\n")


def build():
    if sys.platform != "win32":
        raise SystemExit("Build this distribution on Windows.")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="relay build ") as folder:
        base = Path(folder)
        subprocess.run([sys.executable, "-m", "PyInstaller", "--onedir", "--noupx", "--console",
                        "--hide-console", "hide-early", "--icon", str(ROOT / "packaging/lighthouse.ico"),
                        "--name", "ConstraintRelay",
                        "--paths", str(ROOT), "--distpath", str(base), "--specpath", str(base),
                        "--workpath", str(base / "work"), "--collect-data", "constraint_relay",
                        str(ROOT / "packaging/desktop.py")], cwd=ROOT, check=True)
        package = base / "ConstraintRelay"
        verify(package / "ConstraintRelay.exe")
        for name in ("ui.js", "ui.css", "index.html", "icon.svg", "icons.js", "context.js",
                     "context.css", "audit.js", "timeline.js", "coast.webp", "coast-night.webp",
                     "workspace.css", "LUCIDE-LICENSE.txt"):
            if not (package / "_internal/constraint_relay/static" / name).is_file():
                raise RuntimeError("Missing dashboard asset " + name)
        for name in ("README.md", "README.zh-CN.md", "docs/guide.md", "docs/guide.zh-CN.md",
                     "docs/review.md", "docs/review.zh-CN.md", "docs/dashboard.png", "docs/changes.png",
                     "docs/checks.png", "docs/handoff.png", "docs/overview-light.png", "docs/overview-dark.png",
                     "docs/comparison.md", "docs/comparison.zh-CN.md", "constraint_relay/static/icon.svg",
                     "constraint_relay/static/LUCIDE-LICENSE.txt"):
            copy_document(name, package)
        for name in ("LICENSE.txt", "tcl/tcl8.6/license.terms", "tcl/tk8.6/license.terms"):
            source = Path(sys.base_prefix) / name
            if source.is_file():
                shutil.copyfile(source, package / name.replace("/", "-"))
        archive = dist / f"ConstraintRelay-{__version__}-windows-x64.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
            for file in sorted(package.rglob("*")):
                if file.is_file():
                    output.write(file, file.relative_to(base))
        write_digest(archive)
        skill = dist / f"ConstraintRelay-{__version__}-workbuddy-skill.zip"
        skill.write_bytes(skill_zip())
        write_digest(skill)


if __name__ == "__main__":
    build()
