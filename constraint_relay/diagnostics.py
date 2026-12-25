"""Check the local install without touching host trust or printing saved prompts."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from . import __version__
from .engine import project_key
from .hooks import handle
from .hosts import EVENTS, PROJECT_CONFIGS
from .installer import config_path, ours, plan


def check(project, home, agent, budget):
    if not project.is_dir():
        raise ValueError("Project directory does not exist.")
    with tempfile.TemporaryDirectory(prefix="relay-check-") as scratch:
        sample = dict(cwd=str(project.resolve()), session_id="diagnostic")
        store = Path(scratch)
        for i, prompt in enumerate(("Never deploy.", "Export as CSV.", "Replace CSV with XML.", "Continue.")):
            submit = "BeforeAgent" if agent == "gemini" else "UserPromptSubmit"
            handle(agent, submit, dict(sample, prompt=prompt, turn_id=str(i)), store, budget)
        if agent == "doubao":
            # A manual export is a preview. Do not fabricate a delivery for
            # an upstream event that does not allow additional context.
            from .engine import Ledger
            with closing(Ledger(store)) as db:
                block = db.preview(project, agent, sample["session_id"], budget).pack.text
        elif agent == "gemini":
            handle(agent, "PreCompress", dict(sample, trigger="manual"), store, budget)
            result = handle(agent, submit, dict(sample, prompt="Go on."), store, budget)
        else:
            result = handle(agent, "SessionStart", dict(sample, source="compact"), store, budget)
        if agent != "doubao":
            block = result.get("hookSpecificOutput", {}).get("additionalContext", "")
        if "Never deploy." not in block or "Replace CSV with XML." not in block or "Export as CSV." in block:
            raise ValueError("Isolated capture/restore self-test failed.")

    if agent in PROJECT_CONFIGS:
        target = config_path(project, agent)
        cfg = json.loads(target.read_text("utf-8-sig")) if target.exists() else {}
        _, _, changed = plan(project, agent, home, budget)
        counts = [sum(ours(group, agent, event) for group in cfg.get("hooks", {}).get(event, []))
                  for event in EVENTS[agent]]
        status = "absent" if not any(counts) else "different" if changed else "match"
    else:
        from .integrations import prepared_status
        status = prepared_status(project, home, agent, budget)
    report = dict(version=__version__, agent=agent, isolated_self_test="pass",
                  project_hooks=status, expected_budget=budget, sessions=0, handoffs=0,
                  host_trust="unknown", native_plugin="not_checked")
    db = (home / "ledger.sqlite3").resolve()
    if db.is_file():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            report["sessions"], report["handoffs"] = conn.execute("""
                SELECT COUNT(DISTINCT s.id), COUNT(d.id)
                FROM sessions s LEFT JOIN deliveries d ON d.session_id=s.id
                AND d.event IN ('resume','compact','SessionStart')
                WHERE s.project=? AND s.agent=?
                AND EXISTS(SELECT 1 FROM sources t WHERE t.session_id=s.id)""",
                (project_key(project), agent)).fetchone()
    if agent not in PROJECT_CONFIGS:
        report["next"] = {
            "prepared": "Verify the plugin in the host. This test cannot detect activation.",
            "different": "Check the generated folder, paths and budget before rebuilding.",
            "absent": f"Run prepare --agent {agent} in the project directory.",
        }[status]
        if agent == "doubao":
            report["next"] += " Capture only. Copy or export a handoff to resume."
        return report
    report["next"] = {
        "absent": "Using a native plugin? Check /hooks. Otherwise preview install with --dry-run.",
        "different": "Check the interpreter, --home and --budget. Review install --dry-run.",
        "match": "Check /hooks in the host. Submit a prompt and compact or resume the same session."
    }[status]
    if agent != "codex":
        report["next"] = ("Review host hooks, submit a prompt and resume the same session."
                          if status == "match" else "Review install --dry-run for this agent and project.")
    return report
