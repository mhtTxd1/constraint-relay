"""Separate source availability, exact-span selection and whole-session checks.

Run python -B evaluation/coverage_stages.py. Synthetic, frozen inputs only.
No model, client or installed hook. A requirement repeated in later checks
counts once per checkpoint, never as several independent conversations.
"""
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from context_holdout import SUITES, decode, history, score

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from constraint_relay.engine import Ledger


def segments(db, sid, sources):
    # The extractor trims whitespace at clause boundaries. Restore only
    # whitespace between adjacent original spans, never filtered text.
    runs, stops = defaultdict(list), {}
    for n, start, stop, body in db.db.execute("""
            SELECT s.seq, n.start, n.stop, n.body FROM snippets n JOIN sources s ON n.source_id=s.id
            WHERE s.session_id=? ORDER BY s.seq,n.start""", (sid,)):
        text = sources[n]
        if body != text[start:stop]:
            raise ValueError("Unexpected source offsets in the synthetic fixture")
        gap = text[stops.get(n, 0):start]
        if runs[n] and not gap.strip():
            runs[n][-1] += gap + body
        else:
            runs[n].append(body)
        stops[n] = stop
    return runs


def trace(db, key, case, templates):
    totals = Counter(sessions=1)
    indices, sources = {}, {}
    sample, previous = 1, set()
    for step in case["steps"]:
        if not isinstance(step, dict):
            if isinstance(step, int):
                prompts = history(templates, sample, step)
                sample += step
            else:
                indices[len(indices) + 1] = len(sources) + 1
                prompts = [step]
            for prompt in prompts:
                n = len(sources) + 1
                sources[n] = prompt
                actual = db.record(*key, prompt, event_id=str(n), turn_id=str(n))
                if actual != n:
                    raise ValueError("Unexpected source sequence")
            continue
        budget = case["budget"]
        packet = db.pack(*key, budget=budget, event="compact", include_turn_only=False)
        stats, previous = score(packet.text, budget, sources, indices, step, previous)
        for field in ("complete", "passed", "handoffs", "omissions", "stale_checkpoints", "guard_gaps"):
            totals[field] += stats[field]

        sid = db.session(*key)
        candidates = segments(db, sid, sources)
        active = defaultdict(str)
        for row in db.candidates(sid, include_turn_only=False)[1]:
            active[row["seq"]] += row["body"]
        sent, _ = decode(packet.text, sources)
        for category in ("goals", "rules"):
            for ref in step[category]:
                turn = indices[ref] if isinstance(ref, int) else indices[ref[0]]
                expected = sources[turn] if isinstance(ref, int) else ref[1]
                # The scorer already knows the source turn. This is an upper
                # bound on literal availability, not autonomous search accuracy.
                raw = db.recall(*key, turn=turn)["sources"]
                totals["requirement_checks"] += 1
                totals["available_by_turn"] += any(expected in x["body"] for x in raw)
                extracted = any(expected in run for run in candidates[turn])
                totals["in_snippets"] += extracted
                totals["in_active_text"] += expected in active[turn]
                totals["in_handoff"] += expected in sent.get(turn, "")
                if expected not in sent.get(turn, ""):
                    if expected in active[turn]:
                        totals["missing_at_selection"] += 1
                    elif extracted:
                        totals["missing_after_reconciliation"] += 1
                    else:
                        totals["missing_at_extraction"] += 1
    totals["sessions_complete"] = int(totals["complete"] == totals["handoffs"] > 0)
    totals["sessions_passed"] = int(totals["passed"] == totals["handoffs"] > 0)
    return totals


def measure(name):
    path, digest = SUITES[name]
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Frozen inputs changed")
    data, totals = json.loads(raw), Counter()
    with TemporaryDirectory() as tmp:
        for case in data["cases"]:
            project = Path(tmp) / case["id"]
            project.mkdir()
            with closing(Ledger(project / "state")) as db:
                totals.update(trace(db, (str(project), "codex", case["id"]), case,
                                    data["history"][case["lang"]]))
    for field in ("missing_at_extraction", "missing_after_reconciliation", "missing_at_selection"):
        totals[field] += 0
    assert totals["requirement_checks"] - totals["in_handoff"] == totals["omissions"]
    assert sum(n for k, n in totals.items() if k.startswith("missing_")) == totals["omissions"]
    return totals


def main():
    results = {name: measure(name) for name in ("everyday", "unseen")}
    combined = Counter()
    for report in results.values():
        combined.update(report)
    results["combined"] = combined
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
