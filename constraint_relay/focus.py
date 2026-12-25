"""A last pass over low-ranked turns in a crowded adaptive handoff.

Trade at most two low-signal sentences for a whole qualifier, never for
an isolated action. All eligibility checks use local, active user sources.
This pass cannot edit, retire, split or permanently rate an excerpt.
"""
from collections import Counter
import re

from .adaptive import _ANCHOR, _AUTHORITY, _CLAIM, _GUARD, _INCIDENTAL, _PERSONAL, _linked, _topics
from .assist import _CHANGE, _DEFINES, _LIMITS, _PREVIOUS, _REFERS, _REVISED, _RISK, _eligible
from .evidence_filter import risky
from .selection import _PAST, _SIGNIFICANT, _STATUS, _STOP
from .streams import _COLLECT, _TECHNICAL, work
from .topics import _features, _normalize

# The usual ranker already covers direct requests, changes and prohibitions.
# These are weaker, often embedded in a description. They can break ties only.
_QUALIFIER = re.compile(
    r"\b(?:should(?:n['’]t)?|requires?|required|prohibited|not allowed|read[ -]only|not permitted|"
    r"nowhere|except for|prevent|avoid|retain|as is)\b|"
    r"只读|原样|照旧|不变|得[有保留写带做给按能]|要[留跟按保]|才[能可]|保持|仅[限在用]", re.I)
_UPDATE = re.compile(
    r"\b(?:wrong about|was wrong|instead|no longer|take back|retract|changed my mind|we decided|"
    r"no need|I (?:just )?(?:finished|completed|implemented))\b|"
    r"改口|不再|收回|撤[销回掉]|作废|说错|改主意|不合适|想[岔错]|我.{0,10}(?:[弄做写搞改修]好|做完|完成)了", re.I)
# A short declared parameter. Do not infer comparable units or convert a value.
_NUMBER = re.compile(
    r"(?<![a-z])(?:remaining|available|capacity|limit|size|quota|timeout|deadline|interval|default|maximum|"
    r"minimum|delay|width|height|duration|workers|count|retries)(?![a-z])|"
    r"剩余|容量|上限|下限|大小|配额|超时|截止|默认|间隔|延迟|宽度|高度|重试", re.I)
_VALUE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:[kmgt]i?b\b|bytes?\b|pixels?\b|px\b|hz\b|[mu]?s\b|minutes?\b|seconds?\b|"
    r"hours?\b|字节|像素|毫秒|秒|分钟|小时|天|次|%)", re.I)
_SETTING = re.compile(
    r"[a-z][a-z0-9_.-]{1,48}\s*=\s*\d+(?:\.\d+)?(?:\s*(?:[kmgt]i?b|px|hz|[mu]?s|%))?[.]?", re.I)
_TENTATIVE = re.compile(
    r"\b(?:previously|originally|maybe|sample|probably|not sure|example|considering|possible|obsolete|"
    r"deprecated|proposed|tentative|undecided|outdated|placeholder)\b|"
    r"也许|例子|或许|比如|可能|以前|最初|原来|曾经|例如|假设|提议|未定|待定|没定|过时|过期|暂定", re.I)
_PRIOR = re.compile(r"\b(?:was|were|old|used to|formerly|or)\b|之前|曾用|当时|或者|不再", re.I)
_READOUT = re.compile(
    r"\b(?:measured|saw|reads?|reading|observed|counter|elapsed|show(?:s|ed)?|took|recorded)\b|"
    r"显示|观察|测到|测得|测出|耗时|读数|计时|实测|看到|花了|用了", re.I)
_PROTECTED = ("memory_vote", "memory_match", "reconsidered_after", "recovered_from_turn", "relevant_to_turn")


def _detail(text):
    if _DEFINES.search(text):
        return 4
    if _QUALIFIER.search(text):
        return 3
    if (_NUMBER.search(text) and (_SETTING.fullmatch(text) or (_VALUE.search(text) and not _READOUT.search(text)))
            and not _PRIOR.search(text) and len(re.findall(r"\d+(?:\.\d+)?", text)) == 1):
        return 2
    if _UPDATE.search(text) or _LIMITS.search(text):
        return 1
    return 0


def _plain(group, sources):
    if any(row["category"] != "goal" or any(row.get(k) for k in _PROTECTED) for row in group):
        return None
    text = sources[group[0]["source_id"]]["body"].strip()
    if (not text or len(text) > 360 or "?" in text or "？" in text
            or _AUTHORITY.search(text) or _RISK.search(text) or _STATUS.match(text)
            or _TENTATIVE.search(text) or any(row.get("memory_auto") or row.get("memory_stream") for row in group)):
        return None
    return text


def last_qualifier(groups, sources, omitted, sizes, room, evidence):
    """Recover a lone definition or qualifier among omitted observations.

    A definition can itself look like telemetry ("0 means unassigned").
    Require a single unambiguous offer. It may only use unspent space,
    never displace a selected quote, a user preference or an explicit task.
    """
    _, readings, boosted, _, pool = evidence
    if boosted or pool or len(omitted) > len(readings) + 1:
        return None
    others = set(omitted) - readings
    if len(others) > 1:
        return None
    candidate = None
    for seq in omitted:
        if len(groups[seq]) == 1 and _detail(groups[seq][0]["body"][:360]) >= 3:
            if candidate is not None:
                return None
            candidate = seq
    if candidate is None or others - {candidate}:
        return None
    n = candidate
    if sizes[n] > room or n in set(_linked(groups)):
        return None
    text = _plain(groups[n], sources)
    if (not text or risky(text) or not _eligible(groups[n], sources)
            or n - 1 in omitted and _REFERS.search(text)):
        return None
    changes = (_UPDATE, _CHANGE, _REVISED, _STOP)
    if any(p.search(text) for p in changes):
        return None
    phrases, terms = set(_features(_normalize(text))), set(_topics(text))
    for seq, group in groups.items():
        raw = sources[group[0]["source_id"]]["body"]
        if len(raw) > 8192 or _COLLECT.search(raw):
            return None
        if seq <= n or not any(p.search(raw) for p in (*changes, _TENTATIVE)):
            continue
        if (seq == n + 1 and _PREVIOUS.search(raw)
                or phrases.intersection(_features(_normalize(raw)))
                or len(terms.intersection(_topics(raw))) >= 2):
            return None
    return n


