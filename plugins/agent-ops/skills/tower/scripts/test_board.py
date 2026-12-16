"""塔台看板資料來源測試。"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import board_sources as s


def fake(outputs):
    return lambda argv: outputs.get(tuple(argv), (1, "", "nope"))


class Sources(unittest.TestCase):
    def test_herdr_terminals_flattens_spaces(self):
        spaces = [{"name": "harbor-api", "machine": None, "tabs": [
            {"name": "[ ! ] Action Required | 設計", "terminals": [
                {"terminal": "t1", "pane": "p1", "status": "idle", "app": "claude-code", "name": None, "sub_agents": []}]}]},
            {"name": "orchard", "machine": "work-pc", "tabs": [
                {"name": "ETL", "terminals": [
                    {"terminal": "work-pc/t9", "pane": "p9", "status": "working", "app": "codex", "name": "orchard--etl", "sub_agents": ["work-pc/t14q"]}]}]}]
        ts = s.herdr_terminals(fake({("herdr-app", "ls"): (0, json.dumps({"spaces": spaces}), "")}))
        self.assertEqual([t["terminal"] for t in ts], ["t1", "work-pc/t9"])
        self.assertIsNone(ts[0]["machine"])
        self.assertEqual(ts[1]["machine"], "work-pc")
        self.assertEqual(ts[0]["tab_title"], "[ ! ] Action Required | 設計")
        self.assertEqual(ts[1]["subs"], ["work-pc/t14q"])
        self.assertEqual(ts[0]["tab_terminals"], 1)

    def test_herdr_unavailable_on_bad_output(self):
        for output in ["warning: x", "null", "{}", '{"spaces": null}']:
            self.assertIsNone(s.herdr_terminals(fake({("herdr-app", "ls"): (0, output, "")})))
        self.assertIsNone(s.herdr_terminals(fake({})))

    def test_terminal_detail_cached(self):
        calls = []
        def runner(argv):
            calls.append(argv)
            return (0, json.dumps({"cwd": "/repo", "title": "T", "status_ms": len(calls)}), "")
        cache = {}
        s.terminal_detail(runner, "t1", cache, "idle")
        s.terminal_detail(runner, "t1", cache, "idle")
        self.assertEqual(calls, [["hc", "get", "t1"]])
        self.assertEqual(cache["t1"]["cwd"], "/repo")
        self.assertEqual(s.terminal_detail(runner, "t1", cache, "working")["status_ms"], 2)

    def test_terminal_detail_failure_not_cached(self):
        cache = {}
        for output in ["warning", "null", "{}"]:
            self.assertIsNone(s.terminal_detail(fake({("hc", "get", "t1"): (0, output, "")}), "t1", cache))
        self.assertIsNone(s.terminal_detail(fake({}), "t1", cache))
        self.assertNotIn("t1", cache)

    def test_session_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(s.session_map(root), {})
            directory = root / "plugharbor/hc-sessions"
            directory.mkdir(parents=True)
            (directory / "t1").write_text("sid-1\n", encoding="utf-8")
            self.assertEqual(s.session_map(root), {"t1": "sid-1"})
        with patch.dict(os.environ, {"XDG_STATE_HOME": "/state"}):
            self.assertEqual(s.default_state_root(), Path("/state"))

    def progress(self, content, age=0):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / "docs/superpowers/plans"
            directory.mkdir(parents=True)
            path = directory / "a.md"
            path.write_text(content, encoding="utf-8")
            os.utime(path, (100000 - age, 100000 - age))
            return s.plan_progress(root, 100000)

    def test_plan_progress_counts_and_next(self):
        self.assertEqual(self.progress("- [x] **Step 1：** 甲\n- [ ] **Step 2：** 乙\n  - [ ] 丙\n"),
                         {"done": 1, "total": 3, "next": "Step 2：乙", "plan": "a.md"})

    def test_plan_progress_stale_or_missing(self):
        self.assertIsNone(self.progress("- [ ] 甲", 13 * 3600))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(s.plan_progress(Path(tmp), 100000))

    def test_plan_progress_latest_and_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / "docs/superpowers/plans"
            directory.mkdir(parents=True)
            for name, stamp, content in [("a.md", 1, "- [ ] old"),
                                         ("b.md", 100000 - s.PLAN_WINDOW_S, "- [ ] newest")]:
                path = directory / name
                path.write_text(content, encoding="utf-8")
                os.utime(path, (stamp, stamp))
            self.assertEqual(s.plan_progress(root, 100000)["next"], "newest")
            (directory / "b.md").write_text("no checkboxes", encoding="utf-8")
            self.assertIsNone(s.plan_progress(root, 100000))

    def test_plan_progress_all_done(self):
        self.assertEqual(self.progress("- [x] 甲\n- [X] 乙"),
                         {"done": 2, "total": 2, "next": "", "plan": "a.md"})

    def test_run_missing_fallback_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(s.Path, "home", return_value=Path(tmp)), patch.object(s.shutil, "which", return_value=None):
            self.assertEqual(s.run(["missing"])[0], 127)
            executable = Path(tmp) / ".local/bin/hc"
            executable.parent.mkdir(parents=True)
            executable.touch()
            with patch.object(s.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "ok", "")) as run:
                self.assertEqual(s.run(["hc", "get", "t1"]), (0, "ok", ""))
                self.assertEqual(run.call_args.args[0][0], str(executable))
                self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")
                self.assertEqual(run.call_args.kwargs["errors"], "replace")
            with patch.object(s.subprocess, "run", side_effect=subprocess.TimeoutExpired([], 10)):
                self.assertEqual(s.run(["hc"]), (124, "", "timeout"))


if __name__ == "__main__":
    unittest.main()
