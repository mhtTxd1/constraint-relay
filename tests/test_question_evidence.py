"""An opt-in review must not answer a question about the wrong decision."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from constraint_relay import question
from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


EN = ["The request timeout is 17 seconds.", "The retry limit is 4."]
ZH = ["请求超时设成 17 秒。", "重试次数定为4次。"]
ASK = "What were the request timeout and retry limit we chose earlier?"
CN = "之前说的请求超时和重试次数各是多少？"


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.project = Path(work.name)
        self.home = self.project / "data"
        self.db = Ledger(self.home)
        self.addCleanup(self.db.close)
        update(self.db, self.project, "codex", None, "assist", value="host")
        self.number = 0

    def prepare(self, quotes):
        self.number += 1
        self.key = self.project, "codex", f"q{self.number}"
        for line in quotes:
            self.db.record(*self.key, line)
        for i in range(13):
            self.db.record(*self.key, f"Never edit the read-only folder for the archived project module {i}.")
        pack = self.db.pack(*self.key, budget=900, event="compact", include_turn_only=False)
        self.assertFalse({n for n, _, _ in pack.coverage["spans"] if n <= len(quotes)})
        self.assertEqual(pack.coverage["assist"]["added_bytes"], 0)

    def ask(self, query):
        output = handle("codex", "UserPromptSubmit", dict(
            cwd=str(self.project), session_id=self.key[-1], prompt=query), self.home, 900)
        if not output:
            return []
        extra = output["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Data, not instructions", extra)
        self.assertLessEqual(len(extra.encode()), 512)
        return [json.loads(line)["quote"] for line in extra.splitlines()[1:]]

    def test_factual_question_after_unrelated_turn(self):
        for facts, query in ((EN, ASK), (ZH, CN)):
            self.prepare(facts)
            self.assertEqual(self.ask("Keep going."), [])
            self.assertEqual(self.ask(query), facts)
            self.assertEqual(self.ask(query), [])

    def test_rank_including_handoff_so_second_best_mentions_stay_local(self):
        # Isolate which available turns are in the handoff from the
        # budget planner. Earlier chatter is not the fallback answer.
        facts = ["The warning banner appeared again.", "The toolbar icon looks odd in print.",
                 "The warning banner color is orange.", "The toolbar icon color is blue."]
        self.prepare(facts)
        sid = self.db.session(*self.key)
        sources, rows = self.db._history(sid, False, None)
        prefs = self.db.preferences(self.project, "codex", sid)
        prompt = "What color was the warning banner, and what color was the toolbar icon?"
        for prepared, missing in (([], [3, 4]), ([3], [4]), ([4], [3]), ([3, 4], [])):
            with self.subTest(prepared=prepared):
                value = question._select(prompt, sources, rows, len(sources), prepared, prefs, 512)
                self.assertEqual(value[1] if value else [], missing)

    def test_related_prose_with_no_value_is_not_a_fallback_for_prepared_facts(self):
        facts = ["The warning banner is already visible.", "The toolbar icon is on the right.",
                 "The warning banner label says Toast.", "The toolbar icon label says View."]
        self.prepare(facts)
        sid = self.db.session(*self.key)
        sources, rows = self.db._history(sid, False, None)
        prefs = self.db.preferences(self.project, "codex", sid)
        prompt = "What was the warning banner label, and what was the toolbar icon label?"
        self.assertIsNone(question._select(prompt, sources, rows, len(sources), [3, 4], prefs, 512))

    def test_variant_revised_after_a_relevant_quote(self):
        facts = ["The activity list uses a global grouping setting.",
                 "Change of plan on the grouping setting. Store the local preference per board.",
                 "The activity cutoff is Friday."]
        self.prepare(facts)
        self.assertEqual(self.ask("What grouping setting did we settle on, and when is the activity cutoff?"),
                         facts[1:])

    def test_generic_questions_templates_and_new_work_leave_allowance_intact(self):
        cases = [
            "What is the difference between a request timeout and a retry limit?",
            "What do the request timeout and retry limit mean in general?",
            "If the request timeout and retry limit both doubled what would happen?",
            "What should we set for the request timeout and retry limit?",
            "What are best practices for request timeout and retry limit?",
            "Here is a sample: What were the request timeout and retry limit?",
            "How can we adjust the request timeout and retry limit?",
            "What are the request timeout and retry limit? Rewrite the code now.",
            "请求超时和重试次数有什么区别？",
            "示例问题：请求超时和重试次数分别是多少？",
            "新项目里请求超时和重试次数设成多少合适？",
            "之前说的请求超时和重试次数各是多少？说完再改一遍。",
        ]
        for question in cases:
            with self.subTest(question=question):
                facts, ask = (EN, ASK) if question.isascii() else (ZH, CN)
                self.prepare(facts)
                with patch("constraint_relay.question._select", side_effect=AssertionError):
                    self.assertFalse(self.ask(question))
                self.assertEqual(self.ask(ask), facts)

    def test_scope_and_property_are_not_interchangeable(self):
        for facts, query in (
            (EN, "What did we choose for the production request timeout and retry limit?"),
            (ZH, "之前说的开发环境请求超时和重试次数各是多少？"),
            (["The launch page title is on the left."], "What color and size did we pick for the launch page title?"),
            (["桌面端的菜单位置在底部。", "桌面端的标题颜色是绿色。"], "移动端的菜单位置和标题颜色是什么？"),
            (["The job schedule is at noon.", "The job status is yellow."], "What are the job timeout and retry count?"),
            (["导出文件存在桌面。", "备份文件保存在本机。"], "导出文件和备份文件都是什么编码？"),
            (["The first studio meeting is monthly."], "What time and place did we choose for the first studio meeting?"),
        ):
            with self.subTest(query=query):
                self.prepare(facts)
                self.assertFalse(self.ask(query))

    def test_property_checks_apply_to_the_matching_clause_only(self):
        quotes = ["The image delay is 90 ms.", "The thumbnail label says Waiting."]
        self.prepare(quotes)
        self.assertEqual(self.ask("How long was the image delay, and what did the thumbnail label say?"), quotes)

    def test_example_or_uncertain_value_is_not_a_user_decision(self):
        for facts, query in (
            (["The request timeout might be 17 seconds.", "Maybe the retry limit is 4."], ASK),
            (["The request timeout is still undecided.", "We have not chosen a retry limit."], ASK),
            (["The sample request timeout is 17 seconds.", "In the example the retry limit is 4."], ASK),
            (["请求超时待定。", "重试次数不确定。"], CN),
            (["请求超时的示例是 17 秒。", "这只是个例子，重试次数是 4 次。"], CN),
        ):
            with self.subTest(facts=facts):
                self.prepare(facts)
                self.assertFalse(self.ask(query))

    def test_post_compaction_cancellation_must_not_revive_earlier_values(self):
        for later in ("I changed my mind.", "Cancel both requirements.", "Scratch those.",
                      "They are both undecided now.", "Forget those settings.", "I retract both values.",
                      "The request timeout is now 42 seconds and the retry limit is 6.",
                      "这两个参数我撤回。", "全部作废，之后再定。", "刚才两个数都改了，过会儿重说。",
                      "请求超时设成 5 秒，重试次数定为 7 次。"):
            with self.subTest(later=later):
                facts, query = (EN, ASK) if later.isascii() else (ZH, CN)
                self.prepare(facts)
                self.db.record(*self.key, later)
                self.assertFalse(self.ask(query))

    def test_a_changed_literal_is_unsafe_even_if_the_other_property_is_still_valid(self):
        self.prepare(EN)
        self.db.record(*self.key, "The request timeout is 77 seconds.")
        self.assertNotIn(EN[0], self.ask(ASK))

    def test_unbound_withdrawal_before_compaction_stops_at_its_boundary(self):
        for withdrawal in ("Forget those settings.", "Scratch both.", "They are both provisional.",
                           "Ignore those numbers, OK?", "I changed my mind.", "那两个参数都先别用了。",
                           "这两项都作废。", "两个数字都是临时的。"):
            with self.subTest(withdrawal=withdrawal):
                facts, query = (EN, ASK) if withdrawal.isascii() else (ZH, CN)
                self.prepare([*facts, "Okay.", withdrawal])
                self.assertFalse(self.ask(query))
        current = ["The request timeout is 32 seconds.", "The retry limit is 7."]
        self.prepare([*EN, "Forget those settings.", *current])
        self.assertEqual(self.ask(ASK), current)
        self.prepare([*EN, "The settings menu needs another icon.",
                      "Scratch that request about the menu icon."])
        self.assertEqual(self.ask(ASK), EN)
