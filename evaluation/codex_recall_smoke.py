"""Exercise real Codex CLI UserPromptSubmit delivery against a loopback provider.

Run python -IB evaluation/codex_recall_smoke.py --codex-bin /path/to/codex
or set CODEX_BIN. Each case uses a fresh ephemeral thread. Only Relay's
ledger is seeded. This checks request delivery, not native compaction or
model behavior. Only the synthetic case summaries are printed.
"""

import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import re
import shlex
from socketserver import ThreadingTCPServer
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"
EVENT = "UserPromptSubmit"
MODEL = "constraint-relay-test"
QUOTE = "The cache ceiling is 147 MB."
QUESTION = "What was the cache ceiling we agreed on earlier?"
REGULAR = "Review the cache ceiling in the draft."
TOPICS = ("analytics audit billing catalog checkout email exports import inventory invoices metrics orders "
          "payments pricing profile refunds reports search shipping support telemetry tracing users widgets").split()


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reject(self):
        self.server.rejected = True
        self.send_error(403)

    do_CONNECT = do_GET = reject

    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        if (self.path != "/v1/responses" or not 0 < size <= 4 * 1024 * 1024
                or self.headers.get("Host") != f"127.0.0.1:{self.server.server_address[1]}"
                or any(key in self.headers for key in ("Authorization", "Cookie", "X-Api-Key"))):
            return self.reject()
        request = json.loads(self.rfile.read(size))
        if request.get("model") != MODEL:
            return self.reject()
        self.server.requests.append(request)
        item = {"type": "message", "role": "assistant", "id": "msg_1", "status": "completed",
                "content": [{"type": "output_text", "text": "WIRE_OK", "annotations": []}]}
        response = {"id": "resp_1", "object": "response", "created_at": 1, "model": MODEL,
                    "status": "completed", "output": [item]}
        events = [
            {"type": "response.created", "response": {**response, "status": "in_progress", "output": []}},
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {"type": "response.completed", "response": response},
        ]
        body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def isolated_env(base, endpoint):
    home, tmp, codex_home = base / "home", base / "tmp", base / "codex"
    for path in (home, tmp, codex_home, home / "local", home / "roaming", base / "project/.git"):
        path.mkdir(parents=True)
    # Allowlist from scratch. No inherited credentials, proxy, CLI session or Git config.
    env = dict(HOME=str(home), USERPROFILE=str(home), USER="tester", USERNAME="tester",
               APPDATA=str(home / "roaming"), LOCALAPPDATA=str(home / "local"),
               TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp), CODEX_HOME=str(codex_home),
               CONSTRAINT_RELAY_HOME=str(base / "state"), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CEILING_DIRECTORIES=str(base),
               PATH=os.defpath, LANG="C.UTF-8", CI="1", DO_NOT_TRACK="1",
               HTTP_PROXY=endpoint, HTTPS_PROXY=endpoint, ALL_PROXY=endpoint,
               NO_PROXY="127.0.0.1", OPENAI_BASE_URL=endpoint + "/v1")
    if os.name == "nt":
        system = Path(os.environ["SYSTEMROOT"])
        # Without PATHEXT cmd.exe can launch the Python hook detached from its pipes.
        system32 = system / "System32"
        env.update(SYSTEMROOT=str(system), WINDIR=str(system), COMSPEC=str(system32 / "cmd.exe"),
                   PATHEXT=".COM;.EXE;.BAT;.CMD",
                   PATH=os.pathsep.join(map(str, (system32, system32 / "WindowsPowerShell/v1.0"))))
    return env


