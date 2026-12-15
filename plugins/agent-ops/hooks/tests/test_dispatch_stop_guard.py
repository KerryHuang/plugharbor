"""dispatch-stop-guard 測試：只管被派出的 worker（有 AGENT_DISPATCH_RESULT）；結果檔沒寫就擋 Stop，其他一律放行。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "dispatch-stop-guard.py"
HOOKS_JSON = Path(__file__).resolve().parents[1] / "hooks.json"


class DispatchStopGuard(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.result = Path(self._tmp.name) / "result.md"

    def tearDown(self):
        self._tmp.cleanup()

    def run_hook(self, stdin='{"hook_event_name": "Stop"}', result=True, interactive=False):
        env = {k: v for k, v in os.environ.items() if k not in ("AGENT_DISPATCH_RESULT", "AGENT_DISPATCH_INTERACTIVE", "ORCA_TERMINAL_HANDLE")}
        if result:
            env["AGENT_DISPATCH_RESULT"] = str(self.result)
        if interactive:
            env["AGENT_DISPATCH_INTERACTIVE"] = "1"
        p = subprocess.run([sys.executable, str(HOOK)], input=stdin.encode("utf-8"), capture_output=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        return p.stdout.decode("utf-8").strip()

    def run_orca(self, record=True, stdin="{}"):
        """Orca 喚醒的分頁沒有環境變數，靠狀態目錄的 wake/by-pane/<handle>.json。"""
        state = Path(self._tmp.name) / "state"
        if record:
            d = state / "wake" / "by-pane"
            d.mkdir(parents=True, exist_ok=True)
            (d / "term_a.json").write_text(json.dumps({"depth": 1, "done": str(self.result)}), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AGENT_DISPATCH_", "HC_", "HERDR_"))}
        env.update(AGENT_TEAM_DIR=str(state), ORCA_TERMINAL_HANDLE="term_a")
        p = subprocess.run([sys.executable, str(HOOK)], input=stdin.encode("utf-8"), capture_output=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        return p.stdout.decode("utf-8").strip()

    def test_orca_pane_record_blocks_until_result(self):
        out = json.loads(self.run_orca())
        self.assertEqual(out["decision"], "block")
        self.assertIn(str(self.result), out["reason"])
        self.assertIn("不要寫結果檔", out["reason"])
        self.result.write_text("完成", encoding="utf-8")
        self.assertEqual(self.run_orca(), "")

    def test_orca_without_record_passes(self):
        self.assertEqual(self.run_orca(record=False), "")

    def test_not_a_worker_passes(self):
        self.assertEqual(self.run_hook(result=False), "")

    def test_missing_result_blocks(self):
        out = json.loads(self.run_hook())
        self.assertEqual(out["decision"], "block")
        self.assertIn(str(self.result), out["reason"])

    def test_background_reason_does_not_offer_skip(self):
        self.assertNotIn("再結束一次", json.loads(self.run_hook())["reason"])

    def test_interactive_missing_result_blocks_with_way_out(self):
        out = json.loads(self.run_hook(interactive=True))
        self.assertEqual(out["decision"], "block")
        self.assertIn(str(self.result), out["reason"])
        self.assertIn("不要寫結果檔", out["reason"])

    def test_interactive_second_stop_passes(self):
        self.assertEqual(self.run_hook('{"stop_hook_active": true}', interactive=True), "")

    def test_interactive_result_written_passes(self):
        self.result.write_text("完成", encoding="utf-8")
        self.assertEqual(self.run_hook(interactive=True), "")

    def test_interactive_without_result_var_passes(self):
        self.assertEqual(self.run_hook(result=False, interactive=True), "")

    def test_result_written_passes(self):
        self.result.write_text("完成", encoding="utf-8")
        self.assertEqual(self.run_hook(), "")

    def test_stop_hook_active_passes(self):
        self.assertEqual(self.run_hook('{"hook_event_name": "Stop", "stop_hook_active": true}'), "")

    def test_bad_stdin_passes(self):
        self.assertEqual(self.run_hook("not json"), "")

    def waiting(self, task_type=None, cron=False, **kw):
        payload = {"hook_event_name": "Stop", "stop_hook_active": False,
                   "background_tasks": [{"id": "t1", "type": task_type, "status": "running"}] if task_type else [],
                   "session_crons": [{"id": "c1", "recurring": False}] if cron else []}
        return self.run_hook(json.dumps(payload), **kw)

    def test_running_subagent_passes(self):
        self.assertEqual(self.waiting("subagent"), "")
        self.assertEqual(self.waiting("subagent", interactive=True), "")

    def test_interactive_waiting_shell_monitor_or_cron_passes(self):
        self.assertEqual(self.waiting("shell", interactive=True), "")
        self.assertEqual(self.waiting("monitor", interactive=True), "")
        self.assertEqual(self.waiting(cron=True, interactive=True), "")

    def test_background_shell_still_blocks_headless(self):
        # claude -p 回覆完就砍掉背景 shell，不會再叫醒它
        self.assertEqual(json.loads(self.waiting("shell"))["decision"], "block")
        self.assertEqual(json.loads(self.waiting(cron=True))["decision"], "block")

    def test_nothing_in_flight_blocks(self):
        self.assertEqual(json.loads(self.waiting())["decision"], "block")

    def test_registered_on_stop(self):
        hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]["Stop"]
        commands = [h["command"] for entry in hooks for h in entry["hooks"]]
        self.assertTrue(any("dispatch-stop-guard.py" in c for c in commands))


if __name__ == "__main__":
    unittest.main()
