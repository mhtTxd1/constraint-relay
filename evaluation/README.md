# Reproducing the evidence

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
