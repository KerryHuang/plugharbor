import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "graphify"
DOCS = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
VAR = "${GRAPHIFY_PYTHON:-python}"


def commands():
    """code block 裡以直譯器變數開頭（含前置 VAR=值）的指令行。"""
    for doc in DOCS:
        for block in re.findall(r"```bash\n(.*?)```", doc.read_text(encoding="utf-8"), re.S):
            for line in block.splitlines():
                if re.match(r'(?:\w+=\S+ )*"?\$\{GRAPHIFY_PYTHON', line):
                    yield doc.name, line


class Quoting(unittest.TestCase):
    def test_every_interpreter_call_is_quoted(self):
        self.assertEqual([c for c in commands() if '"%s"' % VAR not in c[1]], [])

    @unittest.skipIf(sys.platform == "win32", "用 shell 假執行檔")
    def test_path_with_space_runs(self):
        line = next(l for _, l in commands() if "hook status" in l)
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "Test User" / "python"
            exe.parent.mkdir()
            exe.write_text('#!/bin/sh\necho "$@"\n', encoding="utf-8")
            exe.chmod(0o755)
            r = subprocess.run(["/bin/bash", "-c", line], env={**os.environ, "GRAPHIFY_PYTHON": str(exe)},
                               capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "-m graphify hook status"), r.stderr)

    def test_docs_say_to_keep_quotes(self):
        self.assertIn("保留引號", DOCS[0].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