def configure(base, endpoint):
    config = f"""
model = "{MODEL}"
model_provider = "relay-loopback"
chatgpt_base_url = "{endpoint}/disabled"
cli_auth_credentials_store = "file"
check_for_update_on_startup = false
web_search = "disabled"
approval_policy = "never"
[analytics]
enabled = false
[feedback]
enabled = false
[features]
hooks = true
apps = false
plugins = false
remote_plugin = false
memories = false
external_agent_memory_import = false
shell_snapshot = false
shell_snapshot_v2 = false
shell_tool = false
system_proxy_fallback = false
statsig_gates = false
daemon_auto_start = false
daemon_updates = false
api_key_model_discovery = false
enable_request_compression = false
[model_providers.relay-loopback]
name = "Loopback test"
base_url = "{endpoint}/v1"
wire_api = "responses"
requires_openai_auth = false
request_max_retries = 0
stream_max_retries = 0
[projects.{json.dumps(str(base / "project"))}]
trust_level = "trusted"
"""
    (base / "codex/config.toml").write_text(config, encoding="utf-8")


def run_cli(binary, base, env, prompt):
    # Hook trust is bypassed only for the one generated command in this empty project.
    return subprocess.run(
        [binary, "exec", "--ephemeral", "--strict-config", "--skip-git-repo-check",
         "--dangerously-bypass-hook-trust", "--sandbox", "read-only", "--color", "never", prompt],
        cwd=base / "project", env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=25,
    )


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def seed_and_forward(base, mode):
    """Test-only wrapper. Pass the real hook's stdin and stdout through byte for byte."""
    from constraint_relay.adaptive import update
    from constraint_relay.engine import Ledger
    from constraint_relay.installer import hook_argv

    project, state = base / "project", base / "state"
    check(base.resolve().parent == CACHE and base.name.startswith("recall-")
          and project == Path.cwd() and not sys.stdin.isatty(),
          "Expected isolated project and piped input")
    raw = sys.stdin.buffer.read(2 * 1024 * 1024 + 1)
    event = json.loads(raw)
    check(event["hook_event_name"] == EVENT and Path(event["cwd"]).resolve() == project
          and event["prompt"] in (QUESTION, REGULAR) and event["turn_id"] and event["session_id"],
          "Unexpected Codex hook input")
    key = project, "codex", event["session_id"]
    state.mkdir()  # Never reuse a ledger, even if the host invokes the hook twice.
    with closing(Ledger(state)) as db:
        update(db, *key, "mode", value=mode)
        check(db.preferences(project, "codex").mode == mode, "Mode did not take effect")
        db.record(*key, QUOTE)
        for topic in TOPICS:
            db.record(*key, f"Always keep the {topic} report in its own read-only directory.")
        pack = db.pack(*key, event="compact", budget=900)
        omitted = (1 in pack.coverage["omitted_turns"] and QUOTE not in pack.text
                   and all(s[0] != 1 for s in pack.coverage["spans"]))
        check(0 < pack.byte_count <= 900 and omitted, "Compact must omit the historical source")

    args = hook_argv("codex", EVENT, state, 3600)
    args.insert(1, "-B")  # Keep bytecode out of the checkout even with Python -I.
    result = subprocess.run(args, input=raw, capture_output=True, timeout=5)
    with Ledger.inspect(state) as db:
        rows = db.recall(*key, turn=len(TOPICS) + 2)["sources"]
    evidence = dict(prompt=event["prompt"], compact_bytes=pack.byte_count, omitted=omitted,
                    recorded=bool(rows and rows[0]["body"] == event["prompt"]),
                    clean=result.returncode == 0 and not result.stderr, stdout=result.stdout.decode("utf-8"))
    (base / "evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
    sys.stdout.buffer.write(result.stdout)
    raise SystemExit(result.returncode)


def install_wrapper(base, mode):
    from constraint_relay.installer import plan

    path, config, _ = plan(base / "project", "codex", base / "state")
    hook = config["hooks"][EVENT][0]["hooks"][0]
    args = [sys.executable, "-IB", str(Path(__file__).resolve()), "--seed", str(base), mode]
    hook["command"] = subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)
    hook["timeout"] = 10
    path.parent.mkdir()
    path.write_text(json.dumps({"hooks": {EVENT: config["hooks"][EVENT]}}), encoding="utf-8")


