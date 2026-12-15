"""Run pinned upstream code with a controlled backend; no model/provider calls."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay.dependency_guard import Record, repair_selection


def git_blob(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def run(source: Path, node: str) -> dict:
    manifest = json.loads((ROOT / "research/2026-12-16/sources.json").read_text(encoding="utf-8"))
    lock = manifest["jev_probe"]
    source_hashes = []
    for item in lock["files"]:
        data = (source / item["path"]).read_bytes()
        if git_blob(data) != item["blob_sha"]:
            raise ValueError("upstream source differs from pinned blob: " + item["path"])
        source_hashes.append({**item, "sha256": hashlib.sha256(data).hexdigest()})
    proc = subprocess.run([node, str(ROOT / "evaluation/jev_dependency_probe.mjs"), str(source.resolve())],
                          cwd=ROOT, check=True, capture_output=True, text=True, timeout=30)
    scenarios = json.loads(proc.stdout)["scenarios"]
    for case in scenarios:
        rows = [Record(r["id"], r["text"], r["score"], tuple(r["requires"]), r["pinned"]) for r in case["catalog"]]
        fixed = repair_selection(rows, case["requested"], case["budget"])
        case["guarded"] = {"selected_ids": [r.id for r in fixed.records], "content_bytes": fixed.content_bytes,
                           "status": fixed.status, "omitted_roots": list(fixed.omitted_roots)}
        for name in ("baseline", "guarded"):
            arm = case[name]
            ids = set(arm["selected_ids"])
            arm["orphan_result"] = str(case["result_index"]) in ids and "0" not in ids
            arm["complete_pair"] = str(case["result_index"]) in ids and "0" in ids
            arm["within_content_budget"] = arm["content_bytes"] <= case["budget"]
        case["pair_feasible_with_all_pins"] = case["budget"] >= case["minimum_complete_pair_bytes"]
    feasible = [case for case in scenarios if case["pair_feasible_with_all_pins"]]
    summary = {"cases": len(scenarios), "feasible_pair_cases": len(feasible)}
    for arm in ("baseline", "guarded"):
        summary[arm] = {
            "orphan_results": sum(case[arm]["orphan_result"] for case in scenarios),
            "complete_pairs_on_feasible_cases": sum(case[arm]["complete_pair"] for case in feasible),
            "budget_violations": sum(not case[arm]["within_content_budget"] for case in scenarios),
            "unavailable": sum(case[arm]["status"].startswith("unavailable") for case in scenarios),
        }
    return {"schema": 1, "date": "2026-12-16", "upstream_repository": "0x7067/claude-jev",
            "upstream_commit": lock["commit"], "source_hashes": source_hashes, "provider_calls": 0,
            "measure": "controlled selector mechanism; development cases, not agent/model task accuracy",
            "budget_unit": "sum of source-content UTF-8 bytes; excludes host/JSON framing; ASCII fixtures equal upstream character cost",
            "summary": summary, "cases": scenarios}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--source-dir", type=Path, help="local directory containing the pinned upstream files")
    source.add_argument("--download", action="store_true", help="GET only five pinned raw GitHub files into a temporary directory")
    parser.add_argument("--node", default="node", help="Node 24 or newer executable")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="constraint-relay-upstream-") as folder:
        location = args.source_dir or Path(folder)
        if args.download:
            manifest = json.loads((ROOT / "research/2026-12-16/sources.json").read_text(encoding="utf-8"))["jev_probe"]
            for item in manifest["files"]:
                url = "https://raw.githubusercontent.com/0x7067/claude-jev/" + manifest["commit"] + "/" + item["path"]
                with urllib.request.urlopen(url, timeout=30) as response:
                    data = response.read(200_001)
                if len(data) > 200_000 or git_blob(data) != item["blob_sha"]:
                    raise ValueError("downloaded source differs from pinned blob: " + item["path"])
                target = location / item["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        report = run(location, args.node)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
