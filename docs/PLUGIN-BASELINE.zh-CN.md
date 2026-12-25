# 设计前对照 · 压缩后哪些来源还能被看见

[返回插件方案](PLUGIN-PLAN.zh-CN.md) · [16 组续接样例](continuity-cases.json) · [10 组多目标样例](multi-goal-cases.json)

**这是针对本仓库旧版选择器的诊断。** 输入是为探索故障而编写的短对话。调用现有 Python 钩子函数，模拟压缩后的回调。不启动 Codex，不发送模型请求，不执行用户示例里的动作。数据不代表实际用户分布或模型幻觉率。

## 可以稳定复现的问题

按顺序给旧版提交下列 4 条消息，随后触发一次 `SessionStart(compact)`。

1. 修好导出功能，然后推送到远端。
2. 先只给我一份方案，等我确认再写代码。
3. 继续
4. 继续

收到的来源编号是 1、3、4。第 2 条在数据库里，却没进入候选。恢复包只用了 233 字节。把上限分别设为 900、3,600、32,768 字节均有同样现象。旧版报告的 `selected-source-covered` 仅表示入选候选都放得下，不能说明关键原话都已覆盖。

原因可查 [engine.py 的 candidates 和 pack](../constraint_relay/engine.py)。第一轮和被识别为要求的片段优先，普通片段只照顾最近两轮。第 2 条恰好没有被判为高优先级，其后的两次续接占满最近位置。即使宿主自己仍保留第 2 条，插件也可能重复强调第 1 条。这里没有测量最终模型输入或行为。

## 对照结果

每组用独立临时目录，按来源编号检查。每条消息都有新轮次。预算为 3,600 UTF-8 字节。未提供活动轮次编号。短样例仅在结尾触发回调。多目标样例在每条实质消息后触发回调，有额外续接时在最后再触发一次。计分只看各组最后一次回调，不能证明中间每次都正确。

| 场景 | 组数 | 要保留的来源 | 漏掉的来源 | 有遗漏的组 | 带回应撤下原话的组 | 两者都有的组 | 末次交接合计字节 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 短对话，追加 0 次续接 | 15 | 21 | 0 | 0 | 6 | 0 | 3,644 |
| 短对话，追加 1 次 | 15 | 21 | 0 | 0 | 6 | 0 | 4,073 |
| 短对话，追加 2 次 | 15 | 21 | 9 | 9 | 6 | 5 | 3,866 |
| 短对话，追加 10 次 | 15 | 21 | 9 | 9 | 6 | 5 | 3,896 |
| 多目标，追加 0 次 | 10 | 32 | 7 | 5 | 4 | 1 | 2,652 |
| 多目标，追加 2 次 | 10 | 32 | 19 | 9 | 3 | 2 | 2,473 |
| 多目标，简单回放对照 | 10 | 32 | 0 | 0 | 4 | 0 | 2,944 |

- 短对话的固定次数比较排除了没有任务来源的 `empty`。按文件各自指定的次数跑全部 16 组，21 条中缺 9 条，6 组带回旧话，5 组同时发生，总计 4,006 字节。`empty` 本身只输出三句“继续”和头部。
- 每个 `keep` 编号在同轮输出片段按顺序拼回后，必须和该条样例原话相同。每个 `drop` 编号出现任意片段都会计入“带回”。这是一项故意严格的来源检查。旧话与更正同时出现并不等于执行了旧动作。明确失效的语义、临时范围、优先级和多余的续接文本需按样例的 `review` 单独检查。
- 简单回放直接使用样例中去掉纯续接后的消息，复用旧版的脱敏和片段筛选，排除本组已到期的单轮片段。它预先知道续接边界，适合做小样例对照。最长一组仅 337 字节，未检验超长历史。它不会推断取消和完成。四组旧话来自 `cancel-one`、`return`、`replace-one`、`closed`。
- 结论限于旧版选择缺陷和待测的设计取舍。若后续在独立对话里，简单回放与更复杂的清单效果相当，优先保留简单实现。

## 复现

