"""Optional local execution of the 0.8 coding submissions.

Inspect the archived solution text before running. A child interpreter with a
timeout is not a security sandbox. The default scorer only reads archived JSON.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coding_tasks import FOLDER, build, cases, digest, matches, read, split_solutions

# Pin the previously reviewed submissions independently of the outputs.
REVIEWED = {
    "short": "84545cfb1e0da2f97fc912a8810cfda476f0fc17f5de0ca71d6cdc296d6501eb",
    "long": "eca58d83e7384c5ab2ae78d5d5e8edfcea708d1cce7371c9e30c1d6f6f037096",
}
RUN = """
import json, sys
source, inputs = json.loads(sys.stdin.buffer.read())
outputs = []
for data in inputs:
    namespace = {}
    try:
        exec(compile(source, "<archived solve>", "exec"), namespace)
        value = namespace["solve"](data)
        outputs.append({"value": json.loads(json.dumps(value, allow_nan=False))})
    except Exception as exc:
        outputs.append({"error": type(exc).__name__})
print(json.dumps(outputs))
"""


def submissions(folder):
    sources = {str(i): split_solutions(folder / "solutions" / f"{i}.txt") for i in range(1, 9)}
    encoded = json.dumps(sources, sort_keys=True, separators=(",", ":")).encode("ascii")
    key = "short" if folder == FOLDER else "long"
    if sha256(encoded).hexdigest() != REVIEWED[key]:
        raise ValueError("The submission set differs from the archived exercise")
    return sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--long", action="store_true", help="Use the second exercise")
    args = parser.parse_args()
    folder = FOLDER / "long" if args.long else FOLDER
    sources = submissions(folder)
    tasks = cases(folder)
    expected = read(folder / "outputs.json")
    manifest, _ = build(args.long)
    if read(folder / "manifest.json") != manifest:
        raise ValueError("The assigned tasks changed")

    count = examples = 0
    with TemporaryDirectory(prefix="relay-code-") as work:
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE")}
        env.update(TEMP=work, TMP=work, HOME=work, USERPROFILE=work)
        for worker, entries in manifest["workers"].items():
            for e in entries:
                code = sources[worker][e["item"]]
                inputs = [r["input"] for r in tasks[e["task"]]["checks"]]
                result = expected[worker][str(e["item"])]
                if digest(code) != result["sha256"]:
                    raise ValueError("An archived source hash changed")
                cmd = [sys.executable, "-IBS", "-X", "utf8", "-c", RUN]
                data = json.dumps([code, inputs]).encode("ascii")
                outputs = subprocess.check_output(cmd, input=data, cwd=work, env=env, timeout=8)
                if not matches(json.loads(outputs), result["outputs"]):
                    raise ValueError(f"Output mismatch for writer {worker}, item {e['item']}")
                count += 1
                examples += len(inputs)
    print(f"Reproduced archived outputs for {count} implementations over {examples} example runs.")


if __name__ == "__main__":
    main()
