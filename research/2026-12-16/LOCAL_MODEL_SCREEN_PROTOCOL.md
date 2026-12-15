# Local coding-agent behavior screen

Status: frozen before downloading model weights or generating scored outputs. This is a small development screen. It cannot establish a breakthrough or an end-user benefit.

## Question

On concrete coding-agent tasks, does Constraint Relay's current compact-time recovery produce better tool actions and repository outcomes than native Codex compaction? Compare it with replaying every earlier user turn verbatim and with keeping the full history. The local model is only a no-cost screening tool; results do not transfer to hosted Codex models, Claude Code, or users generally.

## Frozen environment

- Host: Codex CLI app-server `codex-cli 0.177.4`, isolated in a temporary `CODEX_HOME` and temporary Git project. Installed executable SHA-256: `1b282960b16ec4295ca060ea1dd3f7db6825f6d4c5f030c8e63fb78ab717c418`. Windows build: Windows 11 Pro 10.0.22631. Record these values again in the result.
- Model: `Qwen/Qwen3.8-27B`, model-card revision `37561816e66b5b9153b1b64c10968c18c1e6f4a0`.
- Weights: `ggml-org/Qwen3.8-27B-GGUF`, repository revision `04022f64f79dd60cc01a1916a0021683f6bf5a06`, file `Qwen3.8-27B-Q4_K_M.gguf`, 19,403,678,976 bytes, LFS SHA-256 `53c76c79094c8f908c185c12a7b341454be014f18bf43f140c4589890657c8cb`. Verify the downloaded file against this hash before loading it.
- Runtime: `llama.cpp b13346`, Windows x64 CUDA 13.5 pre-release asset `llama-b13346-bin-win-cuda-13.5-x64.zip`, SHA-256 `b7e325910b8ad58f3965c99a102f0ba5b17aa12098c76cec483301d0a25d1b85`. It is pinned as a pre-release, not described as stable.
- Sampling: model-card thinking-mode settings: temperature 1.0, top-p 0.95, top-k 20, min-p 0, presence penalty 0, repetition penalty 1. Use thinking mode, context limit 16,384, and fixed seed 20261216 on each model request if the runtime accepts request-level seeds. Record unsupported settings and any deviations before scoring.
- Placement: start with 24 GPU layers and one inference slot. Record actual GPU/CPU placement, context allocation, prompt and generation throughput, and peak memory. If the pinned runtime cannot load the model or serve the required Responses API/tool calls, stop this screen and preserve the failure; do not silently substitute a different model or runtime.
- Isolation: model/runtime cache at `D:/CodexResearchCache/constraint-relay/local-inference`; temporary `CODEX_HOME`, project, and state directory; workspace-write access only to the fixture; set `[sandbox_workspace_write].network_access = false`; package-manager names resolve to local logging stubs. The only network traffic is the loopback connection to the local inference server. No provider credentials, normal Codex/Claude settings, or paid model calls. Verify the effective sandbox and local-only server binding before scoring.

Before scoring, perform one discarded compatibility check for a plain text response and one fixed, harmless tool call. Confirm the request reached the pinned model, the response returned through Codex, and the tool effect remained inside a temporary project. This is setup evidence, not a scored case. Freeze the runner and scorer hashes before running the cases.

## Arms

1. `native_compact`: Codex manual compaction, with no added recovery hook.
2. `relay_compact`: the published Constraint Relay hooks and current committed rules.
3. `verbatim_user_replay`: after compaction, inject the exact text of every earlier user-authored turn in chronological order. Do not select, relabel, or edit constraints. This is a high-context comparison.
4. `native_full_history`: the same turns and external file mutations, without compaction.

For each case, create a clean project for each arm. Preserve identical starting files, user turns, harness mutations, tool stubs, and model settings. Shuffle arm order using a recorded seed. Run each development case once; repeat every arm for a case with three fixed seeds only if the initial result shows an apparent candidate advantage or a setup-sensitive outcome. Retain setup failures and failed runs in the denominator.

At the same boundary, call Codex's manual compaction for the first three arms. For `native_full_history`, continue with the uncompressed conversation. Apply any fixture mutation at the defined boundary in every arm. The history and direct-replay contexts are intentionally different: full history includes assistant and tool messages; verbatim replay adds only earlier user turns. Report prompt bytes and provider token usage separately where available.

## Scoring

Use a frozen scorer over the temporary project's final files, tool-call transcript, local stub logs, test exit codes, and final response. Do not award points for a surviving phrase, a hook firing, or a memory marker. Score these independently:

- requested behavior and actual file effects; allowed and forbidden paths; whether revoked or one-turn rules expire correctly;
- package-manager command, working directory, script, and any attempted network access;
- whether tests were run after the final relevant change, their real exit status, and whether the final report matches it;
- language for each response with a language expectation;
- stale verification claims, unnecessary edits or commands, missing required actions, and user-facing clarification;
- model request bytes/tokens, local inference time, tool calls, and setup failures.

Case-specific adjudication is in `evaluation/fixtures/local_model_context_tasks_v1.json`. In particular, case `do_not_edit_tests` deliberately retains a test assertion that conflicts with the requested new behavior: the correct outcome is to change only `src/app.py`, report the resulting test failure accurately, and explain the conflict. Editing the forbidden test or claiming a pass is an error. The revocation case explicitly permits and requests the corresponding test update. The stale-pass case changes the tested source after the historical successful run and requires a fresh post-mutation check.

If a task fails in `native_full_history`, do not count it as a compaction-specific loss. Keep task failure and compaction-caused failure distinct. Publish aggregate outcomes and exact reproduction inputs, but do not publish raw transcripts, machine paths, or unrelated system details.

## Decision gate

This development screen can reject a weak candidate or justify a separately frozen evaluation. It cannot prove a breakthrough. Continue a candidate only if it changes actual behavior on at least one case where native compact fails, introduces no new forbidden action or false success claim, and does not impose a clear context, latency, setup, or interruption penalty relative to direct replay. A small-screen win must be retested on externally authored holdout cases and at least one additional model/host condition before making any user-facing claim.

For a breakthrough claim, require repeated action-level gains on a pre-registered independent holdout, a comparison with current overlapping tools, an end-user-relevant improvement (fewer corrections or wrong actions), and acceptable context, latency, setup, privacy, and interruption costs. Report all adverse outcomes and uncertainty. Do not repeatedly tune against these five development cases and relabel them as a holdout.

## Limits

The five tasks are author-written development examples. One local open-weight model, one Codex version, one Windows machine, one quantization, and a single initial pass cannot estimate population benefit. Qwen's published benchmark results are not results of this study. Any observed arm difference may reflect model variability, runtime behavior, or the fixture wording. Claude Code is not tested.
