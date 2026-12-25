"""Lexical evidence for one conversation. No embedding index or model calls."""
from __future__ import annotations

from collections import Counter
from heapq import nlargest
from math import log
import re
import unicodedata

_HAN_SEP = re.compile(
    r"之前|以前|当[初时]|先前|上[回次面]|前[文面]|原[来先本定]|最[初早]|刚[才刚]|"
    r"还?记得|我想(?:问|看|查|确认)|请问|麻烦|帮我|提醒|回忆|再说|"
    r"我[们俩]?|你们?|咱[们俩]?|那个|这个|一下|有没|到底|具体|最后|"
    r"说好|说过|提过|提到|讨论过|约定|敲定|商量|决定|确定|"
    r"定下[来]?|选[了定]|(?:设|定|配|用|说|挑|选|写|报|填)[为成到的是了过]|"
    r"多少|多[大久长宽高]|什么|啥|哪[个边种里]?|几|来着|的|是|为|把|将|吗|呢|[^\u4e00-\u9fff]+")
_STOP = frozenset((
    "what which where when how many much long big large wide high often this that it again once we i "
    "you our my your the in of for at as on is are was were did do had have has been would can could me "
    "please before previously previous earlier last time back then original originally initial initially "
    "remind remember recall say said settle settled mention mentioned agree agreed decide decided set "
    "pick picked use used choose chose chosen specify specified call called talk talked discuss discussed "
    "about one value number exact exactly description message give gave according per "
    "want wanted choice went put mine ours ago tell told so if up out by more with from to or"
).split())


_WORDS = re.compile(r"[a-z0-9_-]+|[^a-z0-9_\s-]")


def _word_groups(question):
    run = []
    for match in _WORDS.finditer(question.casefold()):
        word = match[0]
        if len(word) >= 3 and word not in _STOP and word[0].isalpha():
            run.append(word)
        else:
            if len(run) > 1:
                yield run
            run = []
    if len(run) > 1:
        yield run


def _normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).strip("。?.!！ ")


def _features(text):
    # Never join a phrase across two source spans. Framing and question
    # words do not make a useful key by themselves.
    for chunk in _HAN_SEP.split(text):
        for i in range(len(chunk) - 2):
            yield chunk[i:i+3]
    for words in _word_groups(text):
        for left, right in zip(words, words[1:]):
            if left != right:
                yield (left, right)


def related(groups, query, limit, sources):
    """Return related evidence only on explicit request, never as an answer.

    Rarity is estimated in the currently visible session. A shared product
    name counts less than a specific component in a long discussion of it.
    """
    question = _normalize(query)
    keys = set(_features(question))
    if not keys:
        return []
    scored, frequency = {}, Counter()
    echoes = {s["seq"] for s in sources if s["seq"] in groups and _normalize(s["body"]) == question}
    for seq, group in groups.items():
        if seq in echoes:
            continue
        spans = [_normalize(row["body"]) for row in group]
        if question in spans or question == " ".join(spans):
            continue  # The just-submitted question is not its own answer.
        shared = {key for span in spans for key in _features(span) if key in keys}
        if not shared:
            continue
        active = any(row["state"] == "active" and row["category"] != "note" for row in group)
        scored[seq] = shared, active
        frequency.update(shared)
    # No persistence. Use deterministic addition even with randomized hashing.
    weights = {k: 1 + log((1 + len(groups)) / (1 + n)) for k, n in frequency.items()}

    def rank(seq):
        shared, active = scored[seq]
        return sum(sorted(weights[k] for k in shared)), active, seq

    return nlargest(limit + 1, scored, key=rank)
