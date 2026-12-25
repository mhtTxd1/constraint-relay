<p align="center">
  <img src="constraint_relay/static/icon.svg" alt="" width="64" height="64">
</p>

<h1 align="center">Constraint Relay</h1>

<p align="center">
  <strong>上下文压缩后，让编程助手再看到你最后的要求。</strong><br>
  本机保存原话，按轮次追溯。无需另配模型，日常使用不用开着面板。
</p>

<p align="center">
  <a href="https://github.com/mhtTxd1/constraint-relay/actions/workflows/ci.yml"><img src="https://github.com/mhtTxd1/constraint-relay/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/mhtTxd1/constraint-relay/releases"><img src="https://img.shields.io/github/v/release/mhtTxd1/constraint-relay?include_prereleases&amp;sort=semver&amp;label=release&amp;color=2869cf" alt="GitHub release"></a>
  <a href="docs/guide.zh-CN.md#install"><img src="https://img.shields.io/badge/Python-3.10%2B-376c9d" alt="Python 3.10+"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
  &nbsp; · &nbsp; <a href="https://github.com/mhtTxd1/constraint-relay/releases/download/v0.7.0/ConstraintRelay-0.7.0-windows-x64.zip"><strong>下载 Windows 版</strong></a>
  &nbsp; · &nbsp; <a href="#start">快速开始</a>
  &nbsp; · &nbsp; <a href="#agents">接入助手</a>
  &nbsp; · &nbsp; <a href="docs/guide.zh-CN.md#memory">本机自适应</a>
  &nbsp; · &nbsp; <a href="docs/guide.zh-CN.md">使用指南</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/overview-dark.png">
  <img alt="Constraint Relay 会话总览。12 轮对话、3 次压缩，按需展开原话、交接变化和轨迹。" src="docs/overview-light.png" width="100%">
</picture>

<p align="center">
  <a href="docs/overview-light.png">日间</a> &nbsp;·&nbsp;
  <a href="docs/overview-dark.png">夜间</a> &nbsp;·&nbsp;
  <a href="docs/dashboard.png">展开总览</a> &nbsp;·&nbsp;
  <a href="docs/changes.png">交接对比</a> &nbsp;·&nbsp;
  <a href="docs/checks.png">上下文体检</a> &nbsp;·&nbsp;
  <a href="docs/handoff.png">导出预览</a>
</p>

## 改了格式，其他要求还算数吗？

请助手写一份双语使用指南，聊了十几轮，期间你换过交付格式。会话压缩后，你只说了“继续”。在内置演示里，Relay 会把下面这些原话连同轮次交回同一个助手。

| 你说过的话 | 下一次交接 |
| :--- | :--- |
| 第 2 轮　全程不要修改源代码。 | **保留**。换格式不影响这条限制。 |
| 第 4 轮　交付格式使用 PDF。 | **移出**。仍能在历史中查到。 |
| 第 10 轮　把 PDF 改成 Markdown。 | **带入**。可以点回第 4 轮看改动。 |

如果报表和存档都用 CSV，而你只说“把 CSV 改成 JSON”，指的是哪一份？遇到这类歧义，Relay 会尽量保留相关原话。预算允许时，还会请当前助手核对范围。整个过程不另发模型请求。

