import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = (Path(__file__).resolve().parents[1] / "SKILL.md").read_text(encoding="utf-8")


class PickInterpreter(unittest.TestCase):
    """Windows 的 python3 可能不存在或是商店空殼：要實跑過才用，preflight 與後續腳本沿用同一支。"""

    def pick_block(self):
        blocks = [b for b in re.findall(r"```bash\n(.*?)```", SKILL, re.S) if 'for p in python3 python; do' in b]
        self.assertEqual(len(blocks), 1, "SKILL.md 要有一段挑直譯器的指令")
        return blocks[0]

    def run_block(self, **stubs):
        with tempfile.TemporaryDirectory() as d:
            for name, code in stubs.items():
                exe = Path(d) / name
                exe.write_text("#!/bin/sh\nexit %d\n" % code, encoding="utf-8")
                exe.chmod(0o755)
            r = subprocess.run(["/bin/bash", "-c", self.pick_block()], env={"PATH": d}, capture_output=True, text=True)
        return r.stdout.strip()

    @unittest.skipIf(sys.platform == "win32", "用 shell 假執行檔")
    def test_skips_broken_python3(self):
        self.assertEqual(self.run_block(python3=9, python=0), "python")
        self.assertEqual(self.run_block(python=0), "python")
        self.assertEqual(self.run_block(python3=0, python=0), "python3")
        self.assertEqual(self.run_block(python3=9), "")

    def test_picked_before_preflight_and_reused(self):
        self.assertLess(SKILL.index("for p in python3 python; do"), SKILL.index("scripts/ensure-deps.py"))
        self.assertIn("相依檢查那行的 `python3` 換成 `<PY>`", SKILL)
        # 固定句型之外，不得再寫死 python3 執行本 plugin 的腳本
        self.assertEqual(re.findall(r"python3 \$\{CLAUDE_PLUGIN_ROOT\}/skills/", SKILL), [])


class PickByPackages(unittest.TestCase):
    """venv 存在不代表裝齊：用整組 import 檢查通過的那支。"""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import pick_python
        self.pick = pick_python.pick
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def python(self, name, ok):
        exe = self.tmp / name
        exe.write_text("#!/bin/sh\nexit %d\n" % (0 if ok else 1), encoding="utf-8")
        exe.chmod(0o755)
        return str(exe)

    @unittest.skipIf(sys.platform == "win32", "用 shell 假執行檔")
    def test_first_candidate_passing_the_check_wins(self):
        good, bad, missing = self.python("good", True), self.python("bad", False), str(self.tmp / "none")
        self.assertEqual(self.pick("import x", [good, bad]), good)
        self.assertEqual(self.pick("import x", [bad, good]), good)
        self.assertEqual(self.pick("import x", [missing, good]), good)
        self.assertIsNone(self.pick("import x", [bad, missing]))

    def test_skill_uses_it_after_preflight(self):
        self.assertLess(SKILL.index("scripts/ensure-deps.py"), SKILL.index("scripts/pick_python.py"))
        self.assertNotIn("preflight 有印 `venv python: <路徑>` 就改用那支", SKILL)


if __name__ == "__main__":
    unittest.main()
