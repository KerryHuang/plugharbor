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

    def model_rc(self, **env):
        cmd = shlex.split(item("whisper 模型（影音轉錄）")["check"])
        cmd[0] = sys.executable
        return subprocess.run(cmd, env={**self.env, **env}, capture_output=True).returncode

    def test_model_check_looks_at_the_selected_model(self):
        self.assertEqual(self.model_rc(), 1)
        snap = self.tmp / "hub" / "models--Systran--faster-whisper-base" / "snapshots" / "abc"
        snap.mkdir(parents=True)
        (snap / "model.bin").write_bytes(b"x")
        self.assertEqual(self.model_rc(), 0)
        self.assertEqual(self.model_rc(GRAPHIFY_WHISPER_MODEL="small"), 1)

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
