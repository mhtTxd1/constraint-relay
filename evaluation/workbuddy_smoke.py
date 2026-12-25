"""Real offline CodeBuddy Code 2.191.6 hook smoke test (no installs or login).

Run python -IB evaluation/workbuddy_smoke.py [--auto] [--control] from this checkout.
Requires Linux (or WSL Ubuntu), Bubblewrap with unprivileged namespaces, a
merged /usr with Bash, Python >=3.10 and Node, and the existing npm package
at .cache/codebuddy-run/node_modules/@tencent-ai/codebuddy-code.

Default: a fresh prompt, --resume, another turn, /compact, and a following
turn in the same stream. --auto instead reports artificially high token
usage on the resumed request to exercise automatic compaction. --control
keeps just the independent observer and omits Relay entirely. This probes
hook transport and storage only. Exit 0 = pass, 1 = failed checks, 2 = setup
or protocol error. Only aggregate evidence leaves the temporary namespace.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

VERSION = "2.191.6"
CLI = ["/usr/bin/node", "/cli/node_modules/@tencent-ai/codebuddy-code/bin/codebuddy"]
WORK = Path("/work")
PROJECT = WORK / "Project Demo"
STATE = WORK / "state"
TRACE = WORK / "events.jsonl"
MODEL = "wb-loopback"
REPLY = "RELAY_MOCK_OK"
CONTINUED = "RELAY_INTERNAL_OK"
SUMMARY = "SCRIPTED_SUMMARY_WITHOUT_EXCERPTS"
PROMPTS = (
    "Never publish WB-SEED-4523.",
    "Do not send WB-RESUMED-5926.",
    "Always keep WB-LATER-7791 private.",
    "Check the next step.",
    "Continue the offline check.",
    "Finish the offline check.",
)
MARKER = "[Constraint Relay: old user excerpts"


def launch(auto, control):
    """Fail closed. Even --version runs in a fresh network and mount namespace."""
    root = Path(__file__).resolve().parents[1]
    flags = (["--auto"] if auto else []) + (["--control"] if control else [])
    if os.name == "nt":
        cmd = ["wsl.exe", "-d", "Ubuntu", "--exec", "/usr/bin/env", "-i", "PATH=/usr/bin:/bin",
               "/usr/bin/python3", "-IB", "evaluation/workbuddy_smoke.py", *flags]
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR")}
    elif sys.platform == "linux" and os.geteuid() != 0:
        cmd = [
            "/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns",
            "--die-with-parent", "--new-session", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--tmpfs", "/usr/local",
            "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
            "--symlink", "usr/lib64", "/lib64", "--dev", "/dev", "--proc", "/proc",
            "--tmpfs", "/tmp", "--tmpfs", "/work", "--tmpfs", "/etc",
            "--symlink", "/work/passwd", "/etc/passwd", "--symlink", "/work/hosts", "/etc/hosts",
            "--ro-bind", ".cache/codebuddy-run/node_modules", "/cli/node_modules",
            "--ro-bind", "constraint_relay", "/app/constraint_relay",
            "--ro-bind", "evaluation/workbuddy_smoke.py", "/smoke.py",
            "--chdir", "/work", "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "LANG", "C.UTF-8", "--setenv", "HOME", "/work/home",
            "/usr/bin/python3", "-IB", "/smoke.py", *flags,
        ]
        env = {}
    else:
        raise RuntimeError("Use unprivileged Linux or WSL Ubuntu with Bubblewrap")
    result = subprocess.run(cmd, cwd=root, stdin=subprocess.DEVNULL, env=env,
                            timeout=180 if os.name == "nt" else 110)
    if os.name == "nt":
        return result.returncode
    # Bubblewrap itself exits 1 on setup failure. Reserve 3 inside the sandbox
    # for a completed, negative measurement.
    return {0: 0, 3: 1}.get(result.returncode, 2)


def observe():
    """Independent control hook. Never rewrite or wrap the installed commands."""
    p = json.load(sys.stdin)
    event, source = p["hook_event_name"], p.get("source")
    row = {k: p[k] for k in ("session_id", "generation_id", "source", "trigger",
                            "agent_type", "is_internal_continuation") if k in p}
    row.update(event=event, cwd="missing" if "cwd" not in p else p["cwd"] == str(PROJECT),
               permission_mode=p.get("permission_mode"),
               process_project=Path.cwd() == PROJECT,
               env_project=os.environ.get("CODEBUDDY_PROJECT_DIR") == str(PROJECT),
               agent_id_present=bool(p.get("agent_id")))
    if event == "UserPromptSubmit":
        row["prompt"] = PROMPTS.index(p["prompt"]) + 1 if p["prompt"] in PROMPTS else None
    if event == "PostCompact":
        row["summary_present"] = bool(p.get("compact_summary"))
    with TRACE.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(row) + "\n")
    if event == "SessionStart" and source in ("resume", "compact"):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event,
                                                 "additionalContext": "WB_CONTROL_" + source}}))


def install(port, control):
    sys.path.insert(0, "/app")
    from constraint_relay.installer import apply

    config = Path.home() / ".codebuddy"
    config.mkdir(parents=True)
    # Official Ollama example's local-only placeholder. No CodeBuddy credential.
    model = dict(id=MODEL, name="Scripted loopback", vendor="Ollama", apiKey="ollama",
                 url=f"http://127.0.0.1:{port}/v1/chat/completions",
                 maxInputTokens=128000, maxOutputTokens=4096, supportsToolCall=True)
    (config / "models.json").write_text(json.dumps({"models": [model], "availableModels": [MODEL]}))
    observer = {"type": "command", "command": "/usr/bin/python3 -IB /smoke.py --observe", "timeout": 3}
    events = ("SessionStart", "UserPromptSubmit", "PreCompact", "PostCompact")
    hooks = {event: [{"hooks": [observer]}] for event in events}
    local = PROJECT / ".codebuddy/settings.local.json"
    local.parent.mkdir(parents=True)
    local.write_text(json.dumps({"hooks": hooks}))
    if not control:
        apply(PROJECT, "workbuddy", STATE, 3600)


class Loopback(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.send_error(404)
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if request.get("model") != MODEL or not request.get("stream"):
            return self.send_error(400)
        messages = request["messages"]
        # Count literal prompts everywhere, including native history, summaries,
        # past hooks and the current turn. Separately attribute fresh hook text.
        all_first_three = [i for i, p in enumerate(PROMPTS[:3], 1)
                           if any(p in str(m.get("content")) for m in messages)]
        parts = [part["text"] for part in messages[-1]["content"] if part["type"] == "text"]
        prompt = next((i for i, p in enumerate(PROMPTS, 1)
                       if any(f"<user_query>{p}</user_query>" in s for s in parts)), None)
        hook = "\n".join(s for s in parts if s.startswith('<system-reminder data-role="hook"'))
        summaries = [str(m["content"]) for m in messages[:-1]
                     if 'data-role="compact-summary"' in str(m["content"])]
        # Automatic compression may immediately run a synthetic continuation.
        # In that case the hook belongs on it, before the next human prompt.
        if prompt:
            kind, text = "prompt", f"{REPLY}_{prompt}"
        elif not summaries and any("summary of the conversation so far" in s for s in parts):
            kind, text = "summary", SUMMARY
        elif summaries and any("based on the summarized context above" in s for s in parts):
            kind, text = "continuation", CONTINUED
        else:
            kind, text = "unexpected", "UNEXPECTED_REQUEST"
        self.server.requests.append({
            "kind": kind, "prompt": prompt, "control": [s for s in ("resume", "compact") if "WB_CONTROL_" + s in hook],
            "all_first_three": all_first_three,
            "relay_headers": hook.count(MARKER),
            "quotes": [i for i, p in enumerate(PROMPTS, 1) if p in hook],
            "after_summary": bool(summaries), "scripted_summary": any(SUMMARY in s for s in summaries),
            "seed_in_history": any(PROMPTS[0] in str(m["content"]) for m in messages[:-1]),
        })
        tokens = 112000 if self.server.auto and prompt == 2 else 500
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for delta, reason in [({"role": "assistant", "content": text}, None), ({}, "stop")]:
            chunk = dict(id="chatcmpl-probe", created=int(time.time()), model=MODEL,
                         object="chat.completion.chunk", choices=[dict(index=0, delta=delta, finish_reason=reason)])
            if reason:
                chunk["usage"] = dict(prompt_tokens=tokens, completion_tokens=5, total_tokens=tokens + 5)
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


def wait_for_auto():
    # In stream mode "result" can precede the background summary. Sending
    # another turn immediately can cancel startup or consume the wrong result.
    end = time.monotonic() + 12
    while time.monotonic() < end:
        if TRACE.exists():
            lines = TRACE.read_text().splitlines(keepends=True)
            events = [json.loads(line) for line in lines if line.endswith("\n")]
            if any(e.get("source") == "compact" for e in events):
                return
        time.sleep(0.05)
    raise TimeoutError("No automatic SessionStart(compact) after the high-usage turn")


def converse(session, prompts, resume, auto):
    args = [*CLI, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
            "--verbose", "--tools", "", "--strict-mcp-config", "--model", MODEL,
            "--resume" if resume else "--session-id", session]
    if auto:
        args += ["--autocompact", "100000"]
    boundaries = 0
    with subprocess.Popen(args, cwd=PROJECT, text=True, encoding="utf8", stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as cli:
        try:
            # Wait for each result. Queueing several inputs at startup can cause
            # multiple resume callbacks before the first request in 2.191.6.
            for prompt in prompts:
                signal.alarm(30)
                message = {"role": "user", "content": [{"type": "text", "text": prompt}]}
                print(json.dumps({"type": "user", "message": message}), file=cli.stdin, flush=True)
                for line in cli.stdout:
                    item = json.loads(line)
                    if item.get("type") == "error":
                        raise RuntimeError("CLI stream returned an error before the turn completed")
                    if item.get("subtype") == "compact_boundary":
                        boundaries += 1
                    if item.get("type") == "result":
                        if auto and item.get("result") == CONTINUED and not item.get("is_error"):
                            continue
                        break
                else:
                    raise RuntimeError("CodeBuddy exited before a result")
                signal.alarm(0)
                if item.get("subtype") != "success" or item.get("is_error") or item.get("session_id") != session:
                    raise RuntimeError("No successful CLI result for the expected session")
                if prompt != "/compact" and item.get("result") != f"{REPLY}_{PROMPTS.index(prompt) + 1}":
                    raise RuntimeError("Missing scripted provider reply")
                if auto and prompt == PROMPTS[2]:
                    wait_for_auto()
            cli.stdin.close()
            if cli.wait(timeout=15):
                raise RuntimeError("CodeBuddy exited with an error")
        finally:
            signal.alarm(0)
            if cli.poll() is None:
                cli.kill()
    return boundaries


def evaluate(session, auto, requests, boundaries, control):
    from constraint_relay.engine import project_key

    count = 6 if auto else 4
    expected = list(range(1, count + 1))
    events = [json.loads(line) for line in TRACE.read_text().splitlines()] if TRACE.exists() else []
    same_session = {e.pop("session_id", None) for e in events} == {session}
    submitted = [e for e in events if e["event"] == "UserPromptSubmit"]
    generations = {e["prompt"]: e.get("generation_id") for e in submitted}
    for event in events:
        event["generation_id_present"] = bool(event.pop("generation_id", None))
    sources, prepared, scope = [], [], False
    file = STATE / "ledger.sqlite3"
    if file.exists():
        with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as db:
            scope = list(db.execute("SELECT project,agent,session FROM sessions")) == [
                (project_key(PROJECT), "workbuddy", session)]
            sources = list(db.execute("SELECT body,event_key FROM sources ORDER BY id"))
            prepared = list(db.execute("SELECT event,seq,bytes FROM deliveries ORDER BY id"))
    captured = [PROMPTS.index(body) + 1 if body in PROMPTS else None for body, _ in sources]
    main = [r for r in requests if r["prompt"]]
    resumed = next((r for r in main if r["prompt"] == 2), {})
    following = next((r for r in requests if r["after_summary"]), {})
    kinds = [r["kind"] for r in requests]
    normal = ["prompt"] * 3
    allowed = [normal + ["summary"] + extra + normal for extra in ([], ["continuation"])] if auto else [
        normal + ["prompt"]]
    trigger = "auto" if auto else "manual"
    starts = [e.get("source") for e in events if e["event"] == "SessionStart"]
    compact_events = [e["event"] for e in events if e.get("trigger") == trigger]
    checks = {
        "one_request_per_prompt": [r["prompt"] for r in main] == expected,
        "request_order": kinds in allowed,
        "prompt_events": same_session and [e["prompt"] for e in submitted] == expected,
        "project_paths": all(e["process_project"] and e["env_project"] for e in events),
        "default_permissions": all(e.get("permission_mode") == "default" for e in events),
        "native_history": bool(resumed.get("seed_in_history")),
        "resume_control": starts[:2] == ["startup", "resume"] and resumed.get("control") == ["resume"],
        "compact_observed": compact_events == ["PreCompact", "PostCompact"] and bool(following)
                            and any(e.get("summary_present") for e in events),
        "distinct_generations": all(generations.values()) and len(set(generations.values())) == count,
        "compact_control": starts == ["startup", "resume", "compact"] and following.get("control") == ["compact"]
                           and (following.get("prompt") == 4 or (auto and following.get("kind") == "continuation")),
        "ordinary_turns_quiet": all(not r["relay_headers"] and not r["control"]
                                    for r in requests if r is not resumed and r is not following),
    }
    if control:
        checks["no_ledger"] = not file.exists()
        checks["no_relay_on_wire"] = all(not r["relay_headers"] and not r["quotes"] for r in requests)
    else:
        checks.update({
            "project_scope": scope,
            "exact_prompt_capture": captured == expected,
            "captured_generation_keys_match": bool(captured) and all(
                generations.get(i) and key.startswith(generations[i] + ":") for i, (_, key) in zip(captured, sources)),
            "resume_prepared": any(event == "resume" and seq == 1 and 0 < n <= 3600 for event, seq, n in prepared),
            "resume_on_wire": resumed.get("relay_headers") == 1 and resumed.get("quotes") == [1],
            "compact_on_wire": following.get("relay_headers") == 1 and following.get("quotes") == [1, 2, 3],
            "compact_prepared": any(event == "compact" and seq == 3 and 0 < n <= 3600 for event, seq, n in prepared),
            "no_extra_handoffs": [e for e, _, _ in prepared] == ["resume", "compact"],
        })
    if auto:
        checks["scripted_summary"] = bool(following.get("scripted_summary")) and not following["seed_in_history"]
    else:
        checks["manual_boundary"] = boundaries == 1
    label = ("control-" if control else "production-") + trigger
    return {"label": label, "version": VERSION, "node": subprocess.check_output([CLI[0], "--version"], text=True).strip(),
            "python": sys.version.split()[0], "mode": trigger, "interfaces": ["lo"], "events": events,
            "compact_boundaries": boundaries, "requests": requests, "captured_prompts": captured,
            "prepared_event_seq_bytes": prepared, "checks": checks,
            "failed": [name for name, passed in checks.items() if not passed]}


def probe(auto, control):
    if [name for _, name in socket.if_nameindex()] != ["lo"] or not WORK.is_mount():
        raise RuntimeError("Expected private loopback and ephemeral work mount")

    def turn_timeout(*_):
        raise TimeoutError("No CLI result within 30 seconds")

    signal.signal(signal.SIGALRM, turn_timeout)
    (WORK / "hosts").write_text("127.0.0.1 localhost\n")
    (WORK / "passwd").write_text(f"tester:x:{os.getuid()}:{os.getgid()}:tester:/work/home:/bin/bash\n")
    os.environ.update(USER="tester", SHELL="/bin/bash", NO_COLOR="1", DO_NOT_TRACK="1",
                      DISABLE_TELEMETRY="1", DISABLE_AUTOUPDATER="1", CODEBUDDY_MAX_RETRIES="0",
                      CODEBUDDY_DISABLE_AUTO_MEMORY="1", CODEBUDDY_DISABLE_PARENT_MEMORY="1",
                      CODEBUDDY_DISABLE_NONESSENTIAL_TRAFFIC="1", CONSTRAINT_RELAY_HOME=str(STATE),
                      CODEBUDDY_CONFIG_DIR=str(Path.home() / ".codebuddy"))
    with ThreadingHTTPServer(("127.0.0.1", 0), Loopback) as server:
        server.requests, server.auto = [], auto
        install(server.server_port, control)
        version = subprocess.check_output([*CLI, "--version"], cwd=PROJECT, text=True, timeout=20).strip()
        if version != VERSION:
            raise RuntimeError("Expected CodeBuddy Code " + VERSION)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        session = str(uuid.uuid4())
        try:
            boundaries = converse(session, PROMPTS[:1], False, auto)
            turns = PROMPTS[1:] if auto else [PROMPTS[1], PROMPTS[2], "/compact", PROMPTS[3]]
            boundaries += converse(session, turns, True, auto)
        finally:
            server.shutdown()
    report = evaluate(session, auto, server.requests, boundaries, control)
    print(json.dumps(report, indent=2))
    return 3 if report["failed"] else 0


if __name__ == "__main__":
    inside = Path(__file__) == Path("/smoke.py")
    if inside and sys.argv[1:] == ["--observe"]:
        observe()
    else:
        parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        parser.add_argument("--auto", action="store_true", help="trigger automatic compaction with mock usage")
        parser.add_argument("--control", action="store_true", help="observer only, without Relay")
        options = parser.parse_args()
        try:
            raise SystemExit((probe if inside else launch)(options.auto, options.control))
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, sqlite3.Error) as exc:
            print(f"WorkBuddy smoke setup or protocol error: {exc}", file=sys.stderr)
            raise SystemExit(2)
