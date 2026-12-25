"""Offline host simulations using only commands installed in a fresh project."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


RUNNER = Path(__file__).resolve().parents[1] / "constraint_relay" / "runner.py"
SESSION = "690913e5-a061-4e3f-b950-e44d45dc26e5"


class GeminiHooks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="relay hooks ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "relay state"
        self.project = Path(tmp.name) / "sample project"
        self.project.mkdir()
        self.settings = self.project / ".gemini" / "settings.json"
        self.tick = 0

    def invoke(self, command, payload=None):
        # Only shell-execute Relay's generated commands from the temporary project.
        result = subprocess.run(
            command, cwd=self.project, shell=payload is not None,
            input=json.dumps(payload, ensure_ascii=False).encode() if payload else b"",
            capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        # Hook failures are deliberately fail-open with exit code zero.
        self.assertEqual(result.stderr, b"")
        return json.loads(result.stdout) if result.stdout else {}

    def cli(self, action, *args, agent="gemini"):
        return self.invoke([sys.executable, "-I", "-X", "utf8", str(RUNNER),
                            "--home", str(self.home), action, "--agent", agent,
                            "--project", str(self.project), *args])

    def install(self, agent="gemini"):
        path = Path(self.cli("install", agent=agent)["config"])
        if agent == "gemini":
            self.assertEqual(path, self.settings.resolve())
        return json.loads(path.read_text(encoding="utf-8"))["hooks"]

    def fire(self, hooks, event, **fields):
        self.tick += 1
        payload = dict(session_id=SESSION, cwd=str(self.project),
                       transcript_path=str(self.project / "chat.json"),
                       hook_event_name=event, timestamp=f"2026-03-01T12:00:{self.tick:02d}.000Z")
        payload.update(fields)
        handler, = hooks[event][-1]["hooks"]
        return self.invoke(handler["command"], payload)

    def context(self, hooks, event, **fields):
        result = self.fire(hooks, event, **fields)
        self.assertEqual(set(result), {"hookSpecificOutput"})
        return result["hookSpecificOutput"]["additionalContext"]

    def test_merge_preview_doctor_and_uninstall(self):
        existing = {"hooks": [{"type": "command", "command": "echo existing"}]}
        original = {"ui": {"theme": "Default"}, "hooks": {
            "BeforeAgent": [existing], "AfterAgent": [existing]}}
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps(original), encoding="utf-8")
        before = self.settings.read_bytes()
        preview = self.cli("install", "--dry-run")
        self.assertEqual(self.settings.read_bytes(), before)
        events = ("BeforeAgent", "SessionStart", "PreCompress")
        planned = preview["proposed"]["hooks"]
        self.assertEqual(set(preview["proposed"]), {"hooks"})
        self.assertEqual(set(planned), set(events))
        self.assertEqual(preview["hook_counts"]["added"], len(events))
        hooks = self.install()
        self.assertEqual(hooks["BeforeAgent"][:-1], [existing])
        self.assertEqual(hooks["AfterAgent"], [existing])
        expected = json.loads(before)
        for event in events:
            group, = planned[event]
            expected["hooks"].setdefault(event, []).append(group)
            self.assertNotIn("matcher", group)
            handler, = group["hooks"]
            self.assertEqual(handler["type"], "command")
            self.assertEqual(handler["timeout"], 3000)
            self.assertEqual(handler["name"], "constraint-relay-" + event)
            self.assertNotIn("additionalContextLimit", handler)
        self.assertEqual(json.loads(self.settings.read_bytes()), expected)
        self.assertFalse(self.cli("install")["changed"])
        report = self.cli("doctor")
        self.assertEqual(report["project_hooks"], "match")
        self.assertEqual(report["isolated_self_test"], "pass")
        self.assertEqual(report["sessions"], 0)
        self.assertEqual(self.cli("doctor", "--budget", "1800")["project_hooks"], "different")
        installed = self.settings.read_bytes()
        removal = self.cli("uninstall", "--dry-run")
        self.assertEqual(self.settings.read_bytes(), installed)
        self.assertEqual(removal["proposed"], {"hooks": {}})
        self.assertEqual(removal["hook_counts"]["removed"], len(events))
        for view in (preview, removal):
            output = json.dumps(view)
            for private in ("echo existing", "AfterAgent", '"theme"', '"Default"'):
                self.assertNotIn(private, output)
        self.assertTrue(self.cli("uninstall")["changed"])
        self.assertEqual(json.loads(self.settings.read_bytes()), original)
        self.assertFalse(self.cli("uninstall")["changed"])
        self.assertEqual(self.cli("doctor")["project_hooks"], "absent")

    def test_compression_reconciles_next_prompt_before_one_handoff(self):
        hooks = self.install()
        self.assertEqual(self.fire(hooks, "SessionStart", source="startup"), {})
        for prompt in ("Never deploy.", "Export as CSV."):
            self.assertEqual(self.fire(hooks, "BeforeAgent", prompt=prompt), {})
        for trigger in ("auto", "manual"):
            self.assertEqual(self.fire(hooks, "PreCompress", trigger=trigger), {})
        self.assertEqual(self.fire(hooks, "SessionStart", source="compact"), {})
        self.assertEqual(self.cli("doctor")["handoffs"], 0)
        self.assertEqual(self.fire(hooks, "BeforeAgent", session_id="other", prompt="Continue."), {})
        self.assertEqual(self.fire(hooks, "BeforeAgent", prompt=None), {})
        replacement = "Replace CSV with XML."
        text = self.context(hooks, "BeforeAgent", prompt=replacement)
        self.assertIn("Never deploy.", text)
        self.assertNotIn("Export as CSV.", text)
        self.assertNotIn("XML", text)
        self.assertEqual(self.fire(hooks, "BeforeAgent", prompt="Continue."), {})
        self.assertEqual(self.cli("doctor")["handoffs"], 1)
        resumed = self.context(hooks, "SessionStart", source="resume")
        self.assertIn(replacement, resumed)
        self.assertNotIn("Export as CSV.", resumed)

    def test_empty_handoff_still_consumes_marker(self):
        hooks = self.install()
        self.assertEqual(self.fire(hooks, "BeforeAgent", prompt="Export as CSV."), {})
        self.assertEqual(self.fire(hooks, "PreCompress", trigger="auto"), {})
        self.assertEqual(self.fire(hooks, "BeforeAgent", prompt="Replace CSV with XML."), {})
        self.assertEqual(self.fire(hooks, "BeforeAgent", prompt="Continue."), {})
        status = self.cli("status", "--session", SESSION)
        self.assertEqual(status["sources"], 3)
        self.assertIsNone(status["last_delivery"])

    def test_resume_consumes_pending_and_clear_resets_reused_id(self):
        hooks = self.install()
        self.assertEqual(self.fire(hooks, "BeforeAgent", prompt="Never deploy."), {})
        self.assertEqual(self.fire(hooks, "BeforeAgent",
                                   prompt="For this turn only, use pnpm for backend/."), {})
        self.assertEqual(self.fire(hooks, "PreCompress", trigger="manual"), {})
        text = self.context(hooks, "SessionStart", source="resume")
        self.assertIn("Never deploy.", text)
        self.assertNotIn("pnpm", text)
        self.assertEqual(self.fire(hooks, "BeforeAgent", prompt="Continue."), {})
        self.assertEqual(self.fire(hooks, "PreCompress", trigger="auto"), {})
        self.assertEqual(self.fire(hooks, "SessionStart", source="clear"), {})
        self.assertEqual(self.fire(hooks, "BeforeAgent", prompt="Export as JSON."), {})
        fresh = self.context(hooks, "SessionStart", source="resume")
        self.assertIn("Export as JSON.", fresh)
        self.assertNotIn("Never deploy.", fresh)
        sources = self.cli("recall", "--session", SESSION)["sources"]
        self.assertEqual([s["body"] for s in sources], ["Export as JSON."])

    def test_other_hosts_keep_compact_contract_and_separate_history(self):
        gemini = self.install()
        self.assertEqual(self.fire(gemini, "BeforeAgent", prompt="Never deploy."), {})
        self.assertEqual(self.fire(gemini, "PreCompress", trigger="auto"), {})
        for agent in ("codex", "claude"):
            with self.subTest(agent=agent):
                hooks = self.install(agent)
                self.assertEqual(set(hooks), {"SessionStart", "UserPromptSubmit"})
                self.assertEqual(hooks["SessionStart"][0]["matcher"], "resume|compact")
                for groups in hooks.values():
                    handler, = groups[0]["hooks"]
                    self.assertEqual(handler["timeout"], 3)
                    self.assertEqual("additionalContextLimit" in handler, agent == "codex")
                prompt = f"Never delete {agent} files."
                self.assertEqual(self.fire(hooks, "UserPromptSubmit", prompt=prompt), {})
                result = self.fire(hooks, "SessionStart", source="compact")["hookSpecificOutput"]
                self.assertEqual(result["hookEventName"], "SessionStart")
                self.assertIn(prompt, result["additionalContext"])
                self.assertNotIn("Never deploy.", result["additionalContext"])
        text = self.context(gemini, "BeforeAgent", prompt="Continue.")
        self.assertIn("Never deploy.", text)
        self.assertNotIn("Never delete", text)
