# Constraint Relay 0.6.0 · 安装与排错

[项目首页](../README.zh-CN.md) · [English](guide.md)

[安装](#install) · [选择助手](#hosts) · [Codex 原生插件](#native) · [DeepSeek Harness](#deepseek) · [豆包 PC](#doubao) · [WorkBuddy](#workbuddy)

[查看器与命令行](#settings) · [隐私](#privacy) · [卸载](#remove) · [排错](#troubleshooting)

<a name="install"></a>
## 安装与启动

点击**体验临时演示**即可查看示例会话，不会改动项目。记录真实提示词前，请先了解[保存哪些数据](#privacy)。

- **Windows x64** · [下载 0.6.0 预览版](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/ConstraintRelay-0.6.0-windows-x64.zip)（[SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/ConstraintRelay-0.6.0-windows-x64.zip.sha256)）。程序未签名。完整解压到长期保留的目录，运行其中的 `ConstraintRelay.exe`。安装后钩子仍要调用它，请保留整个目录，勿单独移出 EXE。
- **源码版** — 解压[源码 ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip) 或克隆仓库。启动器需要 Python 3.10+ 和标准库中的 `tkinter`。在仓库根目录，Windows 双击 `Launch.cmd`，macOS/Linux 运行 `bash Launch.command`。各平台也可运行 `python -m constraint_relay setup`，按需将 `python` 换成 `python3`。

点击**选择文件夹…**，选中平时启动助手的项目目录，再按[对应助手的步骤](#hosts)操作。使用启动器打开的演示或查看器时，请保持启动器运行。已安装的钩子可独立运行。

Ctrl+O 选择目录，Ctrl+D 打开演示，Ctrl+L 切换语言。macOS 也可用 ⌘ 代替 Ctrl。用方向键切换助手，按 Tab 移到操作按钮。

<a name="cli"></a>
### 命令行安装

已有 Python 3.10+，可以[下载 wheel](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/constraint_relay-0.6.0-py3-none-any.whl)，在下载目录运行 `python -m pip install ./constraint_relay-0.6.0-py3-none-any.whl`。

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

[下载桌面技能 ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/ConstraintRelay-0.6.0-workbuddy-skill.zip)（[SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.6.0/ConstraintRelay-0.6.0-workbuddy-skill.zip.sha256)）。也可点击**生成桌面技能** → **打开文件夹**，或运行 `constraint-relay prepare --agent workbuddy --project .`。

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

查看器界面为中文。可在**面板设置**中复制会话 ID。按 Ctrl+K 或 ⌘K 搜索，再用方向键和回车定位原话。Gemini CLI 的压缩标记若延迟到达，交接也会顺延。清空事件会将旧记录归档到单独的 ID。

### 哪些改动会交给助手判断

“交付格式使用 PDF。”接“算了，还是用 Markdown 吧。”这类表述独立的变化可以在本机匹配。旧话仍可查。若原话还包含其他任务，Relay 会尽量保留。

**助手核对范围**标出需要当前模型比对的内容。Relay 会关联部分口语格式变更和最近八轮的技术选型调整。剩余预算最多可容纳三组核对提示，每组最多引用四轮早先的要求，所引轮次必须都在交接中。原话优先。Relay 不会另行调用模型或保存推断结果。若变更对象不明确，请直接说明。

如果用户明确撤销了一项要求，但较早的原话还包含其他任务，Relay 也会在最近选中的 48 轮里查找相同措辞。只在交接有余量时提示助手核对一组原话。这个提示不会挤掉已选内容，也不能解除限制或授予权限。相同措辞可能指向不同任务，旧要求和修订仍可能同时出现。

<a name="privacy"></a>
## 存储与删除

为了判断当前活动轮次，Codex 压缩时插件可能读取宿主指定的对话记录末尾最多 4 MiB。删除会话是逻辑删除，不能保证安全擦除。导出的 Markdown 也需要妥善保管。

启用记录后，Relay 将新提示词保存到**未加密**的 `ledger.sqlite3`，按工作目录、助手和会话区分。脱敏可能遗漏敏感信息。自动交接和手动分享的片段都可能发送给模型服务商。命令行输出、截图和备份也需妥善保管。

- Windows · `%LOCALAPPDATA%\ConstraintRelay`
- macOS / Linux · `$XDG_STATE_HOME/constraint-relay`，未设置时为 `~/.local/state/constraint-relay`

先结束会话，再删除对应的本地记录。确认返回 `forgot_session: true`。

```sh
constraint-relay forget --agent codex --project . --session SESSION_ID
```

如要清空某个存储目录中的全部记录，请先停用使用该目录的所有钩子和插件，关闭 Relay，再删除该目录中的 `ledger.sqlite3` 及其 SQLite 附属文件。这会影响共用该数据库的所有项目。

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

**升级** — 关闭宿主和 Relay，备份配置与数据，再解压新版便携包，或在新版源码目录执行 `python -m pip install --upgrade .`。重新应用钩子，或重新生成并加载相应的包。Codex 原生插件请使用新目录重新打包。验证成功后再清理旧运行环境。断开连接会保留[已保存的提示词](#privacy)。

<a name="troubleshooting"></a>
## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 启动器打不开或缺少 Tk | 使用带 Tk 的 Python 3.10+，或改用命令行安装。找不到命令时，激活安装环境并尝试 `python -m constraint_relay --help`。 |
| `doctor` 显示 `absent` 或 `different` | 预期文件或钩子缺失或不匹配。核对项目、可执行文件、存储路径、版本和字节预算。项目钩子请对照安装预览和当前配置。DeepSeek 和豆包请检查生成的文件。 |
| `prepare` 拒绝覆盖本地文件 | 检查改动并备份整个目录，再将其移到别处。用 `dbx` 上传个人插件可能更新 `project.json`，请保留账号绑定信息和 `.dbx/` 元数据。 |
| 看不到会话 | 核对宿主授权、工作目录、智能体和存储路径。在主会话发送新提示词。安装前的历史消息不会导入。 |
| 有会话却没有交接记录 | 自动交接请恢复同一会话，发送一条新提示词并检查宿主报错。[豆包 PC](#doubao) 和 [WorkBuddy 桌面端](#workbuddy) 需手动交接。 |
| 拒绝写入配置 | 先备份，再检查 JSON 语法、`hooks` 对象和事件数组。将其他命令与 Relay 管理的钩子组分开。配置文件不能是符号链接。 |
