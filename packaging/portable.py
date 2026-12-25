"""Build a Windows folder bundle and smoke-test what will go into the archive."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay import __version__


def verify(exe):
    with tempfile.TemporaryDirectory(prefix="relay 中文 smoke ") as folder:
        project = Path(folder).resolve()
        cmd = [str(exe), "--home", str(project / "state")]
        for agent in ("codex", "claude", "gemini"):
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
            (package / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / name, package / name)
        for name in ("LICENSE.txt", "tcl/tcl8.6/license.terms", "tcl/tk8.6/license.terms"):
            source = Path(sys.base_prefix) / name
            if source.is_file():
                shutil.copyfile(source, package / name.replace("/", "-"))
        archive = dist / f"ConstraintRelay-{__version__}-windows-x64.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
            for file in sorted(package.rglob("*")):
                if file.is_file():
                    output.write(file, file.relative_to(base))
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        print(archive.name, digest)


if __name__ == "__main__":
    build()
