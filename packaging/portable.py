"""Build a Windows portable ZIP and smoke-test an extracted copy."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import hashlib
from http.client import HTTPConnection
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
from constraint_relay.dashboard import FILES
from constraint_relay.integrations import skill_zip


def verify(exe):
    with tempfile.TemporaryDirectory(prefix="relay 中文 smoke ") as folder:
        project = Path(folder).resolve()
        cmd = [str(Path(exe).resolve()), "--home", str(project / "state")]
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
        verify_session(cmd, project)
        verify_lookback(cmd, project)
        verify_assist(cmd, project)
        verify_adapters(cmd, project)


def verify_lookback(cmd, project):
    def hook(event, **fields):
        payload = dict(cwd=str(project), session_id="omitted", hook_event_name=event, **fields)
        raw = subprocess.check_output([*cmd, "hook", "--agent", "codex", "--event", event, "--budget", "900"],
                                      cwd=project, input=json.dumps(payload).encode(), timeout=20)
        return json.loads(raw)["hookSpecificOutput"]["additionalContext"] if raw else ""

    fact = "缓存上限是 147 MB。"
    prompts = [fact] + [f"Never edit the archived experiment folder sample_{i}." for i in range(12)]
    if any(hook("UserPromptSubmit", prompt=text) for text in prompts):
        raise RuntimeError("Unexpected extra context during capture")
    compact = hook("SessionStart", source="compact")
    if not compact or fact in compact or hook("UserPromptSubmit", prompt="继续"):
        raise RuntimeError("Expected an omitted fact and a quiet follow-up")
    result = hook("UserPromptSubmit", prompt="之前定的缓存上限是多少？")
    if not result or json.loads(result.splitlines()[-1]) != {"turn": 1, "quote": fact}:
        raise RuntimeError("Packaged lookback failed")
    print("Verified portable one-quote lookup after an omission")


def smoke_environment(project):
    env = dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "CODEX_HOME", "TEMP", "TMP"),
                        str(project))
    env["CONSTRAINT_RELAY_HOME"] = str(project / "state")
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    return env


def verify_assist(cmd, project):
    """Trigger host review with a two-turn conflict in a separate Codex session."""
    session = "assist"
    env = smoke_environment(project)

    def run(action, *args, data=b""):
        return subprocess.check_output([*cmd, action, "--agent", "codex", *args],
                                       cwd=project, env=env, input=data, timeout=20)

    def hook(event, **fields):
        payload = dict(cwd=str(project), session_id=session, hook_event_name=event, **fields)
        raw = run("hook", "--event", event, "--budget", "900", data=json.dumps(payload).encode())
        return json.loads(raw)["hookSpecificOutput"]["additionalContext"] if raw else ""

    def compact(mode):
        prefs = json.loads(run("preferences", "--project", ".", "--assist", mode))
        if prefs.get("assist", "off") != mode:
            raise RuntimeError("Portable assist preference mismatch: " + mode)
        text = hook("SessionStart", source="compact")
        size = len(text.encode())
        last = json.loads(run("status", "--project", ".", "--session", session))["last_delivery"]
        if "Never push." not in text or not last or last["event"] != "compact" or last["bytes"] != size:
            raise RuntimeError("Portable assist handoff mismatch: " + mode)
        return size, json.loads(last["coverage"])

    for prompt in ("Never push.", "Push to staging."):
        if hook("UserPromptSubmit", prompt=prompt):
            raise RuntimeError("Unexpected context during portable assist capture")
    host_bytes, coverage = compact("host")
    off_bytes, baseline = compact("off")
    if "assist" in baseline:
        raise RuntimeError("Portable host assist remained active after opt-out")
    extra = host_bytes - off_bytes
    assist = coverage.get("assist", {})
    if assist.get("check") != [1, 2] or extra <= 0 or assist.get("added_bytes") != extra:
        raise RuntimeError("Portable host review did not match the compaction receipt")
    print("Verified portable host assist opt-in and opt-out on compaction")

    session = "assist-question"
    facts = ["The quiet zone label is amber.", "The guest zone label is violet."]
    for prompt in facts + [f"Never change the archived source file number {n}." for n in range(12)]:
        if hook("UserPromptSubmit", prompt=prompt):
            raise RuntimeError("Unexpected context on a regular prompt")
    run("preferences", "--project", ".", "--assist", "host")
    base = hook("SessionStart", source="compact")
    question = "What was the quiet zone label and which guest zone label should appear?"
    reply = hook("UserPromptSubmit", prompt=question)
    if (not base or any(fact in base for fact in facts)
            or not 0 < len(reply.encode()) <= 512
            or [json.loads(line)["quote"] for line in reply.splitlines()[1:]] != facts
            or hook("UserPromptSubmit", prompt="Again, " + question)):
        raise RuntimeError("Packaged compound follow-up failed")
    run("preferences", "--project", ".", "--assist", "off")
    print("Verified one compound lookup in the remaining compaction allowance")


@contextmanager
def dashboard_api(args, project):
    """Start the packaged dashboard on loopback without opening a browser."""
    with ThreadPoolExecutor(1) as reader, subprocess.Popen(
            [*args, "--no-open"], cwd=project, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as app:
        try:
            # Bound startup even if the packaged CLI never prints its URL.
            line = reader.submit(app.stdout.readline, 256).result(timeout=20)
            match = re.fullmatch(r"http://(127\.0\.0\.1:[0-9]+)/#([\w-]+)", line.decode("ascii").strip())
            if not match:
                raise RuntimeError("Missing local dashboard URL")
            authority, key = match.groups()
            headers = {"Origin": "http://" + authority, "X-Relay": key, "Content-Type": "application/json"}

            def post(**payload):
                with closing(HTTPConnection(authority, timeout=5)) as client:
                    client.request("POST", "/api", json.dumps(payload).encode(), headers)
                    response = client.getresponse()
                    if response.status != 200:
                        raise RuntimeError(f"Dashboard {payload['action']} returned {response.status}")
                    return json.loads(response.read())

            yield post
        finally:
            app.kill()


def verify_session(cmd, project):
    """Reuse the one synthetic Codex turn captured by the installed hook."""
    session = "example"
    scope = ["--agent", "codex", "--project", str(project)]
    budget = ["--budget", "2400"]
    with dashboard_api([*cmd, "dashboard", *scope, *budget], project) as post:
        for mode in ("classic", "adaptive"):
            args = [*cmd, "preferences", *scope, "--mode", mode]
            result = json.loads(subprocess.check_output(args, cwd=project, timeout=20))
            memory = post(action="view", session=session)["memory"]
            if result["mode"] != mode or memory["mode"] != mode or memory["editable"] is not False:
                raise RuntimeError("Portable preference mismatch: " + mode)

        for checkpoints in (False, True):
            options = {"checkpoints": True} if checkpoints else {}
            config = post(action="connection", session=session, **options)["config"]
            server = config["mcpServers"]["constraint-relay"]
            argv = [server["command"], *server["args"]]
            expected = [*cmd, "mcp", *scope, "--session=" + session, *budget]
            if checkpoints:
                expected.append("--allow-checkpoints")
            if argv != expected:
                raise RuntimeError("Dashboard generated an unexpected MCP command")
            verify_mcp(argv, project, checkpoints)

    # The standalone CLI has its own argument parsing and stdin handling.
    args = [*cmd, "checkpoint", *scope, "--session", session]
    items = [dict(turn=1, state="check", note="Review the checklist.")]
    data = json.dumps(dict(through=1, items=items)).encode()
    saved = subprocess.check_output([*args, "--save"], cwd=project, input=data, timeout=20)
    loaded = subprocess.check_output(args, cwd=project, timeout=20)
    if not json.loads(saved)["saved"] or json.loads(loaded)["items"] != items:
        raise RuntimeError("Portable CLI checkpoint round trip failed")
    print("Verified portable preferences, dashboard, read-only MCP and opt-in checkpoints")


def verify_mcp(argv, project, checkpoints):
    """Run the dashboard's actual command with one JSON-RPC exchange per mode."""
    readers = {"relay_context": {}, "relay_search": {"query": "deploy"}, "relay_turn": {"turn": 1}}
    if checkpoints:
        readers["relay_search"] = {"query": "What did I say about never deploy earlier?", "match": "topic"}
    items = [dict(turn=1, state="next", note="Review the plan.")]
    calls = dict(readers, relay_save_checkpoint=dict(through=1, items=items))
    if checkpoints:
        calls["relay_read_checkpoint"] = {}
    messages = [
        dict(id=0, method="initialize", params=dict(protocolVersion="2025-11-25", capabilities={},
                                                   clientInfo=dict(name="portable-smoke", version="1"))),
        dict(method="notifications/initialized"),
        dict(id=1, method="tools/list"),
    ]
    for i, (name, arguments) in enumerate(calls.items(), 2):
        messages.append(dict(id=i, method="tools/call", params=dict(name=name, arguments=arguments)))
    data = "".join(json.dumps(dict(jsonrpc="2.0", **msg)) + "\n" for msg in messages)
    output = subprocess.check_output(argv, cwd=project, input=data.encode(), timeout=20)
    replies = [json.loads(line) for line in output.splitlines()]
    if ([r.get("id") for r in replies] != list(range(2 + len(calls)))
            or any(r.get("jsonrpc") != "2.0" for r in replies)
            or replies[0]["result"]["serverInfo"]["version"] != __version__):
        raise RuntimeError("Invalid portable MCP handshake or response IDs")
    hints = {t["name"]: t["annotations"]["readOnlyHint"] for t in replies[1]["result"]["tools"]}
    expected = calls if checkpoints else readers
    if hints != {name: name != "relay_save_checkpoint" for name in expected}:
        raise RuntimeError("Unexpected portable MCP tools or write permissions")
    # Codex can probe the modern transport even if legacy initialization works.
    meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {},
            "io.modelcontextprotocol/clientInfo": {"name": "portable-smoke", "version": "1"}}
    probes = [dict(jsonrpc="2.0", id=i, method=m, params=dict(_meta=meta))
              for i, m in enumerate(("server/discover", "tools/list"))]
    raw = "".join(json.dumps(msg) + "\n" for msg in probes).encode()
    output = subprocess.check_output(argv, cwd=project, input=raw, timeout=20)
    discovered, listed = [json.loads(line)["result"] for line in output.splitlines()]
    if (any(r.get("ttlMs") != 0 or r.get("cacheScope") != "private" for r in (discovered, listed))
            or "2026-07-28" not in discovered["supportedVersions"]
            or listed["tools"] != replies[1]["result"]["tools"]):
        raise RuntimeError("Invalid MCP discovery or inconsistent tool scope")
    if not checkpoints and replies[-1].get("error", {}).get("code") != -32602:
        raise RuntimeError("Default MCP connection did not reject checkpoint writes")
    results = {}
    for name, reply in zip(expected, replies[2:]):
        result = reply.get("result")
        if not result or result.get("isError"):
            raise RuntimeError("Portable MCP call failed: " + name)
        results[name] = json.loads(result["content"][0]["text"])
    for name in readers:
        quotes = [item.get("quote") for item in results[name]["items"] if item.get("turn") == 1]
        if results[name]["through"] != 1 or "Never deploy." not in quotes:
            raise RuntimeError("Missing portable MCP evidence: " + name)
    if checkpoints and (not results["relay_search"].get("evidence_only")
                        or not results["relay_save_checkpoint"]["saved"]
                        or results["relay_read_checkpoint"]["items"] != items):
        raise RuntimeError("Portable MCP checkpoint round trip failed")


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
    repo = "https://github.com/mhtTxd1/constraint-relay"
    tag = f"v{__version__}"
    base = f"{repo}/blob/{tag}/"
    prefix = re.escape(repo)
    source = re.sub(prefix + r"/archive/refs/(?:heads/main|tags/v[\w.+-]+)\.zip",
                    f"{repo}/archive/refs/tags/{tag}.zip", source)
    source = re.sub(prefix + r'/releases(?:/tag/v[\w.+-]+)?(?=[")])', f"{repo}/releases/tag/{tag}", source)
    download = r"/releases/download/v[\w.+-]+/ConstraintRelay-[\w.+-]+-(?=windows-x64|workbuddy-skill)"
    source = re.sub(prefix + download, f"{repo}/releases/download/{tag}/ConstraintRelay-{__version__}-", source)
    source = re.sub(prefix + r"/blob/(?:main|v[\w.+-]+)/docs/", base + "docs/", source)
    source = re.sub(r"\]\((?:\.\./)?((?:evaluation|\.github)/[^)]+)\)", rf"]({base}\1)", source)
    target.write_text(source, encoding="utf-8", newline="\n")


