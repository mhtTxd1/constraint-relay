"""Submission retries and turn boundaries in disposable hook ledgers."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


AGENTS = ("codex", "claude")
BAN = "Do not publish."
ALLOW = "Publish the site."


class SubmissionIdentity(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="relay-submissions-")
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.ledger = Ledger(self.project / "state")
        self.addCleanup(self.ledger.close)

    def submit(self, agent, prompt, **fields):
        payload = dict(cwd=str(self.project), session_id="s", prompt=prompt, **fields)
        return handle(agent, "UserPromptSubmit", payload, self.ledger.home)

    def sources(self, agent):
        sid = self.ledger.session(self.project, agent, "s")
        return [tuple(row) for row in self.ledger.db.execute(
            "SELECT turn_id,body FROM sources WHERE session_id=? ORDER BY seq", (sid,))]

    def test_reassertion_survives_same_turn_and_an_exact_retry(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                for event, prompt in (("m1", BAN), ("m2", ALLOW), ("m3", BAN), ("m3", BAN)):
                    self.assertEqual(self.submit(agent, prompt, turn_id="t", event_id=event), {})
                self.assertEqual(self.sources(agent), [("t", BAN), ("t", ALLOW), ("t", BAN)])
                start = dict(cwd=str(self.project), session_id="s", source="compact")
                result = handle(agent, "SessionStart", start, self.ledger.home)
                text = result["hookSpecificOutput"]["additionalContext"]
                quotes = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
                self.assertIn((3, BAN), [(row["turn"], row["quote"]) for row in quotes])
                self.assertNotIn(ALLOW, text)

    def test_reuse_across_turns_delayed_retries_and_delimiters(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                pairs = [("a:b", "c"), ("a", "b:c"), ("a", "c"), ("a", "d")]
                for turn, event in pairs + pairs[::-1]:
                    self.assertFalse(self.submit(agent, BAN, turn_id=turn, event_id=event))
                self.assertEqual(self.sources(agent), [(turn, BAN) for turn, _ in pairs])
                self.submit(agent, ALLOW, turn_id="a", event_id="d")
                self.assertEqual(self.sources(agent)[-1], ("a", ALLOW))

    def test_unusable_event_ids_keep_turn_fallback_and_missing_ids_keep_each_prompt(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.submit(agent, BAN, turn_id="t")
                for invalid in (None, "", "   ", "\n", False, True, 42, ["m"], {"id": "m"}):
                    self.submit(agent, BAN, turn_id="t", event_id=invalid)
                self.submit(agent, ALLOW, turn_id="t", generation_id="g1")
                self.submit(agent, BAN, turn_id="t", timestamp="later", generation_id="g2")
                self.submit(agent, BAN)
                self.submit(agent, BAN)
                self.assertEqual(self.sources(agent), [("t", BAN), ("t", ALLOW), (None, BAN), (None, BAN)])

    def test_scoped_identity_is_opaque_and_uses_the_existing_redacted_digest(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                for event, value in (("m1", "TOYVALUE"), ("m1", "TOYOTHER"), ("m2", "TOYOTHER")):
                    self.submit(agent, "Keep token=" + value, turn_id="t", event_id="PRIVATE_FIXTURE-" + event)
                self.assertEqual(self.sources(agent), [("t", "Keep token=[REDACTED]")] * 2)
                sid = self.ledger.session(self.project, agent, "s")
                for row in self.ledger.db.execute("SELECT event_key FROM sources WHERE session_id=?", (sid,)):
                    self.assertNotIn("PRIVATE_FIXTURE", row[0])

    def test_upgrade_preserves_legacy_keys_without_masking_a_new_reassertion(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                key = self.project, agent, "s"
                self.ledger.record(*key, BAN, event_id="event-only")
                for prompt in (BAN, ALLOW):
                    self.ledger.record(*key, prompt, event_id="old-turn", turn_id="old-turn")
                self.submit(agent, BAN, event_id="event-only")
                self.submit(agent, ALLOW, turn_id="old-turn")
                for _ in range(2):
                    self.submit(agent, BAN, turn_id="old-turn", event_id="m3")
                self.submit(agent, BAN, turn_id="old-turn")
                self.assertEqual(self.sources(agent), [
                    (None, BAN), ("old-turn", BAN), ("old-turn", ALLOW), ("old-turn", BAN)])

    def test_reused_event_id_still_expires_a_codex_offer_once(self):
        self.submit("codex", "Always reply in Chinese.", turn_id="base", event_id="language")
        self.submit("codex", "For this reply only, answer in English.", turn_id="live", event_id="language")
        self.submit("codex", "Continue.", turn_id="live", event_id="continue")
        pack = self.ledger.restore_for_turn(self.project, "codex", "s", 3600, "compact", active_turn_id="live")
        self.assertIn("English", pack.text)
        self.assertNotIn("Chinese", pack.text)
        result = self.submit("codex", "Continue.", turn_id="next", event_id="continue")
        text = result["hookSpecificOutput"]["additionalContext"]
        self.assertIn("expired", text)
        self.assertIn("Chinese", text)
        self.assertNotIn("English", text)
        self.assertFalse(self.submit("codex", "Continue.", turn_id="next", event_id="continue"))
        self.assertFalse(self.submit("codex", "Continue.", turn_id="live", event_id="continue"))
        self.assertEqual(len(self.sources("codex")), 4)

    def test_other_adapters_keep_their_existing_message_scope(self):
        for agent in ("deepseek", "doubao", "workbuddy", "gemini"):
            with self.subTest(agent=agent):
                for turn in ("first", "second"):
                    if agent == "gemini":
                        payload = dict(cwd=str(self.project), session_id="s", prompt=BAN,
                                       turn_id=turn, timestamp="same")
                        handle(agent, "BeforeAgent", payload, self.ledger.home)
                    elif agent == "workbuddy":
                        self.submit(agent, BAN, turn_id=turn, generation_id="same")
                    else:
                        self.submit(agent, BAN, turn_id=turn, event_id="same")
                self.assertEqual(self.sources(agent), [(None if agent == "gemini" else "first", BAN)])
