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
        # The caller can exclude a live prompt after reconciliation. A bare
        # spelling must not cite a turn absent from this particular handoff.
        if "corrects_turn" in row and row["corrects_turn"] not in groups:
            row.pop("corrects_turn")
            row.pop("review_turns", None)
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


# For an explicit change that could not safely retire a whole turn, a
# shared phrase is evidence for comparison only. Look at selected turns
# after packing, never pull more text in because of word overlap.
_WITHDRAWN = re.compile(
    r"^(?:(?:please )?(?:drop|cancel|scratch|discard|scrap|withdraw|take out|cut) "
    r"(?:the|that|my|our) (?P<en>[^.,;!?]{4,90})|"
    r"(?:the|that) (?P<subject>[^.,;!?]{4,72}) (?:is|are) (?:no longer wanted|off (?:our|the) (?:list|plan))|"
    r"(?:请|先|把|之前的|原来的)?(?:撤掉|取消|撤回|作废)(?P<after>[^。！？，；]{2,36})|"
    r"(?P<before>[^。！？，；]{2,36})(?:取消|撤掉|作废))", re.I)
_NON_DIRECT = re.compile(
    r"[\x60\"“”「」<>?？]|不|未|没|别|假如|要是|除非|如果|暂时|示例|举例|建议|授权|条件|等我|是否|原话|的话|有人说|他说|她说|据说|转述|"
    r"\b(?:if|unless|maybe|until|temporarily|don['’]t|not|never|might|example|quote|said|says|proposed|permission|approval)\b", re.I)
_GENERAL = frozenset("previous original entire entirely altogether completely whole idea requirement "
                     "request feature instead earlier please that change plan with about from only project section "
                     "要求 任务 提议 之前 先前 原来 原先 这个 那个 整个 这条 那条 一起 取消 方案 改动 这项 那项 项目 功能".split())


def _anchors(text):
    words = re.findall(r"[a-z]{4,}", text.casefold())
    names = re.findall(r"(?=([\u4e00-\u9fff]{2}))", text)
    return (set(words) | set(names)) - _GENERAL


def suggest_comparison(groups, chosen, rows, sources):
    """Suggest one comparison. Ignore turns that are only partly represented."""
    recent = sorted(chosen)[-48:]
    texts = {}
    for i in recent:
        group = groups[i]
        if any(r.get("turn_only") or r.get("paused_by") for r in group):
            continue
        original = sources[group[0]["source_id"]]["body"].strip()
        if len(original) <= 360 and original == "".join(r["body"] for r in group).strip():
            texts[i] = original
    resolved = None
    for seq in reversed(texts):
        text = texts[seq]
        cue = _WITHDRAWN.match(text)
        if not cue or _NON_DIRECT.search(text) or _SKIP.search(text):
            continue
        if resolved is None:
            resolved = {r["replaced_by"] for r in rows if r.get("replaced_by")}
        if seq in resolved or any(r.get("review_turns") or r.get("slot") or r.get("restores")
                                  or r.get("reported_done") for r in groups[seq]):
            continue
        terms = _anchors(cue[cue.lastgroup])
        if not terms:
            continue
        prior = []
        for earlier, old in texts.items():
            if earlier >= seq:
                break
            if _NON_DIRECT.search(old) or _SKIP.search(old):
                continue
            overlap = terms & _anchors(old)
            if len(overlap) >= 2 or any(len(t) >= 5 or not t.isascii() for t in overlap):
                prior.append(earlier)
        if 1 <= len(prior) <= 3:
            return seq, prior
    return None


def host_check(groups, chosen, available, comparison=None):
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
    if not candidates and comparison:
        candidates.append(comparison)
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
