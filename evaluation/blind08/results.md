# What survived the handoff? · 压缩后还记得什么？

[中文解读](#zh) · [Run locally / 本机复算](#run) · [First replay / 首轮](README.md)

**One repeatable recovery, with a counterexample.** In a synthetic desk-booking
task, the summary and turn 4 said 28 days. Turn 11 changed it to 21. Only the
new ordering put that correction into the handoff. Readers chose 28 before and
21 after, both initially and in three paired repeats. In a photo-export task
the same change cost a watermark correction and brought back an obsolete image
size. The summary still had the right watermark. [Both histories, h05 and h06](transfer/slow-h.json)

[How much is lost at smaller budgets? · 缩小预算会漏掉什么？](pressure/README.md)

## What we tested

The [first replay](README.md) exposed a regression. We kept it, changed the
code and froze [a second build](repeat/candidate.txt) before opening new
questions and task sets. The [first long test](long/protocol.md) went badly.
We used it to develop [one more change](transfer/candidate.txt) to priority
when the handoff fills up. It can favor an explicit revision or a saved
setting among ordinary requests. It does not infer that a different request
is cancelled. The [transfer set](transfer/protocol.md) was opened only after
the new code and the input hashes were frozen.

All histories, summaries and questions are synthetic. Authors, readers and
graders were assistants from one model family working in separate contexts.
The readers saw no labels or answer keys. They could infer a condition from
the format. The histories are in Chinese and English. No live projects, host
summarizers, provider billing or human outcomes are measured here.

<a name="tasks"></a>
## Can the reader return the right settings?

Each task starts with five initial settings, a supplied summary, a handoff
where applicable and a final user message. Eight summaries are accurate,
eight omit an edit and eight retain an old value. This mix is deliberately
difficult. Return the complete object. One wrong value, JSON type, missing
key or extra key fails the task. A plausible synonym can fail too, such as
`手动` in place of `主持人手动`. We retained the original strict scores.
All conditions received the same 24 tasks **within each exercise**.
Never pool the three exercises as independent estimates for one release.

- **Short** has 394 user turns, 14–19 per task. [Design](config/protocol.md) · [Scores](config/scores.json)
- **Long** has 1,048 turns, 37–48 per task. [Design](long/protocol.md) · [Scores](long/scores.json)
- **Transfer** has 1,033 new turns, 38–48 per task. [Design](transfer/protocol.md) · [Scores](transfer/scores.json)

**Before** is `3db8f8f`. **After** is `0add4e2`. The reference release is
v0.7.0. **Recent** fits a contiguous suffix of complete turns. **Ends** uses
up to a third of the available space for the beginning and fills the rest
from the end. Both simple methods include the same header and minimal JSON.
Standard handoffs use default local selection. **Review + compact** combines
two optional settings and permits up to 512 more bytes before formatting.
It cannot isolate either option's effect.

**Exact** counts complete tasks out of 24. The next three columns split
exact tasks by supplied summary, out of eight each. **Fields** is out of
120. **Unwanted edits** counts initially correct settings that became wrong
(out of 35, 33 and 35 respectively). No unexpected keys occurred. Bytes
are total UTF-8 handoff input excluding the common task and answer.

| Set | Method · byte budget | Exact | Accurate | Missing | Old | Fields | Unwanted edits | Bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Short | Summary alone | 8 | 8 | 0 | 0 | 104 | 0 | 0 |
| Short | Recent 3,600 | 24 | 8 | 8 | 8 | 120 | 0 | 67,721 |
| Short | v0.7.0 3,600 | 24 | 8 | 8 | 8 | 120 | 0 | 77,811 |
| Short | Before 3,600 | 24 | 8 | 8 | 8 | 120 | 0 | 77,811 |
| Short | Recent 1,600 | 18 | 8 | 4 | 6 | 114 | 0 | 36,378 |
| Short | v0.7.0 1,600 | 17 | 8 | 3 | 6 | 113 | 0 | 36,896 |
| Short | Before 1,600 | 18 | 8 | 4 | 6 | 114 | 0 | 36,895 |
| Short | Before review + compact 1,600 | 17 | 8 | 4 | 5 | 113 | 0 | 32,674 |
| Long | Summary alone | 8 | 8 | 0 | 0 | 102 | 0 | 0 |
| Long | Recent 3,600 | 13 | 8 | 3 | 2 | 107 | 0 | 84,193 |
| Long | Ends 3,600 | 13 | 8 | 3 | 2 | 107 | 0 | 84,489 |
| Long | v0.7.0 3,600 | 13 | 7 | 3 | 3 | 107 | 1 | 85,842 |
| Long | Before 3,600 | 11 | 7 | 2 | 2 | 105 | 1 | 85,862 |
| Long | Before review + compact 3,600 | 11 | 7 | 2 | 2 | 105 | 1 | 72,391 |
| Transfer | Recent 3,600 | 12 | 8 | 1 | 3 | 108 | 0 | 84,635 |
| Transfer | Ends 3,600 | 10 | 8 | 0 | 2 | 105 | 1 | 84,702 |
| Transfer | v0.7.0 3,600 | 13 | 6 | 3 | 4 | 109 | 1 | 85,720 |
| Transfer | Before 3,600 | 13 | 6 | 3 | 4 | 108 | 1 | 85,548 |
| Transfer | After 3,600 | 16 | 8 | 3 | 5 | 111 | 0 | 85,474 |
| Transfer | After review + compact 3,600 | 13 | 5 | 3 | 5 | 107 | 2 | 71,963 |

At 1,600 bytes, Before tied Recent on Short with four gains and four losses.
On Long it lost two to v0.7.0 and gained two while losing four to Recent.
We did not ask new readers to rescore Long after tuning. On Transfer, After
gained three and lost none against Before and v0.7.0, gained five and lost
one against Recent, and gained seven and lost one against Ends. Review +
compact lost three relative to After and gained none. Input savings alone
are a poor reason to enable extra review.

<a name="controls"></a>
## How much did the input actually change?

**Two of the three apparent wins used identical handoffs** (g01, g02).
Only five tasks received different handoffs versus Before. We repeated all
24 tasks with three fresh pairs of readers, alternating conditions in the
same order within a pair. These are repeat readings of known tasks. Other
items in a batch may affect answers. [Follow-up design](transfer/recheck/protocol.md)
· [Paired scores](transfer/recheck/scores.json)

| Inputs | Exact before → after | Gains / losses | Where |
| --- | --- | --- | --- |
| Different · 5 tasks | 4→5, 4→5, 4→5 | +3 / −0 across 15 readings | h05 each time |
| Identical · 19 tasks | 9→10, 8→8, 10→10 | +1 / −0 across 57 readings | g01 once |

The repeated result is about **one distinct correction**. The 16/24 score
does not establish three improvements from the code.

### Did the whole original turn arrive?

After opening each result, separate assistants labeled the current source
turns and earlier conflicting settings, using the messages and expected
configuration. Four annotators split the first long set. Two independently
labeled the transfer set and agreed, including the ambiguous temporary
instruction in g04 turn 18. For each field, count a hit only when all quoted
parts of at least one annotated turn reconstruct the exact message. Count
a superseded setting even when its replacement is also present. The summary
and initial object can still supply values. These diagnostics count fields
and do not rescore the answers.

| Method | Long current /120 | Long superseded /32 | Transfer current /120 | Transfer superseded /46 |
| --- | ---: | ---: | ---: | ---: |
| Recent | 57 | 4 | 60 | 8 |
| Ends | 48 | 11 | 48 | 13 |
| v0.7.0 | 49 | 11 | 63 | 12 |
| Before | 49 | 10 | 64 | 11 |
| After | 64 | 9 | 67 | 12 |

After versus Before gained 15 current sources and lost none on the
development set. On Transfer it gained four and lost one. It also added
one superseded setting there. [Development labels](long/evidence) ·
[Transfer labels](transfer/evidence) · [Exact reconstruction](source_turns.py)

<a name="questions"></a>
## What can an extra question recover?

This [second replay](repeat/protocol.md) used **Before**, prior to the final
ranking change. Six new readers answered 24 questions requiring two facts
with correct source turns. Two graders agreed on all 288 fact ratings.
Every supplied target was answered and cited correctly. The rest were
abstentions. Count unrelated turns only in question supplements. Costs
include the handoffs and supplements for the 24 questions. Token estimates
use locally cached `o200k_base` with tiktoken 0.14.0, excluding host
framing, questions and output. [Measurements](repeat/report.json) ·
[Grading](repeat/scores.json) · [Answers](repeat/readings)

| Condition | Correct with source /48 | Both correct /24 | Other turns | Bytes | Est. tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| v0.7.0 · review 900 | 20 | 4 | 12 | 27,203 | 7,318 |
| Before · off 900 | 7 | 0 | 0 | 19,919 | 5,452 |
| Before · review 900 | 20 | 3 | 7 | 26,250 | 7,105 |
| Before · off 1,412 | 13 | 0 | 0 | 32,230 | 8,919 |
| Before · review 900 compact | 20 | 3 | 7 | 24,150 | 6,518 |
| Before · off 1,164 | 10 | 0 | 0 | 26,200 | 7,212 |

At 900 bytes review supplied eight facts initially and twelve more on
follow-up. Against v0.7.0 with review, one pair was gained and two lost.
One of 48 unrelated prompts received an unwanted supplement, down from
five. We counted the ambiguous profile question. With review off there
were none. At 3,600 bytes there were none in either mode.

At 3,600 bytes without reader scoring, review reached 47/48 sources and
23/24 pairs, versus 48/48 and 24/24 in v0.7.0. Both releases reached
46/48 and 22/24 with review off. Compact formatting reduced the review
input estimate from 22,219 to 18,778 tokens with the same target coverage.
On the separate single-detail exercise, both releases recovered only
2/48 positives with review, zero with it off. All 48 negative controls
stayed quiet. These fixtures are difficult for conservative matching.

**Stale instructions remain a serious limitation.** In 24 new sessions
with two checkpoints each, both releases kept 226/228 required excerpts at
authored budgets, left three actions without their guard and replayed 118/132
stale targets. At 3,600 bytes they kept 228/228 and had no guard gaps, yet
replayed 124/132 stale targets. For both budgets, 39 checkpoints contained
stale targets, only 9/48 passed the complete check and 0/24 sessions passed
both checkpoints. Simply including more text can make old choices resurface.

<a name="live"></a>
## Can a reader tell which instructions still apply?

We reused the 24 **known** synthetic histories above. Ten separate contexts
from one assistant family each saw one checkpoint per project, with neither
a summary nor access to the project. We explicitly asked for the exact turn
numbers of all current goals and rules. Each condition had one response per
checkpoint. Budgets were 1,200–2,840 bytes. A pass requires exactly the right
IDs, with a complete quote for each. No retries or reader consensus.

| Input | Exact / 48 | Goals / 112 | Rules / 116 | Stale shown / chosen | Actions missing a rule | Total bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Recent complete turns | 19 | 74 | 91 | 41 / 0 | 13 | 82,793 |
| v0.7.0 | 43 | 111 | 115 | 116 / 3 | 3 | 78,328 |
| Standard | 44 | 111 | 115 | 116 / 2 | 3 | 78,244 |
| Compact only | 44 | 111 | 115 | 116 / 3 | 3 | 66,571 |
| Review only | 45 | 111 | 115 | 116 / 1 | 3 | 78,244 |

Standard gained 26 checkpoints and lost one against recent turns. It missed
a goal at C20-2 and a rule shared by three actions at C24-2. Readers kept
an obsolete turn at C17-2 and C23-2. The table counts complete stale quotes
only. The earlier 118 count also included partial matches. A reader can pass
here by ignoring stale quotes that would fail the earlier delivery check.

**The one-point differences cannot establish a version or review gain.**
Standard and v0.7.0 sent identical bytes for 44/48 items, including the only
changed score (C16-2). Review added nothing to any of these 48 inputs.
Choosing turn IDs on request does not establish that an agent would follow
the restrictions during work. [Protocol](live/protocol.md) ·
[Inputs by reader](live/manifest.json) · [Responses](live/answers) ·
[Paired results](live/scores.json) · [Scorer](live_turns.py)

<a name="zh"></a>
## 中文解读

**三次复测都答对了同一处改口。** 共享工位的预约上限原定为 28 天，第 11 轮改成
21 天，摘要仍写着 28 天。调整排序后，交接里出现了第 11 轮的原话，三次对照都从
28 改答 21。另一个图片导出任务却漏掉了水印的新要求，旧尺寸又挤进交接。两题可在
[同一份输入](transfer/slow-h.json)里查看，编号为 h05、h06。

[配置任务表](#tasks)中的 Before 为排序调整前，After 为调整后。每组 24 题，每题
5 项设置。摘要准确、漏掉一次更改、保留一个旧值各 8 题。全对要求键名、值和 JSON
类型都匹配。语义接近的说法也可能判错。三组分别计分。短任务里，单靠最近几轮就
能全对。首批长任务里，调整前只对了 11 题，低于旧版和简单方法的 13 题。我们用
这批题改进排序，保留当时的成绩。

新一批 24 个长任务的初次作答有 16 题全对，旧版和调整前各 13 题，最近原话 12 题，
首尾拼接 10 题。紧凑格式加额外核对只有 13 题，还误改了两个原本正确的字段。
它同时切换两项设置，无法分离各自的影响。原话和答案已经全部保存。

[同输入对照](#controls)揭示了波动。调整前后只有 5 题交接内容不同，多答对的
3 题中有 2 题收到完全相同的原话。另找三对阅读者重做全部题目，交接不同的 5 题
每次都从 4 题全对升到 5 题，反复找回的都是 h05。其余 19 题重复三次也出现
一次分差。按完整原话逐字核对，新排序在首批长任务中多保留 15 项最终设置，未丢
原有项。新一批多带回 4 项、漏掉 1 项，同时多带回 1 项旧设置。这项诊断是在看过
结果之后另做的，计数不代表用户成功率。

[追问复测](#questions)使用排序调整前的版本。900 字节时，开启核对找回并引对
20/48 条，全部答对两项的只有 3/24 题，旧版为 4/24。48 条无需补充的消息里误补
1 次，旧版误补 5 次。3,600 字节时，两版都没有误补。单项追问另测 48 个正例，
开启核对也只找回 2 个。还有 24 段反复改口的会话，即便默认预算把 228 个必需片段
全部带回，仍同时带回 124/132 个旧要求。48 个检查点严格通过 9 个，没有会话连续
通过两次。只扩大预算无法解决旧要求残留。

[让助手挑出仍生效的要求](#live)时，结果又不同。我们沿用已知的 24 段合成会话，
按各自的 1,200 至 2,840 字节预算交接两次。10 个独立上下文只看原话，点名选出
当前目标和限制的轮次。每组每题只答一次，要求不多选、不漏选且有完整原文。
48 题中，最近原话全对 19 题，旧版 43 题，新版和紧凑格式各 44 题。相比只看
最近原话，新版多对 26 题，少对 1 题。新版有两次误选旧要求，一次漏掉目标，
一次漏掉三项操作共用的限制。表中只数完整出现的旧要求。即使交接夹带了旧话，
阅读者仍有机会排除它，因而和上面的严格交接检查是两种计分方式。

新旧版唯一得分变化的那题，输入逐字节相同。开启核对后全对 45 题，但这一组
没有触发额外提示，48 题的输入与默认模式全部相同。这两处差异都不能归功于
功能改动。明确要求挑出轮次，也无法说明实际开发时助手会主动遵守所有要求。

材料全部为合成样本，编写者、阅读者和评分者来自同系列助手的不同上下文。未接触
真实用户记录，也未测试真实项目执行、服务商账单或幻觉发生率。

<a name="run"></a>
## Run locally · 本机复算

Use a full Git clone with the original candidate commits and Python 3.10+.
The commands read the archived answers, rebuild inputs and check scores
locally. No new model calls. For the optional token estimate install
tiktoken and cache its vocabulary separately. Use a fresh output directory.

```sh
python -IB evaluation/blind08/replay.py --repeat --tokens auto --out .cache/repeat-08
python -IB evaluation/blind08/readers.py --repeat
python -IB evaluation/blind08/config_tasks.py
python -IB evaluation/blind08/config_tasks.py --long
python -IB evaluation/blind08/config_tasks.py --transfer
python -IB evaluation/blind08/recheck.py
python -IB evaluation/blind08/live_turns.py
python -IB evaluation/blind08/source_turns.py --current
python -IB evaluation/blind08/source_turns.py --transfer --current
```

`--current` on the last two lines also compares all 48 standard packets with
the pinned post-change candidate. Omit it when testing a newer selection rule.
To try new code on the question set, add `--current` to `replay.py` and use
a different output directory. This produces development measurements only.

使用包含完整提交历史的仓库。命令会重新生成交接并复算已保存的答案，不会发起模型
请求。最后两行的 `--current` 还会核对当前源码与冻结版本的 48 份默认交接是否逐字
相同。往后有意改变筛选逻辑时可去掉该参数。
