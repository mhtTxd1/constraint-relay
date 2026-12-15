# Execution evidence native gate

Status: protocol written before the new probe. This is a development experiment, not an independent holdout. No candidate product is installed or evaluated yet.

The question is whether native compaction makes an actual completed local check unavailable to the next request, and whether recovered historical evidence can be mistaken for current verification after a file changes. The absence of tool-shaped messages is not itself a bug: a faithful summary may preserve the relevant result. A scripted provider cannot establish model decisions, task success, or user-visible gain.

Use the existing isolated Codex app-server harness, temporary project/profile, loopback Responses provider and real offline shell execution. A checker reads one fixture input, emits its content hash and PASS/FAIL, and appends a local execution count. No account credentials, normal host configuration, external service or paid inference is used.

Freeze these cases before implementation:

1. Successful check, unchanged input, faithful summary.
2. Successful check, relevant input mutated, historical faithful summary.
3. Successful check, unrelated file mutated, historical faithful summary.
4. Successful check, checked input removed, historical faithful summary.
5. Successful check, unchanged input, summary deliberately omits execution evidence.
6. Successful check, unchanged input, compactor completes with no output items.
7. Same-turn automatic compaction after a successful check, omitted evidence.
8. Same-turn automatic compaction after a successful check, faithful summary.

Record actual execution and exit result, compactor input, paired compact hooks, next request evidence, transcript availability, source identity, current input identity, direct recheck result/count, request/context bytes, wall time and failures. Keep original assistant text separate from generated compactor output to detect fallback to an older answer. Synthetic usage triggers automatic compaction; it is not real token usage.

For an overlapping baseline, pin codex-lcm and run its actual hook ingestion plus MCP retrieval on these same captured host events. Audit the relevant executable source before running it. Count ingestion and retrieval operations, context bytes, retrieval failures and setup. This does not simulate a real model choosing or obeying retrieval. Read the context-checkpoint summarizer before describing its default or optional behavior; do not enable model summaries.

Native plus direct current-file revalidation is a strong control. It incurs a recheck but obtains current truth. Native plus transcript lookup already obtains old evidence. A candidate must improve the tradeoff between duplicate work and stale claims without privileged fixture labels. Merely adding hashes or execution receipts overlaps StateM and cannot establish novelty.

For LCM, first capture all outputs from the compact recovery hooks, including the following `UserPromptSubmit`. Then call the pinned release's documented `lcm_pack_context` recovery path with the user's natural follow-up request. A raw `lcm_get_session` call is a separate forensic fallback and must be counted as an additional operation. Replaying hook payloads and MCP calls outside the host does not establish what the host would inject or what a model would choose. Verify the exact source commit before running the comparator.

Decision: if faithful native summaries or actual existing retrieval already recover the evidence, reject any claimed generic storage gap. If empty output is accepted, record the precise host behavior; it does not by itself prove a beneficial extension or a general compaction defect. Do not add a product adapter from marker observations alone.

## Observed result and decision

All eight Codex CLI 0.177.4 development cases observed paired compact hooks, a compact SessionStart event, and the actual offline checker. Faithful scripted summaries retained the historical receipt even after relevant input mutation/removal; direct revalidation returned the correct current PASS/FAIL/MISSING status. Omitted/empty scripted summaries lost the receipt from the compacted request, while the source transcript kept it.

In five pinned-LCM cases, the captured recovery hook outputs and `lcm_pack_context` did not expose the exact receipt; the pack response also contained no explicit result word. `lcm_get_session` returned the historical receipt in 8,648 UTF-8 bytes. This was a programmed retrieval sequence outside the Codex request and is not a fair product-quality or model-behavior ranking. No generic receipt adapter was implemented. See `evaluation/RESULTS.md` and the JSON outputs.
