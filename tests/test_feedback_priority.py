"""Synthetic feedback through the local selection and hook paths."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


# Leave room for one of two short observations after the map tasks.
LAYERS = [f"Add the {name} layer to the map." for name in
          "river mines trees city wall ocean trails valley beach reserves roads".split()]
STATUS = "Status: The layout draft arrived from the studio this morning with a printed copy."
RULES = [f"Never edit the read-only folder for the archived project module {n}." for n in range(13)]


class FeedbackPriority(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.db = Ledger(self.project / "state")
        self.addCleanup(self.db.close)

    def record(self, key, *messages):
        for message in messages:
            self.db.record(*key, message)

    def rate(self, key, n, value):
        return update(self.db, *key, "rate", turn=n, value=value)

    def test_learned_less_cannot_hide_a_correction_or_withdrawal(self):
        train = self.project, "codex", "training"
        self.record(train, "随记｜窗外在下雨。", "随记｜刚喝了咖啡。",
                    "Aside | The tea is warm.", "Aside | The weather is pleasant.")
        for n in range(1, 5):
            self.rate(train, n, "less")
        for i, (old, edit, aside) in enumerate((
            ("茶杯是蓝色。", "随记｜我说错了，茶杯是红色。", "随记｜铅笔在桌上。"),
            ("茶杯是蓝色。", "随记｜收回刚才关于茶杯的说法。", "随记｜铅笔在桌上。"),
            ("The logo features a desk.", "Aside | I withdraw the desk illustration.", "Aside | Tea is hot."),
            ("The desk is blue.", "Aside | I misspoke, the desk is green.", "Aside | Tea is hot."),
        )):
            with self.subTest(edit=edit):
                key = self.project, "codex", str(i)
                self.record(key, "Draft the cover.", old, edit, aside, "Add a title.")
                view = self.db.preview(*key)
                self.assertEqual(view.pack.coverage["omitted"], 0)
                self.assertEqual(view.rows[3].get("memory_match"), "less")
                self.assertFalse(view.rows[2].get("can_reduce"))
                with self.assertRaises(ValueError):
                    self.rate(key, 3, "less")
                for event in ("compact", "resume"):
                    pack = self.db.restore_for_turn(*key, 3600, event)
                    self.assertIn(edit, pack.text)
                    self.assertNotIn(aside, pack.text)

    def test_automatic_aside_cluster_keeps_explicit_changes_without_feedback(self):
        key = self.project, "codex", "no-votes"
        background = ["随记｜窗外在下雨。", "随记｜刚喝了咖啡。", "随记｜便签在桌上。"]
        edits = ["随记｜我看错了，茶杯是红色。", "随记｜刚才的茶杯描述有误。",
                 "Aside | I'm retracting the desk illustration.", "Aside | I take that back about the desk.",
                 "Aside | I am withdrawing the desk illustration.", "Aside | I rescinded the desk order."]
        self.record(key, "Draft a story.", *background, *edits, "Add a title.")
        view = self.db.preview(*key)
        self.assertEqual(view.pack.coverage["memory"]["votes"], 0)
        self.assertEqual([r["body"] for r in view.rows if r.get("deferred")], background)
        for edit in edits:
            self.assertIn(edit, view.pack.text)

    def crowded(self, key, old, later, vote=True):
        self.record(key, "Draw a coastal map.", old)
        if vote:
            self.rate(key, 2, "more")
        self.record(key, later, *LAYERS, STATUS)

    def selected(self, key, event):
        pack = self.db.restore_for_turn(*key, 900, event)
        self.assertLessEqual(pack.byte_count, 900)
        return {n for n, _, _ in pack.coverage["spans"]} & {2, 3}

    def test_more_does_not_displace_an_explicit_same_subject_revision(self):
        for i, (old, edit) in enumerate((
            ("The accent color is blue.", "I was wrong about the accent color, it is green."),
            ("标题颜色是蓝色。", "我说错了，标题颜色是绿色。"),
            ("I like a blue accent.", "I changed my mind, I like a red accent."),
            ("The timeout is 30 seconds.", "I was wrong, the timeout is 60 seconds."),
            ("The accent color is blue.", "I was wrong: the accent color is green."),
            ("The accent color is blue.", "I was wrong about the accent color, it's green."),
            ("Header: The color is blue.", "Header: I was wrong, the color is green."),
            ("The accent color is blue.", "I retract my statement about the accent color."),
            ("标题颜色是蓝色。", "我收回刚才关于标题颜色的说法。"),
        )):
            with self.subTest(edit=edit):
                key = self.project / str(i), "codex", "revision"
                self.crowded(key, old, edit)
                self.assertIs(self.db.preview(*key, 900).rows[1].get("memory_superseded"), True)
                for event in ("compact", "resume"):
                    self.assertEqual(self.selected(key, event), {3})
                view = self.db.preview(*key)
                self.assertEqual(view.rows[1].get("memory_vote"), "more")
                self.assertNotIn("memory_superseded", view.rows[1])
                self.assertEqual([r["body"] for r in view.rows if r["included"] and r["seq"] in (2, 3)],
                                 [old, edit])
                self.assertEqual(self.db.recall(*key, turn=2)["sources"][0]["body"], old)
                self.assertEqual(self.rate(key, 2, "undo")["votes"], 0)
                self.assertEqual(self.selected(key, "resume"), {3})

    def test_explicit_adjacent_withdrawal_outweighs_feedback_under_pressure(self):
        for i, (old, edit) in enumerate((
            ("An amber badge means the invoice is settled.", "I withdraw that definition."),
            ("黄色徽章表示发票已结清。", "我收回刚才的定义。"),
            ("The accent color is blue.", "I retract my previous statement."),
            ("The estimate is six days.", "I take that back."),
            ("汇报时间是周六。", "上一条作废。"),
        )):
            with self.subTest(edit=edit):
                key = self.project / str(i), "codex", "withdrawal"
                self.crowded(key, old, edit)
                view = self.db.preview(*key, 900)
                self.assertTrue(view.rows[1].get("memory_superseded"))
                self.assertEqual(view.rows[2]["category"], "change")
                self.assertIn(edit, view.pack.text)
                self.assertEqual(view.rows[1]["memory_vote"], "more")
                for mode in ("adaptive", "classic"):
                    update(self.db, *key, "mode", value=mode)
                    for event in ("compact", "resume"):
                        self.assertEqual(self.selected(key, event), {3})
                    wide = self.db.preview(*key).pack.text
                    self.assertIn(old, wide)
                    self.assertIn(edit, wide)

    def test_no_automatic_target_or_bonus_change_for_indirect_speech(self):
        for i, later in enumerate(("I might withdraw that definition.",
                                   "She said I withdraw that definition.",
                                   "If you object, I retract my previous statement.",
                                   "我没有收回刚才的定义。", "你要我撤回上一句吗？",
                                   "例句：上一条作废。")):
            with self.subTest(later=later):
                key = self.project / str(i), "codex", "example"
                self.crowded(key, "An amber badge means the invoice is settled.", later)
                view = self.db.preview(*key, 900)
                self.assertFalse(view.rows[1].get("memory_superseded"))
                self.assertFalse(view.rows[2].get("previous_withdrawal"))

    def test_more_still_wins_without_clear_same_subject_revision(self):
        for i, (old, later) in enumerate((
            ("The accent color is blue.", "I was wrong about the border color, it is green."),
            ("The accent color is blue.", "The accent color is green."),
            ("The accent color is blue.", "Maybe I was wrong about the accent color."),
            ("The accent color is blue.", "They said I was wrong about the accent color."),
            ("The accent color is blue.", "I was wrong, the accent color is maybe green."),
            ("Header: The color is blue.", "Footer: I was wrong, the color is green."),
            ("The accent color is blue.", "I retract my statement about the border color."),
            ("I like a blue accent.", "I changed my mind, I like a blue border."),
            ("标题颜色是蓝色。", "我说错了，正文颜色是绿色。"),
            ("标题颜色是蓝色。", "假如我说错了，标题颜色是绿色。"),
            ("标题颜色是蓝色。", "我说错了，标题颜色是绿色还是黄色。"),
        )):
            with self.subTest(later=later):
                key = self.project / str(i), "codex", "independent"
                self.crowded(key, old, later)
                self.assertEqual(self.selected(key, "compact"), {2})
                self.rate(key, 2, "undo")
                self.assertEqual(self.selected(key, "resume"), {3})

    def test_learned_more_is_limited_only_in_the_revised_session(self):
        train = self.project, "codex", "training"
        self.record(train, "Note: Morning tea.", "Note: Evening tea.")
        for n in (1, 2):
            self.rate(train, n, "more")
        for name, subject, expected in (("revised", "accent", {3}), ("other", "border", {2})):
            key = self.project, "codex", name
            self.crowded(key, "Note: The accent color is blue.",
                         f"I was wrong about the {subject} color, it is green.", vote=False)
            self.assertEqual(self.selected(key, "resume"), expected)
        self.assertEqual(self.db.preferences(*train[:2]).summary()["patterns"], 1)

    def ask(self, key, query):
        project, agent, session = key

        def fire(event, **fields):
            payload = dict(cwd=str(project), session_id=session, **fields)
            reply = handle(agent, event, payload, self.db.home, 900)
            return reply.get("hookSpecificOutput", {}).get("additionalContext", "")

        if agent == "gemini":
            self.assertFalse(fire("PreCompress"))
            text = fire("BeforeAgent", prompt=query)
        else:
            self.assertIn(RULES[-1], fire("SessionStart", source="compact"))
            text = fire("UserPromptSubmit", prompt=query)
        self.assertIn("[Possible matches", text)
        return [json.loads(line)["turn"] for line in text.partition("[Possible matches")[2].splitlines()[1:]]

    def test_classic_pauses_votes_and_templates_for_assisted_questions(self):
        for agent in ("codex", "gemini"):
            for direct, first, second, query in (
                (False, "Note: The quiet zone label is amber.", "The guest zone label is violet.",
                 "What was the quiet zone label and which guest zone label should appear?"),
                (True, "随记：茶杯是蓝色。", "餐盘是绿色。", "之前的茶杯和餐盘分别是什么颜色？"),
            ):
                with self.subTest(agent=agent, direct=direct):
                    train = self.project, agent, "training"
                    update(self.db, *train, "assist", value="host")
                    if not direct:
                        self.record(train, "Note: The tea is warm.", "Note: The weather is pleasant.")
                        for n in (1, 2):
                            self.rate(train, n, "less")
                    for mode, expected in (("classic", [2, 3]), ("adaptive", [3])):
                        key = self.project, agent, f"{mode}-{direct}"
                        self.record(key, "Draft a guide.", first, second, *RULES)
                        update(self.db, *key, "mode", value="adaptive")
                        if direct:
                            self.rate(key, 2, "less")
                        update(self.db, *key, "mode", value=mode)
                        self.assertEqual(self.ask(key, query), expected)
