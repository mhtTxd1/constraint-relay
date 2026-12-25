"""Synthetic prompts in isolated ledgers only."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from constraint_relay import checkpoint, engine, mcp
from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger, project_key, redact
from constraint_relay.hooks import handle


DESCRIPTIONS = (
    "这期间先处理一下登录页的报错文案，给密码为空的情况写句能看懂的提示。",
    "密码为必填项。", "密码是必填的。", "检查密码是否为空。",
    "密碼為必填項。", "Ｔｈｅ ｐａｓｓｗｏｒｄ ｉｓ ｍｉｓｓｉｎｇ．",
    "请展示“密码为空”的错误提示。", 'Show "password is missing" on the login page.',
    "Show a warning when the password is empty.",
    "If the password is missing, prompt again.",
    "The password is empty/missing.", "A password is required.",
    "The key is to keep the UI simple.", "The secret is to test early.",
)


class AssignmentTests(unittest.TestCase):
    def test_assignments_use_the_same_policy_across_boundaries(self):
        for prompt in (
            "password is DEMO", "access_key=DEMO", "private_key=DEMO",
            "The API key is DEMO.", "PRIVATE KEY: DEMO", "Access-Key is: DEMO!",
            "DB_PASSWORD = DEMO", "passwd:DEMO", "pwd=DEMO", "passphrase is DEMO", "passcode: DEMO",
            "clientSecret=DEMO", "refresh_token:DEMO", "auth-token is DEMO",
            "cookie=DEMO", "Authorization: Bearer DEMO", "Authorization: Basic DEMO",
            "登录密码是DEMO，继续。", "口令为 DEMO。", "访问令牌：DEMO；继续",
            "请把私钥设置为「DEMO」。", "密钥为：DEMO", "请用API_KEY＝DEMO。",
            "密碼就是DEMO。", "私鑰為DEMO。", "金鑰：DEMO", "請用ＡＰＩ＿ＫＥＹ＝DEMO。",
        ):
            with self.subTest(prompt=prompt):
                clean = redact(prompt)
                self.assertEqual(clean, prompt.replace("DEMO", "[REDACTED]"))
                self.assertEqual(redact(clean), clean)
                self.assertTrue(mcp._hidden(prompt))
                self.assertTrue(checkpoint._unsafe(prompt))

    def test_whole_values_and_adjacent_fields(self):
        for prompt, expected in (
            ('{"password": "DEMO one, two", "token":"D"}',
             '{"password": "[REDACTED]", "token":"[REDACTED]"}'),
            ('password is "DEMO \\"left\\"; right". Keep this.',
             'password is "[REDACTED]". Keep this.'),
            ("密码是“演示 值”，私钥为'演示; 二'。", "密码是“[REDACTED]”，私钥为'[REDACTED]'。"),
            ("access_key=D; pwd=12, secret=DEMO", "access_key=[REDACTED]; pwd=[REDACTED], secret=[REDACTED]"),
            ("password=\nDEMO\nKeep this.", "password=\n[REDACTED]\nKeep this."),
            ("password is 'DEMO\nsecond line'", "password is '[REDACTED]'"),
            ("password=empty; password is 'missing'", "password=[REDACTED]; password is '[REDACTED]'"),
            ("密码是“必填的”，密码：空", "密码是“[REDACTED]”，密码：[REDACTED]"),
            ("密码为空DEMO", "密码为[REDACTED]"),
            ('ｐａｓｓｗｏｒｄ ｉｓ ＂DEMO "one" two＂。', 'ｐａｓｓｗｏｒｄ ｉｓ ＂[REDACTED]＂。'),
            ("＂ＡＰＩ＿ＫＥＹ＝ＤＥＭＯ＂。密码为空！", "＂ＡＰＩ＿ＫＥＹ＝[REDACTED]＂。密码为空！"),
            ("password is required-DEMO", "password is [REDACTED]"),
            ('Use "private_key=DEMO" here.', 'Use "private_key=[REDACTED]" here.'),
            ("“密码是DEMO”（口令为DEMO）", "“密码是[REDACTED]”（口令为[REDACTED]）"),
            ('Cookie: sid=DEMO; name="DEMO two"; Keep this.', 'Cookie: [REDACTED]; Keep this.'),
            ("api_key=sk-DEMODEMODEMO.DEMO", "api_key=[REDACTED]"),
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(redact(prompt), expected)
                self.assertEqual(redact(expected), expected)

    def test_descriptions_and_markers_are_unchanged(self):
        for prompt in DESCRIPTIONS:
            with self.subTest(prompt=prompt):
                self.assertEqual(redact(prompt), prompt)
                self.assertFalse(mcp._hidden(prompt))
        for prompt in (
            "Keep [REDACTED] as written.", "password=[REDACTED]. Keep it.",
            "Show \x60access_key=[REDACTED]\x60.", 'Say "password is [REDACTED]".',
            'private_key: "[REDACTED]"', "Authorization: Bearer [REDACTED]",
            "secret = [REDACTED PRIVATE KEY]", "密码为[REDACTED]，继续。",
            "Use a password manager.", "token_count=10", "the key is to test",
            "password issue", "notpassword=public", "secretary: public", "monkey=public",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(redact(prompt), prompt)

    def test_long_whitespace_and_unclosed_quotes(self):
        gap = " " * 50000
        self.assertEqual(redact("password" + gap), "password" + gap)
        self.assertEqual(redact("password is" + gap + "[REDACTED]"), "password is" + gap + "[REDACTED]")
        self.assertEqual(redact('password="' + 'DEMO\\"' * 20000), 'password="[REDACTED]')
        self.assertEqual(redact("-----BEGIN PRIVATE KEY-----\nDEMO\n" * 2000), "[REDACTED PRIVATE KEY]")


class LedgerPrivacyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        self.home = self.project / "state"
        self.key = self.project, "codex", "synthetic"
        self.ledger = Ledger(self.home)
        self.addCleanup(self.ledger.close)
        self.ws = Workspace(self.project, self.home, "codex", 3600)

    def legacy(self, *prompts):
        # Simulate a writer predating the assignment checks, including its
        # original offsets, independently split snippets and source identity.
        with patch.object(engine, "redact", lambda text: text):
            for prompt in prompts:
                self.ledger.record(*self.key, prompt)

    def retrieve(self, name, **args):
        key = project_key(self.project), *self.key[1:]
        return mcp._retrieve(self.ledger.db_path, key, 3600, name, args)

    def test_fresh_capture_and_normal_prose(self):
        for prompt in ("password is DEMO", "access_key=DEMO", "private_key=DEMO", "密码是DEMO。"):
            handle("codex", "UserPromptSubmit", dict(cwd=str(self.project), session_id=self.key[2],
                                                     prompt=prompt), self.home)
        self.ledger.record(*self.key, DESCRIPTIONS[0])
        for table in ("sources", "snippets"):
            texts = [row[0] for row in self.ledger.db.execute(f"SELECT body FROM {table}")]
            self.assertNotIn("DEMO", str(texts))
        self.assertEqual(self.ws.find("DEMO")["matches"], [])
        self.assertEqual(self.ws.find("登录页")["matches"][0]["body"], DESCRIPTIONS[0])
        self.assertEqual([r["quote"] for r in self.retrieve("relay_context")["items"]], [DESCRIPTIONS[0]])
        self.assertEqual(self.ledger.preview(*self.key).rows[0]["body"], DESCRIPTIONS[0])
        self.assertEqual(self.ledger.recall(*self.key)["sources"][0]["body"], "password is [REDACTED]")

    def test_quiet_submit_checks_only_the_incoming_prompt(self):
        self.legacy("password is DEMO", "Keep the guide offline.")
        payload = dict(cwd=str(self.project), session_id=self.key[2], turn_id="new", prompt="Continue.")
        with patch.object(engine, "redact", wraps=redact) as check:
            self.assertEqual(handle("codex", "UserPromptSubmit", payload, self.home), {})
            check.assert_called_once_with("Continue.")

    def test_mismatched_legacy_snippet_cannot_be_served_in_isolation(self):
        self.ledger.record(*self.key, "Keep the guide offline.")
        self.ledger.db.execute("UPDATE snippets SET body='access_key=DEMO'")
        self.assertEqual(self.ledger.preview(*self.key).rows, [])
        self.assertEqual(self.ws.find("DEMO")["matches"], [])
        self.assertEqual(self.retrieve("relay_turn", turn=1)["items"], [])

    def test_legacy_recall_filters_and_budgets_only_sanitized_text(self):
        self.legacy("密码为DEMO。")
        expected = "密码为[REDACTED]。"
        size = len(expected.encode())
        with closing(sqlite3.connect(self.ledger.db_path.as_uri() + "?mode=ro", uri=True)) as conn:
            reader = Ledger.reader(conn)
            miss = reader.recall(*self.key, query="demo", limit=0)
            self.assertEqual((miss["sources"], miss["omitted_sources"]), ([], 0))
            small = reader.recall(*self.key, turn=1, limit=size - 1)
            self.assertEqual((small["sources"], small["omitted_sources"]), ([], 1))
            hit = reader.recall(*self.key, query="密码", limit=size)["sources"][0]
            self.assertEqual(hit["body"], expected)
            self.assertNotEqual(hit["digest"], conn.execute("SELECT digest FROM sources").fetchone()[0])
            self.assertEqual(conn.total_changes, 0)
        runner = Path(engine.__file__).with_name("runner.py")
        result = subprocess.run([sys.executable, "-B", "-I", str(runner), "--home", str(self.home),
                                 "recall", "--project", str(self.project), "--agent", "codex",
                                 "--session", self.key[2], "--turn", "1"],
                                cwd=self.project, capture_output=True, check=True, timeout=10)
        self.assertEqual(json.loads(result.stdout)["sources"], [hit])
        self.assertNotIn(b"DEMO", result.stdout + result.stderr)

    def test_legacy_sources_never_replay_detached_snippets_or_mutate_on_read(self):
        self.ledger.record(*self.key, "Keep the guide offline.")
        self.legacy("password is DEMO", "access_key=DEMO", "private_key=DEMO",
                    "请保留这句。口令为\nDEMO。", "password is 'DEMO one; two'")
        db = self.ledger.db
        before = list(db.iterdump())
        sid = self.ledger.session(*self.key)
        with closing(sqlite3.connect(self.ledger.db_path.as_uri() + "?mode=ro", uri=True)) as conn:
            reader = Ledger.reader(conn)
            for snapshot in (None, (0, None)):
                sources, rows = reader._history(sid, False, None, snapshot=snapshot)
                self.assertNotIn("DEMO", str((sources, rows)))
                self.assertEqual([r["seq"] for r in rows], [1])
                self.assertEqual(sources[-1]["seq"], 6)
            self.assertEqual(reader.page(*self.key)["total"], 1)
            self.assertNotIn("DEMO", str(reader.preview(*self.key)))
            self.assertEqual(conn.total_changes, 0)
        self.assertNotIn("DEMO", str(self.ws.snapshot()))
        self.assertEqual(self.ws.find("DEMO")["matches"], [])
        self.assertEqual(self.ws.find("请保留")["matches"], [])
        self.assertEqual([r["seq"] for r in self.ws.find("guide")["matches"]], [1])
        self.assertEqual(self.retrieve("relay_search", query="DEMO")["items"], [])
        self.assertEqual(self.retrieve("relay_turn", turn=3)["items"], [])
        self.assertEqual([r["turn"] for r in self.retrieve("relay_context")["items"]], [1])
        self.assertEqual(list(db.iterdump()), before)
        payload = dict(cwd=str(self.project), session_id=self.key[2], source="resume")
        response = handle("codex", "SessionStart", payload, self.home)
        self.assertIn("Keep the guide offline.", str(response))
        self.assertNotIn("DEMO", str(response))
        self.assertEqual(db.execute("SELECT body FROM sources WHERE seq=2").fetchone()[0], "password is DEMO")

    def test_protected_snapshot_distinguishes_same_redaction_from_same_source(self):
        self.legacy("password is DEMO")
        self.ledger.record(*self.key, "Keep the guide offline.")
        sid = self.ledger.session(*self.key)
        sources, _ = self.ledger._history(sid, False, None, snapshot=(0, None))
        self.assertEqual(self.ledger._history_change(sid, sources), "unchanged")
        with closing(Ledger(self.home)) as writer:
            def concurrent_render(*args):
                writer.record(*self.key[:2], "other", "Other session.")
                return original(*args)

            original = engine.render
            with patch.object(engine, "render", concurrent_render):
                pack = self.ledger.restore_for_turn(*self.key, 3600, "resume")
            self.assertIn("Keep the guide offline.", pack.text)
            self.assertNotIn("DEMO", pack.text)
            writer.record(*self.key, "Keep the examples.")
            self.assertEqual(self.ledger._history_change(sid, sources), "appended")
            writer.db.execute("UPDATE sources SET body='password is DEMO2' WHERE session_id=? AND seq=1", (sid,))
            self.assertEqual(self.ledger._history_change(sid, sources), "replaced")
