"""Resolve narrow, source-backed changes to formats and named project choices."""
from __future__ import annotations

from collections import namedtuple
from functools import cache
import re


@cache
def _compiled(pattern):
    """Compile the fixed, rarely used grammar on demand. Never cache user text."""
    return re.compile(pattern, re.I)


_FORMAT = (r"pdf|markdown|md|docx|pptx|xlsx|csv|tsv|jsonl?|xml|ya?ml|toml|html|纯文本|plain text|"
           r"txt|rtf|odt|png|jpe?g|svg|webp")
_MENTION = re.compile(rf"(?<![a-z0-9_.-])(?:{_FORMAT})(?![a-z0-9_-])", re.I)
_END = r"[。.!！]?"

# Only a complete, single assignment can supply a subject. Preserve the
# original spelling and case, including when a later edit changes languages.
_ZH_ITEM = r"报表|报告|存档|归档|订单|摘要|清单|发票|图表|文档|附件|日志|备份"
_EN_ITEM = r"report|archive|summary|invoice|chart|document|attachment|log|backup"
_ZH_LABEL = rf"(?:(?:{_ZH_ITEM})(?:导出|输出)?|交付|导出|输出|文件|结果|回复)?格式"
_EN_LABEL = rf"(?:(?:(?:{_EN_ITEM})(?: export| output)?|delivery|deliverable|export|output|file|response) )?format"
_ASSIGNMENT = (
    rf"(?:请|还要|please |the )?(?P<label>{_ZH_LABEL}|导出|输出|{_EN_LABEL}|export|output|deliver)"
    r"(?:\s*(?:使用|采用|设为|为|用|成|[:：])\s*|\s+(?:(?:as|in|is|uses?)\s+)?)"
    rf"(?:{_FORMAT})(?:\s*就行)?{_END}")
_ZH_EXPORT = (
    rf"请?(?:把|将)?(?P<label>(?:{_ZH_ITEM})(?:的格式)?)(?:也要|也)?\s*"
    rf"(?:导出(?:为|成)?|输出(?:为|成)?|使用|采用|用|[:：])\s*(?:{_FORMAT}){_END}")
_EN_EXPORT = (
    rf"(?:please )?(?:export|output|deliver) (?:the )?(?P<label>{_EN_ITEM}) (?:as|in|to) (?:{_FORMAT}){_END}")
_EN_ITEM_FORMAT = (
    rf"(?:the )?(?P<label>(?:{_EN_ITEM})(?: export| output)?)(?:\s*:\s*| (?:uses|is|as|in) )(?:{_FORMAT}){_END}")
_USE_AS = (
    rf"(?:please )?use (?:{_FORMAT}) (?:as|for) (?:the )?(?P<label>{_EN_LABEL}|{_EN_ITEM}){_END}")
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
    rf"(?P<keep>[，,]\s*(?:保留[\w ]+|[\w ]+仍然保留|keep [\w ]+))?(?:\s*吧)?{_END}", re.I)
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
    r"授权|许可|允许|批准|获批|审批|同意|确认|可以|不得|不可|务必|严禁|禁止|不要|不许|必须|如果|除非|"
    r"不能|不准|[别不](?:改|动|换)|请勿|"
    r"\b(?:may|can|allow\w*|permission|authori[sz]\w*|approved?|approval|never|must|only|"
    r"do not|don['’]t|not|no|if|unless|until|when|without)\b", re.I)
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


