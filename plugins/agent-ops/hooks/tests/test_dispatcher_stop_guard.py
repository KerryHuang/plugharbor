"""dispatcher-stop-guard 測試：自己開的 worker pane 做完沒關、本回合又沒提到時擋一次；其他一律放行（fail-open）。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "dispatcher-stop-guard.py"
HOOKS_JSON = Path(__file__).resolve().parents[1] / "hooks.json"
ME = "t101"


def terminal(address, parent=ME, status="done", state="live", name=None):
    t = {"address": address, "agent": "claude-code", "state": state, "turn": 3}
    if parent:
        t["parent"] = parent
    if status:
        t["status"] = status
    if name:
        t["name"] = name
    return t


class DispatcherStopGuard(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def fake_hc(self, terminals=None, raw=None, exit_code=0):
        """在暫存目錄放一支假 hc，印出指定 JSON；回傳 PATH 前綴目錄。"""
        out = raw if raw is not None else json.dumps({"terminals": terminals or []})
        (self.dir / "hc.json").write_text(out, encoding="utf-8")
        if sys.platform == "win32":
            (self.dir / "hc.cmd").write_text(f'@echo off\r\ntype "{self.dir / "hc.json"}"\r\nexit /b {exit_code}\r\n')
        else:
            p = self.dir / "hc"
            p.write_text(f'#!/bin/sh\ncat "{self.dir / "hc.json"}"\nexit {exit_code}\n')
            p.chmod(0o755)

    def run_hook(self, reply="", me=ME, payload=None, path=True):
        env = {k: v for k, v in os.environ.items() if k not in ("HC_TERMINAL_ID", "AGENT_DISPATCH_RESULT")}
        if me:
            env["HC_TERMINAL_ID"] = me
        env["PATH"] = str(self.dir) + (os.pathsep + env.get("PATH", "") if path else "")
        stdin = json.dumps(payload if payload is not None else {"hook_event_name": "Stop", "last_assistant_message": reply})
        p = subprocess.run([sys.executable, str(HOOK)], input=stdin.encode("utf-8"), capture_output=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        return p.stdout.decode("utf-8").strip()

    def test_done_child_not_mentioned_blocks(self):
        self.fake_hc([terminal("t123", name="dev-db-220b")])
        out = json.loads(self.run_hook("全部完成"))
        self.assertEqual(out["decision"], "block")
        self.assertIn("t123", out["reason"])
        self.assertIn("dev-db-220b", out["reason"])
        self.assertIn("AskUserQuestion", out["reason"])

    def test_idle_child_blocks(self):
        self.fake_hc([terminal("t130", status="idle")])
        self.assertEqual(json.loads(self.run_hook("好了"))["decision"], "block")

    def test_mentioned_by_address_passes(self):
        self.fake_hc([terminal("t123")])
        self.assertEqual(self.run_hook("t123 做完了，等你決定要不要關"), "")

    def test_mentioned_by_name_passes(self):
        self.fake_hc([terminal("t123", name="dev-db-220b")])
        self.assertEqual(self.run_hook("dev-db-220b 還在等回答"), "")

    def test_only_unmentioned_listed(self):
        self.fake_hc([terminal("t123"), terminal("t130")])
        out = json.loads(self.run_hook("t123 已處理"))
        self.assertIn("t130", out["reason"])
        self.assertNotIn("t123", out["reason"])

    def test_working_child_passes(self):
        self.fake_hc([terminal("t128", status="working")])
        self.assertEqual(self.run_hook("好了"), "")

    def test_child_without_status_passes(self):
        self.fake_hc([terminal("t124", status=None)])
        self.assertEqual(self.run_hook("好了"), "")

    def test_not_my_child_passes(self):
        self.fake_hc([terminal("t123", parent="t999"), terminal("t11k", parent=None)])
        self.assertEqual(self.run_hook("好了"), "")

    def test_finished_child_passes(self):
        self.fake_hc([terminal("t123", state="exited")])
        self.assertEqual(self.run_hook("好了"), "")

    def test_stop_hook_active_passes(self):
        self.fake_hc([terminal("t123")])
        self.assertEqual(self.run_hook(payload={"stop_hook_active": True, "last_assistant_message": "x"}), "")

    def test_not_in_herdr_passes(self):
        self.fake_hc([terminal("t123")])
        self.assertEqual(self.run_hook("好了", me=None), "")

    def test_reply_from_transcript_when_no_last_message(self):
        self.fake_hc([terminal("t123")])
        tp = self.dir / "t.jsonl"
        rec = {"message": {"role": "assistant", "content": [{"type": "text", "text": "t123 待處理"}]}}
        tp.write_text(json.dumps(rec) + "\n", encoding="utf-8")
        self.assertEqual(self.run_hook(payload={"transcript_path": str(tp)}), "")
        self.assertEqual(json.loads(self.run_hook(payload={}))["decision"], "block")

    def test_hc_missing_passes(self):
        self.assertEqual(self.run_hook("好了", path=False), "")

    def test_hc_failure_or_bad_json_passes(self):
        self.fake_hc(raw="not json")
        self.assertEqual(self.run_hook("好了"), "")
        self.fake_hc(terminals=[terminal("t123")], exit_code=1)
        self.assertEqual(self.run_hook("好了"), "")

    def test_bad_stdin_passes(self):
        self.fake_hc([terminal("t123")])
        env = dict(os.environ, HC_TERMINAL_ID=ME, PATH=str(self.dir) + os.pathsep + os.environ.get("PATH", ""))
        p = subprocess.run([sys.executable, str(HOOK)], input=b"not json", capture_output=True, env=env)
        self.assertEqual((p.returncode, p.stdout), (0, b""))

    def test_registered_on_stop(self):
        hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]["Stop"]
        commands = [h["command"] for entry in hooks for h in entry["hooks"]]
        self.assertTrue(any("dispatcher-stop-guard.py" in c for c in commands))


if __name__ == "__main__":
    unittest.main()
