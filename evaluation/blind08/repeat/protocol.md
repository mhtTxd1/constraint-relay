# Independent follow-up · 0.8

The [first test](../README.md) revealed missed questions and stale requirements.
Those fixtures are now development data. Four new authors in separate contexts
wrote this follow-up without seeing the implementation or the first sets. They
returned the hashes before the maintainer opened the contents. All examples are
fictional. The authors, readers and graders come from the same model family.
The four files use UTF-8 with CRLF normalized to LF for checksumming.

| File | Intended exercise | SHA-256 |
| --- | --- | --- |
| continuation-context.json | 24 sessions and 48 checkpoints | `c9914f493b4f826e60f462b45d36cabb43893e2c4312ceb09d0a4ad3bacf6007` |
| continuation-pairs.json | 24 questions asking for two facts | `ee3698b29b069424e96417480b0f325976d13536c36e20c2072d5a2bc10d02f9` |
| continuation-quiet.json | 48 prompts that should stay quiet | `4ff4275f491d2cb4224dd4d2a9e34929a92f48174293f3cec52423b52a75a030` |
| continuation-one.json | 96 single-detail prompts, 48 positive | `34917e5e62dc2aaf53253696780d169b17fae6d4adaf3944f6536f72aa124575` |

Freeze a second candidate in a separate commit before opening the sets. Reuse
the [first protocol](../protocol.md), the same v0.7.0 reference, budgets, six
counterbalanced conditions, reader instructions, grading and scoring rules,
with `--repeat` for both scripts. Primary metrics remain strict checkpoints at
the authored budgets, both complete sources at 900 bytes with host review,
unwanted follow-ups on the negative controls and exact recall on the
single-detail requests. Report paired changes and the same 3,600-byte checks.
In both review settings keep all single-detail cases even when a fact was
already delivered. Report preincluded items separately. Do not turn them into
follow-up hits or drop the questions. An invalid input must be disclosed
before any separately labelled rescoring.

Archive the untouched automatic results and responses before grading. Fresh
responses can differ. Label later replays of these inputs as development work.
Do not pool both rounds into a general success rate.

## 中文说明

首轮开封后用于排查问题。第二轮由四个没有看到实现和首轮数据的新上下文分别编写。
样本都是虚构的。作者、阅读者和评分者相互隔离，属于同一系列模型。
在查看内容前另行提交候选版本号。使用首轮相同的旧版对照、评分规则、预算和六组
交叉阅读，脚本均增加 `--repeat`。报告原定预算下的严格通过数、900 字节开启
核对时双项原话的完整命中数、应当静默时的误触发数和单项精确追问的结果。
已随交接带入的单项原话在两种设置下均单列，不算追问补回，也不删除对应问题。
保留首次自动结果与原始回答后再评分，后续重测单列。两轮不能合并成面向真实用户的成功率。
