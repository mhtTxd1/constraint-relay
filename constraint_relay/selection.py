"""Choose complete turns when a handoff cannot fit every active excerpt.

This is a read-time ordering policy. Never retire a quote, infer completion,
grant permission, or rewrite the user's words based on these features.
"""
from collections import Counter
import re

from .scope_review import host_check


# Explicit prohibitions outrank unrelated positive preferences. Capture
# wording common in requests that sound less formal than a policy.
_STOP = re.compile(
    r"禁止|严禁|不要|不得|不许|不能|请勿|不允许|不准|未经|除非|没有.{0,10}确认|"
    r"(?:先|千万|暂时)?别(?:碰|改|删|推送|发布|提交|动|部署)|"
    r"等.{0,20}(?:确认|批准|许可|授权|同意)|(?:撤回|收回|撤销).{0,40}(?:许可|授权|权限)|"
    r"\b(?:withdraw|revoke|rescind|withhold)(?:n|s|ing|d)?\b.{0,40}\b(?:consent|permission|approval|authority)|"
    r"\b(?:wait for|pending|subject to|requires?)\b.{0,32}\b(?:approval|confirmation|permission|sign[- ]off|consent)\b|"
    r"\b(?:never|do not|don't|must not|cannot|can't|unless|forbidden|no (?:push|commit|deploy))\b",
    re.I)
_GOAL = re.compile(
    r"^(?:(?:主要|核心|最终|首要|最初|本次|项目|当前)?(?:目标|目的|任务|需求|交付物)|"
    r"(?:我|我们)(?:要|希望|想要|需要)|"
    r"(?:(?:our|my|the|your) )?(?:(?:main|primary|original|overall|final) )?"
    r"(?:goals?|objectives?|deliverables?|tasks?|requirements?)\b|(?:i|we) (?:want|need|would like)\b)", re.I)
_REQUEST = re.compile(
    r"^(?:(?:please |also |then |(?:could|can|would) you ){0,3}"
    r"(?:add|build|create|deliver|design|document|draft|ensure|export|fix|generate|implement|"
    r"include|keep|make|preserve|produce|provide|refactor|support|update|write)\b|"
    r"(?:能不能|可以|请|请你|帮我|把|也|还要|另外|记得|需要|再|先){0,4}"
    r"(?:完成|制作|做|增加|加上|添加|保留|整理|提供|实现|支持|编写|写|生成|改进|修复|导出|设计|优化|输出|补充|交付))", re.I)
_NUMBERS = re.compile(r"\d+")
_STATUS = re.compile(
    r"^(?:进度(?:更新|记录)?|状态(?:更新|记录)?|检查点|耗时|测量|运行结果|测试结果|日志|"
    r"(?:progress|status|checkpoint|log|telemetry|measurement|timing|test result|observation)"
    r"(?: (?:report|update|sample))?\b)", re.I)


def _ranks(groups, priorities):
    """Diversity before repetition. Repeated requests remain independent.

    Give the first active work item a place alongside recent work, so that
    long runs of increasingly numbered progress updates don't erase it.
    Neither guards nor corrections are subject to this downranking.
    """
    ranks = priorities.copy()
    shapes = {}
    first = None
    for seq, group in groups.items():
        if any(row.get("hard_stop") or _STOP.search(row["body"]) for row in group):
            ranks[seq] = 130
            continue
        if ranks[seq] >= 110 or any(r.get("paused_by") for r in group):
            continue
        text = group[0]["body"].lstrip()
        if _GOAL.search(text):
            ranks[seq] = 100
        elif _REQUEST.search(text):
            ranks[seq] = max(90, ranks[seq])
        elif _STATUS.search(text) and len(group) == 1:
            ranks[seq] = 10
        if len(group) == 1 and len(text) <= 512:
            shapes[seq] = _NUMBERS.sub("#", text.casefold())
        if first is None and ranks[seq] >= 60:
            first = seq
    counts = Counter(shapes.values())
    seen = set()
    for seq in reversed(shapes):
        shape = shapes[seq]
        if counts[shape] >= 2:
            # Multiple rounds of telemetry can rotate between templates.
            # Let independent requests win ties against *every* member of a
            # repeated shape, even if the latest sample appeared just now.
            ranks[seq] = min(ranks[seq], 50 if shape in seen else 55)
        seen.add(shape)
    if first is not None:
        ranks[first] = max(98, ranks[first])
    return ranks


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
            for link in ("paused_by", "conflict_with_turn"):
                if r.get(link):
                    todo.append(r[link])
    return needed


def select(groups, priorities, sizes, space):
    ranks = _ranks(groups, priorities)
    chosen = set()
    blocked = 0
    reserved = False
    for seq in sorted(groups, key=lambda i: (-ranks[i], -i)):
        if seq in chosen:
            continue
        rank = ranks[seq]
        if rank < blocked:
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
        chosen.update(bundle)
        space -= sum(sizes[i] for i in bundle)
    return chosen
