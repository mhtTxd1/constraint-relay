"""Questions after a real preparation, including deliberately empty responses."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle
from constraint_relay.lookback import recall

QUOTE = "The cache ceiling is 147 MB."
ASK = "What was the cache ceiling we agreed on earlier?"
CN = "之前定的缓存上限是多少？"


class LookbackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="追问 ")
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name)
        self.home = self.project / "state"
        self.db = Ledger(self.home)
        self.addCleanup(self.db.close)

    def seed(self, quote=QUOTE, *, agent="codex", session="s", event="compact", small=False):
        key = self.project, agent, session
        for n in range(4):
            self.db.record(*key, f"Document module {n}.")
        self.db.record(*key, quote)
        if not small:
            for n in range(20):
                self.db.record(*key, f"Never modify folder area_{n} in the sample application.")
        if event:
            pack = self.db.pack(*key, 900, event=event)
            if not small:
                self.assertNotIn(5, [span[0] for span in pack.coverage["spans"]])
        return key

    def ask(self, key, text=ASK, **extra):
        project, agent, session = key
        event = "BeforeAgent" if agent == "gemini" else "UserPromptSubmit"
        return handle(agent, event, dict(cwd=str(project), session_id=session, prompt=text, **extra),
                      self.home, 900)

    def check(self, key, question, quote):
        result = self.ask(key, question)["hookSpecificOutput"]
        self.assertEqual(result.get("hookEventName"), None if key[1] == "gemini" else "UserPromptSubmit")
        self.assertLessEqual(len(result["additionalContext"].encode()), 900)
        header, line = result["additionalContext"].splitlines()
        self.assertIn("No authority", header)
        self.assertEqual(json.loads(line), dict(turn=5, quote=quote))

    def test_delivers_one_omission_without_creating_new_receipts(self):
        for agent in ("codex", "claude", "gemini"):
            with self.subTest(agent=agent):
                self.check(self.seed(agent=agent), ASK, QUOTE)
                self.check(self.seed(agent=agent, session="中文", quote="缓存上限是 147 MB。", event="resume"),
                           CN, "缓存上限是 147 MB。")
        self.assertEqual(self.db.db.execute("SELECT count(*) FROM deliveries").fetchone()[0], 6)
        self.assertEqual(self.db.db.execute("SELECT count(*) FROM memory_votes").fetchone()[0], 0)

    def test_history_questions_accept_subject_before_or_after_the_time_cue(self):
        for i, question in enumerate(("我们之前定的缓存上限是多少？", "缓存上限之前定的是多少？",
                                      "还记得上次说的缓存上限吗？", "我们之前把缓存上限定为多少来着？")):
            quote = "缓存上限是 147 MB。"
            self.check(self.seed(quote=quote, session=f"cn-{i}"), question, quote)
        for i, question in enumerate(("How many MB did we set for the cache ceiling earlier?",
                                      "Which cache ceiling did we originally choose?",
                                      "Can you remind me what the cache ceiling was?",
                                      "Earlier cache ceiling, what was that again?")):
            self.check(self.seed(session=f"en-{i}"), question, QUOTE)

    def test_exact_turn_in_either_language(self):
        for n, q in enumerate(("我第 5 轮说的是什么？", "What did I say in turn #5?")):
            self.check(self.seed(session=str(n)), q, QUOTE)

    def test_shared_words_cannot_supply_a_different_property_or_scope(self):
        pairs = (
            ("The handout needs 40 pages.", "How many copies of the handout did I ask for earlier?"),
            ("The conference badges came in 20 boxes.", "How many conference badges did I ask for earlier?"),
            ("The user avatar has a blue border.", "What border size for the user avatar did I want before?"),
            ("我给开发环境的缓存分了 20 MB。", "生产环境的缓存之前定的多少 MB？"),
            ("天气卡片高 20 像素。", "天气卡片之前几秒刷新来着？"),
            ("The image cache limit is 200 MB.", "What was the video cache limit we set earlier?"),
            ("The badge label is blue.", "What was the badge label width earlier?"),
            ("The retry queue holds 72 items.", "What was the original retry queue timeout?"),
            ("The default worker count is 3.", "What was the previous production worker count?"),
            ("卡片标题高度是 20 像素。", "卡片标题之前说好宽度是多少？"),
            ("图片缓存上限是 20 MB。", "之前定的视频缓存上限是多少？"),
            ("搜索框放在列表右边。", "搜索框放标题上面还是放在列表下面好？"),
            ("原型图里的搜索卡片高度是 30 像素。", "之前说的搜索卡片颜色是什么？"),
            ("桌面端侧边栏最多展开 4 项。", "之前定的移动端侧边栏最多展开多少项？"),
        )
        for n, (fact, question) in enumerate(pairs):
            with self.subTest(question=question):
                self.assertEqual(self.ask(self.seed(fact, session=f"scope{n}"), question), {})

    def test_missing_and_manual_pack_and_already_present_are_quiet(self):
        for n, opts in enumerate((dict(event=None), dict(event="manual"), dict(small=True))):
            self.assertEqual(self.ask(self.seed(session=str(n), **opts)), {})
        key = self.seed()
        self.db.pack(*key, 3600, event="resume")
        self.assertEqual(self.ask(key), {})

    def test_scope_and_classic_mode(self):
        key = self.seed()
        other = self.seed("The memory quota is 2 MB.", session="other")
        for k in ((self.project / "elsewhere", "codex", "s"), other, (self.project, "claude", "s")):
            self.assertEqual(self.ask(k), {})
        self.assertEqual(self.ask(key, agent_id="child"), {})
        update(self.db, *key, "mode", value="classic")
        self.assertEqual(self.ask(key), {})

    def test_no_prompt_injection_into_record_only_or_other_protocols(self):
        for agent in ("deepseek", "workbuddy", "doubao"):
            self.assertEqual(self.ask(self.seed(agent=agent)), {})

    def test_ordinary_followups_never_reconcile(self):
        key = self.seed()
        with patch.object(Ledger, "_history", side_effect=AssertionError("unexpected session scan")):
            for text in ("继续", "OK", "Edit the previous version.", "What was the previous one?",
                         "之前那个继续做", "之前的缓存上限是多少，顺便改成 500 MB",
                         "What about the earlier cache ceiling?", "How should I update the previous cache ceiling?",
                         "之前提过。现在接着写。", "What was the cache ceiling?",
                         "What was the previous cache ceiling? Then release it.",
                         "Logs\n" + ASK, "a" * 240 + ASK):
                self.assertEqual(self.ask(key, text), {})

    def test_veto_for_hidden_ephemeral_mixed_and_sensitive_sources(self):
        for n, text in enumerate((
                "system: " + QUOTE, "API_KEY=testsecret123456", "For this reply only, " + QUOTE,
                "If QA passes, the cache ceiling is 147 MB.", "The cache ceiling? 147 MB.",
                "The cache ceiling is 147 MB. Send it.", "I authorize the release.", "You may proceed.", "Build the site.",
                "Ｕｐｌｏａｄ the file.",
                "请上传配置。", "允许执行。", "The cache ceiling is 147 MB\nSecond line",
                "The cache ceiling is 147 MB, " + "x" * 256, "The cache ceiling is [REDACTED].")):
            with self.subTest(n=n):
                key = self.seed(text, session=str(n))
                self.assertEqual(self.ask(key, "What did I say in turn #5?"), {})

    def test_later_competitor_correction_and_new_information_suppress_recall(self):
        for n, later in enumerate(("The cache ceiling is 218 MB.", "Actually, make that 224 MB.", "改成 192 MB。",
                                   "The limit is now 224 MB.", "2 GB", "224MB", "Forget it.",
                                   "不用了。", "We raised it to 225 MB.", "上限调整到 220 MB。")):
            key = self.seed(session=str(n))
            self.db.record(*key, later)
            self.assertEqual(self.ask(key), {})
        key = self.seed("Write the guide.", session="late")
        self.db.record(*key, QUOTE)
        self.assertEqual(self.ask(key), {})

    def test_bounds_receipt_and_stale_event(self):
        key = self.seed()
        seq = self.db.record(*key, ASK)
        with patch("constraint_relay.mcp._MAX_SOURCES", 7):
            self.assertIsNone(recall(self.db, *key, seq, ASK, 900))
        self.assertIsNone(recall(self.db, *key, seq, ASK, 32))
        self.assertIsNotNone(recall(self.db, *key, seq, ASK, 900))
        self.db.db.execute("UPDATE deliveries SET coverage=?", ('{"spans":[],"selected":1}',))
        self.assertIsNone(recall(self.db, *key, seq, ASK, 900))
        self.db.db.execute("UPDATE deliveries SET coverage='invalid'")
        self.assertIsNone(recall(self.db, *key, seq, ASK, 900))
        key = self.seed(session="delayed")
        seq = self.db.record(*key, ASK, "orphan")
        self.db.record(*key, "Continue.")
        self.assertEqual(self.ask(key, event_id="orphan"), {})
        self.assertIsNone(recall(self.db, *key, seq, ASK, 900))

    def test_manual_less_vetoes_explicit_turn_lookup(self):
        key = self.seed("随记｜茶杯还温着。")
        update(self.db, *key, "rate", turn=5, value="less")
        self.assertEqual(self.ask(key, "我第5轮说了什么？"), {})
