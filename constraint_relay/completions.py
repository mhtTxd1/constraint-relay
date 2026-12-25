"""Link explicit first-person reports to one ordinary user deliverable."""
from __future__ import annotations

import re

from .progress import _UNSAFE, _ZH_ADD, _task, _title, completion_subject, match_completion


_LIMIT = 180
_MAX_NAME = 64
_WINDOW = 128
_SELF = re.compile(r"^\s*i(?: |['’]ve )|我", re.I)
_PAST = r"finished|completed|wrapped up|added|fixed|built|implemented"
_EN = re.compile(
    rf"i(?: (?:already |just )?(did|wrote|took care of|{_PAST})|"
    rf"(?: have|['’]ve) (?:already |just )?(done|written|taken care of|{_PAST})) "
    r"(?:the |our )?([a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){0,8}?)(?: (?:by myself|myself|on my own))?"
    r"(?: and (?:checked|tested|verified) it(?: locally| on (?:desktop|mobile))?)?"
    r"(?:[;,.] *(?:that (?:job|one|task)(?:['’]s| is) done, *)?(?:so )?"
    r"(?P<close>no need to (?:redo it|do it again)|(?:please |you can )?"
    r"(?:mark (?:it|that) (?:as )?done|(?:mark|cross|check|tick|take) "
    r"(?:it|that)(?: one| task| item)? off(?: (?:the|our|my|your) list)?)))?[.!]?")
_NAME = r"[\u4e00-\u9fffa-z0-9]{2,32}?"
_ME = r"我(?:这边)?(?:已经|已|刚刚|刚)?(?:自己(?:已经|已)?)?"
_DONE = r"弄好|做好|做完|完成|搞定|处理好|处理完|写好|写完|加好|加完|加上|修好|修完|改好|改完"
_RESULT = r"(?:了?[，,]? *(?:也|还)?(?:测过|测完|验过|验完|测试过|验证过))?了"
_ZH = re.compile(
    rf"(?:({_NAME}) *(?:[这那](?:一?部分|一?块|一?项))?[，,]? *{_ME}({_DONE}){_RESULT}|"
    rf"{_ME}把 *({_NAME}) *({_DONE}){_RESULT}|{_ME}({_DONE})了 *({_NAME}))"
    r"(?:[，,；;。] *(?:请)?(?:[这那]一?项)?(?P<close>(?:可以)?(?:从(?:待办)?清单上?)?"
    r"(?:划掉|勾掉)[了吧]?|结了|不用你?再[做跟]了?))?[。！!]?")
_VAGUE = re.compile(r"\b(?:rest|remaining|other|section|stuff|piece|everything|portion|log|status)\b|"
                    r"[这那]|部分|剩下|其他|其它|日志|进度|状态|转述|引用|说过")
_MODIFIER = re.compile(r"^(?:(?:new|small|simple|little|basic|compact) |(?:一[个份项]|新|小)的?)")
# A condition can look like the location of an addition ("on request").
_CONDITION = re.compile(
    r"\b(?:upon|whenever|depending|following|as \w+ as|in case|"
    r"on (?:request|demand|condition|hold|release|success|failure)|each|every|any|other|remaining|too|"
    r"later|next(?! to\b)|future|upcoming|incoming|tomorrow|permitted|authorized)\b|"
    r"前提|之后|之前|后(?!台|端)|时(?!间|区|钟)|才|每|一旦|视情况|通过|获准|待定|备选|剩下|其他|其它|"
    r"下(?:次|周|月|个|一轮|版)|明天|也加")
# An action-specific report cannot discharge a different verb on the same object.
_WRITE = ("write", "draft", "complete", "写", "写好", "写完", "编写", "撰写", "完成")
_BUILD = ("build", "create", "develop", "implement")
_ACTIONS = {
    "wrote": _WRITE, "written": _WRITE, "写": _WRITE,
    "built": _BUILD, "implemented": _BUILD,
    "added": ("add",), "加": ("加", "添加", "增加", "加上"),
    "fixed": ("fix",), "修": ("修复",), "改": ("改", "修改", "更新"),
}
_OPERATIONS = ("run", "perform", "investigate", "refactor", "optimize", "排查", "分析", "重构", "优化", "暂时记录")
# With an explicit close, the user may name a control by the adjacent field
# ("invoice number button") or a display change by its requested result.
_BESIDE = re.compile(
    r"(?:please )?(?:add|put) (?:an? |the )?(?:copy )?(button|link|icon) (?:beside|next to) "
    r"(?:the )?([a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*){1,3}?)"
    r"(?: (?:on|in) (?:the )?(?:[a-z0-9-]+ ){0,3}(?:page|screen|panel|tab|dialog|form|menu|toolbar))?")
_DISPLAY = re.compile(rf"请?(?:帮我)?把{_NAME}(?:换成|设为|设置为)({_NAME})显示")
_SEPARATOR = re.compile(r"[\s-]+")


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
    from .redirects import _GUARD, _UNCERTAIN, _specific_name
    anchor = _MODIFIER.sub("", name)
    specific = _specific_name(anchor) if anchor.isascii() else len(anchor) >= 3
    if (not specific or len(name) > _MAX_NAME or _UNSAFE.search(name) or _VAGUE.search(name)
            or _GUARD.search(name) or _UNCERTAIN.search(name)):
        return None
    return name, verb, bool(m["close"])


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


