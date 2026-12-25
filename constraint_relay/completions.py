"""Link explicit first-person reports to one ordinary user deliverable."""
from __future__ import annotations

import re

from .progress import _UNSAFE, _ZH_ADD, _task, _title
from .redirects import _GUARD, _UNCERTAIN, _requested_object, _specific_name, _standalone


_LIMIT = 180
_WINDOW = 128
_SELF = re.compile(r"\b(?:myself|on my own)\b|自己", re.I)
_EN = re.compile(
    r"i(?: (?:already )?(did|finished|completed|wrote)|"
    r"(?: have|['’]ve) (?:already )?(done|finished|completed|written)) "
    r"(?:the |our )?([a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,8}) (?:myself|on my own)"
    r"(?:[;,.] *(?:so )?(?:please )?(?:mark|cross|check|tick|take) "
    r"(?:it|that)(?: one| task| item)? off(?: (?:the|our|my) list)?)?[.!]?")
_NAME = r"[\u4e00-\u9fffa-z0-9]{2,32}?"
_ME = r"我(?:已经|已)?自己(?:已经|已)?"
_DONE = r"弄好|做好|做完|完成|搞定|处理好|写好|写完"
_ZH = re.compile(
    rf"(?:({_NAME}) *(?:[这那](?:一?部分|一?块|一?项))?[，,]? *{_ME}({_DONE})了|"
    rf"{_ME}把({_NAME})({_DONE})了|{_ME}({_DONE})了({_NAME}))"
    r"(?:[，,；;。] *(?:请)?(?:从(?:待办)?清单上?)?划掉吧?)?[。！!]?")
_VAGUE = re.compile(r"\b(?:rest|remaining|other|section|stuff|piece|everything|portion|log|status)\b|"
                    r"[这那]|部分|剩下|其他|其它|日志|进度|状态|转述|引用|说过")
_MODIFIER = re.compile(r"^(?:(?:new|small|simple|little|basic|compact) |(?:一[个份项]|新|小)的?)")
# A condition can look like the location of an addition ("on request").
_CONDITION = re.compile(
    r"\b(?:upon|whenever|depending|following|as \w+ as|on (?:request|demand|condition)|"
    r"each|every|permitted|authorized)\b|前提|之后|之前|后(?!台|端)|时(?!间|区|钟)|才|每次|一旦|视情况|通过|获准")


def _report(text):
    if len(text) > _LIMIT or not _SELF.search(text):
        return None
    text = text.strip().casefold()
    if m := _EN.fullmatch(text):
        name, verb = m[3], m[1] or m[2]
    elif m := _ZH.fullmatch(text):
        name, verb = m[1] or m[3] or m[6], m[2] or m[4] or m[5]
    else:
        return None
    anchor = _MODIFIER.sub("", name)
    specific = _specific_name(anchor) if anchor.isascii() else len(anchor) >= 3
    if (not specific or len(name) > 64 or _UNSAFE.search(name) or _VAGUE.search(name)
            or _GUARD.search(name) or _UNCERTAIN.search(name)):
        return None
    return name, verb.startswith(("wr", "写"))


def _intact(group, source):
    """Check the source itself as well as every surviving excerpt."""
    if len(source["body"]) > _LIMIT or source.get("role", "user") != "user":
        return False
    text = source["body"].strip()
    for row in group:
        if (row["state"] != "active" or row["category"] not in ("goal", "change")
                or row.get("role", "user") != "user" or row.get("kind", "request") != "request"
                or row.get("slot") or row.get("turn_only") or row.get("paused_by")
                or row.get("reported_done") or row.get("review_turns") or row.get("restored_by")
                or row.get("subject") or row.get("corrects_turn") or row.get("restores")
                or not text.startswith(row["body"])):
            return False
        text = text[len(row["body"]):].lstrip()
    return not text


def _matches(body, name, written):
    """Require the named object, not a noun elsewhere in the request."""
    text = body.casefold().rstrip("。.!！")
    if _GUARD.search(text) or _UNCERTAIN.search(text) or _CONDITION.search(text):
        return False
    if task := _task(text):
        verb, titles = task
        if written and verb not in ("write", "draft", "complete", "写", "写好", "写完", "编写", "撰写", "完成"):
            return False
        if (name if verb != "add" else _title(name)) in titles:
            return True
        if not text.isascii():
            if add := _ZH_ADD.fullmatch(text):
                return add[3] == name
            return re.sub(r"^(?:一[个份项张篇]|个)", "", titles[0]) == name
    elif written or _UNSAFE.search(text.removeprefix("please ")):
        return False
    # The direct-object grammar permits a small modifier or trailing location.
    # Use it only after testing the whole phrase for competing mentions.
    if not text.isascii():
        return False
    match = re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", text)
    return bool(match and _requested_object(text, match, "", True, False))


def _index(mentions, row):
    text = row["body"].casefold().rstrip("。.!！")
    # Keep the same location aliases as progress._task for scoped additions.
    if text.isascii():
        text = _title(text)
    elif (add := _ZH_ADD.fullmatch(text)) and add[1]:
        text += f" {add[1]}{add[3]} {add[1]}的{add[3]}"
    for j in range(len(text) - 2):
        bucket = mentions.get(text[j:j + 3])
        if bucket is not None and len(bucket) < _WINDOW and (not bucket or bucket[-1][0] is not row):
            bucket.append((row, text))


def link_completed(rows, by_seq, counts):
    """Annotate derived rows only. The full report can span a semicolon."""
    reports = {seq: report for seq, source in by_seq.items()
               if counts.get(seq) in (1, 2) and (report := _report(source["body"]))}
    if not reports:
        return
    resolved = {r["replaced_by"] for r in rows if r.get("replaced_by")}
    resolved.update(n for r in rows for n in r.get("review_turns", ()))
    # Paused, conditional and compound namesakes can veto a match. Only a
    # standalone goal can win. Saturated buckets never forget a competitor.
    mentions = {_title(name)[:3]: [] for name, _ in reports.values()}
    last_report = max(reports)
    for i, row in enumerate(rows):
        seq = row["seq"]
        if seq > last_report:
            break
        if seq not in reports:
            if row["category"] in ("goal", "rule") and len(row["body"]) <= _LIMIT:
                _index(mentions, row)
            continue
        if seq in resolved or (i and rows[i - 1]["seq"] == seq):
            continue
        group = rows[i:i + counts[seq]]
        if not _intact(group, by_seq[seq]):
            continue
        name, written = reports[seq]
        key = _title(name)
        bucket = mentions[key[:3]]
        if len(bucket) >= _WINDOW:
            continue
        found = [r for r, text in bucket if key in text and
                 (r["state"] == "active" or (r.get("replaced_by") or 0) >= seq)]
        if len(found) != 1:
            continue
        old = found[0]
        prior = old["seq"]
        if (not 0 < seq - prior <= _WINDOW or counts[prior] != 1 or prior in resolved
                or not _intact([old], by_seq[prior]) or not _standalone([old], old["body"])
                or not _matches(old["body"], name, written)):
            continue
        old.update(state="retired", replaced_by=seq, repeated=False, closed_by_user=seq)
        row["reported_done"] = prior
        for part in group:
            part["category"] = "change"
