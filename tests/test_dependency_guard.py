import random
import unittest

from constraint_relay.dependency_guard import Record, repair_selection


class DependencyGuardTests(unittest.TestCase):
    def test_repairs_result_from_original_catalog_and_preserves_source_bytes(self):
        call = Record("call", "create ExampleThread", .6)
        result = Record("result", "created id=42", .99, ("call",))
        noise = Record("noise", "x" * 25, .8)
        budget = len(call.text.encode()) + len(result.text.encode())
        fixed = repair_selection([call, result, noise], ["result", "noise"], budget)
        self.assertEqual(fixed.records, (call, result))
        self.assertEqual(fixed.content_bytes, budget)
        self.assertEqual(fixed.omitted_roots, ("noise",))

    def test_impossible_pair_is_not_scored_as_successful_recovery(self):
        rows = [Record("a", "a" * 20), Record("b", "b" * 20, requires=("a",))]
        fixed = repair_selection(rows, ["b"], 20)
        self.assertEqual(fixed.records, ())
        self.assertEqual(fixed.status, "partial")
        self.assertEqual(fixed.omitted_roots, ("b",))

    def test_transitive_dependencies_and_cycles_are_closed(self):
        rows = [Record("a", "A", requires=("b",)),
                Record("b", "B", requires=("c",)),
                Record("c", "C", requires=("a",))]
        self.assertEqual(repair_selection(rows, ["a"], 3).records, tuple(rows))
        self.assertEqual(repair_selection(rows, ["a"], 2).records, ())

    def test_missing_reference_is_reported_and_dependent_root_is_omitted(self):
        rows = [Record("a", "A", requires=("missing",)), Record("b", "B")]
        fixed = repair_selection(rows, ["a", "b"], 100)
        self.assertEqual(fixed.records, (rows[1],))
        self.assertEqual(fixed.missing, (("a", ("missing",)),))

    def test_pinned_dependencies_are_mandatory_and_infeasibility_is_explicit(self):
        rows = [Record("a", "A" * 3), Record("b", "B", requires=("a",), pinned=True)]
        self.assertEqual(repair_selection(rows, [], 4).records, tuple(rows))
        fixed = repair_selection(rows, [], 3)
        self.assertEqual(fixed.status, "unavailable_pin_budget")
        self.assertEqual(fixed.records, ())
        fixed = repair_selection([Record("b", "B", requires=("x",), pinned=True)], [], 100)
        self.assertEqual(fixed.status, "unavailable_missing_pins")

    def test_budget_counts_utf8_and_ties_keep_source_order(self):
        rows = [Record("a", "中文"), Record("b", "BB")]
        self.assertEqual(repair_selection(rows, ["a", "b"], 5).records, (rows[1],))
        self.assertEqual(repair_selection(rows, ["a", "b"], 6).records, (rows[0],))

    def test_malformed_input_cannot_hide_unbound_references(self):
        for rows, requested, budget in [
            ([Record("a", "A"), Record("a", "B")], ["a"], 20),
            ([Record("a", "A", float("nan"))], ["a"], 20),
            ([Record("a", "A")], ["unknown"], 20),
            ([Record("a", "A")], ["a"], True),
        ]:
            with self.assertRaises(ValueError):
                repair_selection(rows, requested, budget)

    def test_seeded_graphs_respect_explicit_dependencies_and_budget(self):
        rng = random.Random(8127)
        for _ in range(160):
            ids = [str(i) for i in range(10)]
            rows = [Record(i, "字" * rng.randint(1, 8), rng.random(),
                           tuple(rng.sample(ids + ["missing"], rng.randint(0, 3))))
                    for i in ids]
            budget = rng.randrange(160)
            fixed = repair_selection(rows, rng.sample(ids, rng.randrange(11)), budget)
            selected = {row.id for row in fixed.records}
            self.assertLessEqual(fixed.content_bytes, budget)
            self.assertEqual(fixed.content_bytes, sum(len(row.text.encode()) for row in fixed.records))
            for row in fixed.records:
                self.assertTrue(set(row.requires) <= selected)


if __name__ == "__main__":
    unittest.main()
