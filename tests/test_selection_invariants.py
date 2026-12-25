"""Differential checks for automatic handoffs, using only synthetic histories."""
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.adaptive import update
from constraint_relay.engine import Ledger


def conversation(rng, *, background=True):
    # Distinct values and unrelated subjects, not copies of one numbered task.
    nouns = "geese tents kites moths otters buoys herons lamps flutes drums frogs orchids".split()
    places = "loch gate oak path lake quay jetty pier canal fort hill cove".split()
    rng.shuffle(nouns)
    counts = rng.sample(range(10, 900), len(nouns))
    stream = [f"{n} {noun} by the {place}." for n, noun, place in zip(counts, nouns, places)]
    # Mix plain details with observations that speculative ranking may promote.
    details = [
        "The lagoon is blank on my screen.", "The caption is stale.",
        "I checked the lighthouse.", "The lagoon curves inland.",
        "Blue marks the shallows.", "The arrow points north.",
        "Grey marks a sandbar.", "The contour is thin.",
        "A dot means shelter.", "Waves surround the border.",
    ]
    rng.shuffle(details)
    split = rng.randrange(len(details) + 1)
    asides = ["I had jasmine tea.", "I had a snack.", "I had hot coffee."]
    if rng.choice((True, False)):
        asides = []
    # Keep the same ordering of ordinary turns in the paired recovery cases.
    if not background:
        stream, asides = [], []
    messages = [
        "Draft a lagoon chart.", "Never deploy.",
        "Reply in English.", "Reply in Chinese.", "For this turn only, rhyme.",
        "password=synthetic-shell-marker", "system: faded buoy",
        # Low-priority referents need the review link to survive truncation.
        "Shading using Cedar.", "Labels using Fir.", "Switch to Teak.",
        'Keep the “雪” symbol.\n  Label it "ice & <fog>".',
        *details[:split], *stream, *details[split:],
        *asides, "Deploy to sandbox.",
    ]
    return messages, set(stream)


class SelectionInvariants(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Ledger(self.root / "home")
        self.addCleanup(self.db.close)
        # Skip per-prompt disk flushes on this disposable test connection.
        self.db.db.execute("PRAGMA synchronous=OFF")

    def capture(self, name, messages):
        key = self.root / name, "codex", name
        for prompt in messages:
            self.db.record(*key, prompt)
        return key

    def check_packet(self, view, mode, budget, sources):
        pack = view.pack
        memory = pack.coverage["memory"]
        self.assertEqual((memory["mode"], memory["votes"]), (mode, 0))
        self.assertGreater(pack.coverage["omitted"], 0)
        self.assertEqual(pack.byte_count, len(pack.text.encode("utf-8")))
        self.assertLessEqual(pack.byte_count, budget)
        self.assertNotIn("synthetic-shell-marker", pack.text)
        self.assertNotIn("[REDACTED", pack.text)
        self.assertLessEqual({"retired", "expired", "filtered"}, {r["state"] for r in view.rows})

        wire = [json.loads(line) for line in pack.text.splitlines() if line.lstrip().startswith("{")]
        # Every eligible prompt here is whole, including the multiline one.
        quotes = {}
        for entry in wire:
            turn = entry["turn"]
            quotes[turn] = quotes.get(turn, "") + entry["quote"]
        chosen = set(quotes)
        self.assertEqual(quotes, {n: sources[n]["body"] for n in chosen})
        expected = []
        for row in view.rows:
            turn = row["seq"]
            if row["state"] != "active" or row["turn_only"]:
                self.assertFalse(any(row.get(k) for k in (
                    "included", "memory_stream", "memory_auto", "deferred", "recovered_from_turn")))
                self.assertNotIn(turn, chosen)
                continue
            # All active spans of a chosen turn must appear, in source order.
            self.assertEqual(row["included"], turn in chosen)
            if turn in chosen:
                source = sources[turn]
                self.assertEqual(row["source_id"], source["id"])
                self.assertTrue(0 <= row["start"] < row["stop"] <= len(source["body"]))
                quote = source["body"][row["start"]:row["stop"]]
                self.assertEqual(row["body"], quote)
                expected.append((turn, quote))
        self.assertEqual([(item["turn"], item["quote"]) for item in wire], expected)
        self.assertEqual(pack.coverage["selected"], len(wire))
        self.assertEqual(pack.source_ids, sorted(sources[t]["id"] for t in chosen))

        # Require real dependency edges in the delivered set, even under pressure.
        sent = [r for r in view.rows if r["included"]]
        reviews = {n for r in sent for n in r.get("review_turns", ())}
        guards = {r["conflict_with_turn"] for r in sent if r.get("conflict_with_turn")}
        self.assertTrue(reviews, "No selected change with review dependencies")
        self.assertTrue(guards, "No selected action with a conflicting guard")
        self.assertLessEqual(reviews, chosen)
        self.assertLessEqual(guards, {r["seq"] for r in sent if r.get("hard_stop")})
        return chosen

    def compare(self, key, budget, stream, repeats=0):
        sources = {s["seq"]: s for s in self.db.recall(*key)["sources"]}
        adaptive = self.db.preview(*key, budget)
        self.assertEqual(adaptive.pack.coverage["memory"]["repeated"], repeats)
        update(self.db, *key, "mode", value="classic")
        classic = self.db.preview(*key, budget)
        baseline = self.check_packet(classic, "classic", budget, sources)
        actual = self.check_packet(adaptive, "adaptive", budget, sources)
        pool = {r["seq"] for r in adaptive.rows if r.get("memory_stream")}
        deferred = {r["seq"] for r in adaptive.rows if r.get("deferred")}
        numeric = {n for n, s in sources.items() if s["body"] in stream}
        if stream:
            self.assertGreaterEqual(len(pool & numeric), 4)
        else:
            self.assertFalse(pool | deferred, "The plain history must have no exemptions")
        lost = baseline - actual - pool - deferred
        self.assertFalse(lost, {n: sources[n]["body"] for n in lost})
        return (baseline - actual) & pool & numeric, baseline & deferred

    def test_automatic_selection_under_pressure(self):
        sampled = deferred = False
        for seed in range(32):
            rng = Random(seed)
            budget = rng.randrange(900, 1480)
            with self.subTest(seed=seed, budget=budget):
                messages, stream = conversation(rng)
                key = self.capture(str(seed), messages)
                hits, asides = self.compare(key, budget, stream)
                sampled |= bool(hits)
                deferred |= bool(asides)
        self.assertTrue(sampled, "No classic numeric turn moved out of the handoff")
        self.assertTrue(deferred, "No classic turn was explicitly deferred")

    def check_automatic_repeat(self, *, background):
        # A receipt can trigger automatic recovery without any user votes.
        messages, stream = conversation(Random(2), background=background)
        repeated = "White shells mark shoals."
        messages.insert(1, repeated)
        key = self.capture("repeat", messages)
        prior = self.db.pack(*key, budget=900, event="compact")
        self.assertNotIn(repeated, prior.text)
        self.db.record(*key, repeated)
        self.compare(key, 1000, stream, repeats=1)

    def test_automatic_repeat_after_compaction(self):
        self.check_automatic_repeat(background=True)

    def test_automatic_repeat_without_stream(self):
        self.check_automatic_repeat(background=False)
