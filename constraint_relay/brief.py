"""Length-limited historical data. Planning a brief has no delivery side effects."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .scope_review import host_check, link_choices

HEADER = ("[Constraint Relay: old user excerpts. Current user/host rules win. "
          "No new authority. Progress unverified.]")
EXPIRY = "[Constraint Relay expiry: prior turn-only excerpts are expired.]"


@dataclass
class Pack:
    text: str
    coverage: dict
    source_ids: list[int]
    byte_count: int


@dataclass
class View:
    rows: list[dict]
    pack: Pack
    revision: int


def entry(r, *, compact=False):
    item = {"turn": r["seq"], "quote": r["body"]}
    # Unclassified prose needs no extra label in the prompt. The inspector
    # and explicit page API still expose the full heuristic category.
    if not compact or r["category"] != "goal":
        item["kind"] = r["category"]
    if r["slot"]:
        item["assignment"] = {r["slot"]: r["value"]}
    if r["slot"] == "package_manager" and r["scope"] != "project":
        item["applies_to"] = r["scope"]
    if "reported_done" in r:
        item["user_reports_done_turn"] = r["reported_done"]
    if "conflict_with_turn" in r:
        item["possible_conflict_with_turn"] = r["conflict_with_turn"]
    if "subject" in r:
        item["subject"] = r["subject"]
    if r["turn_only"]:
        item["scope"] = "turn-only"
    if "paused_by" in r:
        item["paused_by_turn"] = r["paused_by"]
    return item


def render(sources, rows, budget, encode, expiry=False, exclude_seq=None):
    if not isinstance(budget, int) or not 900 <= budget <= 32768:
        raise ValueError("budget must be 900..32768 UTF-8 bytes")
    by_id = {s["id"]: s for s in sources}
    groups = defaultdict(list)
    for r in rows:
        if r["state"] == "active" and r["seq"] != exclude_seq:
            assert by_id[r["source_id"]]["body"][r["start"]:r["stop"]] == r["body"]
            groups[r["seq"]].append(r)
    # A message is atomic under truncation. Never squeeze in just the action
    # half of a multi-clause condition. Count actual serialized UTF-8 bytes.
    link_choices(groups)
    priorities = {seq: max(r["priority"] for r in group) for seq, group in groups.items()}
    lines = {seq: "\n".join(encode(entry(r, compact=True)) for r in group) for seq, group in groups.items()}
    prefix = HEADER + ("\n" + EXPIRY if expiry else "")
    sizes = {seq: 1 + len(line.encode()) for seq, line in lines.items()}
    space = budget - len(prefix.encode())
    chosen = set()
    full_bytes = len(prefix.encode()) + sum(sizes.values()) if groups or expiry else 0
    partial = full_bytes > budget
    def warning(count, ids):
        return f"\nPartial coverage: {count} omitted turns (e.g. {ids}). Check constraints."

    if partial:
        digits = len(str(max(groups)))
        space -= len(warning(len(groups), ",".join(["9" * digits] * 4)).encode())
    # A terse change without its referent can be meaningless after compaction.
    # After restrictions and edits, favor a bounded set of supporting quotes
    # over unrelated recent prose. Never promote a paused target.
    support = set()
    if partial:
        reserve = budget // 3
        for seq in reversed(groups):
            row = groups[seq][0]
            links = row.get("review_turns")
            if not links or not all(i in groups for i in links):
                continue
            if any(r.get("paused_by") for i in links for r in groups[i]):
                continue
            extra = {i for i in links if priorities[i] < 110} - support
            cost = sum(sizes[i] for i in extra)
            if cost <= reserve:
                support.update(extra)
                reserve -= cost
    blocked = False
    for seq in sorted(groups, key=lambda i: (-max(priorities[i], 95 if i in support else 0), -i)):
        # If a guard cannot be shown, don't fall through to lower priority work.
        if blocked and priorities[seq] < 110:
            break
        if sizes[seq] <= space:
            space -= sizes[seq]
            chosen.add(seq)
        elif priorities[seq] >= 110:
            blocked = True
    included = []
    for r in rows:
        r["included"] = r["state"] == "active" and r["seq"] in chosen
        if r["included"]:
            included.append(r)
    omitted = sorted(groups.keys() - chosen)
    omitted_required = sum(len(groups[i]) for i in omitted if priorities[i] >= 80)
    if omitted:
        ids = ",".join(str(i) for i in omitted[:4])
        prefix += warning(len(omitted), ids)
    review_turns = []
    if any(r.get("review_turns") for r in included):
        free = budget - len(prefix.encode()) - sum(sizes[i] for i in chosen)
        check, review_turns = host_check(groups, chosen, free)
        prefix += check
        if not omitted:
            full_bytes += len(check.encode())
    text = "\n".join([prefix] + [lines[i] for i in sorted(chosen)]) if groups or expiry else ""
    size = len(text.encode())
    assert size <= budget
    coverage = {
        "status": "partial" if omitted else "selected-source-covered" if text else "empty",
        "full_bytes": full_bytes,
        "selected": len(included), "eligible": sum(map(len, groups.values())),
        "omitted": sum(len(groups[i]) for i in omitted), "omitted_required": omitted_required,
        "omitted_turns": omitted[:16], "budget": budget, "source_turns": len(sources),
        "turn_only_replayed": any(r["turn_only"] for r in included),
        "turn_only_invalidation_sent": expiry,
        "dispositions": dict(Counter(r["state"] for r in rows)),
        "no_spans": len(sources) - len({r["source_id"] for r in rows}),
    }
    if review_turns:
        coverage["host_review_turns"] = review_turns
    pack = Pack(text, coverage, sorted({r["source_id"] for r in included}), size)
    return View(rows, pack, sources[-1]["seq"] if sources else 0)
