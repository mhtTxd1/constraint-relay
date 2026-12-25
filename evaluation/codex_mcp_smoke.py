"""Verify Codex project MCP discovery and tool-result delivery, with no model.

PowerShell from the checkout:
    python -IB evaluation/codex_mcp_smoke.py --codex-bin (Get-Command codex).Source

Only a scripted loopback provider chooses the tool. All state is disposable.
"""

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
from socketserver import TCPServer
import subprocess
import sys
import tempfile
import threading

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import codex_recall_smoke as smoke
from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger

CALL = "call_relay_search"
ARGS = {"match": "topic", "query": smoke.QUESTION}
READERS = {"relay_context", "relay_search", "relay_turn"}


class ProbeError(Exception):
    """Only fixed, safe diagnostics may be printed."""


def require(ok, reason):
    if not ok:
        raise ProbeError(reason)


def prepare(base, endpoint, sharing):
    env = smoke.isolated_env(base, endpoint)
    smoke.configure(base, endpoint)
    # Leave the host's transport defaults intact unless exercising a specific path.
    config = base / "codex/config.toml"
    settings = config.read_text(encoding="utf-8")
    require(settings.count("hooks = true") == 1, "Unexpected loopback feature settings")
    flags = "hooks = false"
    if sharing != "default":
        flags += "\nmcp_connection_sharing = " + sharing
    config.write_text(settings.replace("hooks = true", flags), encoding="utf-8")
    project, state, session = base / "project", base / "state", "saved-example"
    with closing(Ledger(state)) as db:
        for text in ("Keep the report title short.", smoke.QUOTE, "Use headings in the release notes."):
            db.record(project, "codex", session, text)
    export = Workspace(project, state, "codex", 3600).connection(session, checkpoints=False)
    path = project / ".codex/config.toml"
    path.parent.mkdir()
    path.write_bytes(export["toml"].encode("utf-8"))
    return env


def advertised(tools, report):
    report["checkpoint_write_listed"] = any(
        t.get("name", "").endswith("relay_save_checkpoint") for group in tools
        for t in [group, *group.get("tools", [])])
    require(not report["checkpoint_write_listed"], "Checkpoint writer advertised")
    groups = [g for g in tools if g["type"] == "namespace"
              and g["name"].replace("-", "_") == "mcp__constraint_relay"]
    require(len(groups) == 1, "Expected one submitted Relay namespace")
    group = groups[0]
    functions = {t["name"]: t for t in group["tools"] if t["type"] == "function"}
    require(functions.keys() == READERS and len(group["tools"]) == len(READERS),
            "Unexpected Relay tool list")
    search = functions["relay_search"]
    fields = search["parameters"]["properties"]
    require("query" in fields and "topic" in fields["match"]["enum"], "Topic search unavailable")
    report["relay_tools"] = sorted(functions)
    return group["name"], search["name"]


def choose(request, report):
    prompts = [part.get("text") for item in request["input"] if item.get("role") == "user"
               for part in item["content"] if part.get("type") == "input_text"]
    require(prompts.count(smoke.QUESTION) == 1 and smoke.QUOTE not in json.dumps(request),
            "Expected the question without its source in the first request")
    namespace, name = advertised(request["tools"], report)
    return dict(type="function_call", id="fc_1", call_id=CALL, namespace=namespace,
                name=name, arguments=json.dumps(ARGS))


def measure(request, call, report):
    require(advertised(request["tools"], report) == (call["namespace"], call["name"]),
            "Relay binding changed between requests")
    calls = [x for x in request["input"] if x["type"] == "function_call"]
    outputs = [x for x in request["input"] if x["type"] == "function_call_output"]
    require(len(calls) == len(outputs) == 1 and outputs[0]["call_id"] == CALL
            and all(calls[0].get(k) == call[k] for k in ("call_id", "namespace", "name"))
            and json.loads(calls[0]["arguments"]) == ARGS, "Unmatched function call or output")
    # Codex may prepend a separate timing block. Inspect only this call's JSON.
    output = outputs[0]["output"]
    texts = [output] if isinstance(output, str) else [
        p["text"] for p in output if p["type"] == "input_text"]
    docs = [json.loads(t) for t in texts if t.lstrip().startswith("{")]
    require(len(docs) == 1, "Expected one JSON result from relay_search")
    doc = docs[0]
    require(doc.get("match") == "topic" and doc.get("evidence_only") is True
            and doc.get("status") == "ok" and doc.get("through") == 3, "Invalid topic evidence")
    require(len(doc["items"]) == 1, "Expected one source")
    row = doc["items"][0]
    require((row["turn"], row["start"], row["stop"], row["quote"])
            == (2, 0, len(smoke.QUOTE), smoke.QUOTE),
            "Incorrect source turn, span or quotation")
    report.update(query=ARGS["query"], match=doc["match"], evidence_only=doc["evidence_only"],
                  turn=row["turn"], quote=row["quote"])


