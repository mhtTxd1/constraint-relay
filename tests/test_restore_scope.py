"""Reversal controls may only supersede the part they actually identify."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.continuity import reconcile
from constraint_relay.engine import Ledger, clauses, package_scope, scope_contains
from constraint_relay.hooks import handle
from constraint_relay.redirects import _keep_followups, _retire_undo


RED = "Build a red selector."
CANCEL = "Cancel the red selector."
RESTORE = "Restore the original red selector."
UNDO = "Undo that cancellation."
EDIT = "Cancel the red selector and add a map."
BLUE = "Add a blue selector."
ZH = ("开发搜索建议。", "取消搜索建议。", "恢复原来的搜索建议。")


def replay(*messages):
    sources, rows = [], []
    for seq, text in enumerate(messages, 1):
        sources.append(dict(seq=seq, id=seq, body=text, turn_id=str(seq)))
        for start, stop, body, kind, slot, value, temporary in clauses(text):
            rows.append(dict(seq=seq, source_id=seq, start=start, stop=stop, body=body,
                             kind=kind, slot=slot, value=value, turn_only=temporary))
    return reconcile(sources, rows, False, None, package_scope, scope_contains)


class RestoreScope(unittest.TestCase):
    def active(self, *messages):
        rows = replay(*messages)
        result = []
        last = (0, 0)
        for row in rows:
            n, start, stop = row["seq"], row["start"], row["stop"]
            self.assertEqual(row["body"], messages[n - 1][start:stop])
            if row["state"] == "active":
                self.assertLessEqual(last, (n, start))
                last = (n, stop)
                result.append((n, row["body"].strip()))
        return result

    def test_reversing_one_control_never_retires_the_following_sentences(self):
        for chain, edit, kept in (
            ((RED, CANCEL, RESTORE), CANCEL + " Stay offline.", ["Stay offline."]),
            ((RED, CANCEL, RESTORE), CANCEL + " Do not export.", ["Do not export."]),
            ((RED, CANCEL, RESTORE), EDIT + " Never publish.", ["add a map.", "Never publish."]),
            ((RED, CANCEL, RESTORE), EDIT + " No network.", ["add a map.", "No network."]),
            ((RED, CANCEL, RESTORE), EDIT + " Write a glossary.", ["add a map.", "Write a glossary."]),
            ((RED, CANCEL, RESTORE), EDIT + " Stay offline.", ["add a map.", "Stay offline."]),
            ((RED, CANCEL, RESTORE), EDIT + " Cancel the glossary.", ["add a map.", "Cancel the glossary."]),
            ((RED, CANCEL, RESTORE), CANCEL + " Update the legend.", ["Update the legend."]),
            (ZH, "取消搜索建议，添加地图。请勿联网。", ["添加地图。", "请勿联网。"]),
            (ZH, "取消搜索建议。编写词汇表。", ["编写词汇表。"]),
        ):
            goal, cancel, restore = chain
            for prefix in [(goal,), chain]:
                with self.subTest(edit=edit, prefix=prefix):
                    n = len(prefix) + 1
                    siblings = [(n, s) for s in kept]
                    self.assertEqual(self.active(*prefix, edit, restore),
                                     [(1, goal), *siblings, (n + 1, restore)])
                    self.assertEqual(self.active(*prefix, edit, restore, cancel),
                                     [*siblings, (n + 2, cancel)])

    def test_inline_work_is_an_exact_quote_even_with_multiple_tasks_or_modifiers(self):
        for suffix in ("add a map and write a glossary.", "add a map with a legend.",
                       "make a logo.", "add a map, please.", "add a blue selector.", "update the legend.",
                       "write a glossary and stay offline."):
            for join in (" and ", ", "):
                with self.subTest(suffix=suffix, join=join):
                    edit = CANCEL[:-1] + join + suffix
                    undo = RESTORE[:-1] + join + suffix
                    self.assertEqual(self.active(RED, CANCEL, RESTORE, edit, RESTORE, CANCEL),
                                     [(4, suffix), (6, CANCEL)])
                    self.assertEqual(self.active(RED, CANCEL, undo, CANCEL), [(3, suffix), (4, CANCEL)])
        for suffix in ("添加地图，编写词汇表。", "增加地图。", "新增地图。", "编写词汇表。"):
            goal, cancel, restore = ZH
            self.assertEqual(self.active(goal, cancel[:-1] + "，" + suffix, restore, cancel),
                             [(2, suffix), (4, cancel)])

    def test_bare_undo_keeps_same_siblings_on_every_cycle(self):
        for chain, edit, undo, kept in (
            ((RED, CANCEL, RESTORE), EDIT, UNDO, "add a map."),
            ((RED, CANCEL, RESTORE), CANCEL + " Add a map.", UNDO, "Add a map."),
            (ZH, "取消搜索建议，添加地图。", "撤回刚才的取消。", "添加地图。"),
        ):
            goal, cancel, _ = chain
            with self.subTest(edit=edit):
                turns = [goal, edit, undo]
                for _ in range(3):
                    self.assertEqual(self.active(*turns), [(1, goal), (2, kept), (len(turns), undo)])
                    turns.extend((cancel, undo))
                self.assertEqual(self.active(goal, edit, "Continue.", undo),
                                 [(2, edit), (4, undo)] if ". " not in edit else
                                 [(2, cancel), (2, kept), (4, undo)])

    def test_restore_controls_do_not_swallow_adjacent_tasks(self):
        for text, kept in (
            ("Add a map. " + RESTORE + " Write a glossary.", ["Add a map.", "Write a glossary."]),
            (UNDO + " Restore the original red selector, add a map.", ["add a map."]),
            ("Add a map. Restore the original red selector, write a glossary.", ["Add a map.", "write a glossary."]),
            (RESTORE + " Stay offline.", ["Stay offline."]),
            (RESTORE + " Never publish.", ["Never publish."]),
            (RESTORE + " No network.", ["No network."]),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.active(RED, CANCEL, text, CANCEL),
                                 [(3, t) for t in kept] + [(4, CANCEL)])

    def test_negated_reported_uncertain_or_unrelated_restores_never_reopen(self):
        for chain, messages in (
            (ZH, ("请勿恢复原来的搜索建议。", "不需要恢复原来的搜索建议。", "无需恢复原来的搜索建议。",
                  "我没要求恢复原来的搜索建议。", "文档里写着恢复原来的搜索建议。", "能否恢复原来的搜索建议。",
                  "恢复原来的搜索建议，只限手机。", "恢复原来的搜索建议，先不要做。", "恢复原来的搜索。")),
            ((RED, CANCEL, RESTORE), ("Undo the blue selector change.",
                                     "Restore the original blue selector; add a map.",
                                     "Restore the original blue selector — I changed my mind.",
                                     "Restore the original blue selector; write a report about the red selector.",
                                     "Restore the original selector in the blue panel.",
                                     "Restore the original red selector in the sidebar only.",
                                     "Restore the original red selector for now.",
                                     "Restore the original red selector. Only for mobile.",
                                     "Restore the original red selector. In the sidebar only.",
                                     "Restore the original selector.", "Restore the original red selector, if ready.",
                                     "Undo that cancellation. Restore the original blue selector.",
                                     "Restore the original red selector and add the same one.")),
        ):
            goal, cancel, _ = chain
            for message in messages:
                for prefix in [(goal,), chain]:
                    with self.subTest(message=message, prefix=prefix):
                        rows = replay(*prefix, cancel, message)
                        self.assertEqual(rows[0].get("cancelled_by"), len(prefix) + 1)
                        self.assertTrue(all(r["state"] == "active" and not r.get("restores")
                                            for r in rows if r["seq"] > len(prefix)))

    def test_exact_names_disambiguate_both_colors_and_short_titles(self):
        for red, blue in (
            ((RED, CANCEL, RESTORE), (BLUE, "Cancel the blue selector.", "Restore the original blue selector.")),
            (("开发红色选择器。", "取消红色选择器。", "恢复原来的红色选择器。"),
             ("开发蓝色选择器。", "取消蓝色选择器。", "恢复原来的蓝色选择器。")),
        ):
            a, ca, ra = red
            b, cb, rb = blue
            self.assertEqual(self.active(a, ca, b, ra), [(1, a), (3, b), (4, ra)])
            for x, y in ((ra, rb), (rb, ra)):
                self.assertEqual(self.active(a, b, ca, cb, x, y, ca, ra),
                                 [(1, a), (2, b), (5 if x == rb else 6, rb), (8, ra)])
        self.assertEqual(self.active(RED, BLUE, EDIT, RESTORE),
                         [(1, RED), (2, BLUE), (3, "add a map."), (4, RESTORE)])
        self.assertEqual(self.active("Add a map.", "Cancel the map.", "Restore the original map."),
                         [(1, "Add a map."), (3, "Restore the original map.")])

    def test_namesakes_veto_without_cancelling_either_request(self):
        for edit in ("Cancel the red selector and add a chart.", "Cancel the red selector. Add a chart."):
            for before in (True, False):
                turns = [RED, edit, RESTORE]
                turns.insert(1 if before else 3, "Design a chart.")
                with self.subTest(edit=edit, before=before):
                    rows = self.active(*turns, "Cancel the chart.")
                    self.assertIn((2 if before else 4, "Design a chart."), rows)
                    self.assertIn("add a chart.", [t.lower() for _, t in rows])
                    self.assertIn((5, "Cancel the chart."), rows)
        for sibling in ("Design a red selector.", "Add a red selector to the sidebar.",
                        "Add a red selector. Stay offline.", "Pause the red selector. Add a red selector."):
            with self.subTest(sibling=sibling):
                rows = replay(RED, CANCEL, sibling, RESTORE)
                self.assertEqual(rows[0].get("cancelled_by"), 2)
                self.assertNotIn("restores", rows[-1])

    def test_delayed_first_undo_does_not_change_prior_scope_at_window_boundary(self):
        for gap in (126, 127, 128, 180):
            for filler in (["Continue."] * gap, [f"Write glossary{i}." for i in range(gap)]):
                with self.subTest(gap=gap, filler=filler[0]):
                    turns = [RED, EDIT, *filler, RESTORE, CANCEL, RESTORE]
                    self.assertEqual([(n, t) for n, t in self.active(*turns) if not t.startswith("Write")],
                                     [(1, RED), (2, "add a map."), (len(turns), RESTORE)])

    def test_unresolved_references_do_not_fall_back_to_overlap(self):
        for edit in ("Cancel the red selector and add the same one.",
                     "Cancel the red selector and add it back.", "Cancel the selector and add a map."):
            with self.subTest(edit=edit):
                self.assertEqual(self.active(RED, edit, RESTORE), [(1, RED), (2, edit), (3, RESTORE)])
        rows = replay(RED, BLUE, CANCEL, "Cancel the blue selector.", UNDO + " " + RESTORE)
        self.assertEqual([r.get("cancelled_by") for r in rows[:2]], [3, 4])
        self.assertFalse(any(r.get("restores") for r in rows))
        rows = replay(RED, EDIT + " Cancel the glossary.", UNDO)
        self.assertEqual(rows[0].get("cancelled_by"), 2)
        self.assertTrue(all(r["state"] == "active" for r in rows[1:]))

    def test_external_retirement_uses_the_same_scope_and_is_idempotent(self):
        for text, siblings in (
            ("Add a map. Restore the original red selector, write a glossary.", ["Add a map.", "write a glossary."]),
            (UNDO + " Restore the original red selector, add a map.", ["add a map."]),
            (RESTORE + " Stay offline.", ["Stay offline."]),
        ):
            with self.subTest(text=text):
                rows = replay(RED, CANCEL, text)
                groups = defaultdict(list)
                counts = Counter(r["seq"] for r in rows)
                for row in rows:
                    groups[row["seq"]].append(row)
                self.assertEqual(groups[1][0].get("restored_by"), 3)
                # The caller retires targets before the marker. A live
                # restored target still owns the marker on the first call.
                _retire_undo(groups[3], 4, groups)
                self.assertTrue(all(r["state"] == "active" for r in groups[3]))
                groups[1][0].update(state="retired", replaced_by=4, closed_by_user=4)
                for _ in range(2):
                    _retire_undo(groups[3], 4, groups)
                    _keep_followups(rows, groups, {3}, counts)
                    self.assertEqual(counts[3], len(groups[3]))
                    self.assertEqual(rows, [r for group in groups.values() for r in group])
                    self.assertFalse(any("_followup" in r for r in rows))
                    self.assertEqual([r["body"].strip() for r in rows if r["state"] == "active"], siblings)

    def test_ambiguous_inline_or_mixed_names_never_select_a_winner(self):
        for other in ("Build a red selector with a border.", "Add a red selector and write a glossary.",
                      "Build a red selector for the sidebar.", "Design a red selector. Stay offline."):
            with self.subTest(other=other):
                rows = replay(RED, CANCEL, other, RESTORE)
                self.assertEqual(rows[0].get("cancelled_by"), 2)
                self.assertEqual(self.active(RED, CANCEL, RESTORE, other, CANCEL)[:2],
                                 [(1, RED), (3, RESTORE)])
        goal, cancel, _ = ZH
        self.assertEqual(replay(goal, cancel, "撤回刚才的取消。请勿恢复原来的搜索建议。")[0].get("cancelled_by"), 2)

    def test_real_handoffs_retain_independent_quotes_and_old_receipts(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp)
            home = project / "ledger"
            db = Ledger(home)
            try:
                key = project, "codex", "synthetic"
                change = EDIT + " Stay offline."
                for text in (RED, CANCEL, RESTORE, change):
                    db.record(*key, text)
                db.restore_for_turn(*key, 3600, "compact")
                old = db.db.execute("SELECT id, coverage FROM deliveries ORDER BY id DESC LIMIT 1").fetchone()
                db.record(*key, RESTORE)
                db.record(*key, CANCEL)
                for source in ("compact", "resume"):
                    payload = dict(cwd=str(project), session_id=key[2], source=source)
                    response = handle("codex", "SessionStart", payload, home, 900)
                    text = response["hookSpecificOutput"]["additionalContext"]
                    records = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
                    self.assertEqual([(r["turn"], r["quote"].strip()) for r in records],
                                     [(4, "add a map."), (4, "Stay offline."), (6, CANCEL)])
                    last = db.db.execute("SELECT coverage FROM deliveries ORDER BY id DESC LIMIT 1").fetchone()
                    self.assertEqual(json.loads(last[0])["spans"], [
                        [4, change.index("add a map."), len(EDIT)],
                        [4, change.index("Stay offline."), len(change)], [6, 0, len(CANCEL)]])
                self.assertEqual(db.db.execute("SELECT coverage FROM deliveries WHERE id=?", (old["id"],))
                                 .fetchone()[0], old["coverage"])
            finally:
                db.close()
