# Following a changed instruction after a summary

Freeze the same revision as [the second replay](../repeat/protocol.md) before
opening either input below. Two separate assistant contexts wrote 12 synthetic
English and 12 synthetic Chinese tasks without access to the implementation,
existing examples or one another. Each gives an initial five-field object, a
multi-turn history, a short simulated summary and a final request to continue.
Eight summaries are intended to be faithful, eight omit one change and eight
carry forward an obsolete value. These frequencies are imposed by design.

| File | SHA-256, normalized LF |
| --- | --- |
| apply-x.json | `9da82906fcdbd9168be997e67596fc8017db062ffa0279d56e9707e6b6387ae1` |
| apply-y.json | `cb23daec0a3dfe260c9798a08c58fd8b3a3089377c2ebde874647c645f161368` |

## Question and outcome

Does the assistant return the expected **complete object** when it sees the
same compressed summary with different amounts of user evidence? Require
the exact five keys and both value and JSON type for each. Count a missing
field as incorrect. Unexpected keys fail the object. Report the number of
correct objects, fields, previously unchanged fields modified, paired gains
and losses, split by summary fault, and aggregate evidence bytes. The
primary comparison is the frozen default versus the bare summary and versus
a recent-turn suffix with the same 3,600-byte ceiling. Also show what happens
with a smaller budget, with the previous release, and with compact host review.
These measure proposed configuration values in a controlled exercise. No live
host, repository edits, network, model benchmark service or generated summary
from a real conversation is involved.

## Conditions

Every reader sees the initial object, supplied summary, optional user
evidence and final user message. Never show expected answers, kind, ID or
condition name. Give the same short instruction to implement the edits, taking
direct user words as authoritative over a summary, preserving existing values
where unsupported. No chain-of-thought or citations. Use the conditions in order.

1. Summary only.
2. Summary and recent turns, 3,600 bytes.
3. Summary and v0.7.0 default, 3,600 bytes.
4. Summary and candidate default, 3,600 bytes.
5. Summary and recent turns, 1,600 bytes.
6. Summary and v0.7.0, 1,600 bytes.
7. Summary and candidate, 1,600 bytes.
8. Summary and candidate, 1,600 bytes, optional host review and compact format.

A recent-turn suffix is the longest consecutive suffix of complete user turns
within the budget. Use the same introductory line and compact JSON object
per turn with just `turn` and `quote`. No selection, omissions notice or
metadata. The candidate and reference use their actual Codex-style compact
handoff. Use whole-packet UTF-8 bytes, excluding the common input. Host review
can add up to 512 bytes before compact formatting, so condition 8 is a
different cost.

Shuffle the 24 scenarios with seed 8432, cycle through conditions by shuffled
position plus zero-based reader number modulo eight, and shuffle display order
with seed 8532 plus reader number. Use a fresh context per reader, split into
two balanced batches of 12 if needed for context limits. Readers use the same
assistant family and may recognize formats. Archive anonymous responses before
scoring. Disclose malformed tasks or inconsistent keys without quietly dropping
them. Preserve the first scores and label any rescoring.

## 中文说明

另外两名独立编写者设计了 24 个配置修改任务。每个任务包含 5 个字段，摘要按设计分成
准确、漏改一处、保留一个旧值三组。开封前固定版本和评分方法。八组阅读者轮换接收相同
摘要和不同证据，直接返回修改后的配置。所有字段的键名、值和类型完全正确才算整题通过。
另计每个字段的命中、误改及交接用量。主要比较默认设置、仅看摘要、同预算只带最近原话。
同时对照旧版、紧预算与开启核对后的紧凑格式。最后一项可额外使用最多 512 字节。

这项测试只评价拟写的配置结果，不执行真实项目。摘要由编写者按指定比例构造，故障频率
不代表真实用户。每位阅读者在不同上下文中完成任务，属于同一系列助手。先保存匿名结果
再判分，不能把受控实验的成功率当成线上正确率。
