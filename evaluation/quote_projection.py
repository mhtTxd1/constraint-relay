"""Compare ordinary and opt-in compact packets on frozen synthetic conversations.

Run python -B -X utf8 evaluation/quote_projection.py. Requires the local
tiktoken and o200k_base cache described in evaluation/assist_cost.py.
Only aggregate results go to stdout. No client, model or network access.
"""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.assist_cost import MeasuredLedger, holdout, tokenizer
from constraint_relay.projection import canonical, project

SUITES = ("everyday", "unseen", "field", "transfer", "diagnostic", "confirmation")
BUDGETS = (900, 3600)


def replay(suite, case, templates, budget, enc):
    samples = []
    score = holdout.score

    def observe(body, cap, sources, indices, check, previous):
        # The ordinary receiver and subsequent checkpoints always see the original.
        counts, hits = score(body, cap, sources, indices, check, previous)
        errors = ("wire_errors", "citation_errors", "framing_errors")
        if counts["over_budget"] or any(counts[k] for k in errors):
            raise ValueError("Invalid baseline packet")
        wire = project(body)
        restored = canonical(wire)
        old, new = len(body.encode()), len(wire.encode())
        if (restored != body or canonical(body) != body or project(wire) != wire
                or not new <= old == db.packet.byte_count <= cap
                or (wire != body and new == old)):
            raise ValueError("Projection changed evidence or violated the byte budget")

        rows = [json.loads(line) for line in restored.split("\n") if line.startswith("{")]
        coverage = db.packet.coverage
        if len(rows) != coverage["selected"]:
            raise ValueError("Quote count mismatch")
        for row, (turn, start, stop) in zip(rows, coverage.get("spans", ()), strict=True):
            # An adjacent clause can include its original preceding whitespace.
            begin = stop - len(row["quote"])
            source = sources[turn]
            if (turn != row["turn"] or not 0 <= begin <= start < stop <= len(source)
                    or source[begin:stop] != row["quote"] or source[begin:start].strip()):
                raise ValueError("Source span mismatch")

        _, legacy = holdout.decode(wire, sources)
        samples.append(dict(session=(suite, case["id"]), lang=case["lang"], quotes=len(rows),
                            changed=wire != body, legacy_rejected=any(legacy[k] for k in errors),
                            original_digest=sha256(body.encode()).digest(),
                            opt_in_digest=sha256(wire.encode()).digest(),
                            bytes=(old, new),
                            tokens=(len(enc.encode_ordinary(body)), len(enc.encode_ordinary(wire)))))
        return counts, hits

    with TemporaryDirectory(prefix="relay-projection-") as folder:
        root = Path(folder)
        with closing(MeasuredLedger(root / "state")) as db, patch.object(holdout, "score", observe):
            db.db.execute("PRAGMA synchronous=NORMAL")
            holdout.replay(db, root, dict(case, budget=budget), templates)
    return samples


def distribution(values):
    ordered = sorted(values)
    result = dict(total=sum(ordered), min=ordered[0], median=median(ordered), max=ordered[-1])
    for p in (5, 25, 75, 90, 95, 99):
        result[f"p{p:02d}"] = ordered[ceil(len(ordered) * p / 100) - 1]
    return result


def summarize(rows):
    result = dict(sessions=len({r["session"] for r in rows}), packets=len(rows),
                  quotes=sum(r["quotes"] for r in rows), projected=sum(r["changed"] for r in rows),
                  legacy_rejections_on_opt_in_wire=sum(r["legacy_rejected"] for r in rows))
    # Distinguish a change in the selector's inputs to project() from a codec change.
    for arm in ("original", "opt_in"):
        result[arm + "_sha256"] = sha256(b"".join(r[arm + "_digest"] for r in rows)).hexdigest()
    for unit in ("bytes", "tokens"):
        pairs = [r[unit] for r in rows]
        original = distribution(a for a, _ in pairs)
        opt_in = distribution(b for _, b in pairs)
        saved = [a - b for a, b in pairs]
        result[unit] = dict(original=original, opt_in=opt_in, saved=distribution(saved),
                            saved_percent=round(100 * sum(saved) / original["total"], 3),
                            reduced=sum(n > 0 for n in saved), unchanged=saved.count(0),
                            increased=sum(n < 0 for n in saved))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=SUITES, help="Default: all six committed suites")
    parser.add_argument("--budget", type=int, choices=BUDGETS, help="Default: both byte caps")
    args = parser.parse_args()
    enc, info = tokenizer("local")
    fixtures, digests = {}, {}
    suites = (args.suite,) if args.suite else SUITES
    budgets = (args.budget,) if args.budget else BUDGETS
    for suite in suites:
        path, expected = holdout.SUITES[suite]
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"Frozen fixture SHA-256 mismatch for {suite}")
        fixtures[suite] = json.loads(raw)
        digests[suite] = expected

    runs = []
    for budget in budgets:
        rows = []
        for suite, data in fixtures.items():
            for case in data["cases"]:
                rows.extend(replay(suite, case, data["history"][case["lang"]], budget, enc))
        runs.append(dict(budget=budget, all=summarize(rows), by_language={
            lang: summarize([r for r in rows if r["lang"] == lang]) for lang in ("en", "zh")}))
    print(json.dumps(dict(tokenizer=info, fixtures=digests, notes=[
        "Default offline selection. All restored packets and original source spans checked.",
        "Each arm hashes the ordered concatenation of raw SHA-256 digests of complete UTF-8 packets.",
        "Full packet only. No host framing, model, billing or compliance measurement.",
        "Paired savings are original minus opt-in including unchanged packets. Nearest-rank percentiles.",
        "Legacy rejections simulate sending the opt-in wire directly to the old fixture reader.",
    ], runs=runs), indent=2))


if __name__ == "__main__":
    main()
