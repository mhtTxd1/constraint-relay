<p align="center">
  <img src="constraint_relay/static/icon.svg" alt="" width="64" height="64">
</p>

<h1 align="center">Constraint Relay</h1>

<p align="center">
  <strong>Keep your latest instructions in reach when a coding agent compacts its context.</strong><br>
  Original words, linked to their turns. No extra model or always-on dashboard.
</p>

<p align="center">
  <a href="https://github.com/mhtTxd1/constraint-relay/actions/workflows/ci.yml"><img src="https://github.com/mhtTxd1/constraint-relay/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/mhtTxd1/constraint-relay/releases"><img src="https://img.shields.io/github/v/release/mhtTxd1/constraint-relay?include_prereleases&amp;sort=semver&amp;label=release&amp;color=2869cf" alt="GitHub release"></a>
  <a href="docs/guide.md#install"><img src="https://img.shields.io/badge/Python-3.10%2B-376c9d" alt="Python 3.10+"></a>
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
  &nbsp; · &nbsp; <a href="https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-windows-x64.zip"><strong>Download for Windows</strong></a>
  &nbsp; · &nbsp; <a href="#start">Quick start</a>
  &nbsp; · &nbsp; <a href="#agents">Integrations</a>
  &nbsp; · &nbsp; <a href="docs/guide.md#memory">Local adaptation</a>
  &nbsp; · &nbsp; <a href="docs/guide.md">Guide</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/overview-dark.png">
  <img alt="Constraint Relay session overview with three collapsed sections for original quotes, changes and handoff history." src="docs/overview-light.png" width="100%">
</picture>

<p align="center">
  <a href="docs/overview-light.png">Light</a> &nbsp;·&nbsp;
  <a href="docs/overview-dark.png">Dark</a> &nbsp;·&nbsp;
  <a href="docs/dashboard.png">Expanded view</a> &nbsp;·&nbsp;
  <a href="docs/changes.png">Compare handoffs</a> &nbsp;·&nbsp;
  <a href="docs/checks.png">Context review</a> &nbsp;·&nbsp;
  <a href="docs/handoff.png">Markdown export</a>
</p>

## What survives a change of plan?

You ask your coding agent for a bilingual guide. Twelve turns later you've changed the output format, the session has been compacted, and your next message is just “continue.” Here are three lines from the built-in demo, translated from Chinese.

| What you said | Next handoff |
| :--- | :--- |
| Turn 2 · Never modify the source code. | **Keep.** The format change leaves this rule intact. |
| Turn 4 · Deliver the guide as a PDF. | **Retire.** The original is still searchable. |
| Turn 10 · Switch from PDF to Markdown. | **Include.** Follow the link back to turn 4. |

If the report and the archive both use CSV, which one did “switch CSV to JSON” refer to? Relay tries to keep both originals. When space permits, it asks the current agent to check the scope in the same request. No second model call.

