# Constraint Relay 0.7 · 安装与使用

[项目首页](../README.zh-CN.md) · [English](guide.md)

[安装](#install) · [选择助手](#hosts) · [Codex 原生插件](#native) · [DeepSeek Harness](#deepseek) · [豆包 PC](#doubao) · [WorkBuddy](#workbuddy)

[查看器与命令行](#settings) · [自适应记忆](#memory) · [额外核对](#assist) · [MCP](#mcp) · [进度笔记](#checkpoint) · [隐私](#privacy) · [卸载](#remove) · [排错](#troubleshooting)

<a name="install"></a>
## 安装与启动

点击**体验临时演示**即可[试用自适应记忆](#memory)，不会改动项目。记录真实提示词前，请先了解[保存哪些数据](#privacy)。

- **Windows x64** · [下载便携版 ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.7.0/ConstraintRelay-0.7.0-windows-x64.zip) · [核对 SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.7.0/ConstraintRelay-0.7.0-windows-x64.zip.sha256)。程序未签名。完整解压到长期保留的目录，运行其中的 `ConstraintRelay.exe`。安装后钩子仍要调用它，请保留整个目录。
- **源码版** — 解压[源码 ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip) 或克隆仓库。启动器需要 Python 3.10+ 和标准库中的 `tkinter`。在仓库根目录，Windows 双击 `Launch.cmd`，macOS/Linux 运行 `bash Launch.command`。各平台也可运行 `python -m constraint_relay setup`，按需将 `python` 换成 `python3`。

点击**选择文件夹…**，选中平时启动助手的项目目录，再按[对应助手的步骤](#hosts)操作。使用启动器打开的演示或查看器时，请保持启动器运行。已安装的钩子可独立运行。

Ctrl+O 选择目录，Ctrl+D 打开演示，Ctrl+L 切换语言。macOS 也可用 ⌘ 代替 Ctrl。用方向键切换助手，按 Tab 移到操作按钮。

<a name="cli"></a>
### 命令行安装

若已从[发布页](https://github.com/mhtTxd1/constraint-relay/releases)下载对应版本的 wheel，请将 `FILE.whl` 换成实际文件名，运行 `python -m pip install ./FILE.whl`。体验尚未发布的功能请使用当前源码。

从源码安装时，在准备长期使用的 Python 环境中进入 Relay 仓库，执行一次以下命令。Relay 本身只用标准库，`dsh` 和 `dbx` 等宿主工具需另行准备。

```sh
python -m pip install .
constraint-relay --help
```

**切换到目标项目根目录**后再执行下方示例。便携版可将 `constraint-relay` 换成 `ConstraintRelay.exe` 的路径。

**项目钩子**支持 `codex`、`claude`、`gemini` 和 `workbuddy`（Code CLI）。请先检查预览中的 JSON，再写入配置。

```sh
constraint-relay install --agent codex --project . --dry-run
constraint-relay install --agent codex --project .
constraint-relay doctor --agent codex --project .
```

**生成本地文件**请参阅 [DeepSeek](#deepseek)、[豆包](#doubao)或 [WorkBuddy 桌面端](#workbuddy)。`prepare` 会在 Relay 存储目录下创建项目专属目录 `directory`。请使用 `entry` 指向的文件或文件夹。生成过程不会上传文件或启用插件。

点击**自检**，或将 `constraint-relay doctor --agent AGENT --project .` 中的 `AGENT` 换成[助手标识](#hosts)后运行。`isolated_self_test: pass` 表示隔离样例通过。`project_hooks` 为 `match` 表示本地钩子配置匹配，为 `prepared` 表示 DeepSeek 或豆包的本地文件符合预期。两者都无法确认宿主是否已启用。WorkBuddy 自检仅针对 Code CLI。

<a name="hosts"></a>
## 选择助手

| 助手与命令行标识 | 启动器操作 | 作用 |
| --- | --- | --- |
| [Codex](https://learn.chatgpt.com/docs/hooks) · `codex` | **启用项目钩子** | 写入 `.codex/hooks.json`，在 `/hooks` 审核。也可改用[原生插件](#native)。 |
| [Claude Code](https://code.claude.com/docs/en/hooks) · `claude`（实验性） | **启用项目钩子** | 写入 `.claude/settings.local.json`。检查项目信任和钩子权限。 |
| [Gemini CLI](https://geminicli.com/docs/hooks/reference/) · `gemini`（实验性） | **启用项目钩子** | 写入 `.gemini/settings.json`。`BeforeAgent` 记录输入，`PreCompress` 后等下一条提示词触发交接。恢复会话时可立即交接。 |
| [DeepSeek Harness](#deepseek) · `deepseek` | **生成本地插件** | 使用生成的补丁启动 DSH Web。 |
| [豆包 PC](#doubao) · `doubao` | **准备个人插件** | 仅记录输入。接续时手动复制或导出交接。 |
| [WorkBuddy 桌面端](#workbuddy) · `workbuddy` | **生成桌面技能** | 导入技能 ZIP，手动交接。 |
| [WorkBuddy Code CLI](#workbuddy) · `workbuddy` | **启用 Code CLI 钩子** | 写入 `.codebuddy/settings.local.json`，支持自动交接。 |

启动器启用钩子后会自动自检。在项目目录重启助手，只批准你信任的命令。Codex、Claude Code 和 WorkBuddy Code CLI 在 `UserPromptSubmit` 记录输入，在压缩或恢复会话触发 `SessionStart` 时返回选中的片段。

**验证自动交接。** 先发送「禁止部署。导出为 CSV」，再发送「把 CSV 改成 XML」。压缩或恢复同一会话，然后发送「继续」。点击**只读查看项目**，在**交接记录**中检查 XML 和禁止部署的要求。记录能说明 Relay 准备了哪些内容，模型仍可能忽略它们。

<a name="native"></a>
## Codex 原生插件

同一项目只选一种 Codex 接入方式。如已安装项目钩子，请先[卸载](#remove)。安装 Relay 命令行工具后，在项目外指定一个**尚不存在**的目录来生成本地 [Codex 插件市场](https://learn.chatgpt.com/docs/plugins)。

```sh
constraint-relay bundle --project . --output ../relay-market
codex plugin marketplace add ../relay-market
codex plugin add constraint-relay@relay-local
codex plugin list
```

仅生成插件包不会启用插件。请在 Codex 中确认插件已启用，检查 `/hooks`，然后在 `--project` 指定的目录中验证。子目录不会匹配。请保留插件市场和运行环境。`doctor` 会显示 `native_plugin: not_checked`，此时项目钩子显示 `absent` 属正常情况。

<a name="deepseek"></a>
## DeepSeek Harness（DSH）

点击**生成本地插件**，再点击**复制命令**。在所选项目目录的终端中运行复制的命令，Windows 请用 PowerShell。也可直接使用命令行，将第二行的示例路径换成第一行返回的 `entry` 绝对路径。

```sh
constraint-relay prepare --agent deepseek --project .
dsh web --patch "/absolute/path/to/local.patch.yml"
```

每次要使用 Relay 时，请带上该补丁启动 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)。在 DSH 中确认插件状态，如需启用请手动操作。生成目录中的 `relay.json` 含本机路径和命令，请将整个目录保留在原位，切勿分享。

**验证。** 在所选目录的本地主会话中[验证自动交接](#hosts)。恢复会话或成功压缩后，Relay 会在下一个可处理的步骤尝试交接。访客输入、远程工作区和子助手不参与。

官方 DSH `0.4.0-alpha.1` 无界面运行时配合本地模拟模型通过了离线冒烟测试，覆盖恢复会话、自动压缩，以及由测试程序触发的原生 `/compact`。Web 端的启用状态需另行确认。

> **分支会话隐私。** DSH 会把 Relay 交回的文本保存为 `user/message` 事件，标记为 `source.kind=constraint-relay`。Relay 会跳过从已有历史创建的分支会话（`isSeeded: true`）。即使没有新的 Relay 钩子运行，分支也可能继承父会话中旧的交接文本。分享前请检查继承的历史记录。

<a name="doubao"></a>
## 豆包 PC 个人插件

仅适用于豆包 PC 端个人插件，不支持网页聊天。[提示词钩子](https://open.doubao.com/document/plugin-docs-center/04-hooks/integration-and-development-spec)只记录所选项目主会话的 `UserPromptSubmit`。恢复会话需要手动交接。

1. 点击**准备个人插件**，或运行 `constraint-relay prepare --agent doubao --project .`。点击**打开 plugin/** 可进入 `entry` 指向的子目录。上级目录含私有采集启动器（`capture.cmd` 或 `capture.sh`），仅供本机使用。
2. 按 [dbx 配置指南](https://open.doubao.com/document/plugin-docs-center/build/prepare-dev-env-dbx-cli)准备环境并核对登录账号。**上传个人插件会将插件代码发送到豆包平台。** 只有在你明确选择上传并检查过文件后，才在 **`plugin/` 子目录内**运行 `dbx upload --source personal`。切勿上传上级目录。
3. 在豆包 PC 端确认插件是否启用。若指定过 `--home`，请在豆包 PC 端的运行环境中将 `CONSTRAINT_RELAY_HOME` 设为同一绝对路径，确保本地桥接程序能找到启动器。

**验证。** 在所选项目发送一条不含敏感信息的新约束。点击**只读查看项目**，找到对应原话。用**复制交接**复制文本，或用**导出交接**生成 Markdown，核对后再交给下一段会话。自动交接次数为零属正常情况。

<a name="workbuddy"></a>
## WorkBuddy 桌面端与 Code CLI

### 桌面技能 · 手动交接

点击**生成桌面技能** → **打开文件夹**，或运行 `constraint-relay prepare --agent workbuddy --project .`。也可在[发布页](https://github.com/mhtTxd1/constraint-relay/releases)查找已打包的技能 ZIP。

在[技能 > 上传技能](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)中选择技能 ZIP（本机生成的文件名为 `constraint-relay.zip`）。未经修改的技能 ZIP 仅含 `constraint-relay/SKILL.md`，可以分享。交接文件请私下保管。技能不会安装钩子，也不会在 Relay 中记录会话。

**验证。** 请技能生成一份含一条测试约束的 Markdown 交接。在新会话粘贴或附上该文件，请技能指出这条约束。

### Code CLI · 自动交接

点击**启用 Code CLI 钩子**，或检查安装预览后运行 `constraint-relay install --agent workbuddy --project .`。在同一目录重启 WorkBuddy Code CLI，并核对[钩子权限](https://www.workbuddy.cn/docs/cli/hooks)。**Code CLI 自检**、`constraint-relay doctor --agent workbuddy --project .` 和查看器只反映 CLI 侧的情况。最后[验证自动交接](#hosts)。

钩子冒烟测试使用真实的 CodeBuddy Code `2.191.6` 命令行程序和本地模拟模型，测试已通过。此次测试未覆盖 WorkBuddy 桌面端或其他版本。

<a name="settings"></a>
## 查看器与命令行设置

以下命令任选一条运行。将 `codex` 换成记录输入时使用的[助手标识](#hosts)。使用 `--no-open` 时，请自行打开终端打印的本机地址。不要分享该地址。按 Ctrl+C 停止服务。

```sh
constraint-relay dashboard --demo
constraint-relay dashboard --agent codex --project . --no-open
```

**将 `--home` 放在子命令之前**，它优先于 `CONSTRAINT_RELAY_HOME`。生成文件、安装、检查、查看和删除时请使用同一个绝对存储路径。在 PowerShell 或 Bash 中可以这样预览自定义配置。

```sh
constraint-relay --home "$HOME/relay-data" install --agent codex --project . --budget 4096 --dry-run
```

去掉 `--dry-run` 即可应用。钩子命令会保存解析后的路径和交接字节预算（默认 3,600，范围 900–32,768）。修改任一项后需更新钩子或重新生成相应插件，并在运行 `doctor` 时传入相同预算。宿主仍可能截断输出。

将 `SESSION_ID` 换成已保存会话的实际 ID，依次可查询状态、读取原始轮次或在本地预览交接内容。

```sh
constraint-relay status --agent codex --project . --session SESSION_ID
constraint-relay recall --agent codex --project . --session SESSION_ID --turn 1
constraint-relay pack --agent codex --project . --session SESSION_ID
```

在**面板设置 → 复制会话 ID** 获取 `SESSION_ID`。按 **/** 搜索当前会话，按 Ctrl+K 或 ⌘K 跨会话搜索同一项目和助手的原话，用方向键和回车定位。Gemini CLI 的压缩标记若延迟到达，交接也会顺延。清空事件会将旧记录归档到单独的 ID。

### 哪些改动会交给助手判断

“交付格式使用 PDF。”接“算了，还是用 Markdown 吧。”这类表述独立的变化可以在本机匹配。旧话仍可查。若原话还包含其他任务，Relay 会尽量保留。

**助手核对范围**标出需要当前模型比对的内容。Relay 会关联部分口语格式变更和最近八轮的技术选型调整。剩余预算最多可容纳三组核对提示，每组最多引用四轮早先的要求，所引轮次必须都在交接中。原话优先。Relay 不会另行调用模型或保存推断结果。若变更对象不明确，请直接说明。

如果用户明确撤销了一项要求，但较早的原话还包含其他任务，Relay 也会在最近选中的 48 轮里查找相同措辞。只在交接有余量时提示助手核对一组原话。这个提示不会挤掉已选内容，也不能解除限制或授予权限。相同措辞可能指向不同任务，旧要求和修订仍可能同时出现。

<a name="memory" id="memory"></a>
## 自适应记忆

**先试临时演示。** 点击**切换会话 → 整理读书笔记**，在**记忆清单 → 按需回查**中打开第 3 轮，选择**优先带入**，查看下一次交接预览。点**恢复默认**可撤销本轮反馈。演示只使用临时数据。

**同一会话内**默认开启自适应模式（`adaptive`）。三条或更多简短的闲谈如果相隔很近，或开头相同，Relay 可能将它们留待回查。与当前任务相关的背景仍可能保留。`pack` 返回的 `coverage.memory.deferred` 表示按需回查的轮数，与预算不足造成的遗漏分开统计。

Relay 会检查最近 8 次有后续输入的压缩或恢复记录。如果交接漏掉了一个目标，而你在接下来 4 轮内重申了原话，它可以提高**新一轮**的优先级。开头的“我说过，”等少数提示语可以省去。若被省略的是一条自动精简的随记，之后同类开头的随记会恢复常规筛选。你对某一轮的直接评价优先。这个调整不会复活旧指令，在线索离开观察范围后也会失效。仅预览不会触发学习。

**用自己的会话比较。** 选择 **交接偏好 → 对比两种交接**，在同一预算下逐条查看差异。交接后重申过的目标会显示原始轮次、交接位置和重提轮次。重复可能只是强调。字节数只反映占用，无法证明模型遵守了要求。下面的只读命令输出轮次和统计值，不输出原话、写入偏好或触发模型调用。

```sh
constraint-relay compare --agent codex --project . --session SESSION_ID --budget 3600
```

`observed.reassertions` 来自真实交接记录，两种模式的差异来自本次试算。命令里的 `SESSION_ID` 请替换为已记录的会话 ID，`--agent` 和 `--project` 需与记录时一致。

**跨会话偏好**只来自主动反馈。一次反馈先作用于单独一轮。例如，对「随记｜茶杯还温着。」和「随记｜窗外在下雨。」都选**减少带入**。标签相同、内容不同的两条原话获得一致反馈后，Relay 可以把偏好用于**同一项目目录、同一助手**下的其他匹配轮次。部分重复的口语开头也能形成模板。相同原话重复投票只算一份依据。出现反向反馈时，模板暂停套用，各轮的单独反馈仍生效。

### 调整或停用

点击**只读查看项目**可核对筛选结果。要调整偏好，请在启动器选择**管理交接偏好**或运行下方命令。管理面板只允许修改偏好。

```sh
constraint-relay dashboard --manage-memory --agent codex --project .
```

回到当前预览，在**记忆清单**中点开原话。**优先带入**会提高优先级，能否带入仍取决于预算。**减少带入**会将适合的背景信息留待回查。限制、更正和临时指令等轮次可能缺少部分操作按钮。规则可能误判，请核对重要细节。

请用已保存会话的实际 ID 和轮次替换 `SESSION_ID` 和示例数字，按需选一行运行。第一行查看模式 `mode`、反馈轮数 `votes` 和模板数 `patterns`。其余三行分别对应优先带入、减少带入和撤销本轮反馈。

```sh
constraint-relay preferences --agent codex --project .
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 3 --rate more
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 4 --rate less
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 3 --rate undo
```

**暂停或恢复**时，可在**交接偏好**中选择**经典**或**自适应**，也可选下方一行运行。经典模式暂停自动调整和反馈应用，保留已有反馈，仍按原预算交接，也会继续记录输入。

```sh
constraint-relay preferences --agent codex --project . --mode classic
constraint-relay preferences --agent codex --project . --mode adaptive
```

**清除反馈**时，选择**交接偏好 → 清除反馈**或运行以下命令。这会永久清除该项目和助手所有会话的反馈及衍生模板，保留当前模式、原话和进度笔记。自适应模式下仍会自动筛选。

```sh
constraint-relay preferences --agent codex --project . --reset
```

Relay 只在本机调整交接内容，不训练模型，也不会从反馈中推断新指令、操作权限或任务完成情况。要停止记录，请[断开接入](#remove)。要删除会话，请查看 [`forget`](#privacy)。

<a name="assist"></a>
### 用当前助手核对，还是只在本机筛选？

**默认选择「纯离线」。** Relay 在本机筛选、记录和回查原话。这个选项只关闭下方的额外核对。常规交接、预算内的变更核对提示和自适应模式的[单项回查](#lookback)仍然有效。使用云端助手时，这些内容可能随正常请求发给模型。

如果压缩后常常要重复多个细节，可以为当前项目试用 **当前助手**。在启动器选择 **管理交接偏好**，进入会话并打开 **交接偏好 → 额外核对**。选 **当前助手** 开启，选 **纯离线** 关闭。设置立即保存在本机，只对同一项目和助手生效。演示中的操作不会改动真实项目。

在项目目录运行下面任意一行，分别是开启、查看和关闭。使用其他助手时替换 `codex`。查看结果含 `"assist":"host"` 表示已启用，缺少该字段表示关闭。

```sh
constraint-relay preferences --agent codex --project . --assist host
constraint-relay preferences --agent codex --project .
constraint-relay preferences --agent codex --project . --assist off
```

| 什么时候 | 开启后会多做什么 |
| :--- | :--- |
| 压缩后恢复 | 本机优先检查遗漏的限制、目标和尚未解决的冲突。保留已选中的原话，最多再补 3 轮完整原话，或请助手对照已选轮次。没有合适的候选就不追加。 |
| 之后追问多个细节 | 例如“接待台和带队参观分别由谁负责？”如果有余量，可在同一会话里找这次交接没带上的原话，最多 3 轮。每次压缩最多成功补一次，找不到就不占用这次机会。 |
| 其他时候 | 普通输入、恢复旧会话、手动导出都不会因为这个开关额外调用模型。面板预览只在本机试算。 |

**额度怎么算？** 两项共用至多 512 个额外 UTF-8 字节，计入提示、引用和格式。基础预算和额外额度合计不超过 32,768 字节。基础预算为 3,600 字节时，如果核对先用了 190 字节，追问最多还能用 322 字节。字节与 token 没有固定换算关系。打开交接轨迹查看实际生成的核对和回查用量。交接偏好中的「对比两种交接」仅比较相同基础预算下的自适应和经典筛选。

**助手怎么收到？** 插件通过宿主钩子的 `additionalContext` 附上原话和轮次，沿用宿主已经配置的账号与模型。插件不会提取登录凭据、调用另一个模型接口或保存助手的推断。额外输入可能增加上下文用量、消耗套餐额度或产生费用。模型可能忽略提示或误读原话，引用不能授权操作。关闭只影响后续请求，已经送出的内容可能保留在宿主历史里。

**支持范围。** [Codex](https://learn.chatgpt.com/docs/hooks)、[Claude Code](https://code.claude.com/docs/en/hooks) 和 [Gemini CLI](https://geminicli.com/docs/hooks/reference/) 支持这两步。Gemini 可在压缩后的第一次输入合并处理。DeepSeek Harness 和 WorkBuddy Code CLI 只支持压缩时的核对。豆包 PC 仅记录输入，WorkBuddy 桌面技能需手动交接。外部接入仍在测试。

**边界。** 额外回查只处理有明确记录的近期交接、短问题和可验证的完整原话。超过 2,048 轮会跳过额外回查。改口、同义词、多义词或被过滤的内容都可能造成漏找或误找。切换经典模式、清除反馈或删除单个会话不会关掉项目开关。要关闭它，请选 **纯离线**。要停用全部交接，请[断开接入](#remove)。[查看盲测与失败案例](review.zh-CN.md#reader-trials)。

<a name="lookback"></a>
### 压缩后追问原话

在 Codex、Claude Code 和 Gemini CLI 的自适应模式中，直接问“之前定的缓存上限是多少？”或“我第 5 轮说的是什么？”。无需设置 MCP。普通输入只走原有记录流程，不额外发起搜索或显示提醒。

- 只查当前会话中最近一次交接或恢复时未带入的原话。需要有可核对的交接记录。若同一事件需要先恢复整份交接，会优先恢复。
- 限简短的中英文问法，按明确轮次或连续的主题词匹配。只有一条完整、仍有效的短句符合条件时，才会附上原文和轮次，最多 900 个 UTF-8 字节。
- 多条候选、疑似后续更正、临时要求、敏感内容和部分操作指令都会使它放弃。常见说法也可能漏掉。补充内容会进入宿主的模型请求，历史引用不授予操作权限。
- **经典模式**会停用这项回查。要查已撤回的要求、跨轮次变更或更长内容，可用面板搜索或下方只读工具。

### 想问整句话，又不确定当时的措辞

按 **Ctrl+K**（macOS 用 **⌘K**），输入“我们之前定的交付格式是什么？”，选择 **在当前会话找相关原话**。这个选项只在输入至少 3 个字符后出现，不需要 MCP。最多展示 8 轮本地线索，点开可以核对原文。在内置的使用指南演示中，第 4 轮的 PDF 会标记为已被第 10 轮替代。

普通项目搜索会跨同一项目和助手的多个会话匹配关键词。整句查找只搜索正在看的会话，跳过问题本身，优先展示包含本会话少见词组的原文。结果可能与问题相关却没有答案，也可能已经过期。当前只支持直接的字词重合。

<a name="mcp" id="mcp"></a>
## 通过 MCP 连接助手

MCP 默认以**只读方式连接一个已保存的会话**。在项目的只读或管理面板中选中会话，打开**面板设置 → 连接 Agent**。保持进度笔记选项未勾选，点击**复制 MCP 配置**。复制不会安装或启动服务。配置含本机路径和会话 ID，请勿分享。

**Codex** 默认复制 TOML。将该段合并到[可信项目的 `.codex/config.toml`](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)，同名段落只保留一份。根据实际情况替换绝对路径和 `SESSION_ID`，不要把个人配置提交到共享仓库。若找不到命令，请填写可执行程序的完整路径。

```toml
[mcp_servers.constraint-relay]
command = "constraint-relay"
args = ["mcp", "--agent", "codex", "--project", "C:/work/book", "--session", "SESSION_ID"]
```

**接入后先试读。** 在该项目新开 Codex 会话，请它调用 `relay_context`，核对返回的 `through` 是否与所选会话的最后一轮一致。默认只有三个读取工具。如果换了会话或移动了安装目录，请重新复制配置，重启客户端。[查看接入实测](review.zh-CN.md#client)

**其他客户端**可选择 **通用 · mcpServers JSON**，复制到支持该格式的可信 stdio 客户端。下例查询一份由 Codex 记录的会话。`--agent` 表示原始记录来源。

```json
{
  "mcpServers": {
    "constraint-relay": {
      "command": "constraint-relay",
      "args": ["mcp", "--agent", "codex", "--project", "C:/work/book", "--session", "SESSION_ID"]
    }
  }
}
```

若使用自定义存储目录，请在 `args` 中将 `--home` 和对应的绝对路径放在 `mcp` 之前。客户端若分开填写命令和参数，请按下方命令逐项传入。从其他目录启动时，将 `.` 换成项目绝对路径。进程会等待从标准输入接收 MCP 请求。

```sh
constraint-relay mcp --agent codex --project . --session SESSION_ID
```

| 请助手调用 | 核对内容 |
| --- | --- |
| `relay_context` 传入 `{}` | 查看当前选中的原话和最新记录的用户轮次 `through`。 |
| `relay_search` 传入 `{"query":"索引"}` | 按字面搜索，也可找到按需回查或已失效的原话。 |
| `relay_search` 传入 `{"match":"topic","query":"之前定的缓存上限是多少？","limit":3}` | 用整句找线索。返回 `evidence_only: true`，先核对对象、属性和后续更正。 |
| `relay_turn` 传入 `{"turn":8}` | 行动前核对原话、状态和关联更正。 |

可直接告诉已连接的助手“请用 relay_search 的 topic 模式找一下上次定的缓存上限，核对更正后再答，找不到依据就说不知道”。搜索词上限 128 个字符，默认按字面匹配。整句搜索只在调用时利用本会话内的用词频率，不另存搜索索引。

返回结果经过筛选。每次最多返回 12 个摘录项。若出现 `on_demand`，可用其中的轮次调用 `relay_turn`。超过 16,384 条输入、32,768 个片段，或输入与片段中任一组超过 4 MiB 时，回查停止并返回 `archive_limit`，避免只看尾部而把旧话当成新要求。若 `partial`、`missing` 或 `unknown` 表明信息不足，请核对所引轮次或[在本机回查](#settings)。以当前用户要求和宿主规则为准，历史原话不授予权限。

**可选的进度笔记权限**会增加 `relay_read_checkpoint` 和 `relay_save_checkpoint`。复制配置前勾选进度笔记读写选项，或使用下方命令。撤销权限时，先停止进程，再去掉该选项重新连接。切换会话时需重新绑定。

```sh
constraint-relay mcp --agent codex --project . --session SESSION_ID --allow-checkpoints
```

<a name="checkpoint" id="checkpoint"></a>
## 保存与核实进度笔记

每个会话可保存一份**未经核实的进度笔记**。需要时向 `relay_read_checkpoint` 传入 `{}`，或运行下方命令读取。钩子和 `relay_context` 不会自动带入笔记。每次保存都会整份替换。

```sh
constraint-relay checkpoint --agent codex --project . --session SESSION_ID
```

`through` 填最新用户轮次，取自刚刚读取的命令行结果 `latest` 或 `relay_context` 返回的 `through`。每项的 `turn` 指向对应的用户要求，可以早于最新轮次，须能定位到一条完整、有效且没有歧义的原话。示例假设用户最新一轮是第 8 轮，要求添加术语索引。

每份笔记包含 1–6 项，状态可选 `next`、`tried`、`check` 或 `reported_done`。可选的备注限单行、最多 240 个字符。请勿填写密钥或原始日志。

将对象传给 `relay_save_checkpoint`，或通过标准输入向 `--save` 传入一个 UTF-8 JSON 对象。若使用 Windows PowerShell 5.1 传递中文笔记，请先在当前窗口把输出设为 UTF-8，避免管道把中文替换成问号。

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
```

示例命令如下。

```powershell
'{"through":8,"items":[{"turn":8,"state":"check","note":"核对术语索引。"}]}' | constraint-relay checkpoint --agent codex --project . --session SESSION_ID --save
```

**继续工作前**，对照 `through` 和 `latest`。若保存失败，或 `stale`、`partial`、`recheck_tried` 中任一项为真，请先重读相关原话再重试。引用失效的轮次列在 `stale_turns`，对应备注不再返回。

Git HEAD 只能提供线索。`git_head` 为 `changed` 或 `unknown` 时需重新核对。即使为 `same`，也无法反映未提交的改动或证明测试通过。请检查代码差异、重跑相关检查，再判断 `tried` 或 `reported_done` 是否仍可信。

**只清除笔记**请用以下命令。原话和反馈会保留。

```sh
constraint-relay checkpoint --agent codex --project . --session SESSION_ID --clear
```

<a name="privacy"></a>
## 存储与删除

为了判断当前活动轮次，Codex 压缩时插件可能读取宿主指定的对话记录末尾最多 4 MiB。删除会话是逻辑删除，不能保证安全擦除。导出的 Markdown 也需要妥善保管。

启用记录后，Relay 将新提示词保存到**未加密**的 `ledger.sqlite3`，按工作目录、助手和会话区分。数据库还保存反馈、已评价原话的开头指纹和可选的进度笔记。脱敏可能遗漏敏感信息。交接内容、MCP 返回结果和手动分享的片段都可能发送给模型服务商。请妥善保管命令行输出、配置、截图、导出文件和备份。

- Windows · `%LOCALAPPDATA%\ConstraintRelay`
- macOS / Linux · `$XDG_STATE_HOME/constraint-relay`，未设置时为 `~/.local/state/constraint-relay`

**仅删除一个会话**时，请先结束该会话并停止对应的 MCP 服务。以下命令会删除该会话在本机保存的原话、交接记录、反馈和进度笔记。相关模板会扣除这些反馈，项目模式和其他会话保持不变。请确认返回 `forgot_session: true`。

```sh
constraint-relay forget --agent codex --project . --session SESSION_ID
```

只有在确实要**清空同一存储目录下所有项目的数据**时，才停用使用该目录的所有钩子和插件，停止对应的 MCP 服务，关闭 Relay，再删除其中的 `ledger.sqlite3` 及其 SQLite 附属文件。

**宿主历史仍会保留。** 执行 `forget` 或删除 Relay 本地数据库都不会清除 DSH 的会话历史，包括[分支会话](#deepseek)继承的交接文本。宿主记录、已上传的插件、服务商日志和备份副本需另行处理。

<a name="remove"></a>
## 备份、升级与卸载

修改已有配置时，Relay 会在同一目录保存以 `.constraint-relay-backup` 结尾的备份，已有备份不会被覆盖。恢复前先比较差异，以免丢失后续修改。请勿将备份和本机专用命令提交到共享仓库。

**项目钩子** — Codex、Claude Code 或 Gemini CLI 点击**断开连接**，WorkBuddy 点击**断开 Code CLI**。也可将下方命令中的 `codex` 换成对应的[助手标识](#hosts)。

```sh
constraint-relay uninstall --agent codex --project . --dry-run
constraint-relay uninstall --agent codex --project .
```

**Codex 原生插件** — 运行 `codex plugin remove constraint-relay@relay-local`。如专用市场已无其他用途，再运行 `codex plugin marketplace remove relay-local`。重启 Codex 并检查 `/hooks`。

**DeepSeek Harness** — 停止 DSH，去掉 Relay 的 `--patch` 参数后重启。若在 DSH 中另行启用了插件，也请停用。

**豆包 PC** — 先在豆包中停用或移除个人插件，再清理本地启动器。删除本机文件不会移除账号中已上传的插件。

**WorkBuddy 桌面端** — 在 WorkBuddy 中停用或移除技能。此操作不会改动 Code CLI 钩子。

**升级** — 关闭宿主和 Relay，备份配置与数据，再解压新版便携包，或在新版源码目录执行 `python -m pip install --upgrade .`。重新应用项目钩子。Codex 原生插件请使用新目录重新打包。验证成功后再清理旧运行环境。断开连接会保留[已保存的提示词](#privacy)。

升级 DeepSeek Harness、豆包 PC 或 WorkBuddy 桌面技能时，若 `prepare` 提示本地包不同，**只备份并移走报错中指出的生成目录**，保留数据目录。再次运行 `prepare`，审阅文件后按[对应的接入步骤](#hosts)重新加载或上传。Relay 不会覆盖有改动的包。

<a name="troubleshooting"></a>
## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 启动器打不开或缺少 Tk | 使用带 Tk 的 Python 3.10+，或改用命令行安装。找不到命令时，激活安装环境并尝试 `python -m constraint_relay --help`。 |
| `doctor` 显示 `absent` 或 `different` | 预期文件或钩子缺失或不匹配。核对项目、可执行文件、存储路径、版本和字节预算。项目钩子请对照安装预览和当前配置。DeepSeek 和豆包请检查生成的文件。 |
| `prepare` 拒绝覆盖本地文件 | 检查改动并备份整个目录，再将其移到别处。用 `dbx` 上传个人插件可能更新 `project.json`，请保留账号绑定信息和 `.dbx/` 元数据。 |
| 看不到会话 | 核对宿主授权、工作目录、智能体和存储路径。在主会话发送新提示词。安装前的历史消息不会导入。 |
| 有会话却没有交接记录 | 自动交接请恢复同一会话，发送一条新提示词并检查宿主报错。[豆包 PC](#doubao) 和 [WorkBuddy 桌面端](#workbuddy) 需手动交接。 |
| 看不到反馈按钮或无法保存 | 打开[管理交接偏好](#memory)，选择自适应模式并返回当前预览。会话有变化时请刷新。部分轮次不支持反馈。 |
| 拒绝写入配置 | 先备份，再检查 JSON 语法、`hooks` 对象和事件数组。将其他命令与 Relay 管理的钩子组分开。配置文件不能是符号链接。 |
