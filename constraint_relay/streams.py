"""Find changes in conversational rhythm, using this session only.

A number, a recurring word or a long turn is not by itself an instruction
to drop evidence. The only feature used here is *competition* for a limited
budget. Leave critical and task-related turns out of the background pool.
"""
from collections import Counter, deque
import re


_DIGITS = re.compile(r"\d+(?:[.,]\d+)?")
# Strong evidence of a request or an observed problem, even in a long run
# of messages whose shapes resemble each other.
_WORK = re.compile(
    r"\b(?:i['’]d like|i meant|we meant|i asked|could the|can the|what about|how about|"
    r"(?:please )?(?:help|measure|investigate|analy[zs]e|trace|resolve|calculate|"
    r"track down|find out|look into|figure out|pin down)|should|must|would like|"
    r"exactly|otherwise|my preference|in fact|expected|actual|reported|"
    r"mismatch|problem|broken|failed|crash|error|warning|wrong|stale|empty|blank|"
    r"stuck|missing|workaround|reproduc\w*|correct\w*|prefer\w*|"
    r"checked|tried|counted|result|still|needs? (?:a|an|the)|remain\w*|didn['’]t|won['’]t|isn['’]t|"
    r"doesn['’]t|requires?|required|forbid\w*|nowhere|everywhere|instead)\b|"
    r"帮忙|帮我|请|想让|想把|希望|能把|能将|可以把|能不能|能否|给我|麻烦|查查|改下|查一下|"
    r"排查|优化|修复|整理|应当|应该|必须|不得|需要|千万|暂缓|继续|还要|最后一步|能用|"
    r"重要|保留|禁止|我是说|指的是|纠正|更正|偏好|对不上|实际|预期|报错|异常|缺[失少]|"
    r"没[有进显示]|崩溃|卡[顿死住]|闪退|超时|失败|无效|出错|错误|仍然|试了|结果|"
    r"确认|检查|验证|测试|指定|缺的|试过|打不开|显示|停在|只[用有在能给写读许改要]|[得要]带[着上]|"
    r"[得要]留[着下]|[得要]保[留持]|[得要]做|正确|改为|改成|改完|改过|完成|补充|修改", re.I)
# If the user is providing a dataset, repetition *is* evidence. Leave the
# normal whole-turn selector in charge even if each record has a different topic.
_COLLECT = re.compile(
    r"\b(?:(?:each|every|all) (?:of )?(?:my |the )?(?:messages?|entries|entry|observations?|samples?|"
    r"records?|values?|lines?|rows?|reports?|numbers?|readings?|facts?|notes?)|"
    r"sum|average|aggregate|dataset|transcribe|collect|diary|inventory)\b|"
    r"(?:每[个条行项一笔次]|[所全][有部]).{0,6}(?:记录|消息|原话|数据|数值|输入)|"
    r"求和|合计|汇总|清单数据|采集|收集|依次发|统计|录入|日记|转录", re.I)
_TECHNICAL = re.compile(
    r"[_=/\\\x60%#@€¥$<>]|[a-z][A-Z][a-z]|\b[A-Z]{2,}\b|[A-Za-z]\d+|\d+[a-zA-Z]{2,}|"
    r"\b\d+(?:\.\d+)?\s*(?:kb|mb|gb|tb|px|pt|em|rem|hz|dpi)\b|"
    r"\d+\s*(?:像素|行|列|字节|元|个文件|版本)|\d+[:/.-]\d+")


def work(text):
    return _WORK.search(text)


def stream_pool(groups, ranks, candidates, topics):
    """Infer an incidental stream from local recurrence and density.

    Only bounded, standalone prose turns compete here. Numeric density
    requires different values and several unrelated wordings. An isolated
    value, a pair of related observations or a repeated task gets no penalty.
    """
    if len(groups) < 8:
        return set()
    first = min(groups)
    anchors = set()
    for n, group in groups.items():
        if ranks[n] >= 80:
            anchors.add(n)
        elif (len(group) == 1 and not group[0].get("paused_by")
              and _WORK.search(group[0]["body"][:512])):
            # Retain evidence and requests phrased as questions without turning
            # a question or an observation into an instruction.
            ranks[n] = max(ranks[n], 77)
            anchors.add(n)
    if not anchors:
        return set()
    if any(_COLLECT.search(row["body"]) for n, group in groups.items()
           if ranks[n] >= 80 or n == first for row in group):
        return set()
    evidence = set()
    for n in anchors | {first}:
        for row in groups[n]:
            evidence.update(topics(row["body"]))
    # Protect nearby details, not just the line that happens to contain an
    # imperative. Cap propagation at one hop so an aside cannot pull in a run.
    for n, group in groups.items():
        if n in anchors or any(r.get("paused_by") for r in group):
            continue
        if any(evidence.intersection(topics(r["body"])) for r in group):
            ranks[n] = max(ranks[n], 75)
        elif (n-1 in anchors or n+1 in anchors) and any(
                len(_DIGITS.findall(r["body"][:256])) >= 2 for r in group):
            ranks[n] = max(ranks[n], 76)
        elif n-1 in anchors or n+1 in anchors:
            ranks[n] = max(ranks[n], 71)
    shapes, values, words = {}, {}, {}
    for n in candidates:
        text = groups[n][0]["body"]
        if (ranks[n] >= 75 or len(text) < 8 or len(text) > 260
                or _TECHNICAL.search(text)):
            continue
        amounts = _DIGITS.findall(text)
        if (len(amounts) > 1 or (len(text) < 24 and (n-1 in anchors or n+1 in anchors))):
            continue
        shapes[n] = _DIGITS.sub("#", text.casefold())
        if amounts:
            values[n] = amounts[0]
        words[n] = set(topics(text))
    # In a long session, recurring *different* narration shapes are a
    # stronger cue than a single repeated template (e.g. a numbered list).
    freq = Counter(shapes.values())
    recurring = sum(k >= 2 for k in freq.values())
    pool = set()
    window = deque()
    for n, shape in shapes.items():
        if recurring >= 4 and freq[shape] >= 2:
            pool.add(n)
        if n not in values:
            continue
        while window and n - window[0] >= 9:
            window.popleft()
        window.append(n)
        if (len(window) >= 5 and len({values[t] for t in window}) >= 4
                and len({shapes[t] for t in window}) >= 4):
            pool.update(window)
    if not pool:
        return pool
    for n in tuple(pool):
        if (words[n] & evidence
                or any(words[n] & words.get(k, set()) for k in (n-1, n+1))):
            pool.remove(n)
    # Never suppress the context that opened the task or its newest input.
    pool.difference_update((min(groups), max(groups)))
    return pool if len(pool) >= 4 else set()
