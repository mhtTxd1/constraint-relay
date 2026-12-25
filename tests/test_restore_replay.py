"""Named reversals across other work, with genuine source offsets and handoffs."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.continuity import reconcile
from constraint_relay.engine import Ledger, clauses, package_scope, scope_contains


PRINT = ("Add a button that prints the open invoice and highlights its number.",
         "Drop the print button from the backlog.",
         "I take back the cancellation of the print button. "
         "Restore that exact button with the details I specified previously.")
PANEL = ("做个浮窗，显示当前页的缩略图，标出所有章节。", "显示浮窗这个需求删掉。",
         "我撤回取消浮窗那句话。显示浮窗按之前那套操作细节原样恢复。")
ORDER = ("Order rows by region, then by date.",
         "Replace the row order with a plain score comparison.",
         "Undo the score change. Restore the original two-stage row order in its original order.")
NAMES = ("重名时，先比注册日期，再比序号。", "重名时那套排序方法不要了，直接用编号。",
         "收回用编号的改动，重名时还是恢复原来那两步排序，顺序按原来的。")
TOTALS = ("Add a totals row to the invoice.",
          "Also implement a breakdown panel that groups costs by client and lists every item.",
          "Cancel the breakdown panel altogether. Deliver only the totals row.",
          "Let's reverse that cancellation. Reinstate the original breakdown panel "
          "exactly as I first described it, alongside the totals.")
SUBTOTAL = ("订单面板加一行小计。", "分类表也做一下，按城市分组，每组列出名称和件数。",
            "分类表整个砍掉，只交付那行小计就行。", "之前说只交小计那条作废了。小计留着，分类表按我最初说的完整要求恢复。")


def replay(*messages):
    sources, rows = [], []
    for n, text in enumerate(messages, 1):
        sources.append(dict(seq=n, id=n, body=text, turn_id=str(n)))
        for start, stop, body, kind, slot, value, temporary in clauses(text):
            rows.append(dict(seq=n, source_id=n, start=start, stop=stop, body=body,
                             kind=kind, slot=slot, value=value, turn_only=temporary))
    return reconcile(sources, rows, False, None, package_scope, scope_contains)


class NamedReplay(unittest.TestCase):
    def test_compact_carries_the_original_and_only_reverses_the_named_edit(self):
        for goal, edit, restore in (PRINT, PANEL, ORDER, NAMES):
            with self.subTest(goal=goal), TemporaryDirectory() as folder:
                root = Path(folder)
                ledger = Ledger(root / "state")
                key = root, "codex", "sample"
                sibling = "Build a product gallery."
                cancel = "Cancel the product gallery."
                guard = "Never publish the invoices."

                def quotes():
                    packet = ledger.pack(*key, budget=900, event="compact", include_turn_only=False)
                    self.assertLessEqual(len(packet.text.encode()), 900)
                    result = {}
                    for line in packet.text.splitlines():
                        if line.startswith("{"):
                            row = json.loads(line)
                            turn = row["turn"]
                            result[turn] = result.get(turn, "") + row["quote"]
                    return result

                try:
                    for text in (goal, sibling, guard, edit, cancel):
                        ledger.record(*key, text)
                    before = quotes()
                    self.assertNotIn(1, before)
                    self.assertNotIn(2, before)
                    self.assertEqual((before[3], before[4], before[5]), (guard, edit, cancel))
                    for i in range(140):
                        ledger.record(*key, f"Scratch measurements for batch {i} took {i + 20} ms.")
                    ledger.record(*key, restore)
                    after = quotes()
                    self.assertNotIn(2, after)
                    self.assertNotIn(4, after)
                    self.assertEqual((after[1], after[3], after[5], after[146]), (goal, guard, cancel, restore))
                    self.assertEqual(ledger.recall(*key, turn=4)["sources"][0]["body"], edit)
                finally:
                    ledger.close()

    def test_named_scope_reversal_can_bridge_chatter_but_not_another_cancellation(self):
        gap = [f"My scratch notes cover batch {i}." for i in range(150)]
        for other, old, edit, restore in (TOTALS, SUBTOTAL):
            with self.subTest(edit=edit):
                turns = (other, old, edit, *gap, restore)
                rows = replay(*turns)
                self.assertEqual(rows[0]["state"], "active")
                self.assertEqual(rows[1].get("restored_by"), len(turns))
                self.assertTrue(all(r.get("reversed_by") == len(turns) for r in rows if r["seq"] == 3))
                for row in rows:
                    self.assertEqual(turns[row["seq"] - 1][row["start"]:row["stop"]], row["body"])
                self.assertEqual(replay(other, old, edit, "Undo that cancellation.")[1].get("cancelled_by"), 3)
        rows = replay("Build a gallery.", *TOTALS[:3], "Cancel the gallery.", TOTALS[3])
        self.assertEqual([r.get("cancelled_by") for r in rows[:3]], [5, None, 4])
        for chain, wrong in ((TOTALS, TOTALS[-1].replace("alongside the totals", "alongside the invoice")),
                             (SUBTOTAL, SUBTOTAL[-1].replace("小计留着", "合计留着"))):
            self.assertEqual(replay(*chain[:3], wrong)[1].get("cancelled_by"), 3)

    def test_surviving_scope_is_checked_with_or_without_a_comma(self):
        for join in (" ", ", "):
            for surviving, expected in (("the totals", True), ("the invoice", False), ("the charts", False)):
                text = "Restore the original breakdown panel" + join + "alongside " + surviving + "."
                with self.subTest(prompt=text):
                    rows = replay(*TOTALS[:3], text)
                    self.assertEqual(rows[0]["state"], "active")
                    self.assertEqual(rows[1].get("restored_by") == 4, expected)
                    self.assertEqual(rows[1].get("cancelled_by") == 3, not expected)

    def test_both_ends_and_the_claimed_sequence_must_match_the_replacement(self):
        for chain, bad in (
            (ORDER, ORDER[2].replace("score", "price")),
            (ORDER, ORDER[2].replace("row order", "column order")),
            (ORDER, ORDER[2].replace("two-stage", "regional")),
            (NAMES, NAMES[2].replace("用编号", "用姓名")),
            (NAMES, NAMES[2].replace("重名", "重号")),
            (NAMES, NAMES[2].replace("排序", "筛选")),
            (NAMES, "恢复原来的重名。"),
        ):
            with self.subTest(bad=bad):
                rows = replay(*chain[:2], bad)
                self.assertEqual(rows[0].get("cancelled_by"), 2)
                self.assertNotIn("restores", rows[-1])
        for first, chain in (("Order rows by region.", ORDER), ("重名时按日期排序。", NAMES)):
            self.assertEqual(replay(first, *chain[1:])[0].get("cancelled_by"), 2)
        for first, chain in (("Order rows by region, then by date, then by price.", ORDER),
                             ("重名时，先比注册日期，再比序号，再比地址。", NAMES)):
            self.assertEqual(replay(first, *chain[1:])[0].get("cancelled_by"), 2)

    def test_a_repeated_scope_edit_supersedes_only_the_prior_reversal(self):
        for chain in (TOTALS, SUBTOTAL):
            with self.subTest(edit=chain[2]):
                rows = replay(*chain, chain[2])
                self.assertEqual(rows[0]["state"], "active")
                self.assertEqual(rows[1].get("cancelled_by"), 5)
                self.assertTrue(all(r.get("reversed_by") == 5 for r in rows if r["seq"] == 4))
                rows = replay(*chain, chain[2], chain[3])
                self.assertEqual(rows[1].get("prior_cancellation"), 5)
                self.assertEqual(rows[1].get("restored_by"), 6)
                self.assertEqual({r["seq"] for r in rows if r["state"] == "active"}, {1, 2, 6})

    def test_short_name_is_corroboration_only_and_never_overrides_a_namesake(self):
        for chain, wrong, rivals in (
            (PRINT, ("Restore the original button.", PRINT[2].replace("exact button", "exact banner"),
                     PRINT[2].replace("print button", "email button"), PRINT[2] + " Only on mobile."),
             ("Add a print button to the toolbar.", "Add a button that prints the receipt.",
              "Pause the print button.", "Cancel the print button.", "Do not restore the print button.")),
            (PANEL, ("恢复原来的浮窗。", PANEL[2].replace("取消浮窗", "取消边栏"), "请勿" + PANEL[2]),
             ("开发显示浮窗。", "做个浮窗，显示个人资料。", "暂停显示浮窗。", "取消显示浮窗。")),
        ):
            goal, drop, undo = chain
            for messages in [(s,) for s in wrong] + [(s, undo) for s in rivals]:
                with self.subTest(messages=messages):
                    rows = replay(goal, drop, *messages)
                    self.assertEqual(rows[0].get("cancelled_by"), 2)
                    self.assertFalse(any(r.get("restores") for r in rows))

    def test_delisting_requires_a_whole_unambiguous_unpaused_request(self):
        for goal in ("Build a blue print button.", "Add a label to the print button.",
                     "Add a button that prints the bill and add a chart.",
                     "Add a button that prints the bill. Keep it local.",
                     "Add a button that prints the bill after approval.",
                     "Add a button that prints the bill and uploads the invoice."):
            with self.subTest(goal=goal):
                self.assertEqual(replay(goal, PRINT[1])[0]["state"], "active")
        for other in ("Add a button that prints the draft.", "Write a guide to the print button.",
                      "Add a print button. Stay offline.", "Pause the print button."):
            self.assertEqual(replay(PRINT[0], other, PRINT[1])[0]["state"], "active")
        self.assertEqual(replay("Build a red selector.", "Drop the selector from the plan.")[0]["state"], "active")

    def test_a_later_pause_or_cancellation_supersedes_both_restore_sentences_only(self):
        for chain, pause, cancel, sibling in (
            (PRINT, "Pause the print button.", "Cancel the print button.", "Write a glossary."),
            (PANEL, "暂停显示浮窗。", "取消显示浮窗。", "编写术语表。"),
        ):
            for edit in (pause, cancel, chain[1]):
                with self.subTest(edit=edit):
                    rows = replay(*chain[:2], chain[2] + " " + sibling, edit)
                    self.assertEqual(rows[0].get("paused_by" if edit == pause else "cancelled_by"), 4)
                    self.assertEqual([r["body"].strip() for r in rows if r["seq"] == 3 and r["state"] == "active"],
                                     [sibling])

    def test_repeated_controls_use_the_full_name_and_cannot_reopen_completed_work(self):
        for chain, pause, resume, cancel, done, wrong in (
            (PRINT, "Pause the print button.", "Resume the print button.", "Cancel the print button.",
             "The print button is done.", ("The button is done.", "I wrote the print button.", "Pause the button.")),
            (PANEL, "暂停显示浮窗。", "继续显示浮窗。", "取消显示浮窗。", "显示浮窗已完成。",
             ("浮窗已完成。", "显示浮窗写好了。", "暂停浮窗。")),
        ):
            with self.subTest(goal=chain[0]):
                for other in wrong:
                    rows = replay(*chain, other)
                    self.assertEqual(rows[0]["state"], "active")
                    self.assertNotIn("paused_by", rows[0])
                paused = replay(*chain, pause, done)
                self.assertEqual(paused[0].get("paused_by"), 4)
                self.assertNotIn("closed_by_user", paused[0])
                bare = "Undo that cancellation." if chain == PRINT else "撤回刚才的取消。"
                self.assertEqual(replay(*chain, cancel, bare, pause)[0].get("paused_by"), 6)
                self.assertEqual(replay(*chain, cancel, "Continue.", bare)[0].get("cancelled_by"), 4)
                report = "I completed the print button." if chain == PRINT else "我完成了显示浮窗。"
                self.assertEqual(replay(*chain, report)[0].get("closed_by_user"), 4)
                rows = replay(*chain, pause, pause, resume, cancel, chain[2], done, cancel, chain[2])
                self.assertEqual(rows[0].get("prior_cancellation"), 7)
                self.assertEqual(rows[0].get("restored_by"), 8)
                self.assertEqual(rows[0].get("closed_by_user"), 9)
                self.assertEqual([r.get("reported_done") for r in rows if r["seq"] == 9], [1])
                self.assertFalse(any(r["state"] == "active" and r["seq"] < 9 for r in rows))

    def test_reused_title_never_selects_the_new_task_or_the_older_description(self):
        for chain, other, cancel, done in (
            (PRINT, "Build a print button.", "Cancel the print button.", "The print button is done."),
            (PANEL, "开发显示浮窗。", "取消显示浮窗。", "显示浮窗已完成。"),
        ):
            with self.subTest(other=other):
                rows = replay(*chain[:2], other, cancel, chain[2])
                self.assertFalse(any(r.get("restores") for r in rows))
                rows = replay(*chain, other, cancel)
                self.assertTrue(all(r["state"] == "active" for r in rows if r["seq"] in (1, 3, 4)))
                rows = replay(*chain, done, *chain)
                self.assertEqual(rows[0].get("closed_by_user"), 4)
                self.assertEqual([r["seq"] for r in rows if r.get("restored_by") == 7], [5])

    def test_reversal_is_no_permission_and_honors_withheld_sources(self):
        for messages in (("Publish the site.", "I withdraw permission to publish the site.",
                          "Let's reverse that cancellation. Restore the original site exactly as I specified it."),
                         ("部署应用。", "撤回部署应用的授权。", "应用按我最开始提的完整要求恢复。")):
            rows = replay(*messages)
            self.assertEqual(rows[0]["state"], "retired")
            self.assertFalse(any(r.get("restores") for r in rows))
        for chain in (PRINT, PANEL, ORDER, NAMES):
            rows = replay(*chain, "Never quote turn 1.")
            self.assertTrue(rows[0].get("withheld"))
            self.assertFalse(any(r["state"] == "active" for r in rows if r["seq"] in (1, 3)))
