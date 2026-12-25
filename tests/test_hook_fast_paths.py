"""Deterministic work bounds and lifecycle checks on disposable hook stores."""
from contextlib import closing
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


class HookFastPaths(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.key = (folder.name, "codex", "main")
        self.ledger = Ledger(folder.name)
        self.addCleanup(self.ledger.close)
        self.db = self.ledger.db

    def submit(self, turn, prompt):
        fields = dict(cwd=self.key[0], session_id=self.key[2], turn_id=turn, prompt=prompt)
        return handle("codex", "UserPromptSubmit", fields, self.ledger.home, 900)

    def test_exact_turn_already_sent_or_outside_boundary_skips_scan(self):
        self.ledger.record(*self.key, "The accent color is violet.")
        self.ledger.record(*self.key, "The header is blue.")
        self.ledger.pack(*self.key, 900, "compact", exclude_seq=2, compacted_through=1)
        with patch.object(Ledger, "_history", side_effect=AssertionError("unexpected history")), \
                patch("constraint_relay.lookback._within_bounds", side_effect=AssertionError("counted rows")):
            self.assertFalse(self.submit("a", "What did I say in turn #1?"))
            self.assertFalse(self.submit("b", "我第２轮说了什么？"))
            self.assertFalse(self.submit("c", "What did I say in turn 9999?"))

    def test_omitted_turn_still_checked_and_exact_submit_retry_is_quiet(self):
        quote = "The accent color is violet."
        self.ledger.record(*self.key, quote)
        self.ledger.record(*self.key, "Keep the original report.")
        pack = self.ledger.pack(*self.key, 900, "compact", exclude_seq=1)
        self.assertTrue(pack.text)
        self.assertNotIn(quote, pack.text)
        self.ledger.pack(*self.key, 3600, "manual")
        question = "What did I say in turn #1?"
        self.assertIn(quote, self.submit("ask", question)["hookSpecificOutput"]["additionalContext"])
        with patch.object(Ledger, "_history", side_effect=AssertionError("retried lookup")):
            self.assertFalse(self.submit("ask", question))
        self.assertEqual(self.ledger.status(*self.key)["sources"], 3)

    def test_duplicate_handoffs_do_not_prepare_another_snapshot(self):
        self.ledger.record(*self.key, "For this turn only, use yarn.", turn_id="a")
        restore = self.ledger.restore_for_turn
        for event in ("compact", "resume"):
            self.assertTrue(restore(*self.key, 900, event, active_turn_id="a", event_id="one").text)
            changes = self.db.total_changes
            with patch.object(Ledger, "_history", side_effect=AssertionError("duplicate handoff")):
                self.assertFalse(restore(*self.key, 900, event, active_turn_id="b", event_id="one").text)
            self.assertEqual(self.db.total_changes, changes)
        self.assertIn("expired", self.submit("b", "Continue.")["hookSpecificOutput"]["additionalContext"])

    def test_competing_compact_can_win_after_the_initial_probe(self):
        self.ledger.record(*self.key, "Keep the layout unchanged.")
        prepare = self.ledger._tentative_view

        def competing(*args):
            view = prepare(*args)
            with closing(Ledger(self.ledger.home)) as peer:
                self.assertTrue(peer.restore_for_turn(*self.key, 900, "compact", event_id="one").text)
            return view

        with patch.object(self.ledger, "_tentative_view", competing):
            self.assertFalse(self.ledger.restore_for_turn(*self.key, 900, "compact", event_id="one").text)
        self.assertEqual(self.db.execute("SELECT count(*) FROM deliveries").fetchone()[0], 1)

    def test_failed_compact_does_not_reserve_the_event_id(self):
        self.ledger.record(*self.key, "Keep the original report.")
        restore = self.ledger.restore_for_turn
        with patch.object(self.ledger, "_deliver", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                restore(*self.key, 900, "compact", event_id="one")
        self.assertTrue(restore(*self.key, 900, "compact", event_id="one").text)
        self.assertFalse(restore(*self.key, 900, "compact", event_id="one").text)

    def test_unrelated_offers_cannot_force_a_walk_of_local_or_global_history(self):
        sid = self.ledger.session(*self.key, create=True)
        other = self.ledger.session(*self.key[:2], "other", create=True)
        with self.ledger._writer():
            self.db.executemany(
                "INSERT INTO sources(session_id,seq,event_key,body,digest,created) VALUES(?,?,?,'x','d',0)",
                ((s, i, str(i)) for s in (sid, other) for i in range(1, 4001)))
            self.db.execute("INSERT INTO turn_only_offers SELECT id FROM sources WHERE session_id=?", (other,))
        for expected in (None, 1):
            if expected:
                self.db.execute("INSERT INTO turn_only_offers SELECT id FROM sources "
                                "WHERE session_id=? AND seq=1", (sid,))
            self.db.set_progress_handler(lambda: 1, 500)
            try:
                self.assertEqual(self.ledger._pending_expiry(sid, "new", 0), expected)
                self.assertIsNone(self.ledger._pending_expiry(sid, "new", 1))
            finally:
                self.db.set_progress_handler(None, 0)

    def test_preexisting_and_late_legacy_offers_follow_the_session(self):
        for turn in (None, "other", "current"):
            self.ledger.record(*self.key, "For this turn only, use yarn.", turn_id=turn)
        sid = self.ledger.session(*self.key)
        # Simulate the old one-column table and a writer that stays open during upgrade.
        self.db.executescript("""
            DROP TRIGGER IF EXISTS index_turn_offer;
            DROP TABLE IF EXISTS turn_offer_index;
            INSERT INTO turn_only_offers SELECT id FROM sources WHERE seq=1;
        """)
        with closing(Ledger(self.ledger.home)) as upgraded:
            self.assertEqual(upgraded._pending_expiry(sid, "current", 0), 1)
            self.db.execute("INSERT INTO turn_only_offers SELECT id FROM sources WHERE seq>1")
            self.assertEqual(upgraded._pending_expiry(sid, "current", 0), 2)
            self.assertEqual(upgraded._pending_expiry(sid, "next", 0), 3)
            self.assertIsNone(upgraded._pending_expiry(sid, "current", 2))
            upgraded.forget(*self.key)
            self.assertIsNone(upgraded._pending_expiry(sid, "next", 0))
            self.assertIsNone(self.db.execute("SELECT 1 FROM turn_offer_index").fetchone())
            self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
