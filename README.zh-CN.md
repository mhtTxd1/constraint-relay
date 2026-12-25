# Constraint Relay

[English](README.md) · 中文 · [设计与取舍](docs/PLUGIN-PLAN.zh-CN.md) · [验证记录](evaluation/RESULTS.md)

**让编程智能体在压缩后接着做。** Constraint Relay 在本机保存用户提出的目标、约束与后续变更。会话压缩或恢复时，它把带来源轮次的原话交给智能体。平时不需要写笔记，也不用打开面板。

![本地面板演示，订单导出任务的上下文轨迹、记忆清单与交接预览](docs/dashboard.png)

## 先体验，暂不安装

需要 Python 3.10 或更新版本。下载并解压仓库，在目录中运行以下命令。Windows 也可双击 `Launch-Demo.cmd`。

```sh
python -m constraint_relay dashboard --demo
```

1. 点击「模拟输入」，输入“全程不要修改测试文件。”，再单独提交两次“继续”。
2. 点击「模拟压缩」。在「交接预览」中点击代码图标，检查发给智能体的文本。
3. 在「记忆清单 → 已失效」查看 CSV 被 XLSX 替代的来源。点击轨迹图上的压缩标记，查看各次生成的交接统计。

演示使用独立的临时数据库和真实的恢复逻辑，不接触日常配置或真实会话，不调用模型。保持终端运行，按 Ctrl+C 停止。图中横轴和压缩标记依据记录，曲线高度、粗细仅作示意。

## 使用自己的项目

先在本仓库目录安装，推荐使用独立 Python 环境。以下两种接入方式**只选一种**。建议先在无敏感信息的项目试用。

```sh
python -m pip install .
```

### 方式一 · 项目钩子

在目标项目根目录运行。第一行只显示将要写入的配置。

```sh
constraint-relay install --agent codex --project . --dry-run
constraint-relay install --agent codex --project .
```

安装器保留其他钩子，首次更改已有配置前创建备份。Codex 使用 `.codex/hooks.json`，Claude Code 使用 `.claude/settings.local.json`。配置中含本机路径，不要提交到共享项目。Claude 可将参数改为 `--agent claude`，目前只验证过模拟输入。

### 方式二 · Codex 原生插件

在目标项目目录生成一个新的本地插件市场，路径示例可替换。需要带有 `codex plugin` 命令的 CLI。生成目录含有本机路径，请保留在本地。此方式按目标工作目录精确匹配。

```sh
constraint-relay bundle --project . --output ../relay-market
codex plugin marketplace add ../relay-market
codex plugin add constraint-relay@relay-local
```

### 开始使用

在受信任的项目中重新启动 Codex，通过 `/hooks` 查看并信任两条命令。新输入才会进入记录。移动或更换安装环境后需要重新生成命令并审阅。日常使用无需启动面板。想看记录时，在相同工作目录运行以下命令。

```sh
constraint-relay dashboard --project .
```

面板仅监听 127.0.0.1。终端链接含临时访问密钥，请勿分享。真实项目模式只读，点击右上角刷新。预览按当前存储内容和默认预算重建，排除无法确认轮次的临时指令。使用自定义预算时，请给面板传相同的 `--budget`。交接记录只表示已生成内容。

## 如何工作

- `UserPromptSubmit` 记录脱敏后的输入。单独的“继续”不挤走目标，真实轮次仍然推进。已交接的单轮指令到期时，Codex 可能收到一次失效说明。
- `SessionStart(compact|resume)` 从有序原句重建交接。默认最多 3,600 个 UTF-8 字节。保留多个目标，优先安排限制和变更，按轮次成组裁剪。放不下时提示缺口。
- 识别部分明确的中英文修改与撤销表达。比如“把 CSV 改成 JSON”、目录级包管理器调整、临时回复语言、部分暂停与完成说法。多义或未知表述可能同时出现，分类和失效判断均为启发式。
- 可在面板查看会话标识，或使用宿主提供的会话 ID。按编号找回原话时请留意该轮可能已失效。分页返回当前可用片段，续页需同时提供上页的 `--cursor`（取 `next_cursor` 值）与 `--revision`，会话变化后重新从第一页开始。

```sh
constraint-relay pack --project . --agent codex --session SESSION_ID
constraint-relay recall --project . --agent codex --session SESSION_ID --turn 4
constraint-relay page --project . --agent codex --session SESSION_ID
```

## 数据和限制

- 使用 Python 标准库和本机 SQLite。插件本身不发起模型请求，无后台服务依赖。注入内容会随宿主请求发送到所选模型并消耗上下文。它无法保证模型遵守要求，也不能证明测试已通过。
- 从启用时开始保存用户输入，按项目路径、宿主和会话隔离。常见凭据脱敏并不完整。数据库未额外加密，默认保留直到手动清理。压缩时可能查看 Codex 会话文件尾部以判断当前轮次。没有导入历史的步骤。
- Windows 默认目录为 `%LOCALAPPDATA%/ConstraintRelay`，其他系统为 `$XDG_STATE_HOME/constraint-relay` 或 `~/.local/state/constraint-relay`。也可在子命令前使用 `--home PATH` 指定一致的存储位置。
- 无法确定任意指代、工具委派或真实进度。用户粘贴的指令可能被误认。插件不会授权、执行、拒绝或重跑工具操作。钩子出错时允许宿主继续。
- 仅在隔离的 Windows Codex CLI 环境跑过真实接入验证。测试使用本地脚本模拟模型响应。本版尚未证明真实任务中的幻觉率降低。

## 卸载

按自己的接入方式撤下钩子或插件。卸载不会自动删除记录。

```sh
# 项目钩子
constraint-relay uninstall --agent codex --project .

# 或原生插件
codex plugin remove constraint-relay@relay-local
codex plugin marketplace remove relay-local

# 可选，逻辑删除一个会话，不保证物理擦除
constraint-relay forget --project . --agent codex --session SESSION_ID
```

开发者可在含历史记录的 Git 仓库运行 `python -m unittest discover -s tests -v`。原生插件探针使用临时目录、独立 CODEX_HOME 和本地脚本服务，仅在该临时配置中信任新生成的两条插件命令。运行 `python evaluation/plugin_smoke.py` 即可复现。

参考 [Codex 钩子](https://learn.chatgpt.com/docs/hooks)、[插件打包](https://developers.openai.com/plugins/build/plugins)、[Claude Code 钩子](https://code.claude.com/docs/en/hooks)。面板图标来自 [Lucide](constraint_relay/static/LUCIDE-LICENSE.txt)。
