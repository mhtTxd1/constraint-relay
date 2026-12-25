"""Exercise successive cancellations on temporary ledgers and actual hook receipts."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.adaptive import update
from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle


EN = ("Build a red selector.", "Cancel the red selector.", "Restore the original red selector.")
ZH = ("开发搜索建议。", "取消搜索建议。", "恢复原来的搜索建议。")


class RepeatedCancellation(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "state"
        self.db = Ledger(self.home)
        self.addCleanup(self.db.close)
        self.session = 0

    def start(self, goal, *messages, vote=False):
        self.session += 1
        # Feedback is project-wide, so even the unrated trials need fresh roots.
        self.project = self.root / f"project-{self.session}"
        self.project.mkdir()
        self.key = self.project, "codex", str(self.session)
        self.add(goal)
        if vote:
            update(self.db, *self.key, "rate", turn=1, value="more")
        self.add(*messages)

    def add(self, *messages):
        for text in messages:
            self.db.record(*self.key, text)

    def handoff(self, budget=3600):
        results = []
        for event in ("compact", "resume"):
            payload = dict(cwd=str(self.project), session_id=self.key[2], source=event)
            response = handle("codex", "SessionStart", payload, self.home, budget)
            text = response["hookSpecificOutput"]["additionalContext"]
            entries = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
            receipt = self.db.db.execute(
                "SELECT event, bytes, coverage FROM deliveries ORDER BY id DESC LIMIT 1").fetchone()
            coverage = json.loads(receipt["coverage"])
            self.assertEqual((receipt["event"], receipt["bytes"]), (event, len(text.encode())))
            self.assertLessEqual(receipt["bytes"], budget)
            self.assertEqual(coverage["selected"], len(entries))
            self.assertEqual([s[0] for s in coverage["spans"]], [e["turn"] for e in entries])
            results.append([(e["turn"], e["quote"]) for e in entries])
        self.assertEqual(*results)
        return results[0], coverage

    def test_same_and_amended_with_and_without_feedback(self):
        guard = ("Never edit the protected layers named " + ", ".join(f"region-{i}" for i in range(50))
                 + " or any associated label groups at all.")
        for chain, amended in ((EN, "Cancel the red selector and add a map."), (ZH, "取消搜索建议，添加地图。")):
            goal, cancel, restore = chain
            for last in (cancel, amended):
                for vote in (False, True):
                    with self.subTest(last=last, vote=vote):
                        self.start(goal, cancel, vote=vote)
                        self.assertEqual(self.handoff(900)[0], [(2, cancel)])
                        self.add(restore)
                        self.assertEqual(self.handoff(900)[0], [(1, goal), (3, restore)])
                        previous = self.db.db.execute(
                            "SELECT id, coverage FROM deliveries ORDER BY id DESC LIMIT 1").fetchone()
                        self.add(last)
                        rows = self.db.preview(*self.key).rows
                        self.assertEqual([r.get("replaced_by") for r in rows], [4, 3, 4, None])
                        self.assertEqual(rows[0]["cancelled_by"], 4)
                        self.assertEqual(rows[1]["reversed_by"], 3)
                        self.assertEqual(rows[2]["restores"], [1])
                        self.assertEqual(rows[2]["reversed_by"], 4)
                        full, coverage = self.handoff()
                        self.assertEqual(full, [(4, last)])
                        self.assertEqual(coverage["memory"]["votes"], int(vote))
                        self.assertEqual(coverage["dispositions"], {"active": 1, "retired": 3})
                        self.assertEqual(coverage["spans"], [[4, 0, len(last)]])
                        self.add(guard, "Status: The layout draft arrived from the studio this morning.")
                        tight, coverage = self.handoff(900)
                        self.assertIn((5, guard), tight)
                        self.assertTrue(all(n >= 4 for n, _ in tight))
                        self.assertEqual(coverage["eligible"], 3)
                        if chain == EN and last == amended:
                            self.assertEqual(tight, [(4, last), (5, guard)])
                            self.assertEqual(coverage["omitted_turns"], [6])
                            self.assertEqual(coverage["omitted_required"], 0)
                            self.assertEqual(self.handoff(902)[0], [(4, last), (5, guard)])
                        else:
                            self.assertIn((4, last), tight)
                        saved = self.db.db.execute("SELECT coverage FROM deliveries WHERE id=?",
                                                   (previous["id"],)).fetchone()[0]
                        self.assertEqual(saved, previous["coverage"])
                        self.assertEqual(self.db.recall(*self.key, turn=3)["sources"][0]["body"], restore)

    def test_named_restore_keeps_a_sibling_on_the_very_first_cycle(self):
        for chain, edit, sibling in (
            (EN, "Cancel the red selector and add a map.", "add a map."),
            (EN, "Cancel the red selector. Add a map.", "Add a map."),
            (ZH, "取消搜索建议，添加地图。", "添加地图。"),
            (ZH, "取消搜索建议。添加地图。", "添加地图。"),
        ):
            goal, _, restore = chain
            with self.subTest(edit=edit):
                self.start(goal, edit)
                self.handoff()
                self.add(restore)
                quotes, receipt = self.handoff()
                self.assertEqual(quotes, [(1, goal), (2, sibling), (3, restore)])
                self.assertEqual(receipt["spans"][1], [2, edit.index(sibling), len(edit)])

    def test_later_undo_follows_only_the_latest_cancellation(self):
        for chain, bare, sibling, rule in (
            (EN, "Undo that cancellation.", "Write a glossary.", "Never publish."),
            (ZH, "撤回刚才的取消。", "编写词汇表。", "全程禁止上传。"),
            (("开发月报。", "取消月报。", "恢复原来的月报。"), "撤回刚才的取消。", "编写词汇表。", "禁止上传。"),
        ):
            goal, cancel, restore = chain
            with self.subTest(goal=goal):
                self.start(goal, cancel, bare, sibling, rule, cancel, restore, vote=True)
                self.assertEqual(self.handoff()[0], [(1, goal), (4, sibling), (5, rule), (7, restore)])
                rows = self.db.preview(*self.key).rows
                self.assertEqual((rows[0]["restored_by"], rows[0]["prior_cancellation"]), (7, 6))
                self.assertEqual(rows[5]["reversed_by"], 7)
                self.assertNotIn("cancelled_by", rows[0])
                self.add(cancel, bare)
                self.assertEqual(self.handoff()[0], [(1, goal), (4, sibling), (5, rule), (9, bare)])

    def test_amended_then_short_or_short_then_amended_keeps_the_other_task(self):
        for chain, edit, sibling in (
            (EN, "Cancel the red selector. Add a map.", "Add a map."),
            (EN, "Cancel the red selector and add a map.", "add a map."),
            (ZH, "取消搜索建议。添加地图。", "添加地图。"),
            (ZH, "取消搜索建议，添加地图。", "添加地图。"),
        ):
            goal, cancel, restore = chain
            for first, last, amended in ((edit, cancel, 2), (cancel, edit, 4)):
                with self.subTest(edit=edit, amended=amended):
                    self.start(goal, first, restore, last)
                    self.assertEqual(self.db.preview(*self.key).rows[0]["cancelled_by"], 4)
                    before, _ = self.handoff()
                    self.assertNotIn(3, [turn for turn, _ in before])
                    self.add(restore)
                    after, receipt = self.handoff()
                    self.assertEqual(after, [(1, goal), (amended, sibling), (5, restore)])
                    self.assertEqual(receipt["spans"][1], [amended, edit.index(sibling), len(edit)])
                    self.assertEqual(self.db.recall(*self.key, turn=amended)["sources"][0]["body"], edit)
                    snapshot = Workspace(self.project, self.home, "codex", 3600).snapshot(self.key[2])
                    for delivery, expected in zip(snapshot["history"], (before, before, after, after), strict=True):
                        spans = [snapshot["rows"][i] for i in delivery["indexes"]]
                        # The wire may include inter-sentence whitespace. Receipts
                        # always address the original, unpadded snippet boundaries.
                        self.assertEqual([(s["seq"], s["body"]) for s in spans],
                                         [(turn, quote.lstrip()) for turn, quote in expected])
                    self.add(cancel)
                    self.assertEqual(self.handoff()[0], [(amended, sibling), (6, cancel)])

    def test_only_the_matching_restore_is_superseded(self):
        self.start(*EN, *ZH, "Add a blue selector.", "Never publish the red selector.", EN[1])
        self.assertEqual([n for n, _ in self.handoff()[0]], [4, 6, 7, 8, 9])
        self.add("再次取消搜索建议。")
        self.assertEqual([n for n, _ in self.handoff()[0]], [7, 8, 9, 10])
        for chain, undo, sibling in (
            (EN, "Undo that cancellation. Restore the original red selector.", None),
            (EN, "Restore the original red selector. Add a map.", "Add a map."),
            (EN, "Restore the original red selector, add a map.", "add a map."),
            (ZH, "恢复原来的搜索建议。添加地图。", "添加地图。"),
            (ZH, "添加地图。恢复原来的搜索建议。", "添加地图。"),
        ):
            with self.subTest(undo=undo):
                self.start(*chain[:2], undo, chain[1])
                expected = [(3, sibling)] if sibling else []
                self.assertEqual(self.handoff()[0], expected + [(4, chain[1])])

    def test_unmatched_undo_leaves_the_exact_cancellation_in_charge(self):
        for change, restore in (
            ("Scratch the red selector entirely.", "Restore the original blue selector."),
            ("Cancel the red selector and add a map.", "Restore the original red selector if approved."),
            ("I finished the red selector myself, so take it off.", "Undo that cancellation."),
        ):
            with self.subTest(change=change):
                self.start(EN[0], change, restore, EN[1])
                rows = self.db.preview(*self.key).rows
                self.assertEqual(rows[0]["cancelled_by"], 4)
                self.assertNotIn("restored_by", rows[0])
                self.assertTrue(all(r["state"] == "active" for r in rows[1:]))
        change = "Cancel the red selector and add a map."
        self.start(EN[0], change, change, "Undo that cancellation.", EN[1])
        rows = self.db.preview(*self.key).rows
        self.assertEqual(rows[0]["cancelled_by"], 5)
        self.assertNotIn("restored_by", rows[0])

    def test_completed_work_cannot_be_reopened_through_a_late_repeat(self):
        done = "I finished the red selector myself, so take it off."
        self.start(*EN, done, EN[1], "Undo that cancellation.")
        rows = self.db.preview(*self.key).rows
        self.assertEqual(rows[0]["closed_by_user"], 4)
        self.assertNotIn("cancelled_by", rows[0])
        self.assertEqual(rows[2]["state"], "retired")
        self.assertEqual([n for n, _ in self.handoff()[0]], [4, 5, 6])

    def test_ambiguous_or_qualified_commands_do_not_retire_evidence(self):
        for chain, later in (
            (EN, ("Cancel the blue selector.",)),
            (EN, ("Cancel the red selector?",)),
            (EN, ("Don't cancel the red selector.",)),
            (EN, ("Cancel the red selector if it is slow.",)),
            (EN, ("Cancel the red selector for now.",)),
            (EN, ("Cancel the selector and add a map.",)),
            (EN, ("Cancel the red selector. Keep it on mobile.",)),
            (EN, ("Cancel the red selector and add the same one.",)),
            (EN, ("Build a red selector.", EN[1])),
            (EN, ("Add a red selector to the sidebar.", EN[1])),
            (EN, ("Build a red selector. Never publish.", "Cancel the red selector and add a map.")),
            (ZH, ("取消搜索。",)),
            (ZH, ("不要取消搜索建议。",)),
            (ZH, ("请暂时取消搜索建议。",)),
            (ZH, ("如果超时就取消搜索建议。",)),
            (ZH, ("他说“取消搜索建议”。",)),
            (ZH, ("取消搜索建议，只在手机保留。",)),
            (ZH, ("取消搜索建议，改为只在桌面显示。",)),
            (ZH, ("设计搜索建议。", ZH[1])),
            (ZH, ("开发搜索建议。禁止上传。", "取消搜索建议，添加地图。")),
        ):
            with self.subTest(later=later):
                self.start(*chain, *later)
                rows = self.db.preview(*self.key).rows
                self.assertEqual([r["seq"] for r in rows if r["state"] == "retired"], [2])
                self.assertEqual(rows[0]["restored_by"], 3)
                self.assertEqual(rows[2]["restores"], [1])
