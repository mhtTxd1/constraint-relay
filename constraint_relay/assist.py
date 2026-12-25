"""Small, opt-in checks in the host's existing context.

Only local ranking happens here. The host sees exact quotations and turn
numbers. Its answer never becomes a rule, a vote, a receipt or a permission.
"""
from __future__ import annotations

from heapq import nlargest
import re

from .adaptive import _AUTHORITY, _INCIDENTAL, _PERSONAL, _STATUS_DETAIL, _topics
from .evidence_filter import risky
from .selection import _DIRECTED, _GOAL, _REQUEST, _STATUS, _STOP, _ranks
from .wording import RETRACTION, limit_text

EXTRA = 512
MAX_TURNS = 3
_LIMIT = 32768
# A statement reversing an earlier choice can leave two active turns when
# the deterministic parser is unable to retire either one safely.
_CHANGE = re.compile(
    r"\b(?:instead|actually|rather than|no longer|scratch that|cancel|scrap|switch to|replace)\b|"
    r"换成|改成|改用|换回|改回|撤销|撤掉|取消|作废|不要了|不用了|还是用|算了", re.I)
# A word like "before", "checked" or "result" is common in narration.
# Prefer explicit limits, conditional language and direct requests.
_LIMITS = re.compile(
    r"\bat (?:most|least) (?=\d|one\b|two\b|three\b|four\b|five\b|six\b|seven\b|eight\b|nine\b|ten\b|a\b|an\b)|"
    r"\b(?:must|never|unless|without|before you|except|minimum|maximum|"
    r"only (?:if|when|after|use|change|edit|include|allow|on|in)|no more than|"
    r"requires?|subject to|until|provided that|as long as)\b|"
    r"只[能许用在做读改]|仅[在可限用]|不得|必须|最[低高]\s*\d|上限|下限|至少|最多|不允许|避免|不能|限于|"
    r"除非|才[能可]|(?:之前|以后|之后|前(?=[，,请先都就要得不务仍还需])).{0,12}"
    r"(?:先|才能|才可|要|得|不|禁止|务必|应当|还需)", re.I)
_INTENT = re.compile(r"\b(?:I|we)(?:['’]d| would) like (?:to |an? |the )|"
                     r"还想|也想|想让你|想请你|打算让你", re.I)
_REFERS = re.compile(r"^(?:(?:please |also |then )?(?:(?:add|use|keep|chart|show|give|make|split|put) )?"
                     r"(?:this|that|these|those|it|them|the same)\b|"
                     r"(?:请|再|也|把|用|按|针对|基于|另外|还有|给|对){0,3}(?:这|那|它|上述|上面|刚才|其中|同一))", re.I)
_DEFINES = re.compile(r"\b(?:means?|stands? for|denotes?|represents?|refers? to|counts? as|defined as|"
                      r"units? (?:is|are)|measured in)\b|代表|指的是|是指|表示|定义为|单位[为是]|算作|视为|按.{1,20}算", re.I)
_REVISED = re.compile(
    r"\b(?:skip|remove|dropped|abandon(?:ed)?|completed|finished|done|postpone|pause|hold off|disregard|forget|"
    r"on second thought|changed my mind)\b|去掉|做完|完成了|已完成|延期|暂停|暂缓|先不|不用|换个|不再|"
    + RETRACTION, re.I)
_PREVIOUS = re.compile(
    r"\b(?:this|that|it|these|those|the previous|the last)\b|上[一面]|前[一面]|刚才|[这那][个条项句次]", re.I)
_RISK = re.compile(
    r"\b(?:sudo|install|execute|run|grant|approve|allow|push|merge|publish|deploy|commit|"
    r"drop|delete|upload|erase|overwrite|transfer|send|charge|pay|refund)\b|"
    r"授权|运行|执行|安装|允许|批准|覆盖|写入|发送|公开|销毁|付款|退款|转账|合并", re.I)


def _eligible(group, sources):
    """Never add a fragment of a partly filtered, temporary or superseded turn."""
    from .mcp import _hidden, _temporary

    raw = sources[group[0]["source_id"]]["body"].strip()
    if (len(raw) > EXTRA or not raw or not raw.isprintable() or _hidden(raw) or _temporary(raw)
            or any(r.get(k) for r in group for k in (
                "turn_only", "paused_by", "restored_by", "reported_done", "corrects_turn",
                "restores", "slot", "subject", "conflict_with_turn", "review_turns",
                "memory_auto", "deferred", "memory_stream", "replaced_by"))):
        return False
    if any(r.get("memory_vote") == "less" or r.get("memory_match") == "less" for r in group):
        return False
    if any(r["state"] != "active" or r["category"] not in ("goal", "rule", "change") for r in group):
        return False
    return "".join(r["body"] for r in group).strip() == raw


def _verify(turns):
    return "\n[Verify " + ",".join(f"#{n}" for n in turns) + " against later edits. Keep limits. Never infer approval.]"


