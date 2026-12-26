# Did the code work? · 压缩后写出来的代码能用吗？

[中文](#zh) · [Long sessions](#long) · [Reproduce / 复现](#run) · [Protocol](protocol.md)

**A recent window and Relay each passed 20/24 in the first exercise.**
In the second, recent messages won 24/24 to 22/24. The two
methods lost different decisions. On an album page picker, the recent
window missed the rule to show every page of an album with eight or fewer
pages. In a print estimator, Relay missed a later correction to the number
of labels per sheet. Both differences repeated.

## First exercise · 12 small functions

Three independent contexts wrote 12 synthetic coding histories, 191 user
messages, partial Python functions, summaries and 93 hidden examples. Eight
fresh contexts each saw 12 tasks, without the checks, task IDs or condition
names. Each condition received two implementations of each task. Authors,
implementers and reviewers were different contexts of the **same assistant
family**. This is an offline diagnostic. The summaries were intentionally
written for the exercise, not captured from a host.

The same starter and summary accompanied every condition. Added excerpts
had 1,700–2,900 byte budgets. Recent takes a contiguous suffix of complete
user messages with turn numbers. Relay uses the released v0.8.0 standard
handoff, adaptive selection and no extra review. Cue appends one extra
80-byte reminder to that handoff in the same request. It is experimental.

| Input | Run 1 / 12 | Run 2 / 12 | All examples passed / 24 | Individual examples / 186 | Excerpt bytes per run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Summary | 3 | 3 | 6 | 124 | 0 |
| + Recent | 10 | 10 | 20 | **180** | 25,777 |
| + Relay | 10 | 10 | 20 | 172 | 26,514 |
| + Relay + cue | 10 | 10 | 20 | 172 | 27,474 |

One failed example fails the entire implementation. Values must match the
expected JSON type, contents and ordering of lists. Each round contains
three complete summaries, three with one decision missing and six carrying
one obsolete choice. All four conditions solved the three complete tasks
twice. Compared with summary alone, Relay gained seven distinct tasks on
both attempts, with no losses. Compared with recent messages, it gained
two and lost two in **each** attempt. The recent window passed eight more
individual examples and used fewer bytes. The extra cue never changed a
pass. We have not enabled that reminder in the product.

| Task | Turn that made the difference | Recent | Relay |
| --- | --- | --- | --- |
| [d2](d.json) | 9 · Show every page for albums up to eight pages | Fail | Pass |
| [e2](e.json) | 5 · Buy at least two packs for any positive order | Fail | Pass |
| [e4](e.json) | 6 · Use `field` instead of `column` for empty headings | Pass | Fail |
| [f3](f.json) | 8 · Kraft sheets hold six labels, down from eight | Pass | Fail |

The listed turn was in one input and absent from the other. Other turns
also differed. These comparisons do not isolate a single turn's causal
effect. We deliberately chose histories with poor summaries, and two tasks
involve pagination. Do not treat the two attempts as independent users or
translate these counts to a general hallucination or success rate.

[Assignments and hashes](manifest.json) · [All submissions](solutions) ·
[Outputs](outputs.json) · [Failures by item and example](scores.json)

<a name="long"></a>
## Second exercise · 3,600 bytes and longer histories

Four new author contexts wrote 12 more tasks with 476 user messages,
32–46 per task. Their raw histories ranged from 4,371 to 6,200 UTF-8
bytes. The 80 hidden checks include values, list ordering and JSON types.
Eight new contexts wrote the solutions. The [plan](long/protocol.md) was
frozen before we opened the cases. We committed the [inputs](long/manifest.json)
and [submissions](long/solutions) before grading them. All conditions
use the same summary and starter for a given task.

| Input | Run 1 / 12 | Run 2 / 12 | All examples passed / 24 | Individual examples / 160 | Excerpt bytes per run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Summary | 7 | 7 | 14 | 136 | 0 |
| + Recent | 12 | 12 | **24** | **160** | 42,281 |
| + Relay | 11 | 11 | 22 | 156 | 42,918 |
| + Relay compact | 11 | 11 | 22 | 156 | 35,870 |

Both Relay formats corrected all four stale summaries on both runs. The
recent window did too. Each of these four corrections came late enough
to be in the recent window. Neither Relay format lost a task relative to
the summary alone. Each lost the same task to recent messages, twice.
All 12 compact packets decoded exactly to their standard equivalents and
used **16.4% fewer bytes in total**. That saving is specific to the added
text. It does not measure tokens or a provider's bill.

**A rule without its meaning.** [j2](long/j.json) asked a reading app to
suggest where a misplaced word should go. Turn 30 said to break ties in
favor of the later slot. Turn 31 extended that rule to alternatives. Relay
carried turn 31 and missed 30. The recent window started at 22 and included
both. All six implementations lacking turn 30 chose the smaller index,
failing examples 4 and 5. Both recent-window implementations chose the larger
one. The optional host review also left 30 out in a separate packet check.

**Results by summary type.** Each cell counts fully passing implementations
across both attempts. The first exercise included twice as many stale
summaries as omissions. In the second the counts were equal.

| Exercise and input | Complete | Omission | Stale |
| --- | ---: | ---: | ---: |
| First · Summary | 6/6 | 0/6 | 0/12 |
| First · Recent | 6/6 | 2/6 | 12/12 |
| First · Relay or Relay + cue | 6/6 | 6/6 | 8/12 |
| Second · Summary | 8/8 | 6/8 | 0/8 |
| Second · Recent | 8/8 | 8/8 | 8/8 |
| Second · Relay or Relay compact | 8/8 | 6/8 | 8/8 |

**Limits of the checks.** Separate contexts recomputed all 173 expected
values from the full histories. One label in j2 example 5 mentions a
cycle. Its expected array is an open path. Example 7 actually has cycles.
The value itself is correct and the original label remains in the archive.
For k2 a reader can infer the unspecified counting rule. All conditions
passed it twice. Excluding k2 gives 12/22, 22/22, 20/22 and 20/22 in
table order. Some edge cases, including input mutation and empty arrays,
are untested. Two passes on one task are correlated. The deliberately
flawed summaries and small standalone functions do not estimate outcomes
on real repositories.

[Long task outputs](long/outputs.json) · [Per-example failures](long/scores.json) ·
[What happens if we spend the savings?](../refill/README.md)

<a name="zh"></a>
## 中文解读

**按整道题通过计，最近原话和 Relay 都是 20/24。** 只看摘要为 6/24。额外
加一句 80 字节的核对提醒，仍为 20/24。这句实验提示没有进入产品。按单个样例
计，最近原话通过 180/186，Relay 通过 172/186。最近原话的占用也更小。

三组出题者编写了 12 段合成对话、191 条用户消息、起始代码、摘要和 93 个隐藏
样例。八组新的上下文各做 12 道题，每个条件每题收到两份实现。先保存全部代码，
再执行验收。要求所有样例的值、类型和列表顺序都匹配。出题、编程和复核使用同一
系列助手的不同上下文。没有读取用户聊天，也没有接入真实模型服务商。

每轮 3 份摘要准确，3 份漏掉一项决定，6 份保留一个过期值，各种方法都答对了
摘要准确的题。其余 9 题中，Relay 在两次作答里都帮忙找回了 7 题。和只取最近
几轮原话相比，每次多答对两题，也少答对两题。前者是小相册全部列页和订货至少
买两包，后者是空标题改用 `field` 和每张牛皮纸从能印 8 个改成 6 个。两处
改口都没有进入 Relay 的交接。即使提醒再查一遍，接收者仍然缺少依据。

首轮特意提高了问题摘要的比例，交接预算为 1,700 至 2,900 字节。两次提交不能
当成两名独立用户，成绩也不代表日常使用中的成功率。表中只计算额外交接部分的
字节数。字节数无法直接折算为服务商账单。

### 再测 12 个长任务，统一用默认的 3,600 字节

四组新出题者写了 476 条消息，每题 32 到 46 轮，另有 80 个隐藏样例。每次各有
4 份完整摘要、4 份漏掉决定、4 份保留旧值。八组新的上下文各做 12 题。每个
条件下每题答两遍，两次整题通过情况完全一致。

| 输入 | 整题通过 | 样例通过 | 每轮 12 题额外字节 |
| --- | ---: | ---: | ---: |
| 只看摘要 | 14/24 | 136/160 | 0 |
| 加最近几轮原话 | **24/24** | **160/160** | 42,281 |
| 加标准交接 | 22/24 | 156/160 | 42,918 |
| 加紧凑交接 | 22/24 | 156/160 | 35,870 |

4 份含旧值的摘要，只看摘要时两次都错，加原话后三种方式都答对了。这些改口都
出现在最近几轮的覆盖范围内。紧凑交接能逐字节还原标准交接，额外文本少了
16.4%，不代表整个请求或费用也会减少这个比例。

**为什么只取最近几轮反而多答对一题？** [阅读练习 j2](long/j.json) 要把放错
位置的单词指向合适的空格。第 30 轮说，距离相同时选更靠后的空格。第 31 轮说
备选词也一样。Relay 只带了第 31 轮。单独试开当前助手核对，也没补回第 30 轮。
最近原话从第 22 轮开始，两句都在。看不到第 30 轮的六份代码都选了更小的下标，
分别错在第 4 和第 5 个样例。最近原话组两份代码都选了更大的下标。

两轮合计 173 个预期值已按完整对话独立复算。j2 第 5 个样例的说明提到环，实际
返回的是一条路径，有环的是第 7 个样例。原标注保留，预期值正确。k2 可以从
摘要措辞推断破损件是否计入实到数，去掉这题后按表内顺序为 12/22、22/22、
20/22、20/22。部分空数组、原地修改等边界未覆盖。

[预先写下的方案](long/protocol.md) · [交卷代码](long/solutions) ·
[逐题成绩](long/scores.json) · [补回前一句的实验](../refill/README.md#zh)

<a name="run"></a>
## Reproduce · 复现

Use a full Git clone and Python 3.10+. The first two commands regenerate
handoffs from the tagged source, verify assignment and code hashes and
re-score archived JSON. They execute **no submitted implementation**.
The last two optionally write anonymous input sheets to new folders.

```sh
python -IB evaluation/blind08/coding_tasks.py
python -IB evaluation/blind08/coding_tasks.py --long
python -IB evaluation/blind08/coding_tasks.py --sheets .cache/coding-inputs
python -IB evaluation/blind08/coding_tasks.py --long --sheets .cache/coding-long
```

To reproduce the actual executions, read the solution text and the
[runner](../rerun_code.py) first. Only run code you trust. Each reviewed
submission runs in a fresh Python process with an eight-second timeout.
This is not a security sandbox. The runner compares the returned JSON with
the archived outputs. No network service or model is required.

```sh
python -IB evaluation/blind08/rerun_code.py
python -IB evaluation/blind08/rerun_code.py --long
```

在完整 Git 克隆中使用 Python 3.10 或更高版本。第一组命令分别复算归档成绩、
生成匿名题面，不执行交卷代码。第二组命令会实际运行所有实现并核对返回值。
运行前请审阅代码。独立进程和超时机制无法提供安全沙箱。
