"""Quote formatting changes neither selection nor the charge for a follow-up."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from constraint_relay.adaptive import update
from constraint_relay.brief import WITHHELD
from constraint_relay.dashboard import SAMPLES, Workspace
from constraint_relay.engine import Ledger, clauses
from constraint_relay.hooks import handle
from constraint_relay.projection import canonical


class ProjectionDelivery(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Ledger(self.root / "state")
        self.addCleanup(self.db.close)

    def scene(self, agent, messages, session="demo"):
        key = self.root, agent, session
        for text in messages:
            self.db.record(*key, text)
        return key

    def identical(self, base, short):
        detail = short.coverage["projection"]
        self.assertEqual(canonical(short.text), base.text)
        self.assertEqual(len(short.text.encode()), short.byte_count)
        self.assertLess(short.byte_count, base.byte_count)
        self.assertEqual(detail, dict(format="compact", before_bytes=base.byte_count,
                                      saved_bytes=base.byte_count - short.byte_count))
        self.assertEqual(short.source_ids, base.source_ids)
        self.assertEqual(list(clauses(short.text)), [])
        for k in ("budget", "status", "dispositions", "omitted_turns", "spans", "assist",
                  "host_review_turns", "selected", "eligible", "omitted", "full_bytes"):
            self.assertEqual(short.coverage.get(k), base.coverage.get(k), k)

    def test_actual_transport_and_pre_projection_review_cost(self):
        key = self.scene("codex", SAMPLES[3][1])
        update(self.db, *key, "assist", value="host")
        for mode in ("adaptive", "classic"):
            update(self.db, *key, "mode", value=mode)
            for event in ("compact", "resume", "manual"):
                with self.subTest(mode=mode, event=event):
                    update(self.db, *key, "quotes", value="standard")
                    before = self.db.pack(*key, 900, event)
                    update(self.db, *key, "quotes", value="compact")
                    after = self.db.pack(*key, 900, event)
                    self.identical(before, after)
                    self.assertTrue(after.coverage["omitted"])
                    receipt = self.db.status(*key)["last_delivery"]
                    self.assertEqual(receipt["bytes"], after.byte_count)
                    self.assertNotIn("sources", json.loads(receipt["coverage"]))
                    if event == "compact":
                        self.assertGreater(after.coverage["assist"]["added_bytes"], 0)
                        self.assertLessEqual(after.byte_count, 900 + 512)
                    else:
                        self.assertNotIn("assist", after.coverage)
                        self.assertLessEqual(after.byte_count, 900)
        # History is factual, even after the user has returned to standard.
        update(self.db, *key, "quotes", value="standard")
        data = Workspace(self.root, self.db.home, "codex", 900).snapshot(key[-1])
        self.assertNotIn("projection", data["coverage"])
        self.assertEqual([r.get("projection", {}).get("format") for r in data["history"]],
                         [None, "compact"] * 4)

    def test_short_fallback_and_explicit_veto(self):
        key = self.scene("codex", ["The previous label was lavender.", "Never quote turn 1."])
        update(self.db, *key, "quotes", value="compact")
        initial = self.db.preview(*key).pack
        self.assertEqual(initial.coverage["projection"], dict(
            format="standard", before_bytes=initial.byte_count, saved_bytes=0))
        for line in SAMPLES[0][1]:
            self.db.record(*key, line)
        short = self.db.preview(*key).pack
        self.assertIn(WITHHELD, short.text)
        self.assertNotIn("lavender", short.text)
        update(self.db, *key, "quotes", value="standard")
        self.identical(self.db.preview(*key).pack, short)

    def test_opt_in_hook_output_remains_reversible(self):
        for agent in ("claude", "codex", "deepseek", "workbuddy", "gemini"):
            with self.subTest(agent=agent):
                key = self.scene(agent, SAMPLES[0][1])
                old = self.db.preview(*key).pack
                update(self.db, *key, "quotes", value="compact")
                payload = dict(session_id=key[-1], cwd=str(self.root))
                event = "SessionStart"
                if agent == "gemini":
                    handle(agent, "PreCompress", dict(payload, trigger="manual"), self.db.home)
                    event, payload["prompt"] = "BeforeAgent", "Continue."
                else:
                    payload["source"] = "compact"
                out = handle(agent, event, payload, self.db.home)
                body = out["hookSpecificOutput"]["additionalContext"]
                self.assertIn('{"sources":[', body)
                self.assertEqual(canonical(body), old.text)
                self.assertEqual(self.db.status(*key)["last_delivery"]["bytes"], len(body.encode()))

    def test_same_evidence_and_allowance_including_gemini_inline_restore(self):
        facts = ["Plan the data migration.", "The quiet zone label is amber.",
                 "The guest zone label is violet.", "Actually the quiet zone is cyan."]
        rules = [f"Please keep all {subject} records online and in their original read-only modules."
                 for subject in "budget estimate quote review revision refund rating request identity tutorial archive editor parser".split()]
        query = "What was the quiet zone label and which guest zone label should appear?"
        for agent in ("codex", "claude", "gemini"):
            results = {}
            for fmt in ("standard", "compact"):
                key = self.scene(agent, facts + rules, fmt)
                update(self.db, *key, "quotes", value=fmt)
                update(self.db, *key, "assist", value="host")
                payload = dict(cwd=str(self.root), session_id=fmt)
                if agent == "gemini":
                    handle(agent, "PreCompress", dict(payload, trigger="manual"), self.db.home, 900)
                    event = "BeforeAgent"
                else:
                    self.db.pack(*key, 900, "compact")
                    event = "UserPromptSubmit"
                out = handle(agent, event, dict(payload, prompt=query), self.db.home, 900)
                body = out["hookSpecificOutput"]["additionalContext"]
                start = body.index("[Possible matches")
                receipt = self.db.status(*key)
                prepared = json.loads(receipt["last_delivery"]["coverage"])
                if fmt == "compact":
                    self.assertGreater(prepared["projection"]["saved_bytes"], 0)
                follow = receipt["last_assisted_question"]
                self.assertLessEqual(prepared["assist"]["added_bytes"] + follow["bytes"], 512)
                self.assertIn("cyan", body[start:])
                results[fmt] = (body[start:], prepared["spans"], prepared["assist"], follow["bytes"])
            self.assertEqual(results["compact"], results["standard"])
