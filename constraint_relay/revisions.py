"""Resolve narrow output-format edits against active user excerpts."""
from __future__ import annotations

import re


_FORMAT = (r"pdf|markdown|md|docx|pptx|xlsx|csv|tsv|jsonl?|xml|ya?ml|html|"
           r"txt|rtf|odt|png|jpe?g|svg|webp")
_MENTION = re.compile(rf"(?<![a-z0-9_.-])(?:{_FORMAT})(?![a-z0-9_-])", re.I)
_END = r"[。.!！]?"

# Only a complete, single assignment can supply a subject. Preserve the
# original spelling and case, including when a later edit changes languages.
_ZH_ITEM = r"报表|报告|存档|归档|订单|摘要|清单|发票|图表|文档|附件|日志|备份"
_EN_ITEM = r"report|archive|summary|invoice|chart|document|attachment|log|backup"
_ZH_LABEL = rf"(?:(?:{_ZH_ITEM})(?:导出|输出)?|交付|导出|输出|文件|结果|回复)?格式"
_EN_LABEL = rf"(?:(?:(?:{_EN_ITEM})(?: export| output)?|delivery|deliverable|export|output|file|response) )?format"
_ASSIGNMENT = re.compile(
    rf"(?:请|还要|please |the )?(?P<label>{_ZH_LABEL}|导出|输出|{_EN_LABEL}|export|output|deliver)"
    r"(?:\s*(?:使用|采用|设为|为|用|成|[:：])\s*|\s+(?:(?:as|in|is|uses?)\s+)?)"
    rf"(?:{_FORMAT})(?:\s*就行)?{_END}", re.I)
_ZH_EXPORT = re.compile(
    rf"请?(?:把|将)?(?P<label>(?:{_ZH_ITEM})(?:的格式)?)(?:也要|也)?\s*"
    rf"(?:导出(?:为|成)?|输出(?:为|成)?|使用|采用|用|[:：])\s*(?:{_FORMAT}){_END}", re.I)
_EN_EXPORT = re.compile(
    rf"(?:please )?(?:export|output|deliver) (?:the )?(?P<label>{_EN_ITEM}) (?:as|in|to) (?:{_FORMAT}){_END}", re.I)
_EN_ITEM_FORMAT = re.compile(
    rf"(?:the )?(?P<label>(?:{_EN_ITEM})(?: export| output)?)(?:\s*:\s*| (?:uses|is|as|in) )(?:{_FORMAT}){_END}", re.I)
_USE_AS = re.compile(
    rf"(?:please )?use (?:{_FORMAT}) (?:as|for) (?:the )?(?P<label>{_EN_LABEL}|{_EN_ITEM}){_END}", re.I)
_ASSIGNMENTS = (_ASSIGNMENT, _ZH_EXPORT, _EN_EXPORT, _EN_ITEM_FORMAT, _USE_AS)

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

# A closed noun list keeps coordination, conditions and authority out of the
# target. "Only" is allowed exclusively in these complete, scoped edits.
_ZH_TARGET = rf"{_ZH_LABEL}|(?:{_ZH_ITEM})(?:的格式)?|导出|输出"
_EN_TARGET = rf"{_EN_LABEL}|(?:{_EN_ITEM})(?: export| output)?|export|output|deliver"
_EN_RETAIN = (
    rf"(?:(?:,? (?:and |but )?(?:keep|leave)|,? (?:while )?(?:keeping|leaving)|[;.]\s*(?:keep|leave)) "
    rf"(?:the )?(?P<keep>{_EN_TARGET}) (?:unchanged|as is|(?:as|in) (?P<held>{_FORMAT})))?")
_ZH_EDIT = re.compile(
    rf"请?(?:只|仅)?(?:把|将)?\s*(?P<label>{_ZH_TARGET})\s*(?:[从的]\s*(?P<old>{_FORMAT})\s*)?"
    rf"(?:还是)?(?:改成|改为|改用|换成|换为|替换为|改回|换回|恢复为)\s*(?P<value>{_FORMAT})"
    rf"(?:[，,；。]\s*(?P<keep>{_ZH_TARGET})(?:保持不变|不变|照旧|"
    rf"(?:仍然?用|仍为|仍是|继续用|保持)\s*(?P<held>{_FORMAT})))?{_END}", re.I)
