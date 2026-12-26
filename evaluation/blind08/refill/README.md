# Should we spend the bytes we saved?

[中文](#zh) · [Selection plan](protocol.md) · [Reference plan](references.md) · [Per-case changes](scores.json) · [Replay](../refill.py)

**We left both ideas out of the product.** Reusing the space restored
more requirements, including some that had already been cancelled.
Quoting the preceding message fixed one known example but failed to
complete a single extra reference pair in the new exercise.

The [published compact format](../../../docs/review.md#release-08)
keeps the original quotes and metadata. Here we tried adding whole
turns after compaction. Each candidate had to keep the original rows
byte for byte, reconstruct exactly, and stay within the actual length
of the original standard handoff. No model read these experimental
packets. This measures text selection only.

## More quotes

Three independent contexts from the same assistant family wrote 24 new
synthetic coding histories in [Chinese](m.json), [English](n.json) and
[mixed language](p.json). They contained 800 user messages, 27–40 per
history, totaling 4,281–6,120 UTF-8 bytes per session. Authors labelled
401 required turns, 78 obsolete turns and 69 action–rule pairs. None
of those labels are available to the selector. We froze the plans and
[selector](../refill.py) before opening these new cases.

A second pass increases the planner's internal budget once by the number
of bytes saved by compact formatting. It keeps the new packet only if
it passes the checks above. A narrower variant also requires each added
turn to contain a row categorized as a rule.

| Base cap | Method | Required / 401 | Obsolete / 78 | Rule gaps / 69 | Changed sessions | Sent bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 3,600 | Released compact | 261 | 18 | 15 | 0 | 73,212 |
| 3,600 | Second pass | 281 | 23 | 15 | 19 | 81,154 |
| 3,600 | Rules only | 261 | 18 | 15 | 0 | 73,212 |
| 1,800 | Released compact | 129 | 3 | 15 | 0 | 36,198 |
| 1,800 | Second pass | 140 | 6 | 15 | 17 | 39,340 |
| 1,800 | Rules only | 135 | 4 | 15 | 9 | 37,849 |

The standard packets occupied 85,213 and 41,418 bytes respectively.
Coverage of required turns improved on 16 sessions at the primary cap.
The extra stale turns were m03 #20, m04 #16, m07 #28, p01 #28 and p06 #19.
At 1,800 they were m01 #9, n03 #19 and n06 #28. The rules-only variant
also brought back n06 #28. No candidate lost a required turn or changed
any action–rule gap. No session passed the [strict rubric](../pressure/README.md)
in any of the six conditions.

On the separate, **already known** 30 pressure cases with authored caps,
the second pass changed 11 packets. It kept 104/169 required turns instead
of 102, exposed 11/46 old choices instead of 9 (b10 #14 and c04 #3),
and left 10 gaps. Rules only changed nothing. Both failed the criteria
in the [plan](protocol.md).

## What does “same deal” mean?

In [j2](../coding/README.md#long), adding turn 30 next to 31 repaired
the input. It took 3,158 bytes versus 2,924 compact and 3,581 standard.
We already knew which turn was missing. We did not re-grade the original
implementers on that new input.

Three new contexts wrote [eight English](x.json), [eight Chinese](y.json)
and [eight mixed](z.json) sessions with one labelled reference per session.
They included 568 user turns in total, 20–26 per session, 2,821–3,705 bytes.
In 15 cases the reference was adjacent. In nine it referred further back.

| Cap | Completed pairs / 24 | Reference present without its full parent | Compact bytes | With predecessor |
| --- | ---: | ---: | ---: | ---: |
| 1,800 | 1 → 1 | 7 → 7 | 36,011 | 36,188 |
| 3,600 | 17 → 17 | 3 → 3 | 72,410 | 72,588 |

At each cap **only y08 changed**. The phrase about a waveform stopping
along with playback triggered a match. It added turn 2, a valid offline
requirement, unrelated to the annotated pair at 20 and 21. No extra stale
turns entered. Required turns rose from 161 to 162 and 329 to 330 out of
395. Keeping the preceding sentence by default would not solve this case.

Annotation is selective. For instance, x01 #23, y06 #24 and z07 #23
include further constraints absent from the required lists. We preserved
the authors' labels and report the intended pairs separately. These
stress tests do not estimate how often a normal conversation fails.

<a name="zh"></a>
## 中文解读

**省下的空间先留给用户。** 额外补原话要保留标准交接中每一行，实际字节不能
超过标准交接。三组新出题者写了 24 段对话、800 条消息。3,600 字节下，二次
筛选让 16 段对话多带回必要内容，合计从 261/401 提高到 281/401。但同时把已
过期内容从 18 条增至 23 条。只允许补有规则的轮次时，一段也没改善。缩到
1,800 字节，两种方案分别多带回 3 条和 1 条过期内容。各档仍有 15 处操作缺少
配套条件。上表列出所有得失，对应轮次在[归档](scores.json)里。

**“备选词也一样”里的“一样”指什么？** 在已知失败的 [j2](../coding/README.md#zh)
里，实验能把第 30 轮找回来。原紧凑交接 2,924 字节，加回后 3,158 字节，仍低于
标准交接的 3,581 字节。这里只核对输入，没有重算代码成绩。

另外三组出题者新写了 24 段对话、568 条消息。15 处引用指向上一轮，9 处隔了
其他消息。1,800 字节下，原本只有一对完整，试过后仍然只有一对。3,600 字节下
都是 17 对。唯一改变的 y08 里，“暂停了它也跟着停住”让程序把第 2 轮的离线
要求带了回来。那句要求确实还有效，却和第 20、21 轮的目标引用无关。

两项实验都没有通过预先写好的条件。结果只反映挑选出的文字。出题人标注的要求
也有遗漏，例如 y06 第 24 轮限制日志内容。保留原始标注，便于复查。需要判断
指代时，可在源码版的记忆详情中展开前后原话，不增加发给助手的内容。

## Reproduce · 复现

Run with Python 3.10+ in a full Git checkout. This replays only synthetic
cases against the pinned v0.8.0 source and checks the archived hashes,
counts and turn IDs. Both the data and the experiment stay local.

```sh
python -IB evaluation/blind08/refill.py
```
