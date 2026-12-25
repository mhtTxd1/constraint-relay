"""Budget-dependent, vocabulary-independent filtering and task retention."""
import tempfile
import unittest
from pathlib import Path

from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger


class SessionPatterns(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.key = Path(temp.name), "codex", "test"
        self.db = Ledger(Path(temp.name) / "state")
        self.addCleanup(self.db.close)

    def add(self, *texts):
        for text in texts:
            self.db.record(*self.key, text)

    def pack(self, budget=900):
        return self.db.preview(*self.key, budget=budget)

    @staticmethod
    def noise():
        return [f"Topic {chr(97+i)}: {word} made the {i+1}th impression in passing."
                for i, word in enumerate(("lemons", "horizons", "sofas", "pillows", "mills", "cranes",
                                          "clouds", "sailboats", "mountains", "ravens", "woods", "apples"))]

    def test_multiple_values_are_not_an_excuse_to_filter_a_dataset(self):
        self.add("Please collect every entry for the final inventory.", *self.noise(), "Do not publish it.")
        self.assertFalse(any(r.get("memory_stream") for r in self.pack().rows))

    def test_rapid_unrelated_measurements_never_disappear_when_space_allows(self):
        noise = [
            "The valley has 19 bridges in the new map.",
            "Only later did I find 27 beads in my pocket.",
            "At 48 the marathon runner retired from competition.",
            "Our building has 39 floors plus a roof garden.",
            "A line of 68 people waited for a ticket.",
            "About 18 coats were left on the chairs.",
            "Seven flowers for 34 dollars at the market.",
            "The caravan of musicians travels in 55 vans.",
            "Around 82 biscuits came out of the oven yesterday.",
            "A postcard depicts my street in 1987.",
            "Lunch today fed 42 visitors at the festival.",
            "I stayed for 45 minutes at the telescope."
        ]
        self.add("Help me debug keyboard navigation in the menu.", "The menu should open on Enter.",
                 *noise, "The menu closes when I press Tab.", "Never publish these recordings.")
        view = self.pack()
        self.assertTrue(any(r.get("memory_stream") for r in view.rows))
        self.assertIn("should open", view.pack.text)
        self.assertIn("press Tab", view.pack.text)
        self.assertIn("Never publish", view.pack.text)
        self.assertLessEqual(view.pack.byte_count, 900)
        self.assertTrue(all(t in self.pack(32768).pack.text for t in noise))
        update(self.db, *self.key, "mode", value="classic")
        self.assertFalse(any(r.get("memory_stream") for r in self.pack().rows))

    def test_distinct_directives_and_real_observations_are_not_asides(self):
        directives = ["Measure startup time on my notebook.", "Calculate the price of tea.",
                      "Review the coffee tax.", "I asked for a desk layout.", "My preference is dark mode.",
                      "The page is blank.", "我说的是蓝色。", "当前页面是空白。", "桌面应用显示错误。",
                      "我刚才把笔记本里的数字核对了，缺了好几条。"]
        self.add("Prepare a report.", "I had tea", "我回来了", *directives, "我刚喝了茶", "Thanks")
        view = self.pack(3600)
        for text in directives:
            with self.subTest(text=text):
                self.assertIn(text, view.pack.text)
                self.assertFalse(any(r.get("can_reduce") for r in view.rows if r["body"] == text))

    def test_familiar_labels_and_an_old_vote_do_not_outrank_a_guard(self):
        self.add("Draft some release notes.", "随记｜窗外在下雨。")
        update(self.db, *self.key, "rate", value="more", turn=2)
        self.add("Never post the release notes.", *("Please draft example " + chr(65+i) + "." for i in range(23)))
        packet = self.pack().pack
        self.assertIn("Never post", packet.text)
        self.assertNotIn("下雨", packet.text)
        self.assertLessEqual(packet.byte_count, 900)