_EN_EDIT = re.compile(
    rf"(?:actually,? )?(?:please )?(?:only |just )?(?:change|switch|set|revert) (?:only |just )?(?:the )?"
    rf"(?P<label>{_EN_TARGET})(?: from (?P<old>{_FORMAT}))? (?:back )?to (?P<value>{_FORMAT})(?: instead)?"
    rf"{_EN_RETAIN}{_END}", re.I)
_EN_FOR = re.compile(
    rf"(?:please )?(?:switch (?:back )?to|use(?= \w+ for .+ instead[.!]?$)) (?P<value>{_FORMAT}) "
    rf"for (?:only )?(?:the )?(?P<label>{_EN_TARGET})(?: instead)?{_END}", re.I)
_ITEM_LABEL = re.compile(
    rf"({_EN_ITEM})(?: export| output)?(?: format)?|({_ZH_ITEM})(?:导出|输出|的)?(?:格式)?")
_PROTECTED = re.compile(
    r"授权|许可|允许|批准|审批|同意|确认|可以|不得|不可|务必|严禁|禁止|不要|不许|必须|如果|除非|"
    r"\b(?:may|can|allow\w*|permission|authori[sz]\w*|approved?|approval|never|must|only|"
    r"do not|don't|not|if|unless|until|when|without)\b", re.I)
# Protect the replacement itself, not a later "keep JSON output" clause
# attached to an unrelated edit. An unsupported named edit must not fall
# through to loose word replacement just because its new value is unknown.
_REPLACE_PREFIX = re.compile(
    r"(?:把|将|replace(?=\s))\s*([\w.-]{2,30})(?:\s*(?:改成|改为|换成|替换为)|\s+with)\s*", re.I)
_NAMED = re.compile(rf"{_ZH_TARGET}|\b(?:{_EN_TARGET})\b", re.I)
_FORMAT_WORD = re.compile(r"\bformat\b|格式", re.I)
_EDIT_SCOPE = re.compile(r"\b(?:format|change|switch|edit|alter)\b|格式|更改|改动|修改", re.I)


def is_format(value):
    return _MENTION.fullmatch(value) is not None


def _edit(text):
    if len(text) > 160:
        return None
    return (_IMPLICIT.fullmatch(text) or _EXPLICIT.fullmatch(text) or _INSTEAD_OF.fullmatch(text)
            or _ZH_EDIT.fullmatch(text) or _EN_EDIT.fullmatch(text) or _EN_FOR.fullmatch(text))


def _subject(row, change, edit):
    if change:
        if change.groupdict().get("keep"):
            # A reversal may repeat the very same scope marker. Never
            # discard an independent request such as "keep the headings".
            if (change.re not in (_ZH_EDIT, _EN_EDIT) or edit.re is not change.re
                    or not edit["keep"] or change["keep"].casefold() != edit["keep"].casefold()
                    or change["held"] != edit["held"]):
                return None
        return row.get("subject")
    if row["category"] == "goal" and len(row["body"]) <= 160:
        for pattern in _ASSIGNMENTS:
            if assignment := pattern.fullmatch(row["body"]):
                return {"turn": row["seq"], "quote": assignment["label"]}
    return None


def _item(label):
    # Bare deliverable names compete with all their known format labels.
    name = label.casefold()
    match = _ITEM_LABEL.fullmatch(name)
    return (match[1] or match[2]) if match else name


def _turn_edit(text, source, count):
    if count == 1:
        edit = _edit(text)
        return edit if edit and source.strip() == text else None
    # A semicolon or full stop may split "leave X unchanged" from its
    # edit. Match the whole turn once and preserve both original spans.
    if count == 2 and len(text) <= 160 and source.strip().startswith(text):
        pair = _edit(source.strip())
        if pair and pair.re in (_ZH_EDIT, _EN_EDIT) and pair["keep"]:
            return pair
    return None


