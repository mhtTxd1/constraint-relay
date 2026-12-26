# How small can the handoff be? · 交接能压到多小？

[中文](#zh) · [Reproduce / 复现](#run) · [Source code](../pressure.py)

**Keep the default budget if you can.** With the smaller limits we lost
complete requirements, including rules that qualified selected actions.
With a larger limit the earlier, cancelled instructions came back too.

Three separate contexts of the same assistant family wrote [set A](a.json),
[set B](b.json) and [set C](c.json) independently. They used no client data
and did not run the plugin. The inputs contain 495 synthetic user turns in
30 programming conversations, with 169 required turns, 46 retired turns
and 73 action–rule pairs. No assistant replies or host summary. The primary
test used the authors' budgets (920–1,580 UTF-8 bytes), standard format,
adaptive selection, no feedback and one compaction at the end. We added
the other budgets and the review switch after seeing those results.

| Budget | Extra review | Required / 169 | Retired present / 46 | Rule gaps / 73 | Strict passes / 30 |
| --- | --- | ---: | ---: | ---: | ---: |
| Authored | Off | 102 | 9 | 10 | 0 |
| Authored | On | 105 | 10 | 10 | 0 |
| 1,800 B | Off | 142 | 21 | 5 | 5 |
| 1,800 B | On | 143 | 22 | 5 | 5 |
| 2,400 B | Either | 161 | 34 | 1 | 7 |
| 3,600 B | Either | 169 | 46 | 0 | 7 |

These are actual serialized handoffs from `ae34542`. The optional review
can add up to 512 bytes. It added nothing at 2,400 B and 3,600 B in this
exercise. There was no model call. No inference about compliance follows
from seeing a quote.

**Version check.** At authored budgets v0.7.0 kept 100, exposed 10 retired
turns and left 12 gaps. Both releases had zero strict passes. The default
inputs were identical in all 30 cases. Four authored-budget inputs changed
without review. In a06 one fewer retired turn appeared. In a07 and c05
one more required turn appeared each. In a10 the earlier turn 2 displaced
the final task at turn 18. Another experimental rule aimed at shortening
the omission notice did not change any of these 30 primary handoffs. We
left it out of the product.

**Scoring.** A required turn must appear verbatim in full. Any quoted part
of a retired turn counts against a pass. A gap means a quoted action lacks
its full rule. A pass needs all required turns, zero retired turns and
zero gaps. The pairs are [action, rule], in either chronological order.
Required turns alone can fit as plain text, but the wire also needs a
header, source numbers and other metadata. Some budgets can therefore be
too small even under an ideal selection. Author labels are selective.
For example, b09 omits a reproduction example from its required list and
c04 omits an intermediate diagnostic observation. A quoted prior decision
may help clarify a correction even when this rubric penalizes it.

<a name="zh"></a>
## 中文解读

**先保留默认的 3,600 字节。** 如果只是想省输入，先试紧凑格式。它保留标准
模式选中的原话。缩小预算则会挤掉整轮消息。表中从左到右依次是基础预算、额外
核对开关、完整带回的必要原话、仍有引用的过期原话、操作缺少配套限制的次数、
严格通过的会话数。

三个独立上下文各编写 10 段合成对话，共 495 轮，不涉及真实用户记录。编写时
没有运行插件。主测试用各自指定的 920 至 1,580 字节，只在末尾压缩一次，标准
格式、默认自适应、无评价、关闭额外核对。其他预算和开关对照在看到结果后追加。
没有调用模型执行任务。实际限制包括来源编号等开销，部分小预算即使选得好也可能
放不下全部原话。

小预算下新版找回 102/169 条必要原话，旧版 100 条。出现过期内容、少一条必要
原话或操作缺少限制都会判失败，两版均无一段全过。a10 找回第 2 轮却丢了最后的
第 18 轮。默认预算下两版的 30 份输入逐字节相同，必要原话全部带回，也同时带回
46 条过期内容，只有 7 段严格通过。缩短遗漏提示的另一条实验规则没改变这 30 份
小预算交接，未进入产品。这里衡量原话是否出现，不能推断助手误用了几条旧要求。

<a name="run"></a>
## Reproduce · 复现

Use Python 3.10+ in a full checkout, with a fresh output path. `--current`
also checks your working package. The JSON records every failure and
the SHA-256 of each handoff. No model or tokenizer is required.

```sh
python -IB evaluation/blind08/pressure.py --current --out pressure-results.json
```
