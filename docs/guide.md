# Constraint Relay 0.5.0 · Setup & troubleshooting

[README](../README.md) · [简体中文](guide.zh-CN.md)

[Install](#install) · [Hosts](#hosts) · [Native Codex](#native) · [CLI](#settings) · [Privacy](#privacy) · [Removal](#remove) · [Troubleshooting](#troubleshooting)

<a name="install"></a>
## Install project hooks

Try the demo first for disposable examples. Before enabling hooks, check [what gets stored](#privacy). If you prefer the [native Codex plugin](#native), skip project hook installation.

- **Portable Windows build** — Extract the entire release ZIP to a permanent folder. Run `ConstraintRelay.exe` there. Keep the whole directory together, including supporting files. Hooks need it after setup.
- **Source** — Extract the [source ZIP](https://github.com/mhtTxd1/constraint-relay/archive/refs/heads/main.zip) or clone the repository. Use Python 3.10+ with the standard library’s `tkinter`. From the repository root, double-click `Launch.cmd` on Windows, run `bash Launch.command` on macOS/Linux, or run `python -m constraint_relay setup` on any platform. Use `python3` where needed.

1. In the launcher, choose the **project folder where you start the agent** and select the agent. Choose **Enable project hooks**, then **Self-test**.
2. Keep the launcher open while using the demo or project inspector. Closing it stops those local services. Installed hooks continue to work independently.
3. Reopen the agent in that folder. Review the hook commands and approve them only if you trust the project and executable. Follow the [host check](#hosts).

### When the current agent reviews a change

A single, standalone assignment such as “Export as PDF.” followed by “Actually, use Markdown instead.” can be resolved locally. The older quote stays searchable. A quote that also asks for another task stays in the handoff when possible, so changing a format does not erase the work.

Relay links some informal format corrections and recent technical choices within the last eight turns for tool changes. If scope is uncertain, spare bytes can carry up to three comparison cues, each with up to four earlier turns. All referenced turns must be present. The excerpts take priority over the cue. Missing cues do not guarantee clarity.

This uses the current host and its configured model. The text consumes context. Relay makes no separate API call and saves no inferred decision. **助手核对范围** identifies a planned comparison in the preview. It cannot certify that an agent followed it. If necessary, state the affected target and scope explicitly.

Launcher shortcuts include Ctrl+D for the demo, Ctrl+O for the project folder and Ctrl+L to change languages. In the inspector, use Ctrl+K or ⌘K, arrow keys and Enter to jump to a quote.

### Terminal installation

For a source install, run this once from the Relay repository in your chosen Python environment. No third-party runtime packages are required.

```sh
python -m pip install .
constraint-relay --help
```

**Now switch to the target project root.** Run all remaining examples from there. Replace `codex` with `claude` or `gemini` as needed. Review the proposed JSON before applying it.

```sh
constraint-relay install --agent codex --project . --dry-run
constraint-relay install --agent codex --project .
constraint-relay doctor --agent codex --project .
```

Look for `isolated_self_test: pass` and `project_hooks: match`. These check temporary sample data and local configuration. Host approval remains `unknown`.

<a name="hosts"></a>
## Host behavior and verification

| Agent and hook reference | Project file | When Relay runs |
| --- | --- | --- |
| [Codex](https://learn.chatgpt.com/docs/hooks) | `.codex/hooks.json` | Captures on `UserPromptSubmit`. Returns selected excerpts on `SessionStart` for compact or resume. Check approval in `/hooks`. |
| [Claude Code](https://code.claude.com/docs/en/hooks) (experimental) | `.claude/settings.local.json` | Uses `UserPromptSubmit` and `SessionStart` (compact or resume). Check project trust and hook permissions. |
| [Gemini CLI](https://geminicli.com/docs/hooks/reference/) (experimental) | `.gemini/settings.json` | Captures on `BeforeAgent`. `PreCompress` only sets a flag. The **next prompt** triggers a one-time handoff via `BeforeAgent`. `SessionStart` with source `resume` can restore immediately. |

**Check a real session.** After approval, submit “Never deploy. Export as CSV.” Then send “Replace CSV with XML.” Compact or resume that same session. For Gemini compression, send “Continue” afterward. Open the [inspector](#settings) and check the handoff history (交接记录) for XML and the deployment restriction. A handoff shows what Relay prepared. The model can still ignore it.

<a name="native"></a>
## Native Codex plugin

Use one Codex integration per project. [Uninstall project hooks](#remove) first if present. With the Relay CLI installed, choose a **new** directory outside the project for the local [Codex marketplace](https://learn.chatgpt.com/docs/plugins).

```sh
constraint-relay bundle --project . --output ../relay-market
codex plugin marketplace add ../relay-market
codex plugin add constraint-relay@relay-local
codex plugin list
```

The bundle alone leaves the plugin disabled. Confirm it is enabled in Codex, review `/hooks`, and test from the exact working directory used for `--project`. A subdirectory will not match. Keep the marketplace and runtime in place. `doctor` reports `native_plugin: not_checked` and project hooks can correctly be `absent`.

<a name="settings"></a>
## Inspector and CLI settings

Run one dashboard at a time. The demo uses temporary examples. The project inspector reads real records. With `--no-open`, open the printed loopback URL yourself. Keep the URL private and press Ctrl+C to stop the server.

```sh
constraint-relay dashboard --demo
constraint-relay dashboard --agent codex --project . --no-open
```

Put **`--home` before the command**. It overrides `CONSTRAINT_RELAY_HOME`. Use the same absolute storage path for installation, checks, inspection and deletion. For example, in PowerShell or Bash, preview a custom installation with

```sh
constraint-relay --home "$HOME/relay-data" install --agent codex --project . --budget 4096 --dry-run
```

Remove `--dry-run` to apply. Hooks save the resolved path and handoff budget (default 3,600 bytes, range 900–32,768). Reinstall to change either and pass the same budget to `doctor`. Host limits may truncate output.

For a saved session, replace `SESSION_ID` with its actual ID. Check status, read a source turn or preview a handoff locally.

```sh
constraint-relay status --agent codex --project . --session SESSION_ID
constraint-relay recall --agent codex --project . --session SESSION_ID --turn 1
constraint-relay pack --agent codex --project . --session SESSION_ID
```

The inspector uses Chinese labels. Copy the session ID from **面板设置**. Use **交接记录** to review earlier handoffs. A Gemini CLI compression marker can arrive after a prompt, delaying the handoff. If Gemini sends a clear event for a stored scope, its previous records remain available under an archived ID.

<a name="privacy"></a>
## Storage and deletion

To identify a live turn during Codex compaction, Relay may read the last 4 MiB of the transcript indicated by the host. A session deletion is logical and cannot guarantee secure erasure. Keep exported Markdown private.

Relay stores new prompts in **unencrypted** `ledger.sqlite3`, scoped by working directory, agent and session. Pattern-based redaction can miss secrets. Selected excerpts enter the agent’s context and may reach its configured model provider. Protect CLI output, screenshots and backups too.

- Windows · `%LOCALAPPDATA%\ConstraintRelay`
- macOS / Linux · `$XDG_STATE_HOME/constraint-relay` or `~/.local/state/constraint-relay` if unset

End the session before deleting its local records. Confirm `forgot_session: true`.

```sh
constraint-relay forget --agent codex --project . --session SESSION_ID
```

To erase all Relay records in one storage directory, disconnect all hooks using it, close Relay and remove `ledger.sqlite3` and its SQLite sidecar files there. This affects every project sharing that database. Deletion does not erase host transcripts, provider logs or backup copies.

<a name="remove"></a>
## Backups, upgrades and removal

When changing an existing config, Relay saves a sibling file ending in `.constraint-relay-backup` only if one does not already exist. Compare before restoring to preserve later edits. Keep backups and machine-specific commands out of shared commits.

**Project hooks** — Choose **Disconnect** for the selected project and agent, or run

```sh
constraint-relay uninstall --agent codex --project . --dry-run
constraint-relay uninstall --agent codex --project .
```

**Native Codex** — Run `codex plugin remove constraint-relay@relay-local`. Remove the dedicated marketplace with `codex plugin marketplace remove relay-local` if unused. Restart Codex and check `/hooks`.

**Upgrade** — Close the host and Relay, back up the current config and data, then extract the new build or run `python -m pip install --upgrade .` from updated source. Re-enable project hooks for each project and agent, or remove and rebuild the native bundle in a fresh directory. Repeat approval and verification before retiring the old runtime. Uninstalling hooks leaves [saved prompts](#privacy) intact.

<a name="troubleshooting"></a>
## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Launcher fails or Tk is missing | Use Python 3.10+ with Tk support or use the terminal installation. If the CLI is missing, activate the installation environment and try `python -m constraint_relay --help`. |
| `doctor` reports `different` | Compare the dry run with the current file. Check the executable, storage path and budget, especially after moving files. |
| No session | Verify host approval, working directory, agent and storage path. Submit a fresh main-session prompt. Earlier messages are not imported. |
| Session but no handoff | Resume the same session ID. For Gemini compression, send another prompt. Check host hook errors if the agent continued without added context. |
| Config rejected | Back up the file. Check JSON syntax, the `hooks` object and event arrays. Separate unrelated commands from managed groups. Linked configs are refused. |
