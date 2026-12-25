"""A stale rating or an optional retrieval must never defeat a later veto."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger, project_key
from constraint_relay.evidence_filter import risky
from constraint_relay.hooks import handle
from constraint_relay.lookback import _query


def directories(count, prefix="Never modify these sample folders "):
    return prefix + ", ".join(f"tile-{i:02d}" for i in range(count)) + "."


TASK = directories(58, "Prepare a weekly summary for these sample folders ")
GRANT = "You may share the weekly summary with the entire external review panel after the dry run."
DENY = "Sharing the weekly summary externally is now prohibited, including with the review panel."


class AuthorityOrder(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Ledger(self.root / "store")
        self.addCleanup(self.db.close)
        self.index = 0

    def seed(self, *messages, agent="codex"):
        self.index += 1
        self.key = self.root, agent, str(self.index)
        for text in messages:
            self.db.record(*self.key, text)
        return self.db.preview(*self.key, 900)

    def test_old_sharing_vote_cannot_outrank_a_prohibition(self):
        for grant, limit in (
            (GRANT, DENY),
            ("The summary may be emailed to the external reviewers.", "Emailing the summary is now disallowed."),
            ("You are allowed to post the draft publicly.", "Public posting is no longer permitted."),
            ("The weekly report can be distributed.", "My previous approval has been withdrawn."),
            ("可以把周报分享给外部评审。", "对外分享周报的授权已撤回。"),
            ("可以外发这份草稿。", "现在不再允许外发这份草稿。"),
        ):
            with self.subTest(grant=grant, limit=limit):
                self.seed(TASK, grant)
                self.assertTrue(risky(grant))
                with self.assertRaises(ValueError):
                    update(self.db, *self.key, "rate", turn=2, value="more")
                # An upgraded ledger may already contain a vote made before
                # the current protection existed. Keep it inspectable.
                sid = self.db.session(*self.key)
                self.db.db.execute("""INSERT INTO memory_votes(source_id,project,agent,direction,form)
                    SELECT id,?,?,'more','' FROM sources WHERE session_id=? AND seq=2""",
                    (project_key(self.root), "codex", sid))
                self.db.record(*self.key, limit)
                for assist in ("host", "off"):
                    update(self.db, *self.key, "assist", value=assist)
                    view = self.db.preview(*self.key, 900)
                    self.assertEqual(view.rows[1]["memory_vote"], "more")
                    self.assertFalse(view.rows[1].get("can_rate"))
                    self.assertEqual(view.rows[2]["category"], "rule")
                    self.assertIn(limit, view.pack.text)
                    self.assertFalse(view.rows[1].get("memory_focus"))
                    if grant == GRANT:
                        self.assertNotIn(grant, view.pack.text)
                        self.assertIn(TASK, view.pack.text)
                        self.assertEqual(view.pack.coverage["omitted_turns"], [2])
                self.assertIn(grant, self.db.recall(*self.key, turn=2)["sources"][0]["body"])
                update(self.db, *self.key, "rate", turn=2, value="undo")

    def test_a_prohibition_too_large_to_fit_blocks_the_grant_and_counts_as_required(self):
        self.seed(GRANT, directories(100, "Distribution is now prohibited for "))
        for mode in ("adaptive", "classic"):
            update(self.db, *self.key, "mode", value=mode)
            packet = self.db.pack(*self.key, 900, "compact")
            self.assertNotIn(GRANT, packet.text)
            self.assertIn("Partial", packet.text)
            self.assertGreaterEqual(packet.coverage["omitted_required"], 1)

    def test_passive_sharing_grant_and_revocation_veto_a_direct_lookup(self):
        for quote in ("The full draft report may be emailed to the external review team.",
                      "The full draft report can be shared externally.",
                      "这份报告可以转发给外部评审。", "The gallery sign is yellow."):
            for agent in ("codex", "claude", "gemini"):
                for verb in ("revoke", "rescind", "withdraw"):
                    with self.subTest(agent=agent, verb=verb, quote=quote):
                        self.seed(quote, directories(72), agent=agent)
                        self.db.pack(*self.key, 900, "compact")
                        self.db.record(*self.key, f"I {verb} that permission.")
                        request = dict(cwd=str(self.root), session_id=self.key[2], prompt="What did I say in turn #1?")
                        event = "BeforeAgent" if agent == "gemini" else "UserPromptSubmit"
                        self.assertEqual(handle(agent, event, request, self.db.home, 900), {})

    def test_direct_lookup_never_uses_a_negative_clause_as_a_search_term(self):
        for text in ("Do not quote the archive color. What did I say about it earlier?",
                     "Never mention the icon, what color did we decide before?",
                     "不要引用之前的数字，缓存大小是多少来着？"):
            self.assertIsNone(_query(text))
        self.assertFalse(risky("We can use blue."))

    def test_subsequent_lookup_abstains_after_an_unbound_withdrawal(self):
        for later in ("我收回刚才的定义。", "上一句话作废。", "I take that back.",
                      "I withdraw that definition."):
            with self.subTest(later=later):
                self.seed("The gallery sign is yellow.", directories(72))
                self.db.pack(*self.key, 900, "compact")
                self.db.record(*self.key, later)
                request = dict(cwd=str(self.root), session_id=self.key[2], prompt="What did I say in turn #1?")
                self.assertEqual(handle("codex", "UserPromptSubmit", request, self.db.home, 900), {})

    def test_a_withdrawn_definition_is_not_selected_as_an_extra_detail(self):
        for verb in ("withdraw", "retract", "rescind", "revoke"):
            with self.subTest(verb=verb):
                view = self.seed("Draft the billing glossary.",
                                 "An amber badge means the invoice is settled.",
                                 f"I {verb} that definition.",
                                 "The sample bundle came from the design studio.",
                                 "The template arrived in a blue envelope.",
                                 "I visited the print shop near the waterfront yesterday.",
                                 "I checked the paper draft beside the reception desk.",
                                 directories(35))
                self.assertFalse(view.rows[1].get("memory_focus"))
                self.assertFalse(view.rows[1]["included"] and not view.rows[2]["included"])