# Names are open, values are bounded. Do not equate a language, an output
# type and a storage choice just because they refer to the same component.
_KINDS = {word: group for group, words in enumerate((
    "python ruby rust go java javascript typescript kotlin swift scala lua c c++ c# php perl bash powershell",
    "sqlite redis mysql postgres postgresql mongodb mariadb dynamodb leveldb memory in-memory 内存 内存存储 内存数据库",
    "nunit mstest xunit junit pytest unittest jest vitest mocha jasmine playwright cypress",
    "react vue svelte angular solid preact",
    "webpack vite rollup esbuild parcel",
    "kafka rabbitmq nats activemq pulsar",
    "django flask fastapi express koa",
    "redux zustand mobx pinia vuex",
    "蓝色 白色 黑色 灰色 绿色 红色 黄色 紫色 橙色 blue white black gray green red yellow purple orange",
    "中文 英文 日文 法文 德文 西班牙语 chinese english japanese french german spanish",
)) for word in words.split()}
_VALUE = r"(?:[a-z][a-z0-9+#.-]{0,30}|[\u4e00-\u9fff]{2,8}|plain text|(?:an? )?in-memory (?:store|database))"
_CHOICE_VALUE = r"(?<![a-z0-9_-])(?:" + "|".join(map(re.escape, _KINDS)) + r")(?![a-z0-9_-])"
_EN_NAME = r"[a-z0-9][a-z0-9-]*(?: [a-z0-9-]+){0,5}?"
_ZH_NAME = r"[\u4e00-\u9fffa-z0-9-]{2,32}?"
_UNSAFE_NAME = re.compile(
    r"和|与|或|并|如果|若|仅|只|不可|不许|没有|除外|之前|之后|保留|保持|权限|推送|部署|发布|提交|删除|访问|"
    r"\b(?:and|or|both|all|also|with|for|in|on|under|within|except|before|after|while|then|"
    r"this|that|it|keep|avoid|access|permissions?|approval|push|deploy|commit|publish|delete)\b", re.I)
_DECISION = re.compile(r"(?:(?:final decision|actually|correction)[,:]? |(?:最后|最终)(?:确定|决定)[，：,]? *)", re.I)

# Share the mandatory verbs with the full grammar so a plain sentence
# need not compile or try every choice expression.
_USE_START = re.compile(r"(?:please )?(?:use|switch to) ", re.I)
_BUILD_START = re.compile(r"(?:please )?(?:write|implement|build|render|save|export) ", re.I)
_ZH_USE_VERB = re.compile(r"(?:保存[成为]|使用|采用|用|为)", re.I)
_ZH_BUILD_START = re.compile(r"请?(?:使用|用)", re.I)
_SWITCH_START = re.compile(r"(?:please )?(?:only |just )?(?:change|switch|set|revert) ", re.I)
_ZH_SWITCH_VERB = re.compile(r"(?:改成|改为|改回|换成|换为|改用)", re.I)
_SWAP_START = re.compile(r"(?:swap|replace|switch from) ", re.I)

_USE = rf"{_USE_START.pattern}(?P<value>{_VALUE}) for (?:the )?(?P<name>{_EN_NAME})(?: too)?"
_BUILD = (rf"{_BUILD_START.pattern}(?:the )?"
          rf"(?P<name>{_EN_NAME}) (?:in|as) (?P<value>{_VALUE})")
_ZH_USE = rf"请?(?:把|将)?(?P<name>{_ZH_NAME})(?:也)?{_ZH_USE_VERB.pattern} *(?P<value>{_VALUE})"
_ZH_BUILD = rf"{_ZH_BUILD_START.pattern} *(?P<value>{_VALUE}) *(?:存储|保存|存|编写|写|实现|开发) *(?P<name>{_ZH_NAME})"
_SWITCH = (rf"{_SWITCH_START.pattern}(?:only |just )?(?:the )?"
           rf"(?P<name>{_EN_NAME})(?: from (?P<old>{_VALUE}))? (?:back )?to (?P<value>{_VALUE})")
_ZH_SWITCH = (
    rf"请?(?:只|仅)?(?:把|将)? *(?P<name>{_ZH_NAME}) *(?P<format>的格式)?(?:从 *(?P<old>{_VALUE}) *)?"
    rf"{_ZH_SWITCH_VERB.pattern}(?:使用|用)? *(?P<value>{_VALUE})"
    rf"(?:[，,] *(?:取消|放弃)(?:原来|之前)的 *(?P<withdraw>{_VALUE}) *方案)?")
_SWAP = rf"{_SWAP_START.pattern}(?P<old>{_VALUE}) (?:for|with|to) (?P<value>{_VALUE})"
_Choice = namedtuple("_Choice", "name value old withdrawn")


def _kind(value):
    if is_format(value):
        return "format"
    if "in-memory " in value.casefold():
        return _KINDS["in-memory"]
    return _KINDS.get(value.casefold())


