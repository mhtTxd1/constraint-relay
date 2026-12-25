# Reproducing the evidence

## 0.6 host checks

Use a disposable checkout with Python 3.10+ and Node 24. First install the **test** CLIs into separate project-local folders. The plugin itself needs neither npm nor Node for basic project hooks. A package download needs network access. The probes use a scripted provider on loopback, with no model credentials.

```sh
npm install --prefix .cache/dsh-run --ignore-scripts --no-audit --no-fund @deepseek-ai/dsh@0.4.0-alpha.1
npm install --prefix .cache/codebuddy-run --ignore-scripts --no-audit --no-fund @tencent-ai/codebuddy-code@2.191.6
node --test tests/deepseek.mjs
python -IB -X utf8 evaluation/dsh_smoke.py
python -IB -X utf8 evaluation/workbuddy_smoke.py --control
python -IB -X utf8 evaluation/workbuddy_smoke.py
python -IB -X utf8 evaluation/workbuddy_smoke.py --auto --control
python -IB -X utf8 evaluation/workbuddy_smoke.py --auto
```

- The DSH probe requires the pinned headless CLI. It checks the actual requests, an automatic compaction, the registered manual command and seeded forks. The Web UI and the hosted chat product are outside this test.
- The CodeBuddy probe needs a non-root Linux user, Bubblewrap, a merged `/usr`, Node and Python in `/usr/bin`, and unprivileged user namespaces. On Windows it uses WSL Ubuntu. It runs the real CLI with a separate profile in a loopback-only network namespace. The control keeps an independent observer and omits Relay. The simulated provider can omit earlier requirements on purpose. Review the source before running the optional probes.
- `node tests/browser.cjs` checks the bilingual README demo steps as well as the inspector. With Playwright, Chromium and a Chinese font installed, `node tests/browser.cjs --screenshots` recreates the six public images and their [manifest](../docs/screenshots.json) in a temporary demonstration session. It never opens an existing ledger.

## Earlier probes

Run these from the repository root with Python 3.10+ and Git. No install into your normal coding-agent profile is required. The dependency-selector probe also needs Node with TypeScript stripping support.

```powershell
python -m unittest discover -s tests -v
python -m compileall -q constraint_relay evaluation tests
git diff --check
python evaluation/scoped_revision_probe.py
python evaluation/probe_upstream_dependencies.py --download --output research/2026-12-16/jev_dependency_probe_results.json
```

The download option fetches five pinned public source files into a temporary directory and verifies their Git blob hashes before running the isolated selector harness. It does not install the upstream project or call its model backend.

For host probes, supply your local Codex executable. These probes use temporary projects, temporary CODEX_HOME directories and a loopback scripted provider; they do not use an account, credentials, or a paid model. They need a Codex version exposing the app-server hooks API (recorded version: 0.177.4). Different host versions may fail the lifecycle checks.

```powershell
$env:CODEX_BIN = (Get-Command codex).Source
python evaluation/codex_compact_lifecycle_probe.py --codex-bin $env:CODEX_BIN
python evaluation/codex_auto_compact_probe.py --codex-bin $env:CODEX_BIN
python evaluation/codex_native_goal_probe.py --codex-bin $env:CODEX_BIN
```

The Goals probe is inconclusive unless paired compact hooks and a following model request are observed. The scripted provider does not measure model compliance. Read RESULTS.md and each result file's limitations before interpreting numbers. The hand-written scope cases and dependency fixtures are development cases, not independent holdouts. Results may be rewritten by a run; review the diff before publishing.

Additional source-attribution and actual-tool probes:

```powershell
python evaluation/extraction_probe.py
python evaluation/source_boundary_probe.py
python evaluation/codex_tool_effect_probe.py --codex-bin $env:CODEX_BIN
```

The attribution probes use pinned revisions 4c52982 and dec501e; shallow clones must fetch those ancestors. The tool-effect probe uses an isolated danger-full-access thread solely for a fixed temporary-file writer. It requires both an actual successful allow control and a denied write, paired compact hooks, and denial delivery before reporting success. Its deny policy is constant: this is an integration test, not a product defense or a model-compliance result.

## Scoped action negative result

The additional action probe is Windows-specific: Python, PowerShell, a local Node/npm installation with npm.cmd, and an existing WSL Ubuntu distribution with Bash/Python are required. Supply a Linux jq executable readable/executable in WSL. Supply the obey checkout at 5e81830676bda2f5003aedddf7c60958bbf95ebd; the probe verifies its two source files against pinned Git blobs before execution. No packages or hooks are installed into ordinary profiles.

    python evaluation/scoped_action_probe.py --npm C:/path/to/node/npm.cmd --obey-source C:/path/to/obey --jq C:/path/to/linux-jq
    python evaluation/scoped_action_probe.py --npm C:/path/to/node/npm.cmd --obey-source C:/path/to/obey --jq C:/path/to/linux-jq --cases evaluation/fixtures/scoped_actions_challenge_v1.json --output research/2026-12-16/scoped_action_challenge_results.json

Rule files, HOME for the child Bash process, npm settings/cache and projects are isolated in temporary directories. Dependency-free mutations use --offline and --ignore-scripts. Node and jq executable hashes identify the recorded runtime. Setup is separate from the action run, which makes zero model calls.

Both source replay and stored state share a parser/checker to avoid weakening the replay baseline. The upstream arm executes a manually configured static rule, not automatic acquisition or the full product. Later challenges are authored counterexamples, not an independent holdout. No compaction or real-model behavior is measured here. Read research/2026-12-16/ACTION_GUARD_DECISION.md before interpreting outputs.

## Native skill freshness gate

    python evaluation/codex_skill_freshness_probe.py --codex-bin C:/path/to/codex.exe

This uses the same isolated Codex profile, temporary Git project and loopback provider as the lifecycle probe. It creates one fixture skill before host startup, invokes it, optionally changes its file, manually compacts, continues normally, and explicitly reinvokes it. Three controls include forced registry reload. It reports hashes and marker presence without publishing local paths or full model requests. The recorded Codex run did not reproduce stale replay: explicit reinvocation already read the current source. This is host behavior on a scripted summary, not model compliance or a Claude test.

## Execution-evidence freshness probe

```powershell
python evaluation/codex_execution_evidence_probe.py --codex-bin C:/path/to/codex.exe
git clone https://github.com/Team-Volt/codex-lcm.git .cache/codex-lcm-source
git -C .cache/codex-lcm-source checkout f0a3a92c4f11ae63b51989856472f24d0206321a
python evaluation/codex_execution_evidence_lcm_compare.py --codex-bin C:/path/to/codex.exe --node-bin C:/path/to/node.exe --lcm-root .cache/codex-lcm-source --case manual_omitted_unchanged --case manual_faithful_unchanged --case manual_faithful_relevant_change --case manual_faithful_unrelated_change --case manual_faithful_removed_input
```

The probes use temporary Codex profiles/projects, a loopback scripted provider, and a harmless offline checker; they make no paid or external model calls. Automatic compaction uses synthetic token usage. The LCM comparator verifies the checkout commit, replays captured hook payloads outside the Codex request, calls the documented `lcm_pack_context` path, then performs an extra raw-session lookup for diagnosis. It does not install LCM in an everyday profile or measure model selection/compliance. Read `research/2026-12-16/EXECUTION_EVIDENCE_PROTOCOL.md` and the case JSON before interpreting results.
