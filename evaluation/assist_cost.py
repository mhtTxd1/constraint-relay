"""Compare frozen synthetic handoffs with and without host assist (Python 3.10+).

Run python -B evaluation/assist_cost.py. No client, model or network access.
Optional --tokens local uses tiktoken in .cache/assist-cost/deps and its
pre-cached o200k_base vocabulary in .cache/assist-cost/encodings.
"""

import argparse
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
WORK = HERE.parent / ".cache" / "assist-cost"
sys.path[:0] = [str(HERE.parent), str(HERE)]
import context_holdout as holdout
from constraint_relay import adaptive
from constraint_relay.engine import Ledger


def tokenizer(mode):
    if mode == "off":
        return None, "disabled"
    if mode == "local":
        sys.path.insert(0, str(WORK / "deps"))
        os.environ["TIKTOKEN_CACHE_DIR"] = str(WORK / "encodings")
    try:
        import tiktoken
        # get_encoding ordinarily downloads the vocabulary on a cache miss.
        with patch("tiktoken.load.read_file", side_effect=OSError("offline")):
            enc = tiktoken.get_encoding("o200k_base")
        return enc, {"encoding": enc.name, "tiktoken": getattr(tiktoken, "__version__", None)}
    except (ImportError, OSError, ValueError) as exc:
        if mode == "local":
            raise SystemExit("Local tiktoken or cached o200k_base unavailable") from exc
        return None, "tiktoken or cached o200k_base unavailable"


@dataclass
class Sample:
    counts: Counter
    turns: set
    spans: set
    hits: set
    tokens: int | None
    added: int | None


class MeasuredLedger(Ledger):
    def pack(self, *args, **kwargs):
        self.packet = super().pack(*args, **kwargs)
        return self.packet


def replay(case, templates, budget, arm, enc):
    host = arm == "assist"
    ceiling = min(budget + 512, 32768)
    requested = ceiling if arm == "offline_plus_512" else budget
    samples = []
    score = holdout.score

    def measure(body, base, sources, indices, check, previous):
        coverage = db.packet.coverage
        cap = coverage["budget"]
        counts, hits = score(body, cap, sources, indices, check, previous)
        quotes, _ = holdout.decode(body, sources)
        info = coverage.get("assist")
        if host != (info is not None):
            raise RuntimeError("Unexpected assist coverage. Check the core's host switch.")
        added = None
        if host:
            added = info["added_bytes"]
            valid = (info["base_budget"] == base and base <= cap <= ceiling
                     and 0 <= added <= info["limit"] <= ceiling - base)
            counts.update(assisted=int(added > 0), added_turns=len(info["turns"]),
                          verify_ids=len(info["check"]), above_base=int(counts["bytes"] > base),
                          allowance_errors=int(not valid))
        tokens = len(enc.encode_ordinary(body)) if enc is not None else None
        spans = set(map(tuple, coverage.get("spans", ())))
        samples.append(Sample(counts, set(quotes), spans, hits, tokens, added))
        return counts, hits

    # Keep each arm's prior deliveries independent. Only replace replay's budget
    # argument to score, preserving its labels, source numbering and previous hits.
    with TemporaryDirectory(dir=WORK) as folder:
        project = Path(folder)
        with closing(MeasuredLedger(project / "state")) as db:
            # Connection-local only. Avoid a disk flush per synthetic prompt.
            db.db.execute("PRAGMA synchronous=NORMAL")
            if host:
                adaptive.update(db, project, "codex", None, "assist", value="host")
            with patch.object(holdout, "score", measure):
                holdout.replay(db, project, dict(case, budget=requested), templates)
    return samples


def distribution(values):
    ordered = sorted(values)
    return dict(total=sum(ordered), min=ordered[0], median=median(ordered),
                p95=ordered[ceil(.95 * len(ordered)) - 1], max=ordered[-1])


