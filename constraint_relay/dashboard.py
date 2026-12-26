"""Local inspector. Explicit management mode permits scoped preferences only."""
from __future__ import annotations

from contextlib import closing, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile
import time
from urllib.parse import urlsplit
import webbrowser

from . import __version__
from .engine import Ledger, clauses, project_key, redact
from .assignments import needs_reparse
from .adaptive import (ChangedMemory, defaults_profile, profile, session_stamp,
                       update as update_memory, validate_default)
from .continuity import SENSITIVE, CONTINUE
from .hooks import handle
from .storage import LedgerUnavailable, existing_ledger

STATIC = Path(__file__).with_name("static")
FILES = {"/coast-night.webp": ("coast-night.webp", "image/webp"),
         "/coast.webp": ("coast.webp", "image/webp"),
         "/timeline.js": ("timeline.js", "text/javascript"), "/audit.js": ("audit.js", "text/javascript"), "/workspace.css": ("workspace.css", "text/css"),
         "/context.js": ("context.js", "text/javascript"), "/context.css": ("context.css", "text/css"),
         "/icon.svg": ("icon.svg", "image/svg+xml"), "/": ("index.html", "text/html"), "/ui.css": ("ui.css", "text/css"),
         "/ui.js": ("ui.js", "text/javascript"), "/icons.js": ("icons.js", "text/javascript")}
SAMPLES = [
    ("编写双语使用指南", [
        "帮我把这个项目的 README 写一下。", "全程不要修改源代码。", "中文英文各一版吧。", "交付格式使用 PDF。",
        "加个复制下来就能跑的例子。", "所有示例必须可以离线运行。", "Windows 和 Mac 的安装步骤分开写。",
        "继续", "不要在示例中暴露真实密钥。", "把 PDF 改成 Markdown。", "继续", "最后再写一下怎么卸载，装不上怎么办。"
    ], (3, 6, 9)),
    ("登录页深色模式", ["给登录页添加深色模式。", "仅登录页使用大号字体。", "继续",
                   "整个项目不要更换图标库。", "同步系统主题。", "继续"], (2, 5)),
    ("重构支付回调", ["重构支付回调处理流程。", "全程保持接口向后兼容。", "补充重复通知的回归测试。",
                "不要访问生产环境。", "继续"], (3,)),
    ("前端发布前检查", [
        "核对发布检查清单。", "全程不要推送。", "生成 CSV 报表。", "存档也要输出 CSV。", "把 CSV 改为 JSON。",
        "暂时记录登录超时问题。", "登录先暂停，先完成文档。", "同步版本号与升级指南。", "补齐接口的使用示例。",
        "核对用户手册里的安装路径。", "浏览器兼容性问题需要单独记下。", "复核导出空状态的提示文案。",
        "推送到测试分支。", "对照历史版本检查变更日志，列出影响现有用户的差异。"], (3, 8, 12)),
    ("已完成的任务不再重做", ["编写安装说明。", "开发登录页。", "不要变更数据结构。", "安装说明已经写好了，不用再做。",
                   "登录页已经做完了。", "补充键盘导航示例。", "继续"], (3, 5)),
    ("接口文档整理", ["整理接口文档。", "Use npm in web/.", "Use pnpm in web/.",
                "补充鉴权错误的例子。", "用中文回复。"], (2, 4)),
    ("报告交付格式", ["先写文档，输出成 PDF 就行。", "全程不要修改源代码。", "算了，还是用 Markdown 吧。", "继续"], (2,)),
    ("搜索建议的去留", ["开发搜索建议。", "搜索框支持键盘导航。", "全程不要上传搜索内容。",
                    "取消搜索建议。", "只保留本地历史。", "恢复原来的搜索建议。"], (3, 5)),
    ("整理读书笔记", [
        "请把读书笔记按章节整理。", "全程不要上传笔记原文。", "随记｜桌上的茶还温着。",
        "随记｜旁边放着纸质目录。", "随记｜我在靠窗的位置。", "每章只选两句摘录。",
        "随记｜现在换了个座位。", "最后加一份术语索引。"
    ], (4, 7)),
]


