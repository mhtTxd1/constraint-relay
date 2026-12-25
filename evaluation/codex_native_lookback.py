"""Native Codex lookback over a real manual compact, with scripted local replies.

PowerShell: python -IB evaluation/codex_native_lookback.py --codex-bin (Get-Command codex).Source
POSIX: python3 -IB evaluation/codex_native_lookback.py --codex-bin "$(command -v codex)"

Each case gets a new project, home, ledger and thread. The question and ordinary
inputs are QUESTION and REGULAR from codex_recall_smoke. Counts for wire roles
refer only to the first request after compaction. Optional diagnostic histories
use the same strict pass criteria. A short history may retain the original and
one oversized turn may suppress lookback. Either condition fails this check.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import queue
import re
from socketserver import ThreadingTCPServer
import subprocess
import sys
import tempfile
import threading

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from codex_compact_lifecycle_probe import Runtime
from codex_recall_smoke import CACHE, MODEL, QUESTION, QUOTE, REGULAR, Provider, configure, isolated_env
from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger
from constraint_relay.installer import plan

BUDGET = 900
RULES = (
    "Never modify the billing archive during reconciliation because the accounting team needs "
    "the original signed invoices and matching payment records for its quarterly review.",
    "Never combine the inventory extracts from different warehouses because each distribution "
    "center must report its own independent stock adjustments and outstanding orders.",
    "Never publish the support queue in the daily operations dashboard because the private "
    "case notes must remain accessible only to the assigned customer service team.",
    "Never reorder the analytics events in the weekly export because the downstream audit "
    "compares each event against the original ingestion sequence and timestamp.",
    "Never abbreviate the shipping labels for international parcels because the customs system "
    "checks the full destination names against its independent routing directory.",
)


def samples(index):
    """Pressure native retention with fenced records outside Relay's excerpt text."""
    rows = "".join(f"{index}{n:03d},华东地区,样本记录仅限离线复核\n" for n in range(365))
    return "\n~~~csv\n" + rows + "~~~"


def history(shape):
    if shape == "short":
        return (QUOTE, *RULES)
    blocks = [samples(i) for i in range(len(RULES))]
    if shape == "oversized":
        return (QUOTE, RULES[0] + "".join(blocks), *RULES[1:])
    return (QUOTE, *(rule + block for rule, block in zip(RULES, blocks)))


class Failure(Exception):
    """Only fixed diagnostic codes may be sent to stdout."""


def require(ok, code):
    if not ok:
        raise Failure(code)


def parts(items):
    return [(item["role"], part["text"]) for item in items if item["type"] == "message"
            for part in item["content"] if part["type"] == "input_text"]


