"""Test a compound follow-up through Codex, including a rephrased repeat question.

All prompts are fictional. See codex_native_lookback for the isolated, local
provider. This checks delivery, not the correctness of the model's answers.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_native_lookback as native
from codex_native_lookback import BUDGET, Failure, Ledger, context, parts, require
from constraint_relay.adaptive import update

TARGETS = ("The quiet zone label is amber.", "The guest zone label is violet.")
QUESTION = "What was the quiet zone label and which guest zone label should appear?"


def run(binary, mode):
    history = (*TARGETS, *native.history("split")[1:])
    enabled = mode == "host"
    with native.sandbox(binary, "adaptive", expected_requests=len(history) + 3) as (client, version):
        home = client.project.parent / "state"
        if enabled:
            with closing(Ledger(home)) as db:
                update(db, client.project, "codex", None, "assist", value="host")
        turns = []
        for text in history:
            turn, _, runs = client.step(text)
            require(len(runs) == 1 and not context(runs[0]), "capture")
            turns.append(turn)
        native.check_sources(client, history, turns, compacted=False)
        _, _, start = client.step(anchor=TARGETS[0])
        turn, request, follow = client.step(QUESTION)
        require([r["eventName"] for r in start + follow] == ["sessionStart", "userPromptSubmit"], "lifecycle")
        pack, supplement = map(context, start + follow)
        size, coverage = native.check_sources(client, (*history, QUESTION), [*turns, turn], compacted=True)
        require({1, 2}.issubset(coverage["omitted_turns"]) and size == len(pack.encode()), "not_omitted")
        with client.transcript.open(encoding="utf-8") as stream:
            compacts = [e["payload"] for e in map(json.loads, stream) if e.get("type") == "compacted"]
        require(len(compacts) == 1 and isinstance(compacts[0].get("replacement_history"), list)
                and all(t not in json.dumps(compacts[0]["replacement_history"]) for t in TARGETS), "native")
        messages = parts(request["input"])
        require(messages.count(("developer", pack)) == 1 and messages.count(("user", QUESTION)) == 1,
                "request")
        require(bool(supplement) == enabled and
                (not enabled or messages.count(("developer", supplement)) == 1), "supplement")
        counts = [json.dumps(request).count(t) for t in TARGETS]
        require(counts == [int(enabled)] * 2, "wire")
        if enabled:
            require([json.loads(line) for line in supplement.splitlines()[1:]]
                    == [dict(turn=n, quote=t) for n, t in enumerate(TARGETS, 1)], "citation")
        _, _, repeat = client.step("Again, " + QUESTION)
        require(len(repeat) == 1 and not context(repeat[0]), "duplicate_hook")
        with Ledger.inspect(home) as db:
            claims = list(db.db.execute("SELECT bytes,turns FROM assist_reads"))
            require(len(claims) == int(enabled) and (not enabled or
                    (claims[0][0] == len(supplement.encode()) and json.loads(claims[0][1]) == [1, 2])), "claim")
        added = coverage.get("assist", {}).get("added_bytes", 0)
        require(added + len(supplement.encode()) <= 512, "budget")
        return dict(codex=version, compact_bytes=size, compact_extra=added,
                    user_turns=len(history)+2, loopback_requests=len(client.server.requests),
                    followup_bytes=len(supplement.encode()), wire_target_counts=counts,
                    repeat_hook_bytes=0, native_copies=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-bin", required=True, type=Path)
    binary = parser.parse_args().codex_bin.resolve()
    if not binary.is_file() or native.CACHE.resolve() != native.CACHE:
        parser.error("A local Codex executable and unredirected cache are required")
    native.CACHE.mkdir(exist_ok=True)
    report = dict(base_budget=BUDGET, provider="scripted loopback", passed=False)
    try:
        for mode in ("off", "host"):
            report[mode] = run(binary, mode)
        require(report["off"]["loopback_requests"] == report["host"]["loopback_requests"], "extra_requests")
        report["passed"] = True
    except Exception as exc:
        report["error"] = str(exc) if isinstance(exc, Failure) else type(exc).__name__
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