def _conflict(groups, chosen, review):
    """Only ask about two existing sources. Do not resolve conflicts here."""
    for n in sorted(chosen, reverse=True):
        if n in review:
            continue
        for r in groups[n]:
            other = r.get("conflict_with_turn")
            if other in chosen and other < n and not r.get("turn_only"):
                return [other, n]
    return []


def _shortlist(groups, sources, chosen, omitted, sizes, priorities):
    """Find a few missing work details, not arbitrary recent chatter."""
    ranks = _ranks(groups, priorities)
    # An omitted condition or prohibition always takes precedence over a
    # request it might qualify. Never supplement around a missing guard.
    protected = {n for n in omitted if priorities[n] >= 80 or ranks[n] >= 108}
    anchors, present, revised, uncertain = set(), set(), {}, set()
    first, original = min(chosen), min(groups)
    for n in chosen:
        present.add(sources[groups[n][0]["source_id"]]["body"].strip())
    for n in sorted(chosen, reverse=True)[:32]:
        if ranks[n] >= 80 or n == first:
            for row in groups[n]:
                anchors.update(_topics(row["body"]))
    # Use overlap only as a reason to withhold an optional quote. It must
    # never edit a stored rule or infer a replacement on its own.
    for n, group in groups.items():
        part = sources[group[0]["source_id"]]["body"][:512]
        edited = _CHANGE.search(part) or _REVISED.search(part)
        if edited and _PREVIOUS.search(part):
            uncertain.add(n - 1)
        if edited or _STOP.search(limit_text(part)):
            for term in _topics(part):
                revised[term] = n

    def admissible(seq, text):
        return (seq not in uncertain and sizes[seq] < EXTRA and text not in present
                and not _AUTHORITY.search(text)
                and not _RISK.search(text) and not _STATUS.match(text) and not risky(text)
                and not any(revised.get(t, 0) > seq for t in _topics(text))
                and _eligible(groups[seq], sources))

    ranked = []
    missing = set(omitted)
    for n in omitted:
        if sizes[n] >= EXTRA or (protected and n not in protected):
            continue
        text = sources[groups[n][0]["source_id"]]["body"].strip()
        limits = limit_text(text)
        guard = bool(_STOP.search(limits) or _LIMITS.search(limits))
        request = bool(_DIRECTED.search(text) or _REQUEST.search(text) or _GOAL.search(text)
                       or _INTENT.search(text) or limits != text)
        if (protected and not guard) or not (request or guard):
            continue
        if not request and (_PERSONAL.search(text) or _INCIDENTAL.search(text)
                            or _STATUS_DETAIL.search(text)):
            continue
        if not admissible(n, text):
            continue
        bundle = (n,)
        # "Those values ..." may depend on the definition directly before
        # it. Offer the two complete turns together, or neither.
        if _REFERS.search(text) and n - 1 in missing:
            prior = sources[groups[n - 1][0]["source_id"]]["body"].strip()
            if _DEFINES.search(prior[:512]):
                if not admissible(n - 1, prior):
                    continue
                bundle = (n - 1, n)
        overlap = len(set(_topics(text)).intersection(anchors))
        score = (int(n in protected), int(guard), len(bundle), min(overlap, 3),
                 int(request), int(n == original), n)
        ranked.append((score, bundle))
    return [bundle for _, bundle in nlargest(12, ranked)]


def augment(groups, sources, chosen, omitted, priorities, sizes, review, budget, notice_for):
    """Extend only the already planned packet, by at most EXTRA UTF-8 bytes.

    Keep the original budget and every original line. Recalculate the omission
    count when adding evidence. The fee-relevant delta includes the notice.
    """
    allowance = min(EXTRA, _LIMIT - budget)
    report = dict(base_budget=budget, limit=allowance, added_bytes=0, turns=[], check=[])
    detail = _conflict(groups, chosen, review)
    if not chosen or allowance < 64 or not (omitted or detail):
        return "", omitted, report
    candidates = _shortlist(groups, sources, chosen, omitted, sizes, priorities) if omitted else []
    added, cue, left = [], "", omitted
    old_size = len(notice_for(omitted).encode())
    if detail:
        hint = _verify(detail)
        if len(hint.encode()) <= allowance:
            cue = hint
            report.update(check=detail, added_bytes=len(hint.encode()))
    for bundle in candidates:
        proposal = sorted(set(added).union(bundle))
        if len(proposal) > MAX_TURNS or len(proposal) == len(added):
            continue
        ids = sorted(set(detail + proposal))
        hint = _verify(ids)
        remaining = [i for i in omitted if i not in proposal]
        delta = (len(hint.encode()) + sum(sizes[i] for i in proposal)
                 + len(notice_for(remaining).encode()) - old_size)
        if not 0 < delta <= allowance or len(hint.encode()) + sum(sizes[i] for i in proposal) > allowance:
            continue
        added, cue, left = proposal, hint, remaining
        report.update(check=ids, turns=added, added_bytes=delta)
        if len(added) == MAX_TURNS:
            break
    return cue, left, report
