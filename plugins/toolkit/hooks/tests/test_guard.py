"""guard hook 測試：每條 guard 都要證明能抓到它記錄的錯，且不誤擋常見的正常指令。

三層 guard：plugin 層（本 plugin 的 guards/）→ user 層（~/.claude/guards）→ 專案層（<專案>/.claude/guards），
同名檔由後讀的覆寫。測試一律用 tmp_path 組出三層，不碰真的 HOME。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[2]
HOOK = PLUGIN / "hooks" / "guard.py"

# 專案層的假規則：擋寫入內容裡的某個假字串
FAKE_RULE = (
    "---\ntool: Write, Edit, MultiEdit\npattern: 'FORBIDDEN_TOKEN'\naction: deny\n"
    "evidence: 測試用假規則\n---\n不要寫這個字串。\n"
)


def make_env(tmp: Path, *, plugin=True, project_files=None):
    """在 tmp 下建 home / project 目錄，回傳 subprocess 用的 env。"""
    home, project = tmp / "home", tmp / "project"
    (home / ".claude").mkdir(parents=True, exist_ok=True)
    (project / ".claude" / "guards").mkdir(parents=True, exist_ok=True)
    for name, text in (project_files or {}).items():
        (project / ".claude" / "guards" / name).write_bytes(text.encode("utf-8"))
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PLUGIN_ROOT"}
    env.update(HOME=str(home), USERPROFILE=str(home), CLAUDE_PROJECT_DIR=str(project))
    if plugin:
        env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN)
    return env


@pytest.fixture(scope="module")
def env():
    tmp = Path(tempfile.mkdtemp())
    e = make_env(tmp, project_files={"fake-token.md": FAKE_RULE})
    yield e
    shutil.rmtree(tmp)


def run(env, tool, **inp):
    r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"tool_name": tool, "tool_input": inp}),
                       capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
    assert "略過" not in r.stderr, r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout else None


@pytest.mark.parametrize("cmd", [
    "git add -A", "git add .", "git add --all", "cd repo && git add -A && git commit -m x",
    "git add src/a.ts .", "git status; git add -A",
    # git 前置參數（-C／-c／--git-dir 等）不能繞過
    "git -C D:/Repos/x add -A", 'git -C "C:/a b" add .', "git -C 'C:/a b' add --all",
    "git -c core.autocrlf=false add -A", "git --no-pager -C x add --all", "git --git-dir=.git --work-tree=. add -A",
    "cd r && git -C sub add -A --dry-run",
])
def test_git_add_all_denied(env, cmd):
    assert run(env, "Bash", command=cmd) == "deny"


@pytest.mark.parametrize("cmd", [
    "git add src/a.ts docs/tasks.md", "git add .claude/rules/x.md", "git add ./src/a.ts",
    "git commit -m 'docs: ban git add -A in rules'", "git status --short", "grep -n 'git add .' README.md",
    "git -C repo add src/a.ts", "git -C repo status --short", "git -c core.x=1 log -1",
])
def test_normal_commands_pass(env, cmd):
    assert run(env, "Bash", command=cmd) is None


@pytest.mark.parametrize("cmd", [
    "git push --force origin main", "git push -f origin feat/site", "git push --force-with-lease",
    "git reset --hard HEAD~1", "git clean -fd", "git clean -xdf", "git fetch && git reset --hard origin/main",
    "git -C repo reset --hard", "git -C repo push -f origin main", "git -c x=y clean -fd", "git --no-pager -C a push --force",
])
def test_destructive_asks(env, cmd):
    assert run(env, "Bash", command=cmd) == "ask"


@pytest.mark.parametrize("cmd", ["git push origin main feat/site", "git reset --soft HEAD~1", "git clean -n",
                                 "git reset HEAD file.ts"])
def test_safe_git_passes(env, cmd):
    assert run(env, "Bash", command=cmd) is None


def test_deny_wins_over_ask(env):
    assert run(env, "Bash", command="git add -A && git push -f") == "deny"


def test_project_rule_blocked_in_write_and_edit(env):
    assert run(env, "Write", file_path="x.py", content="X = 'FORBIDDEN_TOKEN'") == "deny"
    assert run(env, "Edit", file_path="x.py", old_string="a", new_string="to: FORBIDDEN_TOKEN") == "deny"
    assert run(env, "MultiEdit", file_path="x.py", edits=[{"old_string": "a", "new_string": "FORBIDDEN_TOKEN"}]) == "deny"


def test_project_rule_text_without_token_passes(env):
    assert run(env, "Write", file_path="AGENTS.md", content="forbidden token 的說明文字") is None


def test_project_guard_only_in_its_project(env):
    other = {**env, "CLAUDE_PROJECT_DIR": "/nonexistent"}
    assert run(other, "Write", file_path="x", content="FORBIDDEN_TOKEN") is None


def test_bad_stdin_fails_open(env):
    r = subprocess.run([sys.executable, str(HOOK)], input="not json", capture_output=True, text=True, env=env)
    assert r.returncode == 0 and r.stdout == ""


def test_guard_without_evidence_is_skipped(env, tmp_path):
    d = tmp_path / ".claude" / "guards"
    d.mkdir(parents=True)
    (d / "x.md").write_text("---\ntool: Bash\npattern: 'ls'\naction: deny\n---\n修法\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}),
                       capture_output=True, text=True, encoding="utf-8", env={**env, "CLAUDE_PROJECT_DIR": str(tmp_path)})
    assert r.stdout == "" and "格式不完整" in r.stderr


# ---- 分層 ----

def test_plugin_guards_apply_without_home(tmp_path):
    """HOME 和專案都沒有 guards，只有 plugin 層：全量 add 仍要被擋。"""
    e = make_env(tmp_path)
    assert not (Path(e["HOME"]) / ".claude" / "guards").exists()
    assert run(e, "Bash", command="git add -A") == "deny"


def test_project_guard_overrides_same_name(tmp_path):
    """專案層同名檔放寬規則（只擋 --all，且降為 ask）後，以專案層為準。"""
    relaxed = (
        "---\ntool: Bash\npattern: 'git\\s+add\\s+--all'\naction: ask\n"
        "evidence: 專案自訂放寬\n---\n專案層說明\n"
    )
    e = make_env(tmp_path, project_files={"git-add-all.md": relaxed})
    assert run(e, "Bash", command="git add -A") is None
    assert run(e, "Bash", command="git add --all") == "ask"


def test_user_layer_overrides_plugin_layer(tmp_path):
    e = make_env(tmp_path)
    ug = Path(e["HOME"]) / ".claude" / "guards"
    ug.mkdir(parents=True)
    (ug / "git-add-all.md").write_text(
        "---\ntool: Bash\npattern: 'NEVER_MATCHES_XYZ'\naction: deny\nevidence: user 放寬\n---\n說明\n", encoding="utf-8")
    assert run(e, "Bash", command="git add -A") is None


def test_crlf_guard_file_parses(tmp_path):
    """規則檔存成 CRLF（Windows checkout）時，decide 結果要和 LF 相同。"""
    crlf = FAKE_RULE.replace("\n", "\r\n")
    e = make_env(tmp_path, project_files={"fake-token.md": crlf})
    assert run(e, "Write", file_path="x", content="FORBIDDEN_TOKEN") == "deny"
    assert run(e, "Write", file_path="x", content="ok") is None


def test_plugin_guards_with_crlf_copy(tmp_path):
    """plugin 層的 guards 被轉成 CRLF 時一樣能載入。"""
    fake_root = tmp_path / "plugin"
    (fake_root / "guards").mkdir(parents=True)
    for f in (PLUGIN / "guards").glob("*.md"):
        (fake_root / "guards" / f.name).write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    e = {**make_env(tmp_path), "CLAUDE_PLUGIN_ROOT": str(fake_root)}
    assert run(e, "Bash", command="git add -A") == "deny"
    assert run(e, "Bash", command="git reset --hard") == "ask"


@pytest.mark.parametrize("cmd", [
    'herdr tab create --cwd /w/proj --label "x" --no-focus',
    'OUT=$(herdr tab create --workspace wG --cwd /w/proj --label "lc3" --no-focus 2>&1); echo "$OUT"',
    "cd /w && herdr tab create --cwd /w",
])
def test_herdr_tab_create_asks(env, cmd):
    assert run(env, "Bash", command=cmd) == "ask"


@pytest.mark.parametrize("cmd", [
    'herdr pane run wG:pM6 claude "繼續自動駕駛"',
    'herdr pane run wG:pM7 "claude --plugin-dir /w/plugins/lifecycle" >/dev/null 2>&1',
    "herdr pane run $P codex -m gpt-5", "herdr pane run p1 'pi --model x'",
])
def test_herdr_pane_run_agent_denied(env, cmd):
    assert run(env, "Bash", command=cmd) == "deny"


@pytest.mark.parametrize("cmd", [
    "herdr tab create --help", "herdr tab list", "herdr pane run p1 'npm test'",
    "herdr pane split --current --direction right --cwd /w --no-focus",
    "herdr agent start w1 --kind claude --pane p1 -- --model sonnet --effort medium",
    "grep -n 'herdr tab create' SKILL.md",
])
def test_herdr_normal_commands_pass(env, cmd):
    assert run(env, "Bash", command=cmd) is None


@pytest.mark.parametrize("cmd", [
    "hc run --bg claude --model sonnet",
    "hc run --bg --name w1 --cwd /w codex --no-daemon",
    "cd /w && hc run --bg --no-notify --name x --cwd /w pi --model p/m:low",
    "hc run --bg --name w2 'agy' -i task",
    "hc run --bg --name w3 env -u CLAUDECODE FOO=1 claude --model haiku",
    "hc run --bg /x/bin/pi", "hc run --bg --name w4 '/opt/bin/claude' --model m",
])
def test_hc_run_agent_denied(env, cmd):
    assert run(env, "Bash", command=cmd) == "deny"


@pytest.mark.parametrize("cmd", [
    "hc run 'npm test'", "hc run --bg --name build --cwd /w/pi npm test",
    "hc run --bg --name pi-task npm test", "hc run --bg /x/bin/pip install x",
    "grep 'hc run claude' SKILL.md", "hc ls --all", "hc send t1 'claude'",
    "python3 mux.py spawn --name w --kind claude --cwd /w -- --model sonnet",
])
def test_hc_normal_commands_pass(env, cmd):
    assert run(env, "Bash", command=cmd) is None


# ---------- agy（Antigravity CLI）：toolCall.name／args 輸入、decision／reason 輸出 ----------

def run_agy(env, name, *, plugin_env=True, **args):
    e = dict(env) if plugin_env else {k: v for k, v in env.items() if k != "CLAUDE_PLUGIN_ROOT"}
    payload = {"toolCall": {"name": name, "args": args}, "workspacePaths": [e["CLAUDE_PROJECT_DIR"]]}
    r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                       capture_output=True, text=True, encoding="utf-8", env=e)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout) if r.stdout else None


def test_agy_run_command_denied(env):
    out = run_agy(env, "run_command", CommandLine="git add -A --dry-run", Cwd="/w")
    assert out["decision"] == "deny" and "git-add-all" in out["reason"]
    assert "hookSpecificOutput" not in out


def test_agy_without_plugin_root_env_still_loads_plugin_guards(env):
    # agy 不設 CLAUDE_PLUGIN_ROOT，要退回 guard.py 所在的 plugin
    assert run_agy(env, "run_command", plugin_env=False, CommandLine="git add .")["decision"] == "deny"


def test_agy_destructive_asks(env):
    assert run_agy(env, "run_command", CommandLine="git reset --hard HEAD~1")["decision"] == "ask"


def test_agy_write_tools_map_to_write_edit(env):
    assert run_agy(env, "write_to_file", TargetFile="a", CodeContent="x FORBIDDEN_TOKEN")["decision"] == "deny"
    assert run_agy(env, "replace_file_content", TargetFile="a", TargetContent="y",
                   ReplacementContent="FORBIDDEN_TOKEN")["decision"] == "deny"
    assert run_agy(env, "multi_replace_file_content", TargetFile="a",
                   ReplacementChunks=[{"ReplacementContent": "ok"}, {"ReplacementContent": "FORBIDDEN_TOKEN"}])["decision"] == "deny"


@pytest.mark.parametrize("name,args", [
    ("run_command", {"CommandLine": "git status"}),
    ("write_to_file", {"TargetFile": "a", "CodeContent": "fine"}),
    ("view_file", {"AbsolutePath": "git add -A"}),
])
def test_agy_normal_passes(env, name, args):
    assert run_agy(env, name, **args) is None


# ---- .plugin-only 標記 ----

def _layers(tmp_path, monkeypatch, *, marker):
    """建 plugin（a）、user（b）、專案（c）三層各一條 guard，回傳 (project, plugin_root)。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("guard_mod", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    home, project, root = tmp_path / "home", tmp_path / "project", tmp_path / "plugin"
    for d, name in ((root / "guards", "a"), (home / ".claude" / "guards", "b"), (project / ".claude" / "guards", "c")):
        d.mkdir(parents=True)
        (d / f"{name}.md").write_text(FAKE_RULE, encoding="utf-8")
    if marker:
        (root / "guards" / ".plugin-only").write_text("", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return mod, str(project), str(root)


def test_plugin_only_marker_skips_user_and_project(tmp_path, monkeypatch):
    mod, project, root = _layers(tmp_path, monkeypatch, marker=True)
    assert {g["name"] for g in mod.load_guards(project, root)} == {"a"}


def test_without_marker_reads_three_layers(tmp_path, monkeypatch):
    mod, project, root = _layers(tmp_path, monkeypatch, marker=False)
    assert {g["name"] for g in mod.load_guards(project, root)} == {"a", "b", "c"}
