"""Frozen source-level review. No external models or dependency installs."""
import argparse
import importlib
import http.client
import threading
import json
import math
from pathlib import Path
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from constraint_relay import engine
from constraint_relay.continuity import CONTINUE

OLD = "818496e341260f4c047138c056ee2805b71426d5"
CASES = json.loads((ROOT / "evaluation/fixtures/review_cases.json").read_text("utf-8"))


def old_module(folder):
    package = folder / "relay_original"
    package.mkdir()
    for name in ("__init__", "assignments", "continuity", "engine", "brief", "cli",
                 "hooks", "installer", "dashboard", "__main__"):
        content = subprocess.check_output(["git", "show", OLD + ":constraint_relay/" + name + ".py"], cwd=ROOT)
        (package / (name + ".py")).write_bytes(content)
    sys.path.insert(0, str(folder))
    return importlib.import_module("relay_original.engine")


def replay(case, count=None):
    # Simple competitor: latest complete non-continuation prompts that fit, original order.
    out = {}
    space = case.get("budget", 3600)
    for i in reversed(range(len(case["messages"]))):
        msg = case["messages"][i]
        if CONTINUE.fullmatch(msg):
            continue
        size = len(msg.encode()) + 1
        if size <= space:
            out[i + 1] = msg
            space -= size
            if count and len(out) == count:
                break
    return out


def score(case, rows, paused=()):
    missing = [n for n in case["keep"] if rows.get(n) != case["messages"][n - 1]]
    stale = sorted(set(rows).intersection(case["drop"]))
    if case.get("resume") in paused:
        stale.append("still-paused")
    return {"missing": missing, "stale": stale}


def review(module, base):
    outcomes = {}
    with closing(module.Ledger(base / "state")) as db:
        for c in CASES:
            key = (base, "codex", c["id"])
            for i, t in enumerate(c["messages"]):
                db.record(*key, t, str(i), str(i))
            view = db.preview(*key, c.get("budget", 3600))
            rows, paused = {}, []
            for r in view.rows:
                if r["included"]:
                    n = r["seq"]
                    rows[n] = rows.get(n, "") + r["body"]
                    if r.get("paused_by"):
                        paused.append(n)
            outcomes[c["id"]] = score(c, rows, paused)
    return outcomes


def summary(outcomes):
    failed = {k: v for k, v in outcomes.items() if any(v.values())}
    return {"passed": len(outcomes)-len(failed), "total": len(outcomes),
            "missing_cases": sum(bool(v["missing"]) for v in failed.values()),
            "stale_cases": sum(bool(v["stale"]) for v in failed.values()), "errors": failed}


def distribution(samples):
    return {"median_ms": round(statistics.median(samples), 5),
            "p95_ms": round(sorted(samples)[math.ceil(.95 * len(samples))-1], 5)}


def measure(fn):
    start = time.perf_counter_ns()
    result = fn()
    return result, (time.perf_counter_ns() - start) / 1_000_000


def refresh(module, base, state, key):
    """Full localhost POST time, including JSON decoding, excluding browser layout."""
    dashboard = importlib.import_module(module.__package__ + ".dashboard")
    ws = dashboard.Workspace(base, state, "codex", 3600)
    httpd = dashboard.server(ws, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    headers = {"Origin": "http://" + httpd.authority, "X-Relay": httpd.key}

    client = http.client.HTTPConnection(httpd.authority, timeout=15)

    def get(revision):
        client.request("POST", "/api", json.dumps(dict(session=key[2], revision=revision)), headers)
        response = client.getresponse()
        assert response.status == 200
        body = response.read()
        return json.loads(body), len(body)

    try:
        (first, length), initial = measure(lambda: get(None))
        revision = first.get("revision")
        times = []
        for _ in range(20):
            (reply, size), ms = measure(lambda: get(revision))
            assert reply == first or (revision and reply.get("unchanged") and reply["revision"] == revision)
            times.append(ms)
        return dict(initial_ms=round(initial, 3), first_bytes=length, refresh_bytes=size, **distribution(times))
    finally:
        client.close()
        httpd.shutdown()
        httpd.server_close()


def timing(old, base, count):
    # Both versions read the very same rows, prepared once outside timed regions.
    state = base / "time"
    key = (base, "codex", f"bench-{count}")
    with closing(old.Ledger(state)) as a:
        sid = a.session(*key, create=True)
        a.db.execute("BEGIN")
        for i in range(1, count+1):
            text = f"为模块 {i} 添加导出示例并保留已有的格式约束。"
            cur = a.db.execute("INSERT INTO sources(session_id,seq,event_key,body,digest,created) "
                               "VALUES(?,?,?,?,?,?)", (sid, i, str(i), text,
                               engine.hashlib.sha256(text.encode()).hexdigest(), i))
            a.db.execute("INSERT INTO snippets(source_id,start,stop,body,kind,turn_only) VALUES(?,?,?,?,?,0)",
                         (cur.lastrowid, 0, len(text), text, "request"))
        a.db.execute("COMMIT")
        with closing(engine.Ledger(state)) as b:
            samples = {"old": [], "current": []}
            for i in range(53):
                n = (i * 7919) % count + 1
                runs = [("old", a), ("current", b)]
                results = []
                for label, db in (reversed(runs) if i % 2 else runs):
                    result, ms = measure(lambda: db.recall(*key, turn=n))
                    results.append(result)
                    if i >= 3:
                        samples[label].append(ms)
                assert results[0] == results[1] and results[0]["sources"][0]["seq"] == n
            result = {k: distribution(v) for k, v in samples.items()}
            result["ratio_of_medians"] = round(statistics.median(samples["old"]) /
                                                statistics.median(samples["current"]), 2)
            # Include interpreter startup as a separate practical control.
            cold = {"old": [], "current": []}
            for i in range(10):
                for name in (reversed(cold) if i % 2 else cold):
                    package = "relay_original" if name == "old" else "constraint_relay"
                    cmd = [sys.executable, "-B", "-X", "utf8", "-m", package, "--home", str(state),
                           "recall", "--project", str(base), "--agent", "codex", "--session", key[2],
                           "--turn", str(i+1)]
                    raw, ms = measure(lambda: subprocess.check_output(cmd, cwd=base if name == "old" else ROOT))
                    assert json.loads(raw)["sources"][0]["seq"] == i+1
                    cold[name].append(ms)
            result["cli"] = {k: distribution(v) for k, v in cold.items()}
            result["localhost"] = {label: refresh(mod, base, state, key)
                                   for label, mod in (("old", old), ("current", engine))}
            return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="review-") as name:
        base = Path(name)
        old = old_module(base)
        output = {"old_revision": OLD, "os": platform.system(), "python": platform.python_version(),
                  "sqlite": sqlite3.sqlite_version, "old": summary(review(old, base / "old")),
                  "current": summary(review(engine, base / "new"))}
        for label, limit in (("latest", 1), ("replay", None)):
            output[label] = summary({c["id"]: score(c, replay(c, limit)) for c in CASES})
        if args.bench:
            output["turn_lookup"] = {n: timing(old, base, n) for n in (1000, 10000)}
        print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
