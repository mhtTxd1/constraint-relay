"""Choose complete turns when a handoff cannot fit every active excerpt.

This is a read-time ordering policy. Never retire a quote, infer completion,
grant permission, or rewrite the user's words based on these features.
"""
from collections import defaultdict, deque
import re

from .scope_review import host_check
from .wording import AVOID, COLLOQUIAL_LIMIT, DENIAL, NO_QUOTE, limit_text


# Explicit prohibitions outrank unrelated positive preferences. Capture
# wording common in requests that sound less formal than a policy.
_STOP = re.compile(
    r"禁止|严禁|不要|不得|不许|不能|请勿|不允许|不准|未经|除非|没有.{0,10}确认|"
    + AVOID + r"(?:顺手|擅自|直接|自动|随便|再)?"
    r"(?:碰|改|删|移除|去掉|清空|推送|发布|提交|动|部署|上线|扣款|付款|联网|覆盖|外传)|"
    r"等.{0,20}(?:确认|批准|许可|授权|同意)|(?:撤回|收回|撤销).{0,40}(?:许可|授权|权限)|"
    r"\b(?:withdraw|revoke|rescind|withhold)(?:n|s|ing|d)?\b.{0,40}\b(?:consent|permission|approval|authority)|"
    r"\b(?:wait for|pending|subject to|requires?)\b.{0,32}\b(?:approval|confirmation|permission|sign[- ]off|consent)\b|"
    r"\b(?:never|do not|don['’]t|must not|mustn['’]t|cannot|can['’]t|unless|forbidden|no (?:push|commit|deploy))\b|"
    + DENIAL + "|" + NO_QUOTE,
    re.I)

# A polite request can look like a question. Non-leading conditions (e.g.
# "the import has to stop ...") can also be the only guard on another turn.
# These cues only change ordering. They cannot grant permission or retire text.
_CONDITION = re.compile(
    r"\b(?:has|have|needs?) to\b|"
    r"(?:^|[.!?;,:]\s+)(?:please )?(?:stop|pause|halt|wait|hold|skip|avoid|exclude|limit|"
    r"restrict|preserve|retain|prefer|allow|require|prevent|ensure|prohibit|leave out|keep out)\b|"
    r"\b(?:at most|no more than|at least|subject to|go-ahead|sign-off|on hold|before you)\b|"
    r"暂停|暂缓|搁置|推迟|未(?:授权|批准)|(?:权限|授权|许可).{0,12}(?:没|未|收回)|"
    r"限制|上限|下限|不超过|以内|至少|最多|不应|不可以|务必|确保|允许|"
    r"(?:要|得|须|请|继续)(?:保留|保持|遵守|维持|兼容)|"
    r"(?:仅|只)(?:限|能|许|可|要|用|写|留|给|改|加|显示|提供|在)|"
    + COLLOQUIAL_LIMIT, re.I)
_DIRECTED = re.compile(
    r"\b(?:could|would|can|will) you\b|\b(?:i|we) (?:also |still |now )?(?:need|want|require)\b|"
    r"\b(?:i['’]m|we['’]re) (?:also |still )?(?:after|looking for|asking for)\b|"
    r"\b(?:please|instead|actually|change of plans?)\b|"
    r"帮我|替我|给我|请(?:你|将|把|给|用|写|做|列|改|再|先|加|提供|重点|注意|继续)|"
    r"还得|还要|也要|单独做|一起交付|改主意|作废|撤掉|撤回|取消|改成|换成|换掉|"
    r"(?:再|也|顺手|顺便|另外|还需要).{0,8}(?:列|补|加|写|做|给|改|换|出|配|拟|查|提供|处理)(?!了)|"
    r"(?:^|[。，！？；,])(?:请|还要|再|也)?(?:给|把|将|对).{0,28}(?:写|做|加|列|拟|编写|编辑|编排|补|改|换|放进|设计|整理|处理|导出|生成|标出)|"
    r"(?:要|按|用).{0,18}(?:排列|导出|提交|交付|保持|呈现|实现|处理|设置)", re.I)

_GOAL = re.compile(
    r"^(?:(?:主要|核心|最终|首要|最初|本次|项目|当前)?(?:目标|目的|任务|需求|交付物)|"
    r"(?:我|我们)(?:要|希望|想要|需要)|"
    r"(?:(?:our|my|the|your) )?(?:(?:main|primary|original|overall|final) )?"
    r"(?:goals?|objectives?|deliverables?|tasks?|requirements?)\b|(?:i|we) (?:want|need|would like)\b)", re.I)
