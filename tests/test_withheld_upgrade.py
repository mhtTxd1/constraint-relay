"""Numbered exclusions must survive a change in submission identity format."""
from contextlib import closing
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.adaptive import update
from constraint_relay.brief import WITHHELD
from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger, project_key
from constraint_relay.hooks import handle
from constraint_relay.mcp import _retrieve


AGENTS = ("codex", "claude")
# A plain observation avoids rule folding and field-revision dependencies.
FACT = "The gallery badge has a violet outline."
OTHER = "The cabinet width is 34 centimeters."
VETO = "Do not quote turn 1."


class WithheldUpgrade(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.home = self.project / "state"
        self.number = 0

    def session(self, agent):
        self.number += 1
        return self.project, agent, str(self.number)

    def fire(self, key, event, *, budget=3600, **fields):
        project, agent, session = key
        payload = dict(cwd=str(project), session_id=session, **fields)
        reply = handle(agent, event, payload, self.home, budget)
        return reply.get("hookSpecificOutput", {}).get("additionalContext", "")

    def submit(self, key, text=FACT, *, turn="t", message=None, budget=3600):
        # Without an event ID the real hook writes the same turn_id:digest
        # as v0.7. A paired submission exercises the current key generator.
        fields = {}
        if turn is not None:
            fields["turn_id"] = turn
        if message is not None:
            fields["event_id"] = message
        return self.fire(key, "UserPromptSubmit", prompt=text, budget=budget, **fields)

    def test_retry_before_or_after_veto_in_either_format_order(self):
        for agent, pair, (after, target) in product(
                AGENTS, ((None, "m1"), ("m1", None)), ((1, 1), (2, 1), (2, 2))):
            with self.subTest(agent=agent, ids=pair, veto_after=after, target=target):
                key = self.session(agent)
                veto = f"Do not quote turn {target}."
                for n, message in enumerate(pair, 1):
                    self.submit(key, message=message)
                    if n == after:
                        self.submit(key, veto, turn="veto")
                self.submit(key, OTHER, turn="other")
                for source in ("compact", "resume"):
                    text = self.fire(key, "SessionStart", source=source)
                    self.assertIn(WITHHELD, text)
                    self.assertIn(OTHER, text)
                    self.assertNotIn(FACT, text)

    def test_read_only_views_hide_both_copies_but_recall_preserves_turns(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                key = self.session(agent)
                # Exact retries still deduplicate within each format. The two
                # formats retain separate local records, even after a veto.
                for message in (None, None, "m1", "m1"):
                    self.submit(key, message=message)
                with Ledger.inspect(self.home) as reader:
                    old, new = reader.db.execute(
                        "SELECT event_key,digest FROM sources WHERE session_id=? ORDER BY seq",
                        (reader.session(*key),))
                    self.assertEqual(old["event_key"], "t:" + old["digest"])
                    self.assertNotEqual(new["event_key"], old["event_key"])
                    self.assertEqual([i["turn"] for i in reader.page(*key)["items"]], [1, 2])
                self.assertIn(FACT, self.fire(key, "SessionStart", source="compact"))
                self.submit(key, VETO, turn="veto")
                path = self.home / "ledger.sqlite3"
                before = path.read_bytes()
                with Ledger.inspect(self.home) as reader:
                    records = reader.recall(*key)["sources"]
                    self.assertEqual([(r["seq"], r["body"]) for r in records],
                                     [(1, FACT), (2, FACT), (3, VETO)])
                    self.assertNotIn(FACT, reader.preview(*key).pack.text)
                    self.assertEqual([i["turn"] for i in reader.page(*key)["items"]], [3])
                snapshot = Workspace(self.project, self.home, agent, 3600).snapshot(key[-1])
                self.assertNotIn(FACT, str(snapshot))
                self.assertNotIn("indexes", snapshot["history"][0])
                self.assertTrue(before == path.read_bytes(), "Inspection changed the ledger")

    def test_search_and_mcp_exclude_the_retry_only_in_the_vetoed_session(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                key, other = self.session(agent), self.session(agent)
                self.submit(key)
                self.submit(key, VETO, turn="veto")
                self.submit(key, message="m1")
                self.submit(other, message="m1")
                ws = Workspace(self.project, self.home, agent, 3600)
                with self.subTest(channel="project search"):
                    matches = ws.find("violet")["matches"]
                    self.assertEqual([(r["session"], r["seq"]) for r in matches], [(other[-1], 1)])
                path = self.home / "ledger.sqlite3"
                scope = project_key(self.project), agent, key[-1]
                for name, args in (("relay_context", {}), ("relay_search", {"query": "violet"}),
                                   ("relay_turn", {"turn": 1}), ("relay_turn", {"turn": 3})):
                    with self.subTest(channel=name, args=args):
                        result = _retrieve(path, scope, 3600, name, args)
                        self.assertNotIn(FACT, str(result))
                        if name == "relay_turn":
                            self.assertEqual(result["status"], "unknown")
                visible = _retrieve(path, (*scope[:2], other[-1]), 3600, "relay_turn", {"turn": 1})
                self.assertEqual(visible["items"][0]["quote"], FACT)

    def test_omitted_retry_cannot_return_through_direct_or_assisted_lookup(self):
        guard = "Never modify these sample folders " + ", ".join(f"tile-{i:02d}" for i in range(72)) + "."
        for agent, first, assisted in product(AGENTS, (None, "m1"), (False, True)):
            with self.subTest(agent=agent, first=first, assisted=assisted):
                key = self.session(agent)
                self.submit(key, message=first)
                self.submit(key, message="m2")
                self.submit(key, OTHER, turn="other")
                self.submit(key, guard, turn="guard")
                with closing(Ledger(self.home)) as db:
                    update(db, *key, "assist", value="host" if assisted else "off")
                packet = self.fire(key, "SessionStart", source="compact", budget=900)
                self.assertIn(guard, packet)
                self.assertNotIn(FACT, packet)
                self.assertNotIn(OTHER, packet)
                self.submit(key, VETO, turn="veto", budget=900)
                question = ("What was the gallery badge outline and what was the cabinet width?"
                            if assisted else "What did I say in turn #2?")
                reply = self.submit(key, question, turn="question", budget=900)
                if assisted:
                    self.assertIn(OTHER, reply)
                if first is None:
                    self.assertNotIn(FACT, reply)
                else:
                    # An independent modern message still answers the same question.
                    self.assertIn(FACT, reply)

    def test_legacy_veto_covers_matching_submissions_on_both_sides(self):
        for agent in AGENTS:
            with self.subTest(agent=agent):
                key = self.session(agent)
                self.submit(key, message="early")
                self.submit(key)
                self.submit(key, OTHER, message="different")
                self.submit(key, "不要再引用第 2 轮。", turn="veto")
                self.submit(key, message="late")
                self.submit(key, turn="next", message="late")
                with Ledger.inspect(self.home) as reader:
                    items = reader.page(*key)["items"]
                    self.assertEqual([i["turn"] for i in items if i["quote"] == FACT], [6])
                    self.assertEqual([i["turn"] for i in items if i["quote"] == OTHER], [3])

    def test_unrelated_submissions_remain_visible(self):
        cases = (
            ("distinct host turns", ("t", None), ("other", "m1"), FACT),
            ("modern event IDs", ("t", "m1"), ("t", "m2"), FACT),
            ("missing retry turn", ("t", None), (None, "m1"), FACT),
            ("both turns missing", (None, "m1"), (None, "m2"), FACT),
            ("no IDs", (None, None), (None, None), FACT),
            ("blank host turn", (" ", None), (" ", "m1"), FACT),
            ("different text", ("t", None), ("t", "m1"), FACT.replace("violet", "Violet")),
        )
        for agent, (label, first, second, text) in product(AGENTS, cases):
            with self.subTest(agent=agent, case=label):
                key = self.session(agent)
                self.submit(key, turn=first[0], message=first[1])
                self.submit(key, text, turn=second[0], message=second[1])
                self.submit(key, VETO, turn="veto")
                with Ledger.inspect(self.home) as reader:
                    items = reader.page(*key)["items"]
                    self.assertEqual([(i["turn"], i["quote"]) for i in items], [(2, text), (3, VETO)])
                self.assertIn(text, self.fire(key, "SessionStart", source="resume"))
