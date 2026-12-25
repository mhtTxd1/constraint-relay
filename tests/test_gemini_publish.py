"""Gemini publication races and stable SessionStart retries on disposable ledgers."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import question
from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


# Only the rule fits the base handoff. The question can recover both omitted facts.
RULE = "Always print the following labels on one line in the report " + " ".join(
    f"Zone-{i:02}" for i in range(76)) + "."
FACTS = ("The orchard gate color is blue.", "The river ferry departs at 10:30.")
ASK = "What color is the orchard gate and when does the river ferry depart?"


class GeminiPublishTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.session = "guide"
        self.peer = Ledger(self.project / "state")
        self.addCleanup(self.peer.close)
        self.peer.db.execute("PRAGMA busy_timeout=200")

    def fire(self, event, ident, **fields):
        payload = dict(cwd=str(self.project), session_id=self.session, event_id=ident, **fields)
        out = handle("gemini", event, payload, self.peer.home, 900)
        return out.get("hookSpecificOutput", {}).get("additionalContext", "")

    def submit(self, ident, text):
        return self.fire("BeforeAgent", ident, prompt=text)

    def inline(self, action):
        update(self.peer, self.project, "gemini", None, "assist", value="host")
        for n, text in enumerate((RULE, *FACTS)):
            self.assertFalse(self.submit(f"seed-{n}", text))
        self.assertFalse(self.fire("PreCompress", "marker"))
        followup = question.followup
        fired, other = False, None

        def after_lookup(*args, **kwargs):
            nonlocal fired, other
            result = followup(*args, **kwargs)
            if not fired and kwargs.get("inline") is not None:
                self.assertTrue(result, "expected a real supplemental candidate")
                fired = True
                other = action()  # Another connection runs before the original hook resumes.
            return result

        with patch.object(question, "followup", after_lookup):
            text = self.submit("ask", ASK)
        self.assertTrue(fired, "inline lookup was not reached")
        return text, other

    def assert_base_only(self, text):
        self.assertTrue(RULE in text, "missing base handoff")
        self.assertEqual([fact for fact in FACTS if fact in text], [])
        self.assertLessEqual(len(text.encode()), 900)
        sid = self.peer.session(self.project, "gemini", self.session)
        rows = self.peer.db.execute("SELECT event,bytes FROM deliveries WHERE session_id=?", (sid,))
        self.assertEqual([tuple(r) for r in rows], [("compact", len(text.encode()))])
        self.assertFalse(self.peer.question_receipts(sid))
        self.assertFalse(self.submit("later", "Continue."))

    def test_disabling_assist_after_lookup_preserves_only_the_base(self):
        def disable():
            update(self.peer, self.project, "gemini", None, "assist", value="off")

        text, _ = self.inline(disable)
        self.assert_base_only(text)

    def test_new_prompt_gets_the_handoff_and_old_draft_spends_nothing(self):
        stale, fresh = self.inline(lambda: self.submit("next", "Include a short summary."))
        self.assertFalse(stale)
        self.assert_base_only(fresh)
        answer = self.submit("next-question", ASK)
        for fact in FACTS:
            self.assertIn(fact, answer)

    def test_identical_question_retry_does_not_displace_the_original(self):
        text, retry = self.inline(lambda: self.submit("ask", ASK))
        self.assertFalse(retry)
        for line in (RULE, *FACTS):
            self.assertIn(line, text)
        self.assertFalse(self.submit("ask", ASK))
        status = self.peer.status(self.project, "gemini", self.session)
        self.assertEqual(status["sources"], 4)
        self.assertEqual(status["last_assisted_question"]["turns"], [2, 3])
        self.assertFalse(self.submit("another", ASK))

    def check_replay(self, source):
        new = "Use green headings."
        self.assertFalse(self.submit("new", new))
        self.assertFalse(self.fire("PreCompress", "fresh"))
        self.assertFalse(self.fire("SessionStart", "original", source=source))
        text = self.submit("next", "Continue.")
        self.assertIn(new, text)
        self.assertNotIn("red headings", text)
        self.assertFalse(self.submit("later", "Continue."))

    def test_archived_session_start_cannot_read_or_consume_new_work(self):
        for source in ("resume", "startup"):
            with self.subTest(source=source):
                self.session = source
                self.assertFalse(self.submit("old", "Use red headings."))
                first = self.fire("SessionStart", "original", source=source)
                self.assertEqual("red headings" in first, source == "resume")
                self.assertFalse(self.fire("SessionStart", "reset", source="clear"))
                self.check_replay(source)

    def test_second_clear_while_empty_cannot_clear_future_work_on_retry(self):
        self.assertFalse(self.submit("old", "Use red headings."))
        self.assertFalse(self.fire("SessionStart", "first", source="clear"))
        self.assertFalse(self.fire("SessionStart", "original", source="clear"))
        self.check_replay("clear")

    def test_session_start_before_first_prompt_is_still_deduplicated(self):
        for source in ("startup", "resume"):
            with self.subTest(source=source):
                self.session = source
                self.assertFalse(self.fire("SessionStart", "original", source=source))
                self.check_replay(source)
