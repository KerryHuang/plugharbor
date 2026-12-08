"""agent-ops 的 guard.py 只讀自己的 herdr guards：user 層的 git 紅線留給 guardrails，不在這裡重複評估。"""
import json
import os
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "guard.py"
PLUGIN = HOOK.parents[1]

USER_GUARD = (
    "---\ntool: Bash\npattern: 'git\\s+add\\s+-A'\naction: deny\nevidence: 測試用 user 層 guard\n---\n說明\n"
)


def decide(tmp_path, command):
    home = tmp_path / "home"
    (home / ".claude" / "guards").mkdir(parents=True, exist_ok=True)
    (home / ".claude" / "guards" / "user-git-add.md").write_text(USER_GUARD, encoding="utf-8")
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "CLAUDE_PLUGIN_ROOT": str(PLUGIN),
           "CLAUDE_PROJECT_DIR": str(tmp_path / "project")}
    r = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, encoding="utf-8", env=env,
                       input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout else None


def test_agent_ops_guard_only_reads_herdr(tmp_path):
    assert decide(tmp_path, "git add -A") is None
    assert decide(tmp_path, "herdr tab create --cwd /w --no-focus") == "ask"
