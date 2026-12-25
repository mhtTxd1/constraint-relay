"""Hook retries and overlapping lookups, using only disposable local sessions."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from constraint_relay import question
from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


ASK = "What were the request timeout and retry limit we chose earlier?"
SINGLE = "What did I say in turn #2?"
FACTS = ("The request timeout is 17 seconds for every report from the regional archive.",
         "The retry limit is 4 for every report from the regional archive.")
NEW = ("The request timeout is 53 seconds for every report from the regional archive.",
       "The retry limit is 8 for every report from the regional archive.")
# One whole rule leaves the two facts outside the 900-byte base handoff.
RULE = "Never modify the following project folders: " + ", ".join(
    f"archive-folder-{i}" for i in range(34)) + "."
TASK = "Write examples for the following modules: " + ", ".join(
    f"widget-{i}" for i in range(35)) + "."


@contextmanager
def after_once(owner, name, peer):
    """Run one peer action after the real call, allowing re-entry through handle."""
    original = getattr(owner, name)
    fired = False

    def wrapper(*args, **kwargs):
        nonlocal fired
        result = original(*args, **kwargs)
        if not fired:
            fired = True
            peer()
        return result

    with patch.object(owner, name, new=wrapper):
        yield
    if not fired:
        raise AssertionError(f"Did not reach {name}")


def stamp(n):
    return f"2026-03-01T12:00:{n:02d}.000Z"


class QuestionLifecycleTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.other = self.root / "other"
        self.other.mkdir()
        self.db = Ledger(self.root / "state")
        self.addCleanup(self.db.close)
        self.number = 0

    def start(self, agent="gemini", assist=True):
        self.number += 1
        self.project = self.root / f"project-{self.number}"
        self.project.mkdir()
        self.agent = agent
        self.key = self.project, agent, "meeting"
        if assist:
            update(self.db, *self.key, "assist", value="host")

    def fire(self, event, **fields):
        payload = dict(cwd=str(self.project), session_id=self.key[2], hook_event_name=event, **fields)
        result = handle(self.agent, event, payload, self.db.home, 900)
        return result.get("hookSpecificOutput", {}).get("additionalContext", "")

    def submit(self, n, text):
        if self.agent == "gemini":
            return self.fire("BeforeAgent", timestamp=stamp(n), prompt=text)
        return self.fire("UserPromptSubmit", turn_id=str(n), prompt=text)

    def seed(self, *lines, start=1):
        for n, text in enumerate(lines, start):
            self.assertFalse(self.submit(n, text))

    def mark(self, n, identity="timestamp"):
        value = stamp(n) if identity == "timestamp" else f"compress-{n}"
        self.assertFalse(self.fire("PreCompress", trigger="auto", **{identity: value}))

    def prepare(self, facts=FACTS, offset=0):
        self.seed(*facts, RULE, start=offset + 1)
        if self.agent == "gemini":
            self.mark(offset + 4)
            pack = self.submit(offset + 5, "Continue.")
        else:
            pack = self.fire("SessionStart", source="compact")
        self.assertIn(RULE, pack)
        self.assertNotIn(facts[1], pack)

    def questions_across_reset(self, method, prompt, reset):
        """Let the older callback finish just as the new one reaches the same point."""
        ready, release = Event(), Event()

        def hold_old():
            ready.set()
            self.assertTrue(release.wait(3), "new question did not reach the barrier")

        def finish_old():
            release.set()
            old.result(timeout=3)

        with ThreadPoolExecutor(max_workers=1) as pool, after_once(Ledger, method, hold_old):
            old = pool.submit(self.submit, 6, prompt)
            try:
                self.assertTrue(ready.wait(3), "old question did not reach the barrier")
                reset()
                with after_once(Ledger, method, finish_old):
                    fresh = self.submit(16, prompt)
            finally:
                release.set()
        return old.result(), fresh

    def test_old_question_cannot_read_or_spend_in_recreated_session(self):
        # Same project, host session id, sequence and text, but different user events.
        def recreate():
            self.assertTrue(self.db.forget(*self.key)["forgot_session"])
            self.prepare(NEW, offset=10)

        for agent in ("codex", "claude", "gemini"):
            for prompt in (ASK, SINGLE):
                with self.subTest(agent=agent, prompt=prompt):
                    self.start(agent)
                    self.prepare()
                    stale, fresh = self.questions_across_reset("record", prompt, recreate)
                    self.assertFalse(stale)
                    self.assertIn(NEW[1], fresh)

    def test_inline_supplement_stays_with_its_own_pack_after_clear(self):
        self.start()
        self.seed(*FACTS, RULE, TASK)
        self.mark(5)

        def clear():
            self.fire("SessionStart", source="clear")
            self.seed(*NEW, RULE, "Continue.", start=11)
            self.mark(15)

        stale, fresh = self.questions_across_reset("gemini_event", ASK, clear)
        self.assertFalse(stale)
        for fact in NEW:
            self.assertIn(fact, fresh)

    def test_new_prompt_after_commit_does_not_revoke_the_only_restore(self):
        self.start(assist=False)
        self.seed(*FACTS)
        self.mark(3)
        responses = []
        with after_once(Ledger, "gemini_event", lambda: responses.append(self.submit(5, "Another note."))):
            text = self.submit(4, "Continue.")
        self.assertIn(FACTS[0], text)
        self.assertEqual(responses, [""])

    def test_clear_during_capture_preserves_the_new_marker(self):
        self.start()

        def replace():
            self.fire("SessionStart", source="clear")
            self.seed("Summarize the new document.", "Use blue headings.", start=2)
            self.mark(4)

        with after_once(Ledger, "record", replace):
            stale = self.submit(1, "Outline the old document.")
        fresh = self.submit(5, "Continue.")
        self.assertFalse(stale)
        self.assertIn("Use blue headings.", fresh)
        self.assertNotIn("old document", fresh)

    def test_duplicate_prompt_cannot_take_the_next_handoff(self):
        lines = ("List the exhibits.", "Use blue headings.")
        for n in (1, 2):  # Also reject an exact retry of the current head.
            with self.subTest(turn=n):
                self.start()
                self.seed(*lines)
                self.mark(3)
                retry = self.submit(n, lines[n - 1])
                fresh = self.submit(4, "Continue.")
                self.assertFalse(retry)
                for line in lines:
                    self.assertIn(line, fresh)
                self.assertFalse(self.submit(5, "Continue."))

    def test_replayed_marker_cannot_reopen_a_spent_allowance(self):
        # The host supplies one stable identity per marker. A different
        # marker must still work, even if the next question is identical.
        for identity in ("event_id", "timestamp"):
            with self.subTest(identity=identity):
                self.start()
                self.seed(*FACTS, RULE)
                self.mark(4, identity)
                self.assertIn(FACTS[0], self.submit(5, ASK))
                self.mark(4, identity)
                duplicate = self.submit(6, ASK)
                self.mark(7, identity)
                self.assertIn(FACTS[0], self.submit(8, ASK))
                self.assertFalse(duplicate)

    def test_inline_retry_respects_the_original_handoff_budget(self):
        self.start(assist=False)
        self.seed(*FACTS, RULE, TASK)
        self.mark(5)
        base = self.submit(6, ASK)
        self.assertIn(RULE, base)
        self.assertNotIn(TASK, base)

        self.start()
        self.seed(*FACTS, RULE, TASK)
        self.mark(5)
        retries = []

        def replay():
            self.mark(5)
            retries.append(self.submit(4, TASK))

        # Previously the first pack added 504 bytes, then borrowed another
        # delivery's 271-byte question allowance (including the joining LF).
        with after_once(Ledger, "gemini_event", replay):
            text = self.submit(6, ASK)
        self.assertIn(RULE, text)
        self.assertIn(TASK, text)
        self.assertLessEqual(len(text.encode()) - len(base.encode()), 512)
        self.assertLessEqual(len(text.encode()), 900 + 512)
        self.assertEqual(retries, [""])
        self.assertFalse(self.submit(7, "Continue."))

    def test_resume_consumes_the_marker_without_repeating_the_handoff(self):
        self.start()
        self.seed(*FACTS, RULE)
        self.mark(4)
        self.assertIn(RULE, self.fire("SessionStart", source="resume"))
        self.assertFalse(self.submit(5, ASK))
        self.mark(4)
        self.assertFalse(self.submit(6, ASK))

    def test_first_prompt_after_compression_can_correct_the_facts(self):
        for correction in ("The request timeout and retry limit were just examples.",
                           "The request timeout is now 42 seconds and the retry limit is 6."):
            with self.subTest(correction=correction):
                self.start()
                self.seed(*FACTS, RULE)
                self.mark(4)
                pack = self.submit(5, correction)
                self.assertIn(RULE, pack)
                # The host already has this prompt. Neither it nor the
                # superseded values are missing pre-compression evidence.
                self.assertFalse(self.submit(6, ASK))

    def test_strict_lookup_rechecks_local_preferences_only(self):
        aside = "I just skimmed the atlas."
        for change in ("less", "classic", "other project"):
            with self.subTest(change=change):
                self.start("codex", assist=False)
                self.prepare(("Write the guide.", aside))

                def edit():
                    if change == "less":
                        update(self.db, *self.key, "rate", turn=2, value="less")
                    else:
                        project = self.other if change == "other project" else self.project
                        update(self.db, project, self.agent, None, "mode", value="classic")

                with after_once(Ledger, "_history", edit):
                    text = self.submit(6, SINGLE)
                if change == "other project":
                    self.assertIn(aside, text)
                else:
                    self.assertFalse(text)

    def test_inline_lookup_rechecks_local_assist_only(self):
        for local in (True, False):
            with self.subTest(same_project=local):
                self.start()
                self.seed(*FACTS, RULE)
                self.mark(4)

                def edit():
                    project = self.project if local else self.other
                    update(self.db, project, self.agent, None, "assist", value="off" if local else "host")

                with after_once(question, "_select", edit):
                    text = self.submit(5, ASK)
                self.assertIn(RULE, text)
                for fact in FACTS:
                    if local:
                        self.assertNotIn(fact, text)
                    else:
                        self.assertIn(fact, text)
                self.assertFalse(self.submit(6, ASK))
