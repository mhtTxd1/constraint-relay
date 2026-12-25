"""Synthetic course changes through the normal extraction and reconciliation passes."""
import unittest

from constraint_relay.continuity import reconcile
from constraint_relay.engine import clauses, package_scope, scope_contains


def replay(*messages):
    sources, rows = [], []
    for seq, text in enumerate(messages, 1):
        sources.append(dict(seq=seq, id=seq, body=text, turn_id=str(seq)))
        for start, stop, body, kind, slot, value, ephemeral in clauses(text):
            rows.append(dict(seq=seq, source_id=seq, start=start, stop=stop, body=body,
                             kind=kind, slot=slot, value=value, turn_only=ephemeral))
    return reconcile(sources, rows, False, None, package_scope, scope_contains)


class ClearCancellations(unittest.TestCase):
    def assert_preserved(self, *messages):
        rows = replay(*messages)
        self.assertTrue(rows)
        self.assertEqual([r["body"] for r in rows if r["state"] == "retired"], [])

    def test_complete_output_replacement_keeps_the_new_request_and_its_neighbors(self):
        for first, replacement in (
            ("Write a two-page overview for the conference, starting with how to get there.",
             "The overview is off the list entirely. Draft an invitation in its place."),
            ("Create a brochure for the museum.",
             "That brochure is off our plan for good. Write a welcome letter instead."),
            ("Draft a simple itinerary for the workshop.",
             "Scratch the itinerary idea entirely. Create a poster instead."),
            ("Make the monthly digest a compact chart sorted by department.",
             "Scratch the chart idea entirely. Give me one paragraph per group in the digest."),
            ("Make the catalog an index grouped by author.",
             "Drop the index idea completely. Create a timeline for the catalog."),
        ):
            with self.subTest(replacement=replacement):
                rows = replay(first, "Never send anything to customers.", "Write a glossary.",
                              replacement, "Undo that cancellation.")
                self.assertEqual([(r["seq"], r.get("cancelled_by")) for r in rows
                                  if r["state"] == "retired"], [(1, 4)])
                self.assertTrue(all(r["state"] == "active" for r in rows if r["seq"] != 1))
                self.assertEqual("".join(r["body"] for r in rows if r["seq"] == 4), replacement)

    def test_parallel_status_needs_independent_evidence(self):
        goal = "Write an introduction for the workbook."
        change = ("The introduction is off the list completely. Draft a prologue in its place. "
                  "We still need the vocabulary section.")
        self.assert_preserved(goal, change)
        rows = replay(goal, "Write a vocabulary section.", change)
        self.assertEqual([r["seq"] for r in rows if r["state"] == "retired"], [1])
        self.assertTrue(all(r["state"] == "active" for r in rows if r["seq"] != 1))

    def test_explicit_output_change_does_not_consume_a_problem_guard_or_mention(self):
        edit = "The overview is off the plan altogether. Write an invitation instead."
        for first in (
            "Fix a broken overview for the conference.",
            "Write an overview for the conference. The schedule still crashes.",
            "Write an overview for the conference, starting with the missing schedule.",
            "Write an overview for the conference and draft a map.",
            "Write an overview for the conference, wait for permission to circulate it.",
            "Write a paragraph for the overview.",
            "Write an overview for the conference, starting with how to fix the login bug.",
            "Write a read-only overview.", "Write an overview for the conference. Never publish.",
            "Draft a caption saying “Write an overview for the conference.”",
        ):
            with self.subTest(first=first):
                self.assert_preserved(first, edit)
        goal = "Write an overview for the conference."
        for later in (
            "The overview is off the plan altogether.",
            "The overview is off the plan altogether. Write a preface if the venue approves.",
            "The overview is off the plan altogether. Write a new overview instead.",
            "The overview is off the plan entirely. Write a new one instead.",
            "The overview is off the list completely. Draft a shorter version instead.",
            "The overview is off the plan altogether. Draft an excerpt from its second section instead.",
            "The overview is off the plan altogether. Write an invitation, but keep the old draft.",
            "The overview is off the plan altogether. Write an invitation instead. Keep it for mobile.",
            "The organizer said " + edit, "Translate: " + edit, "“" + edit + "”",
            "`" + edit + "`", "The overview is off the list entirely. Write a label saying “Cancel booking” instead.",
        ):
            with self.subTest(later=later):
                self.assert_preserved(goal, later)
        self.assert_preserved(goal, "Draft an overview for the workshop.", edit)
        self.assert_preserved(goal, "Write an overview for the booklet. Keep everything local.", edit)
        self.assert_preserved(goal, "Pause the overview for the conference.", edit)

    def test_format_change_needs_the_same_named_output_and_no_other_obligation(self):
        first = "Make the annual digest a chart grouped by region."
        edit = "Scratch the chart idea entirely. Give me a list in the digest."
        for other in ("Give me a list in the directory.", "Give me a list in the digest editor.",
                      "Give me a list in the digest only for the preview.", "Give me a chart for the digest."):
            self.assert_preserved(first, "Scratch the chart idea entirely. " + other)
        for source in ("Make the annual digest a chart grouped by region. Fix the totals.",
                       "Make the annual digest a chart and add an index.",
                       "Make the annual digest a chart grouped by region, with no customer identifiers.",
                       "Make the annual digest a chart grouped by error code.",
                       "Explain the chart idea in the annual digest."):
            self.assert_preserved(source, edit)
        self.assert_preserved(first, "Make the second digest a chart grouped by client.", edit)
        self.assert_preserved(first, "A reviewer suggested: " + edit)
        self.assert_preserved(first, "“" + edit + "”")

    def test_named_withdrawals_keep_other_goals_and_guards(self):
        for request, edit in (
            ("While you're there, add a small fuel gauge in the corner.",
             "Scratch the fuel gauge entirely. The resizing fix is still important."),
            ("Build a route picker.", "Change of plan. Drop the route picker and put a map there instead."),
            ("Give the reader a two-column summary card.",
             "Change of plans for that card. Drop the two-column summary and add a map."),
            ("Add a speed indicator next to the compass.",
             "I’ve gone off the speed indicator. Cancel that whole widget."),
            ("Please build a route picker.", "I changed my mind about the route picker. Scrap it."),
            ("Design a station badge.", "Let’s drop the station badge altogether."),
            ("Add a status panel.", "Change of plan. Let's drop the status panel."),
            ("另外给相册做个按月份筛选的按钮。", "月份筛选按钮整个取消，缩放问题继续修。"),
            ("给阅读页添加字号选择器。", "我改主意了，把字号选择器整项撤掉。"),
            ("开发日程提醒。", "计划有变，取消日程提醒，改成每日摘要。"),
            ("请写活动介绍。", "我改主意了。撤掉活动介绍这个需求。"),
            ("帮我把图表的配色模式设为暗色。", "配色模式那条改一下，暗色模式取消，换成浅色模式。"),
            ("请把配色模式设为深蓝。", "配色模式那条改一下，取消深蓝，换成浅紫。"),
            ("写个脚本，把日志按月导出为 PDF。", "前面那个按月的 PDF 导出整个换掉。改成运行 `summarize --daily`。"),
        ):
            with self.subTest(edit=edit):
                rows = replay("Build a map.", request, "Never send data to the server.", edit)
                self.assertEqual([(r["seq"], r.get("cancelled_by")) for r in rows
                                  if r["state"] == "retired"], [(2, 4)])
                self.assertEqual("".join(r["body"] for r in rows if r["seq"] == 4), edit)
                self.assertTrue(all(r["state"] == "active" for r in rows if r["seq"] != 2))

    def test_quote_report_question_condition_and_partial_scope(self):
        for edit in (
            'Scratch the "route picker" entirely.', "Drop the ‘route picker’ completely.",
            "Change of plan. Drop the `route picker`.", "“Scratch the route picker entirely.”",
            "The reviewer wrote: Scratch the route picker entirely.", "Scratch the route picker entirely?",
            "Don't scratch the route picker entirely.", "Change of plan. Drop the route picker if it fails.",
            "Scratch the route picker entirely, except in landscape.",
            "Change of plan for mobile. Drop the route picker.", "Scratch the route picker for now.",
            "Scratch the route picker entirely. Keep it on tablets.",
            "Scratch the route picker entirely. Keep its settings.",
            "Scratch the route picker entirely. The old one remains on desktop.",
            "Scratch the route picker entirely. The feature is still required.",
            "Scratch the route picker entirely. The route picker is still required on tablets.",
            "I’ve gone off the route picker.", "Change of plan. Drop it.",
            "I’ve gone off the route picker. Cancel that whole project.",
            "Change of plan. Drop the picker icon and add a route picker.",
        ):
            with self.subTest(edit=edit):
                self.assert_preserved("Build a route picker.", edit)
        for edit in (
            "把「月份筛选按钮」整个取消。", "“月份筛选按钮整个取消”。", "同事说明月份筛选按钮整个取消。",
            "如果还有问题，把月份筛选按钮整个取消。", "月份筛选按钮整个取消，只在桌面端保留。",
            "月份筛选按钮整个取消，等我确认再改。", "月份筛选按钮整个取消，月份筛选按钮继续做。",
            "月份筛选按钮整个取消，之前的只是个建议。", "取消月份筛选按钮吗？",
            "计划有变，取消月份筛选按钮，改成新布局是否更好？", "他说计划有变，取消月份筛选按钮。",
        ):
            with self.subTest(edit=edit):
                self.assert_preserved("给相册做个月份筛选按钮。", edit)

    def test_never_retire_a_guard_or_an_unrelated_part_of_a_request(self):
        for request, edit in (
            ("Never remove the route picker.", "Scratch the route picker entirely."),
            ("Add an access policy.", "Change of plan. Drop the access policy."),
            ("Build an approval widget.", "Scratch the approval widget entirely."),
            ("Create a private ledger.", "Scratch the private ledger entirely."),
            ("While logged in, add a route picker.", "Scratch the route picker entirely."),
            ("Add a route picker, ask before editing assets.", "Scratch the route picker entirely."),
            ("Build a route picker and a compass.", "Change of plan. Drop the route picker."),
            ("Create a route picker. Keep the tabs.", "Scratch the route picker entirely."),
            ('Add a label reading "route picker".', "Scratch the route picker entirely."),
            ("Add a legend to the route picker.", "Scratch the route picker entirely."),
            ("Add a tooltip describing the route picker.", "Scratch the route picker entirely."),
            ("Add a non-admin export.", "Scratch the admin export entirely."),
            ("Add a route picker in the menu plus a map.", "Scratch the route picker entirely."),
            ("Build the route picker icon.", "Scratch the route picker entirely."),
            ("Add a small route picker.", "Scratch the large route picker entirely."),
            ("Add a separate dashboard.", "Change of plan. Drop the dash."),
            ("Add a widget.", "Scratch that widget entirely."),
            ("Build a feature.", "Scratch the feature entirely."),
            ("请始终保留成员清单。", "成员清单整个换掉。改成空白页。"),
            ("给权限页加个审批开关。", "审批开关整个取消。"),
            ("给月份筛选按钮添加提示。", "月份筛选按钮整个取消。"),
            ("给工具加个按钮显示会员清单。", "会员清单整个取消。"),
            ("给管理员发会员清单。", "计划有变，取消会员清单。"),
            ("开发月份筛选按钮，修复顶部导航。", "月份筛选按钮整个取消。"),
            ("帮我把网页的配色模式设为暗色。", "背景模式那条改一下，暗色模式取消，换成渐变模式。"),
            ("帮我把配色模式设为暗色。", "配色模式那条改一下，灰色模式取消，换成暗色模式。"),
            ("把配色模式改成深蓝。", "配色模式那条改一下，取消深蓝，换成浅紫。"),
            ("把日志按月导出为 PDF。", "按月的 HTML 导出整个换掉。改成按天导出。"),
        ):
            with self.subTest(request=request, edit=edit):
                self.assert_preserved(request, edit)

    def test_mixed_or_paused_sibling_still_makes_the_name_ambiguous(self):
        for sibling in ("Add a route picker to the sidebar.",
                        "Add a route picker to the sidebar. Keep keyboard navigation."):
            with self.subTest(sibling=sibling):
                self.assert_preserved("Add a route picker to the map.", sibling,
                                      "Change of plan. Drop the route picker.")
        self.assert_preserved("Build a route picker.", "Pause the route picker.",
                              "Add a route picker to the map.", "Scratch the route picker entirely.")
        self.assert_preserved("另外给页头加个预览开关。", "给页尾加个预览开关。", "预览开关整个取消。")

    def test_descriptions_of_a_single_requested_object_still_resolve(self):
        for request, change in (
            ("Add a volume knob to the mixer.",
             "Ditch the knob altogether and put a mute button there instead."),
            ("Add a toolbar action to rotate the current photo.", "Cancel the rotate action completely."),
            ("在工具栏再加一项，翻转选中的照片。", "翻转的工具栏项也彻底取消。"),
            ("顺便写条命令，把未使用的图片直接删掉。", "删图片那条命令彻底取消，脚本就负责统计。"),
        ):
            with self.subTest(change=change):
                rows = replay("Build an overview.", request, "Never delete files.", change)
                self.assertEqual([r["seq"] for r in rows if r["state"] == "retired"], [2])
                self.assertEqual(rows[1].get("cancelled_by"), 4)

    def test_named_reinstatement_of_an_excluded_deliverable_keeps_the_other_goal(self):
        for other, task, change, undo in (
            ("Add a totals row to the receipt.",
             "Also implement a breakdown view that groups the charges and lists each tax.",
             "Cancel the breakdown view altogether. Deliver only the totals row.",
             "Reverse that cancellation. Restore the original breakdown view alongside the totals."),
            ("发票检查器加一行合计。", "明细表也做一下，按部门分类，每项都列出负责人和金额。",
             "明细表整个砍掉，只交付那行合计就行。", "之前说只交合计那条作废了。明细表按最开始的要求恢复。"),
        ):
            with self.subTest(change=change):
                messages = (other, task, "Never transmit invoices.", change)
                rows = replay(*messages)
                self.assertEqual([r["seq"] for r in rows if r["state"] == "retired"], [2])
                bare = replay(*messages, "Undo that cancellation.")
                self.assertTrue(all(r["state"] == "active" for r in bare if r["seq"] == 4))
                final = replay(*messages, undo)
                self.assertEqual(final[1].get("restored_by"), 5)
                self.assertTrue(all(r["state"] == "active" for r in final if r["seq"] != 4))
                self.assertTrue(all(r.get("reversed_by") == 5 for r in final if r["seq"] == 4))

    def test_descriptive_names_and_scope_reductions_cannot_bypass_vetoes(self):
        for request, edit in (
            ("Add a caption to the volume knob.", "Ditch the knob altogether."),
            ("Add a toolbar action to rotate the photo and reset the zoom.",
             "Cancel the rotate action completely."),
            ("Add a toolbar action to rotate the photo.", "Cancel the rotate action completely if needed."),
            ("Add a tooltip for the rotate action.", "Cancel the rotate action completely."),
            ("Add a label explaining the action to rotate a photo.", "Cancel the rotate action completely."),
            ("Discuss a menu action to rotate a photo.", "Cancel the rotate action completely."),
            ("Add a badge to the members view.", "Cancel the members badge completely."),
            ("Build a clock that shows the timezone and adds a timer.", "Cancel the clock completely."),
            ("Add a totals row.", "Cancel the totals row altogether. Deliver only the totals row."),
            ("Add a totals row.", "Cancel the totals row altogether. Deliver only after approval."),
            ("Add a totals row.", "Cancel the totals row altogether. Deliver only on mobile."),
            ("开发月报。", "月报整个砍掉，只交付月报就行。"),
            ("开发月报。", "月报整个砍掉，只交付已批准的内容。"),
            ("开发月报。", "月报整个砍掉，只在移动端交付。"),
            ("工具栏再加一项，翻转照片并上传。", "翻转的工具栏项也彻底取消。"),
            ("给工具栏加一项，翻转图片，再做个分享按钮。", "翻转的工具栏项也彻底取消。"),
            ("给列表加个统计按钮。", "列表统计整个取消。"),
            ("快捷操作也做一下，开发统计面板。", "快捷操作整个砍掉。"),
            ("改一下图片大小。", "改图片那条命令彻底取消，脚本就负责统计。"),
            ("写个命令，把过期的图片删掉。", "删图片那条命令彻底取消，等我同意再执行。"),
        ):
            with self.subTest(edit=edit):
                self.assert_preserved(request, edit)
        self.assert_preserved("Add a volume knob to the mixer.", "Add a balance knob to the mixer.",
                              "Ditch the knob altogether and put a button there instead.")
        self.assert_preserved("Add a toolbar action to rotate a photo.",
                              "Add a menu action to rotate the canvas. Keep all shortcuts.",
                              "Cancel the rotate action completely.")
        for other in ("Add a warning to the landing page.", "Add a card that says `landing page`.",
                      "Require a landing page.", "The landing page was slow."):
            with self.subTest(other=other):
                self.assert_preserved(other, "Build a breakdown view.",
                                      "Cancel the breakdown view altogether. Deliver only the landing page.")
        self.assert_preserved("Add a totals row.", "Build a breakdown view.",
                              "Cancel the breakdown view altogether. Deliver only the totals row. Keep data local.",
                              "Restore the original breakdown view.")
        self.assert_preserved("Add a menu action to rotate every photo before saving.",
                              "Cancel the rotate action completely.")

    def test_older_names_can_veto_but_cannot_be_withdrawn_by_a_distant_edit(self):
        gap = ["Continue."] * 140
        edit = "Scratch the reading list entirely."
        self.assert_preserved("Build a reading list.", *gap, edit)
        self.assert_preserved("Build a reading list.", *gap, "Add a reading list to the menu.", edit)
        rows = replay("Build a catalog.", *gap, "Add a reading list to the menu.", edit)
        self.assertEqual([r["seq"] for r in rows if r.get("cancelled_by")], [len(gap) + 2])

    def test_undo_does_not_erase_an_independent_follow_up(self):
        rows = replay("Build a route picker.", "Scratch the route picker entirely.", "Undo that cancellation.")
        self.assertEqual(rows[0].get("restored_by"), 3)
        self.assertEqual(rows[1].get("reversed_by"), 3)
        rows = replay("Build a route picker.", "Scratch the route picker entirely. Keep the map local.",
                      "Undo that cancellation.")
        self.assertEqual(rows[0].get("cancelled_by"), 2)
        self.assertTrue(all(r["state"] == "active" for r in rows if r["seq"] == 2))