def format_revision(active, row, sources, counts):
    """Return rows to retire, or None to leave non-format transitions alone."""
    text, seq = row["body"], row["seq"]
    edit = _turn_edit(text, sources[seq]["body"], counts[seq])
    if not edit:
        replacement = _REPLACE_PREFIX.match(text)
        if replacement and (_MENTION.match(text, replacement.end()) or _PROTECTED.search(text)
                            or (_NAMED.fullmatch(replacement[1]) and _MENTION.search(text))):
            return []
        return None
    fields = edit.groupdict()
    label, old, keep = fields.get("label"), fields.get("old"), fields.get("keep")
    if row["turn_only"] or row["category"] == "note":
        return []
    if not label and (row["category"] == "rule" or _PROTECTED.search(text)):
        return []
    if keep and (_MENTION.search(keep) or (label and _item(keep) in (_item(label), "format", "格式"))
                 or (not label and _FORMAT_WORD.search(keep))):
        return []

    row["category"] = "change"
    target_name = _item(label) if label else None
    held = fields.get("held")
    held_name = _item(keep) if held else None
    verified = False
    candidates = {}
    unresolved = set()
    # The turn counter is local to this replay. A complete scan that leaves
    # no match can skip that prefix next time for the same label and value.
    # A held value needs its own proof, so always search its full history.
    key = ("format", label and label.casefold(), old and old.casefold())
    start = 0 if held else counts.get(key, 0)
    for prior in reversed(active):
        seq = prior["seq"]
        if seq < start:
            break
        if seq >= row["seq"] or prior["category"] == "note":
            continue
        if prior.get("review_turns"):
            unresolved.update(prior["review_turns"])
        body = prior["body"]
        # An explicit change quotes both values. Only the destination is live.
        change = _edit(body) if prior["category"] == "change" else None
        live = change["value"] if change else body
        mention = _MENTION.search(live)
        if not mention:
            if (_EDIT_SCOPE.search(body) and (prior["category"] == "rule" or _PROTECTED.search(body))
                    and (_FORMAT_WORD.search(body) or (target_name in body.casefold() if label else _NAMED.search(body)))):
                return []
            continue
        standalone = counts[seq] == 1 and sources[seq]["body"].strip() == body
        subject = _subject(prior, change, edit) if standalone else None
        # A pause changes eligibility, never the name a row competes under.
        origin = prior.get("subject") or subject
        if prior.get("paused_by"):
            subject = None
        if label:
            # A scoped change mentions both names, but only its edited
            # subject owns the live value. Retention clauses stay visible.
            if origin:
                name = _item(origin["quote"])
                if name == held_name:
                    if verified or not subject or mention[0].casefold() != held.casefold():
                        return []
                    verified = True
                if target_name != name:
                    if target_name in ("format", "格式"):
                        return []
                    continue
                if (label.casefold() != target_name
                        and origin["quote"].casefold() not in (target_name, label.casefold())):
                    return []
            elif target_name not in body.casefold():
                # A restriction such as "Only use CSV" need not name a file.
                if (prior["category"] == "rule" or _PROTECTED.search(body)
                        or (held_name and held_name in body.casefold())):
                    return []
                continue
        # Excluding a guard from the list of possible targets must not make
        # another assignment look unique. Never offer a guard for retirement.
        if (prior["category"] == "rule" or prior["slot"] or prior["turn_only"]
                or (_PROTECTED.search(body) and not (change and prior.get("subject")))):
            return []
        if old and not any(m[0].casefold() == old.casefold() for m in _MENTION.finditer(live)):
            if label:
                return []  # Conflicting live values for a named target.
            continue
        candidates[seq] = prior, subject
        if len(candidates) > 4:
            return []  # Never present a truncated set as complete.
    if held and not verified:
        return []
    if len(candidates) == 1:
        target, subject = next(iter(candidates.values()))
        if subject:
            # Removing a referent would silently narrow an unresolved edit.
            if target["seq"] in unresolved:
                return []
            if not label and keep and _item(subject["quote"]) in keep.casefold():
                return []
            if not held:
                counts[key] = row["seq"]
            row["subject"] = subject
            return [target]
    if candidates:
        row["review_turns"] = sorted(candidates)
    elif not held:
        counts[key] = row["seq"]
    return []
