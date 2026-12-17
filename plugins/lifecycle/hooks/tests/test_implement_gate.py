"""implement-gate 測試：有 lifecycle.yml 的 repo 寫計畫檔沒指到 after.md 就擋；其他寫入與壞輸入一律放行。"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "implement-gate.py"
AFTER = HOOK.parents[1] / "skills" / "implement" / "references" / "after.md"


class ImplementGate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name) / "repo"
        (self.repo / ".git").mkdir(parents=True)
        (self.repo / ".plugharbor").mkdir()
        (self.repo / ".plugharbor" / "lifecycle.yml").write_text("spec:\n  dir: docs\n", encoding="utf-8")
        self.plan = self.repo / "docs" / "superpowers" / "plans" / "2026-01-01-x.md"

    def tearDown(self):
        self._tmp.cleanup()

    def run_hook(self, path=None, content="# 計畫\n", tool="Write", cwd=None, stdin=None):
        payload = {"tool_name": tool, "tool_input": {"file_path": str(path or self.plan), "content": content},
                   "cwd": str(cwd or self.repo)}
        data = stdin if stdin is not None else json.dumps(payload)
        p = subprocess.run([sys.executable, str(HOOK)], input=data.encode(), capture_output=True)
        self.assertEqual(p.returncode, 0)
        return p.stdout.decode().strip()

    def test_plan_without_after_denied_with_real_path(self):
        out = json.loads(self.run_hook())["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(AFTER.as_posix(), out["permissionDecisionReason"])
        self.assertTrue(AFTER.is_file())

    def test_denied_every_time(self):
        self.assertIn("deny", self.run_hook())
        self.assertIn("deny", self.run_hook())

    def test_plan_with_after_allowed(self):
        self.assertEqual(self.run_hook(content="Task 9：照 /x/references/after.md 做"), "")

    def test_relative_path_resolved_from_cwd(self):
        self.assertIn("deny", self.run_hook(path="docs/superpowers/plans/a.md"))

    def test_other_files_allowed(self):
        for path in (self.repo / "docs" / "superpowers" / "specs" / "a.md", self.repo / "README.md",
                     self.repo / "docs" / "superpowers" / "plans" / "a.txt"):
            with self.subTest(path=path.name):
                self.assertEqual(self.run_hook(path=path), "")

    def test_edit_and_skill_tools_allowed(self):
        self.assertEqual(self.run_hook(tool="Edit"), "")
        self.assertEqual(self.run_hook(tool="Skill"), "")

    def test_no_lifecycle_config_allowed(self):
        (self.repo / ".plugharbor" / "lifecycle.yml").unlink()
        self.assertEqual(self.run_hook(), "")

    def test_root_follows_file_not_cwd(self):
        outside = Path(self._tmp.name)
        self.assertIn("deny", self.run_hook(cwd=outside))
        self.assertEqual(self.run_hook(path=outside / "docs" / "superpowers" / "plans" / "a.md"), "")

    def test_bad_input_fail_open(self):
        self.assertEqual(self.run_hook(stdin="not json"), "")
        self.assertEqual(self.run_hook(content=None), "")


if __name__ == "__main__":
    unittest.main()
