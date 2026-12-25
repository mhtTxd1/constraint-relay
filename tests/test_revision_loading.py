"""Check cold revision parsing without timing the test runner."""
from importlib.util import find_spec, module_from_spec
import unittest


class RevisionLoading(unittest.TestCase):
    def setUp(self):
        # Exercise a fresh module without clearing another replay's caches.
        spec = find_spec("constraint_relay.revisions")
        self.rev = module_from_spec(spec)
        spec.loader.exec_module(self.rev)

    def test_prose_and_initial_assignments_leave_rare_patterns_cold(self):
        rev = self.rev
        self.assertTrue(rev.is_format("PDF"))
        choices = rev.ChoiceIndex()
        active, sources, counts = [], {}, {}
        for seq, body in enumerate(("Never deploy.", "更新说明文档。", "Write README.md.",
                                    "Check the dates instead.", "Report format: CSV.",
                                    "Use React for the sidebar."), 1):
            row = dict(seq=seq, body=body, category="goal", state="active", slot=None, turn_only=False)
            sources[seq] = {"body": body}
            counts[seq] = 1
            self.assertIsNone(rev.format_revision(active, row, sources, counts, choices))
            active.append(row)
        # Indexing old prose after a later choice edit uses the other branch.
        for body in ("Never deploy.", "更新说明文档。"):
            self.assertIsNone(rev._choice(body, edit=False))
        self.assertEqual(rev._compiled.cache_info().currsize, 0)

    def test_choice_cache_reuses_grammar_across_different_names(self):
        rev = self.rev
        for i in range(12):
            name = f"widget {i}"
            # The required verb must retain re.I's Unicode long-s match.
            choice = rev._choice(f"Please only ſwitch the {name} from React to Vue.", edit=True)
            self.assertEqual(choice, (name, "vue", "react", False))
            self.assertEqual(rev._compiled.cache_info().currsize, 1)

    def test_choice_forms_keep_their_original_order_and_captures(self):
        for body, expected in (
            ("Switch to Vue for the panel.", ("panel", "vue", None, False)),
            ("Use Vue for the panel instead.", ("panel", "vue", None, False)),
            ("Final decision, build the tool in Python.", ("tool", "python", None, False)),
            ("最终决定数据清洗器用 Rust。", ("数据清洗器", "rust", None, False)),
            ("将服务A从 Python 改为 Go。", ("服务A", "go", "python", False)),
            ("Swap Redis for an in-memory store.", (None, "an in-memory store", "redis", False)),
            # Both forms match. The original named switch precedes the swap.
            ("Switch from Redis to SQLite.", ("from Redis", "sqlite", None, False)),
        ):
            with self.subTest(body=body):
                self.assertEqual(self.rev._choice(body, edit=True), expected)

    def test_scoped_reversal_reuses_the_same_pattern_after_assignment_lookup(self):
        rev = self.rev
        first = "Change the report to JSON; keep the archive unchanged."
        edit = rev._turn_edit("Change the report to JSON;", first, 2)
        prior = dict(category="goal", body="Report format: CSV.", seq=1)
        subject = rev._subject(prior, None, edit)
        self.assertEqual(subject, {"turn": 1, "quote": "Report format"})
        reverse = rev._edit("Change the report back to CSV, keep the archive unchanged.")
        self.assertIs(edit.re, reverse.re)
        self.assertEqual(rev._subject({"subject": subject}, edit, reverse), subject)