class Workspace:
    def __init__(self, project, home, agent, budget, demo=False, *, manage_memory=False):
        self.project, self.home, self.agent = project.resolve(), home, agent
        self.budget, self.demo = budget, demo
        self.project_id = project_key(self.project)
        self.manage_memory = bool(demo or manage_memory)
        self._defaults_key = secrets.token_bytes(32) if manage_memory and not demo else None
        self.database = (self.home / "ledger.sqlite3").resolve()
        self.titles = {}
        if demo:
            for i, (title, prompts, marks) in enumerate(SAMPLES, 1):
                session = f"example-{i}"
                self.titles[session] = title
                self.reset(session)

    def reset(self, session):
        if not self.demo or session not in self.titles:
            raise ValueError("Not a demo session")
        _, prompts, marks = SAMPLES[int(session.split("-")[-1]) - 1]
        with closing(Ledger(self.home)) as db:
            db.forget(self.project, self.agent, session)
        for n, prompt in enumerate(prompts, 1):
            self.mutate("input", session, prompt)
            if n in marks and self.agent != "doubao":
                self.mutate("compact", session)

    def mutate(self, action, session, prompt=""):
        if not self.demo or session not in self.titles:
            raise ValueError("Invalid demo session")
        data = {"cwd": str(self.project), "session_id": session}
        if action == "input" and isinstance(prompt, str) and 0 < len(prompt.strip()) <= 4096:
            handle(self.agent, "BeforeAgent" if self.agent == "gemini" else "UserPromptSubmit",
                   dict(data, prompt=prompt.strip(), turn_id=secrets.token_hex(12)), self.home, self.budget)
        elif action == "compact" and self.agent != "doubao":
            if self.agent == "gemini":
                handle(self.agent, "PreCompress", dict(data, trigger="manual"), self.home, self.budget)
            else:
                handle(self.agent, "SessionStart", dict(data, source="compact"), self.home, self.budget)
        elif action == "reset":
            self.reset(session)
        else:
            raise ValueError("Unsupported operation")

    def unchanged(self, session, stamp):
        """Check only the selected conversation before copying its quotes."""
        if not isinstance(session, str) or not session or not isinstance(stamp, str) or not stamp:
            raise ValueError("Missing export revision")
        if not self.database.is_file():
            return False
        with existing_ledger(self.database) as conn:
            sid = Ledger.reader(conn).session(self.project, self.agent, session)
            prefs = profile(conn, self.project_id, self.agent)
            return bool(sid and stamp == session_stamp(conn, prefs.stamp, sid))

    def find(self, query):
        """Bounded project search. Fragments may be historical or superseded."""
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 128:
            raise ValueError("Invalid search term")
        if not (self.home / "ledger.sqlite3").is_file():
            return {"matches": []}
        query = query.strip()
        results = []
        # Match SQLite lower() on the original characters. Python lower()
        # would expand e.g. dotted I, shifting the start of the excerpt.
        match = re.compile(re.escape(query), re.I | re.ASCII).search
        remaining = 150
        with existing_ledger(self.database) as conn:
            from .withholding import search_exclusions
            ledger, exclusions = Ledger.reader(conn), {}
            # Search the source first: an old extractor may have skipped the
            # real instruction after a pasted handoff, or indexed its header.
            for sid, session, seq, source_id, original in conn.execute("""
                SELECT s.id,s.session,t.seq,t.id,t.body
                FROM sessions s JOIN sources t ON t.session_id=s.id
                WHERE s.project=? AND s.agent=? AND instr(lower(t.body), lower(?)) > 0
                ORDER BY t.created DESC, t.id DESC LIMIT 150""", (self.project_id, self.agent, query)):
                if sid not in exclusions:
                    exclusions[sid] = search_exclusions(ledger, sid)
                if seq in exclusions[sid] or redact(original) != original:
                    continue
                if needs_reparse(original):
                    candidates = (row[2] for row in clauses(original))
                else:
                    candidates = (body for start, stop, body in conn.execute(
                        "SELECT start,stop,body FROM snippets WHERE source_id=? ORDER BY start", (source_id,))
                        if original[start:stop] == body)
                for body in candidates:
                    hit = match(body)
                    if not hit:
                        continue
                    remaining -= 1
                    if (redact(body) == body and not SENSITIVE.search(body)
                            and not CONTINUE.fullmatch(body.strip())):
                        start = max(0, hit.start() - 60)
                        text = ("…" if start else "") + body[start:start+210] + ("…" if len(body)>start+210 else "")
                        results.append(dict(session=session, seq=seq, body=text))
                    if not remaining or len(results) == 40:
                        return {"matches": results}
        return {"matches": results}

    def connection(self, session, checkpoints):
        """Return an explicit local launch recipe. Never install or start a client."""
        if (self.demo or type(checkpoints) is not bool or not session or not isinstance(session, str)
                or not (self.home / "ledger.sqlite3").is_file()):
            raise ValueError("Choose a saved session")
        with existing_ledger(self.database) as conn:
            if Ledger.reader(conn).session(self.project, self.agent, session) is None:
                raise ValueError("Unknown session")
        args = [] if getattr(sys, "frozen", False) else [
            "-I", "-B", str(Path(__file__).resolve().with_name("runner.py"))]
        args += ["--home", str(self.home.resolve()), "mcp", "--agent", self.agent,
                 "--project", str(self.project), "--session=" + session, "--budget", str(self.budget)]
        if checkpoints:
            args.append("--allow-checkpoints")
        if not all(arg.isprintable() for arg in [sys.executable, *args]):
            raise ValueError("Invalid launch parameters")
        recipe = {"command": sys.executable, "args": args}
        # JSON strings of printable characters are also TOML basic strings.
        # Emit Unicode directly to avoid surrogate pairs in TOML escapes.
        toml = ("[mcp_servers.constraint-relay]\n"
                f"command = {json.dumps(sys.executable, ensure_ascii=False)}\n"
                f"args = {json.dumps(args, ensure_ascii=False)}\n")
        return {"config": {"mcpServers": {"constraint-relay": recipe}}, "toml": toml}

    def preferences(self, payload):
        if not self.manage_memory:
            raise PermissionError("Read-only inspector")
        if (not isinstance(payload.get("stamp"), str) or not payload["stamp"]
                or not isinstance(payload.get("session"), str) or not payload["session"]
                or not (self.home / "ledger.sqlite3").is_file()):
            raise ValueError("Missing preference revision")
        with closing(Ledger(self.home)) as ledger:
            update_memory(ledger, self.project, self.agent, payload["session"], payload.get("op"),
                          value=payload.get("value"), turn=payload.get("turn"), stamp=payload["stamp"])

    def _defaults_token(self, prefs):
        # The profile stamp includes project, agent and preference revision.
        # Bind it to this manager, independently of any session edit stamp.
        return hashlib.blake2s(prefs.stamp.encode(), key=self._defaults_key).hexdigest()

    def _empty_snapshot(self, result, prefs):
        if self._defaults_key is not None:
            result["memory"] = dict(prefs.summary(), editable=True, stamp=self._defaults_token(prefs))
        elif prefs.quotes == "compact":
            result["memory"] = dict(prefs.summary(), editable=False, stamp="")
        return result

    def _read_defaults(self):
        if not self.database.is_file():
            return profile(None, self.project_id, self.agent)
        with existing_ledger(self.database) as conn:
            return defaults_profile(conn, self.project_id, self.agent)

    def defaults(self, payload):
        """Save one project preference before the first prompt and return the preview budget."""
        if self._defaults_key is None:
            raise PermissionError("Default preferences require a non-demo manager")
        if (not isinstance(payload, dict) or payload.get("action", "defaults") != "defaults"
                or set(payload) - {"action"} != {"op", "value", "stamp", "budget"}
                or not isinstance(payload["stamp"], str) or not payload["stamp"]
                or not payload["stamp"].isascii() or payload["budget"] is None):
            raise ValueError("Invalid defaults request")
        budget = self._budget(payload["budget"])
        op, value = payload["op"], payload["value"]
        validate_default(self.agent, op, value)

        # Reject invalid or stale requests before opening a writer, including
        # when a previously configured ledger has since been removed.
        try:
            before = self._read_defaults()
        except LedgerUnavailable:
            # Another first save may still be initializing the file. Retry
            # only this read, never the edit.
            time.sleep(.1)
            before = self._read_defaults()
        if not secrets.compare_digest(payload["stamp"], self._defaults_token(before)):
            raise ChangedMemory("Preferences changed. Refresh first.")
        with closing(Ledger(self.home)) as ledger:
            update_memory(ledger, self.project, self.agent, None, op, value=value, defaults_stamp=before.stamp)
        return budget

    def _budget(self, budget):
        budget = self.budget if budget is None else budget
        if type(budget) is not int or not 900 <= budget <= 32768:
            raise ValueError("Invalid preview budget")
        return budget

    def snapshot(self, session="", revision=None, budget=None):
        budget = self._budget(budget)
        try:
            return self._snapshot(session, revision, budget)
        except LedgerUnavailable:
            # A capture can turn a quiet database into a live WAL during
            # the read. Reopen once with fresh flags. Never repeat a write.
            return self._snapshot(session, revision, budget)

    def _snapshot(self, session, revision, budget):
        result = dict(version=__version__, project=self.project.name, demo=self.demo, agent=self.agent,
                      budget=budget, defaultBudget=self.budget, sessions=[])
        path = self.home / "ledger.sqlite3"
        if not path.is_file():
            return self._empty_snapshot(result, profile(None, self.project_id, self.agent))
        # No schema migration, directory creation, receipt, or lease mutation.
        with existing_ledger(self.database) as conn:
            # Look up just the last user event and delivery in each session.
            # Sources are append-only. Deletions remove their entire session.
            pending = ("EXISTS(SELECT 1 FROM compression_pending cp WHERE cp.session_id=s.id)"
                       if conn.execute("SELECT 1 FROM sqlite_master WHERE name='compression_pending'").fetchone()
                       else "0")
            items = conn.execute(f"""SELECT s.id, s.session, t.created AS updated, t.seq, t.digest,
                (SELECT d.id FROM deliveries d WHERE d.session_id=s.id ORDER BY d.id DESC LIMIT 1) AS event,
                {pending} AS pending
                FROM sessions s JOIN sources t ON t.id=(
                    SELECT id FROM sources WHERE session_id=s.id ORDER BY seq DESC LIMIT 1)
                WHERE s.project=? AND s.agent=? ORDER BY updated DESC,s.id DESC""",
                (self.project_id, self.agent)).fetchall()
            if not session and items:
                session = min(r["session"] for r in items) if self.demo else items[0]["session"]
            prefs = profile(conn, self.project_id, self.agent)
            stamp = hashlib.sha256(repr((session, budget, prefs.stamp, self.manage_memory,
                                        [tuple(r) for r in items])).encode()).hexdigest()[:24]
            result["revision"] = stamp
            if revision == stamp and any(r["session"] == session for r in items):
                return {"unchanged": True, "revision": stamp}
            for r in items:
                name = self.titles.get(r["session"], "会话 " + r["session"][:12])
                result["sessions"].append(dict(id=r["session"], name=name, updated=r["updated"], turns=r["seq"]))
            if not items:
                return self._empty_snapshot(result, prefs)
            if self.demo:
                result["sessions"].sort(key=lambda s: s["id"])
            sid = next((r["id"] for r in items if r["session"] == session), None)
            if sid is None:
                raise ValueError("Unknown session")
            db = Ledger.reader(conn)
            view = db.preview(self.project, self.agent, session, budget)
            records = []
            questions = db.question_receipts(sid)
            for d in conn.execute("""SELECT id, seq, event, bytes, coverage, created FROM deliveries
                                    WHERE session_id=? AND event IN ('compact','resume','SessionStart')
                                    ORDER BY id""", (sid,)):
                c = json.loads(d["coverage"])
                records.append(dict(turn=d["seq"], event=d["event"], size=d["bytes"],
                                    selected=c["selected"], omitted=c["omitted"], time=d["created"],
                                    spans=c.get("spans"), budget=c.get("budget")))
                if "assist" in c:
                    records[-1]["assist"] = c["assist"]
                if "projection" in c:
                    records[-1]["projection"] = c["projection"]
                if type(c.get("requested_turn")) is int and 0 < c["requested_turn"] < d["seq"]:
                    records[-1]["requestedTurn"] = c["requested_turn"]
                if d["id"] in questions:
                    records[-1]["followup"] = questions[d["id"]]
            keys = ("seq", "body", "category", "state", "included", "paused_by", "replaced_by",
                    "turn_only", "scope", "repeated", "subject", "conflict_with_turn", "hard_stop", "closed_by_user", "reported_done",
                    "review_turns", "restored_by", "prior_cancellation", "cancelled_by", "reversed_by", "restores",
                    "corrects_turn", "recovered_from_turn", "reconsidered_after", "relevant_to_turn",
                    "memory_stream", "memory_match", "memory_auto", "memory_focus", "memory_superseded",
                    "deferred", "can_rate", "can_reduce", "image_omitted")
            rows, by_span = [], {}
            for r in view.rows:
                if r["state"] in ("filtered", "continuation"):
                    continue
                by_span[(r["seq"], r.get("snippet_start", r["start"]), r["stop"])] = len(rows)
                item = {k: r[k] for k in keys if k in r}
                if vote := prefs.votes.get(r["source_id"]):
                    item["memory_vote"] = vote
                rows.append(item)
            for record in records:
                spans = record.pop("spans")
                # Legacy counts and spans removed by a parser migration cannot
                # establish the exact historical set. Do not guess from today's pack.
                if (isinstance(spans, list) and len(spans) == record["selected"]
                        and all(isinstance(pos, list) and len(pos) == 3
                                and all(type(v) is int for v in pos) and tuple(pos) in by_span
                                for pos in spans)
                        and len({tuple(pos) for pos in spans}) == len(spans)):
                    record["indexes"] = [by_span[tuple(pos)] for pos in spans]
            # Tab-local display choices must not store paths, session IDs or quotes.
            view_key = hashlib.sha256(repr((self.project_id, self.agent, session)).encode()).hexdigest()[:24]
            result["memory"] = dict(view.pack.coverage["memory"], editable=self.manage_memory,
                                    stamp=session_stamp(conn, prefs.stamp, sid))
            # Feedback belongs to an entire turn. It can outlive the active
            # excerpts or even a parser change that hides the original span.
            # Other sessions need only a count. Never unfilter source text.
            if prefs.votes:
                by_name = {s["id"]: s for s in result["sessions"]}
                feedback = []
                for name, seq, source in conn.execute("""
                        SELECT s.session,t.seq,t.id FROM memory_votes v
                        JOIN sources t ON t.id=v.source_id JOIN sessions s ON t.session_id=s.id
                        WHERE v.project=? AND v.agent=? AND s.project=v.project AND s.agent=v.agent
                        ORDER BY t.seq DESC""", (self.project_id, self.agent)):
                    descriptor = by_name[name]
                    descriptor["ratings"] = descriptor.get("ratings", 0) + 1
                    if name == session:
                        feedback.append(dict(turn=seq, direction=prefs.votes[source]))
                result["memory"]["feedback"] = feedback
            result.update(current=session, viewKey=view_key, rows=rows, turns=view.revision, history=records,
                          pending=bool(next(r["pending"] for r in items if r["id"] == sid)),
                          brief=view.pack.text, size=view.pack.byte_count, coverage=view.pack.coverage)
        return result


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 12

    def log_message(self, *args):
        pass

    def send_data(self, status, body=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", mime if mime == "image/webp" else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != self.server.authority:
            return self.send_data(403)
        asset = FILES.get(urlsplit(self.path).path)
        if not asset:
            return self.send_data(404)
        self.send_data(200, (STATIC / asset[0]).read_bytes(), asset[1])

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return self.send_data(400)
        if not 0 < size <= 32768:
            self.close_connection = True
            return self.send_data(413)
        # Drain the bounded body before a refusal so Windows can deliver the 403.
        raw = self.rfile.read(size)
        if (self.headers.get("Host") != self.server.authority or self.path != "/api" or
                self.headers.get("Origin") != "http://" + self.server.authority or
                not secrets.compare_digest(self.headers.get("X-Relay", "").encode(), self.server.key.encode())):
            return self.send_data(403)
        try:
            payload = json.loads(raw)
            action, session = payload.get("action", "view"), payload.get("session", "")
            ws = self.server.workspace
            if action == "validate":
                if set(payload) != {"action", "session", "stamp"}:
                    return self.send_data(400)
                result = {"unchanged": ws.unchanged(session, payload["stamp"])}
                return self.send_data(200, json.dumps(result).encode(), "application/json")
            if action == "find":
                result = ws.find(payload.get("query"))
                return self.send_data(200, json.dumps(result, ensure_ascii=False).encode(), "application/json")
            if action == "related":
                from .comparison import related_turns
                result = related_turns(ws.project, ws.home, ws.agent, session, payload.get("query"),
                                       payload.get("stamp"))
                return self.send_data(200, json.dumps(result).encode(), "application/json")
            if action == "compare-memory":
                from .comparison import compare
                if not isinstance(payload.get("stamp"), str) or not payload["stamp"]:
                    return self.send_data(400)
                result = compare(ws.project, ws.home, ws.agent, session, payload.get("budget"),
                                 stamp=payload["stamp"])
                return self.send_data(200, json.dumps(result).encode(), "application/json")
            if action == "connection":
                result = ws.connection(session, payload.get("checkpoints", False))
                return self.send_data(200, json.dumps(result, ensure_ascii=False).encode(), "application/json")
            if action in ("memory", "defaults"):
                if not ws.manage_memory or (action == "defaults" and ws.demo):
                    return self.send_data(403)
                if action == "defaults":
                    budget = ws.defaults(payload)
                else:
                    budget = ws._budget(payload.get("budget"))
                    ws.preferences(payload)
                # The edit committed. Failure to fetch a fresh preview must
                # never be reported as rejection of the original edit.
                try:
                    result = ws.snapshot(session, budget=budget)
                    if action == "memory" and result.get("current") != session:
                        raise ValueError("Session no longer available")
                except (ValueError, sqlite3.Error, OSError):
                    result = {"saved": True, "refresh": True}
                return self.send_data(200, json.dumps(result, ensure_ascii=False).encode(), "application/json")
            elif action != "view":
                if not ws.demo:
                    return self.send_data(403)
                if action == "stop":
                    self.send_data(200, b'{"stopped":true}', "application/json")
                    self.server.shutdown()
                    return
                ws.mutate(action, session, payload.get("prompt"))
            result = ws.snapshot(session, payload.get("revision") if action == "view" else None,
                                 payload.get("budget") if action == "view" else None)
            self.send_data(200, json.dumps(result, ensure_ascii=False).encode(), "application/json")
        except ChangedMemory:
            self.send_data(409)
        except LedgerUnavailable:
            self.send_data(503)
        except (ValueError, TypeError, AttributeError):
            self.send_data(400)
        except (sqlite3.Error, OSError):
            self.send_data(503)


def server(workspace, port):
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.authority = f"127.0.0.1:{httpd.server_port}"
    httpd.workspace = workspace
    httpd.key = secrets.token_urlsafe(24)
    return httpd


def run(args, home):
    if not 900 <= args.budget <= 32768:
        raise ValueError("budget must be 900..32768")
    with tempfile.TemporaryDirectory(prefix="relay-demo-") if args.demo else nullcontext() as tmp:
        project = Path(tmp) / "atlas-web" if tmp else args.project
        state = Path(tmp) / "state" if tmp else home
        with server(Workspace(project, state, args.agent, args.budget, args.demo,
                              manage_memory=getattr(args, "manage_memory", False)), args.port) as httpd:
            url = f"http://{httpd.authority}/#{httpd.key}"
            print(url, flush=True)
            if not args.no_open:
                webbrowser.open(url)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
    return 0
