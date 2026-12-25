# Configuration changes in longer conversations

The first [configuration exercise](../config/protocol.md) fit almost entirely
inside the default handoff. This follow-up tests longer, interleaved work.
Keep the **same** [frozen candidate](../repeat/candidate.txt), v0.7.0 reference,
five-key object grading, reader instructions and disclosure rules. No trial
ranking changes based on the short exercise enter this comparison.

Four isolated authors each supplied six new tasks. A and B focus on software
development, C and D on everyday tools. A and D are in Chinese. The remaining
two are in English. The authors knew the task structure without seeing the
code, the earlier scenarios or other authors' answers. Files are UTF-8 with
LF line endings for checksums. The maintainer records their hashes and this
protocol before opening them.

| File | SHA-256 |
| --- | --- |
| slow-a.json | `ee9e5f0865be78dfad364a37443d54fdac150947e4fca8dfad2b1064f61db2a0` |
| slow-b.json | `b84cc5a7c5753de1a12795e9b48594e06332459486ab839bc4f6b156cc6dcc67` |
| slow-c.json | `54288dfb20f6428f8c9b4424f47b60027e39147458e11494f40ce94093e2f70b` |
| slow-d.json | `c65ae3d994c4a9f324bf93303cacae24de525332d27592cf56c6efe7d33106bf` |

Each task has 36–52 user messages totaling 4,200–7,800 UTF-8 bytes before
framing. Keep all 24 tasks, including eight good summaries, eight with one
final edit omitted and eight with one obsolete setting. Authors were asked
to distribute the evidence for the 16 faulty summaries across early, middle
and late parts of the conversations. These frequencies are artificial.

Use six fresh readers from the same assistant family. Shuffle tasks with seed
8651. Assign the following conditions by shuffled position plus reader index
modulo six, both zero based. Reshuffle for display with seed 8711 plus reader
index. The first comparison is the number of completely correct proposals
with the default handoff versus a consecutive suffix at the same 3,600-byte
ceiling. Include paired wins and losses, all fields and unintended changes.

1. Bare summary.
2. Summary and the most recent whole turns.
3. Summary, the earliest whole turns up to one third of the space after
   the header, then the most recent whole turns in the remaining space.
   Stop at the first non-fitting turn at either end. Never repeat a turn.
4. Summary and default v0.7.0 handoff.
5. Summary and default candidate handoff.
6. Summary and candidate with compact quotes and host review. The review
   may use up to 512 extra bytes before compact formatting.

Use the existing recent-turn format for both simple baselines. Archive the
answers **before** scoring. Any subsequent tuning on these inputs is
development work. Run `config_tasks.py --long` for this set.

## 中文说明

短任务大多能放进默认预算。这次沿用第二轮冻结版本，另外四名独立编写者各拟
6 个长任务，涵盖软件开发和日常工具。每个任务含 36 至 52 轮用户发言。按设计，
三组摘要分别准确、漏一次变更、带回一个旧值。影响答案的原话分散在对话前中后段。

主要比较同为 3,600 字节时，默认交接与只取最近完整原话的配置全对数。另测仅看摘要、
用三分之一空间保留开头再放最近原话、旧版默认和新版紧凑格式加当前助手核对。
最后一组另有最多 512 字节。六组独立阅读者按固定顺序轮换，每人看全 24 题。
先归档再评分，同时报告逐项、误改和配对得失。结果只说明这批虚构任务中的拟写配置。