_REQUEST = re.compile(
    r"(?:^|[.,;:!?。，；：！？]\s*)(?:(?:please |also |then |(?:could|can|would) you ){0,3}"
    r"(?:(?:build|run|test)(?! results?\b|\s*#?\d+\b(?:$|[.,:]|"
    r"\s+(?:is|was|has|took|ran|finished|completed|passed|failed)\b))|"
    r"add|archive|check|create|deliver|design|document|draft|ensure|export|fix|generate|implement|"
    r"include|keep|leave|make|preserve|produce|provide|refactor|retry|show|start|support|"
    r"give(?! or\b)|put|bring|set|send|list|review|translate|explain|describe|compare|split|combine|"
    r"move|rename|remove|change|replace|cancel|drop|switch|turn|return|summarize|refer|display|"
    r"treat|update|use|validate|verify|wait|write)\b|"
    r"(?:能不能|可以|请|请你|帮我|把|也|还要|另外|记得|需要|再|先){0,4}"
    r"(?:完成|制作|做|增加|加上|添加|保留|整理|提供|实现|支持|编写|写|生成|改进|修复|修一下|"
    r"检查|测试(?!结果)|验证|导出|设计|优化|输出|补充|交付))", re.I)
_NUMBERS = re.compile(r"\d+")
_STATUS = re.compile(
    r"^(?:进度(?:更新|记录)?|状态(?:更新|记录)?|检查点|耗时|测量|运行结果|测试结果|日志|"
    r"(?:progress|status|checkpoint|log|telemetry|measurement|timing|test result|observation)"
    r"(?: (?:report|update|sample))?\b)", re.I)


# Keep the number separate from identifiers and paths. Decimal timings
# can be written with or without a space before the unit.
_SAMPLE = re.compile(r"(?<![a-zA-Z0-9_./-])[0-9]{1,9}(?:\.[0-9]{1,6})?"
                     r"(?:(?=[munµμ]?s\b)|(?![a-zA-Z0-9_-]|\.\d))")
_RUN_COUNT = re.compile(
    r"\b(?:run|trial|batch|sample|pass|round|iteration|test|attempt|cycle|build)\s*#?\d+\b|"
    r"第\s*\d+\s*(?:轮|批|遍|次|组)|(?:编号|样本)\s*\d+", re.I)
_READING = re.compile(
    r"(?:^|[=:：]\s*|\b(?:was|in|about) )\d+(?:\.\d+)?\s*(?:[munµμ]?s\b|milliseconds?|seconds?|毫秒|秒)|"
    r"\b(?:counter|latency|elapsed|readout|timer|measured|counted|observed|recorded|finished|took|"
    r"reached|saw|clocked|reads|reports|reported|showed)\b|"
    r"耗时|用时|用了|计数|读数|测得|测到|看到|看了|跑完|计时", re.I)
# Weaker evidence than a measurement. A personal progress update can
# accompany a series, but first-person wording alone cannot establish one.
_PROGRESS = re.compile(
    r"\b(?:i|we)(?:['’]ve| (?:was|were|had|have|can see|[a-z]+ed)|"
    r"(?:['’](?:m|re)| am| are) (?:at|on|watching|looking|seeing|scrolling))\b|"
    r"(?:我|刚|这边|现在|当前).{0,20}(?:在|了|看到|有|能|是)|第\s*\d+\s*[\u4e00-\u9fff].{0,18}了", re.I)
_PAST = re.compile(r"\b(?:was|were|had|[a-z]{3,24}ed)\b|了", re.I)
_SIGNIFICANT = re.compile(
    r"\b(?:errors?|exception|failed|failure|broken|crash(?:ed)?|warning|regression|deadline|blocker|"
    r"missing|stuck|timeouts?|timed out|instead|change|replace|set|limit|please|expect(?:ed)?|needs?|want|"
    r"default|threshold|intervals?|minimum|maximum|"
    r"require[ds]?|requirements?|requests?|should|must|target|budget|at (?:least|most)|exactly|prefer|avoid)\b|"
    r"报错|异常|失败|出错|回退|告警|警告|阻塞|超时|崩溃|为空|修复|请|希望|需要|目标|上限|至少|最多|"
    r"改成|要求|换成|应该|默认|每隔|重试|别再",
    re.I)


