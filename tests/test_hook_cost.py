"""Check SQLite work and snapshot boundaries without wall-clock thresholds."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import tempfile
from threading import Barrier, Event, get_ident
import unittest
from unittest.mock import patch

from constraint_relay.engine import Ledger, render


class HookCostTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.key = (temp.name, "codex", "main")
        self.ledger = Ledger(temp.name)
        self.addCleanup(self.ledger.close)
        self.db = self.ledger.db

    def expire(self, turn, seq=None):
        return self.ledger.restore_for_turn(*self.key, 3600, "UserPromptSubmit",
                                            active_turn_id=turn, exclude_seq=seq, only_if_expired=True)

    def during_render(self, write, turn=None):
        """Commit a second connection's work inside the first read snapshot."""
        barrier = Barrier(2, timeout=10)
        reader = get_ident()
        renders = []

        def concurrent_writer():
            with closing(Ledger(self.key[0])) as writer:
                writer.db.execute("PRAGMA busy_timeout=0")
                barrier.wait()  # Both ledgers are open.
                barrier.wait()  # The first render is in progress.
                try:
                    return write(writer)
                finally:
                    barrier.wait()  # The reader can now finish.

        def pause(*args):
            if get_ident() == reader:
                renders.append(len(args[0]))
                if len(renders) == 1:
                    barrier.wait()
                    barrier.wait()
            return render(*args)

        with ThreadPoolExecutor(max_workers=1) as pool, patch("constraint_relay.engine.render", pause):
            other = pool.submit(concurrent_writer)
            barrier.wait()
            pack = self.ledger.restore_for_turn(*self.key, 3600, "compact" if turn else "resume",
                                                active_turn_id=turn)
            return pack, renders, other.result()

    def test_quiet_submit_avoids_history_scan_and_writes_across_offer_counts(self):
        sid = self.ledger.session(*self.key, create=True)
        other = self.ledger.session(*self.key[:2], "other", create=True)
        self.db.execute("BEGIN")
        self.db.executemany(
            "INSERT INTO sources(session_id,seq,event_key,body,digest,created,turn_id) "
            "VALUES(?,?,?,'Continue.', 'd',0,?)",
            ((sid, i, str(i), str(i)) for i in range(1, 10001)))
        self.db.executemany(
            "INSERT INTO sources(session_id,seq,event_key,body,digest,created) "
            "VALUES(?,?,?,'For this turn only, use yarn.', 'd',0)",
            ((other, i, str(i)) for i in range(1, 101)))
        self.db.execute("COMMIT")
        for offers in (0, 1, 64, 65, 100):
            with self.subTest(offers=offers):
                self.db.execute("INSERT OR IGNORE INTO turn_only_offers "
                                "SELECT id FROM sources WHERE session_id=? AND seq<=?", (other, offers))
                changes = self.db.total_changes
                # Allow indexed probes, interrupt a walk of the 10,000 local sources.
                self.db.set_progress_handler(lambda: 1, 2000)
                try:
                    self.assertIsNone(self.expire("10000", 10000))
                    self.assertIsNone(self.expire(None))
                finally:
                    self.db.set_progress_handler(None, 0)
                self.assertEqual(self.db.total_changes, changes)
        self.assertEqual(self.db.execute("SELECT count(*) FROM turn_leases").fetchone()[0], 0)

    def test_submit_waits_for_an_offer_already_staged_by_another_writer(self):
        self.ledger.record(*self.key, "For this turn only, answer in English.", turn_id="old")
        seq = self.ledger.record(*self.key, "Continue.", turn_id="now")
        staged = Barrier(2, timeout=10)
        publish = Event()

        def pending_offer():
            # A compact from a previous installation can still be in flight.
            with closing(Ledger(self.key[0])) as writer:
                writer.db.execute("BEGIN IMMEDIATE")
                writer.db.execute("INSERT INTO turn_only_offers SELECT id FROM sources WHERE seq=1")
                staged.wait()
                self.assertTrue(publish.wait(timeout=10))
                writer.db.execute("COMMIT")

        def trace(sql):
            if sql == "BEGIN IMMEDIATE":
                publish.set()

        with ThreadPoolExecutor(max_workers=1) as pool:
            other = pool.submit(pending_offer)
            staged.wait()
            self.db.set_trace_callback(trace)
            try:
                pack = self.expire("now", seq)
            finally:
                publish.set()
                self.db.set_trace_callback(None)
            other.result()
        self.assertIsNotNone(pack)
        self.assertIn("expired", pack.text)
        self.assertNotIn("English", pack.text)
        self.assertIsNone(self.expire("now", seq))

    def test_only_an_offered_rule_from_another_turn_advances_the_watermark(self):
        self.ledger.record(*self.key, "For this turn only, answer in English.", turn_id="a")
        self.assertIsNone(self.expire("b"))
        self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="a")
        changes = self.db.total_changes
        self.assertIsNone(self.expire("a"))
        self.assertEqual(self.db.total_changes, changes)
        self.assertIn("expired", self.expire("b").text)
        changes = self.db.total_changes
        self.assertIsNone(self.expire("c"))
        self.assertEqual(self.db.total_changes, changes)
        self.ledger.record(*self.key, "For this turn only, use yarn.", turn_id="d")
        self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="d")
        self.assertIn("expired", self.expire("e").text)
        self.assertEqual(self.db.execute("SELECT expired_through_seq FROM turn_leases").fetchone()[0], 2)

    def test_unrelated_offers_and_legacy_null_turn_ids(self):
        other = self.ledger.session(*self.key[:2], "other", create=True)
        self.ledger.record(*self.key, "For this turn only, answer in English.")
        for count in (1, 100):
            self.db.execute("BEGIN")
            self.db.executemany(
                "INSERT INTO sources(session_id,seq,event_key,body,digest,created) "
                "VALUES(?,?,?,'For this turn only, use yarn.', 'd',0)",
                ((other, i, str(i)) for i in range(count, count * 2)))
            self.db.execute("INSERT OR IGNORE INTO turn_only_offers "
                            "SELECT id FROM sources WHERE session_id=?", (other,))
            self.db.execute("COMMIT")
            self.assertIsNone(self.expire("next"))
        self.ledger.pack(*self.key)
        self.assertIn("expired", self.expire("next").text)
        self.assertIsNone(self.expire("later"))

    def test_compact_rechecks_an_offer_committed_while_rendering(self):
        self.ledger.record(*self.key, "For this turn only, answer in English.", turn_id="old")
        self.ledger.record(*self.key, "For this turn only, use yarn.", turn_id="now")

        def publish(writer):
            # Only the offer changes, not the session or its latest source.
            writer.db.execute("INSERT INTO turn_only_offers SELECT id FROM sources WHERE seq=1")

        pack, _, _ = self.during_render(publish, "now")
        self.assertIn("expired", pack.text)
        self.assertNotIn("English", pack.text)
        self.assertIn("use yarn.", pack.text)
        self.assertIsNone(self.expire("now"))
        self.assertIn("expired", self.expire("next").text)
        self.assertEqual(self.db.execute("SELECT count(*) FROM deliveries").fetchone()[0], 2)

    def test_late_compact_cannot_replay_expired_rule_or_expire_a_newer_offer(self):
        self.ledger.record(*self.key, "For this turn only, answer in English.", turn_id="old")
        self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="old")

        def next_turn(writer):
            seq = writer.record(*self.key, "For this turn only, use yarn.", turn_id="now")
            expiry = writer.restore_for_turn(*self.key, 3600, "UserPromptSubmit",
                                             active_turn_id="now", exclude_seq=seq, only_if_expired=True)
            self.assertIn("expired", expiry.text)
            current = writer.restore_for_turn(*self.key, 3600, "compact", active_turn_id="now")
            self.assertIn("use yarn.", current.text)

        stale, _, _ = self.during_render(next_turn, "old")
        self.assertEqual(stale.text, "")
        self.assertIsNone(self.expire("old", 1))  # Delayed retry of the older submit.
        self.assertEqual(tuple(self.db.execute("SELECT turn_id,expired_through_seq FROM turn_leases")
                               .fetchone()), ("now", 1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM deliveries").fetchone()[0], 3)
        self.assertIn("expired", self.expire("later").text)
        self.assertIsNone(self.expire("later"))

    def test_late_first_compact_cannot_offer_after_a_quiet_submit(self):
        self.ledger.record(*self.key, "For this turn only, answer in English.", turn_id="old")

        def next_turn(writer):
            seq = writer.record(*self.key, "Continue.", turn_id="now")
            self.assertIsNone(writer.restore_for_turn(*self.key, 3600, "UserPromptSubmit",
                                                     active_turn_id="now", exclude_seq=seq,
                                                     only_if_expired=True))

        stale, _, _ = self.during_render(next_turn, "old")
        self.assertEqual(stale.text, "")
        self.assertIsNone(self.db.execute("SELECT 1 FROM turn_only_offers").fetchone())
        self.assertIsNone(self.db.execute("SELECT 1 FROM deliveries").fetchone())

    def test_expiry_without_a_new_capture_blocks_replay_of_the_same_source(self):
        self.ledger.record(*self.key, "For this turn only, answer in English.", turn_id="old")
        self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="old")

        def advance(writer):
            return writer.restore_for_turn(*self.key, 3600, "compact", active_turn_id="new")

        stale, _, newer = self.during_render(advance, "old")
        self.assertIn("expired", newer.text)
        self.assertNotIn("English", stale.text)
        self.assertNotIn("English", self.ledger.pack(*self.key, active_turn_id="old").text)
        self.assertNotIn("English", self.ledger.pack(*self.key).text)

    def test_competing_compacts_consume_one_expiry(self):
        self.ledger.record(*self.key, "For this turn only, answer in English.", turn_id="old")
        self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="old")
        self.ledger.record(*self.key, "For this turn only, use yarn.", turn_id="now")

        def first(writer):
            return writer.restore_for_turn(*self.key, 3600, "compact", active_turn_id="now")

        later, _, earlier = self.during_render(first, "now")
        self.assertIn("expired", earlier.text)
        self.assertNotIn("expired", later.text)
        for pack in (earlier, later):
            self.assertIn("use yarn.", pack.text)
            self.assertNotIn("English", pack.text)
        self.assertIn("expired", self.expire("next").text)
        self.assertIsNone(self.expire("next"))

    def test_failure_after_staging_receipt_and_offer_rolls_back_the_whole_handoff(self):
        self.ledger.record(*self.key, "For this turn only, answer in English.", turn_id="old")
        self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="old")
        self.ledger.record(*self.key, "For this turn only, use yarn.", turn_id="now")
        deliver = self.ledger._deliver

        def fail(*args):
            deliver(*args)
            raise RuntimeError("interrupted after delivery")

        with patch.object(self.ledger, "_deliver", fail):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="now")
        self.assertFalse(self.db.in_transaction)
        self.assertIsNone(self.db.execute("SELECT 1 FROM turn_leases").fetchone())
        self.assertEqual(self.db.execute("SELECT count(*) FROM turn_only_offers").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM deliveries").fetchone()[0], 1)
        retry = self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="now")
        self.assertIn("expired", retry.text)
        self.assertIn("use yarn.", retry.text)
        self.assertIsNone(self.expire("now"))
        self.assertIn("expired", self.expire("later").text)

    def test_reused_turn_identity_cannot_revive_an_expired_offer(self):
        self.ledger.record(*self.key, "For this turn only, answer in English.", turn_id="repeat")
        self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="repeat")
        self.ledger.record(*self.key, "Always reply in Chinese.", turn_id="next")
        self.assertIn("expired", self.expire("next", 2).text)
        self.ledger.record(*self.key, "Continue.", turn_id="repeat")
        pack = self.ledger.restore_for_turn(*self.key, 3600, "compact", active_turn_id="repeat")
        self.assertNotIn("English", pack.text)
        self.assertIn("Chinese", pack.text)

    def test_unrelated_receipt_does_not_repeat_reconciliation(self):
        other = (*self.key[:2], "other")
        self.ledger.record(*self.key, "Use npm.", turn_id="now")
        self.ledger.record(*other, "Use yarn.")

        def receipt(writer):
            return writer.restore_for_turn(*other, 3600, "resume")

        for turn in (None, "now"):
            with self.subTest(turn=turn):
                pack, renders, unrelated = self.during_render(receipt, turn)
                self.assertEqual(renders, [1])
                self.assertIn("npm", pack.text)
                self.assertNotIn("yarn", pack.text)
                self.assertIn("yarn", unrelated.text)

    def test_forget_and_recreate_with_identical_tail_drops_the_pending_handoff(self):
        def replace(writer):
            writer.forget(*self.key)
            writer.record(*self.key, "Use yarn.")
            writer.record(*self.key, "Continue.")

        # SQLite may reuse rowids. Even the time and last digest can coincide.
        with patch("constraint_relay.engine.time.time", return_value=1):
            self.ledger.record(*self.key, "Use npm.")
            self.ledger.record(*self.key, "Continue.")
            stale, _, _ = self.during_render(replace)
        self.assertEqual(stale.text, "")
        self.assertIsNone(self.db.execute("SELECT 1 FROM deliveries").fetchone())
        fresh = self.ledger.restore_for_turn(*self.key, 3600, "resume")
        self.assertIn("yarn", fresh.text)
        self.assertNotIn("npm", fresh.text)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_resume_allows_capture_during_render_then_checks_the_snapshot(self):
        self.ledger.record(*self.key, "Use npm.")

        def capture(writer):
            writer.record(*self.key, "Use pnpm instead of npm.")

        result, renders, _ = self.during_render(capture)
        self.assertEqual(renders, [1, 2])
        self.assertEqual(result.text, self.ledger.preview(*self.key).pack.text)
        self.assertIn('"package_manager":"pnpm"', result.text)
        receipts = self.db.execute("SELECT seq,coverage FROM deliveries").fetchall()
        self.assertEqual([r["seq"] for r in receipts], [2])
        self.assertEqual(json.loads(receipts[0]["coverage"])["spans"], [[2, 0, len("Use pnpm instead of npm.")]])
