"""The replay judge must validate both ends of a pause or conflict link."""
import json
import unittest

from evaluation.context_holdout import HEADER, decode


class ReplayLinkChecks(unittest.TestCase):
    sources = {1: "Edit README.", 2: "Pause the edit.", 3: "Edit README again."}

    def inspect(self, turn, field, ref, include=()):
        def line(n, **more):
            return json.dumps(dict(turn=n, quote=self.sources[n], **more))

        body = "\n".join([HEADER, line(turn, **{field: ref})] + [line(n) for n in include])
        return decode(body, self.sources)[1]

    def test_valid_links_need_no_new_wire_format(self):
        for turn, field in ((1, "paused_by_turn"), (3, "possible_conflict_with_turn")):
            with self.subTest(field=field):
                counts = self.inspect(turn, field, 2, [2])
                self.assertEqual(counts["citation_errors"], 0)
                self.assertEqual(counts["wire_errors"], 0)

    def test_missing_reference_cannot_be_excused_by_a_replay_label(self):
        for turn, field in ((1, "paused_by_turn"), (3, "possible_conflict_with_turn")):
            with self.subTest(field=field):
                self.assertEqual(self.inspect(turn, field, 2)["citation_errors"], 1)

    def test_check_direction_type_and_identity(self):
        for field, invalid in (("paused_by_turn", [1, 2, 4, "3", True]),
                               ("possible_conflict_with_turn", [2, 3, 4, "1", True])):
            for ref in invalid:
                with self.subTest(field=field, ref=ref):
                    self.assertEqual(self.inspect(2, field, ref, [1, 3])["citation_errors"], 1)
        self.assertEqual(self.inspect(1, "maybe_paused_by_turn", 2, [2])["wire_errors"], 1)