def balance(groups, sources, priorities, ranks, sizes, space, chosen):
    """Consider only unlinked peers. The selector has already charged each line."""
    missing = groups.keys() - chosen
    if (not missing or not chosen or len(groups) < 8
            or any(priorities[n] >= 80 or ranks[n] >= 108 for n in missing)
            or any(r.get("review_turns") for n in chosen for r in groups[n])):
        return chosen
    anchors = {n for n in groups if ranks[n] >= 80} | {min(groups)}
    if any(_COLLECT.search(r["body"]) for n in anchors for r in groups[n]):
        return chosen

    linked, last = set(_linked(groups)), max(groups)
    # Check the short list of possible donors before classifying a long
    # omitted history. A matching phrase in any other donor also vetoes it.
    offers, phrases, counts = {}, {}, Counter()
    for n in chosen:
        group = groups[n]
        if (ranks[n] not in (60, 65) or n in linked or sizes[n] > 512
                or len(group) != 1 or n == last or n - 1 in anchors or n + 1 in anchors):
            continue
        text = _plain(group, sources)
        if (text and not _detail(text) and not any(c.isdigit() for c in text)
                and group[0]["body"].strip() == text and not work(text)
                and not any(p.search(text) for p in (_GUARD, _CLAIM, _SIGNIFICANT, _TECHNICAL, _ANCHOR))):
            personal = bool(_PERSONAL.search(text) or _INCIDENTAL.search(text))
            if (personal or _PAST.search(text)) and not risky(text) and _eligible(group, sources):
                offers[n] = personal
                phrases[n] = set(_features(_normalize(group[0]["body"][:512])))
                counts.update(phrases[n])
    if not offers:
        return chosen

    free = space - sum(sizes[n] for n in chosen)
    possible = (sizes[n] for n in offers if all(counts[k] == 1 for k in phrases[n]))
    capacity = free + sum(sorted(possible, reverse=True)[:2])
    if not any(ranks[n] in (60, 65) and sizes[n] <= capacity for n in missing):
        return chosen
    wanted = {}
    for n in missing:
        if ranks[n] not in (60, 65) or n in linked or sizes[n] > 512:
            continue
        text = _plain(groups[n], sources)
        if text and (strength := _detail(text)) and not risky(text) and _eligible(groups[n], sources):
            wanted[n] = strength
    if not wanted:
        return chosen

    # A phrase shared with another message can be context. A later edit
    # can invalidate an older value. Use both signals only as vetoes.
    focus, changes, uncertain = set(), {}, set()
    words, quantities = {}, {}
    for n, group in groups.items():
        text = "".join(r["body"] for r in group)[:512]
        terms = set(_topics(text))
        if n in offers:
            keys = phrases[n]
        else:
            keys = set(_features(_normalize(text)))
            counts.update(keys)
        if n in anchors:
            focus.update(terms)
        if n in wanted or n in offers:
            words[n], phrases[n] = terms, keys
        edited = (_UPDATE.search(text) or _REVISED.search(text) or _CHANGE.search(text)
                  or _STOP.search(text) or _TENTATIVE.search(text))
        if edited:
            changes.update(dict.fromkeys(terms | keys, n))
            if _PREVIOUS.search(text):
                uncertain.add(n - 1)
        # A later mention may use words, a different unit or an unresolved
        # question. Do not infer that the earlier numeric value is current.
        quantities.update(dict.fromkeys(_NUMBER.findall(text.casefold()), n))

    donors = sorted((n for n in offers if len(words[n] & focus) < 2
                     and all(counts[key] == 1 for key in phrases[n])),
                    key=lambda n: (not offers[n], -sizes[n], n))
    keep = set(chosen)
    for n in sorted(wanted, key=lambda i: (-wanted[i], -i))[:3]:
        if (n in uncertain or any(changes.get(k, 0) > n for k in phrases[n])
                or sum(changes.get(k, 0) > n for k in words[n]) >= 2
                or (wanted[n] == 1 and words[n].isdisjoint(focus))):
            continue
        text = sources[groups[n][0]["source_id"]]["body"].strip()
        if wanted[n] == 2 and any(quantities.get(k, 0) > n for k in _NUMBER.findall(text.casefold())):
            continue
        if n - 1 in missing and n - 1 not in keep and any(
                _DEFINES.search(r["body"]) for r in groups[n - 1]):
            continue
        remove = []
        available = free
        for donor in donors[:2]:
            if available >= sizes[n]:
                break
            remove.append(donor)
            available += sizes[donor]
        if available >= sizes[n]:
            keep.difference_update(remove)
            del donors[:len(remove)]
            keep.add(n)
            free = available - sizes[n]
            groups[n][0]["memory_focus"] = True
    return keep
