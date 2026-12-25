"""Paired, offline Codex test of reassertion delivery after two manual compactions.

PowerShell: python -IB evaluation/codex_repeat_smoke.py --codex-bin (Get-Command codex).Source --history split

Both modes receive the same synthetic inputs. The local provider always returns
WIRE_OK. The default short case allows native retention. Split requires the
second developer pack to be the only copy of the wording in the next request.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_native_lookback as native
from codex_native_lookback import BUDGET, Failure, Ledger, context, parts, require
from constraint_relay import __version__

TARGET = "表头是浅灰色。"
REPEAT = "我说过，" + TARGET
PLAIN = "Review the draft."
MODULES = "gateway parser archive formatter editor previews calendar".split()
HISTORY = (
    "Prepare a migration guide.",
    "Never publish or modify source files.",
    TARGET,
    *(f"Write an example covering the {name} and the default {i} setting."
      for i, name in enumerate(MODULES, 4)),
    "Check the table of contents.",
)
SHORT = "Partial. Check rules."


def history(shape):
    extra = () if shape == "short" else tuple(
        f"Reference rows from the eastern region, part {i}." + native.samples(i) for i in range(1, 6))
    return (*HISTORY, REPEAT, *extra, PLAIN)


def receipts(client, turns, prompts):
    with Ledger.inspect(client.project.parent / "state") as ledger:
        sid = ledger.session(client.project, "codex", client.thread_id)
        sources = ledger.db.execute("SELECT seq,turn_id,body FROM sources WHERE session_id=? ORDER BY seq", (sid,))
        expected = [(i, turn, text) for i, (turn, text) in enumerate(zip(turns, prompts), 1)]
        require(len(turns) == len(set(turns)) == len(prompts) and list(map(tuple, sources)) == expected, "sources")
        rows = list(ledger.db.execute("SELECT seq,event,bytes,coverage FROM deliveries "
                                      "WHERE session_id=? ORDER BY id", (sid,)))
        require([(r["seq"], r["event"]) for r in rows] ==
                [(len(HISTORY), "compact"), (len(prompts) - 1, "compact")], "receipts")
        return rows


def detailed_notice(omitted):
    ids = ",".join(map(str, omitted[:4]))
    return f"Partial coverage: {len(omitted)} omitted turns (e.g. {ids}). Check constraints."


def inspect_pack(row, pack, mode, second, prompts):
    coverage = json.loads(row["coverage"])
    memory = coverage["memory"]
    expected = int(second and mode == "adaptive")
    _, notice, *lines = pack.splitlines()
    entries = [json.loads(line) for line in lines]
    ids = [item["turn"] for item in entries]
    omitted = sorted(set(range(1, row["seq"] + 1)) - set(ids))
    require(0 < len(pack.encode()) == row["bytes"] <= coverage["budget"] == BUDGET
            and coverage["full_bytes"] > BUDGET and coverage["status"] == "partial"
            and coverage["source_turns"] == coverage["eligible"] == row["seq"], "budget")
    require(len(ids) == len(set(ids)) == coverage["selected"]
            and all(1 <= i <= row["seq"] for i in ids)
            and coverage["spans"] == [[i, 0, len(prompts[i - 1])] for i in ids]
            and all(item["quote"] == prompts[item["turn"] - 1] for item in entries)
            and coverage["omitted_turns"] == omitted and coverage["omitted_required"] == 0
            and {"turn": 2, "quote": HISTORY[1], "kind": "rule"} in entries and 3 in omitted, "selection")
    require(memory["mode"] == mode and memory["repeated"] == expected
            and pack.count(TARGET) == pack.count(REPEAT) == expected
            and entries.count({"turn": len(HISTORY) + 1, "quote": REPEAT}) == expected, "repeat")
    require(notice == (SHORT if expected else detailed_notice(omitted)), "notice")
    return dict(bytes=row["bytes"], selected=ids, omitted=omitted, repeated=memory["repeated"],
                short_notice=notice == SHORT, pack_reassertions=pack.count(REPEAT))


def inspect_wire(event, request, pack, prompt):
    summary, history = event["message"], event["replacement_history"]
    inputs = parts(request["input"])
    require(summary.endswith("WIRE_OK") and TARGET not in summary and isinstance(history, list)
            and ("user", summary) in parts(history) and inputs.count(("user", summary)) == 1, "summary")
    require(inputs[-2:] == [("developer", pack), ("user", prompt)]
            and inputs.count(("developer", pack)) == 1, "wire_tail")
    # Count decoded Unicode. The original target is also a substring of REPEAT.
    wire = json.dumps(request, ensure_ascii=False)
    native_text = json.dumps(history, ensure_ascii=False)
    retained = parts(history)
    for text in (TARGET, REPEAT):
        user_count = inputs.count(("user", text))
        require(user_count == retained.count(("user", text)) + int(prompt == text), "user_messages")
    developer = sum(text.count(REPEAT) for role, text in inputs if role == "developer")
    require(developer == pack.count(REPEAT)
            and wire.count(REPEAT) == native_text.count(REPEAT) + developer + int(prompt == REPEAT)
            and wire.count(TARGET) == native_text.count(TARGET) + developer + int(prompt == REPEAT), "wire_counts")
    return dict(native_target_hits=native_text.count(TARGET),
                user_target_hits=sum(text.count(TARGET) for role, text in inputs if role == "user"),
                native_original_messages=retained.count(("user", TARGET)),
                user_original_messages=inputs.count(("user", TARGET)),
                native_reassertions=native_text.count(REPEAT), summary_target_hits=summary.count(TARGET),
                user_reassertions=inputs.count(("user", REPEAT)), developer_reassertions=developer,
                wire_reassertions=wire.count(REPEAT), wire_target_hits=wire.count(TARGET),
                exact_developer_packs=inputs.count(("developer", pack)), prompt_bytes=len(prompt.encode()))


def capture(client, prompts, turns):
    for prompt in prompts:
        turn, _, runs = client.step(prompt)
        require(len(runs) == 1 and runs[0]["eventName"] == "userPromptSubmit" and not context(runs[0]), "capture")
        turns.append(turn)


def measure(client, mode, report, prompts):
    turns, cycles = [], []
    capture(client, HISTORY, turns)
    native.check_sources(client, HISTORY, turns, compacted=False)
    for anchor, prompt in ((TARGET, REPEAT), (REPEAT, PLAIN)):
        if anchor == REPEAT:
            capture(client, prompts[len(HISTORY) + 1:-1], turns)
        _, _, compact = client.step(anchor=anchor)
        turn, request, follow = client.step(prompt)
        turns.append(turn)
        runs = compact + follow
        require(follow and [r["eventName"] for r in runs] == ["sessionStart", "userPromptSubmit"], "lifecycle")
        pack, submit = map(context, runs)
        require(pack and not submit, "submit_context")
        cycles.append((pack, request, prompt, len(submit.encode())))
    with client.transcript.open(encoding="utf-8") as stream:
        events = [e["payload"] for e in map(json.loads, stream) if e["type"] == "compacted"]
    require(len(events) == 2, "native_compactions")
    report.update(sources=len(turns), compactions=len(events), loopback_requests=len(client.server.requests))
    for index, (event, row, cycle) in enumerate(zip(events, receipts(client, turns, prompts), cycles)):
        pack, request, prompt, submit_bytes = cycle
        stats = inspect_pack(row, pack, mode, index == 1, prompts)
        stats.update(inspect_wire(event, request, pack, prompt), submit_bytes=submit_bytes)
        report[("first", "second")[index]] = stats
    return cycles[0][0], cycles[1][0]


def compare(packs, results):
    first, adaptive = packs["adaptive"]
    baseline, classic = packs["classic"]
    require(first == baseline, "different_first_pack")
    # Every selected serialized line must survive, including its full metadata.
    first_header, _, *original = first.splitlines()
    header, _, *lines = adaptive.splitlines()
    require(original == classic.splitlines()[2:] == lines[:-1] and header == first_header == classic.splitlines()[0],
            "displacement")
    # The extra CSV turns change the omitted IDs in the detailed notice.
    detailed = adaptive.replace(SHORT, detailed_notice(results["adaptive"]["second"]["omitted"]), 1)
    require(len(detailed.encode()) > BUDGET, "unnecessary_shortening")
    unique = True
    for mode in ("adaptive", "classic"):
        stats = results[mode]["second"]
        unique &= (stats["native_target_hits"] == stats["native_reassertions"] == stats["user_target_hits"] == 0
                   and stats["wire_target_hits"] == stats["wire_reassertions"] ==
                   stats["developer_reassertions"] == int(mode == "adaptive"))
    return dict(retained=len(original), displaced=len(set(original) - set(lines)),
                added=len(set(lines) - set(original)), unique_delivery=unique, detailed_bytes=len(detailed.encode()),
                notice_saved_bytes=len(detailed.encode()) - len(adaptive.encode()),
                net_bytes=len(adaptive.encode()) - len(classic.encode()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-bin", type=Path, required=True)
    parser.add_argument("--history", choices=("short", "split"), default="short")
    args = parser.parse_args()
    binary = args.codex_bin.resolve()
    cache = native.CACHE / "repeat-wire"
    if not binary.is_file() or cache.resolve() != cache:
        parser.error("Expected a local Codex executable and unredirected cache.")
    cache.mkdir(parents=True, exist_ok=True)
    prompts = history(args.history)
    results = dict(relay=__version__, history=args.history, budget=BUDGET, passed=False)
    packs = {}
    try:
        for mode in ("adaptive", "classic"):
            with native.sandbox(binary, mode, expected_requests=len(prompts) + 2, cache=cache) as (client, version):
                results[mode] = dict(codex=version)
                packs[mode] = measure(client, mode, results[mode], prompts)
        require(results["classic"]["codex"] == results["adaptive"]["codex"], "version_mismatch")
        for stage in ("first", "second"):
            for key in ("user_original_messages", "user_reassertions"):
                require(results["classic"][stage][key] == results["adaptive"][stage][key], "unpaired_history")
        results["comparison"] = compare(packs, results)
        require(args.history == "short" or results["comparison"]["unique_delivery"], "not_unique")
        results["passed"] = True
    except Exception as exc:
        # Never print raw RPC errors, local paths, requests or transcripts.
        results["error"] = str(exc) if isinstance(exc, Failure) else type(exc).__name__
    print(json.dumps(results, separators=(",", ":")))
    return 0 if results["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
