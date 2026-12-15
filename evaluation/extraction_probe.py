"""Score frozen source-attribution cases through the real ledger extractor."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay import engine as candidate

BASE_COMMIT = "4c5298209c17b45abe38dbdf66cfed9e70f3743e"
FIXTURE = ROOT / "evaluation/fixtures/extraction_v1.json"


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def module_from_source(source: bytes, name: str):
    with tempfile.TemporaryDirectory(prefix="relay-extraction-baseline-") as folder:
        path = Path(folder) / "engine.py"
        path.write_bytes(source)
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError("could not load baseline extractor")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module


def observe(module, case: dict) -> list[list[str]]:
    with tempfile.TemporaryDirectory(prefix="relay-extraction-case-") as folder:
        ledger = module.Ledger(Path(folder) / "state")
        try:
            ledger.record(Path(folder) / "project", "codex", case["id"], case["prompt"], "event-1")
            sid = ledger.session(Path(folder) / "project", "codex", case["id"])
            _, rows, _ = ledger.candidates(sid)
            return [
                [row["slot"], row["value"], row.get("scope", "project")]
                for row in rows if row["slot"]
            ]
        finally:
            ledger.close()


def score(actual: list[list[str]], expected: list[list[str]]) -> dict:
    remaining = list(actual)
    matches = 0
    for item in expected:
        if item in remaining:
            remaining.remove(item)
            matches += 1
    return {
        "exact": actual == expected,
        "true_positive": matches,
        "false_positive": len(actual) - matches,
        "false_negative": len(expected) - matches,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "research/2026-12-16/extraction_probe_results.json")
    args = parser.parse_args()
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / "research/2026-12-16/extraction_manifest.json").read_text(encoding="utf-8"))
    fixture_hash = hashlib.sha256(json.dumps(fixture, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()
    if fixture_hash != manifest["fixture_sha256"]:
        raise ValueError("frozen fixture hash mismatch")
    baseline_source = git("show", f"{BASE_COMMIT}:constraint_relay/engine.py")
    baseline = module_from_source(baseline_source, "relay_pinned_baseline")
    cases = []
    totals = {arm: {"exact_cases": 0, "true_positive": 0, "false_positive": 0, "false_negative": 0}
              for arm in ("baseline", "candidate")}
    for case in fixture["cases"]:
        row = {"id": case["id"], "expected": case["expected"]}
        for arm, module in (("baseline", baseline), ("candidate", candidate)):
            actual = observe(module, case)
            measures = score(actual, case["expected"])
            row[arm] = {"actual": actual, **measures}
            for key in ("true_positive", "false_positive", "false_negative"):
                totals[arm][key] += measures[key]
            totals[arm]["exact_cases"] += int(measures["exact"])
        cases.append(row)
    report = {
        "schema": 1,
        "measure": "exact typed-attribution behavior through source capture and ledger selection; not model behavior",
        "fixture_sha256": fixture_hash,
        "baseline_commit": BASE_COMMIT,
        "candidate": "working tree",
        "candidate_source_sha256": {name: hashlib.sha256((ROOT / "constraint_relay" / name).read_bytes()).hexdigest() for name in ("engine.py", "assignments.py")},
        "cases": len(cases),
        "provider_calls": 0,
        "limitations": [
            fixture["kind"],
            "Author-written expectations are development assertions, not an independent or representative user corpus.",
            "A false positive/negative counts typed extraction only; quoted source text remains available in the ledger.",
        ],
        "totals": totals,
        "details": cases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(totals, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
