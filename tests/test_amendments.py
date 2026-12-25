"""Synthetic user turns only. Exercise the same span boundaries as a replay."""
from collections import Counter
from copy import deepcopy
import unittest

from constraint_relay.amendments import link_amendments
from constraint_relay.brief import entry
from constraint_relay.continuity import _classify
from constraint_relay.engine import clauses


def history(*messages):
    sources = {i: {"body": text} for i, text in enumerate(messages, 1)}
    rows = []
    for seq, source in sources.items():
        for start, stop, body, kind, slot, value, ephemeral in clauses(source["body"]):
            row = dict(seq=seq, start=start, stop=stop, body=body, kind=kind, slot=slot,
                       value=value, turn_only=ephemeral, state="active")
            row["category"] = _classify(row)
            rows.append(row)
    return rows, sources, Counter(r["seq"] for r in rows)


class Amendments(unittest.TestCase):
    def resolve(self, *messages):
        rows, sources, counts = history(*messages)
        original = deepcopy((sources, counts))
        link_amendments(rows, sources, counts)
        self.assertEqual((sources, counts), original)
        for r in rows:
            self.assertEqual(r["body"], messages[r["seq"] - 1][r["start"]:r["stop"]])
        return rows

    def unchanged(self, *messages):
        args = history(*messages)
        before = deepcopy(args)
        link_amendments(*args)
        self.assertEqual(args, before)

    def test_exact_old_ratio_preserves_parallel_work_and_constraints(self):
        messages = ("Never publish.", "Progress: 7 out of 12.", "Draw a map.",
                    "Correction: 8 out of 12, not 7 out of 12.")
        expected = history(*messages)[0]
        expected[1].update(state="retired", replaced_by=4, repeated=False)
        expected[3]["category"] = "change"
        self.assertEqual(self.resolve(*messages), expected)

    def test_adjacent_recount_with_matching_total_and_unit(self):
        for report, edit in (
            ("进度：十二次里七次。", "我刚才数错了，应该是十二次里八次。"),
            ("23 项中有 5 项", "我数错了，应该是二十三项里六项"),
            ("I counted 3/17.", "I miscounted, it should be 4 of 17."),
        ):
            with self.subTest(report=report):
                prior, update = self.resolve(report, edit)
                self.assertEqual((prior["state"], prior["replaced_by"]), ("retired", 2))
                self.assertEqual((update["state"], update["category"]), ("active", "change"))

    def test_explicit_replacements_require_the_same_field_and_value(self):
        for fact, correction in (
            ("The measured latency was 34 ms.", "Correction: the measured latency was 31 ms, not 34 ms."),
            ("Sample ID: K-27.", "Correction: sample ID: R-72, not K-27."),
            ("版本是v2.3.1。", "更正：版本是v2.3.2，不是v2.3.1。"),
        ):
            with self.subTest(fact=fact):
                self.assertEqual(self.resolve(fact, correction)[0]["replaced_by"], 2)

    def test_only_live_destination_can_be_corrected_again(self):
        rows = self.resolve("1 of 9.", "I meant 3/9 instead of 1 of 9.",
                            "Correction: 4 of 9, not 3 of 9.", "Correction: 5/9, not 1/9.")
        self.assertEqual([r.get("replaced_by") for r in rows], [2, 3, None, None])

    def test_missing_outcome_or_subject_keeps_both_with_provenance(self):
        for report, edit in (
            ("I checked 2 of 9 files.", "Correction: 3/9, not 2/9."),
            ("Progress: 3 of 7 tests passed.", "Correction: 4/7, not 3/7."),
            ("十二次里七次失败。", "我刚才数错了，应该是十二次里八次。"),
            ("进度：七次里三次成功。", "我数错了，应该是七次里四次。"),
        ):
            prior, update = self.resolve(report, edit)
            self.assertEqual((prior["state"], update["state"]), ("active", "active"))
            self.assertEqual(entry(update), dict(turn=2, quote=edit, kind="change", corrects_turn=1))
            self.assertEqual(update["review_turns"], [1])

    def test_repeated_outcome_must_agree_on_both_sides(self):
        report = "3 of 7 tests passed."
        edit = "Correction: 4/7 tests passed, not 3/7 tests passed."
        self.assertEqual(self.resolve(report, edit)[0]["replaced_by"], 2)
        self.unchanged(report, edit.replace("3/7 tests passed", "3/7 tests failed"))

    def test_no_guessing_from_numbers_or_partial_updates(self):
        for messages in (
            ("3 of 8.", "4 of 8."), ("3 of 8.", "Correction: 4/8."),
            ("3 of 8.", "Correction: 4/8, not 2/8."), ("3 of 8.", "Correction: 4, not 3."),
            ("3 of 8.", "Correction: 9/8, not 3/8."), ("3 of 8.", "Correction: 3/8, not 3/8."),
            ("3 of 8.", "Draw a map.", "I miscounted, it should be 4 of 8."),
            ("八次里三次。", "我数错了，应该是九次里四次。"),
            ("八次里三次。", "我数错了，应该是八项里四项。"),
            ("八次里三次。", "我数错了，应该是八次里四次，不是。"),
            ("3/8 tests passed.", "Correction: 4/8 tests failed, not 3/8."),
            ("Latency was 8 ms.", "Correction: latency was 5 s, not 8 ms."),
            ("Score: 8.", "Correction: count: 5, not 8."),
            ("Sample ID: A-12.", "Correction: sample ID: B-11, not a-12."),
        ):
            with self.subTest(messages=messages):
                self.unchanged(*messages)

    def test_commands_quotes_conditions_and_mixed_sources_are_ineligible(self):
        report, edit = "Progress: 3/8.", "Correction: 4/8, not 3/8."
        for template in ("Run {}", "Never change {}", "If approved, {}", "Pause at {}",
                         "“{}”", "Example: {}", "The log says {}", "> {}", "{}\n> hidden",
                         "{} Never push.", "{} Then deploy.", "{}\nWrite a guide.", "{}?"):
            with self.subTest(template=template):
                self.unchanged(template.format(report), edit)
                self.unchanged(report, template.format(edit))
        self.unchanged(report, "Replace 3/8 with 4/8.")
        self.unchanged("必须达到八次里三次。", "我数错了，应该是八次里四次。")
        self.unchanged("Permission: 0.", "Correction: permission: 1, not 0.")

    def test_duplicate_and_ineligible_namesakes_veto_the_match(self):
        edit = "Correction: 4/8, not 3/8."
        self.unchanged("Progress: 3/8.", "3 of 8.", edit)
        self.unchanged("3 of 8.", "3/8 tests passed. Keep the logs.", edit)
        self.unchanged("3 of 8.", "5 of 8.", edit)
        self.unchanged("Count: 7.", "The count is 7.", "Correction: count: 9, not 7.")
        self.unchanged("总数是七。", "总数为7。", "更正：总数为9，不是7。")
        for flag in (dict(paused_by=3), dict(slot="language"), dict(state="expired"),
                     dict(turn_only=True), dict(category="rule"), dict(review_turns=[1]),
                     dict(reported_done=1), dict(restored_by=3)):
            for index in (0, 1):
                with self.subTest(flag=flag, index=index):
                    args = history("3 of 8.", edit)
                    args[0][index].update(flag)
                    before = deepcopy(args)
                    link_amendments(*args)
                    self.assertEqual(args, before)

    def test_existing_review_and_redirect_links_take_precedence(self):
        for flags in (dict(corrects_turn=1), dict(review_turns=[1]), dict(state="retired", replaced_by=3)):
            with self.subTest(flags=flags):
                args = history("I got 3 of 8.", "Compare these.", "Correction: 4/8, not 3/8.")
                args[0][1].update(flags)
                before = deepcopy(args)
                link_amendments(*args)
                self.assertEqual(args, before)
