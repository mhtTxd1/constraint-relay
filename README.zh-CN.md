# Constraint Relay

[English](README.md) · **简体中文** · [配置与排错](docs/guide.zh-CN.md) · [效果评测](docs/review.zh-CN.md) · [和同类怎么选](docs/comparison.zh-CN.md) · [所有版本](https://github.com/mhtTxd1/constraint-relay/releases)

[![CI](https://github.com/mhtTxd1/constraint-relay/actions/workflows/ci.yml/badge.svg)](https://github.com/mhtTxd1/constraint-relay/actions/workflows/ci.yml) · **0.5.1 测试版** · Codex · Claude Code · Gemini CLI

**长任务中途改过几次需求，压缩后也能查到你最后怎么说的。** 平时照常对话。Constraint Relay 在本机保存你新发的消息，在同一会话压缩或恢复时，把筛选后的原话和来源轮次交回编程助手。无需额外模型、账号或常驻服务。

> 你说“交付格式使用 PDF。”，后来又说“算了，还是用 Markdown 吧。”。交接时保留后一句，并标明原来的“交付格式”出自哪一轮。旧版要求仍可搜索。
>
> 如果报表和存档都用 CSV，你只说“把 CSV 改成 JSON”，插件会争取把两个目标一起带回。预算允许时，交接中会请**当前助手**判断变更范围。插件不会偷偷发起第二次模型请求，也不会因为猜测而删掉其中一项。

## 下载安装

| 平台 | 打开方式 |
| --- | --- |
| **Windows x64 便携版** | [下载便携 ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.5.1/ConstraintRelay-0.5.1-windows-x64.zip)。完整解压，双击 **ConstraintRelay.exe**。不用安装 Python。[SHA-256 校验文件](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.5.1/ConstraintRelay-0.5.1-windows-x64.zip.sha256) |
| **Windows 源码版** | [下载源码 ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip)，解压后双击 **Launch.cmd**。需 Python 3.10+ 和 Tk。 |
| **macOS 和 Linux** | 下载并解压[源码 ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip)，在解压目录运行 `bash Launch.command`。需 Python 3.10+ 和 Tk。 |
| **命令行或 Codex 原生插件** | 选择 [pip 安装](docs/guide.zh-CN.md#install) 或 [生成绑定项目的 Codex 插件](docs/guide.zh-CN.md#native)。同一助手只接入一次。 |

Windows 便携版未签名。钩子会调用解压目录里的程序，请保留整个目录。启动器可切换中英文，浏览器面板目前为中文。

1. **先体验**。点击 **体验临时演示**。不用选择真实项目，不会调用模型或修改项目配置。
2. **一键配置**。选择平常启动助手的项目文件夹和对应的助手，点击 **启用项目钩子**。启动器会合并配置并自动自检。已启用 Codex 原生插件时请跳过这一步。
3. **验证接入**。在同一目录重启助手，按宿主提示审阅命令。Codex 中使用 `/hooks`。发一条无敏感信息的限制，压缩或恢复同一会话，再发一句“继续”。在启动器中点击 **只读查看项目**，检查该会话的 **交接记录**。

**启用前请先看[隐私和删除说明](docs/guide.zh-CN.md#privacy)。** 消息会写入本机未单独加密的 SQLite 数据库，自动脱敏可能遗漏。交接片段会发给你配置的模型，占用上下文。查看面板时需保持启动器打开，日常使用可关闭启动器，已安装的钩子仍会工作。

![真实演示中的三次压缩、原话来源和交接预览](docs/dashboard.png)

## 可以用它做什么

- **判断临时改口。** 选择演示会话 **报告交付格式**，打开 **助手核对范围** 查看对应原话。点击代码图标可以看到交接内容。明确的格式改动由本地规则处理。部分模糊改动只添加轮次提示，最终判断取决于助手。

- **检查压缩前后变了什么。** 悬停在一条原话上，轨迹图会高亮它经过的交接。点击 **与上次交接相比**。第一个示例新增两条，撤下一条旧的 CSV 要求。点击 **模拟输入**，选“把 Markdown 改成 HTML。”，再点 **加入对话**。用代码图标查看实际交接原文，点击 **模拟压缩** 生成新记录。
- **核对外部摘要。** 在第一个示例中点 **核对摘要 → 填入有遗漏的示例**。摘要误用了旧的 PDF 要求，遗漏了“不要修改源代码”和改用 Markdown 的原话。插件会给出一段可编辑的核对提示，确认后再复制。粘贴的内容只在浏览器处理，关闭弹窗即清空。按文字核对可能漏掉改写。
- **避免重新开始已完成的任务。** 对于能唯一对应的“编写安装说明。”和“安装说明已经写好了，不用再做。”，插件会撤下原任务，保留用户确认完成的原话，不会声称自行复测过。
- **找出需要确认的要求。** 进入 **前端发布前检查 → 上下文体检**。示例里的推送要求相互冲突，CSV 变更可能指向两个目标，登录排查还在暂停。逐条点开看原话。体检只提示风险，不会自行授权。
- **查漏。** 在同一示例点 **交接预算**，试算 900 字节，检查哪些原话没有带入。试算不改已安装的钩子预算。
- **查原话。** 按 `/` 搜当前会话，按 `Ctrl K` 或 `⌘ K` 跨会话查同一项目、同一助手的原话。用上下键选择结果，按回车跳到原话。搜索会包含已失效的历史要求。
- **换助手继续做。** 点击 **导出交接**，勾选需要的来源，按需补充下一步，复制或下载 Markdown。分享前先审阅。插件不会在不同会话或助手间自动传递记录。

[查看交接差异](docs/changes.png) · [上下文体检](docs/checks.png) · [手动交接预览](docs/handoff.png)

## 支持范围

| 助手 | 何时交接 | 验证进度 |
| --- | --- | --- |
| Codex | 压缩或恢复时的 `SessionStart` | Windows 隔离环境，真实 Codex CLI 安装原生插件，本地服务固定回复 |
| Claude Code | 压缩或恢复时的 `SessionStart` | 实验性，已测试模拟钩子事件 |
| Gemini CLI | 恢复会话，或 `PreCompress` 标记后的第一次 `BeforeAgent` | 实验性，已测试模拟事件。异步调度可能导致交接延迟 |

[宿主配置、授权和排错](docs/guide.zh-CN.md#hosts) · [断开连接和升级](docs/guide.zh-CN.md#remove)

**默认安静运行。** 压缩后不弹窗。仅当面板默认预算漏掉明确禁令，或遇到“全程不要推送”和“推送到测试分支”这样的直接冲突时，总览会显示一处轻提示。无需在每次压缩后打开面板。[了解和同类工具怎么选](docs/comparison.zh-CN.md)。

## 到底有没有效果

在作者编写的 24 组原话筛选案例上，0.2 版通过 14 组，0.3 版通过 23 组，0.4 和 0.5 版均通过 24 组。另一次 104 轮合成回放中，预算限制为 900 字节，0.5 版保住了两项 CSV 原始要求，0.4.3 只保住一项。新版少带入一条普通消息。这是回归检查。一次脚本化 Codex 测试中，原生请求已经保留四条历史原话，插件额外突出其中两条仍有效的要求。真实模型的幻觉率是否下降仍待验证。插件无法强制限制操作、验证任务完成或找回安装前的对话。

[测试数据、基线与局限](docs/review.zh-CN.md) · [历史实验](evaluation/RESULTS.md) · [Lucide 图标许可](constraint_relay/static/LUCIDE-LICENSE.txt)

## 从 Git 仓库试跑

```sh
git clone https://github.com/mhtTxd1/constraint-relay.git
cd constraint-relay
python -m constraint_relay dashboard --demo
```

按需把 `python` 换成 `python3`。按 Ctrl+C 停止演示。开发者请使用完整克隆并运行 `python -m unittest discover -s tests -v`。浏览器测试需安装 Playwright 和 Chromium 后执行 `node tests/browser.cjs`。详见 [CI 流程](.github/workflows/ci.yml) 和 [评测复现步骤](docs/review.zh-CN.md#reproduce)。
