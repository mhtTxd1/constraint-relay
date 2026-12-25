"""Offline, paired Codex hook timings for synthetic long conversations.

    python -B -X utf8 evaluation/long_followup.py
    python -B -X utf8 evaluation/long_followup.py --sizes 64 250 1000 2047 --repeats 5

One discarded warm-up pair per cell warms filesystem caches. Every measured
event still starts the real runner in a fresh interpreter. Wall times include
startup, imports, SQLite and hook I/O. Fixture construction, copies and checks
are outside the clock. The JSON report contains no prompts or hook text.
"""
import argparse
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sqlite3
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "a69cf0e51e7e614aedc3601cf11b9367562dbf6f"
ARMS = ("v0.7.0", "current")
SIZES = (64, 250, 1000, 2047)
PYTHON = [sys.executable, "-B", "-X", "utf8", "-I", "-S"]
BUDGET, EXTRA = 3600, 512
DATABASE = "ledger.sqlite3"

# Two exact facts at turns 2 and 3. Page numbers keep the other turns
# distinct, while the shared query terms add nothing after both facts win.
# With fewer than three useful quotes, v0.7.0 must exhaust the remaining
# matches. Avoid past-tense lookup triggers and leave room in the handoff.
CASES = {
    "en": (
        'The invoice preview header label is "Balance due".',
        'The receipt preview footer label is "Paid in full".',
        "What was the invoice preview header label and what was the receipt preview footer label?",
        ("The invoice preview header always aligns with the amount column on page {n}.",),
        "Check the table layout in the next printout.",
    ),
    "zh": (
        "账单预览页眉的标题是“待付金额”。",
        "收据预览页脚的标题是“支付完成”。",
        "账单预览页眉和收据预览页脚的标题分别是什么？",
        ("第{n}页账单预览页眉与金额栏的对齐方式保持不变。",),
        "检查下一份打印稿的表格布局。",
    ),
    "mixed": (
        "The archive request timeout is 17 seconds.",
        "归档重试次数是4次。",
        "What was the archive request timeout, and 归档重试次数是多少？",
        ("The archive queue always lists batch {n} above the progress bar.",
         "第{n}个列表的列宽保持不变，时间显示在右侧。",
         "Continue.",
         "The report for build {n} is for internal review only.",
         "第{n}个弹窗的图标始终与文本左对齐。",
         "The original export for batch {n} is read-only.",
         "第{n}批的单元测试耗时{ms}毫秒。",
         "Please review the diff for module {n}.",
         "The table layout for report {n} always matches the print view.",
         "第{n}页归档表格的日期格式保持不变。"),
        "Check the next batch of records.",
    ),
}


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def environment(work):
    # Pass no inherited provider credentials, Python paths or user settings.
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}
    env.update(dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME",
                              "XDG_STATE_HOME", "TMPDIR", "TEMP", "TMP"), str(work)))
    env.update(CONSTRAINT_RELAY_HOME=str(work / "unused"), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
    return env


def snapshots(work):
    # Pin the commit itself, bypassing tags, installed packages and other
    # working trees. Freeze the checkout once, including uncommitted edits.
    result = subprocess.run(
        ["git", "archive", "--format=zip", BASELINE, "--", "constraint_relay/*.py"],
        cwd=ROOT, env=environment(work), capture_output=True, timeout=30)
    check(result.returncode == 0, "pinned v0.7.0 required in the local Git object store")
    with ZipFile(BytesIO(result.stdout)) as archive:
        check(archive.comment == BASELINE.encode(), "unexpected archive revision")
        baseline = {Path(name).name: archive.read(name) for name in archive.namelist()
                    if re.fullmatch(r"constraint_relay/[A-Za-z0-9_]+\.py", name)}
    current = {p.name: p.read_bytes() for p in (ROOT / "constraint_relay").glob("*.py")
               if p.is_file() and not p.is_symlink()}
    fingerprints = {}
    for arm, modules in zip(ARMS, (baseline, current)):
        check({"__init__.py", "runner.py", "engine.py"} <= modules.keys(), "incomplete package")
        package = work / arm / "constraint_relay"
        package.mkdir(parents=True)
        digest = sha256()
        for name, data in sorted(modules.items()):
            (package / name).write_bytes(data)
            digest.update(name.encode() + b"\0" + sha256(data).digest())
        fingerprints[arm] = digest.hexdigest()
    return fingerprints


# Only fixture generation relaxes durability. The process exits and closes
# its WAL before any trial, and each runner opens its own normal connection.
SEED = """
import json, sys
from contextlib import closing
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger

with closing(Ledger(Path.cwd() / "seed")) as ledger:
    project = str(Path.cwd())
    ledger.db.execute("PRAGMA synchronous=OFF")
    update(ledger, project, "codex", None, "assist", value="host")
    for n, body in enumerate(json.load(sys.stdin.buffer), 1):
        ledger.record(project, "codex", "bench", body, str(n), str(n))
"""


def seed(package, project, history, timeout):
    project.mkdir()
    child = subprocess.run([*PYTHON, "-c", SEED, str(package)], cwd=project,
                           input=json.dumps(history).encode(), env=environment(project),
                           capture_output=True, timeout=timeout)
    check(not (child.returncode or child.stderr or child.stdout), "fixture creation failed")
    with closing(reader(project / "seed")) as db:
        rows = db.execute("SELECT seq,body FROM sources ORDER BY seq")
        check(list(rows) == list(enumerate(history, 1)), "fixture capture mismatch")


def reader(home):
    return sqlite3.connect((home / DATABASE).as_uri() + "?mode=ro", uri=True)


def clone(source, dest):
    # SQLite backup includes committed WAL pages. Never reset or reuse a
    # consumed delivery, even between the two submit paths in one trial.
    dest.mkdir()
    with closing(reader(source)) as db, closing(sqlite3.connect(dest / DATABASE)) as target:
        db.backup(target)


def hook(package, project, home, event, timeout, **payload):
    command = [*PYTHON, str(package / "constraint_relay" / "runner.py"),
               "--home", str(home), "hook", "--agent", "codex", "--event", event,
               "--budget", str(BUDGET)]
    data = json.dumps(dict(cwd=str(project), session_id="bench", **payload)).encode()
    env = environment(project)
    start = perf_counter_ns()
    child = subprocess.run(command, cwd=project, env=env, input=data,
                           capture_output=True, timeout=timeout)
    elapsed = (perf_counter_ns() - start) / 1_000_000
    check(not child.returncode and not child.stderr, f"{event} runner failed")
    if not child.stdout:
        return elapsed, ""
    result = json.loads(child.stdout)
    out = result["hookSpecificOutput"]
    check(set(result) == {"hookSpecificOutput"} and set(out) == {"hookEventName", "additionalContext"}
          and out["hookEventName"] == event and out["additionalContext"], "invalid hook output")
    return elapsed, out["additionalContext"]


def check_handoff(home, history, text):
    size = len(text.encode())
    with closing(reader(home)) as db:
        deliveries = db.execute("SELECT seq,event,bytes,coverage FROM deliveries").fetchall()
        check(len(deliveries) == 1 and deliveries[0][:3] == (len(history), "compact", size),
              "missing or inconsistent compaction receipt")
        coverage = json.loads(deliveries[0][3])
    assist = coverage["assist"]
    used = assist["added_bytes"]
    check(assist["base_budget"] == BUDGET and assist["limit"] == EXTRA
          and 0 <= used <= EXTRA and 0 < size <= BUDGET + used, "invalid handoff budget")
    rows = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
    spans = coverage["spans"]
    check(0 < len(rows) == coverage["selected"] == len(spans), "handoff quote count mismatch")
    for row, (turn, start, stop) in zip(rows, spans):
        check(1 <= turn <= len(history) and turn not in (2, 3) and row["turn"] == turn,
              "target already prepared or invalid handoff turn")
        source = history[turn - 1]
        check(0 <= start < stop <= len(source) and row["quote"] == source[start:stop],
              "handoff quote mismatch")
    return dict(handoff_bytes=size, handoff_quotes=len(rows), handoff_extra_bytes=used)


def check_submit(home, history, prompt, text, phase, checks):
    seq = len(history) + 1
    with closing(reader(home)) as db:
        check(db.execute("SELECT count(*) FROM sources").fetchone()[0] == seq
              and db.execute("SELECT body FROM sources WHERE seq=?", (seq,)).fetchone() == (prompt,),
              "submit not recorded exactly once")
        check(db.execute("SELECT count(*) FROM deliveries").fetchone() == (1,), "unexpected handoff")
        reads = db.execute("SELECT question,turns,bytes FROM assist_reads").fetchall()
    if phase == "quiet":
        check(not text and not reads, "ordinary submit produced extra output or used assist")
        checks["quiet_bytes"] = 0
        return
    size = len(text.encode())
    check(0 < size <= EXTRA - checks["handoff_extra_bytes"], "missing or over-budget follow-up")
    lines = text.splitlines()
    check(lines[0].startswith("[Possible matches"), "unexpected follow-up framing")
    rows = [json.loads(line) for line in lines[1:]]
    check(rows == [dict(turn=n, quote=history[n - 1]) for n in (2, 3)],
          "expected exactly the two omitted facts in source order")
    check(len(reads) == 1 and reads[0][0] == seq and json.loads(reads[0][1]) == [2, 3]
          and reads[0][2] == size, "follow-up receipt mismatch")
    checks.update(followup_bytes=size, followup_quotes=len(rows))


def pair(work, cell, order, history, question, ordinary, timeout):
    # Interleave versions within each phase. Both submits are the very first
    # turn after the same compact, including at the 2047 + 1 source boundary.
    timings = {arm: {} for arm in order}
    checks = {}
    with TemporaryDirectory(dir=cell) as folder:
        for phase, prompt in (("handoff", None), ("quiet", ordinary), ("followup", question)):
            for arm in order:
                project = cell / arm
                compact = Path(folder) / (arm + "-compact")
                home = Path(folder) / (arm + "-quiet") if phase == "quiet" else compact
                if phase == "handoff":
                    clone(project / "seed", home)
                    elapsed, text = hook(work / arm, project, home, "SessionStart", timeout,
                                         source="compact")
                    checks[arm] = check_handoff(home, history, text)
                else:
                    if phase == "quiet":
                        clone(compact, home)
                    elapsed, text = hook(work / arm, project, home, "UserPromptSubmit", timeout,
                                         prompt=prompt, turn_id="submit")
                    check_submit(home, history, prompt, text, phase, checks[arm])
                timings[arm][phase] = elapsed
    return timings, checks


def summary(values):
    result = dict(median_ms=round(median(values), 3), samples_ms=[round(x, 3) for x in values])
    if len(values) >= 20:
        result["p95_ms"] = round(sorted(values)[(95 * len(values) - 1) // 100], 3)
    return result


def measure(work, cell, case, size, index, args):
    first, second, question, templates, ordinary = CASES[case]
    history = [templates[i % len(templates)].format(n=i + 1, ms=100 + (i + 1) % 97)
               for i in range(size)]
    history[1:3] = [first, second]
    for arm in ARMS:
        seed(work / arm, cell / arm, history, args.timeout)
    samples = []
    for i in range(args.repeats + 1):
        order = ARMS if (index + i) % 2 else ARMS[::-1]
        times, checks = pair(work, cell, order, history, question, ordinary, args.timeout)
        if i == 0:
            expected = checks
        else:
            check(checks == expected, "inconsistent outputs across repetitions")
            samples.append(times)
    metrics = {}
    for phase in ("handoff", "quiet", "followup"):
        a, b = ([sample[arm][phase] for sample in samples] for arm in ARMS)
        metrics[phase] = {
            ARMS[0]: summary(a), ARMS[1]: summary(b),
            "median_paired_speedup": round(median(x / y for x, y in zip(a, b)), 4),
        }
    return dict(case=case, turns=size, first_measured=ARMS[index % 2],
                checks=expected, timings=metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sizes", type=int, nargs="+", choices=SIZES, default=SIZES[:2],
                        help="Pre-compaction turn counts (default 64 250)")
    parser.add_argument("--cases", nargs="+", choices=CASES, default=tuple(CASES))
    parser.add_argument("--repeats", type=int, default=3, help="Measured pairs per cell (1..50, default 3)")
    parser.add_argument("--timeout", type=int, default=60, help="Seconds per child process (1..300)")
    parser.add_argument("--tmpdir", type=Path, help="Existing parent directory for disposable files")
    args = parser.parse_args()
    if not 1 <= args.repeats <= 50 or not 1 <= args.timeout <= 300:
        parser.error("use 1..50 repeats and a 1..300 second timeout")
    if len(set(args.sizes)) != len(args.sizes) or len(set(args.cases)) != len(args.cases):
        parser.error("duplicate cases or sizes")
    results = []
    with TemporaryDirectory(prefix="relay-long-", dir=args.tmpdir) as folder:
        work = Path(folder).resolve()
        fingerprints = snapshots(work)
        for size in args.sizes:
            for case in args.cases:
                with TemporaryDirectory(dir=work) as cell:
                    results.append(measure(work, Path(cell), case, size, len(results), args))
    report = dict(baseline_commit=BASELINE, package_sha256=fingerprints,
                  python=sys.version.split()[0], sqlite=sqlite3.sqlite_version, platform=sys.platform,
                  mode="cold Codex runner, host assist", budget_bytes=BUDGET, extra_bytes=EXTRA,
                  warmup_pairs=1, measured_pairs=args.repeats, order="alternating per pair",
                  speedup="v0.7.0 ms / current ms", percentile="nearest rank if n >= 20",
                  results=results)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
