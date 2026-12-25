"""Ask the active host to compare existing excerpts. No outbound calls or writes."""
from __future__ import annotations

from collections import deque
import re

from .revisions import is_format


# Cover terse changes to tool or framework choices without guessing which
# technology is interchangeable with which. A link has no retirement power.
_TOOL = r"[a-zA-Z][a-zA-Z0-9._+#-]{1,30}"
_SWITCH = re.compile(
    rf"(?:(?:算了[，, ]*)?(?:还是(?:用|使用|改用|换成)|改用|换成)\s*"
    rf"(?P<zh>{_TOOL})\s*(?:吧|就行)?|"
    rf"(?:(?:actually|instead|on second thought),? (?:use|switch to|go with) |switch to |"
    rf"use (?=\S+ instead))(?P<en>{_TOOL})(?: instead)?)[。！!.]?", re.I)
_TOOL_USE = re.compile(rf"(?:使用|采用|用|换成|\buse |\busing |\bswitch to )\s*({_TOOL})", re.I)
_SKIP = re.compile(
    r"推送|发布|提交|部署|删除|批准|权限|授权|允许|不准|不要|确认|仅限|如果|"
    r"\b(?:push|publish|deploy|delete|remove|commit|approve|permission|allow|may|only|if)\b", re.I)


def link_choices(groups):
    """Compare recent active single statements only. Never change quote selection."""
    recent = deque(maxlen=5)
    for seq, group in groups.items():
        if len(group) != 1:
            continue
        row = group[0]
        if (row["category"] not in ("goal", "change") or row.get("paused_by") or row.get("slot")
                or row.get("turn_only") or row.get("reported_done") or row.get("subject")):
            continue
        text = row["body"]
        if len(text) > 160 or _SKIP.search(text):
            continue
        match = _SWITCH.fullmatch(text)
        if match and not row.get("review_turns"):
            new = (match["zh"] or match["en"]).rstrip(".")
            if not is_format(new):
                turns = [i for i in recent if seq - i <= 8]
                if 0 < len(turns) <= 4:
                    row["review_turns"] = turns
                    row["category"] = "change"
                    row["priority"] = max(row["priority"], 110)
        if any(not is_format(x[1].rstrip(".")) for x in _TOOL_USE.finditer(text)):
            recent.append(seq)


def host_check(groups, chosen, available):
    """Only use spare bytes. Never send an ambiguous comparison with holes."""
    candidates = []
    for seq in sorted(chosen, reverse=True):
        for row in groups[seq]:
            older = row.get("review_turns")
            if (older and len(older) <= 4 and
                    all(isinstance(n, int) and n < seq and n in chosen for n in older)):
                candidates.append((seq, older))
                break
        if len(candidates) == 3:
            break
    for n, prior in candidates:
        short = f"\n[Check scope: #{n} vs " + ", ".join(f"#{i}" for i in prior) + ". No guessing.]"
        if len(short.encode()) <= available:
            fallback = short, [n]
            break
    else:
        fallback = "", []
    while candidates:
        links = "; ".join(f"#{n} vs " + ", ".join(f"#{i}" for i in prior)
                          for n, prior in candidates)
        check = (f"\n[Scope review: {links}. Compare scope silently. Apply a change only to "
                 "a clear target. Preserve unrelated work and limits. If unclear, defer that choice.]")
        if len(check.encode()) <= available:
            return check, [n for n, _ in candidates]
        candidates.pop()
    return fallback
