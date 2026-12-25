"""Stable host event identities, mixed-version writers and forget cascades."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


class HookMarkers(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.home = self.project / "ledger"
        self.ledger = Ledger(self.home)
        self.addCleanup(self.ledger.close)
        self.db = self.ledger.db

    def fire(self, agent, event, ident, session="same", **payload):
        fields = dict(cwd=str(self.project), session_id=session, event_id=ident, **payload)
        out = handle(agent, event, fields, self.home)
        return out.get("hookSpecificOutput", {}).get("additionalContext", "")

    def test_distinct_messages_can_reassert_the_original_value_in_one_turn(self):
        for agent, key in (("doubao", "event_id"), ("workbuddy", "event_id"),
                           ("workbuddy", "generation_id"), ("deepseek", "event_id")):
            with self.subTest(agent=agent, key=key):
                for n, text in ((1, "Use npm."), (2, "Use pnpm."), (3, "Use npm."), (3, "Use npm.")):
                    extra = {"generation_id": f"g{n}"} if key == "generation_id" else {}
                    self.assertFalse(self.fire(agent, "UserPromptSubmit", None if extra else f"e{n}",
                                               key, turn_id="same-turn", prompt=text, **extra))
                view = self.ledger.preview(self.project, agent, key)
                self.assertEqual(view.revision, 3)
                self.assertIn("Use npm.", view.pack.text)
                self.assertNotIn("Use pnpm.", view.pack.text)

    def test_resume_retries_do_not_charge_multiple_handoffs_or_block_compact(self):
        for agent in ("codex", "claude", "deepseek", "workbuddy", "gemini"):
            with self.subTest(agent=agent):
                self.ledger.record(self.project, agent, "same", "Never publish.")
                def resume(ident):
                    return self.fire(agent, "SessionStart", ident, source="resume")
                self.assertTrue(resume("life-1"))
                self.assertFalse(resume("life-1"))
                self.assertTrue(resume("life-2"))
                self.assertTrue(resume(None))
                if agent != "gemini":
                    self.assertTrue(self.fire(agent, "SessionStart", "life-1", source="compact"))

    def test_deepseek_live_override_and_expiry_require_an_identified_turn(self):
        def submit(n, text):
            return self.fire("deepseek", "UserPromptSubmit", f"m{n}", turn_id=f"live{n}", prompt=text)
        def compact(turn):
            return self.fire("deepseek", "SessionStart", None, source="compact", turn_id=turn)
        self.assertFalse(submit(1, "Always reply in Chinese."))
        self.assertFalse(submit(2, "For this reply only, answer in English."))
        self.assertIn("Chinese", compact(None))
        current = compact("live2")
        self.assertIn("English", current)
        self.assertIn('"scope":"turn-only"', current)
        self.assertNotIn("Chinese", current)
        expiry = submit(3, "Review the README.")
        self.assertIn("expired", expiry)
        self.assertIn("Chinese", expiry)
        self.assertNotIn("English", expiry)
        self.assertNotIn("README", expiry)
        self.assertFalse(submit(3, "Review the README."))
        self.assertFalse(compact("live2"))
        self.assertNotIn("English", compact("live3"))
        self.assertFalse(submit(4, "Continue."))

    def test_prepared_compact_ids_are_local_and_never_rearm_on_retry(self):
        for agent in ("codex", "claude"):
            for session in ("book", "library"):
                with self.subTest(agent=agent, session=session):
                    key = self.project, agent, session
                    self.ledger.record(*key, "Never change release notes.")
                    def prepare(ident):
                        return self.fire(agent, "SessionStart", ident, session, source="compact")

                    self.assertIn("Never change", prepare("one"))
                    self.assertFalse(prepare("one"))
                    self.assertIn("Never change", prepare("two"))
                    self.assertFalse(prepare("one"))
                    # No reliable marker ID means we cannot tell repeated
                    # callbacks from two actual compactions on the same text.
                    self.assertTrue(prepare(None))
                    self.assertTrue(prepare(None))
                    self.ledger.forget(*key)
                    self.assertEqual(self.db.execute("SELECT count(*) FROM hook_marks").fetchone()[0], 0)

    def test_clear_does_not_replay_an_old_prompt_or_erase_new_work_on_retry(self):
        def submit(ident, text):
            return self.fire("gemini", "BeforeAgent", ident, prompt=text)
        before = "Use red headings."
        after = "Use a separate glossary."
        self.assertFalse(submit("old", before))
        self.assertFalse(self.fire("gemini", "PreCompress", "old-marker"))
        self.assertFalse(self.fire("gemini", "SessionStart", "reset", source="clear"))
        self.assertFalse(submit("old", before))
        self.assertFalse(submit("new", after))
        self.assertFalse(self.fire("gemini", "SessionStart", "reset", source="clear"))
        self.assertFalse(self.fire("gemini", "PreCompress", "old-marker"))
        self.assertFalse(submit("new-2", "Continue."))
        self.assertFalse(self.fire("gemini", "PreCompress", "new-marker"))
        text = submit("new-3", "Continue.")
        self.assertIn(after, text)
        self.assertNotIn(before, text)

        # Forget each retained session, including the archive, and verify no
        # duplicate-detection or prompt-generation data survives its owner.
        names = [r[0] for r in self.db.execute("SELECT session FROM sessions")]
        self.assertEqual(len(names), 2)
        for name in names:
            self.assertTrue(self.ledger.forget(self.project, "gemini", name)["forgot_session"])
        for table in ("hook_generations", "hook_marks", "compression_pending",
                      "compression_boundaries", "sources", "deliveries"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_upgrade_with_a_legacy_pending_marker(self):
        key = self.project, "gemini", "same"
        self.ledger.record(*key, "Keep the copy offline.", "before")
        sid = self.ledger.session(*key)
        # v0.7 uses the one-column INSERT with no explicit column list.
        self.db.execute("DELETE FROM hook_generations WHERE session_id=?", (sid,))
        self.db.execute("INSERT OR IGNORE INTO compression_pending VALUES(?)", (sid,))
        self.assertFalse(self.fire("gemini", "BeforeAgent", "before", prompt="Keep the copy offline."))
        text = self.fire("gemini", "BeforeAgent", "next", prompt="Continue.")
        self.assertIn("Keep the copy offline.", text)
        self.assertFalse(self.fire("gemini", "BeforeAgent", "next-2", prompt="Continue."))
        self.assertFalse(self.db.execute("SELECT * FROM compression_pending").fetchall())
