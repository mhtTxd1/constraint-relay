# 什么时候值得加装 Constraint Relay？

[English](comparison.md) · [安装指南](guide.zh-CN.md) · [评测与局限](review.zh-CN.md)

如果智能体压缩上下文后仍能准确延续你的要求，可以省去额外的钩子。任务中途多次改主意时，Relay 能帮你核对**哪条要求被替换了、原话在哪一轮、下次交接能放下哪些内容**。

短任务只保留最近几轮可能就够了。[24 个短任务](../evaluation/blind08/results.md#tasks)里，最近原话和 Relay 同分，前者用量更少。换成新一批长任务，120 项设置里 Relay 多带回 7 项最终指令，也多带回 4 项旧设置。[看取舍和具体例子](review.zh-CN.md#release-08)

## 按需要选择

| 你想做什么 | 可以先试什么 |
| --- | --- |
| 摘要里缺了我说过的话，又不想每轮提醒 | 用 Relay [对比同一会话的两份交接](guide.zh-CN.md#memory)，或在需要时[按原话和轮次回查](guide.zh-CN.md#lookback)。排序和查找在本机运行。 |
| 继续一个简单会话 | [Codex 原生压缩提示词](https://github.com/openai/codex/blob/main/codex-rs/prompts/templates/compact/prompt.md)已要求在摘要中保留限制和偏好。先看看实际效果。 |
| 让项目规则跨任务生效 | 把测试命令等长期约定写进 [AGENTS.md](https://github.com/openai/codex/blob/main/docs/agents_md.md)。只适用于本次任务的例外留在对话里。 |
| 压缩后找回过去对话，核对引用 | [Claude Recall](https://github.com/bledden/claude-recall-plugin) 支持本地搜索和压缩恢复。 |
| 控制工具输出占用并恢复会话快照 | [Context Mode](https://github.com/mksglu/context-mode) 将完整结果留在本地索引，按需提取。 |
| 让反复纠正的内容成为可复用的偏好 | [TellOnce](https://github.com/YujunZhou/tellonce) 可以从纠正中学习规则并检索。启用前先了解自动记录时如何调用模型。 |
| 找回以前的工作细节或工具输出 | [Codex LCM](https://github.com/Team-Volt/codex-lcm) 在本地为会话历史建立索引，供智能体通过 MCP 搜索和调取。 |
| 换一个新任务继续做 | [LLeung49/codex-handoff](https://github.com/LLeung49/codex-handoff) 帮你准备交接文档，并在新任务中复核。 |

这些工具的功能有重叠，也可以搭配使用。比如把长期规则写进 `AGENTS.md`，让 Codex 总结进度，再用 Relay 对照对话原文，确认最近的临时例外是否仍然适用。

## 用 v0.4.0 核对一次交接

假设你先说“导出为 CSV。”“禁止推送。”，后来又说“把 CSV 改成 JSON。”，同事发来的摘要却写着“导出为 CSV。”。

1. **查原话。** 在查看器中打开会话，对比本次和上次交接，按轮次引用回看两条原文。确认导出格式已经变了，禁止推送的要求仍然有效。
2. **试算字节预算。** 将预览预算调小，例如设为 900 字节，查看哪些条目会被省略。预览不会修改已安装钩子的预算。
3. **按需粘贴外部摘要。** 对照当前限制和变更，检查标出的旧句（如“导出为 CSV。”）以及未能与原文匹配的措辞。读完整句再判断。
4. **复核建议的纠正消息。** 根据实际情况编辑、复制，需要时自行发送。例如“请改用 JSON 导出，弃用 CSV。仍然禁止推送。”

粘贴后的比对只在本机浏览器中运行。它只匹配文字，无法判断语义，也不会监控模型行为。“不要使用 CSV”不会被算作“导出为 CSV。”的整句匹配，换一种说法也可能匹配不上。原文引用能证明你提过什么要求，无法证明智能体已经照做。

如果不适合在本地保存提示词，请跳过采集。钩子会把提示词写入未加密的 SQLite 数据库，选中的片段也会占用模型上下文。详见[隐私与删除](guide.zh-CN.md#privacy)。
