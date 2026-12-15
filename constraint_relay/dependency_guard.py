"""Preserve explicit source dependencies while repairing a bounded context set.

This module does not infer conversational meaning or authorize tool actions.
It is experimental and is not installed into the existing lifecycle hooks.
Budgets count source-content UTF-8 bytes, excluding host framing.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable


@dataclass(frozen=True)
class Record:
    id: str
    text: str
    score: float = 1.0
    requires: tuple[str, ...] = ()
    pinned: bool = False


@dataclass(frozen=True)
class Selection:
    records: tuple[Record, ...]
    status: str
    content_bytes: int
    omitted_roots: tuple[str, ...]
    missing: tuple[tuple[str, tuple[str, ...]], ...]


def repair_selection(
    catalog: Iterable[Record], requested_ids: Iterable[str], budget: int
) -> Selection:
    """Repair requested rows using complete, explicit dependency closures.

    All pinned catalog rows are mandatory. An infeasible pinned closure returns
    an explicit unavailable status and no apparently valid partial substitute.
    Other roots are tried in descending score order. This is a deterministic
    greedy repair, not an optimal selector or a proof of task sufficiency.
    """
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 0:
        raise ValueError("budget must be a nonnegative integer")
    rows = tuple(catalog)
    by_id: dict[str, Record] = {}
    sizes: dict[str, int] = {}
    for row in rows:
        if (not isinstance(row, Record) or not isinstance(row.id, str)
                or not row.id or row.id in by_id or not isinstance(row.text, str)
                or isinstance(row.score, bool) or not isinstance(row.score, (int, float))
                or not math.isfinite(row.score) or row.score < 0
                or not isinstance(row.requires, tuple)
                or any(not isinstance(ref, str) or not ref for ref in row.requires)
                or not isinstance(row.pinned, bool)):
            raise ValueError("invalid or duplicate record")
        by_id[row.id] = row
        sizes[row.id] = len(row.text.encode("utf-8"))
    requested = set(requested_ids)
    if any(not isinstance(ref, str) or ref not in by_id for ref in requested):
        raise ValueError("requested id is absent from catalog")
    roots = [row for row in rows if row.id in requested or row.pinned]
    closures: dict[str, tuple[set[str], set[str]]] = {}

    def closure(root: str) -> tuple[set[str], set[str]]:
        if root in closures:
            return closures[root]
        pending = [root]
        seen: set[str] = set()
        missing: set[str] = set()
        while pending:
            ref = pending.pop()
            if ref in seen or ref in missing:
                continue
            row = by_id.get(ref)
            if row is None:
                missing.add(ref)
            else:
                seen.add(ref)
                pending.extend(row.requires)
        closures[root] = seen, missing
        return seen, missing

    missing = tuple(
        (row.id, tuple(sorted(closure(row.id)[1])))
        for row in roots if closure(row.id)[1]
    )
    mandatory: set[str] = set()
    for row in roots:
        if row.pinned:
            group, absent = closure(row.id)
            if absent:
                return Selection((), "unavailable_missing_pins", 0,
                                 tuple(r.id for r in roots), missing)
            mandatory.update(group)
    used = sum(sizes[ref] for ref in mandatory)
    if used > budget:
        return Selection((), "unavailable_pin_budget", 0,
                         tuple(row.id for row in roots), missing)
    selected = set(mandatory)
    for row in sorted(roots, key=lambda row: -row.score):
        group, absent = closure(row.id)
        if absent:
            continue
        extra = group - selected
        cost = sum(sizes[ref] for ref in extra)
        if used + cost <= budget:
            selected.update(extra)
            used += cost
    result = tuple(row for row in rows if row.id in selected)
    omitted = tuple(row.id for row in roots if row.id not in selected)
    return Selection(result, "partial" if omitted else "complete", used, omitted, missing)
