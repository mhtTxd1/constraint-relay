"""Whole-turn replacements with explicit literal evidence, local to one replay."""
from __future__ import annotations

from functools import lru_cache
from itertools import groupby
import re


# Replace literals by a sentinel only while parsing the surrounding sentence.
# Keep label text, paths and configuration identifiers case sensitive.
_QUOTE = r'''"[^"\n]{1,64}"|'[^'\n]{1,64}'|“[^“”\n]{1,64}”|‘[^‘’\n]{1,64}’|「[^「」\n]{1,64}」|\x60[^\x60\n]{1,64}\x60'''
_CHORD = (r"(?:(?:ctrl|control|alt|shift|cmd|command|meta|option|win) *\+ *){1,4}"
          r"(?:[a-z0-9]|f\d\d?|enter|space|tab|esc|backspace|delete|left|right|up|down)")
_UNITS = {
    word: unit for unit, variants in (
        ("ms", "ms millisecond milliseconds 毫秒"), ("s", "s sec secs second seconds 秒"),
        ("min", "min mins minute minutes 分 分钟"), ("h", "h hr hrs hour hours 小时"),
        ("d", "d day days 天"), ("week", "week weeks 周"),
        ("px", "px pixel pixels 像素"), ("byte", "byte bytes 字节"),
    ) for word in variants.split()
}
# Case matters for byte multiples. Do not conflate MB, Mb and MiB.
_UNIT = r"(?-i:[KMGT]i?B)|" + "|".join(sorted(_UNITS, key=len, reverse=True))
_TOKEN = re.compile(
    rf"(?P<label>{_QUOTE})|(?P<key>{_CHORD})(?![a-z0-9_+])|"
    rf"(?<![a-z0-9_.])(?P<number>\d+(?:\.\d+)?)(?:[ -]?(?P<unit>{_UNIT}|[kmgt]i?b|%))?(?![a-z0-9_]|\.\d)", re.I)
_PATH = r"(?:[\w-]+/)*[\w-]+(?:\.[\w-]+)+"
_FILE = re.compile(rf'(?<![\w./-]){_PATH}(?![\w/-])', re.ASCII)
_FILE_CUE = re.compile(r"(?<![.\w-])(?:only|confine|restrict|limit|restriction|scope)(?![.\w-])|只|仅|范围", re.I)

# Captures are open subject phrases, never free-form prefixes or suffixes.
_EN = r"(?:the )?([a-z][\w-]*(?: [\w-]+){0,7}?)"
_ZH = r"([\w-]{1,32}?)"
_IDENT = r"[a-z_][a-z0-9_-]*(?:\.[a-z_][a-z0-9_-]*)*"
_ID = rf"({_IDENT}|[\u4e00-\u9fff]{{2,24}}?)"
_CODE_ID = re.compile(rf"\x60({_IDENT})\x60(?= *(?:default|from |to \d|的|设|默认|缺省|从|定|没|未))", re.I)
_SWAP = r"(?:replace @ with @|(?:change|switch|rename|move) (?:from )?@ to @|(?:把|将)? *@ *(?:换成|改成|改为|替换为|改到) *@)"
_TO = r"(?:改为|改成|换成|换为|改用|改到|改至|调整为|调到)"
_DEFAULT = r"(?:default(?: value)?|fallback)"
_ZDEFAULT = r"(?:默认|缺省)值?"
_LIMIT = r"(?:ceiling|cap|(?:hard )?limit)"
_SEP = r"[，,。] *"


def _forms(*forms):
    return "|".join(f"(?:{form})" for form in forms)


@lru_cache(maxsize=10)
def _pattern(kind, edit):
    # Five fixed families. Never cache message text or a user-supplied key.
    return re.compile((_EDIT if edit else _SET)[kind], re.I)


