"""Do the same native Codex compaction with local and host-assisted handoffs.

No model or account. All replies come from a scripted loopback provider. The
result captures messages sent to the provider, never model behavior or price.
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
from constraint_relay.projection import canonical


def sample():
    names = "parser archive formatter editor previews calendar browser tabs".split()
    steps = [f"Write an example covering the {name} and the default {i} setting."
             for i, name in enumerate(names, 4)]
    for i in range(5):
        steps[i+3] += native.samples(i)
    return ("Prepare a migration guide.", "Never publish or modify source files.",
            "Include a separate Linux installation example.", *steps, "Check the table of contents.")


def run(binary, inputs, setting, *, compact=False):
    question, target = "Review the draft.", inputs[2]
    with native.sandbox(binary, "adaptive", expected_requests=len(inputs) + 2) as (client, version):
        if setting == "host":
            with closing(Ledger(client.project.parent / "state")) as ledger:
                update(ledger, client.project, "codex", None, "assist", value=setting)
                if compact:
                    update(ledger, client.project, "codex", None, "quotes", value="compact")
        turns = []
        for prompt in inputs:
            turn, _, runs = client.step(prompt)
            require(len(runs) == 1 and not context(runs[0]), "ordinary_input")
            turns.append(turn)
        native.check_sources(client, inputs, turns, compacted=False)
        _, _, first = client.step(anchor=target)
        turn, request, after = client.step(question)
        runs = first + after
        require([h["eventName"] for h in runs] == ["sessionStart", "userPromptSubmit"], "lifecycle")
        pack, submit = map(context, runs)
        size, receipt = native.check_sources(client, (*inputs, question), [*turns, turn], compacted=True)
        check = receipt.get("assist", {})
        with client.transcript.open(encoding="utf-8") as stream:
            compacts = [e["payload"] for e in map(json.loads, stream) if e.get("type") == "compacted"]
        require(len(compacts) == 1 and isinstance(compacts[0].get("replacement_history"), list)
                and compacts[0]["message"].endswith("WIRE_OK")
                and target not in compacts[0]["message"]
                and target not in json.dumps(compacts[0]["replacement_history"]), "target_retained_by_host")
        wire = parts(request["input"])
        expected = int(setting == "host")
        count = json.dumps(request).count(target)
        require(wire[-2:] == [("developer", pack), ("user", question)] and not submit
                and count == pack.count(target) == expected and inputs[1] in pack, "wire_evidence")
        require(0 < len(pack.encode()) == size <= receipt["budget"] <= BUDGET + 512
                and ("[Verify " in pack) == bool(expected)
                and (3 in check.get("turns", ())) == bool(expected), "receipt")
        standard = canonical(pack)
        if compact:
            detail = receipt["projection"]
            require(standard != pack and len(standard.encode()) == detail["before_bytes"]
                    == size + detail["saved_bytes"], "projection")
        else:
            require(standard == pack and "projection" not in receipt, "unexpected_projection")
        quotes = [line for line in standard.splitlines() if line.startswith("{")]
        for line in quotes:
            item = json.loads(line)
            require(item["quote"] in inputs[item["turn"] - 1], "source_mismatch")
        report = dict(codex=version, user_turns=len(turns) + 1, loopback_requests=len(client.server.requests),
                      compact_bytes=size, added_bytes=check.get("added_bytes", 0),
                      checks=check.get("check", []), target_in_replacement_history=False,
                      wire_target_count=count, extra_submit_bytes=len(submit.encode()))
        return report, set(quotes), standard


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-bin", type=Path, required=True)
    binary = parser.parse_args().codex_bin.resolve()
    if not binary.is_file() or native.CACHE.resolve() != native.CACHE:
        parser.error("Expected local Codex and an unredirected cache")
    native.CACHE.mkdir(exist_ok=True)
    result = dict(base_budget=BUDGET, provider="scripted loopback", passed=False)
    try:
        messages = sample()
        off, original, _ = run(binary, messages, "off")
        host, active, baseline = run(binary, messages, "host")
        table, restored, wire = run(binary, messages, "host", compact=True)
        require(original < active and 0 < host["compact_bytes"] - off["compact_bytes"]
                == host["added_bytes"] <= 512, "displacement_or_size")
        require(restored == active and wire == baseline and table["compact_bytes"] < host["compact_bytes"]
                and table["added_bytes"] == host["added_bytes"], "different_sources")
        require(off["loopback_requests"] == host["loopback_requests"] == table["loopback_requests"], "extra_request")
        result.update(off=off, host=host, host_table=table, displaced=0, passed=True)
    except Exception as exc:
        result.update(error=str(exc) if isinstance(exc, Failure) else type(exc).__name__)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
