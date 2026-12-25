"""Run python -B evaluation/topic_search.py for offline, explicit MCP candidate retrieval.

Recall@k is hits_at_k / positives. Each request counts once per metric.
Negative leads need agent judgment. A request may return both the original
and other quotes, including later edits. No hook or answer is evaluated.
"""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from constraint_relay import mcp
from constraint_relay.engine import Ledger

MODES = {"literal": {}, "topic": {"match": "topic"}}
BUDGET = 3600


def candidates(reply, mode, sources, current):
    block, = reply["content"]
    if reply["isError"] is not False or block["type"] != "text":
        raise ValueError
    if len(block["text"].encode("utf-8")) > BUDGET:
        raise OverflowError
    doc = json.loads(block["text"])
    rows = doc["items"]
    if (type(doc["through"]) is not int or doc["through"] != current
            or doc["status"] not in ("ok", "unknown", "missing") or type(doc["partial"]) is not bool
            or not isinstance(rows, list) or len(rows) > 3):
        raise ValueError
    if mode == "topic" and (doc["match"] != "topic" or doc["evidence_only"] is not True):
        raise ValueError
    ranked = []
    for row in rows:
        turn = row["turn"]
        if type(turn) is not int or turn not in sources:
            raise ValueError
        if row.get("omitted") is True:
            if "quote" in row or not doc["partial"]:
                raise ValueError
            ranked.append(None)  # Keep the rank, but a pointer is not a quote.
            continue
        a, b = row["start"], row["stop"]
        if (type(a) is not int or type(b) is not int or not 0 <= a < b <= len(sources[turn])
                or sources[turn][a:b] != row["quote"]):
            raise ValueError
        ranked.append((turn, row["quote"]))
    return ranked


def evaluate(db, suite):
    cases = json.loads((HERE / "fixtures" / f"questions_{suite}.json").read_bytes())
    key = db.home.parent, "codex", suite
    server = mcp._Server(key[0], db.home, *key[1:], BUDGET, allow_checkpoints=False)
    sources, facts, updates = {}, {}, []

    def record(text):
        seq = db.record(*key, text)
        sources[seq] = text
        return seq

    for case in cases:
        fact = case["fact"]
        if fact not in facts:
            facts[fact] = record(fact)
        updates.append({record(line): line for line in case["later"]})

    scores = {mode: Counter(positives=0, hits_at_1=0, hits_at_3=0, negatives=0,
                            negative_any_lead=0, negative_original=0, negative_other=0,
                            negatives_with_later=0, negative_original_when_later_exists=0,
                            negative_later_turn=0, negative_later_exact=0,
                            self_echoes=0, malformed=0, over_budget=0) for mode in MODES}
    # Append just the current question before both calls. Future questions stay unseen.
    for case, later in zip(cases, updates):
        ask, fact = case["ask"], case["fact"]
        current = record(ask)
        target = facts[fact], fact
        for mode, options in MODES.items():
            counts = scores[mode]
            counts["positives" if case["want"] else "negatives"] += 1
            counts["negatives_with_later"] += not case["want"] and bool(later)
            reply = server.call("relay_search", dict(query=ask, limit=3, **options))
            try:
                ranked = candidates(reply, mode, sources, current)
            except OverflowError:
                counts["over_budget"] += 1
                continue
            except (KeyError, TypeError, ValueError, AttributeError):
                counts["malformed"] += 1
                continue
            # A self echo consumes its rank, even when split into multiple spans.
            leads = [r if r and r[0] != current and r[1] != ask else None for r in ranked]
            counts["self_echoes"] += leads != ranked
            if case["want"]:
                counts["hits_at_1"] += target in leads[:1]
                counts["hits_at_3"] += target in leads
            elif any(leads):
                counts["negative_any_lead"] += 1
                counts["negative_original"] += target in leads
                counts["negative_other"] += any(r and r != target for r in leads)
                counts["negative_original_when_later_exists"] += bool(later) and target in leads
                counts["negative_later_turn"] += any(r and r[0] in later for r in leads)
                counts["negative_later_exact"] += any(r in leads for r in later.items())
    return scores


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, closing(Ledger(Path(tmp) / "state")) as db:
        report = {s: evaluate(db, s) for s in ("zh", "en", "transfer", "confirmation")}
    totals = {mode: Counter() for mode in MODES}
    for scores in report.values():
        for mode in MODES:
            totals[mode].update(scores[mode])
    print(json.dumps({**report, "total": totals}, indent=2))
