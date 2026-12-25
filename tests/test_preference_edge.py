"""Regression cases for local feedback. All storage is disposable and requests stay in memory."""
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from constraint_relay.adaptive import update
from constraint_relay.dashboard import Handler, Workspace
from constraint_relay.engine import Ledger


class PreferenceEdges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "state"
        self.key = self.root / "project", "codex", "editor"
        self.ws = Workspace(self.key[0], self.home, self.key[1], 3600, manage_memory=True)
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*self.key, "Draft a map.")

    def post(self, action, **fields):
        raw = json.dumps(dict(action=action, session=self.key[2], **fields)).encode()
        replies = []
        request = SimpleNamespace(
            path="/api", rfile=BytesIO(raw),
            headers={"Content-Length": str(len(raw)), "Host": "local.test",
                     "Origin": "http://local.test", "X-Relay": "test"},
            server=SimpleNamespace(workspace=self.ws, authority="local.test", key="test"),
            send_data=lambda status, body=b"", *args: replies.append((status, json.loads(body or b"{}"))))
        Handler.do_POST(request)
        return replies[0]

    def test_forget_cannot_delete_a_reused_id_in_another_scope(self):
        other = self.root / "other", "claude", self.key[2]
        with closing(Ledger(self.home)) as first, closing(Ledger(self.home)) as second:
            interleaved = False

            def create_other():
                turn = second.record(*other, "Review the new project.")
                update(second, *other, "rate", turn=turn, value="more")

            def before_delete(action, table, column, name, trigger):
                nonlocal interleaved
                # Interleave only when the lookup and delete are not serialized.
                if (action == sqlite3.SQLITE_DELETE and table == "sessions"
                        and not first.db.in_transaction and not interleaved):
                    second.forget(*self.key)
                    create_other()
                    interleaved = True
                return sqlite3.SQLITE_OK

            first.db.set_authorizer(before_delete)
            first.forget(*self.key)
            self.assertFalse(second.status(*self.key)["session_found"])
            if not interleaved:  # The delete was serialized with the lookup.
                create_other()
            self.assertTrue(second.status(*other)["session_found"])
            self.assertEqual(second.preferences(*other[:2]).summary()["votes"], 1)

    def post_during_capture(self, action, **fields):
        # Begin with a closed ledger. A writer invalidates the immutable read.
        original = Ledger.preview
        captured = False

        def preview(ledger, *args, **kwargs):
            nonlocal captured
            result = original(ledger, *args, **kwargs)
            if not captured:
                writer = Ledger(self.home)
                self.addCleanup(writer.close)  # Keep the WAL visible through the read check.
                writer.record(*self.key[:2], "build", "Check the build.")
                captured = True
            return result

        with patch.object(Ledger, "preview", preview):
            response = self.post(action, **fields)
        self.assertTrue(captured)
        return response

    def test_capture_during_refresh_does_not_signal_unknown_session(self):
        status, result = self.post_during_capture("view")
        # ui.js retries a 400 without a session ID, opening the new conversation.
        self.assertIn(status, (200, 409, 503))
        if status == 200:
            self.assertEqual(result["current"], self.key[2])

    def test_committed_reset_is_not_reported_as_an_invalid_request(self):
        with closing(Ledger(self.home)) as ledger:
            update(ledger, *self.key, "rate", turn=1, value="more")
        old = self.ws.snapshot(self.key[2])["memory"]
        self.assertEqual(old["votes"], 1)
        status, _ = self.post_during_capture("memory", op="reset", stamp=old["stamp"])
        self.assertEqual(self.ws.snapshot(self.key[2])["memory"]["votes"], 0)
        # A conflict or invalid request would imply the reset had been refused.
        self.assertNotIn(status, (400, 409))

    def test_mode_save_preserves_comparison_budget(self):
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*self.key, "Describe the coast " + "blue " * 180)
        view = self.ws.snapshot(self.key[2], budget=900)
        stamp = view["memory"]["stamp"]
        status, pair = self.post("compare-memory", stamp=stamp, budget=900)
        self.assertEqual(status, 200)
        status, saved = self.post("memory", op="mode", value="classic", stamp=stamp, budget=900)
        self.assertEqual(status, 200)
        self.assertEqual(saved["budget"], pair["budget"])
        self.assertEqual(saved["size"], pair["classic"]["bytes"])
        self.assertEqual(saved["coverage"]["omitted"], pair["classic"]["omitted"])

    def test_whitespace_only_variants_count_as_one_example(self):
        with closing(Ledger(self.home)) as ledger:
            for suffix in ("", "\r\n"):
                turn = ledger.record(*self.key, "Aside | The tea is warm." + suffix)
                update(ledger, *self.key, "rate", turn=turn, value="more")
        view = self.ws.snapshot(self.key[2])
        rated = [row["body"] for row in view["rows"] if row.get("memory_vote")]
        self.assertEqual(len(set(rated)), 1)
        self.assertEqual(view["memory"]["votes"], 2)
        self.assertEqual(view["memory"]["patterns"], 0)

    def test_bad_preview_budget_never_commits_a_vote(self):
        stamp = self.ws.snapshot(self.key[2])["memory"]["stamp"]
        for bad in (True, "900", 899, 32769):
            status, _ = self.post("memory", op="rate", turn=1, value="more", stamp=stamp, budget=bad)
            self.assertEqual(status, 400)
            self.assertEqual(self.ws.snapshot(self.key[2])["memory"]["stamp"], stamp)

    def test_busy_refresh_is_retryable_but_an_edit_is_applied_only_once(self):
        from constraint_relay.storage import LedgerUnavailable
        stamp = self.ws.snapshot(self.key[2])["memory"]["stamp"]
        with patch.object(Workspace, "_snapshot", side_effect=LedgerUnavailable()) as read:
            self.assertEqual(self.post("view")[0], 503)
            self.assertEqual(read.call_count, 2)
            status, reply = self.post("memory", op="rate", turn=1, value="more", stamp=stamp)
            self.assertEqual((status, reply), (200, {"saved": True, "refresh": True}))
            self.assertEqual(read.call_count, 4)
        self.assertEqual(self.ws.snapshot(self.key[2])["memory"]["votes"], 1)
        self.assertEqual(self.post("memory", op="reset", stamp=stamp)[0], 409)
