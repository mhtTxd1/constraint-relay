"""A stdio process follows one conversation, even when a host reuses its name."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import checkpoint, mcp
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


NOTE = [dict(turn=1, state="check", note="Review the draft.")]
SAVE = dict(through=1, items=NOTE)


class MCPLifetimeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        self.home = self.project / "synthetic"
        self.key = self.project, "codex", "reused"

    def server(self, *, checkpoints=True):
        return mcp._Server(self.project, self.home, *self.key[1:], 3600, checkpoints)

    def document(self, server, name="relay_context", **args):
        reply = server.call(name, args)
        self.assertFalse(reply["isError"], reply)
        return json.loads(reply["content"][0]["text"])

    def rejected(self, server):
        for name, args in (("relay_context", {}), ("relay_turn", {"turn": 1}),
                           ("relay_search", {"query": "draft"}), ("relay_read_checkpoint", {}),
                           ("relay_save_checkpoint", SAVE)):
            with self.subTest(tool=name):
                reply = server.call(name, args)
                self.assertTrue(reply["isError"], reply)
                self.assertEqual(set(json.loads(reply["content"][0]["text"])), {"error"})
                self.assertNotIn("CANARY", str(reply))
                self.assertNotIn(str(self.home), str(reply))

    def files(self):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.home.iterdir()}

    def test_wait_for_first_record_then_pin_without_writing(self):
        server = self.server()
        self.assertEqual(self.document(server)["through"], 0)
        self.assertFalse(self.document(server, "relay_read_checkpoint")["found"])
        self.assertTrue(server.call("relay_save_checkpoint", SAVE)["isError"])
        self.assertFalse(self.home.exists())
        with closing(Ledger(self.home)) as ledger:
            ledger.record(self.project, "codex", "other", "Other draft.")
            self.assertEqual(self.document(server)["through"], 0)
            ledger.record(*self.key, "Write the draft.")
        before = self.files()
        self.assertEqual(self.document(server)["through"], 1)
        self.assertFalse(self.document(server, "relay_read_checkpoint")["found"])
        self.assertEqual(self.document(self.server(checkpoints=False))["through"], 1)
        self.assertEqual(self.files(), before)
        with closing(Ledger(self.home)) as ledger:
            ledger.forget(*self.key)
            ledger.record(*self.key, "Write the CANARY draft.")
        self.rejected(server)

    def test_missing_ledger_does_not_fall_back_to_an_unbound_save(self):
        server = self.server()
        save = checkpoint.save

        def first_record(*args, **kwargs):
            with closing(Ledger(self.home)) as ledger:
                ledger.record(*self.key, "Write the draft.")
            return save(*args, **kwargs)

        def recreate(project):
            with closing(Ledger(self.home)) as ledger:
                ledger.forget(*self.key)
                ledger.record(*self.key, "Write the draft.")

        with patch.object(checkpoint, "save", side_effect=first_record) as start, \
                patch.object(checkpoint, "_head", side_effect=recreate) as probe, \
                patch("constraint_relay.engine.time.time", return_value=123):
            self.assertTrue(server.call("relay_save_checkpoint", SAVE)["isError"])
            start.assert_called_once()
            probe.assert_called_once()
        self.assertFalse(self.document(self.server(), "relay_read_checkpoint")["found"])

    def test_unreadable_start_cannot_be_mistaken_for_an_empty_binding(self):
        self.home.mkdir()
        path = self.home / "ledger.sqlite3"
        path.write_bytes(b"invalid synthetic database")
        before = self.files()
        server = self.server()
        self.assertEqual(self.files(), before)
        path.unlink()
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*self.key, "Write the CANARY draft.")
            self.rejected(server)
            self.assertEqual(self.document(self.server())["through"], 1)

    def test_pin_at_start_even_before_first_call_and_reject_recycled_rowid(self):
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*self.key, "Original draft.")
            sid = ledger.session(*self.key)
            server = self.server()
            reader = self.server(checkpoints=False)
            ledger.forget(*self.key)
            ledger.record(*self.key, "Write the CANARY draft.")
            self.assertEqual(ledger.session(*self.key), sid)
            fresh = self.server()
            new = [dict(turn=1, state="next", note="CANARY")]
            self.assertTrue(self.document(fresh, "relay_save_checkpoint", through=1, items=new)["saved"])
            version = ledger.db.execute("PRAGMA data_version").fetchone()[0]
            self.rejected(server)
            self.assertTrue(reader.call("relay_context", {})["isError"])
            self.assertEqual(ledger.db.execute("PRAGMA data_version").fetchone()[0], version)
            self.assertEqual(self.document(fresh, "relay_read_checkpoint")["items"], new)
            self.assertIn("CANARY", str(self.document(fresh)))

    def test_gemini_clear_revokes_even_while_archive_survives(self):
        self.key = self.project, "gemini", "reused"
        with closing(Ledger(self.home)) as ledger:
            def event(name):
                ledger.gemini_event(self.project, self.key[-1], name, 3600, event_id=name)
            event("startup")
            server = self.server()
            self.assertEqual(self.document(server)["through"], 0)
            ledger.record(*self.key, "Write the draft.")
            event("PreCompress")
            event("resume")
            self.assertTrue(self.document(server, "relay_save_checkpoint", **SAVE)["saved"])
            event("clear")
            self.assertIsNone(ledger.session(*self.key))
            self.rejected(server)
            ledger.record(*self.key, "Write the CANARY draft.")
            self.rejected(server)
            self.assertFalse(self.document(self.server(), "relay_read_checkpoint")["found"])
            self.assertEqual(ledger.db.execute("SELECT count(*) FROM checkpoints").fetchone()[0], 1)

    def test_legacy_resume_needs_a_captured_prompt_and_reconnect(self):
        for agent, event in (("codex", "UserPromptSubmit"), ("gemini", "BeforeAgent")):
            with self.subTest(agent=agent):
                self.home = self.project / agent
                self.key = self.project, agent, "legacy"
                payload = dict(cwd=str(self.project), session_id=self.key[-1])
                with closing(Ledger(self.home)) as ledger:
                    ledger.record(*self.key, "Write the draft.")
                    checkpoint.save(self.project, self.home, *self.key[1:], 1, NOTE)
                    ledger.db.execute("DROP TABLE hook_generations")
                before = self.files()
                early, delayed = self.server(), self.server()
                self.rejected(early)
                self.assertIn("reconnect", str(early.call("relay_context", {})))
                self.assertEqual(self.files(), before)

                # Resume creates the table but does not mint a token for an old row.
                handle(agent, "SessionStart", dict(payload, source="resume", event_id="resume"), self.home)
                resumed = self.server()
                self.rejected(resumed)
                handle(agent, event, dict(payload, prompt="Check the glossary.", event_id="new"), self.home)
                before = self.files()
                for server in (early, delayed, resumed):
                    self.rejected(server)
                fresh = self.server()
                self.assertEqual(self.document(fresh)["through"], 2)
                self.assertIn("Write the draft.", str(self.document(fresh, "relay_turn", turn=1)))
                self.assertIn("Check the glossary.", str(self.document(fresh, "relay_turn", turn=2)))
                report = self.document(fresh, "relay_read_checkpoint")
                self.assertEqual(report["items"], NOTE)
                self.assertTrue(report["stale"])
                self.assertEqual(self.files(), before)
                self.assertTrue(self.document(fresh, "relay_save_checkpoint", through=2, items=NOTE)["saved"])

    def test_missing_token_cannot_be_adopted_after_identical_recreation(self):
        with closing(Ledger(self.home)) as ledger, patch("constraint_relay.engine.time.time", return_value=123):
            ledger.record(*self.key, "Write the draft.")
            ledger.db.execute("DELETE FROM hook_generations")
            server = self.server()
            ledger.forget(*self.key)
            ledger.record(*self.key, "Write the draft.")
            self.rejected(server)
            self.assertFalse(self.document(self.server(), "relay_read_checkpoint")["found"])

    def test_replacement_during_save_even_with_identical_anchors(self):
        with closing(Ledger(self.home)) as ledger, patch("constraint_relay.engine.time.time", return_value=123):
            def record():
                ledger.record(*self.key, "Write the draft.")
                return tuple(ledger.db.execute("SELECT * FROM sources").fetchone())
            original = record()
            server = self.server()

            def recreate(project):
                ledger.forget(*self.key)
                self.assertEqual(record(), original)

            with patch.object(checkpoint, "_head", side_effect=recreate) as probe:
                self.assertTrue(server.call("relay_save_checkpoint", SAVE)["isError"])
                probe.assert_called_once()
            self.assertFalse(self.document(self.server(), "relay_read_checkpoint")["found"])
            self.rejected(server)

    def test_checkpoint_save_preserves_backend_item_and_scope_validation(self):
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*self.key, "Write the draft.")
            server = self.server()
            for name, args in (("_items", (NOTE,)), ("_scope", server.scope)):
                with self.subTest(check=name), patch.object(
                        checkpoint, name, side_effect=ValueError("CANARY")) as check:
                    reply = server.call("relay_save_checkpoint", SAVE)
                    check.assert_called_once_with(*args)
                    self.assertTrue(reply["isError"])
                    self.assertNotIn("CANARY", str(reply))
            self.assertFalse(checkpoint.read(*server.scope)["found"])

    def test_replacement_between_anchor_check_and_insert_cannot_receive_note(self):
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*self.key, "Write the draft.")
            server = self.server()
            anchors = checkpoint._anchors

            def replace(*args):
                stamps = anchors(*args)
                ledger.forget(*self.key)
                ledger.record(*self.key, "Write the CANARY draft.")
                return stamps

            with patch.object(checkpoint, "_anchors", side_effect=replace) as checked:
                self.assertTrue(server.call("relay_save_checkpoint", SAVE)["isError"])
                checked.assert_called_once()
            self.assertFalse(self.document(self.server(), "relay_read_checkpoint")["found"])
            self.rejected(server)

    def test_checkpoint_read_cannot_return_a_racing_replacement(self):
        with closing(Ledger(self.home)) as ledger:
            ledger.record(*self.key, "Write the draft.")
            server = self.server()
            read = checkpoint.read

            def replace(*scope, **kwargs):
                ledger.forget(*self.key)
                ledger.record(*self.key, "Write the CANARY draft.")
                checkpoint.save(*scope, 1, [dict(turn=1, state="next", note="CANARY")])
                with patch.object(checkpoint, "_latest", side_effect=AssertionError("read replacement")):
                    return read(*scope, **kwargs)

            with patch.object(checkpoint, "read", side_effect=replace):
                reply = server.call("relay_read_checkpoint", {})
            self.assertTrue(reply["isError"])
            self.assertNotIn("CANARY", str(reply))
            self.assertIn("CANARY", str(self.document(self.server(), "relay_read_checkpoint")))

    def test_checkpoint_first_observation_and_unrelated_writes(self):
        with closing(Ledger(self.home)) as ledger:
            reader, writer = self.server(), self.server()
            ledger.record(*self.key, "Write the draft.")
            self.assertEqual(self.document(reader, "relay_read_checkpoint")["latest"], 1)

            def unrelated(project):
                ledger.record(project, "codex", "other", "Another draft.")

            with patch.object(checkpoint, "_head", side_effect=unrelated) as probe:
                self.assertTrue(self.document(writer, "relay_save_checkpoint", **SAVE)["saved"])
                probe.assert_called_once()
            ledger.record(*self.key, "Continue.")
            self.assertEqual(self.document(reader)["through"], 2)
            self.assertEqual(self.document(writer, "relay_read_checkpoint")["items"], NOTE)
            ledger.forget(*self.key)
            ledger.record(*self.key, "Write the CANARY draft.")
            self.rejected(reader)
            self.rejected(writer)

    def test_concurrent_append_after_anchor_read_rechecks_only_the_target(self):
        for session in ("other", self.key[-1]):
            with self.subTest(session=session), closing(Ledger(self.home / session)) as ledger:
                ledger.record(*self.key, "Write the draft.")
                scope = self.project, ledger.home, *self.key[1:]
                server = mcp._Server(*scope, 3600, True)
                anchors = checkpoint._anchors

                def append_once(*args):
                    stamps = anchors(*args)
                    if checked.call_count == 1:
                        ledger.record(self.project, "codex", session, "Check the glossary.")
                    return stamps

                with patch.object(checkpoint, "_anchors", side_effect=append_once) as checked:
                    reply = server.call("relay_save_checkpoint", SAVE)
                same = session == self.key[-1]
                self.assertEqual(reply["isError"], same)
                self.assertEqual(checkpoint.read(*scope)["items"], [] if same else NOTE)
                self.assertEqual(self.document(server)["through"], 2 if same else 1)
