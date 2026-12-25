"""Install the local marketplace and test a real manual compact in a throwaway home."""
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer

from codex_compact_lifecycle_probe import Runtime, WIRE, contexts
from constraint_relay.installer import bundle


class PluginHost(Runtime):
    def __init__(self, base, port):
        self.project, self.home = base / "project", base / "codex-home"
        self.project.mkdir()
        self.home.mkdir()
        env = dict(os.environ, CODEX_HOME=str(self.home), CONSTRAINT_RELAY_HOME=str(base / "state"))
        codex = os.environ.get("CODEX_BIN") or shutil.which("codex")
        if not codex:
            raise RuntimeError("Set CODEX_BIN or install the CLI")
        subprocess.run(["git", "init", str(self.project)], check=True, capture_output=True)
        config = ['model = "constraint-relay-test"', 'model_provider = "relay-local"',
                  '[features]', 'hooks = true', '[model_providers.relay-local]',
                  'name = "offline relay"', f'base_url = "http://127.0.0.1:{port}/v1"',
                  'wire_api = "responses"', 'requires_openai_auth = false',
                  '[projects.' + json.dumps(str(self.project)) + ']', 'trust_level = "trusted"']
        (self.home / "config.toml").write_text("\n".join(config) + "\n", encoding="utf-8")
        bundle(base / "market", self.project, base / "state", 3600)
        for args in (["marketplace", "add", str(base / "market")], ["add", "constraint-relay@relay-local"]):
            subprocess.run([codex, "plugin", *args], env=env, cwd=self.project,
                           capture_output=True, check=True, timeout=30)
        self.proc = subprocess.Popen([codex, "app-server", "--listen", "stdio://"], cwd=self.project,
                                     env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self.messages, self.errors, self.events, self.serial = queue.Queue(), [], [], 0
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def start(self):
        self.rpc("initialize", {"clientInfo": {"name": "relay_plugin_probe", "version": "1"},
                                "capabilities": {"experimentalApi": True}})
        self.send({"method": "initialized", "params": {}})
        data = self.rpc("hooks/list", {"cwds": [str(self.project)]})["data"]
        hooks = [h for row in data for h in row["hooks"] if "constraint-relay-v1" in h.get("command", "")]
        if len(hooks) != 2:
            raise RuntimeError(f"Expected two generated hooks. Found {len(hooks)}")
        # Only these two generated definitions, in the disposable home.
        trusts = {h["key"]: {"trusted_hash": h["currentHash"]} for h in hooks}
        self.rpc("config/batchWrite", {"edits": [{"keyPath": "hooks.state", "value": trusts,
                                                   "mergeStrategy": "upsert"}], "reloadUserConfig": True})
        started = self.rpc("thread/start", {"cwd": str(self.project), "model": "constraint-relay-test",
                                           "modelProvider": "relay-local", "sandbox": "read-only",
                                           "approvalPolicy": "never"})
        self.thread_id = started["thread"]["id"]


def main():
    WIRE.CAPTURED.clear()
    server = ThreadingHTTPServer(("127.0.0.1", 0), WIRE.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(prefix="relay-plugin-") as folder:
            runtime = PluginHost(Path(folder), server.server_port)
            try:
                runtime.start()
                for message in ["全程不要修改测试文件。", "添加订单筛选。", "导出格式使用 CSV。",
                                "把 CSV 改成 JSON。", "继续", "继续"]:
                    runtime.turn(message)
                runtime.compact()
                runtime.turn("继续")
                packs = contexts(WIRE.CAPTURED[-1])
                if len(packs) != 1 or not all(s in packs[0] for s in
                        ["全程不要修改测试文件", "添加订单筛选", "把 CSV 改成 JSON"]) or "导出格式使用 CSV" in packs[0]:
                    raise RuntimeError(f"Check failed. Found {len(packs)} pack(s)")
                print("PASS: installed plugin, one pack after compact, two goals/constraints and a revision.")
            finally:
                runtime.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
