import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).parent
SCRIPT = HERE / "preflight.sh"


def find_bash():
    """Windows 的裸 bash 會解析成 WSL（看不到 Windows 路徑），改用 Git for Windows 的 bash.exe。"""
    if sys.platform != "win32":
        return shutil.which("bash")
    git = shutil.which("git")
    # git.exe 在 Git\\cmd 或 Git\\mingw64\\bin：往上找有 bin\\bash.exe 的那層
    for parent in pathlib.Path(git).resolve().parents[:3] if git else ():
        if (parent / "bin/bash.exe").is_file():
            return str(parent / "bin/bash.exe")
    return None


BASH = find_bash()


@unittest.skipUnless(BASH, "需要 bash（Windows 為 Git for Windows）")
class PreflightTest(unittest.TestCase):
    def run_pf(self, ws):
        return subprocess.run([BASH, str(SCRIPT), str(ws)], capture_output=True, text=True, encoding="utf-8")

    def test_old_delivery_flow_yml_asks_rename_not_rewrite(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t) / ".plugharbor"
            d.mkdir()
            (d / "delivery-flow.yml").write_text("qa:\n  environments: []\n", encoding="utf-8")
            r = self.run_pf(t)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("delivery-flow.yml", r.stdout)
            self.assertIn("改名", r.stdout)
            self.assertNotIn("會問你並代寫", r.stdout.split("qa.local.md")[0])


if __name__ == "__main__":
    unittest.main()
