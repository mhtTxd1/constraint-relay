"""The review cue is optional and must be grounded in delivered quotes."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


class ScopeReview(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.home = self.project / "data"
        self.db = Ledger(self.home)
        self.addCleanup(self.db.close)

    def history(self, messages, session="s", budget=3600):
        key = self.project, "codex", session
        for msg in messages:
            self.db.record(*key, msg)
        return self.db.preview(*key, budget)

    def test_all_hook_routes_deliver_original_quotes_and_no_independent_call(self):
        messages = ["先写文档，输出成 PDF 就行。", "全程不要修改源代码。", "算了，还是用 Markdown 吧。"]
        for agent in ("codex", "claude", "gemini"):
            payload = dict(cwd=str(self.project), session_id="s")
            for msg in messages:
                self.assertEqual(handle(agent, "BeforeAgent" if agent=="gemini" else "UserPromptSubmit",
                                        dict(payload, prompt=msg), self.home), {})
            if agent == "gemini":
                self.assertEqual(handle(agent, "PreCompress", payload, self.home), {})
                reply = handle(agent, "BeforeAgent", dict(payload, prompt="继续"), self.home)
            else:
                reply = handle(agent, "SessionStart", dict(payload, source="compact"), self.home)
            text = reply["hookSpecificOutput"]["additionalContext"]
            self.assertIn("Scope review: #3 vs #1.", text)
            self.assertEqual([json.loads(s)["quote"] for s in text.splitlines() if s.startswith("{")], messages)
            snapshot = Workspace(self.project,self.home,agent,3600).snapshot()
            self.assertEqual(snapshot["coverage"]["host_review_turns"], [3])
            self.assertEqual(snapshot["rows"][2]["review_turns"], [1])
            self.assertEqual(len(snapshot["history"]), 1)

    def test_technical_switch_links_only_recent_active_uses(self):
        view = self.history(["Do not deploy.", "Use React for the client.", "Use Redis for caching.",
                             "Actually, use Vue instead."])
        self.assertIn("Scope review: #4 vs #2, #3.", view.pack.text)
        self.assertTrue(all(r["included"] for r in view.rows))
        self.assertEqual(view.pack.coverage["full_bytes"], view.pack.byte_count)
        self.assertEqual(self.history(["本地存储用 SQLite。", "算了，还是用 PostgreSQL 吧。"], "zh")
                         .pack.coverage["host_review_turns"], [2])

    def test_ambiguous_change_preserves_both_referents_under_noise(self):
        messages = ["生成 CSV 报表。", "存档也要输出 CSV。", "全程不要推送。"]
        messages += [f"整理子项目 {i} 的说明。" for i in range(100)] + ["把 CSV 改为 JSON。"]
        view = self.history(messages, budget=900)
        self.assertTrue(all(view.rows[i]["included"] for i in (0, 1, 2, -1)))
        self.assertEqual(view.rows[-1]["review_turns"], [1,2])
        self.assertLessEqual(view.pack.byte_count, 900)
        self.assertGreater(view.pack.coverage["omitted"], 0)

    def test_never_dangle_or_force_extra_bytes(self):
        messages = ["生成 CSV 报表。", "存档也要输出 CSV。", "把 CSV 改为 JSON。"]
        self.history(messages)
        key = self.project, "codex", "s"
        for seq in (1, 2, 3):
            view = self.db.preview(*key, exclude_seq=seq)
            self.assertNotIn("review:", view.pack.text)
            self.assertNotIn("host_review_turns", view.pack.coverage)
        for n in range(150, 255, 3):
            view = self.history(["禁止提交。" + "保" * n] + messages, str(n), 900)
            self.assertLessEqual(view.pack.byte_count, 900)
            if any(not r["included"] for r in view.rows[1:]):
                self.assertNotIn("host_review_turns", view.pack.coverage)

    def test_no_cue_for_clear_or_unrelated_messages(self):
        for i, pair in enumerate([
            ["交付格式使用 PDF。", "算了，还是用 Markdown 吧。"],
            ["Do not deploy.", "Actually, use Vue instead."],
            ["Use SQLite for storage.", "Should we switch to Postgres?"],
            ["本地存储用 SQLite。"] + ["继续"] * 9 + ["算了，还是用 PostgreSQL 吧。"],
            ["Use SQLite for storage.", "Actually, use Vue if needed."],
            ["先把我们的安装指南写好。", "安装指南已经写好了，不用再做。"],
        ]):
            pack = self.history(pair, str(i)).pack
            self.assertNotIn("host_review_turns", pack.coverage)
            self.assertNotIn("Scope review:", pack.text)