# Every match consumes the whole source, including both sentences of a
# correction. The only implicit old literal is a revoked single-file scope.
_SET = {
    "label": _forms(
        rf"(?:label|name|call|title) {_EN} (?:as )?@",
        rf"set {_EN} (?:label|text|title|caption) to @",
        rf"set (?:the )?(?:label|text|title|caption) (?:of|for) {_EN} to @",
        rf"([\w-]{{0,32}}?(?:按钮|标签|菜单项|链接|选项|标题|文案|名称|操作|字段))(?:的文案)? *(?:叫|写|写成|命名为|设为|用|显示为) *@",
    ),
    "key": _forms(
        rf"(?:bind|map|assign|set) {_EN} to @", rf"(?:bind|map|assign|use) @ (?:to|for) {_EN}",
        rf"{_ZH}(?:的快捷键)? *(?:用|使用|绑定到|绑定为|设为) *@",
    ),
    "setting": _forms(
        rf"(?:have |let ){_ID} default to @",
        rf"set (?:the )?(?:{_DEFAULT} (?:for|of) )?{_ID}(?: {_DEFAULT})? to @",
        rf"(?:把|将)? *{_ID} *(?:的?{_ZDEFAULT})? *(?:先|暂时先)?(?:设为|设置为|定为|定在|用|取|设成|默认为) *@",
        rf"{_ID} *(?:没填|未填|未设置|未指定|为空|留空)(?:时)?就?按 *@ *(?:算|处理)?",
    ),
    "limit": _forms(
        rf"keep {_EN}['’]s (?:peak )?(?:allocation|memory|usage|memory usage|footprint) (?:below|under|at most) @",
        rf"(?:cap|limit) {_EN} (?:memory|allocation|usage) (?:at|to) @",
        rf"{_ZH}的?(?:内存|资源|分配|缓存)(?:占用|用量)?(?:峰值|上限)? *(?:不能超过|不超过|限为|限制在|上限为) *@(?:以内)?",
    ),
    "file": _forms(
        r"(?:confine|restrict|limit) (?:the |this )?(?:patch|edits?|changes?|fix) to @",
        r"(?:(?:edit|modify|touch|change) only|only (?:edit|modify|touch|change)) @",
        r"(?:这次|这回|本次)?(?:只|仅)(?:能|许)?(?:改动?|修改|动|编辑|碰) *@",
    ),
}

