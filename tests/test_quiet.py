"""Keep nudges passive. Do not turn uncertain text into a hard conflict."""
from contextlib import closing
import json
import os
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from constraint_relay.dashboard import Workspace
from constraint_relay.engine import Ledger


class QuietTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.home = self.project / "data"

    def replay(self, messages, budget=3600):
        session = uuid4().hex
        key = (self.project, "codex", session)
        with closing(Ledger(self.home)) as db:
            for msg in messages:
                db.record(*key, msg)
            db.restore_for_turn(*key, budget, "compact")
            return Workspace(self.project, self.home, "codex", budget).snapshot(session)

    def test_redirected_cli_is_utf8_even_with_legacy_stdio(self):
        project = self.project / "示例 project"
        project.mkdir()
        result = subprocess.check_output(
            [sys.executable, "-B", "-m", "constraint_relay", "--home", str(self.home),
             "install", "--project", str(project), "--agent", "codex", "--dry-run"],
            env=dict(os.environ, PYTHONIOENCODING="gbk"),
            cwd=Path(__file__).resolve().parents[1], timeout=10)
        self.assertIn("示例 project", json.loads(result.decode("utf8"))["config"])

    def test_automatic_annotation_requires_clear_opposition(self):
        for messages in (["全程不要推送。", "推送到测试分支。"], ["Never deploy.", "Deploy to staging."]):
            view = self.replay(messages)
            self.assertEqual(view["rows"][-1]["conflict_with_turn"], 1)
            self.assertIn('"possible_conflict_with_turn":1', view["brief"])
        for later in ("如何推送？", "如果能推送，先检查一下。", "推送方案有哪些？", "继续", "提交。", "Push notifications."):
            view = self.replay(["全程不要推送。", later])
            self.assertNotIn("possible_conflict", view["brief"])
        view = self.replay(["不要推送到生产。", "推送到测试分支。"])
        self.assertNotIn("possible_conflict", view["brief"])

    def test_full_bytes_is_replayable_and_does_not_change_receipts(self):
        view = self.replay(["全程不要上传。"] + [f"增加第 {i} 页的文档。" for i in range(28)], 900)
        full = view["coverage"]["full_bytes"]
        self.assertGreater(full, 900)
        latest = Workspace(self.project, self.home, "codex", 900).snapshot(view["current"], budget=full)
        self.assertEqual(latest["size"], full)
        self.assertEqual(latest["coverage"]["omitted"], 0)
        self.assertEqual(view["history"], latest["history"])

    def test_reported_done_is_not_replayed_as_new_work(self):
        for msg, done in (("编写安装说明。", "安装说明已经写好了，不用再做。"),
                          ("Write the guide.", "The guide is done.")):
            view = self.replay([msg, "Never deploy.", done, "Continue."])
            items = [json.loads(line) for line in view["brief"].splitlines() if line.startswith("{")]
            self.assertEqual([row["turn"] for row in items], [2, 3])
            self.assertEqual(items[-1]["user_reports_done_turn"], 1)
            self.assertEqual(view["rows"][0]["closed_by_user"], 3)
        view = self.replay(["开发登录页。", "开发登录页。", "登录页已经做完了。"])
        self.assertNotIn("user_reports_done_turn", view["brief"])
