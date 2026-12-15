"""Compare scoped package-rule recovery with the pinned pre-change implementation."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay import engine as current_engine

BASE_COMMIT = "c98cf0232e5a88c0e1ad9f6c6f95775377c8978e"
BASE_BLOB = "445c2c3cdbb1c1033c7643d51d5fe4b053300c00"

CASES = {
    "disjoint_directories": [
        "Use npm from now on for backend/.",
        "Use pnpm instead of npm for frontend/.",
    ],
    "project_default_then_directory_override": [
        "Use npm from now on for this project.",
        "Use pnpm instead of npm for backend/.",
    ],
    "later_project_rule_shadows_older_directories": [
        "Use npm from now on for backend/.",
        "Use pnpm from now on for frontend/.",
        "Use yarn instead of npm for this project.",
    ],
    "ambiguous_compound_scope": [
        "Use npm for backend/ and the mobile app, except during migration."
    ],
}


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True,
                          capture_output=True).stdout


def load_baseline():
    actual_blob = git("rev-parse", f"{BASE_COMMIT}:constraint_relay/engine.py").decode().strip()
    if actual_blob != BASE_BLOB:
        raise ValueError("baseline engine blob does not match the pinned revision")
    source = git("show", f"{BASE_COMMIT}:constraint_relay/engine.py")
    if hashlib.sha1(b"blob " + str(len(source)).encode() + b"\0" + source).hexdigest() != BASE_BLOB:
        raise ValueError("baseline engine contents failed Git blob verification")
    with tempfile.TemporaryDirectory(prefix="constraint-relay-baseline-") as folder:
        path = Path(folder) / "baseline_engine.py"
        path.write_bytes(source)
        spec = importlib.util.spec_from_file_location("constraint_relay_baseline_engine", path)
        if spec is None or spec.loader is None:
            raise RuntimeError("could not load pinned baseline")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module


def observe(engine, case_id: str, prompts: list[str]) -> dict:
    with tempfile.TemporaryDirectory(prefix="constraint-relay-scope-probe-") as folder:
        home = Path(folder) / "state"
        project = Path(folder) / "project"
        project.mkdir()
        ledger = engine.Ledger(home)
        try:
            for index, prompt in enumerate(prompts):
                ledger.record(project, "codex", case_id, prompt, f"{case_id}-{index}")
            pack = ledger.pack(project, "codex", case_id)
            rows = [json.loads(line) for line in pack.text.splitlines() if line.startswith("{")]
            assignments = [
                {"value": row["assignment"]["package_manager"],
                 "scope": row.get("applies_to", "project"), "quote": row["quote"]}
                for row in rows if "package_manager" in row.get("assignment", {})
            ]
            return {"assignments": assignments, "source_content_bytes": pack.byte_count,
                    "pack": pack.text}
        finally:
            ledger.close()


def main() -> None:
    baseline_engine = load_baseline()
    cases = {}
    for case_id, prompts in CASES.items():
        before = observe(baseline_engine, case_id, prompts)
        after = observe(current_engine, case_id, prompts)
        cases[case_id] = {"prompts": prompts, "baseline": before, "scoped": after}
    assert [x["value"] for x in cases["disjoint_directories"]["baseline"]["assignments"]] == ["pnpm"]
    assert {(x["value"], x["scope"]) for x in cases["disjoint_directories"]["scoped"]["assignments"]} == {
        ("npm", "backend/"), ("pnpm", "frontend/")}
    assert len(cases["project_default_then_directory_override"]["scoped"]["assignments"]) == 2
    assert [x["value"] for x in cases["later_project_rule_shadows_older_directories"]["scoped"]["assignments"]] == ["yarn"]
    assert cases["ambiguous_compound_scope"]["scoped"]["assignments"] == []
    report = {
        "schema": 1,
        "date": "2026-12-16",
        "measure": "behavior comparison of local recovery packs on four development cases; no model calls",
        "baseline": {"commit": BASE_COMMIT, "engine_git_blob": BASE_BLOB},
        "scoped_implementation": "current working tree",
        "provider_calls": 0,
        "limitations": [
            "Cases were written after identifying a global-slot failure and are development cases, not a held-out benchmark.",
            "This compares two revisions of Constraint Relay, not a head-to-head run of other products.",
            "Pack bytes are source/context bytes, not tokens, provider cost, or evidence of model compliance.",
            "Only explicit simple relative package-manager scopes are structured; ambiguous phrases remain quotations.",
        ],
        "cases": cases,
    }
    output = ROOT / "research/2026-12-16/scoped_revision_probe_results.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: {arm: {"assignments": data[arm]["assignments"],
                                      "source_content_bytes": data[arm]["source_content_bytes"]}
                           for arm in ("baseline", "scoped")}
                      for key, data in cases.items()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
