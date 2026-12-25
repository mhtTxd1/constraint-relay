# Unseen transfer after adjusting priority

The [first long test](../long/protocol.md) exposed lost revisions. It is now
development data. The [new candidate](candidate.txt) gives certain explicit
changes and saved defaults more priority among ordinary requests. It cannot
infer which earlier values to remove. Compare it directly with the earlier
[unchanged ranking](../repeat/candidate.txt) and v0.7.0.

Four fresh authors supplied new histories following the same design. E and F
cover developer tools. G and H cover everyday work. E and G are in Chinese.
The authors, readers and earlier participants use separate contexts of the
same assistant family. They did not share answers or code. The maintainer
freezes this revision and the following hashes before opening the material.

| File | SHA-256, LF |
| --- | --- |
| slow-e.json | `94aed97cc8bafdbdb7579bb3758ff702ef6e6be1534e4ab3d5c40e43046ad96c` |
| slow-f.json | `1b20eb65cd5e824ed331cc27ee1b19cca9e55ced3ab7576daa58d008415b3e25` |
| slow-g.json | `a96c9045f59e638f06ae444b103f060bc9455f126ae1a3d62e15bd064710e246` |
| slow-h.json | `618e1c97fdc94e924a5c2e488299d178b3427d5f7c74cf9363416c94d9ffcd6e` |

Keep the [same exact grading](../config/protocol.md), 24 tasks with five-key
configuration objects, 36–52 user messages per task, and eight summaries of
each type. The primary endpoint is complete configurations versus the
previously frozen candidate at the default 3,600-byte budget. Report paired
wins and losses against that candidate, both simple baselines and the last
public release. Compare opt-in review and compact quotes with the new default.
Count fields, unintended changes and costs as before. No post-hoc exclusions.

The six conditions, in order, add the following to the common summary.

1. Most recent complete turns.
2. Beginning plus end, as in the first long test.
3. v0.7.0.
4. Candidate before the ranking change.
5. Candidate after the ranking change.
6. New candidate with compact quotes and host review, up to 512 extra
   bytes before formatting.

Use the previous counterbalancing scheme, with seed 9026 for task order and
9126 plus zero-based reader number for display order. Use the identical task
instructions, six fresh readers and archive their answers before scoring.
The command for this round is `config_tasks.py --transfer`. Do not combine
the scores from the two sets into a success rate.

## 中文说明

上一批长任务已用于查找改进方向。新一批由另外四名编写者独立设计，沿用原来的
篇幅、任务数、摘要故障分布和严格评分。冻结版本和数据摘要后再打开内容。
六组分别使用最近原话、开头与结尾、旧版、调整排序前、调整排序后、调整后的紧凑格式
加当前助手核对。最后一组多出最多 512 字节。主要比较排序改动前后的配置全对数。
保留每项对照的配对得失和用量。阅读结果先归档再评分。两批样本分开报告。
