# Next hypothesis: stale recovery rather than missing recovery

Status: the first native Codex skill gate did not reproduce stale replay, and the follow-up execution-evidence probe has since completed without justifying an adapter. This plan is superseded by the current next-candidate decision in `PLAN.md`. It is not a preregistered benchmark or an independent holdout.

## Candidate and prior art

User reports motivate two mechanisms worth separating: replaying an old authoritative source after that file changes, and replaying an old execution claim after relevant state changes. These can cause wrong continuation even when every old detail is retained. The reported symptoms do not prove compaction caused them.

Plain checkpoint storage is already served by context-checkpoint and other tools. StateM explicitly describes receipt identity, relevant mutation invalidation and fresh checks. A new product must show a useful automatic integration advantage over native recovery plus direct revalidation and an actual existing implementation, including setup/interruptions. A hash, timestamp, state machine or fresh-looking note alone is insufficient.

## Isolated native-host gate

Before implementing another recovery adapter, use a temporary Git project, temporary agent profile and scripted local provider. Observe actual host requests and paired compact events. Never change the everyday profile or repeat paid model calls. Claude Code is not installed on the current test path; do not invent a Claude runtime result from its issue report or extrapolate Codex behavior to it.

Freeze these observations before writing a candidate:

1. Unchanged invoked source: record exact bytes/identity before and after compaction, duplicates and added context.
2. Changed invoked source: keep both versions, edit through the documented user-authorized fixture, and observe which exact snapshot the host actually replays. A changed source does not grant authority over higher-priority user or host instructions.
3. Removed/unavailable source: report unavailability instead of silently treating missing content as a replacement permission.
4. Successful check, unchanged files: inspect whether execution identity/results survive recovery and whether native continuation unnecessarily repeats the check.
5. Successful check followed by relevant mutation: keep the historical result but distinguish it from current verification.
6. Unrelated change: measure unnecessary invalidation/rechecks, not just detection sensitivity.
7. Live and completed temporary processes: distinguish a job handle, an execution attempt and confirmed completion. No external side effects or services are used.

Native request inspection proves what the host delivered, not what a real model follows. Scripted continuations can prove deterministic action effects only if the same inputs and observations drive every arm. They cannot be scored as model task success. If native behavior already handles the case, retain that negative result and reject the proposed integration gap.

## Comparison contract

Use the same sources, edits, commands, compact points and action outcomes for all arms. Include native recovery, direct current-source/evidence revalidation and a pinned runnable overlapping implementation. Document any manual annotations, rule authorship or setup; never quietly give the candidate privileged labels. Untested tools have no score.

Score valid continuation, stale instructions acted upon, stale success claims, duplicate completed work, missed relevant changes, needless invalidations, unavailable observations, context bytes, runtime, setup and user interventions. Keep all failures in the denominator. Separate development examples from independently supplied cases. Do not retune against a public score and call the same cases held out.

If a concrete cost-effective user-visible advantage is not demonstrated, reject the candidate and continue elsewhere. Current evidence establishes no breakthrough.

## First native gate: no Codex stale-skill gap reproduced

The isolated Codex 0.177.4 probe ran an unchanged source control, a changed source, and a changed source plus forced skill-registry reload. All three observed an initial skill invocation and paired manual PreCompact/PostCompact plus SessionStart(compact). In every ordinary continuation, neither exact skill-body marker appeared. Explicit reinvocation read the current file: V1 in the unchanged control and V2 in both changed cases, without needing a registry reload.

This fixture therefore does not reproduce the reported Claude stale-skill behavior in Codex, and direct native reinvocation already obtains the fresh source. It does not justify a new automatic refresh adapter. The summary provider intentionally returns fixed WIRE_OK; marker absence or reappearance is host-request evidence only. It is not model obedience, semantic memory loss or a general guarantee about native skill freshness. Claude remains untested. The subsequent execution-evidence probe is recorded separately in `EXECUTION_EVIDENCE_PROTOCOL.md`; it also did not justify a product defense.