_EDIT = {
    "label": _forms(
        _SWAP, rf"for {_EN}, (?:scrap|drop|remove|ditch) @ and (?:use|write|put) @(?: instead)?",
        rf"(?:change|rename) (?:(?:the )?label (?:of|for) )?{_EN} from @ to @",
        rf"(?:把|将)?{_ZH}(?:的)?(?:文案|名称|标签|标题|按钮) *从 *@ *{_TO} *@",
        rf"(?:叫|写成?|用)? *@ *(?:(?:有点|太)?(?:怪|奇怪|别扭|长|短)|不太?(?:合适|准确|清楚))了?{_SEP}"
        rf"{_ZH}(?:的)?(?:文案|名称|标签|标题) *{_TO} *@",
    ),
    "key": _forms(
        _SWAP, rf"(?:move|change|switch|rebind) {_EN} from @ to @",
        rf"(?:my )?{_EN} (?:eats|intercepts|captures|overrides|blocks) @[.,] (?:move|change|switch|rebind) {_EN} to @",
        rf"move {_EN} off @(?: as well| too)?[.,] use @(?: for (?:that one|it))?",
        rf"@ *(?:在([\w-]{{1,16}})(?:里|中)?)?(?:有)?(?:冲突|被占用|被拦截){_SEP}{_ZH} *{_TO} *@",
        rf"(?P<action>[\w-]{{1,32}}?)的 *@ *也?(?:撤掉|去掉|删掉|换掉){_SEP}(?:统一)?{_TO} *@(?: *来?(?:切换?|触发|执行)(?P=action))?",
        rf"(?:把|将)?{_ZH}(?:的快捷键)? *从 *@ *{_TO} *@",
    ),
    "setting": _forms(
        rf"(?:change|switch|update|set) (?:the )?(?:{_DEFAULT} for )?{_ID}(?: {_DEFAULT})? from @ to @",
        rf"(?:scratch|drop|scrap|replace) (?:the )?@ {_DEFAULT} for {_ID}(?:[.,] (?:make that|use)| with) @",
        rf"(?:(?:one |a )?(?:last |final )?correction (?:to|for)|for) {_ID}[.,:] replace (?:the )?@(?: {_DEFAULT})? with @",
        rf"(?:把|将)? *{_ID} *(?:的?{_ZDEFAULT})? *从 *@ *{_TO} *@",
        rf"(?:(?:前面|之前|刚才|原先)(?:说|定|设|填)?的 *)?@ *(?:太|有点)(?:长|短|高|低|大|小|慢|快)了?{_SEP}"
        rf"(?:把|将)? *{_ID} *(?:的?{_ZDEFAULT})? *{_TO} *@",
        rf"@ (?:is|was) too (?:long|short|high|low|big|small|slow|fast)[.,] "
        rf"(?:change|switch|set) (?:the )?{_ID} to @",
        rf"(?:前面|之前|刚才)?给 *{_ID} *(?:设|定|填|设置)的 *@ *作废{_SEP}(?:{_ZDEFAULT})?(?:用|设为|改成|改用) *@",
    ),
    "limit": _forms(
        rf"(?:we|i) (?:measured|tested|checked|profiled) {_EN}(?: again)?[.,] replace (?:its|the) @ {_LIMIT} with (?:a )?{_LIMIT} of @",
        rf"(?:change|lower|raise|adjust) {_EN}['’]s (?:memory )?{_LIMIT} from @ to @",
        rf"{_ZH}(?:那边|这边)?又?(?:测|测量|量|核算)过了{_SEP}(?:之前|原来|刚才)限的 *@ *作废{_SEP}"
        rf"(?:内存)?(?:峰值|上限)(?:卡在|限在|控制在|限制在) *@ *以内",
        rf"(?:把|将)?{_ZH}的?(?:内存)?(?:峰值|上限)从 *@ *{_TO} *@",
    ),
    "file": _forms(
        r"(?:i (?:had|got|picked|named) the wrong (?:file|module|path)[.,] )?"
        r"(?:drop|remove|replace|revoke) (?:the )?(?:old |previous )?(?:file|path) (?:restriction|limit|scope)"
        r"(?: and |[.,] )(?:now )?(?:edit|modify|touch|change) only @",
        r"(?:(?:文件|路径|模块)我?(?:看|写|选|记|说)(?:错|岔)了[，。] *(?:之前|刚才|原来)的(?:文件)?|(?:之前|刚才|原来)的文件)"
        r"(?:范围|限制)作废[，。] *(?:现在)?(?:只|仅)(?:能|许)?(?:改动?|修改|动|编辑|碰) *@",
        r"(?:change|move|switch) (?:the )?(?:file|edit) (?:restriction|scope) from @ to @",
        r"(?:把|将)?(?:文件|修改)范围从 *@ *(?:改到|改为|换成) *@",
    ),
}

_UNSAFE = re.compile(
    r"\b(?:and|or|both|all|any|every|global|always|only|never|no|not|except|unless|until|if|when|while|"
    r"must|should|may|can|cannot|permissions?|approvals?|authori[sz]\w*|grants?|access|allow|deny|"
    r"avoid|keep|require|before|after|then|whole|combined|total|system|"
    r"also|instead|without|already|currently|example|quote|reported|said|pause|cancel|resume|project|"
    r"everywhere|entire|systemwide|for|in|on|with|under|during|once|now|temporarily|later|first|next)\b|"
    r"和|与|及|或|并|再|同时|然后|如果|假设|只|仅|例外|除了|除外|若|不|没|未|全|所有|必须|始终|禁止|"
    r"允许|授权|许可|权限|批准|确认|保留|保持|暂停|取消|恢复|继续|已|当前|目前|现在|原来|之前|示例|引用|说|"
    r"整个|项目|别|规则|翻译|例如|当|原本|曾|原先|刚才|^在|^先|^请勿|都|举例|需|要求|后|(?<!超)时(?!间|长)|"
    r"假如|条件|假定|假想|通常|例子|勿|从来|除非|以前|将来|未来|务必|一定|应当|应该|可以|以后|准许", re.I)
