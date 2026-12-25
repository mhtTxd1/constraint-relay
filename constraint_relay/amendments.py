"""Link explicit corrections to standalone user observations at read time."""
from itertools import groupby
import re


_CUE = re.compile(
    r"(?:(?:(?P<recount>(?:i|we) miscounted|我(?:们)?(?:刚才|之前)?(?:数|算)错了)|"
    r"correction|actually|(?:更正|纠正)(?:一下)?)[,:，：] *|i meant )"
    r"(?:(?:it is|it was|it should be|that should be) |应该是|应为)? *", re.I)
_NOT = re.compile(r"(?:, *not | instead of |[，,] *不是 *)", re.I)

_DIGITS = "零一二三四五六七八九"
_CHINESE = {c: n for n, c in enumerate(_DIGITS)}
_CHINESE.update({a + "十" + b: 10 * i + j
                 for i, a in enumerate(["", *_DIGITS[2:]], 1)
                 for j, b in enumerate(["", *_DIGITS[1:]])})
_CHINESE["两"] = 2
_NUMBER = rf"(?:0|[1-9][0-9]{{0,6}}|[{_DIGITS}十两]{{1,3}})"
_RATIO = re.compile(
    rf"({_NUMBER})(?: (?:out of|of) | */ *)({_NUMBER})|"
    rf"({_NUMBER}) *([次项个件条份组场例轮人张页]) *(?:里面?|中) *有? *({_NUMBER}) *\4", re.I)
_PROGRESS = re.compile(r"^(?:progress(?: report| update)?(?:: *| is )|"
                       r"(?:目前|当前|现在)?进度(?:更新)? *[：:是为] *)", re.I)
_PLAIN = re.compile(r"(?:(?:i|we) (?:counted|got) |(?:i am|we are|i'm|we're) at |"
                    r"我(?:们)?数了 *|(?:当前|目前|现在)是 *)?@", re.I)
_RESULT = re.compile(
    r"(?:(?:the )?(?:count|score)(?:: *| is | was )@|(?:计数|得分) *[：:是为] *@|"
    r"@ (?:tests? |trials? |attempts? )?(?:have )?(?:passed|failed|succeeded)|"
    r"(?:i|we) (?:checked|reviewed|read) @ (?:files|pages|items|records)|"
    r"@(?:成功|失败|通过)了?|我(?:们)?(?:检查|看|读)了 *@)", re.I)

# A scalar requires the *same* factual field and an explicit old value.
# No open-ended subject can swallow a command, restriction or qualifier.
_FIELD = re.compile(
    r"(?:\b(?:the )?(?:observed |measured )?(count|total|score|latency|reading|"
    r"version|(?:sample|batch|build) id)(?: is | was |: *)|"
    r"(?:实测|实际)?(数量|总数|得分|延迟|读数|版本|样本编号|批次编号) *[是为：:] *)", re.I)
_IDENTIFIER = re.compile(r"(?:[A-Za-z]{1,8}-?)?[0-9]{1,8}(?:\.[0-9]{1,6}){0,3}")
_MEASURE = re.compile(r"[0-9]{1,8}(?:\.[0-9]{1,6})?( *ms| *s| *秒| *毫秒|%|个|次|分)?")


def _ratio(match):
    a, b, total, unit, part = match.groups()
    n, d = (int(s) if s.isascii() else _CHINESE.get(s, -1) for s in (a or part, b or total))
    if d > 0 and 0 <= n <= d:
        return n, d, unit


def _reading(text):
    """Return a key, value and any context that cannot safely be discarded."""
    if match := _RATIO.search(text):
        value = _ratio(match)
        frame = _PROGRESS.sub("", text[:match.start()] + "@" + text[match.end():])
        if value and _PLAIN.fullmatch(frame):
            return value[1], value, ""
        if value and _RESULT.fullmatch(frame):
            return value[1], value, frame.casefold()
    elif field := _FIELD.match(text):
        key = (field[1] or field[2]).casefold()
        literal = text[field.end():]
        label = field[0].strip().casefold().removeprefix("the ")
        if key.endswith(("version", "版本", " id", "编号")):
            if _IDENTIFIER.fullmatch(literal):
                return key, literal, label
        elif measure := _MEASURE.fullmatch(literal):
            return key, literal, (label, measure[1])


def _agrees(before, after, old, label, adjacent_recount):
    if isinstance(before, str):
        return old == before
    if before[2] != after[2]:
        return False
    if old is None:
        return adjacent_recount
    stated = _reading(old)
    return stated and stated[1] == before and (not stated[2] or stated[2] == label)


def _observe(row, text, live):
    """Index plain reports once. Only a verified edit can advance a live value."""
    core = text[:-1] if text.endswith((".", "。", "!", "！")) else text
    cue = _CUE.match(core)
    parts = _NOT.split(core[cue.end():], 1) if cue else [core]
    reading = _reading(parts[0])
    if not reading:
        return False
    key, value, context = reading
    if not cue:
        if row["category"] != "goal" or key in live:
            return False
    else:
        if not live.get(key):
            return False
        prior, before, label = live[key]
        seq = row["seq"]
        adjacent = cue["recount"] and prior["seq"] == seq - 1
        old = parts[1] if len(parts) == 2 else None
        if (prior["seq"] >= seq or before == value or (context and context != label)
                or not _agrees(before, value, old, label, adjacent)):
            return False
        row["category"] = "change"
        if label and not context:
            row.update(corrects_turn=prior["seq"], review_turns=[prior["seq"]])
            live[key] = None
            return True
        prior.update(state="retired", replaced_by=seq, repeated=False)
    live[key] = row, value, context
    return True


def link_amendments(rows, by_seq, counts):
    """Only replace a whole observation. Ambiguous keys stay blocked."""
    if not any(_CUE.match(r["body"]) for r in rows):
        return
    claimed = {r[k] for r in rows for k in ("replaced_by", "corrects_turn") if r.get(k)}
    claimed.update(n for r in rows for n in r.get("review_turns", ()))
    live = {}
    for seq, spans in groupby(rows, key=lambda r: r["seq"]):
        group = list(spans)
        if not any(r["state"] == "active" for r in group):
            continue
        row = group[0]
        text = by_seq[seq]["body"].strip()
        whole = (counts[seq] == len(group) == 1 and seq not in claimed
                 and row["body"] == text and len(text) <= 160
                 and row["category"] in ("goal", "change")
                 and not any(row.get(k) for k in ("slot", "turn_only", "paused_by", "subject",
                                                  "review_turns", "corrects_turn", "replaced_by",
                                                  "reported_done", "closed_by_user", "hard_stop",
                                                  "restores", "restored_by")))
        if whole and _observe(row, text, live):
            continue
        # A paused, mixed or otherwise ineligible namesake still competes.
        for match in _RATIO.finditer(text):
            if ratio := _ratio(match):
                live[ratio[1]] = None
        for field in _FIELD.finditer(text):
            live[(field[1] or field[2]).casefold()] = None
