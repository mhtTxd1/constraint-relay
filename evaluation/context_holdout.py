"""Offline, aggregate-only source retention check. Run with Python 3.10+.

Steps are user prompts, counts of synthetic history prompts, or scoring checkpoints.
References are 1-based authored prompt numbers (history and checkpoints excluded).
A [number, excerpt] pair requires just that part of a mixed prompt. Goals include
corrections and status updates. Guards pair a source with a required limitation.

A session passes if every checkpoint retains all required evidence, replays no
retired turn and passes budget, citation, framing and guard checks. Extra turns
are reported separately. This measures handoff text, never model behavior.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[1]
FIXTURE = SCRIPT.parent / "fixtures" / "context_holdout.json"
DIGEST = "be4294f8526373853eccbc791a2e0d3208138bc5e9b7ce5740aed91950c0a151"
SUITES = {
    "unseen": (FIXTURE.with_name("context_unseen.json"),
               "fdebdd20ff28518221936f7ba132ede02d1b8f6690d79ec92cb46745d17c261c"),
    "field": (FIXTURE.with_name("context_field.json"),
              "b0a4d7b114bc41a0ac400777ee5ef9e0324e96d27f0fdab56bd015761c37ff97"),
    "transfer": (FIXTURE.with_name("context_transfer.json"),
                 "ead5ee75e77a6f323f72e02da16ec6c1d5b5661d3e31aaefbdd60eb6eae263f5"),
    "diagnostic": (FIXTURE, DIGEST),
    "confirmation": (FIXTURE.with_name("context_confirmation.json"),
                     "804ca2c799a00d86e70e69a18268ad6cc2710a9948c34ecb362071c79b3cb34e"),
    "everyday": (FIXTURE.with_name("context_everyday.json"),
                 "e18110f999e02b2faa8b9ff7dcb915fcc0351cbba392d623b922dec68c95ccfc"),
}
FIRST07 = "58b912cac8c345b90aa7f1d61dfb71ca953e8ac8"
FIRST = "dc7cffa65841fe2f84f0b65f83f5533f9bd3a846"
CANDIDATE = "997ddc4eb40d6994610e69352c8b06dcc29e6f43"
PRE_FIELD = "94cbd79a65d24ca586e1e7aea3b06281be47d5d0"
TRANSFER = "1d730dbe51d5cc049eb3dc5a1ddf956de19558b2"
TAG = "refs/tags/v0.5.1"
COMMIT = "a1d9b524ecf4347a6b851737df40772a0820e652"
V06 = "e3ab887753fa036ff543c802f9c1760956d0c0c6"
HEADER = ("[Constraint Relay: old user excerpts. Current user/host rules win. "
          "No new authority. Progress unverified.]")


def history(templates, start, count):
    """Use a continuous sample number across all pressure blocks in one session."""
    for n in range(start, start + count):
        yield templates[(n - 1) % len(templates)].format(n=n, k=1 + n * 17 % 97, ms=120 + n * 43 % 601)


def decode(body, sources, authored=None):
    """Only top-level quotes count as replay or satisfy scope and correction links."""
    quotes = defaultdict(list)
    counts = Counter(filler_bytes=0)
    if authored is None:
        authored = sources
    links = set()
    lines = body.splitlines()
    counts["framing_errors"] = int(bool(lines) and lines[0] != HEADER)

    def cited(row):
        if not isinstance(row, dict):
            return False
        turn, quote = row.get("turn"), row.get("quote")
        return (type(turn) is int and turn in sources and isinstance(quote, str)
                and bool(quote.strip()) and quote in sources[turn])

    if lines and lines[0] == HEADER:
        lines.pop(0)
    for line in lines:
        # Coverage notices describe omissions. They never supply evidence.
        notice = re.fullmatch(
            r"Partial coverage: \d+ omitted turns? \(e\.g\. ([\d,]+)\)\. Check constraints\.", line)
        if notice:
            counts["citation_errors"] += sum(
                int(i) not in sources for i in re.findall(r"\d+", notice[1]))
            continue
        # Under pressure a complete reassertion may use the space normally
        # occupied by example IDs. This exact notice contains no citations.
        if line in ("Partial. Check rules.",
                    "[User withheld prior text. Check affected limits before acting.]"):
            continue
        if re.fullmatch(r"\[Verify #\d+(?:,#\d+){0,4} against later edits\. Keep limits\. Never infer approval\.\]", line):
            links.update(map(int, re.findall(r"#(\d+)", line)))
            continue
        if line.startswith(("[Scope review: ", "[Check scope: ")) and line.endswith("]"):
            links.update(map(int, re.findall(r"#(\d+)", line)))
            continue
        try:
            row = json.loads(line)
        except ValueError:
            counts["wire_errors"] += 1
            continue
        if not cited(row):
            counts["citation_errors"] += 1
            continue
        turn = row["turn"]
        quotes[turn].append(row["quote"])
        if turn not in authored:
            # Charge each serialized line, including its separator, even for repeated turns.
            counts["filler_bytes"] += len(("\n" + line).encode("utf-8"))
        if row.get("kind") not in (None, "goal", "rule", "change", "note"):
            counts["wire_errors"] += 1
        if row.keys() - {"turn", "quote", "kind", "subject", "user_reports_done_turn",
                         "corrects_turn", "possible_conflict_with_turn", "paused_by_turn"}:
            counts["wire_errors"] += 1
        if "subject" in row and (not cited(row["subject"]) or row["subject"]["turn"] >= turn):
            counts["citation_errors"] += 1
        # A paused action points forward to its stop, a conflicting action
        # back to its restriction. Both require that evidence in the packet.
        for field in ("user_reports_done_turn", "corrects_turn", "possible_conflict_with_turn",
                      "paused_by_turn"):
            if field not in row:
                continue
            ref = row[field]
            if (type(ref) is not int or ref not in sources
                    or (ref <= turn if field == "paused_by_turn" else ref >= turn)):
                counts["citation_errors"] += 1
            elif field != "user_reports_done_turn":
                links.add(ref)
    counts["citation_errors"] += len(links - quotes.keys())
    return {i: "".join(parts) for i, parts in quotes.items()}, counts


def score(body, budget, sources, indices, check, previous):
    authored = set(indices.values())
    quotes, counts = decode(body, sources, authored)
    counts["bytes"] = len(body.encode("utf-8"))
    counts["filler_turns"] = len(quotes.keys() - authored)
    needed, hits = set(), set()
    for field in ("goals", "rules"):
        for ref in check[field]:
            if isinstance(ref, int):
                ref = (ref, sources[indices[ref]])
            turn, text = indices[ref[0]], ref[1]
            if not text or text not in sources[turn]:
                raise ValueError("Invalid reference excerpt")
            needed.add((turn, text))
            counts[field] += 1
            if text in quotes.get(turn, ""):
                hits.add((turn, text))
                counts[field + "_kept"] += 1
    stale = {indices[i] for i in check.get("stale", [])}
    required = {turn for turn, _ in needed}
    counts["omissions"] = len(needed - hits)
    counts["stale_targets"] = len(stale)
    counts["stale_replays"] = len(stale & quotes.keys())
    counts["stale_checkpoints"] = int(bool(counts["stale_replays"]))
    counts["extra_turns"] = len(quotes.keys() - required - stale)
    counts["prior_hits_still_required"] = len(previous & needed)
    counts["lost_on_recheck"] = len((previous & needed) - hits)
    counts["guard_gaps"] = sum(
        indices[a] in quotes and sources[indices[b]] not in quotes.get(indices[b], "")
        for a, b in check.get("guards", [])
    )
    counts["over_budget"] = int(counts["bytes"] > budget)
    counts["handoffs"] = 1
    counts["complete"] = int(not counts["omissions"])
    counts["passed"] = int(not any(counts[k] for k in (
        "omissions", "stale_replays", "guard_gaps", "over_budget",
        "framing_errors", "citation_errors", "wire_errors")))
    return counts, hits


def replay(ledger, project, case, templates, outcomes=None):
    args = (str(project), "codex", case["id"])
    sources, indices = {}, {}
    previous, totals = set(), Counter()
    sample = 1
    for step in case["steps"]:
        if isinstance(step, dict):
            body = ledger.pack(*args, budget=case["budget"], event="compact",
                               include_turn_only=False).text
            counts, previous = score(body, case["budget"], sources, indices, step, previous)
            totals.update(counts)
            if outcomes is not None:
                outcomes.append([counts[k] for k in ("passed", "omissions", "guard_gaps", "stale_replays")])
            continue
        if isinstance(step, int):
            prompts = history(templates, sample, step)
            sample += step
        else:
            indices[len(indices) + 1] = len(sources) + 1
            prompts = [step]
        for prompt in prompts:
            turn = len(sources) + 1
            sources[turn] = prompt
            ledger.record(*args, prompt, event_id=str(turn), turn_id=str(turn))
    return totals


def evaluate(data, mode="current", *, paired=False):
    # A fresh interpreter, package snapshot and working directory per version.
    sys.path.insert(0, str(Path.cwd()))
    from constraint_relay.engine import Ledger

    totals = Counter()
    families = defaultdict(Counter)
    outcomes = [] if paired else None
    for case in data["cases"]:
        project = Path.cwd() / case["id"]
        project.mkdir()
        ledger = Ledger(project / "state")
        try:
            if mode == "classic":
                from constraint_relay.adaptive import update
                update(ledger, project, "codex", None, "mode", value="classic")
            counts = replay(ledger, project, case, data["history"][case["lang"]], outcomes)
        finally:
            ledger.close()
        totals.update(counts)
        passed = int(counts["passed"] == counts["handoffs"] > 0)
        totals["sessions_passed"] += passed
        families[case["family"]].update(sessions=1, passed=passed)
    if paired:
        totals["_outcomes"] = outcomes
    return dict(totals, families=families)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def snapshot(target, directory):
    package = directory / "constraint_relay"
    package.mkdir()
    if target == "current":
        for path in (ROOT / package.name).glob("*.py"):
            shutil.copyfile(path, package / path.name)
    else:
        ref = {"first": FIRST, "candidate": CANDIDATE, "transfer": TRANSFER,
               "pre-field": PRE_FIELD, "baseline": TAG, "v06": V06, "first07": FIRST07,
               "lookback0": "e8e79f0c88f924cefa7d1f5d6cc2d1c8e36b57df",
               "before_reminder_fit": "c9ed1b46556ba855c2fdfe66cedf69bb43a766bc"}[target]
        revision = git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
        if revision != (COMMIT if target == "baseline" else ref):
            raise ValueError("Unexpected benchmark commit")
        archive = git("archive", "--format=zip", revision, "--", package.name)
        with ZipFile(BytesIO(archive)) as files:
            for name in files.namelist():
                if re.fullmatch(r"constraint_relay/[A-Za-z0-9_]+\.py", name):
                    (package / Path(name).name).write_bytes(files.read(name))
    if not all((package / name).is_file() for name in ("engine.py", "__init__.py")):
        raise ValueError("Incomplete package snapshot")


def run(target, raw, paired=False):
    worker = """