_PREFIX = re.compile(
    r"(?:(?:刚|刚刚)?(?:对|核对|查|看)完(?:表|数据|文档|配置)[，。] *|"
    r"(?:actually|correction)[,:] |(?:更正|纠正)[，：] *)", re.I)
_SUFFIX = re.compile(r"[，,] *(?:就)?(?:定这个了|这么定了|按这个来)$")
# Skip incidental measurements before indexing. A latency report should
# neither compete with nor veto a setting that happens to use the same units.
_NUMBER_CUE = re.compile(
    r"\b(?:set|defaults?|fallback|switch|update|scratch|drop|replace|scrap|correction|keep|cap|limit|"
    r"lower|raise|adjust|change|from|below|above|never|must|unless|forbid\w*)\b|"
    r"设|改|从|换成|换为|调整为|调到|限|未填|没填|峰值|内存|默认|缺省|定为|定在|取 *\d|用 *\d|禁止|不得|必须|超过", re.I)
_HINT = re.compile(
    _NUMBER_CUE.pattern + r"""|["“‘「\x60+]|(?<![a-z])'|范围|文件|只|仅|动|编辑|写入|"""
    r"\b(?:only|confine|restrict|scope|restriction|edit\w*|modif\w*|touch|files?|patch|changes|changed|changing|writ\w*)\b", re.I)
_FILE_ACTION = re.compile(
    r"\b(?:files?|edit\w*|touch|patch|writ\w*|modif\w*|chang(?:es?|ed|ing)|scope)\b|文件|范围|编辑|改|动|写入", re.I)
_FILE_GUARD = re.compile(
    r"\b(?:may|can|allowed|permission|approval|authori[sz]\w*|if|unless|until|except|never|must|"
    r"always|no|not|don['’]t|only|restrict|confine|scope|restriction|before|after|without|pending|once|"
    r"forbid\w*|ban\w*|avoid|prevent|disallow\w*|confirm\w*|approve\w*|wait|read[- ]only|requires?)\b|"
    r"允许|许可|授权|确认|批准|如果|除非|只|仅|禁止|不要|不得|不准|别|范围|限制|不许|未经|同意|不能|之前|之后|除外|请勿|"
    r"必须|全程|可以|准许|只读|审批|等我", re.I)


def _literals(text):
    values = []

    def token(m):
        if m.re is _FILE:
            values.append(("file", m[0]))
        elif m["label"]:
            values.append(("label", m[0][1:-1]))
        elif m["key"]:
            values.append(("key", m[0].replace(" ", "").lower()))
        else:
            unit = m["unit"] or ""
            values.append(("number", m["number"], _UNITS.get(unit.lower(), unit)))
        return "@"

    if _FILE_CUE.search(text) and _FILE.search(text):
        return re.sub(r'\x60@\x60|"@"|“@”', "@", _FILE.sub(token, text)), values
    shape = _TOKEN.sub(token, _CODE_ID.sub(r"\1", text))
    if re.fullmatch(r"use @ instead of @|用 *@ *(?:替代|代替|替换) *@", shape, re.I):
        values.reverse()
        shape = "replace @ with @"
    return shape, values