def summarize(sessions):
    rows = [row for session in sessions for row in session]
    totals = Counter(sessions=len(sessions), wire_errors=0, citation_errors=0, framing_errors=0)
    for row in rows:
        totals.update(row.counts)
    for key in ("complete", "passed"):
        totals["sessions_" + key] = sum(all(row.counts[key] for row in s) for s in sessions)
    report = dict(totals)
    report["bytes"] = distribution(row.counts["bytes"] for row in rows)
    if rows[0].tokens is not None:
        report["tokens"] = distribution(row.tokens for row in rows)
    if rows[0].added is not None:
        report["added_bytes"] = distribution(row.added for row in rows)
    return report


def paired(before, after):
    changes = Counter()
    byte_deltas, token_deltas = [], []
    for old, new in zip(before, after, strict=True):
        for key in ("complete", "passed"):
            a, b = (all(row.counts[key] for row in session) for session in (old, new))
            changes["sessions_" + key + "_gained"] += a < b
            changes["sessions_" + key + "_lost"] += a > b
        for a, b in zip(old, new, strict=True):
            for key in ("complete", "passed", "omissions", "stale_replays", "guard_gaps"):
                boolean = key in ("complete", "passed")
                up, down = ("gained", "lost") if boolean else ("increased", "decreased")
                changes[key + "_" + up] += a.counts[key] < b.counts[key]
                changes[key + "_" + down] += a.counts[key] > b.counts[key]
            removed = a.turns - b.turns
            changes["removed_originals"] += len(removed)
            changes["removed_original_spans"] += len(a.spans - b.spans)
            changes["handoffs_with_removals"] += bool(removed)
            changes["mandatory_hits_lost"] += len(a.hits - b.hits)
            changes["mandatory_hits_gained"] += len(b.hits - a.hits)
            delta = b.counts["bytes"] - a.counts["bytes"]
            changes["larger_handoffs"] += delta > 0
            changes["smaller_handoffs"] += delta < 0
            byte_deltas.append(delta)
            if a.tokens is not None:
                token_deltas.append(b.tokens - a.tokens)
    result = dict(changes, extra_bytes=distribution(byte_deltas))
    if token_deltas:
        result["extra_tokens"] = distribution(token_deltas)
    return result


def benchmark(name, budget, enc):
    path, digest = holdout.SUITES[name]
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Frozen fixture SHA-256 mismatch")
    data = json.loads(raw)
    arms = {"offline": [], "assist": [], "offline_plus_512": []}
    for case in data["cases"]:
        base = case["budget"] if budget == "fixture" else int(budget)
        for arm, sessions in arms.items():
            sessions.append(replay(case, data["history"][case["lang"]], base, arm, enc))
    return dict(suite=name, fixture_sha256=digest, base_budget=budget,
                arms={key: summarize(value) for key, value in arms.items()},
                paired={a + "_to_" + b: paired(arms[a], arms[b]) for a, b in (
                    ("offline", "assist"), ("offline", "offline_plus_512"),
                    ("offline_plus_512", "assist"))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("everyday", "unseen"), help="Default: both")
    parser.add_argument("--budget", choices=("fixture", "3600"), help="Default: both")
    parser.add_argument("--tokens", choices=("auto", "off", "local"), default="auto",
                        help="Use cached o200k_base if available, skip it, or require the local cache")
    args = parser.parse_args()
    enc, status = tokenizer(args.tokens)
    WORK.mkdir(parents=True, exist_ok=True)
    suites = [args.suite] if args.suite else ("everyday", "unseen")
    budgets = [args.budget] if args.budget else ("fixture", "3600")
    print(json.dumps({
        "tokenizer": status,
        "notes": [
            "Frozen synthetic evidence only. No model execution, user sessions or outcome estimates.",
            "The core decides when to assist. Risk and the host's response are not independently scored.",
            "Complete requires all mandatory evidence. Passed also checks stale, guard, wire, citations, framing and the actual cap.",
            "Removed originals count missing quoted turn IDs. Spans compare exact turn and source offsets.",
            "Signed changes are destination minus source across all handoffs including zeros. P95 uses nearest rank.",
            "Added bytes are core-reported. Paired costs measure full UTF-8 handoffs including notices and directives.",
            "Tokens count full texts independently. They exclude host framing, caching, output and billing.",
        ],
        "runs": [benchmark(name, budget, enc) for name in suites for budget in budgets],
    }, indent=2))


if __name__ == "__main__":
    main()
