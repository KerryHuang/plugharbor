#!/usr/bin/env python3
"""deps_bootstrap.py 的測試。執行：python3 test_deps_bootstrap.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import deps_bootstrap as db


def make_plugin(base: Path, name: str = "lifecycle") -> Path:
    root = base / "p"
    (root / ".claude-plugin").mkdir(parents=True)
    (root / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": name}), encoding="utf-8")
    (root / "scripts").mkdir()
    return root


class TmpCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()

    def patch(self, *args, **kwargs):
        patcher = mock.patch.object(*args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def env(self, **values):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in ("XDG_DATA_HOME", "LOCALAPPDATA", "PLUGHARBOR_DEPS_REEXEC"):
            os.environ.pop(key, None)
        os.environ.update(values)


class VenvDir(TmpCase):
    def test_xdg(self):
        self.env(XDG_DATA_HOME="/x")
        self.patch(sys, "platform", "darwin")
        self.assertEqual(db.venv_dir("lifecycle"), Path("/x/plugharbor/venv/lifecycle"))
        self.assertEqual(db.venv_python("lifecycle"),
                         Path("/x/plugharbor/venv/lifecycle/bin/python"))

    def test_default_home(self):
        self.env()
        self.patch(sys, "platform", "darwin")
        self.assertEqual(db.venv_dir("lifecycle"),
                         Path.home() / ".local/share/plugharbor/venv/lifecycle")

    def test_win32(self):
        self.env(LOCALAPPDATA="C:\\L")
        self.patch(sys, "platform", "win32")
        self.assertEqual(db.venv_dir("lifecycle"),
                         Path("C:\\L") / "plugharbor" / "venv" / "lifecycle")
        self.assertEqual(db.venv_python("lifecycle").parts[-2:], ("Scripts", "python.exe"))


class PluginRoot(TmpCase):
    def test_finds_root_and_name(self):
        root = make_plugin(self.tmp)
        start = root / "skills" / "x" / "scripts"
        start.mkdir(parents=True)
        self.assertEqual(db.plugin_root(start), root)
        self.assertEqual(db.plugin_name(root), "lifecycle")

    def test_missing_raises(self):
        with self.assertRaises(FileNotFoundError):
            db.plugin_root(self.tmp)


class Reexec(TmpCase):
    """patch os.execv／subprocess.run，斷言有沒有 re-exec。"""

    def setUp(self):
        super().setUp()
        self.env(XDG_DATA_HOME=str(self.tmp / "data"))
        self.patch(sys, "platform", "darwin")
        self.root = make_plugin(self.tmp)
        self.script = self.root / "scripts" / "config.py"
        self.script.write_text("", encoding="utf-8")
        self.execv = self.patch(os, "execv")
        self.run_ = self.patch(subprocess, "run")

    def make_venv_python(self) -> Path:
        vp = db.venv_python("lifecycle")
        vp.parent.mkdir(parents=True)
        vp.write_text("", encoding="utf-8")
        return vp

    def call(self, argv0: Path, *args: str):
        self.patch(sys, "argv", [str(argv0), *args])
        db.reexec_in_venv(str(self.script))

    def assert_noop(self):
        self.execv.assert_not_called()
        self.run_.assert_not_called()

    def test_noop_when_argv0_outside_plugin(self):
        self.make_venv_python()
        outside = self.tmp / "other.py"
        outside.write_text("", encoding="utf-8")
        self.call(outside)
        self.assert_noop()

    def test_noop_when_argv0_not_py(self):
        self.make_venv_python()
        self.call(self.root / "scripts" / "tool")
        self.assert_noop()

    def test_noop_for_test_file(self):
        self.make_venv_python()
        self.call(self.root / "scripts" / "test_x.py")
        self.assert_noop()

    def test_noop_when_guard_set(self):
        self.make_venv_python()
        os.environ["PLUGHARBOR_DEPS_REEXEC"] = "1"
        self.call(self.script)
        self.assert_noop()

    def test_noop_without_venv(self):
        self.call(self.script)
        self.assert_noop()

    def test_noop_when_already_in_venv(self):
        self.make_venv_python()
        self.patch(sys, "prefix", str(db.venv_dir("lifecycle")))
        self.call(self.script)
        self.assert_noop()

    def test_execs_into_venv(self):
        vp = str(self.make_venv_python())
        self.call(self.script, "get", "x")
        self.execv.assert_called_once_with(vp, [vp, str(self.script), "get", "x"])
        self.assertEqual(os.environ["PLUGHARBOR_DEPS_REEXEC"], "1")

    def test_win32_propagates_rc(self):
        self.patch(sys, "platform", "win32")
        os.environ["LOCALAPPDATA"] = str(self.tmp / "local")
        vp = str(self.make_venv_python())
        self.run_.return_value = subprocess.CompletedProcess([], 6)
        with self.assertRaises(SystemExit) as ctx:
            self.call(self.script, "get")
        self.assertEqual(ctx.exception.code, 6)
        self.run_.assert_called_once_with([vp, str(self.script), "get"])
        self.execv.assert_not_called()


class RealVenv(TmpCase):
    @unittest.skipIf(sys.platform == "win32", "venv 的 python 在 Windows 不是 symlink")
    def test_symlinked_venv_python_still_reexecs(self):
        data = self.tmp / "data"
        self.env(XDG_DATA_HOME=str(data))
        venv = data / "plugharbor" / "venv" / "lifecycle"
        subprocess.run([sys.executable, "-m", "venv", "--symlinks", "--without-pip", str(venv)],
                       check=True)
        root = make_plugin(self.tmp)
        shutil.copy(HERE / "deps_bootstrap.py", root / "scripts")
        script = root / "scripts" / "show_prefix.py"
        script.write_text(
            "import sys\n"
            "import deps_bootstrap\n"
            "deps_bootstrap.reexec_in_venv(__file__)\n"
            "print(sys.prefix)\n", encoding="utf-8")
        proc = subprocess.run([sys.executable, str(script)],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(Path(proc.stdout.strip()).resolve(), venv.resolve())


if __name__ == "__main__":
    unittest.main()
