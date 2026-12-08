import contextlib
import importlib.util
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "graphify"
SCRIPT = SKILL / "scripts" / "video_preflight.py"
PIPELINE = (SKILL / "references" / "pipeline.md").read_text(encoding="utf-8")
PACKAGES, MODEL = "影音轉錄套件", "whisper 模型（影音轉錄）"


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def video_deps():
    return json.loads((SKILL / "video-deps.json").read_text(encoding="utf-8"))


def item(name):
    return next(d for d in video_deps()["deps"] if d["name"] == name)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GRAPHIFY_", "HF_"))}


class Declaration(Base):
    def test_first_step_preflight_has_no_video_items(self):
        deps = json.loads((SKILL / "deps.json").read_text(encoding="utf-8"))["deps"]
        self.assertEqual([d["name"] for d in deps], ["graphifyy"])

    def test_tiers_and_schema(self):
        self.assertEqual(load(ROOT / "scripts" / "ensure-deps.py").schema_errors(video_deps(), ROOT), [])
        for name, kind, tier in ((PACKAGES, "python", "auto"), (MODEL, "model", "ask")):
            d = item(name)
            self.assertEqual((d["kind"], d["tier"], d["optional"]), (kind, tier, True), name)
            self.assertIn("跳過影音", d["fallback"])
        self.assertIn("av<17", shlex.split(item(PACKAGES)["install"]))

    def packages_rc(self, av="16.1.0", modules=("faster_whisper", "yt_dlp")):
        site = Path(tempfile.mkdtemp(dir=self.tmp))
        (site / "graphify").mkdir()
        (site / "graphify" / "__init__.py").write_text("", encoding="utf-8")
        (site / "graphify" / "transcribe.py").write_text("", encoding="utf-8")
        for name in modules:
            (site / (name + ".py")).write_text("", encoding="utf-8")
        (site / "av.py").write_text("__version__ = %r\n" % av, encoding="utf-8")
        return subprocess.run([sys.executable, "-S", "-c", item(PACKAGES)["check"]],
                              env={**self.env, "PYTHONPATH": str(site)}, cwd=str(site), capture_output=True).returncode

    def test_packages_check(self):
        self.assertEqual(self.packages_rc(), 0)
        self.assertNotEqual(self.packages_rc(modules=("faster_whisper",)), 0)
        self.assertNotEqual(self.packages_rc(av="19.0.2"), 0)  # faster-whisper 1.2.x 配 PyAV 17+ 解碼會炸


class ModelCheck(Base):
    def fake_upstream(self):
        """假的 faster_whisper.utils：照上游做名稱映射，只做離線查找。"""
        pkg = self.tmp / "fake" / "faster_whisper"
        pkg.mkdir(parents=True, exist_ok=True)
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "utils.py").write_text(
            "import os\n"
            "_MODELS = {'base': 'base', 'large': 'large-v3', 'turbo': 'large-v3-turbo'}\n"
            "def download_model(name, local_files_only=False):\n"
            "    assert local_files_only, '檢查不得連網下載'\n"
            "    path = os.path.join(os.environ['FAKE_CACHE'], _MODELS[name])\n"
            "    if not os.path.isdir(path):\n"
            "        raise FileNotFoundError(path)\n"
            "    return path\n", encoding="utf-8")
        return str(pkg.parent)

    def model_rc(self, **env):
        cmd = shlex.split(item(MODEL)["check"])
        cmd[0] = sys.executable
        env = {**self.env, "PYTHONPATH": self.fake_upstream(), "FAKE_CACHE": str(self.tmp / "cache"), **env}
        return subprocess.run(cmd, env=env, capture_output=True).returncode

    def cached(self, name):
        path = self.tmp / "cache" / name
        path.mkdir(parents=True)
        (path / "model.bin").write_bytes(b"x")
        return path

    def test_uses_upstream_name_resolution(self):
        self.assertNotEqual(self.model_rc(), 0)
        self.cached("base")
        self.assertEqual(self.model_rc(), 0)
        for alias, real in (("large", "large-v3"), ("turbo", "large-v3-turbo")):
            self.assertNotEqual(self.model_rc(GRAPHIFY_WHISPER_MODEL=alias), 0, alias)
            self.cached(real)
            self.assertEqual(self.model_rc(GRAPHIFY_WHISPER_MODEL=alias), 0, alias)

    def test_rejects_incomplete_snapshot_and_accepts_local_dir(self):
        (self.tmp / "cache" / "base").mkdir(parents=True)
        self.assertNotEqual(self.model_rc(), 0)
        local = self.cached("my-model")
        self.assertEqual(self.model_rc(GRAPHIFY_WHISPER_MODEL=str(local)), 0)


class Preflight(Base):
    """video_preflight.py 走 canonical 的安裝路徑，失敗只回報、不裝模型。"""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.tmp), "LOCALAPPDATA": str(self.tmp)})
        env.start()
        self.addCleanup(env.stop)
        self.script = load(SCRIPT)
        self.ed = self.script.load_ensure_deps()
        self.commands = []

    def run_main(self, packages_after_install=True, pip_ok=True, model_ok=True, argv=()):
        installed = []

        def fake_run(cmd, **kwargs):
            self.commands.append(cmd)
            code = cmd[-1]
            if "venv" in cmd[1:3]:
                return True, ""
            if "install" in cmd:
                installed.append(True)
                return pip_ok, "" if pip_ok else "exit 1\nNo matching distribution found"
            if "download_model" in code:
                return model_ok, "" if model_ok else "exit 1"
            ok = bool(installed) and pip_ok and packages_after_install
            return ok, "" if ok else "exit 1\nModuleNotFoundError"

        out = io.StringIO()
        with mock.patch.object(self.ed, "_run", fake_run), mock.patch.object(self.ed.shutil, "which", lambda n: None), \
                contextlib.redirect_stdout(out):
            code = self.script.main(list(argv), ed=self.ed)
        return code, out.getvalue()

    def test_installs_into_plugin_venv_with_pip_when_no_uv(self):
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        pip = next(c for c in self.commands if "install" in c)
        venv_python = str(self.ed.bootstrap.venv_python("graphify"))
        self.assertEqual(pip[:4], [venv_python, "-m", "pip", "install"])
        self.assertIn("faster-whisper", pip)
        self.assertIn("video python: ", out)

    def test_install_failure_reports_reason(self):
        code, out = self.run_main(pip_ok=False)
        self.assertEqual(code, 1)
        self.assertIn("No matching distribution found", out)
        self.assertIn("跳過影音", out)
        self.assertIn(str(self.ed.bootstrap.venv_dir("graphify")), out)
        self.assertFalse(any("download_model" in c[-1] for c in self.commands))

    def test_missing_model_asks(self):
        code, out = self.run_main(model_ok=False)
        self.assertEqual(code, 10, out)
        self.assertIn("video python: ", out)

    def test_check_only_installs_nothing(self):
        code, out = self.run_main(argv=["--check"])
        self.assertEqual(code, 1)
        self.assertFalse(any("install" in c for c in self.commands))


class Docs(unittest.TestCase):
    def test_gate_comes_before_transcription(self):
        step = PIPELINE[PIPELINE.index("### Step 2.5"):PIPELINE.index("### Step 3 ")]
        self.assertLess(step.index('"<py>" "<video_preflight>"'), step.index("transcribe_all"))
        self.assertIn('HF_HUB_OFFLINE=1 "<video-py>"', step)
        self.assertNotIn("uv pip install", step)
        self.assertIn("skills/graphify/scripts/video_preflight.py", (SKILL / "SKILL.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