def measure(base, request, mode, prompt):
    path = base / "evidence.json"
    check(path.is_file(), "Hook did not complete the isolated seed and production call")
    evidence = json.loads(path.read_bytes())
    check(evidence["recorded"] and evidence["prompt"] == prompt, "Prompt capture failed")
    check(evidence["clean"], "Production hook returned an error or wrote stderr")
    output = json.loads(evidence["stdout"])["hookSpecificOutput"] if evidence["stdout"] else {}
    context = output.get("additionalContext", "")
    parts = [(item["role"], part["text"]) for item in request["input"] if item.get("type") == "message"
             for part in item["content"] if part.get("type") == "input_text"]
    check(parts.count(("user", prompt)) == 1, "Expected one unchanged user prompt")
    expected = mode == "adaptive" and prompt == QUESTION
    wire = json.dumps(request)
    count = wire.count(QUOTE)
    roles = [role for role, text in parts if context and text == context]
    if expected:
        passed = (output.get("hookEventName") == EVENT and QUOTE in context and count == 1
                  and parts[-2:] == [("user", prompt), ("developer", context)]
                  and json.loads(context.splitlines()[-1]) == {"turn": 1, "quote": QUOTE})
    else:
        passed = (not evidence["stdout"] and "147 MB" not in wire
                  and "Historical user quotation" not in wire and parts[-1] == ("user", prompt))
    return dict(mode=mode, prompt=prompt, compact_bytes=evidence["compact_bytes"],
                turn_1_omitted=evidence["omitted"], prompt_recorded=evidence["recorded"],
                hook_context_bytes=len(context.encode()), exact_context_roles=roles,
                wire_quote_count=count, passed=passed)


def run_case(binary, mode, prompt):
    with (tempfile.TemporaryDirectory(dir=CACHE, prefix="recall-") as folder,
          ThreadingTCPServer(("127.0.0.1", 0), Provider) as server):
        base = Path(folder)
        endpoint = f"http://127.0.0.1:{server.server_address[1]}"
        env = isolated_env(base, endpoint)
        configure(base, endpoint)
        install_wrapper(base, mode)
        server.daemon_threads = True
        server.requests, server.rejected = [], False
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            result = run_cli(binary, base, env, prompt)
        finally:
            server.shutdown()
            thread.join()
        check(not server.rejected and len(server.requests) == 1, "Expected exactly one local model request")
        check(result.returncode == 0 and result.stdout.strip() == b"WIRE_OK", "Codex exec failed")
        report = measure(base, server.requests[0], mode, prompt)
        version = re.search(rb"(?m)^OpenAI Codex v([0-9][\w.+-]*)", result.stderr)
        report.update(loopback_requests=len(server.requests),
                      codex_version=version[1].decode() if version else None)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-bin", type=Path, default=os.environ.get("CODEX_BIN"))
    binary = parser.parse_args().codex_bin
    if not binary or not binary.is_file():
        parser.error("Pass --codex-bin or set CODEX_BIN to a local Codex executable.")
    check(CACHE.resolve() == CACHE, "Refusing redirected cache")
    CACHE.mkdir(exist_ok=True)
    passed = True
    for mode in ("adaptive", "classic"):
        for prompt in (QUESTION, REGULAR):
            try:
                report = run_case(binary.resolve(), mode, prompt)
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                error = "Codex timed out" if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
                report = dict(mode=mode, prompt=prompt, passed=False, error=error)
            except (OSError, ValueError, TypeError, KeyError) as exc:
                # Avoid printing local paths, CLI logs or raw request content.
                report = dict(mode=mode, prompt=prompt, passed=False, error=type(exc).__name__)
            print(json.dumps(report), flush=True)
            passed &= report["passed"]
    return 0 if passed else 1


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    if sys.argv[1:2] == ["--seed"]:
        seed_and_forward(Path(sys.argv[2]), sys.argv[3])
    raise SystemExit(main())
