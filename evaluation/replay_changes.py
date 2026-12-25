"""Compare local handoff contents with 0.4.3. No model or network required."""
from contextlib import closing
import importlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from constraint_relay import engine

OLD = "68189fd20a2d37a4449e66ae62c212d9dc1f0c8f"
CASES = [
  [
    "先写文档，输出成 PDF 就行。",
    "全程不要修改源代码。",
    "算了，还是用 Markdown 吧。"
  ],
  [
    "生成 CSV 报表。",
    "存档也要输出 CSV。",
    "把 CSV 改为 JSON。"
  ],
  [
    "先写方案，等我确认再执行。",
    "本地存储用 SQLite。",
    "算了，还是用 PostgreSQL 吧。"
  ],
  [
    "Do not deploy.",
    "Use React for the client.",
    "Use Redis for caching.",
    "Actually, use Vue instead."
  ],
  [
    "全程离线运行。",
    "交付格式使用 PDF。",
    "算了，还是用 Markdown 吧。",
    "继续"
  ],
  [
    "先把我们的安装指南写好。",
    "不要改测试。",
    "安装指南已经写好了，不用再做。",
    "继续补充卸载方法。"
  ]
]


def old_engine(base):
    previous = base / "prior_relay"
    previous.mkdir()
    for name in ("__init__", "assignments", "brief", "engine", "continuity", "progress"):
        f = name + ".py"
        (previous / f).write_bytes(subprocess.check_output(
            ["git", "show", OLD + ":constraint_relay/" + f], cwd=ROOT))
    sys.path.insert(0, str(base))
    return importlib.import_module("prior_relay.engine")


def replay(package, folder):
    result = []
    cases = CASES + [CASES[1][:2] + ["全程不要推送。"]
                    + [f"整理子项目 {i} 的说明。" for i in range(100)] + [CASES[1][-1]]]
    with closing(package.Ledger(folder / "ledger")) as db:
        for i, prompts in enumerate(cases, 1):
            key = folder, "codex", str(i)
            for seq, msg in enumerate(prompts, 1):
                db.record(*key, msg, str(seq))
            budget = 900 if i == len(cases) else 3600
            pack = db.preview(*key, budget).pack
            assert len(pack.text.encode()) <= budget
            turns = sorted({json.loads(line)["turn"] for line in pack.text.splitlines()
                            if line.startswith("{")})
            result.append({"case":i, "budget":budget, "sent_turns":turns, "text":pack.text})
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        before = replay(old_engine(base), base / "old")
        after = replay(engine, base / "new")
        assert {1, 2, 3, 104}.issubset(after[-1]["sent_turns"])
        print(json.dumps({"baseline":before, "current":after}, ensure_ascii=False, indent=2))