def _parse(shape, values):
    """Return the literal family, any explicit owner and whether this is an edit."""
    if not 1 <= len(values) <= 2:
        return
    family = values[0][0]
    if len(values) == 2:
        old, new = values
        if old == new or family != new[0] or (family == "number" and old[2] != new[2]):
            return
    shape = re.sub(r"^(?:please |请 *)", "", shape, flags=re.I)
    for kind in (("limit", "setting") if family == "number" else (family,)):
        edit = len(values) == 2
        match = None if edit else _pattern(kind, False).fullmatch(shape)
        if not match and (edit or kind == "file"):
            edit = True
            match = _pattern(kind, True).fullmatch(_SUFFIX.sub("", _PREFIX.sub("", shape)))
        if match:
            names = [s for s in match.groups() if s]
            if any(_UNSAFE.search(s) for s in names):
                return
            name = names[-1] if names else ""
            if kind != "setting":
                name = name.casefold()
            if kind == "label" and edit:
                name = "" if name == "label" else name.removesuffix(" label")
            if kind == "limit":
                name = name.removesuffix("任务")
            return kind, name, edit


def _whole(group, text, count):
    if count != len(group):
        return False
    for row in group:
        if (row["state"] != "active" or row.get("slot") or row.get("turn_only") or row.get("paused_by")
                or row.get("review_turns") or row.get("reported_done") or row.get("closed_by_user")
                or row.get("category", "goal") not in ("goal", "change", "rule")
                or not text.startswith(row["body"])):
            return False
        text = text[len(row["body"]):].lstrip(" \t")
    return not text


def _key(kind, name, value):
    # Numeric literals are meaningful only for an exact named setting.
    # Labels and shortcuts always need a unique old literal.
    return (kind, value) if kind in ("label", "key") else (kind, name)


def _contradicts(owner, name):
    # A noun never selects a row. Once the literal identified exactly one
    # row, veto an explicit description introducing an unrelated target.
    if not name or name == owner:
        return False
    terms = r"[a-z0-9_-]+|[\u4e00-\u9fff]"
    words = set(re.findall(terms, owner))
    for word in re.findall(terms, name):
        if word in words or word + "s" in words:
            continue
        if word.endswith("ing") and re.sub(r"(.)\1$", r"\1", word[:-3]) in words:
            continue
        return True
    return False


def literal_pairs(rows, sources, counts):
    """Index live destinations once in sequence order, without changing evidence."""
    # A duplicate leaves a tombstone in its index. Never resolve ambiguity
    # by taking the first or last assignment encountered.
    live, owners, blocked, pairs = {}, {}, set(), []
    file_guard = False
    for seq, spans in groupby(rows, key=lambda r: r["seq"]):
        group = list(spans)
        if not any(r["state"] == "active" for r in group):
            continue
        text = sources[seq]["body"].strip()
        if not _HINT.search(text):
            continue
        # A mixed message may still contain a competing literal. It can
        # veto a match but must never become an origin or a replacement.
        shape, values = _literals(text[:-1] if text[-1] in ".。!！" else text)
        parsed = _parse(shape, values) if len(text) <= 240 and "@" not in text and "\n" not in text else None
        if (not parsed or not _whole(group, text, counts[seq])
                or (parsed[0] not in ("limit", "file") and any(r.get("category") == "rule" for r in group))):
            if _FILE_ACTION.search(text) and _FILE_GUARD.search(text):
                file_guard = True
            if values and not parsed and not _NUMBER_CUE.search(text):
                values = [v for v in values if v[0] != "number"]
            blocked.update(values)
            continue
        kind, name, edit = parsed
        old, new = values[0], values[-1]
        key = _key(kind, name, old)
        if edit:
            previous = live.get(key)
            if not previous or (kind == "file" and file_guard):
                blocked.update(values)
                continue
            prior, owner, current = previous
            if ((len(values) == 2 and old != current) or current == new
                    or current in blocked or new in blocked or owners.get((kind, owner)) != prior
                    or (kind in ("label", "key") and (kind, new) in live)
                    or (name != owner and ((kind, name) in owners or _contradicts(owner, name)))):
                blocked.update(values)
                continue
            pairs.append((prior, seq))
            del live[key]
            del owners[kind, owner]
            name = owner
        dest = _key(kind, name, new)
        live[dest] = None if dest in live else (seq, name, new)
        owners[kind, name] = None if (kind, name) in owners else seq
    return pairs
