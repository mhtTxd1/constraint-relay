"""Read-time exclusions for literal, numbered user instructions.

Hide an entire source from automatic and guided reuse. Keep storage and
supersession history intact. This is not a request to delete local data.
"""
from collections import defaultdict, deque
import re

from .wording import NO_QUOTE

_NUMBER = r"[1-9][0-9]{0,8}"
_NUMBERS = re.compile(_NUMBER)
_EN = rf"#?\s*{_NUMBER}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+)(?:turn\s*)?#?\s*{_NUMBER}){{0,15}}"
_ZH = rf"第\s*{_NUMBER}(?:\s*轮?\s*[、和及]\s*第?\s*{_NUMBER}){{0,15}}\s*轮"
_QUOTE_TURN = re.compile(
    r"(?:(?:please |from now on,? |以后|今后|请)?(?:" + NO_QUOTE + r")"
    rf"(?:\s+(?:(?:my |the )?(?:message|text|words) (?:from|in|on) )?turns?\s*{_EN}"
    r"(?: again| anymore| from now on)?(?:,? even if asked)?|"
    rf"\s*(?:我在)?{_ZH}(?:的?(?:内容|消息|原话|文字)|说的(?:话)?)?了?)|"
    rf"(?:我在)?{_ZH}(?:的?(?:内容|消息|原话))?[，, ]*(?:以后|今后)?请?"
    r"(?:" + NO_QUOTE + r")了?)[。.!！;；]?", re.I)
_PREFIX = re.compile(
    r"(?:(?:i|we) (?:hereby |now )?(?:revoke|rescind|withdraw|retract) "
    r"(?:that|my|our|the|my previous) (?:permissions?|authori[sz]ation|approval|consent)|"
    r"(?:我(?:们)?)?(?:现在)?(?:收回|撤销|撤回)(?:刚才|之前|先前|原来)?的?(?:权限|许可|同意|授权|批准)|"
    r"thanks|thank you|谢谢)[.!。！;；]", re.I)
_CUE = re.compile(NO_QUOTE, re.I)


def _targets(by_seq, rows):
    withheld = set()
    last, end = None, 0
    for row in rows:
        text = row["body"]
        if (len(text) > 240 or ("轮" not in text and "turn" not in text.casefold())
                or row["state"] not in ("active", "retired") or row["turn_only"] or row["slot"]
                or not _QUOTE_TURN.fullmatch(text)):
            continue
        seq = row["seq"]
        source = by_seq[seq]
        # Multiple consecutive controls are common in one paste. Never
        # accept an instruction extracted from an example or a condition.
        start = end if last == seq else 0
        if row["start"] - start > 160 or source.get("role", "user") != "user":
            continue
        prefix = source["body"][start:row["start"]].strip()
        if prefix and not _PREFIX.fullmatch(prefix):
            continue
        last, end = seq, row["stop"]
        for digits in _NUMBERS.findall(text):
            n = int(digits)
            if n < seq and n in by_seq:
                withheld.add(n)
                row["withholds"] = True
    return withheld


def _dependents(by_seq, rows, withheld):
    """A hidden limit must not leave a detached action or a stale value.

    Keep old limits conservative. A separately stated prohibition is still
    useful when a later request to act is unavailable. Priorities, links and
    retirement have already been resolved on the complete history.
    """
    from .adaptive import _rating_field
    from .scope_review import link_choices
    groups = defaultdict(list)
    for r in rows:
        if r["state"] == "active":
            groups[r["seq"]].append(r)
    link_choices(groups)
    related = defaultdict(set)
    hidden_fields = set()
    for seq in reversed(groups):
        group = groups[seq]
        for row in group:
            for key in ("conflict_with_turn", "paused_by", "restored_by"):
                if row.get(key):
                    related[row[key]].add(seq)
            for n in (*row.get("review_turns", ()), *row.get("restores", ())):
                related[n].add(seq)
                related[seq].add(n)
        # A prior voted observation must not regain priority just because
        # the user has barred quotation of a correction. Compare whole fields.
        if not hidden_fields and seq not in withheld:
            continue
        row = group[0]
        if (len(group) == 1 and not row["turn_only"] and not row["slot"]
                and row["category"] in ("goal", "change") and len(row["body"]) <= 512
                and row["body"] == by_seq[seq]["body"].strip()):
            key, _ = _rating_field(row["body"])
            if key:
                if seq in withheld:
                    hidden_fields.add(key)
                elif key in hidden_fields:
                    yield seq
    queued = deque(withheld)
    seen = set(withheld)
    while queued:
        for seq in related[queued.popleft()] - seen:
            seen.add(seq)
            if any(r.get("hard_stop") or r["category"] == "rule" for r in groups[seq]):
                continue
            yield seq
            queued.append(seq)


def _include_legacy_retries(by_seq, withheld, legacy_submissions):
    """Keep both local records, but don't republish an ambiguous old retry.

    A pre-upgrade Codex/Claude hook retained a host turn ID without its
    message ID. Require that older key, the same nonblank host turn and
    identical captured text. New messages with distinct pairs stay distinct.
    """
    host_turns = {by_seq[n].get("turn_id") for n in withheld}
    host_turns = {t for t in host_turns if isinstance(t, str) and t.strip()}
    if not host_turns:
        return
    groups = defaultdict(set)
    for n, source in by_seq.items():
        turn = source.get("turn_id")
        if turn not in host_turns:
            continue
        body = source["body"]
        if "codex-clipboard-" in body:
            from .attachments import for_capture
            body = for_capture(body)
        groups[turn, body].add(n)
    duplicates = [ids for ids in groups.values() if len(ids) > 1 and ids & withheld]
    if duplicates:
        legacy = legacy_submissions()
        for ids in duplicates:
            if ids & legacy:
                withheld.update(ids)


def apply(by_seq, rows, legacy_submissions=None):
    withheld = _targets(by_seq, rows)
    if not withheld:
        return
    if legacy_submissions is not None:
        _include_legacy_retries(by_seq, withheld, legacy_submissions)
    dependent = set(_dependents(by_seq, rows, withheld))
    for row in rows:
        if row["seq"] in withheld:
            row.update(state="filtered", withheld=True)
        elif row["seq"] in dependent:
            row.update(state="filtered", withheld_dependency=True)
        if row.get("subject", {}).get("turn") in withheld:
            del row["subject"]


def search_exclusions(ledger, sid):
    """Most sessions need only a cheap negative check on source text."""
    possible = ledger.db.execute("""SELECT body FROM sources WHERE session_id=?
        AND (instr(body,'轮') OR instr(lower(body),'turn'))""", (sid,))
    if not any(_CUE.search(body) for body, in possible):
        return set()
    _, rows = ledger._history(sid, False, None)
    return {r["seq"] for r in rows if r.get("withheld") or r.get("withheld_dependency")}
