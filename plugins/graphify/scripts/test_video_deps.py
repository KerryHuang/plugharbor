import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "graphify"
DEPS = json.loads((SKILL / "deps.json").read_text(encoding="utf-8"))["deps"]
PIPELINE = (SKILL / "references" / "pipeline.md").read_text(encoding="utf-8")


def item(name):
    found = [d for d in DEPS if d["name"] == name]
    assert len(found) == 1, "deps.json 缺 %s" % name
    return found[0]


class VideoDeps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GRAPHIFY_", "HF_"))}
        self.env.update(HF_HUB_CACHE=str(self.tmp / "hub"), UV_TOOL_DIR=str(self.tmp / "no-tools"))

    def test_both_items_are_optional_and_ask(self):
        for name, kind in (("影音轉錄套件", "python"), ("whisper 模型（影音轉錄）", "model")):
            d = item(name)
            self.assertEqual((d["kind"], d["tier"], d["optional"]), (kind, "ask", True), name)
            self.assertIn("跳過影音", d["fallback"])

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
        cmd = shlex.split(item("whisper 模型（影音轉錄）")["check"])
        cmd[0] = sys.executable
        env = {**self.env, "PYTHONPATH": self.fake_upstream(), "FAKE_CACHE": str(self.tmp / "cache"), **env}
        return subprocess.run(cmd, env=env, capture_output=True).returncode

    def cached(self, name):
        path = self.tmp / "cache" / name
        path.mkdir(parents=True)
        (path / "model.bin").write_bytes(b"x")
        return path

    def test_model_check_uses_upstream_name_resolution(self):
        self.assertNotEqual(self.model_rc(), 0)
        self.cached("base")
        self.assertEqual(self.model_rc(), 0)
        for alias, real in (("large", "large-v3"), ("turbo", "large-v3-turbo")):
            self.assertNotEqual(self.model_rc(GRAPHIFY_WHISPER_MODEL=alias), 0, alias)
            self.cached(real)
            self.assertEqual(self.model_rc(GRAPHIFY_WHISPER_MODEL=alias), 0, alias)

    def test_model_check_rejects_incomplete_snapshot_and_accepts_local_dir(self):
        (self.tmp / "cache" / "base").mkdir(parents=True)
        self.assertNotEqual(self.model_rc(), 0)
        local = self.cached("my-model")
        self.assertEqual(self.model_rc(GRAPHIFY_WHISPER_MODEL=str(local)), 0)

    def packages_rc(self, *modules):
        site = self.tmp / ("site-" + "-".join(modules))
        site.mkdir()
        for name in modules:
            (site / (name + ".py")).write_text("", encoding="utf-8")
        return subprocess.run([sys.executable, "-S", "-c", item("影音轉錄套件")["check"]],
                              env={**self.env, "PYTHONPATH": str(site)}, cwd=str(site), capture_output=True).returncode

    def test_packages_check_needs_both_next_to_graphify(self):
        self.assertEqual(self.packages_rc("graphify", "faster_whisper", "yt_dlp"), 0)
        self.assertNotEqual(self.packages_rc("graphify"), 0)
        self.assertNotEqual(self.packages_rc("graphify", "faster_whisper"), 0)
        self.assertNotEqual(self.packages_rc("faster_whisper", "yt_dlp"), 0)

    def test_gate_comes_before_transcription_and_blocks_silent_download(self):
        step = PIPELINE[PIPELINE.index("### Step 2.5"):PIPELINE.index("### Step 3 ")]
        self.assertLess(step.index("相依處置"), step.index("transcribe_all"))
        self.assertIn('HF_HUB_OFFLINE=1 "${GRAPHIFY_PYTHON:-python}"', step)


if __name__ == "__main__":
    unittest.main()
