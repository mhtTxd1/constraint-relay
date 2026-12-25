"""Resolve narrow output-format edits against active user excerpts."""
from __future__ import annotations

import re


_FORMAT = (r"pdf|markdown|md|docx|pptx|xlsx|csv|tsv|jsonl?|xml|ya?ml|html|"
           r"txt|rtf|odt|png|jpe?g|svg|webp")
_MENTION = re.compile(rf"(?<![a-z0-9_.-])(?:{_FORMAT})(?![a-z0-9_-])", re.I)
_END = r"[。.!！]?"

# Only a complete, single assignment can supply a subject. Preserve the
# original spelling and case, including when a later edit changes languages.
_EN_LABEL = r"(?:(?:delivery|deliverable|export|output|report|file|document|response) )?format"
_ASSIGNMENT = re.compile(
    r"(?:请|还要|please )?"
    r"(?P<label>(?:交付|导出|输出|报告|订单|文件|文档|报表|结果|回复)?格式|导出|输出|"
    rf"{_EN_LABEL}|export|output|deliver)"
    r"(?:\s*(?:使用|采用|设为|为|用|成|[:：])\s*|\s+(?:(?:as|in|is|uses?)\s+)?)"
    rf"(?:{_FORMAT})(?:\s*就行)?{_END}", re.I)
_USE_AS = re.compile(
    rf"(?:please )?use (?:{_FORMAT}) (?:as|for) (?:the )?(?P<label>{_EN_LABEL}){_END}", re.I)
_IMPLICIT = re.compile(
    r"(?:(?:算了[，,]?\s*)?(?:还是(?:使用|用|改用|换成)|改用|换成|改成|改为)\s*|算了[，,]?\s*用\s*|"
    r"(?:actually|instead|on second thought),?\s+(?:let['’]s )?"
    r"(?:use|make it|make that|switch to|go with)\s+|switch to\s+|(?:please )?(?:use )?(?=\w+\s+instead\b))"
    rf"(?P<value>{_FORMAT})(?:\s*(?:吧|就行)|\s+instead)?{_END}", re.I)
_EXPLICIT = re.compile(
    rf"(?:请?(?:把|将)\s*|(?:please )?(?:replace|change|switch from)\s+)(?P<old>{_FORMAT})"
    rf"(?:\s*(?:改成|改为|换成|替换为)\s*|\s+(?:with|to)\s+)(?P<value>{_FORMAT})"
    # Preserve existing edits with a trailing retention request. They can
    # replace a simple source, but cannot themselves be retired as simple.
    rf"(?P<keep>[，,]\s*(?:保留[\w ]+|[\w ]+仍然保留|keep [\w ]+))?{_END}", re.I)
_INSTEAD_OF = re.compile(rf"use (?P<value>{_FORMAT}) instead of (?P<old>{_FORMAT}){_END}", re.I)
_PROTECTED = re.compile(
    r"授权|许可|允许|批准|同意|可以|不得|不可|务必|严禁|禁止|不要|不许|必须|"
    r"\b(?:may|can|allow\w*|permission|authori[sz]\w*|approved?|never|must|only|do not|don't)\b", re.I)


def is_format(value):
    return _MENTION.fullmatch(value) is not None


def _edit(text):
    if len(text) > 160:
        return None
    return _IMPLICIT.fullmatch(text) or _EXPLICIT.fullmatch(text) or _INSTEAD_OF.fullmatch(text)


def _subject(row, change):
    if row.get("paused_by"):
        return None
    if change:
        if change.re is _EXPLICIT and change["keep"]:
            return None
        return row.get("subject")
    if row["category"] == "goal":
        assignment = _ASSIGNMENT.fullmatch(row["body"]) or _USE_AS.fullmatch(row["body"])
        if assignment:
            return {"turn": row["seq"], "quote": assignment["label"]}
    return None


def format_revision(active, row, sources, counts):
    """Return rows to retire, or None to leave non-format transitions alone."""
    text = row["body"]
    edit = _edit(text)
    if not edit:
        return None
    if row["turn_only"] or row["category"] in ("note", "rule") or _PROTECTED.search(text):
        return []
    if edit.re is _EXPLICIT and edit["keep"] and _MENTION.search(edit["keep"]):
        return []

    def standalone(r):
        return counts[r["seq"]] == 1 and sources[r["seq"]]["body"].strip() == r["body"]

    if not standalone(row):
        return []
    row["category"] = "change"
    old = edit["old"].casefold() if edit.re is not _IMPLICIT else None
    candidates = {}
    for prior in active:
        seq = prior["seq"]
        if (seq >= row["seq"] or prior["category"] not in ("goal", "change")
                or prior["turn_only"] or prior["slot"]):
            continue
        body = prior["body"]
        # An explicit change quotes both values. Only the destination is live.
        change = _edit(body) if prior["category"] == "change" else None
        live = change["value"] if change else body
        if not any(not old or m[0].casefold() == old for m in _MENTION.finditer(live)):
            continue
        if _PROTECTED.search(body):
            continue
        candidates[seq] = prior, change
        if len(candidates) > 4:
            return []  # Never present a truncated set as complete.
    if len(candidates) == 1:
        target, change = next(iter(candidates.values()))
        if standalone(target) and (subject := _subject(target, change)):
            row["subject"] = subject
            return [target]
    if candidates:
        row["review_turns"] = list(candidates)
    return []
