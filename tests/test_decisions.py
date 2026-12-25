"""Priority under pressure, without reclassifying or discarding user messages."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.adaptive import update
from constraint_relay.decisions import prioritize
from constraint_relay.engine import Ledger


INTRO = "Let's get the publication layout in order."
GUARD = "Do not change any of the originals."
REVISION = "I checked last night's print. Change the spacing from 8 pixels to 12 pixels. Use the same value on both pages."
SAVED = "Make the browser panels visible by default. It saves an extra click."


def changes(*lines, samples=(), row=None, rank=90):
    source = {i: {"body": t} for i, t in enumerate(lines, 1)}
    groups = {n: [dict(source_id=n, state="active", body=text["body"], category="goal")]
              for n, text in source.items()}
    groups[1][0].update(row or {})
    ranks = dict.fromkeys(groups, rank)
    return prioritize(groups, ranks, source, samples)


class SettingHints(unittest.TestCase):
    def test_pressure_is_the_only_trigger_and_whole_original_turns_survive(self):
        examples = (
            REVISION, SAVED,
            "源文件上试过一次，之前定的蓝色太暗了。标题文字改用青绿色，打印也沿用这版。",
            "Set the spacing between headings to 12 pixels. That gives me room for my notes.",
            "手上换了纸笔。标题字号改成二十像素。按这个尺寸保存。",
            "Change my earlier choice for notifications. Leave the counter off by default.",
        )
        tail = [f"Please add a label above the {label} section and align it with the left margin."
                for label in "title contents chapters warnings examples bibliography glossary index footnotes "
                             "references authors cover credits math fonts".split()]
        for text in examples:
            with self.subTest(text=text), TemporaryDirectory() as directory:
                root = Path(directory)
                db = Ledger(root / "db")
                key = root, "codex", "proof"
                try:
                    for msg in (INTRO, GUARD, text, *tail):
                        db.record(*key, msg)
                    before = db.db.total_changes
                    full = db.preview(*key, 3600)
                    small = db.preview(*key, 900)
                    self.assertEqual(db.db.total_changes, before)
                    self.assertLessEqual(len(small.pack.text.encode()), 900)
                    self.assertIn(GUARD, small.pack.text)
                    sent = [json.loads(row) for row in small.pack.text.splitlines() if row.startswith("{")]
                    self.assertEqual("".join(row["quote"] for row in sent if row["turn"] == 3), text)
                    marked = [r for r in small.rows if r.get("memory_focus")]
                    self.assertEqual([r["seq"] for r in marked], [3])
                    self.assertTrue(marked[0]["included"])
                    self.assertFalse(any(r.get("memory_focus") for r in full.rows))
                    update(db, *key, "mode", value="classic")
                    classic = db.preview(*key, 900)
                    self.assertNotIn(3, {r["seq"] for r in classic.rows if r["included"]})
                    self.assertEqual(db.preview(*key, 3600).pack.text, full.pack.text)
                    self.assertEqual([(r["seq"], r["state"]) for r in small.rows],
                                     [(r["seq"], r["state"]) for r in classic.rows])
                finally:
                    db.close()

    def test_no_priority_for_quoted_tentative_operational_or_observed_values(self):
        for text in (
            "Maybe change the paragraph gap from 4 to 9.",
            "For example, set the text size to 20.",
            'Someone suggested: "Change the color from blue to orange."',
            "Set the page margin to 17 for now.",
            "Set the backup size to 12 and upload the draft.",
            "Change my earlier permission. You may publish now.",
            "Set the access_token limit to 25.",
            "If time permits, show two columns by default.",
            "刚才试了一下，以前的轮换时间改成了三分钟。",
            "如果颜色太淡，标题统一改用深色。",
            "他建议把边距调成四像素。",
            "之前定的起始行要改成第六行吗？",
            "我在等车的时候换到窗边坐了五分钟。",
        ):
            with self.subTest(text=text):
                self.assertFalse(changes(text))

    def test_only_unlinked_complete_active_goals_can_move(self):
        self.assertEqual(changes(SAVED), {1})
        self.assertEqual(changes(REVISION), {1})
        for extra in ({"turn_only": True}, {"state": "retired"}, {"memory_vote": "less"},
                      {"category": "change"}, {"paused_by": 2}, {"review_turns": [1]},
                      {"memory_stream": True}, {"body": "Make the browser panels visible by default."}):
            with self.subTest(extra=extra):
                self.assertFalse(changes(SAVED, row=extra))
        self.assertFalse(changes(REVISION, samples={1}))
        self.assertFalse(changes(REVISION, rank=108))

    def test_later_retractions_and_revisions_veto_the_bonus(self):
        for text in ("Forget the browser layout.", "I withdraw my last statement.", "撤回上一句。", "全部作废。"):
            self.assertNotIn(1, changes(SAVED, text))
        self.assertEqual(changes(SAVED, "Hide the browser panels by default."), {2})
        self.assertEqual(changes(SAVED, "The counter took 12 ms."), {1})
        self.assertNotIn(1, changes(SAVED, "Please review. " * 50))