def verify_archive(archive):
    """Run all checks from the finished ZIP, never from the PyInstaller staging tree."""
    with tempfile.TemporaryDirectory(prefix="relay 中文 zip ") as folder:
        root = Path(folder).resolve()
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(root)
        package = root / "ConstraintRelay"
        exe = package / "ConstraintRelay.exe"
        internal = package / "_internal"
        tk_init = internal / "_tk_data/tk.tcl"
        static = internal / "constraint_relay/static"
        required = [exe, tk_init, internal / "_tcl_data/init.tcl", internal / "_tkinter.pyd",
                    static / "LUCIDE-LICENSE.txt", *(static / name for name, _ in FILES.values())]
        for asset in required:
            if not asset.is_file() or not asset.stat().st_size:
                raise RuntimeError(f"Missing or empty portable file: {asset.name}")
        verify(exe)

        # Only instrument the disposable copy, after testing the untouched CLI.
        # Withdraw before Tk maps the window. The timer runs in mainloop, after
        # Launcher has built its widgets, without clicking any controls.
        with tk_init.open("ab") as script:
            script.write(b"""
wm withdraw .
after 0 {
    if {[wm state .] eq "withdrawn" && [llength [winfo children .]] > 0} {
        puts [wm title .]
        flush stdout
    }
    destroy .
}
""")
        profile = root / "profile"
        profile.mkdir()
        title = subprocess.check_output([str(exe)], cwd=profile, env=smoke_environment(profile),
                                        stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
                                        timeout=20)
        if title.split() != [b"Constraint", b"Relay", __version__.encode()]:
            raise RuntimeError("The packaged launcher did not initialize while hidden")
        print("Verified extracted ZIP and hidden launcher startup")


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
        for name in ("README.md", "README.zh-CN.md", "docs/guide.md", "docs/guide.zh-CN.md",
                     "docs/review.md", "docs/review.zh-CN.md", "docs/dashboard.png", "docs/changes.png",
                     "docs/checks.png", "docs/handoff.png", "docs/preferences.png", "docs/assist.png",
                     "docs/overview-light.png", "docs/overview-dark.png",
                     "docs/comparison.md", "docs/comparison.zh-CN.md", "constraint_relay/static/icon.svg",
                     "constraint_relay/static/LUCIDE-LICENSE.txt"):
            copy_document(name, package)
        for name in ("LICENSE.txt", "tcl/tcl8.6/license.terms", "tcl/tk8.6/license.terms"):
            source = Path(sys.base_prefix) / name
            if source.is_file():
                shutil.copyfile(source, package / name.replace("/", "-"))
        archive = base / f"ConstraintRelay-{__version__}-windows-x64.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as output:
            for file in sorted(package.rglob("*")):
                if file.is_file():
                    output.write(file, file.relative_to(base))
        verify_archive(archive)
        shutil.copyfile(archive, dist / archive.name)
        write_digest(dist / archive.name)
        skill = dist / f"ConstraintRelay-{__version__}-workbuddy-skill.zip"
        skill.write_bytes(skill_zip())
        write_digest(skill)


if __name__ == "__main__":
    build()
