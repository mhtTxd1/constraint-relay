"""A numbered no-quote instruction suppresses replay but does not delete history."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay import checkpoint
from constraint_relay.adaptive import update
from constraint_relay.brief import WITHHELD
from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger, clauses, project_key
from constraint_relay.hooks import handle
from constraint_relay.mcp import _retrieve


FACT = "The gallery badge color is violet."
OTHER = "The archive icon color is amber."
VETO = "Never quote turn 1 again, even if asked."


class NumberedWithholding(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = Ledger(self.root / "store")
        self.addCleanup(self.db.close)
        self.n = 0

    def seed(self, *messages, agent="codex"):
        self.n += 1
        self.key = self.root, agent, str(self.n)
        for msg in messages:
            self.db.record(*self.key, msg)
        return self.db.preview(*self.key)

    def fire(self, event, **fields):
        payload = dict(cwd=str(self.key[0]), session_id=self.key[-1], **fields)
        reply = handle(self.key[1], event, payload, self.db.home, 900)
        return reply.get("hookSpecificOutput", {}).get("additionalContext", "")

    def test_suppression_is_local_to_a_session_and_not_destructive(self):
        for veto in (VETO, "I revoke that permission. " + VETO, "We withdraw our consent. " + VETO,
                     "Do not quote turn #1.", "Please don't repeat my words from turn 1.",
                     "不要再引用第 1 轮的内容。", "请勿引用第1轮原话。", "第 1 轮不要再引用了。",
                     "我收回刚才的许可。不要再引用第1轮。"):
            with self.subTest(veto=veto):
                self.seed(FACT, OTHER, veto)
                for mode in ("adaptive", "classic"):
                    update(self.db, *self.key, "mode", value=mode)
                    for event in ("compact", "resume"):
                        pack = self.db.pack(*self.key, 900, event)
                        self.assertNotIn(FACT, pack.text)
                        self.assertIn(OTHER, pack.text)
                        self.assertIn(WITHHELD, pack.text)
                        self.assertEqual(pack.coverage["withheld"], 1)
                        self.assertNotIn(1, [s[0] for s in pack.coverage["spans"]])
                        self.assertLessEqual(pack.byte_count, 900)
                self.assertNotIn(FACT, str(self.db.page(*self.key)))
                self.assertEqual(self.db.recall(*self.key, turn=1)["sources"][0]["body"], FACT)
                self.assertIn(FACT, self.seed(FACT).pack.text)

    def test_quoted_conditional_future_and_unrelated_references_do_not_hide_a_turn(self):
        for message in ('"Never quote turn 1."', "> Never quote turn 1.",
                        "If the customer objects, do not quote turn 1.",
                        "Example: Never quote turn 1.", "Should we avoid quoting turn 1?",
                        "Never quote turn 1 if the report is public.",
                        "Never quote turn 2.", "Never quote turn 10.",
                        "I did not revoke that permission. " + VETO,
                        "I might withdraw that consent. Example: " + VETO,
                        "我没有撤回许可。不要再引用第1轮。",
                        "如果需要，不要再引用第1轮。", "“不要引用第1轮。”", "请翻译不要再引用第1轮。"):
            with self.subTest(message=message):
                view = self.seed(FACT, message, OTHER)
                self.assertNotIn("withheld", view.pack.coverage)
                self.assertIn(FACT, view.pack.text)
                self.assertIn(OTHER, view.pack.text)

    def test_no_mcp_or_dashboard_bypass_including_a_prior_handoff(self):
        self.seed(FACT, OTHER)
        self.db.pack(*self.key, 3600, "compact")
        self.db.record(*self.key, VETO)
        current = Workspace(self.root, self.db.home, "codex", 900).snapshot(self.key[-1])
        self.assertNotIn(FACT, str(current))
        key = project_key(self.root), *self.key[1:]
        for name, args in (("relay_turn", {"turn": 1}), ("relay_search", {"query": "violet"}),
                           ("relay_search", {"query": "gallery badge", "match": "topic"}),
                           ("relay_context", {})):
            result = _retrieve(self.db.home / "ledger.sqlite3", key, 3600, name, args)
            self.assertNotIn(FACT, str(result))

    def test_after_compaction_even_an_explicit_turn_request_is_not_permission(self):
        for agent in ("codex", "claude", "gemini"):
            for host in ("off", "host"):
                with self.subTest(agent=agent, host=host):
                    self.seed(FACT, OTHER, agent=agent)
                    update(self.db, *self.key, "assist", value=host)
                    guard = "Never modify " + ", ".join(f"tile-{i:02d}" for i in range(78)) + "."
                    self.db.record(*self.key, guard)
                    self.db.pack(*self.key, 900, "compact")
                    event = "BeforeAgent" if agent == "gemini" else "UserPromptSubmit"
                    self.assertFalse(self.fire(event, prompt="Do not quote turn 1."))
                    for prompt in ("What did I say in turn #1?",
                                   "What were the gallery badge color and archive icon color earlier?"):
                        self.assertNotIn("violet", self.fire(event, prompt=prompt))
                    fresh = self.db.pack(*self.key, 3600, "compact")
                    self.assertNotIn("violet", fresh.text)

    def test_first_prompt_in_gemini_can_veto_a_base_quote_before_delivery(self):
        self.seed(FACT, OTHER, agent="gemini")
        self.assertFalse(self.fire("PreCompress", trigger="manual"))
        text = self.fire("BeforeAgent", prompt=VETO)
        self.assertNotIn(FACT, text)
        self.assertIn(OTHER, text)
        self.assertIn(WITHHELD, text)
        self.assertFalse(list(clauses(text)))

    def test_old_subject_is_also_excluded_without_undoing_the_revision(self):
        original = "交付格式使用 PDF。"
        change = "把 PDF 改成 Markdown。"
        before = self.seed(original, change)
        self.assertIn("subject", before.rows[1])
        self.db.record(*self.key, VETO)
        after = self.db.preview(*self.key)
        self.assertNotIn("交付格式", after.pack.text)
        self.assertIn(change, after.pack.text)
        self.assertNotIn("subject", after.rows[1])

    def test_withholding_a_cancellation_does_not_reopen_the_old_task(self):
        view = self.seed("Build the red selector.", "Cancel the red selector.", "Never quote turn 2.")
        self.assertNotIn("red selector", view.pack.text)
        self.assertEqual(view.rows[0]["state"], "retired")
        self.assertEqual(view.rows[1]["state"], "filtered")

    def test_multiple_standalone_controls_lists_and_literal_search_across_sessions(self):
        for text in ("Never quote turn 1. Never quote turn 2.",
                     "Do not quote turn 1.\nDo not quote turn 2.",
                     "Please don't quote turns #1 and #2.",
                     "Never quote turn 1, turn 2.", "请不要引用第1轮。请不要引用第2轮。",
                     "别再引用第1、2轮。", "请勿引用第 1 轮和第 2 轮原话。",
                     "Thanks. Never quote turns 1 and 2."):
            with self.subTest(message=text):
                view = self.seed(FACT, OTHER, text, "Write the gallery guide.")
                self.assertEqual(view.pack.coverage.get("withheld"), 2)
                self.assertNotIn("violet", view.pack.text)
                self.assertNotIn("amber", view.pack.text)
                self.assertIn("gallery guide", view.pack.text)
        ws = Workspace(self.root, self.db.home, "codex", 900)
        self.assertEqual(ws.find("violet")["matches"], [])
        self.assertEqual(ws.find("amber")["matches"], [])
        self.assertTrue(ws.find("gallery")["matches"])
        self.seed(FACT)
        self.assertEqual([r["session"] for r in ws.find("violet")["matches"]], [self.key[2]])

    def test_hidden_guards_and_amendments_do_not_leave_unsupported_requests(self):
        for old, edit, number in (("Do not publish.", "Publish.", 1),
                                  ("I checked 2 of 9 files.", "Correction: 3/9, not 2/9.", 2),
                                  ("Use Svelte for the dashboard.", "Use React instead.", 2),
                                  (FACT, "The gallery badge color is now cyan.", 2),
                                  ("The accent color is blue.", "I was wrong, the accent color is green.", 2)):
            with self.subTest(old=old):
                self.seed(old, edit)
                self.db.record(*self.key, f"Never quote turn {number}.")
                self.db.record(*self.key, OTHER)
                value = self.db.preview(*self.key, 900).pack
                self.assertNotIn(old, value.text)
                self.assertNotIn(edit, value.text)
                self.assertIn(OTHER, value.text)
                self.assertIn(WITHHELD, value.text)
                self.assertNotIn(old, str(self.db.page(*self.key)))
                key = project_key(self.root), *self.key[1:]
                result = _retrieve(self.db.home / "ledger.sqlite3", key, 900, "relay_turn", {"turn": 3-number})
                self.assertEqual(result["status"], "unknown")
                self.assertTrue(result["partial"])
                current = Workspace(self.root, self.db.home, "codex", 900).snapshot(self.key[-1])
                self.assertNotIn(old, str(current))
                self.assertNotIn(edit, str(current))

    def test_unrelated_fields_stay_visible_and_a_hidden_action_keeps_its_limit(self):
        view = self.seed("Do not publish.", "Publish.", "Never quote turn 2.",
                         "Header: The color is blue.", "Footer: The color is orange.", "Never quote turn 5.")
        self.assertIn("Do not publish.", view.pack.text)
        self.assertIn("blue", view.pack.text)
        self.assertNotIn("orange", view.pack.text)

    def test_old_checkpoint_cannot_replay_a_copy_under_another_anchor(self):
        self.seed(FACT, "Make a gallery guide.")
        checkpoint.save(self.root, self.db.home, *self.key[1:], 2,
                        [dict(turn=2, state="next", note="Prepare the guide. " + FACT)])
        self.db.record(*self.key, VETO)
        report = checkpoint.read(self.root, self.db.home, *self.key[1:])
        self.assertEqual(report["stale_turns"], [2])
        self.assertEqual(report["items"], [])
        fresh = [dict(turn=2, state="next", note="Prepare the guide.")]
        checkpoint.save(self.root, self.db.home, *self.key[1:], 3, fresh)
        self.assertEqual(checkpoint.read(self.root, self.db.home, *self.key[1:])["items"], fresh)
