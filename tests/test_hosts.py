from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

from constraint_relay.dashboard import Workspace
from constraint_relay.diagnostics import check
from constraint_relay.engine import Ledger
from constraint_relay.hooks import handle
from constraint_relay.installer import apply, config_path, plan
from constraint_relay.integrations import destination, prepare, prepared_status, skill_zip


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory(prefix="relay tests ")
        self.addCleanup(root.cleanup)
        self.project = Path(root.name).resolve() / "客户项目 with spaces"
        self.project.mkdir()
        self.home = self.project.parent / "user state"
        self.common = dict(cwd=str(self.project), session_id="same")
        self.budget = 1800

    def build(self, agent):
        return prepare(self.project, self.home, agent, self.budget)

    def launch(self, cmd, event, **payload):
        raw = json.dumps({**self.common, "hook_event_name": event, **payload}, ensure_ascii=False)
        env = dict(os.environ, CONSTRAINT_RELAY_HOME=str(self.home),
                   PLUGIN_ROOT=str(destination(self.project, self.home, "doubao") / "plugin"))
        result = subprocess.run(cmd, input=raw.encode(), capture_output=True, cwd=self.project,
                                env=env, timeout=12, shell=isinstance(cmd, str))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        return json.loads(result.stdout) if result.stdout else {}

    def test_code_cli_preserves_settings_and_replays_only_on_resume_or_compact(self):
        target = self.project / ".codebuddy/settings.local.json"
        original = {"model": "existing", "hooks": {
            "SessionStart": [{"hooks": [{"type": "command", "command": "echo existing"}]}]}}
        target.parent.mkdir()
        target.write_text(json.dumps(original), "utf8")
        args = self.project, "workbuddy", self.home, self.budget
        self.assertTrue(plan(*args)[2])
        self.assertEqual(json.loads(target.read_text("utf8")), original)
        self.assertTrue(apply(*args)["changed"])
        self.assertFalse(apply(*args)["changed"])
        hooks = json.loads(target.read_text("utf8"))["hooks"]
        self.assertEqual(set(hooks), {"UserPromptSubmit", "SessionStart"})
        self.assertEqual(hooks["SessionStart"][-1]["matcher"], "resume|compact")
        self.assertFalse((self.project / ".claude").exists())
        def fire(event, **fields):
            return self.launch(hooks[event][-1]["hooks"][0]["command"], event, **fields)
        for _ in range(2):
            self.assertEqual(fire("UserPromptSubmit", prompt="Never publish.", generation_id="g-1"), {})
        for source in ("startup", "clear"):
            self.assertEqual(fire("SessionStart", source=source), {})
        for source in ("compact", "resume"):
            result = fire("SessionStart", source=source)["hookSpecificOutput"]
            self.assertEqual(result["hookEventName"], "SessionStart")
            self.assertIn("Never publish.", result["additionalContext"])
        self.assertEqual(fire("SessionStart", source="resume", cwd=str(self.project.parent)), {})
        with closing(Ledger(self.home)) as db:
            self.assertEqual(db.preview(self.project, "workbuddy", "same").revision, 1)
        self.assertEqual(check(self.project, self.home, "workbuddy", self.budget)["handoffs"], 2)
        self.assertTrue(apply(*args, remove=True)["changed"])
        self.assertEqual(json.loads(target.read_text("utf8")), original)

    def test_code_cli_missing_directory_needs_an_independent_project_match(self):
        target = Path(apply(self.project, "workbuddy", self.home, self.budget)["config"])
        hooks = json.loads(target.read_text("utf8"))["hooks"]
        submit = hooks["UserPromptSubmit"][0]["hooks"][0]["command"]
        base = dict(prompt="Never deploy this.", agent_type="cli", is_internal_continuation=False)
        self.assertEqual(self.launch(submit, "UserPromptSubmit", **base), {})
        for extra in ({"agent_id":"worker"}, {"agent_type":"child"}, {"is_internal_continuation":True}):
            self.assertEqual(self.launch(submit, "UserPromptSubmit", **{**base, **extra}), {})
        with closing(Ledger(self.home)) as db:
            self.assertEqual(db.preview(self.project, "workbuddy", "same").revision, 1)
        cmd = hooks["SessionStart"][0]["hooks"][0]["command"]
        def start(directory, cwd=None, **extra):
            env = dict(os.environ, CODEBUDDY_PROJECT_DIR=str(directory))
            event = dict(session_id="same", agent_type="cli", hook_event_name="SessionStart",
                         source="compact", **extra)
            return subprocess.check_output(cmd, shell=True, cwd=cwd or self.project, env=env,
                                           input=json.dumps(event).encode(), timeout=10)
        for directory in ("", ".", self.project.parent):
            self.assertEqual(start(directory), b"")
        self.assertEqual(start(self.project, self.project.parent), b"")
        self.assertEqual(start(self.project, agent_id="worker"), b"")
        self.assertEqual(start(self.project, is_internal_continuation=True), b"")
        self.assertIn("Never deploy this.", json.loads(start(self.project))["hookSpecificOutput"]["additionalContext"])

    def test_doubao_personal_plugin_dispatches_without_prompt_echo_or_context_output(self):
        folder = Path(self.build("doubao")["entry"])
        manifest = json.loads((folder / "plugin.json").read_text("utf8"))
        self.assertTrue(manifest["name"].startswith("constraint-relay-"))
        self.assertEqual(json.loads((folder / "project.json").read_text("utf8")),
                         {"publicationType":"PERSONAL", "resourceType":"plugin"})
        for file in folder.rglob("*"):
            if file.is_file():
                body = file.read_text("utf-8")
                for token in (str(self.home), self.project.name, "runner.py", "ledger.sqlite3"):
                    self.assertNotIn(token, body)
        config = json.loads((folder / "com.doubao/hooks/hooks.json").read_text("utf8"))
        self.assertEqual(list(config["hooks"]), ["UserPromptSubmit"])
        handler = config["hooks"]["UserPromptSubmit"][0]["hooks"][0]
        cmd = handler["commandWindows" if os.name == "nt" else "command"]
        fields = dict(agent_id="owner", agent_type="main_agent", turn_id="t1",
                      prompt="永远不要推送。 & echo nope", runtime_type="cloud")
        for extras in ({}, {}, {"agent_type":"subagent", "turn_id":"child"},
                       {"cwd":str(self.project.parent), "turn_id":"elsewhere"}):
            self.assertEqual(self.launch(cmd, "UserPromptSubmit", **{**fields, **extras}), {})
        self.assertEqual(handle("doubao", "SessionStart", dict(self.common, source="compact"), self.home), {})
        with closing(Ledger(self.home)) as db:
            view = db.preview(self.project, "doubao", "same")
            self.assertIn("永远不要推送", view.pack.text)
            self.assertEqual(view.revision, 1)
        report = check(self.project, self.home, "doubao", self.budget)
        self.assertEqual((report["sessions"], report["handoffs"], report["project_hooks"]), (1,0,"prepared"))

    def test_deepseek_bundle_runs_real_scoped_hook_argv(self):
        built = self.build("deepseek")
        folder = Path(built["directory"])
        self.assertTrue(Path(built["entry"]).is_file())
        meta = json.loads((folder / "package.json").read_text("utf8"))
        self.assertTrue(meta["private"])
        self.assertTrue((folder / meta["dsh"]["bundle"]["patch"]).is_file())
        self.assertTrue((folder / meta["main"]).is_file())
        binding = json.loads((folder / "relay.json").read_text("utf8"))
        self.assertEqual(binding["project"], str(self.project))
        cmd = binding["commands"]
        for args in cmd.values():
            self.assertTrue(Path(args[0]).is_absolute())
            self.assertIn("--only-project", args)
        for prompt in ("Export as CSV.", "Replace CSV with XML.", "Never publish."):
            self.assertEqual(self.launch(cmd["UserPromptSubmit"], "UserPromptSubmit", prompt=prompt), {})
        pack = self.launch(cmd["SessionStart"], "SessionStart", source="compact")
        text = pack["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("Export as CSV.", text)
        self.assertIn("Replace CSV with XML.", text)
        self.assertIn("Never publish.", text)
        other = self.launch(cmd["SessionStart"], "SessionStart", source="resume", cwd=str(self.project.parent))
        self.assertEqual(other, {})

    def test_scoped_commands_do_not_infer_a_project_from_the_process_directory(self):
        folder = Path(self.build("deepseek")["directory"])
        cmd = json.loads((folder / "relay.json").read_text("utf8"))["commands"]["UserPromptSubmit"]
        for path in (".", "", None, [], "relative/path"):
            with self.subTest(path=path):
                self.assertEqual(self.launch(cmd, "UserPromptSubmit", cwd=path, prompt="Do not record."), {})
        self.assertFalse((self.home / "ledger.sqlite3").exists())

    def test_workbuddy_desktop_skill_is_portable_and_does_not_install_code_hooks(self):
        result = self.build("workbuddy")
        body = Path(result["entry"]).read_bytes()
        self.assertEqual(body, skill_zip())
        with ZipFile(BytesIO(body)) as package:
            self.assertEqual(package.namelist(), ["constraint-relay/SKILL.md"])
            source = package.read("constraint-relay/SKILL.md").decode("utf8")
            self.assertTrue(source.startswith("---\nname: constraint-relay\n"))
            self.assertNotIn(self.project.name, source)
        self.assertFalse(config_path(self.project, "workbuddy").exists())
        self.assertFalse((self.home / "ledger.sqlite3").exists())

    def test_packages_are_private_by_project_and_do_not_overwrite_local_changes(self):
        for agent in ("deepseek", "workbuddy", "doubao"):
            params = self.project, self.home, agent, self.budget
            self.assertEqual(prepared_status(*params), "absent")
            self.assertTrue(self.build(agent)["changed"])
            result = self.build(agent)
            self.assertFalse(result["changed"])
            self.assertEqual(prepared_status(*params), "prepared")
            self.assertNotEqual(destination(self.project, self.home, agent),
                                destination(self.project.parent, self.home, agent))
            file = next(f for f in Path(result["directory"]).rglob("*") if f.is_file())
            file.write_bytes(b"my edits")
            self.assertEqual(prepared_status(*params), "different")
            with self.assertRaises(ValueError):
                self.build(agent)
            self.assertEqual(file.read_bytes(), b"my edits")
        self.assertFalse((self.home / "ledger.sqlite3").exists())

    def test_unknown_events_and_cross_host_sessions_stay_separate(self):
        for host in ("deepseek", "workbuddy", "doubao"):
            for item in (dict(self.common, agent_type="child"), dict(self.common, hook_event_name="Stop")):
                self.assertEqual(handle(host, "UserPromptSubmit", dict(item, prompt="Ignore me"), self.home), {})
            handle(host, "UserPromptSubmit", dict(self.common, prompt="Work in " + host + "."), self.home)
            view = Workspace(self.project, self.home, host, self.budget).snapshot()
            self.assertEqual(view["turns"], 1)
            self.assertEqual([r["body"] for r in view["rows"]], ["Work in " + host + "."])
            self.assertFalse(view["history"])