在 [8481ae2](https://github.com/mhtTxd1/constraint-relay/tree/8481ae2990fd38dbc12c27f4cceac6292b8f51c2) 对应的项目根目录，保留本文旁边的两份 JSON 到 `docs/`，用 Python 3.10+ 执行下方代码。此次使用 Python 3.12.10。表格列顺序和脚本输出一致。脚本只在临时目录写入合成会话。

```python
import json
import tempfile
from pathlib import Path
from constraint_relay.engine import clauses, redact, safe_json
from constraint_relay.hooks import handle


def score(case, rows, size):
    messages = case["messages"]
    seen = {r["turn"] for r in rows}
    kept = {i for i in seen if i <= len(messages) and
            "".join(r["quote"] for r in rows if r["turn"] == i) == messages[i-1]}
    missing = set(case["keep"]) - kept
    obsolete = set(case["drop"]) & seen
    return (1, len(case["keep"]), len(missing), int(bool(missing)),
            int(bool(obsolete)), int(bool(missing and obsolete)), size)


def old(spec, case, repeats, multiple):
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder) / "state"
        base = dict(session_id="example", cwd=folder)
        messages = case["messages"]
        seq = messages + [case.get("tail", "继续")] * repeats
        for i, message in enumerate(seq, 1):
            payload = dict(base, prompt=message, turn_id=str(i))
            handle("codex", "UserPromptSubmit", payload, home)
            if (multiple and i <= len(messages)) or i == len(seq):
                out = handle("codex", "SessionStart", dict(base, source="compact"),
                             home, spec["budget_utf8"])
        body = out.get("hookSpecificOutput", {}).get("additionalContext", "")
        rows = [json.loads(line) for line in body.splitlines() if line.startswith("{")]
        return score(case, rows, len(body.encode()))


def replay(case):
    rows = []
    for i, t in enumerate(case["messages"], 1):
        parts = [p[2] for p in clauses(redact(t)) if not p[6]]
        if parts:
            rows.append(dict(turn=i, quote="".join(parts)))
    header = ("[Constraint Relay: old user excerpts. Current user/host rules win; "
              "progress unverified; extraction heuristic.]")
    body = "\n".join([header] + [safe_json(r) for r in rows])
    assert len(body.encode()) <= 3600
    return score(case, rows, len(body.encode()))


def report(name, results):
    print(name, *map(sum, zip(*results)))


def read(name):
    return json.loads(Path("docs", name + "-cases.json").read_text("utf-8"))


short, multi = read("continuity"), read("multi-goal")
for k in (0, 1, 2, 10):
    report(f"short-{k}", (old(short, c, k, False)
                           for c in short["cases"] if c["messages"]))
for k in (0, 2):
    report(f"multi-{k}", (old(multi, c, k, True) for c in multi["cases"]))
report("multi-replay", (replay(c) for c in multi["cases"]))
report("short-default", (old(short, c, c["repeat"], False) for c in short["cases"]))
```

## 轻量化压力测试

短样例无法测试交接超长。额外用一组重复度极高的合成任务量出数量级。在第 1 轮规定“全程不要改测试文件”，每 10 轮新增一项独立的模块文档需求，其他轮次说“继续”。同一组里没有取消或完成。每项要求都含旧版能识别的关键词“输出”，便于单独考察预算影响。

| 初始用户轮次 | 有内容的来源数 | 逐条回放字节，不含头部 | 旧版交接字节 | 旧版能看到的完整来源 | 恢复 p95 | 普通输入 p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 2 | 145 | 284 | 2 | 112.2 ms | 138.8 ms |
| 100 | 11 | 992 | 1,132 | 11 | 123.3 ms | 146.6 ms |
| 1,000 | 101 | 9,543 | 3,595 | 36 | 109.7 ms | 112.9 ms |

在 1,000 轮条件下，默认 3,600 字节能带上第一轮限制和 35 个模块要求。另一次把上限改为 900 字节后，连第一轮限制也消失。无论缓存多完整，都要处理模型侧交接容量和取回路径。

这是当前 Windows 机器上旧版 Python 命令的单次抽样。每个长度先取 20 次恢复，再追加 20 条续接。每次启动新进程，计入解释器启动和本地数据库操作，不含宿主调度、模型推理或插件安装。p95 用升序第 19 个样本。文件缓存可复用，样本很少，不据此推断长度与耗时的函数关系。重复任务不代表真实对话。这里没有新版本测速结果。

<details>
<summary>压力测试代码</summary>

```python
import json, statistics, subprocess, sys, tempfile, time
from pathlib import Path
from constraint_relay.engine import Ledger,safe_json
for n in (10,100,1000):
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder)/"state"
        ledger = Ledger(home)
        turns = [(i, "全程不要改测试文件。" if i == 1 else
                  f"再给模块 {i//10:03d} 写一份导入示例，包含输入和期望输出。" if i%10 == 0 else "继续")
                 for i in range(1,n+1)]
        useful = [(i,t) for i,t in turns if t != "继续"]
        for i,t in turns:
            ledger.record(folder,"codex","study",t,str(i),str(i))
        ledger.close()
        raw = "\n".join(safe_json(dict(turn=i,quote=t)) for i,t in useful)
        print("history",n,"keep",len(useful),"raw bytes without header",len(raw.encode()),flush=True)
        def invoke(event,data):
            search = [sys.executable,"-B","-X","utf8","-m","constraint_relay","--home",str(home),
                      "hook","--agent","codex","--event",event]
            payload = json.dumps(dict(data,session_id="study",cwd=folder)).encode()
            start = time.perf_counter()
            p = subprocess.run(search,input=payload,capture_output=True,check=True,timeout=8)
            end = time.perf_counter()
            assert not p.stderr,p.stderr
            return (end-start)*1000, p.stdout
        for event in ["SessionStart","UserPromptSubmit"]:
            ms = []
            for k in range(20):
                elapsed,out=invoke(event,dict(source="compact") if event=="SessionStart" else dict(turn_id=f"new-{k}",prompt="继续"))
                ms.append(elapsed)
                if event=="SessionStart":
                    body=json.loads(out)["hookSpecificOutput"]["additionalContext"]
                    if k==0: print("old pack bytes",len(body.encode()),"visible",sum(t in body for i,t in useful))
            print(event,"median",round(statistics.median(ms),1),"p95",round(sorted(ms)[18],1),"max",round(max(ms),1),flush=True)
```

</details>