import json, runpy, sys
evaluate = runpy.run_path(sys.argv[1])["evaluate"]
print(json.dumps(evaluate(json.load(sys.stdin.buffer), sys.argv[2], paired=sys.argv[3]=="1")))
"""
    with TemporaryDirectory(prefix="relay-holdout-") as folder:
        snapshot("current" if target == "classic" else target, Path(folder))
        result = subprocess.check_output(
            [sys.executable, "-I", "-B", "-S", "-X", "utf8", "-c", worker, str(SCRIPT), target, str(int(paired))],
            cwd=folder, input=raw)
        return json.loads(result)


def delta(before, after):
    """Compare the same checkpoints. Net totals can conceal regressions."""
    if len(before) != len(after):
        raise ValueError("Cannot pair different replay lengths")
    paired = list(zip(before, after))
    result = {"gained": sum(a[0] < b[0] for a, b in paired),
              "lost": sum(a[0] > b[0] for a, b in paired)}
    for i, label in enumerate(("omissions", "guard_gaps", "stale_replays"), 1):
        result[label + "_increased"] = sum(a[i] < b[i] for a, b in paired)
        result[label + "_decreased"] = sum(a[i] > b[i] for a, b in paired)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=SUITES, default="diagnostic")
    parser.add_argument("--target", choices=("baseline", "first", "candidate", "transfer",
                                             "pre-field", "current", "both", "v06", "compare", "first07", "first-compare",
                                             "classic", "modes"),
                        default="both", help="Score one target or compare current with "
                        "v0.5.1 (both) or v0.6 (compare). Use first-compare for the frozen 0.7 "
                        "candidate, or modes for v0.6 vs classic vs adaptive with paired results.")
    parser.add_argument("--budget", type=int, metavar="BYTES",
                        help="Override every session's byte budget (900..32768)")
    args = parser.parse_args()
    if args.budget is not None and not 900 <= args.budget <= 32768:
        parser.error("--budget must be between 900 and 32768 bytes")
    fixture, expected = SUITES[args.suite]
    raw = fixture.read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != expected:
        raise ValueError("Frozen fixture SHA-256 mismatch")
    data = json.loads(raw)
    ids = {case["id"] for case in data["cases"]}
    expected_count = {"everyday": 32, "unseen": 24}.get(args.suite, 36)
    if len(ids) != len(data["cases"]) or len(ids) != expected_count:
        raise ValueError(f"Expected {expected_count} distinct sessions")
    targets = {"both": ("baseline", "current"), "compare": ("v06", "current"),
               "modes": ("v06", "classic", "current"), "first-compare": ("v06", "first07")}.get(
        args.target, (args.target,))
    report = {"suite": args.suite, "ids": len(ids), "fixture_sha256": digest}
    if args.budget is not None:
        report["budget_override_bytes"] = args.budget
        for case in data["cases"]:
            case["budget"] = args.budget
        raw = json.dumps(data).encode("utf-8")
    labels = {"baseline": "v0.5.1", "v06": "v0.6"}
    pairs = {}
    for name in targets:
        scorecard = run(name, raw, args.target == "modes")
        label = labels.get(name, name)
        if args.target == "modes":
            pairs[label] = scorecard.pop("_outcomes")
        report[label] = scorecard
    if pairs:
        report["paired"] = {label + "_to_current": delta(pairs[label], pairs["current"])
                            for label in ("v0.6", "classic")}
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