def _serial_reports(groups, ranks):
    """Return turns belonging to a dense run of numbered measurements.

    Four observations in seven turns allow other work between readings.
    Match individual turns only. Never fill the gaps between matches.
    """
    recent = deque(maxlen=7)
    reports = set()
    for seq, group in groups.items():
        if ranks[seq] >= 90 or any(
                r["category"] != "goal" or r.get("turn_only") or r.get("paused_by")
                or r.get("review_turns") or r.get("restores") or r.get("restored_by")
                or r.get("conflict_with_turn") for r in group):
            continue
        text = group[0]["body"] if len(group) == 1 else " ".join(r["body"] for r in group)
        nums = _SAMPLE.findall(text) if len(text) <= 320 else []
        if not nums or len(nums) > 6 or _SIGNIFICANT.search(text):
            continue
        # A shared (counter - turn) still identifies an unfamiliar series.
        # Explicit readings can rotate through unrelated counters and clocks.
        reading = bool(_READING.search(text) or _SAMPLE.fullmatch(text.strip())
                       or _RUN_COUNT.fullmatch(text.strip(" .。")))
        if not (reading or _PROGRESS.search(text) or _RUN_COUNT.search(text)
                or len(nums) > 1 and _PAST.search(text)):
            continue
        while recent and seq - recent[0][0] >= recent.maxlen:
            recent.popleft()
        offsets = {int(n) - seq for n in nums if n.isdigit()}
        recent.append((seq, offsets, reading))
        if len(recent) < 4:
            continue
        if any(measured for _, _, measured in recent):
            reports.update(i for i, _, _ in recent)
            continue
        for offset in offsets:
            matches = [i for i, prior, _ in recent if offset in prior]
            if len(matches) >= 4:
                reports.update(matches)
    return reports


def _ranks(groups, priorities):
    """Recognize a request in any clause before comparing repetitions."""
    ranks = priorities.copy()
    for seq, group in groups.items():
        limits = [limit_text(r["body"]) for r in group]
        if any(r.get("hard_stop") or _STOP.search(s) for r, s in zip(group, limits)):
            ranks[seq] = 130
            continue
        if ranks[seq] >= 110 or any(r.get("paused_by") for r in group):
            continue
        if any(_CONDITION.search(s) for s in limits):
            ranks[seq] = 108
        elif any(_GOAL.match(r["body"].lstrip()) for r in group):
            ranks[seq] = 100
        elif any(_REQUEST.search(r["body"].lstrip()) or _DIRECTED.search(r["body"])
                 or s != r["body"] for r, s in zip(group, limits)):
            ranks[seq] = max(90, ranks[seq])
        elif (len(group) == 1 and _STATUS.match(group[0]["body"].lstrip())
              and not _SIGNIFICANT.search(group[0]["body"])):
            ranks[seq] = 10
    return ranks


def _diversify(groups, ranks, samples):
    """Prefer distinct work without imposing a sample limit on numbered tasks."""
    shapes = defaultdict(list)
    first = None
    for seq, group in groups.items():
        if seq in samples:
            ranks[seq] = 5
            continue
        if ranks[seq] >= 110 or any(r.get("paused_by") for r in group):
            continue
        if first is None and ranks[seq] >= 60:
            first = seq
        if sum(len(r["body"]) for r in group) <= 512:
            shape = tuple(_NUMBERS.sub("#", r["body"].casefold()) for r in group)
            shapes[shape].append(seq)
    for turns in shapes.values():
        if len(turns) < 2:
            continue
        for seq in turns:
            # Keep the original and latest parameters of a repeated request
            # competitive, without letting a long list crowd out distinct work.
            if ranks[seq] >= 90 and seq in (turns[0], turns[-1]):
                ranks[seq] = 70
            else:
                ranks[seq] = min(ranks[seq], 55 if seq == turns[-1] else 50)
    # Anchor the first active work item only after identifying telemetry.
    if first is not None:
        ranks[first] = max(98, ranks[first])
    if samples:
        # A terse qualifier may sit directly before or after a request or
        # rule. Break ties with distant prose without inferring a dependency.
        for seq in groups:
            if ranks[seq] == 60 and max(ranks.get(seq - 1, 0), ranks.get(seq + 1, 0)) >= 80:
                ranks[seq] = 65


def _bundle(seq, groups, chosen, sizes, space):
    """Plan a whole change with its still-eligible supporting evidence."""
    needed = set()
    todo = [seq]
    while todo:
        i = todo.pop()
        if i in needed or i in chosen or i not in groups:
            continue
        space -= sizes[i]
        if space < 0:
            return None
        needed.add(i)
        for r in groups[i]:
            todo.extend(r.get("review_turns", ()))
            todo.extend(r.get("restores", ()))
            for link in ("paused_by", "conflict_with_turn", "restored_by"):
                if r.get(link):
                    todo.append(r[link])
    return needed


