"""Mixed requests must not turn exclusions into positive search terms."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import question
from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


EN = ("The gallery badge color is violet.", "The archive icon color is amber.")
ZH = ("画廊徽章颜色是紫色。", "档案图标颜色是橙色。")
ASK = "What is the gallery badge color and what is its size?"
CN = "画廊徽章的颜色和尺寸分别是什么？"
# Keep both facts out of the base packet, including Gemini's inline restore.
RULE = "Never modify these sample folders " + ", ".join(f"tile-{i:02d}" for i in range(72)) + "."


class QuestionExclusions(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name)
        self.db = Ledger(self.project / "state")
        self.addCleanup(self.db.close)
        self.session = 0

    def fire(self, event, **fields):
        project, agent, session = self.key
        out = handle(agent, event, dict(cwd=str(project), session_id=session, **fields), self.db.home, 900)
        return out.get("hookSpecificOutput", {}).get("additionalContext", "")

    def ask(self, text):
        event = "BeforeAgent" if self.key[1] == "gemini" else "UserPromptSubmit"
        return self.fire(event, prompt=text)

    def prepare(self, agent, facts, inline=False):
        self.session += 1
        self.key = self.project, agent, str(self.session)
        update(self.db, *self.key, "assist", value="host")
        for text in (*facts, RULE):
            self.db.record(*self.key, text)
        if agent == "gemini":
            self.assertFalse(self.fire("PreCompress", trigger="manual"))
            if inline:
                return
            base = self.ask("Continue.")
        else:
            base = self.fire("SessionStart", source="compact")
        self.assertIn(RULE, base)
        for fact in facts:
            self.assertNotIn(fact, base)

    def test_exclusion_saves_the_one_lookup_for_a_clean_question(self):
        for agent, inline in (("codex", False), ("claude", False), ("gemini", False), ("gemini", True)):
            for facts, deny, ask in ((EN, "Do not quote the archive icon color. ", ASK),
                                     (ZH, "请不要回显档案图标颜色。", CN)):
                with self.subTest(agent=agent, inline=inline, deny=deny):
                    self.prepare(agent, facts, inline)
                    reply = self.ask(deny + ask)
                    if inline:
                        self.assertIn(RULE, reply)
                        self.assertLessEqual(len(reply.encode()), 900)
                        for fact in facts:
                            self.assertNotIn(fact, reply)
                    else:
                        self.assertFalse(reply)
                    status = self.db.status(*self.key)
                    self.assertNotIn("last_assisted_question", status)
                    detail = json.loads(status["last_delivery"]["coverage"])["assist"]
                    self.assertEqual(detail["added_bytes"], 0)

                    extra = self.ask(ask)
                    self.assertIn(facts[0], extra)
                    self.assertNotIn(facts[1], extra)
                    receipt = self.db.status(*self.key)["last_assisted_question"]
                    self.assertEqual(receipt["turns"], [1])
                    self.assertEqual(receipt["bytes"], len(extra.encode()))
                    self.assertLessEqual(receipt["bytes"], detail["limit"])
                    self.assertFalse(self.ask(ask))

    def test_exclusions_and_withdrawals_never_enter_ranking(self):
        for facts, prompt in (
            (EN, "Don’t echo the archive icon color. " + ASK),
            (EN, "What were the badge and icon colors, excluding the archive icon?"),
            (EN, "I withdraw the archive icon color requirement. " + ASK),
            (EN, "I’m withdrawing that condition. " + ASK),
            (EN, "I revoke that condition. " + ASK),
            (ZH, "禁止引用档案图标颜色。" + CN),
            (ZH, "档案图标颜色别再提了，" + CN),
            (ZH, "档案图标颜色这项要求我撤回。" + CN),
            (ZH, "排除档案图标颜色，" + CN),
            (ZH, "画廊徽章颜色和尺寸分别是什么，不包括档案图标颜色？"),
        ):
            with self.subTest(prompt=prompt):
                self.prepare("codex", facts)
                with patch.object(question, "_select", side_effect=AssertionError("unexpected lookup")):
                    self.assertFalse(self.ask(prompt))
                self.assertNotIn("last_assisted_question", self.db.status(*self.key))