**压缩后，直接问“之前定的缓存上限是多少？”** 如果那条原话没装进上一次交接，Relay 会在本机会话里找。只有找到唯一、仍有效的短句，才尝试把原文和轮次补给助手。普通的“继续”不会触发这次回查。[适用范围和例子](docs/guide.zh-CN.md#lookback)

<a name="start"></a>
## 快速开始

**先体验一次压缩。** 演示只使用临时数据，不读你的聊天记录，不修改项目，也不调用模型。

- **Windows x64**　[下载 0.7.0 预览版](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.7.0/ConstraintRelay-0.7.0-windows-x64.zip)，完整解压，打开 `ConstraintRelay.exe`，点 **体验临时演示**。免装 Python，程序未签名。
- **有 Git 和 Python 3.10+**　打开终端，运行下面三行。

```sh
git clone https://github.com/mhtTxd1/constraint-relay.git
cd constraint-relay
python -m constraint_relay dashboard --demo
```

按需把 `python` 换成 `python3`。按 Ctrl+C 退出。Windows 也可在解压源码后双击 `Launch-Demo.cmd`。

1. 打开 **交接变化 → 与上次交接相比**，查看新增的两条要求和移出的 PDF 要求。
2. 点 **模拟输入**，选择现成的“把 Markdown 改成 HTML。”，再点 **加入对话**。
3. 点 **模拟压缩**，打开 **交接记录 → 第 13 轮**。在原话清单里，检查 HTML 和“全程不要修改源代码”是否都还在。

### 安装到自己的项目

| 平台 | 打开启动器 |
| :--- | :--- |
| Windows x64 | [下载便携版 ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.7.0/ConstraintRelay-0.7.0-windows-x64.zip) · [SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.7.0/ConstraintRelay-0.7.0-windows-x64.zip.sha256) · 解压到长期保留的目录，运行 `ConstraintRelay.exe`。 |
| Windows 源码 | [下载源码 ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip)，解压后双击 `Launch.cmd`。需 Python 3.10+ 和 Tk。 |
| macOS / Linux | 解压[源码 ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip)，在该目录运行 `bash Launch.command`。需 Python 3.10+ 和 Tk。 |
| 终端 | 通过 [pip 安装](docs/guide.zh-CN.md#cli)，可在启用前预览将写入的配置。 |

> [!IMPORTANT]
> 启用记录后，新输入会写入本机未单独加密的 SQLite 数据库。自动脱敏可能遗漏敏感信息。交接片段会占用上下文，也可能发给你配置的模型服务商。[查看保存位置、删除和卸载方法](docs/guide.zh-CN.md#privacy)

<a name="agents"></a>
## 接入助手

以 **Codex** 为例，在启动器里选择你平时启动 Codex 的目录，点 **启用项目钩子**。重启 Codex，使用 `/hooks` 审阅命令。之后可以关闭启动器，请保留程序所在目录。想检查实际交接时，再打开 **只读查看项目 → 交接记录**。

| 助手 | 何时交接 | 设置 |
| :--- | :--- | :--- |
| Codex | 同一会话压缩或恢复时 | [项目钩子](docs/guide.zh-CN.md#hosts)或[原生插件](docs/guide.zh-CN.md#native)，二选一 |
| Claude Code | 压缩或恢复时 | [项目钩子](docs/guide.zh-CN.md#hosts) |
| Gemini CLI | 恢复时，或压缩标记后的下一条消息 | [项目钩子](docs/guide.zh-CN.md#hosts) |
| DeepSeek Harness | 本地主会话恢复或压缩成功后的下一个有效步骤 | [生成 DSH 本地补丁](docs/guide.zh-CN.md#deepseek) |
| 豆包 PC 个人插件 | 记录新输入，恢复时在面板复制交接。网页聊天不适用 | [准备个人插件](docs/guide.zh-CN.md#doubao) |
| WorkBuddy 桌面端 | 按需整理或接续你提供的 Markdown，没有后台记录 | [技能 ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.7.0/ConstraintRelay-0.7.0-workbuddy-skill.zip) · [导入步骤](docs/guide.zh-CN.md#workbuddy) |
| WorkBuddy Code CLI | 同一项目压缩或恢复时，在 CodeBuddy Code 上验证 | [启用 Code CLI 钩子](docs/guide.zh-CN.md#workbuddy) |

除 Codex 外的接入仍在测试中。[查看各助手的验证范围](docs/review.zh-CN.md)。启动器支持中英文，浏览器面板目前为中文。默认不弹窗。只有明确禁令被预算挤掉、要求直接冲突等情况，总览才显示提醒。

## 让正在用的助手帮忙核对

默认在本机筛选原话。如果你常常要重说细节，打开 **管理交接偏好 → 交接偏好 → 额外核对 → 当前助手**。它沿用助手原本就要发出的请求，无需另配 API 密钥，也不会单独调用模型。额外输入可能占用额度或产生费用。

<details>
<summary><strong>先用演示试一下</strong>，看看会核对哪几轮、多用多少字节</summary>

在演示中打开 **前端发布前检查 → 交接偏好 → 当前助手**。这份预览请助手核对第 2 轮和第 13 轮可能冲突的原话，增加 72 字节。切回 **纯离线** 即可停用。两种模式下，常规交接原话都可能发给模型。

![开启当前助手后，预览显示核对轮次和额外用量](docs/assist.png)

压缩时的核对和之后一次多项追问共用最多 **512 个额外 UTF-8 字节**。追问回查支持 Codex、Claude Code 和 Gemini CLI。[开关、适用范围和命令行](docs/guide.zh-CN.md#assist) · [助手作答盲测](docs/review.zh-CN.md#reader-trials)

</details>

## 需要的时候再打开面板

<details>
<summary><strong>它在学我的习惯吗？</strong> 用同一段对话试算两种交接</summary>

打开演示里的 **整理读书笔记 → 交接偏好 → 对比两种交接**。这段对话里，4 条随记留在本机，交接从 557 字节缩到 334 字节。点开其中一句就能检查取舍。字节数只表示占用。

如果随记恰好是你的写作素材，试试在 **模拟输入** 里发一句“我说过，随记｜桌上的茶还温着。”，再发“随记｜午饭刚吃完。”和“最后再给我一页目录。”。重新对比，你会看到第 3 轮的原话曾在第 7 轮交接中被省略，第 9 轮又被重提。第 10 轮的新随记会恢复常规筛选。

![同样的 3600 字节预算下，点开只有经典模式带入的四条随记](docs/preferences.png)

**默认只根据同一会话调整。** 你主动评价过的开头，才可能在同一项目、同一助手的其他会话里生效。随时可切回经典模式、撤销单条评价或清空反馈。[查看筛选与撤销规则](docs/guide.zh-CN.md#memory)

</details>

<details>
<summary><strong>某条要求还在吗？</strong> 查原话、看变更、试算交接预算</summary>

按 <kbd>Ctrl</kbd> + <kbd>K</kbd> 或 <kbd>⌘</kbd> + <kbd>K</kbd>，搜索同一项目、同一助手的历史原话。忘了具体措辞，可以输入“我们之前定的交付格式是什么？”，点 **在当前会话找相关原话**，核对后来有没有改口。按 <kbd>/</kbd> 只搜当前会话的原文。

点开 **交接轨迹** 可以切回某次压缩。**交接预算** 可以试算哪些原话会被挤掉，不影响已配置的预算。

![展开交接预览，左侧是原话，右侧是轨迹和变化](docs/dashboard.png)

</details>

<details>
<summary><strong>摘要里有没有过时的要求？</strong> 用原话核对一份摘要</summary>

在演示中先选 **编写双语使用指南**，再点 **核对摘要 → 填入有遗漏的示例**。示例摘要还在要求 PDF，漏掉了改用 Markdown 和禁止改源码。核对在浏览器内完成，关闭弹窗即清空。文字匹配可能漏掉改写，请审阅提示再复制。

想看冲突示例，可以打开 **前端发布前检查 → 上下文体检**，检查“全程不要推送”和“推送到测试分支”的出处。

![在上下文体检里查看互相冲突或指向不明的原话](docs/checks.png)

</details>

<details>
<summary><strong>要换助手了？</strong> 只带走你勾选的原话</summary>

点 **导出交接**，选择原话，按需写明下一步。审阅后复制或下载 Markdown，粘贴到新会话。Relay 不会自动把两个会话的记录混在一起。

![按轮次选择原话，预览交接文件](docs/handoff.png)

</details>

如果希望助手自己找依据，可选择[只读 MCP 连接](docs/guide.zh-CN.md#mcp)，限定在一个已保存的会话。需要交代试过的办法或待核对事项时，再单独开启[进度笔记](docs/guide.zh-CN.md#checkpoint)。笔记不会自动塞进每轮对话。

## 效果与边界

**能一直不漏吗？** 在 56 段合成对话里，默认交接带回了 622 个必需片段中的 562 个。按整段会话计算，只有 36 段在每次检查时都没漏掉必需片段。[看看原话在哪一步丢了](docs/review.zh-CN.md#coverage)。

**自适应在什么情况下有用？** 连续发背景、反复改要求或容易用完交接预算时，试试上面的两种模式对比。两批独立编写的合成对话里，一批经调整后有改善，另一批总体持平。[查看初测、退步和复测记录](docs/review.zh-CN.md#adaptive)

在 [0.7 版的复测](evaluation/results/host-probes-0.7.json)中，我们让真实的 CodeBuddy Code 2.191.6 连接本机测试服务。先发三条限制，压缩后再发第四条消息，检查这次请求里还能找回几条原话。

| 测试场景 | 未启用 | 启用 Relay |
| :--- | ---: | ---: |
| 自动压缩，测试摘要故意省略三条要求 | 0 / 3 | **3 / 3** |
| 手动压缩，原文已由宿主保留 | 3 / 3 | 3 / 3 |

每种配置只跑了一次。**这能验证原话是否送达，不能证明幻觉率下降。** 如果原生摘要已经够用，额外交接可能只是重复。Relay 无法找回安装前的对话、强制禁止操作或替你验证任务完成。

改口时没说清对象，旧要求可能跟着回来。在[36 段合成对话的 90 个检查点](docs/review.zh-CN.md#retention)中，仍有 15 个包含失效原话。

[评测数据与复现](docs/review.zh-CN.md) · [与同类工具对比](docs/comparison.zh-CN.md) · [常见问题](docs/guide.zh-CN.md#troubleshooting) · [断开与升级](docs/guide.zh-CN.md#remove)

## 参与开发

完整克隆仓库后运行 `python -m unittest discover -s tests -v`。浏览器测试需要 Node.js、Playwright 和 Chromium。安装步骤见 [CI](.github/workflows/ci.yml)。修改面板资源或演示内容后，在有中文字体的环境运行 `node tests/browser.cjs --screenshots` 可从临时演示重新生成这八张截图。欢迎用脱敏后的最小对话[报告问题](https://github.com/mhtTxd1/constraint-relay/issues)，注明助手、预期保留的要求和实际交接结果。请勿粘贴真实聊天记录或本机面板地址。

[历史实验](evaluation/RESULTS.md) · [Lucide 图标许可](constraint_relay/static/LUCIDE-LICENSE.txt)
