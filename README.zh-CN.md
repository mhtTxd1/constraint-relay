# Constraint Relay

**一个在编程智能体恢复或压缩会话后补回用户约束的本地原型。** 它在用户提交提示时保存原文，从来源片段重建历史，并在会话恢复时交还给智能体。

这是早期 alpha，还不是经过验证的普通用户解决方案。我们已用隔离的 Codex CLI 0.177.4 环境和 loopback 脚本服务触发手动与自动 compact；探针只验证钩子交付，不证明模型会遵守恢复内容或更好地完成任务。Claude Code 尚未实机测试。

## 为什么尝试这个方向

对话摘要是有损的。摘要可能保留大体任务，却丢掉禁止修改的文件、后续更正、精确测试命令或操作限制。Constraint Relay 在提示提交时保留脱敏后的用户原文，再从这些来源重建片段，避免反复总结摘要。

它接入两个宿主事件：

1. UserPromptSubmit 保存新提示，不给普通轮次额外追加记忆。
2. SessionStart 只在 resume 或 compact 时恢复有长度上限的片段。

Codex 探针发现，两个事件都注入会让同一段历史在恢复后的模型请求中重复出现。单一恢复点避免了这份额外上下文。

## 原型目前处理的内容

- 按项目准确路径、智能体和会话在本机隔离存储。
- 按顺序保存原始表述片段及其轮次。
- 识别包管理器更改（npm、pnpm、yarn、bun）和回复语言更改（中文或英文）。像 backend/ 这样的简单相对目录范围会分别保留；范围表述不明确时只保留原文证据，不把它错误升级成全项目设置。
- 识别“仅本轮”的回复语言，并在下一条用户提示后过期。
- 仅当附近原文明确要求执行时，才保留 fenced code 中的测试命令。
- 普通情况下跳过引用文本、代码和标记过的粘贴输出。
- 按 UTF-8 字节限制恢复包；放不下时显式报告覆盖不完整。

其余信息抽取仍依赖启发式规则。当前用户消息和宿主指令优先于历史引用。原型无法强制模型遵守恢复的约束。

## 安装

需要 Python 3.10 或更新版本；运行时只依赖标准库。

    python -m pip install .
    constraint-relay install --agent codex --project /你的/项目路径

Claude Code 可将参数改为 --agent claude。安装器只修改项目级钩子配置，会保留其他钩子，并在首次改动已有配置前生成备份。用 --dry-run 可以先查看将要写入的配置。

Codex 可能要求你在原生钩子界面审查并信任项目命令。Constraint Relay 不会绕过这个流程。若移动或重装 Python 包，请重新 install，让钩子指向当前安装位置。

卸载项目钩子：

    constraint-relay uninstall --agent codex --project /你的/项目路径

卸载不会删除账本。forget 命令只会逻辑删除指定项目、智能体和会话的数据；不承诺从 SQLite 文件、备份或文件系统快照中安全擦除。

使用自定义数据目录：constraint-relay --home PATH install ...。

## 数据与隐私

提示保存在本地 SQLite 数据库。已知 token 和密钥格式会尝试在存储前脱敏，但检测并不完整。启用采集前请留意提示里是否含有敏感数据。Constraint Relay 本身不调用模型，也不会把数据上传到 Constraint Relay 服务。

Windows 默认使用 %LOCALAPPDATA%/ConstraintRelay。macOS 和 Linux 使用 XDG_STATE_HOME 或 ~/.local/state/constraint-relay。不同解析后路径的 worktree 相互隔离。不会自动导入已有对话。

recall、status、pack 和 forget 都要求指定项目、智能体和会话。钩子失败会放行当前智能体，不阻断工作。

## 限制

- 这是原文恢复原型，不是通用语义记忆系统。
- 只捕获用户提示，不读取工具输出或项目文件，也不能验证任务进度。
- 密钥脱敏规则有限，不是完整的秘密扫描器。
- 恢复历史会消耗 token。6 个短合成场景里，历史包平均 326 UTF-8 字节，完整原始历史平均 214 字节；短对话中包装本身反而更长。
- 六场景指标只检查字面证据是否存在，不评估答案质量。
- 真实模型只跑过一轮探索性烟雾测试，不是基准评测。
- Codex CLI 0.177.4 的手动和自动 compact 钩子已用本机脚本服务触发。在短合成对话中，候选实现会在下一条用户提示后使“仅本轮”要求过期，旧基线仍会重放该要求；候选在该时点多追加 332 个 UTF-8 字节。原生 Codex 请求仍保留了原始用户提示，因此尚未证明候选优于原生行为，也未证明模型动作改善。详见 evaluation/RESULTS.md。
- 单独的 Codex 原生 Goals 探针没有观察到完整的 PreCompact/PostCompact 事件对。压缩请求后的 goal 状态读取不能证明真的发生了压缩，也不能证明目标送入模型上下文。
- 已有直接重叠的工具与评测，包括 Codex 本地记忆、Claude 约束钩子和多轮压缩基准。见 RESEARCH.md；目前没有证明独特市场空缺或优势。2026-12-16 研究加入的范围设置行为是本原型的正确性改进，不是突破性结论。

## 验证

运行标准库测试：

    python -m unittest discover -s tests -v

可选 Codex 接线探针会在本机 loopback 启动脚本化 Responses API，创建临时 Git 项目和隔离的 CODEX_HOME，再确认恢复后的模型请求恰好收到一次合成历史标记。钩子信任绕过仅对这个临时项目生效。运行前把 CODEX_BIN 设置为 Codex CLI 可执行文件路径。探针验证的是接线，不是模型遵从效果。

结果见 evaluation/RESULTS.md，评测方案见 PROTOCOL.md，相关项目见 RESEARCH.md。

宿主文档：[Codex hooks](https://developers.openai.com/codex/hooks) 与 [Claude Code hooks](https://code.claude.com/docs/en/hooks)。
# 最新验证边界

结构化提示只识别少量明确的直接指令，未识别文本仍以历史引文保留。翻译、局部语言要求、多指令和嵌套代码围栏的已知误提取已修正；旧账本会从原始来源事务性重建派生提示。相关固定样例、反例和复现方法见 evaluation/RESULTS.md 与 evaluation/README.md。

隔离 Codex 实验也观察到压缩前后真实文件写入与拒绝效果，但使用的是固定拒绝策略，只验证工具入口有效。当前没有相对现有工具的真实任务优势证据，不能称为突破，也尚未实现可直接启用的自动规则拦截产品。
