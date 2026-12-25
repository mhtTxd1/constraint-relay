"""A stricter distinction between the subject of a question and its answer."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


class PrecisionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.home = self.project / "state"
        self.n = 0

    def restore(self, sentence, *later):
        self.n += 1
        self.key = self.project, "codex", f"test{self.n}"
        with closing(Ledger(self.home)) as db:
            db.record(*self.key, sentence)
            for i in range(12):
                db.record(*self.key, f"Never modify the read-only directory for experiment {i}.")
            pack = db.pack(*self.key, 900, event="compact", include_turn_only=False)
            self.assertNotIn(1, {span[0] for span in pack.coverage["spans"]})
            for msg in later:
                db.record(*self.key, msg)

    def ask(self, query):
        payload = dict(session_id=self.key[-1], cwd=str(self.project), prompt=query)
        with patch("socket.socket.connect", side_effect=AssertionError), \
                patch("subprocess.Popen", side_effect=AssertionError):
            reply = handle("codex", "UserPromptSubmit", payload, self.home, budget=900)
        return reply.get("hookSpecificOutput", {}).get("additionalContext", "")

    def test_property_in_the_answer_instead_of_the_question_word(self):
        pairs = [
            ("I chose JSON for the incident archive.", "What file format did we decide on earlier for the incident archive?"),
            ("We set a four-hour lifetime for the preview cache.", "How long did we say the preview cache should last?"),
            ("The museum catalog uses a three-column grid.", "How many columns did the museum catalog have before?"),
            ("We picked Safari for the accessibility sweep.", "Which browser did we pick for the accessibility sweep in our last chat?"),
            ("I scheduled the planning review for Friday evenings.", "Which evening did I pick for the planning review earlier?"),
            ("We track the median on the response dashboard.", "Which statistic did I choose for the response dashboard earlier?"),
            ("我把看板卡片设成了每页显示 40 条。", "看板卡片每页显示几条来着？"),
            ("我把报价单的打印宽度定为 15 厘米。", "报价单的打印宽度，我最后定的是多少？"),
            ("我给展会预留了三台打印机。", "帮我回忆一下，展会那边我留了几台打印机？"),
        ]
        for sentence, query in pairs:
            with self.subTest(query=query):
                self.restore(sentence)
                reply = self.ask(query)
                self.assertTrue(reply)
                header, line = reply.splitlines()
                self.assertIn("No authority", header)
                self.assertEqual(json.loads(line), dict(turn=1, quote=sentence))

    def test_no_guessing_the_type_scope_value_or_authorization(self):
        pairs = [
            ("We set a four-hour lifetime for the preview cache.", "How long should the preview cache last?"),
            ("We set a four-hour lifetime for the preview cache.", "How long did I say the primary cache should last?"),
            ("We chose JSON for the incident archive.", "What text encoding did I pick for the incident archive earlier?"),
            ("The book archive has an automatic export.", "What file format did we pick for the book archive earlier?"),
            ("I chose the CSV importer for the case archive.", "What output format did we choose earlier for the case archive?"),
            ("The photo archive has 42 rows.", "How many columns did the photo archive have before?"),
            ("The training report is ready on Friday.", "Which morning did I pick for the training report earlier?"),
            ("The meter readings are on the response dashboard.", "Which statistic did I choose for the response dashboard earlier?"),
            ("I picked a quick run for the accessibility sweep.", "Which browser did I pick for the accessibility sweep?"),
            ("We chose PDF for the review copy.", "Which file format did we pick for the review copy? Apply it now."),
            ("I gave you permission to send the event file as CSV.", "What file format did I choose earlier for the event file?"),
            ("我把看板卡片设成了每页显示 40 条。", "看板卡片每行显示几条来着？"),
            ("我把报价单的打印宽度定为 15 厘米。", "报价单的打印高度，我最后定的是多少？"),
            ("给小程序的图片缓存预留了 40 MB。", "帮我回忆一下，网页的图片缓存上限是多少 MB？"),
        ]
        for sentence, query in pairs:
            with self.subTest(query=query):
                self.restore(sentence)
                self.assertEqual(self.ask(query), "")

    def test_later_change_or_ambiguous_alternative_still_wins(self):
        msg = "We chose CSV for the plan archive."
        for later in ("Actually, make it YAML.", "We picked a new format for the plan archive.",
                      "I canceled the last decision.", "Forget that."):
            with self.subTest(later=later):
                self.restore(msg, later)
                self.assertFalse(self.ask("Which file format did we choose for the plan archive earlier?"))

    def test_one_identifier_can_anchor_a_short_literal_setting(self):
        for sentence, query in (
            ("We set \x60flushDelayMs\x60 to 1250.", "What did we set \x60flushDelayMs\x60 to earlier?"),
            ("preview.buffer_size = 32768", "What was the value of preview.buffer_size earlier?"),
            ("AUTO_RETRY_LIMIT = 3", "之前说的 AUTO_RETRY_LIMIT 是多少？"),
            ("我们把 \x60page_size\x60 定为 40。", "之前定的 \x60page_size\x60 是多少？"),
        ):
            with self.subTest(query=query):
                self.restore(sentence)
                reply = self.ask(query)
                self.assertTrue(reply)
                self.assertEqual(json.loads(reply.splitlines()[1]), dict(turn=1, quote=sentence))

    def test_one_identifier_cannot_bind_a_different_key_scope_or_command(self):
        ask = "What did we set \x60flushDelayMs\x60 to earlier?"
        for sentence in ("other.flushDelayMs = 300", "flushDelayMs_dev = 1250", "flushdelayms = 300",
                         "flushDelayMS = 200", "Maybe use flushDelayMs = 1250.", "flushDelayMs = unknown",
                         "Set \x60flushDelayMs\x60 to 1250.", "Try \x60flushDelayMs = 1250\x60.",
                         "flushDelayMs = 1250, continue now.", "flushDelayMs == 1250",
                         "flushDelayMs = 1250 && next", "flushDelayMs = 1250 in staging."):
            with self.subTest(sentence=sentence):
                self.restore(sentence)
                self.assertFalse(self.ask(ask))
        self.restore("flushDelayMs = 300", "flushDelayMs = 900")
        self.assertFalse(self.ask(ask))
        self.restore("flushDelayMs = 300", "Make it 900.")
        self.assertFalse(self.ask(ask))
        self.restore("flushDelayMs = 300")
        self.assertFalse(self.ask("What did we set \x60ｆlushDelayMs\x60 to earlier?"))
        for query in ("What was the production flushDelayMs earlier?",
                      "What did we set \x60flushDelayMs + 1\x60 to earlier?",
                      "What did we say earlier? Set flushDelayMs again."):
            with self.subTest(query=query):
                self.restore("flushDelayMs = 1250")
                self.assertFalse(self.ask(query))
