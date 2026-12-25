"""Pre-conversation preference edits using disposable ledgers and in-memory HTTP requests."""
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from constraint_relay import dashboard
from constraint_relay.adaptive import ChangedMemory, update
from constraint_relay.dashboard import Handler, Workspace
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle
from constraint_relay.storage import LedgerUnavailable


class DefaultPreferences(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="relay-defaults-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "demo project"
        self.project.mkdir()
        self.home = self.root / "state"
        self.scope = self.project, "codex"
        self.editor = Workspace(self.project, self.home, "codex", 3600, manage_memory=True)
        self.reader = Workspace(self.project, self.home, "codex", 3600)

    def post(self, payload, status=200, *, workspace=None):
        raw = json.dumps(payload).encode()
        replies = []
        request = SimpleNamespace(
            path="/api", rfile=BytesIO(raw),
            headers={"Content-Length": str(len(raw)), "Host": "local.test",
                     "Origin": "http://local.test", "X-Relay": "test"},
            server=SimpleNamespace(workspace=workspace or self.editor, authority="local.test", key="test"),
            send_data=lambda code, body=b"", *args: replies.append((code, body)))
        Handler.do_POST(request)
        self.assertEqual(len(replies), 1)
        code, body = replies[0]
        self.assertEqual(code, status)
        if status != 200:
            self.assertEqual(body, b"")
            return
        return json.loads(body)

    def request(self, view, op="quotes", value="compact"):
        return dict(action="defaults", op=op, value=value, stamp=view["memory"]["stamp"], budget=1800)

    def check_empty_view(self, view, **settings):
        self.assertEqual(view["sessions"], [])
        for key in ("current", "rows", "history", "brief"):
            self.assertNotIn(key, view)
        memory = view["memory"]
        self.assertIsInstance(memory["stamp"], str)
        self.assertTrue(memory["stamp"])
        expected = dict(mode="adaptive", votes=0, patterns=0, editable=True, stamp=memory["stamp"])
        self.assertEqual(memory, dict(expected, **settings))

    def test_first_save_and_reversible_edits_need_no_conversation(self):
        view = self.post({"action": "view"})
        self.check_empty_view(view)
        self.assertEqual(self.editor.snapshot(budget=900)["memory"], view["memory"])
        self.assertNotIn("memory", self.reader.snapshot())
        self.assertFalse(self.home.exists())
        for op, value, expected in (
            ("mode", "classic", dict(mode="classic")),
            ("quotes", "compact", dict(mode="classic", quotes="compact")),
            ("assist", "host", dict(mode="classic", quotes="compact", assist="host")),
            ("mode", "adaptive", dict(quotes="compact", assist="host")),
            ("quotes", "standard", dict(assist="host")),
            ("assist", "off", {}),
        ):
            with self.subTest(op=op, value=value):
                request = self.request(view, op, value)
                view = self.post(request)
                self.assertEqual((view["budget"], view["defaultBudget"]), (1800, 3600))
                self.check_empty_view(view, **expected)
                self.assertNotEqual(view["memory"]["stamp"], request["stamp"])
                self.post(request, 409)
        with Ledger.inspect(self.home) as ledger:
            for table in ("sessions", "sources", "deliveries", "memory_quotes", "memory_assist"):
                self.assertFalse(ledger.db.execute(f"SELECT 1 FROM {table}").fetchone())

    def test_bad_requests_never_initialize_storage(self):
        good = self.request(self.editor.snapshot())
        bad = [{k: v for k, v in good.items() if k != field}
               for field in ("op", "value", "stamp", "budget")]
        for name, values in (
            ("op", ("reset", "rate", "unknown", True, ["mode"])),
            ("value", ("host", "COMPACT", "", None, 1, ["compact"], {"text": "private"})),
            ("budget", (None, "1800", True, 899, 32769, 1200.5)),
            ("stamp", (None, "", False, 1, {})),
            ("session", ("", None, "one")), ("turn", (None, 1)), ("project", (str(self.project),)),
            ("agent", ("codex",)), ("prompt", ("private",)), ("extra", (False,)),
        ):
            bad.extend(dict(good, **{name: value}) for value in values)
        bad.extend([dict(good, op="mode", value="compact"), dict(good, op="assist", value="on"),
                    dict(good, op="reset", value=None), dict(good, op="rate", value="more", turn=1)])
        with patch.object(dashboard, "Ledger", side_effect=AssertionError("writer opened")):
            for request in bad:
                with self.subTest(request=request):
                    self.post(request, 400)
            self.post(dict(good, stamp="invalid"), 409)
            self.post(dict(good, action="memory"), 400)
            self.post(dict(good, action="memory", session="one"), 400)
        self.assertFalse(self.home.exists())

    def test_management_and_host_boundaries(self):
        good = self.request(self.editor.snapshot())
        self.post(good, 403, workspace=self.reader)
        with self.assertRaises(PermissionError):
            self.reader.defaults(good)
        with patch.object(Workspace, "reset"):
            demo = Workspace(self.project, self.home, "codex", 3600, demo=True, manage_memory=True)
        self.post(good, 403, workspace=demo)
        with self.assertRaises(PermissionError):
            demo.defaults(good)
        for project, agent in (self.scope, (self.root, "codex"), (self.project, "claude")):
            other = Workspace(project, self.home, agent, 3600, manage_memory=True)
            self.post(good, 409, workspace=other)
        doubao = Workspace(self.project, self.home, "doubao", 3600, manage_memory=True)
        view = doubao.snapshot()
        self.post(self.request(view, "assist", "host"), 400, workspace=doubao)
        self.assertFalse(self.home.exists())
        self.check_empty_view(self.post(self.request(view), workspace=doubao), quotes="compact")

    def test_only_local_conversations_end_the_defaults_flow(self):
        first = self.request(self.editor.snapshot())
        with closing(Ledger(self.home)) as ledger:
            ledger.record(self.root, "codex", "elsewhere", "Never export this.")
            ledger.record(self.project, "claude", "other", "Keep this separate.")
        view = self.post(first)
        self.check_empty_view(view, quotes="compact")
        defaults = self.request(view, "mode", "classic")
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*self.scope, "one", "Draft a map.")
        self.post(defaults, 409)
        current = self.editor.snapshot()
        self.assertEqual(current["current"], "one")
        self.assertEqual(current["memory"]["quotes"], "compact")
        self.post(dict(defaults, stamp=current["memory"]["stamp"]), 409)
        self.post(dict(defaults, action="memory"), 400)
        edit = dict(defaults, action="memory", session="one")
        self.post(edit, 409)
        fresh = self.post(dict(edit, stamp=current["memory"]["stamp"]))
        self.assertEqual(fresh["memory"]["mode"], "classic")
        self.post(dict(edit, stamp=current["memory"]["stamp"]), 409)

    def test_startup_marker_alone_is_not_a_captured_conversation(self):
        ws = Workspace(self.project, self.home, "gemini", 3600, manage_memory=True)
        payload = dict(cwd=str(self.project), session_id="new")
        handle("gemini", "SessionStart", dict(payload, source="startup", event_id="start"), self.home)
        view = self.post(self.request(ws.snapshot()), workspace=ws)
        self.check_empty_view(view, quotes="compact")
        handle("gemini", "BeforeAgent", dict(payload, prompt="Keep the map."), self.home)
        self.post(self.request(view), 409, workspace=ws)

    def test_stale_edits_cannot_recreate_a_removed_database_or_touch_a_quiet_file(self):
        initial = self.request(self.editor.snapshot())
        with closing(Ledger(self.home)) as ledger:
            update(ledger, *self.scope, None, "mode", value="classic")
        path = self.home / "ledger.sqlite3"
        original = path.stat().st_mtime_ns, path.read_bytes()
        current = self.request(self.editor.snapshot())
        self.post(initial, 409)
        self.assertEqual(list(self.home.iterdir()), [path])
        self.assertEqual((path.stat().st_mtime_ns, path.read_bytes()), original)
        path.rename(self.root / "retired.sqlite3")
        self.home.rmdir()
        self.post(current, 409)
        self.assertFalse(self.home.exists())

    def test_first_prompt_or_competing_preference_wins_after_preflight(self):
        for arrival in ("prompt", "preference"):
            with self.subTest(arrival=arrival):
                home = self.root / arrival
                ws = Workspace(self.project, home, "codex", 3600, manage_memory=True)
                request = self.request(ws.snapshot())

                def interleave(*args, **kwargs):
                    with closing(Ledger(home)) as peer:
                        if arrival == "prompt":
                            peer.record(*self.scope, "first", "Keep the draft.")
                        else:
                            update(peer, *self.scope, None, "assist", value="host")
                    return update(*args, **kwargs)

                with patch.object(dashboard, "update_memory", interleave), self.assertRaises(ChangedMemory):
                    ws.defaults(request)
                with Ledger.inspect(home) as ledger:
                    prefs = ledger.preferences(*self.scope)
                    self.assertEqual(prefs.quotes, "standard")
                    self.assertEqual(prefs.assist, "host" if arrival == "preference" else "off")
                    self.assertEqual(ledger.session(*self.scope, "first") is not None, arrival == "prompt")

    def test_refresh_failure_after_save_does_not_retry_the_edit(self):
        request = self.request(self.editor.snapshot())
        with patch.object(self.editor, "snapshot", side_effect=LedgerUnavailable("busy")), \
                patch.object(dashboard, "update_memory", wraps=update) as write:
            self.assertEqual(self.post(request), {"saved": True, "refresh": True})
            write.assert_called_once()
        self.check_empty_view(self.editor.snapshot(), quotes="compact")
        self.post(request, 409)

    def test_initialization_race_retries_only_the_read_before_saving(self):
        request = self.request(self.editor.snapshot())
        with closing(Ledger(self.home)) as ledger:
            update(ledger, *self.scope, None, "mode", value="classic")
        ready = dashboard.existing_ledger(self.editor.database)
        with patch.object(dashboard, "existing_ledger", side_effect=[LedgerUnavailable("busy"), ready]) as read, \
                patch.object(dashboard, "update_memory") as save:
            self.post(request, 409)
            self.assertEqual(read.call_count, 2)
            save.assert_not_called()
        request = self.request(self.editor.snapshot())
        with patch.object(dashboard, "existing_ledger", side_effect=LedgerUnavailable("busy")) as read, \
                patch.object(dashboard, "update_memory") as save:
            self.post(request, 503)
            self.assertEqual(read.call_count, 2)
            save.assert_not_called()
