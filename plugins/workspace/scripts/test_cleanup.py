"""在拋棄式 repo 驗證清理結果，不碰使用者分支。"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def find_bash():
    """Windows 的裸 bash 會解析成 WSL（看不到 Windows 路徑），改用 Git for Windows 的 bash.exe。"""
    if sys.platform != "win32":
        return "bash"
    git = shutil.which("git")
    # git.exe 在 Git\\cmd 或 Git\\mingw64\\bin：往上找有 bin\\bash.exe 的那層
    for parent in Path(git).resolve().parents[:3] if git else ():
        if (parent / "bin/bash.exe").is_file():
            return str(parent / "bin/bash.exe")
    raise AssertionError("找不到 Git for Windows 的 bash.exe（git：%s）" % git)


class Cleanup(unittest.TestCase):
    def test_linked_tree_and_exact_refs(self):
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main"
            target = Path(tmp) / "另 一份"
            bash = find_bash()
            def git(*args):
                subprocess.run(["git", *args], cwd=main, check=True, capture_output=True)
            def check(*args):
                return subprocess.run([bash, ROOT / "scripts/check-cleanup.sh", *args],
                                      cwd=main, capture_output=True).returncode
            main.mkdir()
            self.assertEqual(check("tree", str(target)), 2)
            self.assertEqual(check("branch", "feat/a"), 2)
            git("init", "-b", "main")
            git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "--allow-empty", "-m", "test")
            git("worktree", "add", "-b", "feat/a", str(target))
            self.assertEqual(check("tree", "../另 一份"), 1)
            moved = Path(tmp) / "moved"
            target.rename(moved)
            self.assertEqual(check("tree", "../另 一份"), 1)
            moved.rename(target)
            git("worktree", "remove", str(target))
            self.assertEqual(check("tree", str(target)), 0)
            self.assertEqual(check("branch", "feat/a"), 1)
            git("branch", "feat/abc")
            git("update-ref", "refs/remotes/origin/feat/a", "HEAD")
            git("branch", "-d", "feat/a")
            self.assertEqual(check("branch", "feat/a"), 0)
            target.mkdir()
            self.assertEqual(check("tree", str(target)), 1)

    def test_skill_commands(self):
        for name in ("worktree", "triage-branch-cleanup"):
            body = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("check-cleanup.sh", body)
            self.assertNotIn("git branch --merged develop", body)
            self.assertNotIn('cd "$(git rev-parse --show-toplevel', body)


if __name__ == "__main__":
    unittest.main()