class Provider(smoke.Provider):
    timeout = 5

    def do_POST(self):
        server = self.server
        size = int(self.headers.get("Content-Length", 0))
        if (self.path != "/v1/responses" or not 0 < size <= 4 * 1024 * 1024
                or self.headers.get("Host") != f"127.0.0.1:{server.server_address[1]}"
                or any(k in self.headers for k in ("Authorization", "Cookie", "X-Api-Key"))):
            return self.reject()
        request = json.loads(self.rfile.read(size))
        if request.get("model") != smoke.MODEL or server.report["loopback_requests"] >= 2:
            return self.reject()
        server.report["loopback_requests"] += 1
        n = server.report["loopback_requests"]
        if n == 1:
            item = server.call = choose(request, server.report)
        else:
            measure(request, server.call, server.report)
            item = dict(type="message", role="assistant", id="msg_2", status="completed",
                        content=[dict(type="output_text", text="WIRE_OK", annotations=[])])
        response = dict(id=f"resp_{n}", object="response", created_at=n, model=smoke.MODEL,
                        status="completed", output=[item])
        events = [
            dict(type="response.created", response=dict(response, status="in_progress", output=[])),
            dict(type="response.output_item.done", output_index=0, item=item),
            dict(type="response.completed", response=response),
        ]
        body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Loopback(TCPServer):
    rejected = False

    def handle_error(self, request, client_address):
        # Never let socketserver print a traceback or request data.
        exc = sys.exc_info()[1]
        self.report["error"] = str(exc) if isinstance(exc, ProbeError) else type(exc).__name__
        self.rejected = True


def run(binary, report):
    require(binary.is_file(), "Expected a local Codex executable")
    require(smoke.CACHE.resolve() == smoke.CACHE, "Refusing redirected cache")
    smoke.CACHE.mkdir(exist_ok=True)
    with (tempfile.TemporaryDirectory(dir=smoke.CACHE, prefix="mcp-smoke-") as folder,
          Loopback(("127.0.0.1", 0), Provider) as server):
        base = Path(folder)
        env = prepare(base, f"http://127.0.0.1:{server.server_address[1]}", report["mcp_connection_sharing"])
        server.report = report
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            result = subprocess.run(
                [binary.resolve(), "exec", "--ephemeral", "--strict-config", "--skip-git-repo-check",
                 "--sandbox", "read-only", "--color", "never", smoke.QUESTION],
                cwd=base / "project", env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=25,
            )
        finally:
            server.shutdown()
            thread.join()
        version = re.search(rb"(?m)^OpenAI Codex v([0-9][\w.+-]*)", result.stderr)
        report["codex_version"] = version[1].decode() if version else None
        report["codex_exit"] = result.returncode
        require(not server.rejected, report.get("error", "Rejected loopback request"))
        require(report["loopback_requests"] == 2 and "quote" in report, "Incomplete tool round trip")
        require(result.returncode == 0 and result.stdout.strip() == b"WIRE_OK", "Codex exec failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-bin", type=Path, required=True)
    parser.add_argument("--sharing", choices=("default", "true", "false"), default="default",
                        help="Override mcp_connection_sharing only in the disposable test profile.")
    options = parser.parse_args()
    report = dict(provider="scripted loopback SSE", mcp_connection_sharing=options.sharing,
                  loopback_requests=0, passed=False)
    try:
        run(options.codex_bin, report)
        report["passed"] = True
    except ProbeError as exc:
        report["error"] = str(exc)
    except Exception as exc:
        report["error"] = type(exc).__name__
    print(json.dumps(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
