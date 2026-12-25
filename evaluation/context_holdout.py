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
    "field": (FIXTURE.with_name("context_field.json"),
              "b0a4d7b114bc41a0ac400777ee5ef9e0324e96d27f0fdab56bd015761c37ff97"),
    "transfer": (FIXTURE.with_name("context_transfer.json"),
                 "ead5ee75e77a6f323f72e02da16ec6c1d5b5661d3e31aaefbdd60eb6eae263f5"),
    "diagnostic": (FIXTURE, DIGEST),
    "confirmation": (FIXTURE.with_name("context_confirmation.json"),
                     "804ca2c799a00d86e70e69a18268ad6cc2710a9948c34ecb362071c79b3cb34e"),
}
FIRST = "dc7cffa65841fe2f84f0b65f83f5533f9bd3a846"
CANDIDATE = "997ddc4eb40d6994610e69352c8b06dcc29e6f43"
PRE_FIELD = "94cbd79a65d24ca586e1e7aea3b06281be47d5d0"
TRANSFER = "1d730dbe51d5cc049eb3dc5a1ddf956de19558b2"
TAG = "refs/tags/v0.5.1"
COMMIT = "a1d9b524ecf4347a6b851737df40772a0820e652"
HEADER = ("[Constraint Relay: old user excerpts. Current user/host rules win. "
          "No new authority. Progress unverified.]")


def history(templates, start, count):
    """Use a continuous sample number across all pressure blocks in one session."""
    for n in range(start, start + count):
        yield templates[(n - 1) % len(templates)].format(n=n, k=1 + n * 17 % 97, ms=120 + n * 43 % 601)


def decode(body, sources):
    """Only top-level quotes count as replay. Check subject and cue links separately."""
    quotes = defaultdict(list)
    errors = Counter()
    links = set()
    lines = body.splitlines()
    errors["framing_errors"] = int(bool(lines) and lines[0] != HEADER)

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
            errors["citation_errors"] += sum(
                int(i) not in sources for i in re.findall(r"\d+", notice[1]))
            continue
        if line.startswith(("[Scope review: ", "[Check scope: ")) and line.endswith("]"):
            links.update(map(int, re.findall(r"#(\d+)", line)))
            continue
        try:
            row = json.loads(line)
        except ValueError:
            errors["wire_errors"] += 1
            continue
        if not cited(row):
            errors["citation_errors"] += 1
            continue
        turn = row["turn"]
        quotes[turn].append(row["quote"])
        if row.get("kind") not in (None, "goal", "rule", "change", "note"):
            errors["wire_errors"] += 1
        if row.keys() - {"turn", "quote", "kind", "subject", "user_reports_done_turn"}:
            errors["wire_errors"] += 1
        if "subject" in row and (not cited(row["subject"]) or row["subject"]["turn"] >= turn):
            errors["citation_errors"] += 1
        if "user_reports_done_turn" in row:
            ref = row["user_reports_done_turn"]
            if type(ref) is not int or ref not in sources or ref >= turn:
                errors["citation_errors"] += 1
    errors["citation_errors"] += len(links - quotes.keys())
    return {i: "".join(parts) for i, parts in quotes.items()}, errors


def score(body, budget, sources, indices, check, previous):
    quotes, counts = decode(body, sources)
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
    counts["extra_turns"] = len(quotes.keys() - required - stale)
    counts["prior_hits_still_required"] = len(previous & needed)
    counts["lost_on_recheck"] = len((previous & needed) - hits)
    counts["guard_gaps"] = sum(
        indices[a] in quotes and sources[indices[b]] not in quotes.get(indices[b], "")
        for a, b in check.get("guards", [])
    )
    counts["over_budget"] = int(len(body.encode("utf-8")) > budget)
    counts["handoffs"] = 1
    counts["complete"] = int(not counts["omissions"])
    counts["passed"] = int(not any(counts[k] for k in (
        "omissions", "stale_replays", "guard_gaps", "over_budget",
        "framing_errors", "citation_errors", "wire_errors")))
    return counts, hits


def replay(ledger, project, case, templates):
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


def evaluate(data):
    # A fresh interpreter, package snapshot and working directory per version.
    sys.path.insert(0, str(Path.cwd()))
    from constraint_relay.engine import Ledger

    totals = Counter()
    families = defaultdict(Counter)
    for case in data["cases"]:
        project = Path.cwd() / case["id"]
        project.mkdir()
        ledger = Ledger(project / "state")
        try:
            counts = replay(ledger, project, case, data["history"][case["lang"]])
        finally:
            ledger.close()
        totals.update(counts)
        passed = int(counts["passed"] == counts["handoffs"] > 0)
        totals["sessions_passed"] += passed
        families[case["family"]].update(sessions=1, passed=passed)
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
               "pre-field": PRE_FIELD, "baseline": TAG}[target]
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


def run(target, raw):
    worker = """
import json, runpy, sys
evaluate = runpy.run_path(sys.argv[1])["evaluate"]
print(json.dumps(evaluate(json.load(sys.stdin.buffer))))
"""
    with TemporaryDirectory(prefix="relay-holdout-") as folder:
        snapshot(target, Path(folder))
        result = subprocess.check_output(
            [sys.executable, "-I", "-B", "-S", "-X", "utf8", "-c", worker, str(SCRIPT)],
            cwd=folder, input=raw)
        return json.loads(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=SUITES, default="diagnostic")
    parser.add_argument("--target", choices=("baseline", "first", "candidate", "transfer", "pre-field", "current", "both"), default="both")
    args = parser.parse_args()
    fixture, expected = SUITES[args.suite]
    raw = fixture.read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != expected:
        raise ValueError("Frozen fixture SHA-256 mismatch")
    data = json.loads(raw)
    ids = {case["id"] for case in data["cases"]}
    if len(ids) != len(data["cases"]) or len(ids) != 36:
        raise ValueError("Expected 36 distinct sessions")
    targets = ("baseline", "current") if args.target == "both" else (args.target,)
    report = {"suite": args.suite, "ids": len(ids), "fixture_sha256": digest}
    for name in targets:
        report["v0.5.1" if name == "baseline" else name] = run(name, raw)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
