# First replay · 0.8 development

**[Follow-up, configuration tasks and repeated answers · 后续评测与同输入复测](results.md)**

**At 900 bytes, the first candidate lost seven complete answers to v0.7.0.**
At the default 3,600 bytes both versions already supplied both requested
sources for all 24 cases. This is one small synthetic test. See the
[preregistered procedure](protocol.md), [candidate](candidate.txt),
[packet measurements](report.json) and [grades](scores.json).
The candidate here is an intermediate commit. These examples became
development data as soon as the results were opened.

## What six readers could answer

Each condition faced the same 24 questions in a counterbalanced order.
A strict answer needs the right fact and a citation of its source turn.
Each row counts 48 facts, 24 two-part answers and the aggregate input cost
of the handoffs and supplements across those 24 questions.

| Condition | Sources available | Correct with source | Both correct | Other turns in supplements | Bytes | Estimated tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| v0.7.0 · host 900 | 29 | 29 | 11 | 14 | 26,763 | 7,194 |
| First candidate · off 900 | 12 | 12 | 1 | 0 | 20,672 | 5,667 |
| First candidate · host 900 | 20 | 20 | 4 | 6 | 24,196 | 6,574 |
| First candidate · off 1,412 | 27 | 27 | 6 | 0 | 32,946 | 9,080 |
| First candidate · host 900 compact | 20 | 20 | 4 | 6 | 21,784 | 5,898 |
| First candidate · off 1,047 | 17 | 17 | 2 | 0 | 24,411 | 6,695 |

With host review on, the initial candidate supplied 14 sources at compaction
and recovered six more on the next question. Three of eight supplements had
no designated source. In v0.7.0, those counts were 13 initially, 16 more,
and three of 14 supplements with no designated source. The two graders
agreed on all 288 fact ratings. They recorded abstentions for the remaining
facts and no wrong guesses. In other settings a model can guess or ignore
the evidence. Each reader saw questions in a batch and was asked to cite
turns. All readers and graders were separate contexts from one assistant
family. The packet format itself can reveal aspects of the condition.

Compact formatting preserved the decoded packet and supplement for all
48 pairs of packets at 900 and 3,600 bytes. With the default budget it used
12,442 estimated input tokens in aggregate, down from 15,054. The token
estimate uses cached `o200k_base` with tiktoken 0.14.0. Host framing, the
question and output tokens are excluded. No provider bill was measured.

## Other failure modes

* **Changing instructions.** On 30 other sessions with two checkpoints
  each, both builds passed 39/60 strict checkpoints and 14/30 complete
  sessions. Both kept 415 of 417 targets at the authored budgets, but
  replayed 41 of 42 stale targets across 20 checkpoints. The candidate also
  detached one action from its guard in FX08. No paired strict wins or
  losses. At 3,600 bytes both passed 40/60 and 15/30 sessions, missed one
  required target and still replayed 41 stale targets. Preserving more text
  alone did not resolve which instruction was current.
* **One-detail questions.** With review off both builds missed all 40
  answerable requests after an artificial series of restrictions. With
  review on, both recovered 1/40 on follow-up. Another answerable fact and
  one control fact were already in the initial handoff. All 40 controls
  stayed silent. No wrong returns.
* **Quiet prompts.** Neither build sent an extra quote on any of the 48
  additional negative prompts at 900 or 3,600 bytes with review off or on.
  A zero in this sample does not establish the false-positive rate.

## 中文结果

首个候选版在 900 字节的压力测试中出现回退。两项都答对且引对出处的题数从旧版
11/24 降至 4/24。开启核对后，候选版在交接时带入 14 条指定原话，追问时再补
6 条。8 次补充中有 3 次没有带回任何指定原话。相同条件下，紧凑格式节省约
10% 的估算输入 token。默认 3,600 字节下，两版在这 24 道题上都已带齐两项原话。
默认预算没有另做阅读评分。表中用量均是 24 题合计，不含宿主包装、问题和输出。

另测 30 段多次改口的会话，原定预算下两版都保留了 417 项要求中的 415 项，
却也把 42 项已过时的内容带回了 41 项。严格通过均为 39/60 次交接，14/30 段
会话全程通过。候选版在 FX08 多了一处操作缺少配套限制的问题。即使提高到
3,600 字节，严格通过也只升到 40/60 次，旧要求仍会出现。
单项追问中，关闭核对两版均未补回任何一条，开启后均只补回 1/40 条，另有
1 条已在交接里。40 条反例和另测的 48 条无需补充的消息都没有触发额外回复。

六名阅读者和两名评分者来自同系列助手的不同上下文。回答要求注明来源，缺证据时允许说不知道。
这是一组人工构造的样本，结果不能推算成真实用户成功率。开封后修复再测的结果归为开发数据。

## Reproduce · 复查

Use Python 3.10+ and a full Git clone including both commits. These commands
run locally, make no model requests and never fetch a tokenizer. Use a fresh
output folder. The saved answers are fixed, re-asking a model is stochastic.

```sh
python -IB evaluation/blind08/replay.py --tokens auto --out .cache/first-replay
python -IB evaluation/blind08/readers.py
```

`--tokens auto` uses an installed tokenizer and a locally cached vocabulary
when available. Without either, compare the byte counts and packet hashes.
`--current` substitutes the working copy for the first candidate, keeping the
same reference. The second command reconstructs the grading sheet from the
[saved answers and ratings](readings) and verifies the archived totals.

在含完整提交历史的仓库中运行上面两条命令。第一条重建交接数据，第二条复算原始评分。
缺少本地编码表时仍能核对字节数与摘要。加 `--current` 可用当前代码重测已公开样本。
