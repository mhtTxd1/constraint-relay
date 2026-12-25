"""Invented literals and isolated ledgers only. No commands or URLs are run."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from constraint_relay import engine
from constraint_relay.engine import Ledger, redact
from constraint_relay.hooks import handle


# One replacement per example, including both ends of compound credentials.
INPUTS = (
    ("curl -H 'Authorization: ApiKey {}' https://demo.invalid/", "TOYVALUE=="),
    ("Proxy-Authorization:\tNegotiate  {}\r\nAccept: text/plain", "TOYVALUE+/="),
    ("Authorization: Bot {}\nKeep this line.", "TOYVALUE"),
    ("curl -H 'Authorization: Token {}' https://demo.invalid/", 'token="TOYVALUE"'),
    ('Authorization: Digest {}\r\nHost: demo.invalid', 'username="TOYVALUE", response="TOYEND"'),
    ('Authorization: Digest {}\nKeep this.', 'username="TOYVALUE TOYEND'),
    ('Authorization: OAuth {}', 'oauth_nonce="TOYVALUE\\"x", oauth_signature="TOYEND"'),
    ('Authorization: AWS4-HMAC-SHA256 {}', "Credential=TOYVALUE/test, SignedHeaders=host;date, Signature=TOYEND"),
    ('curl -H "Cookie: {}" https://demo.invalid/', "sid=TOYVALUE; xsrf=TOYEND"),
    ("Cookie: {}\r\nAccept: */*", "sid=TOYVALUE'a; name=; xsrf = TOYEND"),
    ("Set-Cookie: {}; Path=/; HttpOnly", "sid=TOYVALUE"),
    ("请保留 [示例](https://{}@demo.invalid:8888/文档?q=2#页)。", "TOYVALUE:p%40ss:TOYEND"),
    ("git clone https://{}@git.invalid/org/repo.git", "TOYVALUE"),
    ("ssh://{}@git.invalid:2222/demo", "demo:TOYVALUE@TOYEND"),
    ("DATABASE_URL='postgresql+psycopg://{}@[::1]:5432/db?sslmode=require'", "toy:TOYVALUE"),
    ("redis://{}@cache.invalid/0", ":TOYVALUE"),
    ("https://demo.invalid/?lang=zh&access_token={}&page=2#top", "TOYVALUE%2B!"),
    ("Server=db;PWD={{{}}};Encrypt=yes", "TOYVALUE;}}TOYEND"),
    ("AccountName=test;AccountKey={};EndpointSuffix=demo.invalid", "TOYVALUE=="),
    ('"SecretAccessKey": "{}"', "TOYVALUE"),
    ("$env:PGPASSWORD = '{}'; Write-Output 1", "TOYVALUE 空格; TOYEND"),
    ("$env:PGPASSWORD = '{}'", "TOYVALUE''TOYEND"),
    ("export REDISCLI_AUTH={}\nredis-cli ping", "TOYVALUE"),
    ("export DB_PASS={} # demo", "TOYVALUE"),
    ("npm config set //registry.invalid/:_authToken {}", "TOYVALUE"),
    ("docker login --username demo --password '{}' demo.invalid", "TOYVALUE; TOYEND"),
    ("tool --api-key\t{} --verbose", "TOYVALUE"),
    ("tool --access-token {} --offline", "TOYVALUE"),
    ("tool --password={} --offline", "TOYVALUE,TOYEND!"),
    ("curl -u '{}' https://demo.invalid", "demo:TOYVALUE"),
    ("curl -u {} https://demo.invalid", r"demo:TOYVALUE\ TOYEND"),
    ("curl --user={} https://demo.invalid", "TOYVALUE:"),
    ('Set the password to "{}". Keep UTF-8.', 'TOYVALUE \\" TOYEND'),
    ("My API key is set to {}.", "TOYVALUE"),
    ("The new token is now {}.", "TOYVALUE"),
    ("请将口令改成「{}」，保留换行。\n", "TOYVALUE；TOYEND"),
    ("密碼設成“{}”。", "TOYVALUE"),
)


class PrivacyInputTests(unittest.TestCase):
    def test_complete_values_and_stable_delimiters(self):
        for template, literal in INPUTS:
            with self.subTest(template=template):
                expected = template.format("[REDACTED]")
                self.assertEqual(redact(template.format(literal)), expected)
                self.assertEqual(redact(expected), expected)

    def test_neutral_prompts(self):
        for prompt in (
            "key=value; auth=basic; user=demo; account=1; token_count=20; password_hint=blue",
            "Use a password manager. The token is valid. The password is set.",
            "Use the token to parse the next key. The secret is to keep it simple.",
            "Use --password-stdin, --token-count and --api-key-file. Run tool --password\nlater.",
            "Use --password for login and --token to authenticate. Set the password to be optional.",
            "Document the --api-key option and the --token flag in the guide.",
            "Set access_token to expire in five minutes. 把密码改成必填项。",
            "python -u demo.py; pip install --user demo; curl --user guest https://demo.invalid/",
            "git@demo.invalid:org/repo  https://demo.invalid:443/@scope/pkg?mail=toy@demo.invalid",
            "http://[::1]:8888/路径#@锚点  mailto:demo@example.invalid",
            "检查密码是否为空。保留令牌计数、密钥名称和键值对。",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(redact(prompt), prompt)

    def test_long_near_misses_and_unclosed_value(self):
        unchanged = "a" * 50000 + "://host/@path/" + "demo://host/" * 5000 + " --password" + " " * 50000
        self.assertEqual(redact(unchanged), unchanged)
        self.assertEqual(redact('tool --password "' + 'x\\"' * 20000), 'tool --password "[REDACTED]')
        self.assertEqual(redact("Cookie: " + "a=;" * 10000 + "b=TOYEND"),
                         "Cookie: [REDACTED]")

    def test_capture_and_compact_in_an_isolated_ledger(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root) / "state"
            payload = dict(cwd=root, session_id="toy")
            safe = "Keep the local guide offline."
            prompts = [template.format(value) for template, value in INPUTS]
            expected = [template.format("[REDACTED]") for template, _ in INPUTS]
            for prompt in [*prompts, safe]:
                handle("codex", "UserPromptSubmit", dict(payload, prompt=prompt), home)
            with closing(Ledger(home)) as ledger:
                rows = ledger.db.execute("SELECT body FROM sources ORDER BY seq")
                self.assertEqual([row[0] for row in rows], [*expected, safe])
                dump = "\n".join(ledger.db.iterdump())
                self.assertNotIn("TOYVALUE", dump)
                self.assertNotIn("TOYEND", dump)

                # Simulate a pre-fix capture. Recovery must also recheck old text.
                key = root, "codex", "toy"
                with patch.object(engine, "redact", lambda text: text):
                    ledger.record(*key, "\n".join(prompts))
                self.assertEqual(ledger.recall(*key)["sources"][-1]["body"], "\n".join(expected))
                self.assertEqual(ledger.recall(*key, query="TOYVALUE")["sources"], [])
            result = handle("codex", "SessionStart", dict(payload, source="compact"), home)
            context = result["hookSpecificOutput"]["additionalContext"]
            self.assertIn(safe, context)
            self.assertNotIn("TOYVALUE", context)
            self.assertNotIn("TOYEND", context)