**Which requests get space?** Change a booking window from 28 to 21 days deep into a session. When space runs short, explicit revisions and saved settings move up among ordinary requests. Prohibitions and explicit conditions still come first. [See a worked example](docs/review.md#release-08)

**Want to keep one turn out?** Update all hooks, plugins and MCP processes to 0.8.0 or later. Send `Do not quote turn 1.` on its own in the same session. Relay withholds that turn and recognized dependencies from future handoffs. Your local record and anything the agent has already received remain. [Scope and limits](docs/guide.md#withhold)

**Missing a detail?** In Codex, Claude Code or Gemini CLI, ask “What did I say in turn 1?” or “What was the cache ceiling we agreed on earlier?” Adaptive mode can supply one eligible quote. An ordinary “continue” skips this lookup. [Examples and limits](docs/guide.md#lookback)

<a name="start"></a>
## Quick start

**Try one compaction.** The demo uses disposable sample data. It never reads your chats, edits project settings or calls a model.

- **Windows x64** · [Download the 0.8.0 preview](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-windows-x64.zip), extract the whole ZIP, open `ConstraintRelay.exe`, click **English** (Ctrl+L), then choose **Try disposable demo**. No Python required. The app is unsigned.
- **With Git and Python 3.10+** · Run these commands in a terminal.

```sh
git clone https://github.com/mhtTxd1/constraint-relay.git
cd constraint-relay
python -m constraint_relay dashboard --demo
```

Use `python3` if needed. Press Ctrl+C to stop. On Windows you can also double-click `Launch-Demo.cmd` in the source folder.

1. Open **交接变化 → 与上次交接相比** (compare handoffs). Look for two additions and the retired PDF request.
2. Click **模拟输入** (simulate a message), choose the “把 Markdown 改成 HTML。” preset and click **加入对话** (submit).
3. Click **模拟压缩** (simulate compaction). Open **交接记录 → 第 13 轮** (history → turn 13). In the source list, look for both HTML and the restriction on source changes.

### Install for a real project

| Platform | Open the launcher |
| :--- | :--- |
| Windows x64 | [Download portable ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-windows-x64.zip) · [SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-windows-x64.zip.sha256) · Extract to a permanent folder and open `ConstraintRelay.exe`. |
| Windows from source | Extract the [source ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip) and double-click `Launch.cmd`. Requires Python 3.10+ with Tk. |
| macOS / Linux | Extract the [source ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip) and run `bash Launch.command` there. Requires Python 3.10+ with Tk. |
| Terminal | [Install with pip](docs/guide.md#cli) and preview configuration changes before enabling hooks. |

> [!IMPORTANT]
> Once capture is enabled, new prompts are stored in a local SQLite database without separate encryption. Redaction can miss secrets. Handoff excerpts use context and may reach your configured model provider. [Storage, deletion and removal](docs/guide.md#privacy)

<a name="agents"></a>
## Connect an agent

For **Codex**, select the directory where you normally start Codex, choose **Enable project hooks**, then restart Codex and review the commands in `/hooks`. You can close the launcher. Keep the program folder in place. To check a real handoff, open **Inspect project · read only → 交接记录**.

| Agent | When instructions return | Setup |
| :--- | :--- | :--- |
| Codex | On compaction or resume in the same session | Choose [project hooks](docs/guide.md#hosts) or the [native plugin](docs/guide.md#native) |
| Claude Code | On compaction or resume | [Project hooks](docs/guide.md#hosts) |
| Gemini CLI | On resume or the first prompt after a compression marker | [Project hooks](docs/guide.md#hosts) |
| DeepSeek Harness | Next active step after a local session resumes or compacts successfully | [Generate a DSH patch](docs/guide.md#deepseek) |
| Doubao PC personal plugin | Captures new prompts. Copy a handoff manually to resume. Web chat is unsupported. | [Prepare a personal plugin](docs/guide.md#doubao) |
| WorkBuddy Desktop | Create or resume from Markdown on demand. No background capture. | [Skill ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.8.0/ConstraintRelay-0.8.0-workbuddy-skill.zip) · [Import](docs/guide.md#workbuddy) |
| WorkBuddy Code CLI | On compaction or resume in the bound project, tested with CodeBuddy Code | [Enable Code CLI hooks](docs/guide.md#workbuddy) |

Integrations outside Codex are experimental. [See what was tested](docs/review.md). The launcher supports English and Chinese. The browser dashboard is currently in Chinese. No pop-ups after compaction. The overview flags high-priority issues such as a direct conflict or a prohibition dropped for lack of space.

## Use the assistant you already have

**Selection runs locally. Extra review starts off.** Choose a project and agent, then open **Handoff preferences** even before your first message. Select **额外核对 → 当前助手** to check for conflicts or missing details in the host's existing request. Relay makes no separate model call and needs no access to the host's credentials. Handoffs can reach your provider and count toward your allowance or bill.

<details>
<summary><strong>Try it without changing a real project</strong> · See the exact turns and extra bytes</summary>

Open the **前端发布前检查** demo. Set the preview budget to 900 bytes. Under **交接偏好**, select **当前助手** (current assistant) and **紧凑** (compact). Checking turns 2 and 13 adds 72 bytes here. Compact formatting saves 128 bytes with the same 11 quotes. Restore **关闭** (off) and **标准** (standard) at any time.

![Opt-in review of two existing quotes and a 72-byte preview](docs/assist.png)

Review and one multi-part follow-up share up to **512 extra UTF-8 bytes** per compaction before compact formatting. Single-detail lookup has its own limit of 900 bytes per question and works with extra review off. Both question features support Codex, Claude Code and Gemini CLI. [Setup, cost and limits](docs/guide.md#assist) · [Reader results](docs/review.md#release-08)

</details>

## Open the dashboard when you need it

<details>
<summary><strong>What has Relay learned?</strong> Compare two handoffs on your own conversation</summary>

Choose **整理读书笔记 → 交接偏好 → 对比两种交接** (reading notes → handoff preferences → compare). Four asides stay available for lookup. The demo handoff goes from 557 to 334 bytes. Open each difference to decide if the trade makes sense.

What if those asides are material for your book? Use **模拟输入** to submit “我说过，随记｜桌上的茶还温着。” (a reminder about the tea), then “随记｜午饭刚吃完。” and “最后再给我一页目录。” as separate turns. Compare again. Turn 3 was missing from the handoff at turn 7 and repeated at turn 9. The next aside gets ordinary consideration again.

![Comparing both modes on the same eight turns with a 3,600-byte budget](docs/preferences.png)

**Automatic adjustments stay in one session.** Only deliberate feedback can teach a pattern across sessions in the same project and agent. Switch back to classic, undo a rating or clear all feedback for that scope. [How local adaptation works](docs/guide.md#memory)

</details>

<details>
<summary><strong>Did a rule survive?</strong> Find the source, compare handoffs and try a smaller budget</summary>

Press <kbd>Ctrl</kbd> + <kbd>K</kbd> or <kbd>⌘</kbd> + <kbd>K</kbd> to search earlier sessions in the same project and agent. For a full question, pick **在当前会话找相关原话** (find related quotes in this session). Open the original turn to check for later corrections. Use <kbd>/</kbd> for a literal search in this session.

Open **交接轨迹** to revisit a compaction. Use **交接预算** to preview omissions without changing the installed budget.

![Original requests alongside handoff history and changes](docs/dashboard.png)

</details>

<details>
<summary><strong>Is a summary out of date?</strong> Check it against your own words</summary>

In the demo select **编写双语使用指南** (bilingual guide), then choose **核对摘要 → 填入有遗漏的示例**. The sample summary still requests a PDF and misses both the switch to Markdown and the source-code restriction. This check runs in the browser. Closing the dialog clears the text. Literal matches can miss paraphrases, so review the suggested follow-up before copying.

For a conflict example, choose **前端发布前检查 → 上下文体检** to trace “never push” and “push to the test branch” to their respective turns.

![Inspect conflicting requests and ambiguous references](docs/checks.png)

</details>

<details>
<summary><strong>Switching agents?</strong> Take only the excerpts you select</summary>

Choose **导出交接**, select sources and optionally write the next step. Review and copy or download Markdown to share with a new session. Relay keeps sessions separate.

![Select original messages and preview the Markdown handoff](docs/handoff.png)

</details>

For an agent that needs to check its own citations, connect [read-only MCP tools](docs/guide.md#mcp) to one saved session. To carry a list of attempts or open checks, opt into [progress notes](docs/guide.md#checkpoint) separately. They stay out of automatic handoffs.

## Evidence and limits

**Did the code actually work?** In 12 synthetic long tasks, each attempted twice, 14/24 implementations passed every hidden example using the summary alone. Standard and compact Relay each passed 22/24. A recent-message window passed 24/24. In a shorter exercise Relay and recent messages tied at 20/24. [See the code and the missed tie-break rule](evaluation/blind08/coding/README.md#long)

**Does it recover revisions?** For 24 new synthetic long tasks, the default handoff carried the final instruction for 67 of 120 settings. The previous release carried 63 and a recent-turn window carried 60. The new handoff still included older choices for 12 settings. [See gains, losses and repeated answers to identical inputs](docs/review.md#release-08)

**Can I count on 90% of tasks keeping every detail?** No. Some summaries are already sufficient. Some long tasks still lose key changes. [Compare both modes on your own session](docs/guide.md#memory) or [review earlier coverage tests](docs/review.md#coverage).

In [our 0.8 retest](evaluation/results/host-probes-0.8.json) we connected the real CodeBuddy Code 2.191.6 CLI to a scripted local provider. We sent three restrictions, compacted the session and sent a fourth prompt. How many originals were present verbatim in that next user request?

| Test condition | Without Relay | With Relay |
| :--- | ---: | ---: |
| Automatic compaction, test summary deliberately omitted all three | 0 / 3 | **3 / 3** |
| Manual compaction, originals already retained by the host | 3 / 3 | 3 / 3 |

One run per configuration. **Delivery alone cannot establish a reduction in hallucinations.** If the host already retains enough context, a handoff may repeat it. Relay cannot recover pre-install chats, enforce restrictions or verify task completion.

Ambiguous changes can leave old instructions in the handoff. In [90 synthetic checkpoints](docs/review.md#retention), 15 still included retired text.

[Results and reproduction](docs/review.md) · [Compare tools](docs/comparison.md) · [Troubleshooting](docs/guide.md#troubleshooting) · [Remove or upgrade](docs/guide.md#remove)

## Contributing

Run `python -m unittest discover -s tests -v` in a full clone. Browser tests use Node.js, Playwright and Chromium. See [CI](.github/workflows/ci.yml) for setup. After changing dashboard assets or sample prompts, run `node tests/browser.cjs --screenshots` with Chinese fonts installed to refresh all eight images. To [report a problem](https://github.com/mhtTxd1/constraint-relay/issues), include the agent, a minimal sanitized conversation, what should have survived and what actually came back. Please omit private chats and dashboard URLs.

[Earlier experiments](evaluation/RESULTS.md) · [Lucide icon license](constraint_relay/static/LUCIDE-LICENSE.txt)