def _choice(text, *, edit):
    """Only complete clauses with explicit change framing can supersede a choice."""
    if len(text) > 160:
        return None
    text = text.rstrip("。.!！")
    decision = _DECISION.match(text) if edit else None
    if decision:
        text = text[decision.end():]
    folded = text.casefold() if edit else ""
    if edit and folded.startswith("switch to "):
        match = _compiled(_USE).fullmatch(text)
    elif edit and folded.endswith(" instead"):
        match = _USE_START.match(text) and _compiled(_USE).fullmatch(text[:-8])
    elif not edit or decision:
        match = ((_USE_START.match(text) and _compiled(_USE).fullmatch(text))
                 or (_BUILD_START.match(text) and _compiled(_BUILD).fullmatch(text))
                 or (_ZH_USE_VERB.search(text) and _compiled(_ZH_USE).fullmatch(text))
                 or (_ZH_BUILD_START.match(text) and _compiled(_ZH_BUILD).fullmatch(text))
                 or (decision and _SWITCH_START.match(text) and _compiled(_SWITCH).fullmatch(text)))
    else:
        match = ((_SWITCH_START.match(text) and _compiled(_SWITCH).fullmatch(text))
                 or (_ZH_SWITCH_VERB.search(text) and _compiled(_ZH_SWITCH).fullmatch(text))
                 or (_SWAP_START.match(text) and _compiled(_SWAP).fullmatch(text)))
    if not match:
        return None
    fields = match.groupdict()
    name = fields.get("name")
    value = fields["value"].casefold()
    kind = _kind(value)
    # A new tool name may be useful for a comparison, never sufficient to
    # erase a choice. Limit this fallback to named, identifier-like values.
    if kind is None and (not name or not value.isascii() or not fields["value"][0].isupper()
                         or _PROTECTED.search(value) or _UNSAFE_NAME.search(value)):
        return None
    if fields.get("format") and kind != "format":
        return None
    if name and kind == "format":
        name = re.sub(r"(?: format|的?格式)$", "", name, flags=re.I)
        if not name:
            return None
    if name and (len(name) > 64 or _UNSAFE_NAME.search(name) or _PROTECTED.search(name)):
        return None
    old = fields.get("old") or fields.get("withdraw")
    if edit and not old and name and _kind(name) is not None:
        name, old = None, name
    if old and fields.get("withdraw") and fields.get("old"):
        return None
    return _Choice(name, value, old and old.casefold(), bool(fields.get("withdraw")))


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
            if assignment := _compiled(pattern).fullmatch(row["body"]):
                return {"turn": row["seq"], "quote": assignment["label"]}
        if edit.groupdict().get("label") and (choice := _choice(row["body"], edit=False)) and is_format(choice.value):
            return {"turn": row["seq"], "quote": choice.name}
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


_LIMIT = re.compile(r"保留|保持|不变|仅在|暂停|锁定|取消|"
                    r"\b(?:keep|unchanged|avoid|retain|preserve|forbid|require|except|after|before|locked|pause|cancel)\b", re.I)
_POSSIBLE = re.compile(r"^(?:use |write |render |switch |change |set |replace |(?:请|只|仅)?(?:把|将|用))|"
                       r"使用|采用|改成|改为|改用|换成|保存[成为]|\b(?:format|uses)\b|[:：]", re.I)
_ADDITION = re.compile(r"(?:add |include |create |write |添加|增加|给.{1,24}加)", re.I)
_WORDS = re.compile(r"[a-z0-9_+#-]+|[\u4e00-\u9fff]")


def _separate(row, source, count):
    """Allow a distinct additive sentence to survive with its exact span."""
    body = row["body"]
    if count == 1:
        return source.strip() == body
    if (count != 2 or len(source) > 320 or not body.endswith((".", "。"))
            or not source.lstrip().startswith(body)):
        return False
    rest = source[row["stop"]:].strip()
    return (_ADDITION.match(rest) and not _PROTECTED.search(rest)
            and not _UNSAFE_NAME.search(rest) and not _LIMIT.search(rest))