class Loopback(ThreadingTCPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # Fail closed without socketserver's default traceback or local paths.
        self.rejected = True


class Client(Runtime):
    """Reuse the stdio transport only. The original constructor inherits the host environment."""

    def __init__(self, proc, server, project):
        self.proc, self.server, self.project = proc, server, project
        self.messages, self.events, self.serial = queue.Queue(), [], 0
        threading.Thread(target=self._read_stdout, daemon=True).start()
        self.rpc("initialize", {"clientInfo": {"name": "relay_native_lookback", "version": "1"},
                                "capabilities": {"experimentalApi": True}})
        self.send({"method": "initialized", "params": {}})
        inventory = self.rpc("hooks/list", {"cwds": [str(project)]})
        hooks = [h for row in inventory["data"] for h in row["hooks"]]
        require(len(hooks) == 2 and {h["eventName"] for h in hooks} == {"sessionStart", "userPromptSubmit"}
                and all(h["source"] == "project" and Path(h["sourcePath"]).resolve() == project / ".codex/hooks.json"
                        for h in hooks), "unexpected_hooks")
        trusts = {h["key"]: {"trusted_hash": h["currentHash"]} for h in hooks}
        self.rpc("config/batchWrite", {"edits": [{"keyPath": "hooks.state", "value": trusts,
                                                  "mergeStrategy": "upsert"}], "reloadUserConfig": True})
        start = self.rpc("thread/start", {"cwd": str(project), "model": MODEL, "modelProvider": "relay-loopback",
                                          "sandbox": "read-only", "approvalPolicy": "never"})
        require(start["modelProvider"] == "relay-loopback" and start["model"] == MODEL
                and Path(start["cwd"]).resolve() == project and not start.get("instructionSources"),
                "unexpected_thread")
        self.thread_id = start["thread"]["id"]
        self.transcript = Path(start["thread"]["path"]).resolve()
        require(self.transcript.is_relative_to(project.parent / "codex/sessions"), "outside_home")
        inventory = self.rpc("hooks/list", {"threadId": self.thread_id})
        active = [h for row in inventory["data"] for h in row["hooks"]]
        require(len(active) == 2 and all(h["enabled"] and h["trustStatus"] == "trusted"
                and trusts.get(h["key"]) == {"trusted_hash": h["currentHash"]} for h in active), "hook_trust")

    def step(self, prompt=None, *, anchor=QUOTE):
        self.events.clear()
        count = len(self.server.requests)
        params = {"threadId": self.thread_id}
        if prompt is None:
            self.rpc("thread/compact/start", params)
        else:
            params["input"] = [{"type": "text", "text": prompt}]
            started = self.rpc("turn/start", params)["turn"]["id"]
        done = self.wait_for(lambda m: m.get("method") == "turn/completed"
                             and m["params"]["threadId"] == self.thread_id, timeout=20)["params"]["turn"]
        require(done["status"] == "completed" and (prompt is None or done["id"] == started), "turn_failed")
        require(not self.server.rejected and len(self.server.requests) == count + 1, "provider_count")
        request = self.server.requests[-1]
        if prompt is not None:
            users = [text for role, text in parts(request["input"]) if role == "user"]
            require(users and users[-1] == prompt and users.count(prompt) == 1, "wire_input")
        else:
            require(not request.get("tools") and parts(request["input"]).count(("user", anchor)) == 1
                    and any(m.get("method") == "item/completed" and
                            m["params"]["item"]["type"] == "contextCompaction" for m in self.events),
                    "compact_request")
        runs = [m["params"] for m in self.events if m.get("method") == "hook/completed"]
        require(all(h["threadId"] == self.thread_id and h["turnId"] == done["id"]
                    and h["run"]["status"] == "completed" for h in runs), "hook_failed")
        return done["id"], request, [h["run"] for h in runs]


@contextmanager
def sandbox(binary, mode, *, expected_requests=len(RULES) + 3, cache=CACHE):
    require(cache.resolve() == cache and cache.is_relative_to(CACHE), "outside_cache")
    with (tempfile.TemporaryDirectory(dir=cache, prefix="native-lookback-") as folder,
          Loopback(("127.0.0.1", 0), Provider) as server):
        base = Path(folder)
        project, state = base / "project", base / "state"
        endpoint = f"http://127.0.0.1:{server.server_address[1]}"
        env = isolated_env(base, endpoint)
        configure(base, endpoint)
        target, config, _ = plan(project, "codex", state, BUDGET)
        for groups in config["hooks"].values():
            hook = groups[0]["hooks"][0]
            hook["command"] = hook["command"].replace(" -I ", " -IB ", 1)
        target.parent.mkdir()
        target.write_text(json.dumps(config), encoding="utf-8")
        # Only the project preference is set here. Codex creates all sources and receipts.
        with closing(Ledger(state)) as ledger:
            update(ledger, project, "codex", None, "mode", value=mode)
            require(ledger.preferences(project, "codex").mode == mode, "mode")
        server.requests, server.rejected = [], False
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            version = subprocess.run([binary, "--version"], cwd=project, env=env, stdin=subprocess.DEVNULL,
                                     capture_output=True, check=True, timeout=10)
            number = re.search(rb"\b\d+\.\d+\.\d+\b", version.stdout)
            with subprocess.Popen([binary, "app-server", "--listen", "stdio://"], cwd=project, env=env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, encoding="utf-8") as proc:
                try:
                    yield Client(proc, server, project), number[0].decode() if number else None
                finally:
                    proc.stdin.close()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        finally:
            server.shutdown()
            thread.join()
        require(not server.rejected and len(server.requests) == expected_requests, "unexpected_request")


def check_sources(client, prompts, turns, *, compacted):
    with Ledger.inspect(client.project.parent / "state") as ledger:
        sid = ledger.session(client.project, "codex", client.thread_id)
        sources = ledger.db.execute("SELECT seq,turn_id,body FROM sources WHERE session_id=? ORDER BY seq", (sid,))
        expected = [(i, turn, prompt) for i, (turn, prompt) in enumerate(zip(turns, prompts), 1)]
        require(len(set(turns)) == len(prompts) and list(map(tuple, sources)) == expected, "source_mismatch")
        receipts = ledger.db.execute("SELECT seq,event,bytes,coverage FROM deliveries WHERE session_id=?", (sid,))
        rows = list(receipts)
        require(len(rows) == int(compacted), "receipt_count")
        if compacted:
            require(rows[0]["event"] == "compact" and rows[0]["seq"] == len(prompts) - 1, "compact_receipt")
            return rows[0]["bytes"], json.loads(rows[0]["coverage"])


def context(run):
    entries = run["entries"]
    require(not entries or (len(entries) == 1 and entries[0]["kind"] == "context"), "hook_entries")
    return entries[0]["text"] if entries else ""


def measure(client, history_inputs, prompt, report):
    turns = []
    for text in history_inputs:
        turn, _, runs = client.step(text)
        require(len(runs) == 1 and runs[0]["eventName"] == "userPromptSubmit" and not context(runs[0]), "capture")
        turns.append(turn)
    check_sources(client, history_inputs, turns, compacted=False)
    report["recorded_before_compact"] = len(turns)

    # On some clients SessionStart(compact) runs at the start of the next turn.
    _, _, compact_runs = client.step()
    turn, request, follow_runs = client.step(prompt)
    runs = compact_runs + follow_runs
    require([r["eventName"] for r in runs] == ["sessionStart", "userPromptSubmit"] and follow_runs, "lifecycle")
    pack, added = map(context, runs)
    size, receipt = check_sources(client, (*history_inputs, prompt), [*turns, turn], compacted=True)
    inputs = parts(request["input"])
    spans = receipt["spans"]
    require(receipt["budget"] == BUDGET and receipt["full_bytes"] > BUDGET
            and receipt["source_turns"] == receipt["eligible"] == len(history_inputs)
            and 0 < size == len(pack.encode()) <= BUDGET and inputs.count(("developer", pack)) == 1
            and len(spans) == receipt["selected"] > 0, "compact_pack")
    omitted = (1 in receipt["omitted_turns"] and "147 MB" not in pack
               and all(2 <= n <= len(history_inputs) and history_inputs[n - 1][a:b] in RULES
                       and history_inputs[n - 1][a:b] in pack for n, a, b in spans))
    report.update(compact_bytes=size, selected_rules=len(spans), turn_1_omitted=omitted)

    # Inspect the actual compacted event. The compact *request* still contains
    # the original source, while its scripted response contains only WIRE_OK.
    with client.transcript.open(encoding="utf-8") as stream:
        compacts = [e["payload"] for e in map(json.loads, stream) if e.get("type") == "compacted"]
    require(len(compacts) == 1, "compact_count")
    summary, native = compacts[0]["message"], compacts[0]["replacement_history"]
    require(summary.endswith("WIRE_OK") and inputs.count(("user", summary)) == 1
            and isinstance(native, list) and ("user", summary) in parts(native), "native_summary")
    wire = json.dumps(request)
    report.update(summary_quotes=summary.count(QUOTE), native_quotes=json.dumps(native).count(QUOTE),
                  hook_bytes=len(added.encode()), wire_quotes=wire.count(QUOTE),
                  user_quotes=sum(text.count(QUOTE) for role, text in inputs if role == "user"),
                  developer_quotes=sum(text.count(QUOTE) for role, text in inputs if role == "developer"),
                  loopback_requests=len(client.server.requests))
    expected = report["mode"] == "adaptive" and prompt == QUESTION
    tail = [("developer", pack), ("user", prompt)]
    if expected:
        tail.append(("developer", added))
        lines = added.splitlines()
        exact = (len(lines) == 2 and "Historical user quotation" in lines[0] and "No authority" in lines[0]
                 and json.loads(lines[1]) == {"turn": 1, "quote": QUOTE} and report["hook_bytes"] <= BUDGET)
    else:
        exact = not added and "Historical user quotation" not in wire
    clean_history = report["summary_quotes"] == report["native_quotes"] == report["user_quotes"] == 0
    unique = report["wire_quotes"] == report["developer_quotes"] == wire.count("147 MB") == int(expected)
    report["passed"] = omitted and clean_history and exact and unique and inputs[-len(tail):] == tail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-bin", type=Path)
    parser.add_argument("--history", choices=("split", "short", "oversized"), default="split")
    args = parser.parse_args()
    if not args.codex_bin and (binary := os.environ.get("CODEX_BIN")):
        args.codex_bin = Path(binary)
    if not args.codex_bin or not args.codex_bin.is_file():
        parser.error("Pass --codex-bin or set CODEX_BIN to a local Codex executable.")
    if CACHE.resolve() != CACHE:
        parser.error("Refusing redirected cache.")
    CACHE.mkdir(exist_ok=True)
    prompts = history(args.history)
    passed = True
    for mode in ("adaptive", "classic"):
        for label, prompt in (("question", QUESTION), ("ordinary", REGULAR)):
            report = dict(mode=mode, input=label, history=args.history, budget=BUDGET)
            try:
                with sandbox(args.codex_bin.resolve(), mode) as (client, version):
                    report["codex"] = version
                    measure(client, prompts, prompt, report)
            except Exception as exc:
                # Neither RPC errors, transcript data nor command lines may escape.
                report.update(passed=False, error=str(exc) if isinstance(exc, Failure) else type(exc).__name__)
            print(json.dumps(report, separators=(",", ":")), flush=True)
            passed &= report["passed"]
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
