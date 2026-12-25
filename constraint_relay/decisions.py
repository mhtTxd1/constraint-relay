"""Priority hints for settings buried inside a longer user message.

A hint neither links nor retires a turn. The ordinary budget selector still
has to fit the entire message, after prohibitions, changes and conditions.
"""
import re

from .adaptive import _AUTHORITY, _linked
from .assist import _CHANGE, _REVISED, _eligible
from .evidence_filter import risky
from .selection import _STATUS
from .topics import _features, _normalize
from .wording import PREVIOUS_WITHDRAWAL

_START = r"(?:^|[.,!;:]\s+)(?:(?:please|also|then|now|actually|instead|finally)[, ]+){0,2}"
_VERB = r"(?:change|revise|switch|adjust|correct|update|replace|set|make|raise|lower|reduce|increase)"
_COUNT = r"(?:\d{1,9}|[零〇一二三四五六七八九十百千万两半]{1,9})"
_AMBIGUOUS = re.compile(
    r"\b(?:would|could|might|maybe|possibly|perhaps|probably|tentative|temporar\w*|if|unless|"
    r"example|sample|demo|draft|imagine|suppose|suggest\w*|consider\w*|for now|said|says|"
    r"mentioned|not|never|originally|initially|previously|used to|was going to|what about|how about)\b|"
    r"如果|除非|万一|要是|例如|比如|示例|假设|临时|想过|考虑|或许|没定|不确定|可能|暂[时定且]|"
    r"原话|示范|有人说|他说|她说|建议|没改|不改|没想好|要不要|试试|先(?:调|换|改|用|设)|"
    r"(?:调|换|改)(?:成|为|到|回|用)[了过]|[\x60“”「」\"<>?\[\]{}|？\r\n]|(?<![a-z])['‘’]", re.I)

# An explicit reference to an earlier choice, or the two ends of a change.
_REVISION = re.compile(
    rf"{_START}{_VERB} (?:(?:my|our|the) (?:earlier|previous|prior|original|initial|old) |"
    r"[^.!?]{1,85} (?:from [^.!?]{1,48} to |instead of ))|"
    r"(?:之前|先前|原先|原来|上次|最初).{0,18}(?:定[的了]|选[的了]|决定|说好|确认)"
    r".{0,76}(?:改[用为成]|换成|撤掉|调整为|作废|取消)|"
    rf"从.{{0,10}}?{_COUNT}.{{0,6}}?(?:升|降|加|减|调|改|换)(?:成|为|到|至)(?!了|过)|"
    rf"{_COUNT}(?:天|个|秒|次|遍|行|列|小时|分钟)改掉.{{0,36}}?{_COUNT}", re.I)
_SETTING = re.compile(
    rf"{_START}(?:(?:set|use|keep|place|save|pick|choose|make|leave|switch|change|revise|"
    r"show|hide|select|enable|disable|turn on|turn off) "
    r"[^.!?]{1,96}\b(?:default|saved|preference)\b|set [^.!?]{1,78} to \d)|"
    r"(?:决定了|最终决定)[，,]|(?:以后|今后|最终).{1,22}(?:关闭|关掉|开启|改成|改为|改用)|"
    r"(?:全部|统一|一律|全都|都)(?:改成|改为|改用|换成|调成)|"
    r"(?:保存|记入|记到|存成|设为).{0,14}(?:设置|默认|偏好)|"
    r"(?:改为|改成|调整为|调成|调到|设成|设为|固定|统一|选定|默认|定为)"
    rf"[^，,。]{{0,10}}{_COUNT}(?:毫秒|秒|分|天|周|遍|次|像素|行|列|步|份|页|小时)", re.I)
_WITHDRAW = re.compile(
    r"^(?:(?:please )?(?:forget|disregard|scratch|discard|retract|withdraw|never mind)\b|"
    r"(?:cancel|drop|replace) (?:it|that|this|both|everything)\b|"
    r"(?:请|先)?(?:收回|撤回|撤销|全部重来)|(?:全部|都|刚才的|上次的)(?:取消|作废)|(?:取消|作废|算了)[。!！.]?$)", re.I)


def prioritize(groups, ranks, sources, samples):
    """Reconsider intact goals only, without crossing a later withdrawal."""
    candidates = {}
    for n in reversed(groups):
        group = groups[n]
        text = sources[group[0]["source_id"]]["body"].strip()
        if len(text) > 512 or _WITHDRAW.match(text) or PREVIOUS_WITHDRAWAL.search(text):
            break
        if (not 60 <= ranks[n] < 105 or n in samples or len(group) > 4
                or any(r["category"] != "goal" for r in group)):
            continue
        # Keep saved settings below the first goal and both tiers below
        # explicit conditions (108). Feedback has its own selection path.
        target = 105 if _REVISION.search(text) else 96 if _SETTING.search(text) else 0
        if (target > ranks[n] and not _AMBIGUOUS.search(text) and not _STATUS.match(text)
                and not _AUTHORITY.search(text) and _eligible(group, sources) and not risky(text)):
            candidates[n] = target
    if not candidates:
        return set()
    linked = set(_linked(groups))
    promoted = set()
    # A later competing phrase can prevent a boost. It never creates one.
    later, first = set(), min(candidates)
    for n in reversed(groups):
        if n < first:
            break
        text = sources[groups[n][0]["source_id"]]["body"].strip()
        if (n in candidates or _REVISION.search(text) or _SETTING.search(text)
                or _CHANGE.search(text) or _REVISED.search(text)):
            terms = set(_features(_normalize(text)))
            if n in candidates and n not in linked and terms and terms.isdisjoint(later):
                ranks[n] = candidates[n]
                promoted.add(n)
            later.update(terms)
    return promoted
