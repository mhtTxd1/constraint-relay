# Constraint Relay 0.8.0 · 安装与使用

[项目首页](../README.zh-CN.md) · [English](guide.md)

[安装](#install) · [命令行](#cli) · [选择助手](#hosts) · [Codex 原生插件](#native) · [DeepSeek](#deepseek) · [豆包 PC](#doubao) · [WorkBuddy](#workbuddy)

[查看器](#settings) · [项目偏好](#preferences) · [逐轮反馈](#memory) · [原话格式](#quotes) · [额外核对](#assist) · [直接追问](#lookback) · [按轮次禁止引用](#withhold)

[MCP](#mcp) · [进度笔记](#checkpoint) · [隐私与删除](#privacy) · [升级与卸载](#remove) · [常见问题](#troubleshooting)

<a name="install"></a>
## 安装与启动

- **Windows x64** · [便携版 ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-windows-x64.zip) · [SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-windows-x64.zip.sha256)。程序未签名，请先核对哈希值。完整解压到长期保留的目录，运行其中的 `ConstraintRelay.exe`。已安装的钩子仍需调用该目录内的文件。
- **源码版** · 解压 [v0.8.0 源码](https://github.com/mhtTxd1/constraint-relay/archive/refs/tags/v0.8.0.zip) 或使用本地仓库。启动器需要 Python 3.10+ 和 `tkinter`。在仓库根目录，Windows 双击 `Launch.cmd`，macOS/Linux 运行 `bash Launch.command`，各平台也可运行 `python -m constraint_relay setup`。按需将 `python` 换成 `python3`。

启动器默认显示中文，按 Ctrl+L 切换语言。点击**体验临时演示**（Ctrl+D）即可用临时数据[试用示例会话](#memory)。使用演示或查看器时请保持启动器运行。已安装的钩子可独立运行。

记录提示词前，请先了解[保存哪些数据](#privacy)。点击**选择文件夹…**（Ctrl+O），选中平时启动助手的确切目录，再选择[助手](#hosts)。发送第一条消息前即可设置[项目偏好](#preferences)。macOS 也可用 ⌘ 代替 Ctrl。

<a name="cli"></a>
### 命令行安装

下载 [v0.8.0 的 wheel](https://github.com/mhtTxd1/constraint-relay/releases/tag/v0.8.0)，将 `python -m pip install ./FILE.whl` 中的文件名换成实际文件名后运行。也可在 Relay 源码目录中运行以下命令。请使用会长期保留的 Python 环境。`dsh`、`dbx` 等宿主工具需另行准备。

```sh
python -m pip install .
constraint-relay --help
```

**切换到目标项目目录**后再运行其余示例。便携版可将 `constraint-relay` 换成 `ConstraintRelay.exe` 的完整路径。将 `codex` 换成记录提示词的[助手标识](#hosts)。

安装项目钩子时，请先运行第一行预览，核对后再运行第二行写入配置。第三行执行本机自检。

```sh
constraint-relay install --agent codex --project . --dry-run
constraint-relay install --agent codex --project .
constraint-relay doctor --agent codex --project .
```

- `--dry-run` 不写文件。查看 `config`、`changed` 和 `hook_counts`，核对目标文件以及新增、更新、移除和未变的钩子组数。`proposed.hooks` 只含 Relay 生成的钩子组。**切勿用预览覆盖整个宿主配置。** 其他设置和命令不会出现在预览里，本机路径和生成的命令仍需保密。
- 核对原设置 `previous` 和预期设置 `requested`。存储路径或预算不一致时，请显式指定 `required_options` 所列参数。`--home` 放在 `install` **之前**，`--budget` 放在其**之后**。只使用可信路径。确认预览后去掉 `--dry-run` 即可应用。

```sh
constraint-relay --home "$HOME/relay-data" install --agent codex --project . --budget 4096 --dry-run
```

所有命令请使用同一个绝对存储路径。`--home` 优先于 `CONSTRAINT_RELAY_HOME`。切换目录不会迁移旧数据。基础预算默认 3,600 个 UTF-8 字节，可设为 900–32,768。已安装的钩子会保存解析后的路径和预算。更改时请重新应用钩子或[重新生成插件](#remove)，自检和预览也要传入相同预算。宿主仍可能截断文本。

DeepSeek、豆包和 WorkBuddy 桌面端使用 `prepare` 生成项目专属目录 `directory`，按 `entry` 指向的文件或文件夹接入。生成过程仅在本机进行，需另行启用。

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

启动器启用钩子后会自动**自检**。`doctor` 的 `isolated_self_test` 为 `pass` 表示隔离样例通过。`project_hooks` 为 `match` 表示本地钩子配置匹配，为 `prepared` 表示 DeepSeek 或豆包的本地文件符合预期。实际启用状态和信任权限需在宿主内检查。在所选目录重启助手，只批准你信任的命令。

**验证自动交接。** 在测试项目中分三次发送「禁止部署。」「导出为 CSV。」「把 CSV 改成 XML。」压缩或恢复同一会话，再发送「继续。」打开**只读查看项目 → 交接记录**，检查是否带入 XML 和禁止部署的要求。记录只说明 Relay 准备了哪些内容，宿主可能截断文本，模型也可能忽略它们。

### 如何计算轮次

Relay 按确切的工作目录、助手和会话分别给已记录的用户消息编号。请以**记忆清单**中的轮次为准，连「继续」也可能占一轮。接入前的聊天历史不会导入。

- Codex、Claude Code 和 WorkBuddy Code CLI 在 `UserPromptSubmit` 记录输入，在压缩或恢复会话触发 `SessionStart` 时交接。Codex 和 Claude 同时使用 `turn_id`、可用的 `event_id` 和脱敏后的文本识别重试。即使在宿主的同一轮内，用新消息 ID 重申的要求也会另记。只有一个 ID 时，该 ID 下的相同输入可能合并。两个 ID 都缺失时，重试可能重复计数。
- 稳定的事件 ID 有助于避免重复交接。记录消息时，WorkBuddy Code CLI 也可使用 `generation_id`，Gemini 可使用 `timestamp`。Gemini 收到 `PreCompress` 后要等下一条新的 `BeforeAgent` 输入，标记迟到会推迟交接。恢复会话会清除待处理标记，`clear` 会将旧会话归档到单独的 ID。
- 对于「仅本次回复」的要求，Codex 和 DeepSeek 只在压缩时能确认仍处于同一轮的情况下才可能带回。识别到下一轮时可附上过期提示。恢复旧会话不会延长临时要求的有效期。

<a name="native"></a>
## Codex 原生插件

同一项目只选一种 Codex 接入方式。如已安装项目钩子，请先[卸载](#remove)。安装 Relay 命令行工具后，在项目外指定一个**尚不存在**的目录来生成本地 [Codex 插件市场](https://learn.chatgpt.com/docs/plugins)。

```sh
constraint-relay bundle --project . --output ../relay-market
codex plugin marketplace add ../relay-market
codex plugin add constraint-relay@relay-local
codex plugin list
```

仅生成插件包不会启用插件。请在 Codex 中确认插件已启用，检查 `/hooks`，然后在 `--project` 指定的目录中验证。子目录不会匹配。请保留插件市场和运行环境。`doctor` 的 `native_plugin` 会显示 `not_checked`，此时项目钩子显示 `absent` 属正常情况。

<a name="deepseek"></a>
## DeepSeek Harness（DSH）

点击**生成本地插件**，再点击**复制命令**。在所选项目目录的终端中运行复制的命令，Windows 请用 PowerShell。也可直接使用命令行，将第二行的示例路径换成第一行返回的 `entry` 绝对路径。

```sh
constraint-relay prepare --agent deepseek --project .
dsh web --patch "/absolute/path/to/local.patch.yml"
```

每次要使用 Relay 时，请带上该补丁启动 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)。在 DSH 中确认插件状态，如需启用请手动操作。生成目录中的 `relay.json` 含本机路径和命令，请将整个目录保留在原位，切勿分享。

在所选目录的本地主会话中[验证交接](#hosts)。恢复会话或成功压缩后，插件会在下一个可处理的步骤尝试交接一次，**先交接，再记录新输入**。请在压缩前发送[禁止引用指令](#withhold)。访客轮次、远程工作区、子助手、从已有历史创建的分支会话和以 `/` 或 `!` 开头的输入会被跳过。取消、超时或切换工作区可能中断交接。

**分支会话隐私。** DSH 可能将交接文本保存为 `user/message` 事件，标记为 `source.kind=constraint-relay`。即使 Relay 跳过了分支会话，分支仍可能继承旧的交接文本。分享前请检查历史记录。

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

点击**生成桌面技能** → **打开文件夹**，或运行 `constraint-relay prepare --agent workbuddy --project .`。也可下载 [v0.8.0 技能 ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-workbuddy-skill.zip)。

在[技能 > 上传技能](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)中选择技能 ZIP（本机生成的文件名为 `constraint-relay.zip`）。未经修改的技能 ZIP 仅含 `constraint-relay/SKILL.md`，可以分享。交接文件请私下保管。技能不会安装钩子，也不会在 Relay 中记录会话。

**验证。** 请技能生成一份含一条测试约束的 Markdown 交接。在新会话粘贴或附上该文件，请技能指出这条约束。

### Code CLI · 自动交接

点击**启用 Code CLI 钩子**，或检查安装预览后运行 `constraint-relay install --agent workbuddy --project .`。在同一目录重启 WorkBuddy Code CLI，并核对[钩子权限](https://www.workbuddy.cn/docs/cli/hooks)。**Code CLI 自检**、`constraint-relay doctor --agent workbuddy --project .` 和查看器只反映 CLI 侧的情况。最后[验证自动交接](#hosts)。

Code CLI 钩子只匹配安装时指定的目录，会跳过子助手和内部续写。若 `SessionStart` 缺少 `cwd`，钩子进程的工作目录和 `CODEBUDDY_PROJECT_DIR` 指定的绝对路径必须都与安装目录一致。CodeBuddy Code 检查通过也无法确认桌面技能已启用。

<a name="settings"></a>
## 查看会话

在启动器中选择**只读查看项目**查看记录，或选择**管理交接偏好**调整偏好。查看器使用中文界面。命令行可任选一行，分别打开临时演示、只读面板或管理面板。使用 `--no-open` 时，请自行打开终端打印的本机地址。请勿分享该地址。按 Ctrl+C 停止服务。

```sh
constraint-relay dashboard --demo
constraint-relay dashboard --agent codex --project . --no-open
constraint-relay dashboard --manage-memory --agent codex --project .
```

用**切换会话**选中目标，再从**面板设置 → 复制会话 ID** 获取 `SESSION_ID`。项目、助手和[存储路径](#cli)要与记录时一致。

```sh
constraint-relay status --agent codex --project . --session SESSION_ID
constraint-relay pack --agent codex --project . --session SESSION_ID
constraint-relay page --agent codex --project . --session SESSION_ID
constraint-relay recall --agent codex --project . --session SESSION_ID --turn 1
```

- `status` 显示输入数量和最近一次交接记录。`pack` 在本机预览下一次压缩交接，包含已开启的额外核对。查看 `coverage.omitted_required`，行动前核实遗漏的限制。**交接预算**只影响试算。预览不会生成交接记录。
- `page` 分页查看有效摘录，也能看到预览未选中的内容。若 `next_cursor` 为数字，将它传给 `--cursor`，将 `revision` 的值传给 `--revision`。会话有变化时请从第一页重查。`recall` 读取脱敏后的历史消息，**包括[已禁止引用的轮次](#withhold)**。
- 按 **/** 搜索当前会话，按 **Ctrl+K**（⌘K）跨会话搜索同一项目和助手的记录。输入 3–128 个字符后选择**在当前会话找相关原话**，最多显示当前会话的 8 条线索。请点开原文并核对后续更正。用词相似的答案可能早已失效。
- 打开**核对摘要 → 核对范围**，粘贴摘要。选**最新要求**核对限制、变更和暂停项，或选某次交接，只核对当时带入的原话。索引不全的记录可能只能查看统计。逐句匹配可能漏掉改写。摘要只在浏览器内处理，关闭对话框即清空。
- **导出交接**默认勾选预览中的摘录。复制或下载 Markdown 前，请检查勾选内容和可选备注。只有主动勾选才会附上项目名和助手。会话或偏好有变化时，请刷新并重新勾选。导出选择不影响原话和后续自动交接。

### 更正、暂停或恢复任务

暂停、取消或恢复时请点明任务。例如，重名时原本先比注册日期再比序号，后来改成只用编号。要恢复时可说「收回用编号的改动，重名时还是恢复原来那两步排序，顺序按原来的。」在**记忆清单**核对关联轮次。遇到同名任务或一次更改多个任务时，请说明还要保留哪些内容。

「我刚把消息列表修好了。」这类明确的完成说明可让对应任务退出待办，结果仍需自行验证。基础预算有余量时，**助手核对范围**会提示当前模型对照原话判断含义不明的改动。关闭额外核对后仍可能出现该提示。Relay 不保存模型的判断，也不授予操作权限。

<a name="preferences"></a>
## 设置项目偏好

设置适用于**同一存储目录、同一项目文件夹和同一助手下的所有会话**。默认使用**自适应**模式，额外核对为**关闭**，原话格式为**标准**。三项可以独立调整。

1. **尚未发送消息时**，在启动器选好项目和助手，点击**管理交接偏好**。在**等待第一段会话**页面的**交接偏好**区域设置**交接模式**、[**额外核对**](#assist)和[**原话格式**](#quotes)。保存只会写入本机设置，不会创建会话或启用记录。
2. **已有会话时**，在同一管理面板选中会话，打开**面板设置 → 交接偏好**。正在查看历史记录时，请先点**返回当前预览**。若编辑期间收到新消息或其他窗口改动了偏好，请刷新并核对保存结果。
3. **使用命令行时**，记录前后均可运行下列命令。第一行查看设置，每次更改只选一个操作。`mode`、`votes` 和 `patterns` 分别表示模式、已反馈轮数和模板数。省略 `assist` 表示 `off`，省略 `quotes` 表示 `standard`。

```sh
constraint-relay preferences --agent codex --project .
constraint-relay preferences --agent codex --project . --mode classic
constraint-relay preferences --agent codex --project . --mode adaptive
```

**经典**模式会暂停自适应排序、反馈应用和[直接追问回查](#lookback)，保留已有反馈，继续记录和基础交接。原话格式和已开启的额外核对也会保留。要停止记录，请[断开接入](#remove)。

<a name="memory" id="memory"></a>
## 自适应记忆与逐轮反馈

**先用演示试一次。** 选择**切换会话 → 整理读书笔记**。在**记忆清单 → 按需回查**中打开第 3 轮，选**优先带入**，查看下一次交接预览。选**恢复默认**即可撤销。

在自己的项目中，从启动器打开[管理交接偏好](#preferences)。使用自适应模式，在当前预览的**记忆清单**中打开一条原话。每次反馈针对**整轮输入**。

- **优先带入**（`more`）在空间紧张时提高优先级，能否带入仍取决于预算和后续更正。明确的更正可能让旧值不再优先，原反馈仍保留。
- **减少带入**（`less`）将适合的背景信息留待回查。要阻止引用，请另发[禁止引用指令](#withhold)。限制、更正和临时要求等轮次可能缺少部分操作。
- **交接偏好 → 查看反馈**列出轮次、反馈方向和可显示的摘录。可从**其他有反馈的会话**切换查看。只读面板和管理面板均可查看反馈。在管理面板中，点击某轮旁的**撤销**即可单独撤销该轮反馈。即使已切换到经典模式，或原话已过期、被替代或隐藏，仍可撤销。详情中的**恢复默认**作用相同。

将示例中的会话 ID 和轮次换成实际可操作的值，按需选一行运行。命令行摘要只显示总数，逐条反馈请在面板中查看。

```sh
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 3 --rate more
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 4 --rate less
constraint-relay preferences --agent codex --project . --session SESSION_ID --turn 3 --rate undo
```

**跨会话生效的模板**来自主动反馈。同一项目和助手下，两条不同原话的标签或特征鲜明的开头相同，且反馈一致，就可能形成模板。可对「随记｜桌上的茶还温着。」和「随记｜旁边放着纸质目录。」分别选 `less`。相同文本只计一次。反馈相互矛盾时暂停使用模板。已失效原话的反馈在撤销前仍可参与模板学习。

**清除反馈**或 `--reset` 会永久清除该范围内所有会话的反馈和衍生模板，保留三项[项目偏好](#preferences)、原话、交接记录和进度笔记。

```sh
constraint-relay preferences --agent codex --project . --reset
```

### 自适应模式使用哪些本机记录

自动调整只在同一会话内生效。重复的闲聊可以留待回查。空间紧张时，明确的改动、定义和 `page_size=40` 等设置可能优先带入。可在原话详情中查看原因。`coverage.memory.deferred` 单独统计留待回查的轮次，不与预算不足造成的遗漏混算。

Relay 最多查看最近 8 次有后续输入的压缩或恢复记录。若在交接后 4 轮用户输入内重申遗漏的目标，**新一轮**的优先级可能提高。仅预览不计入记录。

**交接偏好 → 对比两种交接**展示两种模式在相同基础预算下会选择哪些轮次，不含额外核对。以下只读命令只返回统计和轮次，不输出原话。`observed.reassertions` 使用实际交接记录，无法证明模型读到了哪些内容。

```sh
constraint-relay compare --agent codex --project . --session SESSION_ID --budget 3600
```

<a name="quotes"></a>
## 选择原话格式

在**交接偏好 → 原话格式**选择**标准**或**紧凑**，也可选一行命令更改该项目和助手的设置。

```sh
constraint-relay preferences --agent codex --project . --quotes compact
constraint-relay preferences --agent codex --project . --quotes standard
```

- **标准**（默认）在提示信息之后每行放一个 JSON 摘录对象。旧版逐行解析工具请沿用此格式。
- **紧凑**可将**至少 6 行摘录**合并为一个 JSON `sources` 表格，同一轮可以占多行。提示、顺序、轮次、原文和标注均保留。若表格不能节省字节，仍会使用标准格式。

启用紧凑格式时，读取工具需兼容两种格式。请从表格首行读取列名。每行可省略末尾的可选值，若 `metadata?` 前的 `kind?` 缺失，会用 `null` 占位。使用 Python 时，`constraint_relay.projection.canonical(text)` 可将完整、可识别的表格交接文本还原为标准格式，其他文本原样返回。

先筛选和核对，再调整格式。节省的字节不会用来补选更多摘录或增加[额外核对额度](#assist)。启用紧凑格式后，查看 `pack` 返回的 `bytes` 和 `coverage.projection` 下的 `format`、`before_bytes`、`saved_bytes`。面板也会显示节省量。额外核对按精简前的用量计，UTF-8 字节数不能直接换算成 token 或费用。`page`、`recall`、MCP 返回结果和手动导出的 Markdown 仍使用各自的格式。

<a name="assist"></a>
## 按需开启额外核对

压缩前打开[**交接偏好**](#preferences)，选**额外核对 → 当前助手**。选**关闭**（默认）可停止后续额外核对。经典和自适应模式都可以单独设置这项开关。

```sh
constraint-relay preferences --agent codex --project . --assist host
constraint-relay preferences --agent codex --project . --assist off
```

| 助手 | 压缩时额外核对 | 一次多项追问 | 自适应模式下[直接追问单项](#lookback) |
| --- | --- | --- | --- |
| Codex、Claude Code、Gemini CLI | 支持 | 支持 | 支持 |
| DeepSeek Harness、WorkBuddy Code CLI | 支持 | 不支持 | 不支持 |
| 豆包 PC | 仅记录输入 | 不支持 | 不支持 |
| WorkBuddy 桌面端 | 只提供手动技能 | 不支持 | 不支持 |

1. **压缩时**，Relay 可请当前模型核对已选原话中的冲突，或补回最多 3 轮涉及目标和限制的完整原话。基础交接已选的内容会保留。仅恢复旧会话不会触发这项核对。
2. **压缩后**，直接问「之前说的请求超时和重试次数各是多少？」最近一次交接记录必须仍是开启核对时的那次压缩。Relay 可从压缩范围内补回最多 3 轮遗漏的原话。Gemini 可在压缩后的第一条输入合并处理这两步。没有命中时保留机会，只补回部分答案也可能用掉这次机会。

两步每次压缩共用最多 **512 个额外 UTF-8 字节**，包括提示、引用和格式。基础预算加额外额度合计不超过 **32,768 字节**。基础预算为 3,600 字节时，若核对用了 190 字节，后续追问最多还可用 322 字节。在**查看用量规则**和**交接记录**中核对用量。`pack` 的 `coverage.assist` 会列出基础预算、额外上限和已增加的字节数。`status` 可能返回 `last_assisted_question`。

多项追问须在第 2,048 轮用户输入以内，单条问题限 240 个可打印字符，另受[历史记录上限](#mcp)约束。请将新任务、排除项和撤回指令与问题分开发送。含义不明、后来有更正或依据不足时，可能只找到部分原话或完全跳过。请逐项核实。

Relay 在本机筛选依据，随宿主已有请求交给模型，无需另配密钥或单独调用模型。额外输入可能占用上下文、消耗额度或产生费用。选**关闭**后，常规交接、范围核对和自适应模式的单项回查仍可能发给已配置的模型。

<a name="lookback"></a>
## 直接追问一个遗漏的细节

**只看到“备选词也一样”，不知道哪里一样？** 在最新版源码中打开 **记忆清单**，点原话，展开 **查看前后原话**。可以先在演示中试第 2 轮。手机窄屏会打开记忆详情。只查当前页面里紧邻的两轮可见片段，缺一侧时只显示另一侧，不会跳过缺失的轮次。回看历史交接时只显示截至当时的内容。展开不会把这些文字发给助手。0.8.0 发布包尚无此入口。

在 Codex、Claude Code 或 Gemini CLI 中使用**自适应模式**，压缩或恢复后在**同一会话**直接用中英文短句追问。关闭额外核对时也可使用，无需配置 MCP。

| 已知线索 | 问法 |
| --- | --- |
| Relay 轮次 | 我第 1 轮说了什么？ |
| 具体对象和属性 | 之前定的缓存上限是多少？ |
| 精确的设置名 | 之前说的 AUTO_RETRY_LIMIT 是多少？ |

问题限单行，最多 240 个可打印字符，**按主题或设置名追问时限 180 个字符**。每次只问一个大小写完全一致的标识符，长度为 4–64 个字符，包含点、下划线或小写紧接大写的组合，如 `preview.buffer_size`、`AUTO_RETRY_LIMIT` 或 `flushDelayMs`。可匹配单独写明的数值或布尔设置，如 `AUTO_RETRY_LIMIT = 3`。命令、表达式和不完整的名称不符合这种匹配条件。

- Relay 只在最近一次有完整索引的宿主交接范围内查找未带入的原话。候选目标或规则必须独占一整条仍有效的用户消息，最多 240 个可打印字符。交接之后的新消息不在候选中，另受[历史记录上限](#mcp)约束。预览或单说「继续」不会触发搜索。
- 每次符合条件的提问最多补回**一条原话及轮次，连同提示不超过 900 个 UTF-8 字节**，独立于 512 字节的核对额度。同一事件优先恢复整份交接。**Gemini 在 `PreCompress` 后的第一条输入**若是单项追问，只用**基础预算余量**补回遗漏轮次，不挤掉已选原话。标记迟到时交接也会顺延。
- 即使明确指定轮次，也不能绕过[禁止引用](#withhold)。疑似更正、匹配不唯一、临时或敏感内容、操作请求和 `less` 反馈都可能阻止回查。没有结果时可查看[面板](#settings)。切换到经典模式会停用这项回查。

<a name="withhold"></a>
## 按轮次禁止引用

**先确认所有入口都已更新到 0.8.0 或更高版本。** 请按[升级步骤](#remove)更新项目钩子、本地插件和 MCP，重启助手及正在运行的 MCP 进程。只打开新版面板不会更换旧钩子。旧程序仍可能引用原话。

旧版 Codex 或 Claude 记录可能只有宿主轮次标识。升级期间重试同一条输入时，如果宿主轮次标识和已保存文本一致，且其中一条只有旧版轮次标识，新版会将这些副本一起隐藏。`coverage.withheld` 因而可能大于指定轮数。记录和编号仍然保留。不同宿主轮次里的副本、两个都有独立消息标识的新提交，仍需分别指定。

1. 在**记忆清单**中确认**用户轮次**。在下一次交接前，向正在记录的同一会话单独发送一条纯文本消息，不加引号。禁止引用一轮可发送 `不要再引用第 1 轮。` 多轮可发送 `请勿引用第 1 轮和第 2 轮原话。` 也支持英文，例如 `Do not quote turns #1 and #2.`
2. **每句列出 1–16 个已存在的较早轮次**，每个编号用 1–9 位十进制数字，不加前导零。**每句最多 240 个字符**。较长列表请拆成多句。不要依赖范围写法、未来轮次、引用示例、问句、条件句或「别再引用那个」等含糊指代。
3. 刷新面板并运行 [`pack`](#settings)。查看 `coverage.withheld` 和限制核对提示。该数值统计有摘录且被禁止引用的轮次，包含识别出的重试副本。关联项可能额外隐藏。若字段缺失或数量不符，请先核对会话和措辞再分享。

**两种模式都生效。** 后续 Relay 交接、`page`、刷新后的面板、搜索、导出、单项和多项回查、MCP 结果都会排除指定的整轮消息。依赖该轮的操作、旧值或关联改动也可能被排除。隐藏取消指令不会让已取消的任务重新生效。独立的禁令可能继续保留。新发的禁止引用指令还可能使旧[进度笔记](#checkpoint)的**所有条目**失效，即使它们引用了其他轮次。

**原文仍保存在本机数据库。** [`recall`](#settings) 仍可读出脱敏后的原文。向模型点名追问或撤销反馈都不会解除禁止引用。未识别为重试的其他副本、旧导出、宿主历史和其他会话不受影响。如需删除本机会话，请用 [`forget`](#privacy)。

<a name="mcp" id="mcp"></a>
## 通过 MCP 连接助手

MCP 默认以**只读方式连接一个已保存的会话**。在项目的只读或管理面板中选中会话，打开**面板设置 → 连接 Agent**。保持进度笔记选项未勾选，点击**复制 MCP 配置**。复制不会安装或启动服务。配置含本机路径和会话 ID，请勿分享。

**Codex** 默认复制 TOML。将该段合并到[可信项目的 `.codex/config.toml`](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)，同名段落只保留一份。根据实际情况替换绝对路径和 `SESSION_ID`，不要把个人配置提交到共享仓库。若找不到命令，请填写可执行程序的完整路径。

```toml
[mcp_servers.constraint-relay]
command = "constraint-relay"
args = ["mcp", "--agent", "codex", "--project", "C:/work/book", "--session", "SESSION_ID"]
```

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

连接后先调用 `relay_context`，核对 `through` 是否与所选会话的最新轮次一致。搜索词限 1–128 个字符，`limit` 可设为 1–8，默认 5。单次回查最多返回 12 个经过筛选的摘录项。若有 `on_demand`，可用列出的轮次调用 `relay_turn`。出现 `partial`、`missing` 或 `unknown` 时，证据可能不完整。[禁止引用的轮次](#withhold)和被排除的关联项即使点名回查也不会返回。

超过 16,384 条用户消息、32,768 个摘录，或任一组文本超过 4 MiB 时，回查返回 `archive_limit`。请先在本机核对原始记录。

**进度笔记权限**会增加 `relay_read_checkpoint` 和 `relay_save_checkpoint`。复制配置前勾选进度笔记读写选项，或加上下方命令中的开关。撤销权限时，先停止服务，去掉开关后重新连接。

```sh
constraint-relay mcp --agent codex --project . --session SESSION_ID --allow-checkpoints
```

### 何时需要重新连接

- 客户端启动本机 stdio 进程，持续读取同一个会话中的新输入。会话尚不存在时，`through` 可为 0。进程会绑定首次能核实身份的会话。在面板中切换会话不会改变已复制的配置。
- 执行 `forget` 或 Gemini `clear` 后，即使宿主复用同一个 ID，已绑定的进程也会拒绝后续读写。请停止进程，核实目标会话，重新复制配置并重启客户端。重启后的进程可能绑定到同 ID 的新会话。
- 若旧会话缺少可核实的身份信息，请更新钩子，在**原会话**记录一条不含敏感信息的新消息，再重新连接。仅恢复会话还不够。若已无法恢复，请在本机查看。停用后请从客户端移除不用的服务配置。

<a name="checkpoint" id="checkpoint"></a>
## 保存与核实进度笔记

每个会话可保存一份**未经核实的进度笔记**。需要时向 `relay_read_checkpoint` 传入 `{}`，或运行下方命令读取。钩子和 `relay_context` 不会自动带入笔记。每次保存都会整份替换。

```sh
constraint-relay checkpoint --agent codex --project . --session SESSION_ID
```

`through` 填最新用户轮次，取自刚刚读取的命令行结果 `latest` 或 `relay_context` 返回的 `through`。每项的 `turn` 指向对应的用户要求，可以早于最新轮次。每项必须引用一条独占整轮、仍然有效的完整要求。已暂停或仅限一次回复的要求不能用作依据。示例假设用户最新一轮是第 8 轮，要求添加术语索引。

每份笔记包含 1–6 项，状态可选 `next`、`tried`、`check` 或 `reported_done`。可选的备注限单行、最多 240 个字符。请勿填写密钥或原始日志。

将对象传给 `relay_save_checkpoint`，或通过标准输入向 `--save` 传入一个 UTF-8 JSON 对象。若使用 Windows PowerShell 5.1 传递中文笔记，请先在当前窗口把输出设为 UTF-8，避免管道把中文替换成问号。

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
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

**粘贴截图时**，如果助手传入完整的临时截图模板，Relay 会在写入前用通用标记替换识别出的 `codex-clipboard-…png` 临时路径和文件名，交接只引用「My request」之后的文字。`image_omitted: true` 表示图片没有随文字交接。需要视觉信息时，请回到原会话核对。旧账本里匹配的模板在读取时跳过，原记录不会被改写。普通项目文件名、混合文件列表、正文中手写的路径和未知格式可能继续保留。不同宿主提供的输入格式可能不同。

**启用记录后，新输入的用户提示词会写入本机未加密的 SQLite 数据库。** `ledger.sqlite3` 还会保存摘录、项目和会话标识、用于识别重试的事件信息、交接记录、偏好、反馈、已评价原话的开头指纹，以及可选的进度笔记。默认目录取决于系统。

- Windows · `%LOCALAPPDATA%\ConstraintRelay`
- macOS / Linux · `$XDG_STATE_HOME/constraint-relay`，未设置时为 `~/.local/state/constraint-relay`

可用 [`--home`](#cli) 指定本机私有目录。压缩时，Codex 钩子可能读取宿主指定的对话记录末尾最多 4 MiB，用于识别当前活动轮次。

- **输入前**请移除凭据和私人信息。Relay 会遮盖部分凭据字段、命令行参数、Cookie、网址里的登录信息和私钥，仍可能漏检。读取时应用的新规则可以隐藏旧文本，但不会改写已存原文。即使筛选时跳过了粘贴的 Relay 交接文本，它也可能仍保存在该轮输入里。
- **分享前**请核对摘录、备注和可选的项目资料。宿主可能把提示词、交接内容、追问补充和 MCP 结果发送给模型服务商。请妥善保管面板地址、命令行输出、剪贴板内容、配置、截图、导出文件和备份。[禁止引用](#withhold)不能撤回已经发出的副本。
- **删除单个本机会话前**，请结束该会话并停止对应的 MCP 服务，核实存储目录、项目、助手和 ID。运行以下命令，确认 `forgot_session` 为 `true`。该会话的原话、交接记录、反馈和进度笔记会被删除，共用的模板会扣除这些反馈。其他会话和项目偏好保留。若接入仍启用，后续输入可以重新被记录。

```sh
constraint-relay forget --agent codex --project . --session SESSION_ID
```

确实要清空**该存储目录内所有项目**的数据时，请先停用使用它的全部接入，停止 MCP 并关闭 Relay，再删除其中的 `ledger.sqlite3` 及其 SQLite 附属文件。逻辑删除无法保证安全擦除。宿主对话记录、[DSH 分支](#deepseek)、已上传的插件、服务商日志、导出和备份需另行处理。

<a name="remove"></a>
## 备份、升级与断开接入

升级前先关闭宿主、MCP 进程和 Relay，妥善备份当前宿主配置和 [Relay 数据](#privacy)。将新版便携包解压到新目录，或在新版 Relay 源码目录运行 `python -m pip install --upgrade .`。验证成功后再清理旧运行环境。

### 项目钩子与 Codex 原生插件

回到目标项目，重新运行[安装预览](#cli)。核对命令和 `required_options`，重新安装，再用选定的存储目录和预算运行 `doctor`。安装过程中若配置有变化，请重新核对。

启动器在启用钩子、查看项目或管理偏好时也会检查原有配置。若只有一组本机可用的旧设置，选**是**沿用项目原路径和预算，选**否**使用启动器设置，选**取消**则停止。若有冲突或原路径无法在本机使用，需另行确认是否改用启动器设置。上述操作中只有启用钩子会改写钩子配置。切换存储目录不会迁移历史。

更改已有配置时，Relay 会在同一目录创建以 `.constraint-relay-backup` 结尾的备份，不覆盖已有备份。这份首次备份可能含其他私密设置，也可能早于最近一次修改。恢复前请先核对差异。Relay 根据独立命令的调用格式、助手和事件识别生成的钩子，仅有 `--managed-hook` 标记并不足够。卸载会保留无关钩子组。请单独检查包装脚本或改写过的命令。

**改过旧版程序名？** 如 `doctor` 或安装提示可能存在改名的启动程序，请检查提示中的项目文件和事件。先关闭助手、备份文件，只移除确认属于 Relay 且已过期的命令，然后重新预览。卸载会保留未识别的启动程序。包装脚本和用户级钩子也请单独检查。

使用 Codex 原生插件时，请在新目录[重新打包](#native)并替换旧注册。重启宿主，审核钩子权限，[验证交接](#hosts)，重新复制仍指向旧运行环境的 [MCP 配置](#mcp)。

### 本地插件包

**以前选过其他存储目录？** 把原来的 `--home` 写在 `prepare` 前。例如 `constraint-relay --home "D:/RelayData" prepare --agent deepseek --project . --upgrade`，请换成原来的真实路径。豆包将 `--agent deepseek` 换为 `--agent doubao`。传入空目录会按默认预算新建插件包，不会找到或备份另一个目录下的旧包。

升级 DeepSeek 或豆包前，请先停用插件。在启动器中重新生成，核对路径和预算后确认**更新本地插件**。使用命令行时，在原项目和原存储目录下选对应的一行运行。

```sh
constraint-relay prepare --agent deepseek --project . --upgrade
constraint-relay prepare --agent doubao --project . --upgrade
```

- 普通 `prepare` 会拒绝替换不同的文件。`--upgrade` 可更新结构完整、能识别的原装生成包，包括未修改的 v0.7.0 包。默认沿用旧预算，显式传入 `--budget` 才会更改。请核对 `budget`、`changed` 和 `backup`。替换时，旧目录会以 `<原名>.backup-…` 的形式留在同级目录。首次生成或内容相同时不创建备份。
- 文件被改动、有额外或缺失的文件、存在链接都可能导致升级被拒绝。检查目录，备份并移走**生成的插件包目录本身**，保留数据库原位。妥善保管豆包 `project.json` 中的账号绑定信息和 `.dbx/` 元数据。回原项目运行不带 `--upgrade` 的 `prepare` 重新生成。若回滚失败，请保留报错指出的备份，核对新旧目录后再重试。
- 检查新文件，用新补丁重启 [DeepSeek](#deepseek)，或按[豆包接入步骤](#doubao)仅处理 `plugin/` 子目录。**WorkBuddy 桌面端**不支持 `--upgrade`。若技能目录内容不同，请先备份移走，再重新生成并导入新 ZIP。最后在宿主内确认启用状态。

### 断开接入

断开后保留[已保存的数据](#privacy)。MCP 连接需另行停止并移除。

**项目钩子** · 选择**断开连接**或**断开 Code CLI**。使用命令行时替换下方的[助手标识](#hosts)。卸载预览中的 `proposed.hooks` 为空，执行前请检查 `hook_counts.removed`。

```sh
constraint-relay uninstall --agent codex --project . --dry-run
constraint-relay uninstall --agent codex --project .
```

- **Codex 原生插件** · 运行 `codex plugin remove constraint-relay@relay-local`。若专用市场已无其他用途，运行 `codex plugin marketplace remove relay-local`。重启 Codex 并检查 `/hooks`。
- **DeepSeek** · 停止 DSH，停用插件，去掉 Relay 的 `--patch` 参数再重启。
- **豆包 PC** · 先在豆包内停用或移除已上传的插件，再清理私有启动器。
- **WorkBuddy 桌面端** · 在桌面端移除技能。Code CLI 钩子单独管理。

<a name="troubleshooting"></a>
## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 启动器打不开或找不到命令 | 启动器需要带 Tk 的 Python 3.10+。激活[安装环境](#cli)，尝试 `python -m constraint_relay --help`。 |
| `doctor` 显示 `absent` 或 `different` | 核对项目目录、可执行文件、存储路径、版本和字节预算。检查[钩子预览](#cli)或生成的插件文件。 |
| 拒绝写入配置 | 先备份，再检查 JSON 语法、`hooks` 对象和事件数组。将混在同组的命令拆开。配置及其备份均不能是符号链接。 |
| `prepare` 拒绝升级 | 检查额外文件和改动。用 `dbx` 上传个人插件可能更改 `project.json`。请按步骤[备份并重新生成](#remove)。 |
| 看不到会话 | 核对权限、工作目录、助手和存储路径。在主会话发送一条简短的新提示词。提示词超过 1 MiB 或钩子输入超过 2 MiB 时可能跳过记录。 |
| 有会话却没有交接记录 | 恢复同一会话，发送一条新提示词并检查钩子报错。[豆包 PC](#doubao) 和 [WorkBuddy 桌面端](#workbuddy) 需手动交接。 |
| 不能反馈或保存 | 打开[管理交接偏好](#preferences)，选择自适应模式并返回当前预览。部分轮次不支持反馈。页面显示有变更时，先点**刷新会话**，检查[逐条反馈](#memory)再重试。 |
| MCP 拒绝访问会话 | 检查会话是否被删除、清空，或最后一次记录是否来自旧钩子。确认目标会话后[重新连接](#mcp)。 |