def select(groups, priorities, sizes, space, *, evidence=None, sources=None):
    if evidence is None:
        ranks = _ranks(groups, priorities)
        samples = _serial_reports(groups, ranks)
    else:
        ranks, samples, boosted, local_ranks, pool = evidence
        automatic = {n for n in boosted if groups[n][0].get("recovered_from_turn")}
        if pool or automatic:
            # Repetition is only a hint. It must not evict unrelated evidence
            # that classic selection would keep. Preserve deliberate ratings.
            preserved = _choose(groups, sizes, space, ranks.copy(), samples.copy(), boosted - automatic) - pool
            return _choose(groups, sizes, space, local_ranks if pool else ranks,
                           samples | pool, boosted, preserved)
        if not boosted and sources and len(groups) >= 8:
            from .decisions import prioritize
            from .focus import balance
            promoted = prioritize(groups, ranks, sources, samples)
            chosen = _choose(groups, sizes, space, ranks, samples, boosted)
            chosen = balance(groups, sources, priorities, ranks, sizes, space, chosen)
            for n in promoted & chosen:
                groups[n][0]["memory_focus"] = True
            return chosen
        return _choose(groups, sizes, space, ranks, samples, boosted)
    return _choose(groups, sizes, space, ranks, samples, ())


_NARRATIVE = re.compile(
    r"\b(?:(?:i|we|he|she|they|it) (?:only|always) (?:saw|had|was|were|[a-z]{3,22}ed)|"
    r"(?:was|were|had) (?:only|always))\b", re.I)


def _ties(groups, ranks):
    """Separate clear requests from past observations within the same tier.

    Never change the rank at which a missing guard cuts off weaker turns.
    If there is a later change, don't favor an earlier open question.
    """
    from .adaptive import _ANCHOR, _AUTHORITY
    from .assist import _CHANGE, _REVISED
    from .continuity import BOUNDARY
    ties = {}
    questions = []
    for n, group in groups.items():
        if ranks[n] == 90:
            if any(limit_text(r["body"]) != r["body"] for r in group):
                questions.append(n)
        elif ranks[n] == 120 and len(group) <= 3:
            text = " ".join(r["body"].strip() for r in group)
            # 'Only' and 'always' modifying a past observation can look
            # like global rules. Never discount a second boundary.
            if (_NARRATIVE.search(text) and not BOUNDARY.search(_NARRATIVE.sub(" ", text, count=1))
                    and not any(r.get("slot") for r in group)
                    and not any(c.isdigit() for c in text)
                    and not any(p.search(text) for p in (
                        _REQUEST, _DIRECTED, _GOAL, _CONDITION, _AUTHORITY, _SIGNIFICANT, _ANCHOR))):
                ties[n] = -1
    if questions:
        # A newer request wins on recency. Only pass older questions
        # ahead of observations such as "While sorting ... I saw ...".
        from .focus import _UPDATE
        since = min(questions)
        for n in reversed(groups):
            if n <= since:
                break
            revised = _REVISED.search if ranks[n] >= 90 else _REVISED.match
            if (ranks[n] >= 110 or (ranks[n] == 90 and not all(
                    _PAST.search(r["body"]) for r in groups[n]))
                    or any(_CHANGE.search(r["body"]) or _UPDATE.search(r["body"])
                           or revised(r["body"].strip()) for r in groups[n])):
                since = n
                break
        ties.update((n, 1) for n in questions if n >= since)
    return ties


def _choose(groups, sizes, space, ranks, samples, boosted, preserved=()):
    _diversify(groups, ranks, samples)
    for seq in boosted:
        floor = 104 if ranks[seq] >= 90 else 79
        ranks[seq] = max(floor, ranks[seq])
        samples.discard(seq)
    chosen = set(preserved)
    space -= sum(sizes[i] for i in chosen)
    blocked = 0
    reserved = False
    spare_samples = max(0, 2 - len(chosen & samples))
    ties = _ties(groups, ranks)
    for seq in sorted(groups, key=lambda i: (-ranks[i], -ties.get(i, 0), -i)):
        if seq in chosen:
            continue
        rank = ranks[seq]
        if rank < blocked:
            break
        if seq in samples and not spare_samples:
            break
        if rank < 110 and all(r.get("paused_by") for r in groups[seq]):
            # Under pressure the explicit pause is enough. Leave the
            # suspended imperative in recall until the user resumes it.
            continue
        if rank < 80 and not reserved:
            # Prefer one short, grounded scope check to a few more lines
            # of chatter. The final formatter may use additional free space.
            cue, _ = host_check(groups, chosen, min(space, 88))
            space -= len(cue.encode())
            reserved = True
        if space < 1:
            break
        bundle = _bundle(seq, groups, chosen, sizes, space)
        if bundle is None:
            # A missing restriction can qualify an edit, too. A visible
            # condition must not be replaced by a detached launch instruction.
            if rank >= 110:
                blocked = max(blocked, rank)
            continue
        if seq in samples:
            spare_samples -= 1
        chosen.update(bundle)
        space -= sum(sizes[i] for i in bundle)
    return chosen