class ChoiceIndex:
    """Index new live rows once per replay, without caching prompts across sessions."""

    def __init__(self):
        self.start = 0
        self.names = {}
        self.values = {}
        self.guards = {}
        self.pending = set()

    def extend(self, active, seq, sources, counts):
        for prior in reversed(active):
            turn = prior["seq"]
            if turn < self.start:
                break
            if turn >= seq or prior["category"] == "note":
                continue
            self.pending.update(prior.get("review_turns", ()))
            body = prior["body"]
            changed = prior["category"] == "change"
            choice = _choice(body, edit=changed)
            if (choice and choice.name and (prior["category"] == "goal" or changed)
                    and not prior["slot"] and not prior["turn_only"]
                    and _separate(prior, sources[turn]["body"], counts[turn])):
                entry = prior, choice
                self.names.setdefault(choice.name.casefold(), {})[id(prior)] = entry
                self.values.setdefault(choice.value, {})[id(prior)] = entry
                continue
            protected = (prior["category"] == "rule" or prior["turn_only"] or counts[turn] != 1
                         or _PROTECTED.search(body) or _LIMIT.search(body))
            if protected or choice or _POSSIBLE.search(body):
                guard = prior, body.casefold(), bool(protected)
                for word in set(_WORDS.findall(guard[1])):
                    self.guards.setdefault(word, []).append(guard)
        self.start = seq

    def guarded(self, term, *, restrictions_only=False):
        # Check exact text in the smallest posting list. An unrelated rule
        # containing "goals" must not veto a switch to Go.
        words = _WORDS.findall(term)
        possible = min((self.guards.get(word, ()) for word in words), key=len, default=())
        for r, body, protected in possible:
            if r["state"] != "active" or (restrictions_only and not protected) or term not in body:
                continue
            if not term.isascii() or re.search(r"(?<![a-z0-9_-])" + re.escape(term) + r"(?![a-z0-9_-])", body):
                return True
        return False

    def resolve(self, row, edit):
        row["category"] = "change"
        name, value, old, _ = edit
        key = name.casefold() if name else None
        bucket = self.names.get(key, {}) if name else self.values.get(old, {})
        matches = []
        for prior, choice in bucket.values():
            if prior["state"] != "active":
                continue
            if (prior.get("paused_by") or choice.withdrawn or prior["seq"] in self.pending
                    or (prior["category"] == "change" and not prior.get("subject"))):
                return []
            matches.append((prior, choice))
            if len(matches) > 4:
                return []
        if not matches:
            return []
        # Unresolved edits compete by subject. A failed switch of one
        # component to Vue cannot veto every other component using Vue.
        values = {value, *(choice.value for _, choice in matches)}
        if (key and self.guarded(key)) or any(self.guarded(v, restrictions_only=bool(key)) for v in values):
            return []
        kinds = {_kind(v) for v in values}
        if not name or len(matches) > 1 or None in kinds:
            row["review_turns"] = sorted({prior["seq"] for prior, _ in matches})
            return []
        prior, choice = matches[0]
        if (old and old != choice.value) or len(kinds) != 1:
            return []
        row["subject"] = prior.get("subject") or {"turn": prior["seq"], "quote": choice.name}
        del bucket[id(prior)]
        del self.values[choice.value][id(prior)]
        return [prior]


def format_revision(active, row, sources, counts, choices):
    """Return rows to retire or None to try the other kinds of transitions."""
    text, seq = row["body"], row["seq"]
    edit = _turn_edit(text, sources[seq]["body"], counts[seq])
    if not edit:
        if choice := _choice(text, edit=True):
            if (row["turn_only"] or row["category"] == "note" or counts[seq] != 1
                    or sources[seq]["body"].strip() != text):
                return []
            choices.extend(active, seq, sources, counts)
            return choices.resolve(row, choice)
        replacement = _REPLACE_PREFIX.match(text)
        if replacement:
            token = replacement[1].casefold()
            if (_MENTION.match(text, replacement.end()) or _PROTECTED.search(text)
                    or _kind(token) is not None or _compiled(_CHOICE_VALUE).match(text, replacement.end())
                    or (_NAMED.fullmatch(token) and _MENTION.search(text))):
                return []
            choices.extend(active, seq, sources, counts)
            if token in choices.names or choices.guarded(token, restrictions_only=True):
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
        choice = _choice(body, edit=True) if not change and prior.get("subject") else None
        live = change["value"] if change else choice.value if choice else body
        mention = _MENTION.search(live)
        if not mention:
            if (_EDIT_SCOPE.search(body) and (prior["category"] == "rule" or _PROTECTED.search(body))
                    and (_FORMAT_WORD.search(body) or (target_name in body.casefold() if label else _NAMED.search(body)))):
                return []
            continue
        standalone = (counts[seq] == 1 or label) and _separate(prior, sources[seq]["body"], counts[seq])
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