def _matches(body, name, action, closed):
    """Require the named object within the requested action."""
    from .redirects import _GUARD, _UNCERTAIN, _requested_object
    text = body.casefold().rstrip("。.!！")
    if _GUARD.search(text) or _UNCERTAIN.search(text) or _CONDITION.search(text):
        return False
    verbs = _ACTIONS.get(action if action.isascii() else action[0], ())
    if closed and not _UNSAFE.search(text.removeprefix("please ")):
        if action.startswith("改") and (display := _DISPLAY.fullmatch(text)):
            return display[1] == name
        if (not verbs or "add" in verbs) and (placed := _BESIDE.fullmatch(text)):
            if name == f"{placed[2]} {placed[1]}":
                return True
    if task := _task(text):
        verb, titles = task
        if verb in _OPERATIONS or (verbs and verb not in verbs):
            return False
        if (name if verb != "add" else _title(name)) in titles:
            return True
        if not text.isascii():
            if add := _ZH_ADD.fullmatch(text):
                return add[3] == name and not (add[1] or "").endswith(("用户", "会员", "访客"))
            return re.sub(r"^(?:一[个份项张篇]|个)", "", titles[0]) == name
    elif verbs or _UNSAFE.search(text.removeprefix("please ")):
        return False
    # The direct-object grammar permits a small modifier or trailing location.
    # Use it only after testing the whole phrase for competing mentions.
    if not text.isascii():
        return False
    match = re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", text)
    return bool(match and _requested_object(text, match, "", True, False))


def _key(report):
    name, _, closed = report
    # Another control or proposed alternative by the same field vetoes a
    # shorthand. Separator variants compete but cannot win a literal match.
    if (closed and name.count(" ") >= 2 and name.endswith((" button", " link", " icon"))
            and _title(name) == name):
        name = name.rsplit(" ", 1)[0]
    return _title(_SEPARATOR.sub(" ", name))


def _index(mentions, row):
    text = _SEPARATOR.sub(" ", row["body"].casefold().rstrip("。.!！"))
    # Keep the same location aliases as progress._task for scoped additions.
    if text.isascii():
        text = _title(text)
    elif (add := _ZH_ADD.fullmatch(text)) and add[1]:
        text += f" {add[1]}{add[3]} {add[1]}的{add[3]}"
    for j in range(len(text) - 2):
        bucket = mentions.get(text[j:j + 3])
        if bucket is None or len(bucket) >= _WINDOW:
            continue
        # Oversized rows can only veto. Keep a bounded slice per hit so a
        # later namesake counts without rescanning a long row per report.
        if len(row["body"]) > _LIMIT:
            bucket.append((row, text[j:j + _MAX_NAME]))
        elif not bucket or bucket[-1][0] is not row:
            bucket.append((row, text))


def completed_after_restore(text, previous, restored):
    """Only a whole, unambiguous task may be closed after a restoration."""
    report = _report(text)
    parsed = (report[0], False) if report else completion_subject(text)
    if not parsed:
        return None
    candidate = restored.target(parsed[0], "complete", text)
    if not candidate or candidate.get("paused_by"):
        return None
    if report and not _matches(candidate["body"], *report):
        return None
    if match_completion(*parsed, previous) is candidate:
        return candidate
    return None


def link_completed(rows, by_seq, counts):
    """Annotate derived rows only. The full report can span a semicolon."""
    reports = {seq: report for seq, source in by_seq.items()
               if counts.get(seq) in (1, 2) and (report := _report(source["body"]))}
    if not reports:
        return
    from .redirects import _standalone
    resolved = {r["replaced_by"] for r in rows if r.get("replaced_by")}
    resolved.update(n for r in rows for n in r.get("review_turns", ()))
    # Exact completions run first. Index only the still-unresolved names.
    pending = {seq: _key(report) for seq, report in reports.items() if seq not in resolved}
    if not pending:
        return
    # Paused, conditional and compound namesakes can veto a match. Only a
    # standalone goal can win. Saturated buckets never forget a competitor.
    mentions = {key[:3]: [] for key in pending.values()}
    last_report = max(pending)
    for i, row in enumerate(rows):
        seq = row["seq"]
        if seq > last_report:
            break
        if seq not in reports:
            if not row.get("reported_done") and (row["state"] == "active" or row.get("replaced_by")):
                _index(mentions, row)
            continue
        if seq not in pending or (i and rows[i - 1]["seq"] == seq):
            continue
        group = rows[i:i + counts[seq]]
        if not _intact(group, by_seq[seq]):
            continue
        key = pending[seq]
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
                or not _matches(old["body"], *reports[seq])):
            continue
        old.update(state="retired", replaced_by=seq, repeated=False, closed_by_user=seq)
        row["reported_done"] = prior
        for part in group:
            part["category"] = "change"
