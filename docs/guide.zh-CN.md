# Constraint Relay 0.5.0 · 安装与排错

[项目首页](../README.zh-CN.md) · [English](guide.md)

[安装](#install) · [宿主配置](#hosts) · [Codex 原生插件](#native) · [命令行](#settings) · [隐私](#privacy) · [卸载](#remove) · [排错](#troubleshooting)

<a name="install"></a>
## 安装项目钩子

想先体验效果，可以打开演示，示例数据用完即弃。启用钩子前请了解[保存哪些数据](#privacy)。如果选用 [Codex 原生插件](#native)，请跳过项目钩子安装。

- **Windows 便携版** — 将发布包 ZIP 完整解压到长期保留的目录，运行其中的 `ConstraintRelay.exe`。安装后钩子仍要调用它，请保留整个目录，勿单独移出 EXE。
- **源码版** — 解压[源码 ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip) 或克隆仓库。启动器需要 Python 3.10+ 和标准库中的 `tkinter`。在仓库根目录，Windows 双击 `Launch.cmd`，macOS/Linux 运行 `bash Launch.command`。各平台也可运行 `python -m constraint_relay setup`，按需将 `python` 换成 `python3`。

1. 在启动器中选择**平时启动智能体的项目目录**和对应的智能体，点击**启用项目钩子**，再点击**自检**。
2. 使用演示或查看项目记录时，请保持启动器打开。关闭启动器会停止这些本地服务，已安装的钩子仍可独立运行。
3. 在该目录重新打开智能体，检查钩子命令，仅在信任项目和可执行文件时批准。然后[验证宿主是否调用钩子](#hosts)。

### 哪些改动会交给助手判断

“交付格式使用 PDF。”接“算了，还是用 Markdown 吧。”这类目标唯一、表述独立的变化可以在本机匹配。旧话仍可查。包含多个任务的原话会保留，例如“先写文档，输出成 PDF 就行。”中的写作任务不能随 PDF 一起撤销。

对于部分口语格式变更和最近八轮的技术选型调整，Relay 把相关轮次放在一起。变更对象不明时，交接会在剩余预算中加入最多三组核对提示。每组最多引用四轮早先的要求，必须都在交接中。预算紧张时优先保留原话。没有提示也可能存在歧义。

这使用编程助手原本的模型和会话，片段仍占用上下文。没有额外的 API 配置或自动写回。查看器里的“助手核对范围”表示预览会带上核对提示，无法证明助手已经正确理解。若助手误解，直接说明目标和范围。

启动器快捷键为 Ctrl+D 体验演示、Ctrl+O 选择目录、Ctrl+L 切换语言。面板内 Ctrl+K 或 ⌘K 搜索项目，用上下键和回车定位原话。

### 命令行安装

使用源码时，在准备长期使用的 Python 环境中进入 Relay 仓库，执行一次以下命令。运行时无需第三方包。

```sh
python -m pip install .
constraint-relay --help
```

**现在切换到目标项目根目录。** 后续示例均在此执行。按需将 `codex` 替换为 `claude` 或 `gemini`。先检查预览中的 JSON，再写入配置。

```sh
constraint-relay install --agent codex --project . --dry-run
constraint-relay install --agent codex --project .
constraint-relay doctor --agent codex --project .
```

确认结果中有 `isolated_self_test: pass` 和 `project_hooks: match`。这两项分别验证临时样例和本地配置。宿主授权状态仍为 `unknown`。

<a name="hosts"></a>
## 宿主行为与验证

| 智能体与官方钩子文档 | 项目配置文件 | 触发时机 |
| --- | --- | --- |
| [Codex](https://learn.chatgpt.com/docs/hooks) | `.codex/hooks.json` | 在 `UserPromptSubmit` 记录提示词。压缩或恢复会话触发 `SessionStart` 时返回选中的片段。在 `/hooks` 检查授权。 |
| [Claude Code](https://code.claude.com/docs/en/hooks)（实验性） | `.claude/settings.local.json` | 使用 `UserPromptSubmit` 和压缩或恢复时的 `SessionStart`。检查项目是否受信任、钩子是否获准执行。 |
| [Gemini CLI](https://geminicli.com/docs/hooks/reference/)（实验性） | `.gemini/settings.json` | 在 `BeforeAgent` 记录提示词。`PreCompress` 只做标记，等到**下一条提示词**触发 `BeforeAgent` 才交接一次。来源为 `resume` 的 `SessionStart` 可立即恢复。 |

**验证实际会话。** 授权后先发送“禁止部署。导出为 CSV。”，再发送“把 CSV 改成 XML。”。压缩或恢复同一会话。如果用 Gemini 压缩，之后再发一句“继续”。打开[查看器](#settings)，在交接记录中检查 XML 和禁止部署的要求。记录能说明 Relay 准备了哪些内容，模型仍有可能忽略它们。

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

<a name="settings"></a>
## 查看器与命令行设置

以下命令任选一条运行。演示使用临时样例，项目查看器只读访问真实记录。使用 `--no-open` 时，请自行打开终端打印的本机地址。不要分享该地址。按 Ctrl+C 停止服务。

```sh
constraint-relay dashboard --demo
constraint-relay dashboard --agent codex --project . --no-open
```

**将 `--home` 放在子命令之前**，它优先于 `CONSTRAINT_RELAY_HOME`。安装、检查、查看和删除时请使用同一个绝对存储路径。在 PowerShell 或 Bash 中可以这样预览自定义配置。

```sh
constraint-relay --home "$HOME/relay-data" install --agent codex --project . --budget 4096 --dry-run
```

去掉 `--dry-run` 即可应用。钩子会保存解析后的路径和交接字节预算（默认 3,600，范围 900–32,768）。修改任一项后需重新安装，并在运行 `doctor` 时传入相同预算。宿主仍可能截断输出。

将 `SESSION_ID` 换成已保存会话的实际 ID，依次可查询状态、读取原始轮次或在本地预览交接内容。

```sh
constraint-relay status --agent codex --project . --session SESSION_ID
constraint-relay recall --agent codex --project . --session SESSION_ID --turn 1
constraint-relay pack --agent codex --project . --session SESSION_ID
```

可在 **面板设置** 中复制会话 ID，在 **交接记录** 查看历史。Gemini 的压缩标记有时会比新消息更晚到达，交接也会顺延。如果 Gemini 对已有会话发出清空事件，旧记录仍能用归档 ID 查询。

<a name="privacy"></a>
## 存储与删除

为了判断当前活动轮次，Codex 压缩时插件可能读取宿主指定的对话记录末尾最多 4 MiB。删除会话是逻辑删除，不能保证安全擦除。导出的 Markdown 也需要妥善保管。

Relay 将新提示词保存到**未加密**的 `ledger.sqlite3`，按工作目录、智能体和会话区分。基于规则的脱敏可能遗漏敏感信息。选中的片段会进入智能体上下文，可能发送给配置的模型服务商。命令行输出、截图和备份也需妥善保管。

- Windows · `%LOCALAPPDATA%\ConstraintRelay`
- macOS / Linux · `$XDG_STATE_HOME/constraint-relay`，未设置时为 `~/.local/state/constraint-relay`

先结束会话，再删除对应的本地记录。确认返回 `forgot_session: true`。

```sh
constraint-relay forget --agent codex --project . --session SESSION_ID
```

如要清空某个存储目录中的全部记录，请先断开使用该目录的所有钩子，关闭 Relay，再删除该目录中的 `ledger.sqlite3` 及其 SQLite 附属文件。这会影响共用该数据库的所有项目。宿主会话、服务商日志和备份副本需另行处理。

<a name="remove"></a>
## 备份、升级与卸载

修改已有配置时，Relay 会在同一目录保存以 `.constraint-relay-backup` 结尾的备份，已有备份不会被覆盖。恢复前先比较差异，以免丢失后续修改。请勿将备份和本机专用命令提交到共享仓库。

**项目钩子** — 选中项目和智能体后点击**断开连接**，也可执行以下命令。

```sh
constraint-relay uninstall --agent codex --project . --dry-run
constraint-relay uninstall --agent codex --project .
```

**Codex 原生插件** — 运行 `codex plugin remove constraint-relay@relay-local`。如专用市场已无其他用途，再运行 `codex plugin marketplace remove relay-local`。重启 Codex 并检查 `/hooks`。

**升级** — 关闭宿主和 Relay，备份当前配置与数据，再解压新版便携包，或在新版源码目录执行 `python -m pip install --upgrade .`。为每个项目和智能体重新启用项目钩子。原生插件用户请先卸载旧插件并移除旧市场，再用新目录重新打包安装。重新授权并验证成功后再清理旧运行环境。卸载钩子会保留[已保存的提示词](#privacy)。

<a name="troubleshooting"></a>
## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 启动器打不开或缺少 Tk | 使用带 Tk 的 Python 3.10+，或改用命令行安装。找不到命令时，激活安装环境并尝试 `python -m constraint_relay --help`。 |
| `doctor` 显示 `different` | 对照安装预览和当前配置，尤其在移动文件后检查可执行文件、存储路径和字节预算。 |
| 看不到会话 | 核对宿主授权、工作目录、智能体和存储路径。在主会话发送新提示词。安装前的历史消息不会导入。 |
| 有会话却没有交接记录 | 恢复同一 ID 的会话。Gemini 压缩后需再发送一条提示词。如果智能体继续运行却未补充上下文，请查看宿主钩子错误。 |
| 拒绝写入配置 | 先备份，再检查 JSON 语法、`hooks` 对象和事件数组。将其他命令与 Relay 管理的钩子组分开。配置文件不能是符号链接。 |
