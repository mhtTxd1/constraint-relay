"""Length-limited historical data. Planning a brief has no delivery side effects."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .adaptive import Profile, personalize
from .scope_review import host_check, link_choices, suggest_comparison
from .selection import _bundle, _ranks, select

HEADER = ("[Constraint Relay: old user excerpts. Current user/host rules win. "
          "No new authority. Progress unverified.]")
EXPIRY = "[Constraint Relay expiry: prior turn-only excerpts are expired.]"
SHORT_NOTICE = "\nPartial. Check rules."
WITHHELD = "[User withheld prior text. Check affected limits before acting.]"


@dataclass
class Pack:
    text: str
    coverage: dict
    source_ids: list[int]
    byte_count: int
    delivery_id: int | None = None
    supplement: str = ""


@dataclass
class View:
    rows: list[dict]
    pack: Pack
    revision: int
    preference_revision: str = ""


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
    if "corrects_turn" in r:
        item["corrects_turn"] = r["corrects_turn"]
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
    if r.get("image_omitted"):
        item["image_omitted"] = True
    return item


def _warning(count, ids):
    return f"\nPartial coverage: {count} omitted turns (e.g. {ids}). Check constraints."


def _notice(omitted):
    return _warning(len(omitted), ",".join(map(str, omitted[:4]))) if omitted else ""


def _fit_reminder(groups, rows, chosen, omitted, priorities, sizes, available, evidence, repeated,
                  qualifier_sources=None):
    """Trade example IDs for one complete restriction, correction or qualifier.

    All previously selected lines and scope checks have already been paid for.
    The inspector retains the missing turn numbers. Never fill around an
    omitted restriction, condition or change with an isolated request.
    """
    room = available - (len(SHORT_NOTICE.encode()) if len(omitted) > 1 else 0)
    if not any(sizes[n] <= room for n in omitted):
        return None
    ranks = evidence[0] if evidence else _ranks({i: groups[i] for i in omitted}, priorities)
    top = max(ranks[i] for i in omitted)
    if top >= 110:
        # Recover a prohibition or a documented withdrawal only. Do not
        # refill around a stronger missing guard or split a dependency.
        withdrawals = {r["cancelled_by"] for r in rows if r.get("cancelled_by")} if top == 110 else set()
        n = next((i for i in reversed(omitted) if ranks[i] == top and (top == 130 or i in withdrawals)
                  and sizes[i] <= room and not any(r.get("review_turns") for r in groups[i])
                  and _bundle(i, groups, chosen, sizes, room) == {i}), None)
        if n is None:
            return None
    elif repeated:
        if top >= 108 or any(priorities[i] >= 80 for i in omitted):
            return None
        n = next((i for i in reversed(omitted) if groups[i][0].get("recovered_from_turn")), None)
        if (n is None or sizes[n] > room or len(groups[n]) != 1
                or groups[n][0]["recovered_from_turn"] in chosen):
            return None
    elif (top < 80 and evidence and qualifier_sources and chosen
          and all(priorities[i] < 80 for i in omitted)):
        from .focus import last_qualifier
        n = last_qualifier(groups, qualifier_sources, omitted, sizes, room, evidence)
        if n is None:
            return None
        groups[n][0]["memory_focus"] = True
    else:
        return None
    rest = [i for i in omitted if i != n]
    notice = _notice(rest)
    if sizes[n] + len(notice.encode()) > available:
        notice = SHORT_NOTICE
    return n, rest, notice


def render(sources, rows, budget, encode, expiry=False, exclude_seq=None, prefs=None, allow_assist=False,
           *, requested_turn=None):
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
    withheld = {r["seq"] for r in rows if r.get("withheld")}
    prefix = HEADER + ("\n" + EXPIRY if expiry else "") + ("\n" + WITHHELD if withheld else "")
    sizes = {seq: 1 + len(line.encode()) for seq, line in lines.items()}
    space = budget - len(prefix.encode())
    prefs = prefs or Profile()
    full_bytes = len(prefix.encode()) + sum(sizes.values()) if groups or expiry or withheld else 0
    partial = full_bytes > budget
    memory, deferred, evidence = personalize(groups, by_id, priorities, prefs, partial)

    if partial:
        digits = len(str(max(groups)))
        space -= len(_warning(len(groups), ",".join(["9" * digits] * 4)).encode())
    chosen = select(groups, priorities, sizes, space, evidence=evidence, sources=by_id) if partial else set(groups)
    # Do not refill background slots with older background. In particular,
    # filtering a series before ranking could make its earlier parts look unique.
    omitted = sorted(groups.keys() - chosen)
    deferred.intersection_update(chosen)
    for n in deferred:
        groups[n][0]["deferred"] = True
    chosen.difference_update(deferred)
    memory.update(deferred=len(deferred), saved_bytes=sum(sizes[i] for i in deferred))
    notice = _notice(omitted)
    check = ""
    review_turns = []
    available = budget - len(prefix.encode()) - sum(sizes[i] for i in chosen)
    free = available - len(notice.encode())
    linked = any(r.get("review_turns") for i in chosen for r in groups[i])
    comparison = None
    if not linked and free >= 36 and len(chosen) >= 2:
        comparison = suggest_comparison(groups, chosen, rows, by_id)
    if linked or comparison:
        check, review_turns = host_check(groups, chosen, free, comparison)
        if comparison and review_turns:
            seq, prior = comparison
            groups[seq][0]["review_turns"] = prior
    if omitted:
        # Keep the remaining space available for explicit recall, expiry
        # and linked evidence. Never refill a deliberate deferral.
        can_refill = (not (check or linked or deferred or withheld or expiry)
                      and exclude_seq is None and requested_turn is None)
        fit = _fit_reminder(groups, rows, chosen, omitted, priorities, sizes,
                            available - len(check.encode()), evidence, memory["repeated"],
                            by_id if can_refill else None)
        if fit:
            seq, omitted, notice = fit
            chosen.add(seq)
    if partial:
        memory["prioritized"] = sum(bool(groups[n][0].get("memory_focus")) for n in chosen)
    recalled = None
    if requested_turn is not None and requested_turn in omitted and not groups[requested_turn][0].get("review_turns"):
        # An explicit historical question can coincide with the restore.
        # Spend unused base bytes only. Never drop an existing restriction,
        # change, supporting fact or ambiguity check to make the answer fit.
        rest = [n for n in omitted if n != requested_turn]
        room = budget - len((prefix + check).encode()) - sum(sizes[n] for n in chosen)
        message = _notice(rest)
        if rest and sizes[requested_turn] + len(message.encode()) > room:
            message = SHORT_NOTICE
        if sizes[requested_turn] + len(message.encode()) <= room:
            chosen.add(requested_turn)
            recalled = requested_turn
            omitted, notice = rest, message
    assistance = None
    extra = ""
    if allow_assist and prefs.assist == "host":
        from .assist import augment
        # A last full quote may have traded example IDs for a shorter notice.
        # Keep that saving when estimating the additional host review cost.
        compact_notice = notice if notice != _notice(omitted) else ""
        def next_notice(missing):
            return compact_notice if compact_notice and missing else _notice(missing)
        extra, omitted, assistance = augment(groups, by_id, chosen, omitted, priorities,
                                             sizes, review_turns, budget, next_notice)
        chosen.update(assistance["turns"])
        notice = next_notice(omitted)
        if assistance["added_bytes"]:
            budget += assistance["limit"]
    prefix += notice + check + extra
    if not omitted:
        full_bytes += len((check + extra).encode())
    included = []
    for r in rows:
        r["included"] = r["state"] == "active" and r["seq"] in chosen
        if r["included"]:
            included.append(r)
    omitted_required = sum(len(groups[i]) for i in omitted if priorities[i] >= 80)
    text = "\n".join([prefix] + [lines[i] for i in sorted(chosen)]) if chosen or omitted or expiry or withheld else ""
    size = len(text.encode())
    assert size <= budget
    coverage = {
        "status": "partial" if omitted else "focused" if deferred else "selected-source-covered" if text else "empty",
        "memory": memory,
        "full_bytes": full_bytes,
        "selected": len(included), "eligible": sum(map(len, groups.values())),
        "omitted": sum(len(groups[i]) for i in omitted), "omitted_required": omitted_required,
        "omitted_turns": omitted[:16], "budget": budget, "source_turns": len(sources),
        "turn_only_replayed": any(r["turn_only"] for r in included),
        "turn_only_invalidation_sent": expiry,
        "dispositions": dict(Counter(r["state"] for r in rows)),
        "no_spans": len(sources) - len({r["source_id"] for r in rows}),
    }
    if assistance is not None:
        coverage["assist"] = assistance
    if withheld:
        coverage["withheld"] = len(withheld)
    if recalled is not None:
        coverage["requested_turn"] = recalled
    if review_turns:
        coverage["host_review_turns"] = review_turns
    if prefs.quotes == "compact":
        # Formatting comes last. Never spend saved bytes on additional
        # history or reduce what is charged to the host review allowance.
        from .projection import project
        before = size
        text = project(text)
        size = len(text.encode())
        coverage["projection"] = dict(before_bytes=before, saved_bytes=before - size,
                                      format="compact" if size < before else "standard")
    pack = Pack(text, coverage, sorted({r["source_id"] for r in included}), size)
    return View(rows, pack, sources[-1]["seq"] if sources else 0, prefs.stamp)
