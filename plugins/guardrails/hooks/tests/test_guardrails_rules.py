"""guardrails 的 guard.py 擋 git 紅線（由 guardrails 自己的 guards/ 提供，不靠 user 層）。"""
import json
import os
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "guard.py"
PLUGIN = HOOK.parents[1]


def decide(tmp_path, command):
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "CLAUDE_PLUGIN_ROOT": str(PLUGIN),
           "CLAUDE_PROJECT_DIR": str(tmp_path / "project")}
    r = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, encoding="utf-8", env=env,
                       input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout else None


def test_blocks_git_add_all(tmp_path):
    assert decide(tmp_path, "git add -A") == "deny"


def test_guardrails_evaluates_user_layer(tmp_path):
    """對照 toolkit 的 .plugin-only：guardrails 不設標記檔，user 層 guard 要被評估。"""
    assert not (PLUGIN / "guards" / ".plugin-only").exists()
    home = tmp_path / "home"
    (home / ".claude" / "guards").mkdir(parents=True)
    (home / ".claude" / "guards" / "user-marker.md").write_text(
        "---\ntool: Bash\npattern: 'user-layer-marker'\naction: deny\nevidence: 測試用 user 層 guard\n---\n說明\n",
        encoding="utf-8")
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "CLAUDE_PLUGIN_ROOT": str(PLUGIN),
           "CLAUDE_PROJECT_DIR": str(tmp_path / "project")}
    r = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, encoding="utf-8", env=env,
                       input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "echo user-layer-marker"}}))
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] in ("deny", "ask")
