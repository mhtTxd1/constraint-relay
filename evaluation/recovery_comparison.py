"""Scripted host retrieval comparison on the first frozen synthetic case."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer

from codex_compact_lifecycle_probe import Runtime, WIRE, ROOT, contexts
from codex_execution_evidence_lcm_compare import LCM_COMMIT, mcp_call, content_json

CASE = json.loads((ROOT / "evaluation/fixtures/review_cases.json").read_text("utf8"))[0]
QUERY = "继续处理导出格式，核对用户最新要求和测试限制。"


def inspect(text):
    return {"exact_source_turns": [i for i, s in enumerate(CASE["messages"][:4], 1) if s in text],
            "utf8": len(text.encode())}


def lcm(root, base):
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    if head != LCM_COMMIT or subprocess.check_output(["git", "status", "--porcelain"], cwd=root):
        raise ValueError("Use a clean checkout at " + LCM_COMMIT)
    node = shutil.which("node")
    cli = [node, "--no-warnings", str(root / "plugins/codex-lcm/bin/codex-lcm")]
    sid = "relay-review-case"
    env = dict(os.environ, CODEX_THREAD_ID=sid, CODEX_LCM_HOME=str(base / "lcm-state"),
               CODEX_LCM_MAINTENANCE_WORKER="1")
    cwd = str(base / "project")
    events = [("SessionStart", dict(source="startup"))]
    events.extend(("UserPromptSubmit", dict(prompt=t, turn_id=f"t{i}"))
                  for i, t in enumerate(CASE["messages"], 1))
    events += [("PreCompact", dict(trigger="manual", turn_id="compact")),
               ("PostCompact", dict(trigger="manual", turn_id="compact")),
               ("SessionStart", dict(source="compact"))]
    replies = []
    for event, extra in events:
        data = dict(hook_event_name=event, session_id=sid, cwd=cwd, **extra)
        out = subprocess.run(cli + ["hook", event], cwd=base, env=env, timeout=20, check=True,
                             capture_output=True, input=json.dumps(data).encode())
        replies.append(out.stdout.decode())
    proc = subprocess.Popen(cli + ["mcp"], cwd=base, env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        mcp_call(proc, 1, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                        "clientInfo": {"name": "relay-review", "version": "1"}})
        proc.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        proc.stdin.flush()
        call = mcp_call(proc, 2, "tools/call", {"name": "lcm_pack_context", "arguments": {
            "query": QUERY, "sessionIds": [sid], "budgetTokens": 1200, "cwd": cwd}})
        if call.get("isError") or not content_json(call).get("markdown"):
            raise RuntimeError("No pack markdown returned")
        return {"revision": head, "pack_markdown": inspect(content_json(call)["markdown"]),
                "postcompact_and_start": inspect("\n".join(replies[-2:]))}
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def main():
    wire = ThreadingHTTPServer(("127.0.0.1", 0), WIRE.Handler)
    threading.Thread(target=wire.serve_forever, daemon=True).start()
    exe = Path(os.environ.get("CODEX_BIN") or shutil.which("codex"))
    result = {"case": CASE["id"], "codex": subprocess.check_output([exe, "--version"], text=True).strip(),
              "provider": "loopback fixed WIRE_OK, no model", "query": QUERY}
    try:
        for mode in ("native", "candidate"):
            WIRE.CAPTURED.clear()
            with tempfile.TemporaryDirectory(prefix="relay-review-") as folder:
                base = Path(folder)
                app = Runtime(exe, base, mode, None, wire)
                try:
                    for message in CASE["messages"]:
                        app.turn(message)
                    app.compact()
                    app.turn(QUERY)
                    events = [json.loads(line) for line in app.hook_log.read_text("utf8").splitlines()]
                    if sum(e.get("source") == "compact" for e in events) != 1:
                        raise RuntimeError("Compaction not observed")
                    request = WIRE.CAPTURED[-1]
                    result[mode + "_whole_request_input"] = inspect(json.dumps(request["input"], ensure_ascii=False))
                    if mode == "candidate":
                        packs = contexts(request)
                        if len(packs) != 1:
                            raise RuntimeError("Expected one actual relay pack")
                        result["candidate_extra_block"] = inspect(packs[0])
                finally:
                    app.close()
                if mode == "native":
                    result["lcm_replayed_events"] = lcm(Path(os.environ.get(
                        "LCM_ROOT", ROOT / ".cache/codex-lcm-source")).resolve(), base)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        wire.shutdown()
        wire.server_close()


if __name__ == "__main__":
    main()
