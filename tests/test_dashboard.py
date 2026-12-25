import http.client
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest

from constraint_relay import __version__
from constraint_relay.dashboard import FILES, Workspace, server
from constraint_relay.engine import Ledger
from constraint_relay.installer import apply, bundle


class InspectorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "demo project"
        self.project.mkdir()
        self.state = self.root / "test state"
        self.ws = Workspace(self.project, self.state, "codex", 3600)

    def test_readonly_does_not_initialize_empty_database(self):
        self.assertFalse(self.ws.snapshot()["sessions"])
        self.assertFalse(self.state.exists())

    def test_current_project_only_and_no_sqlite_writes(self):
        ledger = Ledger(self.state)
        self.addCleanup(ledger.close)
        ledger.record(self.project, "codex", "one", "Remember alpha.")
        ledger.record(self.project, "claude", "two", "Remember beta.")
        ledger.record(self.root, "codex", "three", "Remember gamma.")
        version = ledger.db.execute("PRAGMA data_version").fetchone()[0]
        state = self.ws.snapshot()
        self.assertEqual([s["id"] for s in state["sessions"]], ["one"])
        self.assertEqual(state["version"], __version__)
        self.assertEqual(state["sessions"][0]["turns"], 1)
        self.assertEqual(state["history"], [])
        self.assertIn("alpha", state["brief"])
        with self.assertRaises(ValueError):
            self.ws.snapshot("three")
        with self.assertRaises(ValueError):
            self.ws.mutate("input", "one", "unsafe")
        self.assertEqual(ledger.db.execute("PRAGMA data_version").fetchone()[0], version)

    def test_export_stamp_is_read_only_scoped_and_detects_withholding_and_removal(self):
        key = self.project, "codex", "one"
        self.assertFalse(self.ws.unchanged("one", "old"))
        self.assertFalse(self.state.exists())
        ledger = Ledger(self.state)
        self.addCleanup(ledger.close)
        ledger.record(*key, "The accent is amber.")
        first = self.ws.snapshot("one")["memory"]["stamp"]
        ledger.record(*key[:2], "other", "Another meeting.")
        self.assertTrue(self.ws.unchanged("one", first))
        self.assertFalse(self.ws.unchanged("other", first))
        ledger.record(*key, "Never quote turn 1.")
        self.assertFalse(self.ws.unchanged("one", first))
        second = self.ws.snapshot("one")["memory"]["stamp"]
        self.assertTrue(self.ws.unchanged("one", second))
        ledger.forget(*key)
        self.assertFalse(self.ws.unchanged("one", second))

    def test_view_key_is_stable_and_scoped_to_a_single_conversation(self):
        ledger = Ledger(self.state)
        self.addCleanup(ledger.close)
        keys = set()
        for project, agent, session in [(self.project, "codex", "one"), (self.project, "codex", "two"),
                                        (self.project, "claude", "one"), (self.root, "codex", "one")]:
            workspace = Workspace(project, self.state, agent, 3600)
            ledger.record(project, agent, session, "Remember alpha.")
            key = workspace.snapshot(session)["viewKey"]
            self.assertRegex(key, r"^[0-9a-f]{24}$")
            self.assertNotIn(key, keys)
            keys.add(key)
            ledger.record(project, agent, session, "Add a second request.")
            self.assertEqual(key, workspace.snapshot(session, budget=900)["viewKey"])

    def test_historical_citations_require_exact_unchanged_positions(self):
        ledger = Ledger(self.state)
        self.addCleanup(ledger.close)
        key = self.project, "codex", "one"
        ledger.record(*key, "Write a local guide.")
        ledger.record(*key, "Keep it offline.")
        ledger.restore_for_turn(*key, 3600, "compact")
        row = ledger.db.execute("SELECT coverage FROM deliveries").fetchone()
        coverage = json.loads(row[0])
        self.assertEqual(self.ws.snapshot()["history"][0]["indexes"], [0, 1])
        first, last = coverage["spans"]
        # A partial match, duplicate position, bool or untyped list cannot
        # be used to manufacture a historical list from today's content.
        for spans in ([first], [last, last], [[True, *first[1:]], last], [None, last],
                      [[1, 0, 999999], last], 2, None):
            with self.subTest(spans=spans):
                ledger.db.execute("UPDATE deliveries SET coverage=?",
                                  (json.dumps({**coverage, "spans": spans}),))
                ledger.db.commit()
                receipt = self.ws.snapshot()["history"][0]
                self.assertEqual(receipt["selected"], 2)
                self.assertNotIn("indexes", receipt)

    def test_browser_boundary_and_packaged_assets(self):
        httpd = server(self.ws, 0)
        self.addCleanup(httpd.server_close)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.shutdown)

        def request(path, body=None, **headers):
            client = http.client.HTTPConnection(httpd.authority, timeout=4)
            try:
                client.request("GET" if body is None else "POST", path, body, headers)
                response = client.getresponse()
                return response.status, response.read()
            finally:
                client.close()

        auth = {"Origin": "http://" + httpd.authority, "X-Relay": httpd.key}
        for url in FILES:
            status, body = request(url)
            self.assertEqual(status, 200)
            self.assertTrue(body)
            self.assertNotIn(httpd.key.encode(), body)
        self.assertEqual(request("/../dashboard.py")[0], 404)
        self.assertEqual(request("/api", "{}")[0], 403)
        for field in ("Origin", "Host", "X-Relay"):
            self.assertEqual(request("/api", "{}", **{**auth, field: "invalid"})[0], 403)
        self.assertEqual(request("/api", '{"action":"reset"}', **auth)[0], 403)
        self.assertEqual(request("/api", "{}", **auth)[0], 200)

    def test_bundle_runs_from_unrelated_cwd_and_rejects_wrong_project(self):
        target = self.root / "market"
        bundle(target, self.project, self.state, 3600)
        plugin = target / "plugins/constraint-relay"
        manifest = json.loads((plugin / ".codex-plugin/plugin.json").read_text())
        events = json.loads((plugin / manifest["hooks"]).read_text())["hooks"]
        self.assertEqual(set(events), {"UserPromptSubmit", "SessionStart"})
        self.assertFalse((self.project / ".codex/hooks.json").exists())

        def send(event, cwd):
            payload = dict(session_id="one", cwd=str(cwd), prompt="Must keep docs.", source="compact")
            command = events[event][0]["hooks"][0]["command"]
            return subprocess.run(command, cwd=self.project, input=json.dumps(payload), text=True,
                                  capture_output=True, check=True, timeout=5, shell=True).stdout

        (self.project / "constraint_relay.py").write_text("raise Exception('unexpected local import')")
        send("UserPromptSubmit", self.root)
        self.assertFalse(self.state.exists())
        send("UserPromptSubmit", self.project)
        self.assertIn("Must keep docs.", send("SessionStart", self.project))
        self.assertEqual(send("SessionStart", self.root), "")
        apply(self.project, "codex", self.state)
        with self.assertRaises(ValueError):
            bundle(self.root / "duplicate", self.project, self.state, 3600)
