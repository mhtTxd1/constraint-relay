# Pilot results — 2026-12-15

This pilot separates persistence, literal evidence presence, host delivery, and model behavior. It tests the first three. Results use six synthetic cases and one local machine.

## Structural tests

22 standard-library tests pass. They cover source spans, corrections and turn-only scope, ambiguous input, quote/code filtering, explicit fenced commands, known-secret patterns, project/session isolation, retries, concurrent writes and database initialization, malformed input, locked-database fail-open, restart hydration, logical deletion, installer preservation and idempotency, and hook payloads. Python compileall passes; runtime dependencies are from the standard library.

## Literal evidence comparison

The six fixed cases are in cases.json. Each arm uses the same case summary and latest request, changing only the historical material.

| Arm | Historical context | Required evidence literally present |
| --- | --- | ---: |
| A | Summary only | 1/6 |
| B | Summary plus two latest old user messages | 1/6 |
| C | Summary plus Constraint Relay excerpts | 6/6 |
| D | Summary plus complete synthetic history | 6/6 |

This checks literal evidence strings, not answer quality. Constraint Relay history averaged 326 UTF-8 bytes; complete short histories averaged 214 bytes. On these short examples, pack framing costs more than full history. No token-saving advantage is established. Inputs and measurements are in contexts.json and evidence_presence.json, including the source-case hash.

## Codex resume delivery

The probe used Codex CLI 0.177.4, a local scripted Responses API server, isolated temporary CODEX_HOME, and a temporary Git project. It made an initial turn and resumed it. The captured loopback model request contained the synthetic saved marker and one Constraint Relay context block; the scripted model returned WIRE_OK.

This confirms resume delivery only. A real compact event was not exercised, and the probe does not test real-model compliance. Claude Code has not been run live. See codex_wiring.json.

Twenty separate hook-process invocations measured median 80.60 ms and P95 88.00 ms on this Windows machine. A restored sample was 200 UTF-8 bytes. These include interpreter startup and are not performance guarantees.

## Exploratory real-model smoke test

One run per arm used the locally configured Codex model on six synthetic questions without requesting tools. Exact matches were A 2/6, B 2/6, C 6/6, D 6/6; no tool events occurred. This single run was not blinded or statistical and used an earlier context wording, so it is not a result for the final prompt. Provider-specific responses are not included here.

## Not established

- Real Codex compact delivery and live Claude Code integration.
- Repeated model trials, independent user tasks, or comparisons with existing tools.
- Fewer real user mistakes or reliable model compliance.
- A unique product gap; several tools already overlap with memory and compaction recovery.

Treat this as a local alpha. Continue only if repeated paired compaction/resume tests beat native behavior and existing tools without raising stale-context or mistaken-action rates. See RESEARCH.md for related work and the decision gate.
