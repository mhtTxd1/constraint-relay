# Constraint Relay

**English** · [简体中文](README.zh-CN.md) · [Setup & troubleshooting](docs/guide.md) · [Evidence](docs/review.md) · [Compare tools](docs/comparison.md) · [Releases](https://github.com/mhtTxd1/constraint-relay/releases)

[![CI](https://github.com/mhtTxd1/constraint-relay/actions/workflows/ci.yml/badge.svg)](https://github.com/mhtTxd1/constraint-relay/actions/workflows/ci.yml) · **0.5.0 alpha** · Codex · Claude Code · Gemini CLI

**Carry the latest requirements through a long coding session.** Keep chatting normally. Constraint Relay saves new user prompts locally. On compaction or resume, it gives the same session a short set of excerpts with their original turn numbers. No extra model, account or always-on server.

> You say “Export as PDF.” Later you say “Actually, use Markdown instead.” The handoff keeps the correction and traces “Export” to its source turn. The old request remains searchable.
>
> If both a report and an archive use CSV and you say “Replace CSV with JSON,” Relay tries to keep both targets together. With spare room it asks **the current agent** to check the scope. No second model request or automatic retirement of either target.

## Start here

| Platform | Open the launcher |
| --- | --- |
| **Windows x64** | [Download portable ZIP](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.5.0/ConstraintRelay-0.5.0-windows-x64.zip). Extract the whole folder and double-click **ConstraintRelay.exe**. No Python installation needed. [SHA-256](https://github.com/mhtTxd1/constraint-relay/releases/download/v0.5.0/ConstraintRelay-0.5.0-windows-x64.zip.sha256) |
| **Windows from source** | [Download source ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip), extract it and double-click **Launch.cmd**. Requires Python 3.10+ with Tk. |
| **macOS & Linux** | Extract the [source ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip). Run `bash Launch.command` from the extracted folder with Python 3.10+ and Tk. |
| **Terminal or native Codex plugin** | [Install with pip](docs/guide.md#install) or [build a project-bound Codex plugin](docs/guide.md#native). Choose one integration per host. |

The Windows build is unsigned. Keep the extracted folder in place because hooks use it. The launcher has an **English** switch. The optional browser inspector currently uses Chinese labels.

1. **Try it safely.** Choose **Try disposable demo**. No project selection, model or configuration change is needed.
2. **Connect.** Choose the folder where you start the agent, select a host, then click **Enable project hooks**. The launcher merges the local configuration and checks it. Skip this step if the native Codex plugin is already enabled.
3. **Verify.** Restart the agent in that folder and review the commands in the host. In Codex use `/hooks`. Submit a non-sensitive constraint, compact or resume the same session and send another prompt. Choose **Inspect project** and check **交接记录** for that session.

**Before enabling capture**, review [privacy and deletion](docs/guide.md#privacy). Prompts are stored in unencrypted SQLite. Redaction can miss secrets. Excerpts sent to your configured model use context. The demo and inspector run while the launcher stays open. Installed hooks keep working after it closes.

![Real demo showing the sources carried across three compact events](docs/dashboard.png)

## What you can check

- **Which target did I change?** In the **报告交付格式** example, open **助手核对范围** to compare the original quotes. The code icon shows the handoff text. Simple format changes are resolved locally. For some ambiguous changes the host gets a comparison cue and makes the final judgment.

- **What changed?** Hover over a quote to highlight its path. Click **与上次交接相比**. In the first demo, two excerpts were added and one retired. Select **模拟输入**, choose the Markdown → HTML suggestion, then **加入对话**. Inspect the original text via the code icon and use **模拟压缩** to create another checkpoint.
- **Is a summary still accurate?** In the first demo choose **核对摘要 → 填入有遗漏的示例**. The sample summary repeats the PDF request and misses the source-code restriction and the change to Markdown. Inspect and edit the suggested correction before copying it. Pasted text stays in the browser and clears when you close the dialog. This checks wording, so paraphrases may be missed.
- **Avoid restarting finished tasks.** “The guide is done.” can retire an unambiguous “Write the guide.” The handoff identifies it as a user report. The relay has no independent proof of completion.
- **Which instructions need clarification?** Open **前端发布前检查 → 上下文体检**. The example contains conflicting push requests, two possible targets for a CSV change and a paused goal. Click a source to review its exact wording. The checks are advisory.
- **What was left out?** Choose **交接预算** and try 900 bytes in the same example. Inspect the omitted entries. Preview settings leave the installed hook budget unchanged.
- **Where did the user say that?** Press `/` within a session or `Ctrl K` / `⌘ K` to search across sessions in the same project and host. Use arrow keys and Enter to open a result. Results can include outdated requests.
- **Changing agents?** Choose **导出交接**. Select the sources, add an optional next step and copy or download a Markdown handoff. Review it before sharing. No automatic cross-session or cross-host transfer.

[Source comparison](docs/changes.png) · [Context review](docs/checks.png) · [Markdown handoff](docs/handoff.png)

## Host behavior

| Host | Restore point | Verification |
| --- | --- | --- |
| Codex | `SessionStart` on compact or resume | Native plugin exercised on Windows with an isolated CLI and scripted local provider |
| Claude Code | `SessionStart` on compact or resume | Experimental, synthetic hook events |
| Gemini CLI | Resume, or the first `BeforeAgent` after a `PreCompress` marker | Experimental, synthetic events. Asynchronous dispatch can delay restoration |

[Host configuration, trust and troubleshooting](docs/guide.md#hosts) · [Disable hooks and upgrade](docs/guide.md#remove)

**Quiet by default.** No pop-up after compaction. The overview highlights only a dropped explicit prohibition at the default preview budget or a narrow action conflict such as “Never deploy.” followed by “Deploy to staging.” You can leave the inspector closed. Read [which tool to choose](docs/comparison.md).

## Does it work?

On 24 author-written selection cases, 0.2 passed 14, 0.3 passed 23 and both 0.4 and 0.5 passed 24. In a separate synthetic 104-turn replay with 900 bytes available, 0.5 kept both CSV targets where 0.4.3 only kept one. One other ordinary prompt was displaced. These are regression checks. In one scripted Codex probe the native request already contained all four earlier instructions. Relay highlighted the two current ones. There is no measured reduction in real-model hallucination rates. The relay cannot enforce a restriction, verify completion or recover prompts from before installation.

[Measurements, baselines and limitations](docs/review.md) · [Earlier experiments](evaluation/RESULTS.md) · [Lucide icon license](constraint_relay/static/LUCIDE-LICENSE.txt)

## Run from a checkout

```sh
git clone https://github.com/mhtTxd1/constraint-relay.git
cd constraint-relay
python -m constraint_relay dashboard --demo
```

Use `python3` if needed. Stop the demo with Ctrl+C. For development, use a full clone and run `python -m unittest discover -s tests -v`. The browser suite uses `node tests/browser.cjs` with Playwright and Chromium installed. See [CI](.github/workflows/ci.yml) and [reproduction instructions](docs/review.md#reproduce).
