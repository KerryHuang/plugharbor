"""guard hook 測試：引擎行為用暫存目錄的假 guard 測；規則案例依「所在 plugin」的 guards/ 跑。

本檔在 agent-ops 與 guardrails 是逐位元組相同的副本（共用副本檢查）：
PLUGIN 由檔案位置推出，RULES 表只跑所在 plugin guards/ 裡有的那幾條，並斷言至少跑到一條。
三層 guard：plugin 層 → user 層（~/.claude/guards）→ 專案層（<專案>/.claude/guards），同名檔由後讀的覆寫；
plugin 的 guards/.plugin-only 存在時只讀 plugin 層。測試一律用 tmp_path 組出各層，不碰真的 HOME。
"""
import importlib.util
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


def _rule(tool, pattern, action):
    return f"---\ntool: {tool}\npattern: '{pattern}'\naction: {action}\nevidence: 測試用假規則\n---\n說明文字。\n"


# 假規則：專案層擋寫入內容裡的假字串；plugin 層擋／確認假指令
FAKE_RULE = _rule("Write, Edit, MultiEdit", "FORBIDDEN_TOKEN", "deny")
FAKE_PLUGIN_GUARDS = {
    "fake-deny.md": _rule("Bash", r"FAKE_DENY_CMD", "deny"),
    "fake-ask.md": _rule("Bash", r"FAKE_ASK_CMD", "ask"),
}

# 規則案例：{guard 檔名: [(指令, 預期 permissionDecision；None＝放行)]}
RULES = {
    "git-add-all.md": [(c, "deny") for c in [
        "git add -A", "git add .", "git add --all", "cd repo && git add -A && git commit -m x",
        "git add src/a.ts .", "git status; git add -A",
        # git 前置參數（-C／-c／--git-dir 等）不能繞過
        "git -C D:/Repos/x add -A", 'git -C "C:/a b" add .', "git -C 'C:/a b' add --all",
        "git -c core.autocrlf=false add -A", "git --no-pager -C x add --all",
        "git --git-dir=.git --work-tree=. add -A", "cd r && git -C sub add -A --dry-run",
    ]] + [(c, None) for c in [
        "git add src/a.ts docs/tasks.md", "git add .claude/rules/x.md", "git add ./src/a.ts",
        "git commit -m 'docs: ban git add -A in rules'", "git status --short", "grep -n 'git add .' README.md",
        "git -C repo add src/a.ts", "git -C repo status --short", "git -c core.x=1 log -1",
    ]],
    "git-destructive.md": [(c, "ask") for c in [
        "git push --force origin main", "git push -f origin feat/site", "git push --force-with-lease",
        "git reset --hard HEAD~1", "git clean -fd", "git clean -xdf", "git fetch && git reset --hard origin/main",
        "git -C repo reset --hard", "git -C repo push -f origin main", "git -c x=y clean -fd",
        "git --no-pager -C a push --force",
    ]] + [(c, None) for c in [
        "git push origin main feat/site", "git reset --soft HEAD~1", "git clean -n", "git reset HEAD file.ts",
    ]],
    "herdr-tab-create.md": [(c, "ask") for c in [
        'herdr tab create --cwd /w/proj --label "x" --no-focus',
        'OUT=$(herdr tab create --workspace wG --cwd /w/proj --label "lc3" --no-focus 2>&1); echo "$OUT"',
        "cd /w && herdr tab create --cwd /w",
    ]] + [(c, None) for c in [
        "herdr tab create --help", "herdr tab list", "herdr pane run p1 'npm test'",
        "herdr pane split --current --direction right --cwd /w --no-focus",
        "herdr agent start w1 --kind claude --pane p1 -- --model sonnet --effort medium",
        "grep -n 'herdr tab create' SKILL.md",
    ]],
    "herdr-pane-run-agent.md": [(c, "deny") for c in [
        'herdr pane run wG:pM6 claude "繼續自動駕駛"',
        'herdr pane run wG:pM7 "claude --plugin-dir /w/plugins/lifecycle" >/dev/null 2>&1',
        "herdr pane run $P codex -m gpt-5", "herdr pane run p1 'pi --model x'",
    ]],
    "hc-run-agent.md": [(c, "deny") for c in [
        "hc run --bg claude --model sonnet",
        "hc run --bg --name w1 --cwd /w codex --no-daemon",
        "cd /w && hc run --bg --no-notify --name x --cwd /w pi --model p/m:low",
        "hc run --bg --name w2 'agy' -i task",
        "hc run --bg --name w3 env -u CLAUDECODE FOO=1 claude --model haiku",
        "hc run --bg /x/bin/pi", "hc run --bg --name w4 '/opt/bin/claude' --model m",
    ]] + [(c, None) for c in [
        "hc run 'npm test'", "hc run --bg --name build --cwd /w/pi npm test",
        "hc run --bg --name pi-task npm test", "hc run --bg /x/bin/pip install x",
        "grep 'hc run claude' SKILL.md", "hc ls --all", "hc send t1 'claude'",
        "python3 mux.py spawn --name w --kind claude --cwd /w -- --model sonnet",
    ]],
}


def plugin_guards():
    return {p.name for p in (PLUGIN / "guards").glob("*.md")}


def plugin_cases():
    """所在 plugin 有的 guard 對應的案例；沒有就是空表，由 test_rules_table_covers_plugin_guards 失敗。"""
    have = plugin_guards()
    return [pytest.param(g, cmd, want, id=f"{g[:-3]}:{cmd[:40]}") for g, cs in RULES.items() if g in have for cmd, want in cs]


def first_case(action):
    """所在 plugin 第一個預期 action 的案例指令。"""
    for g, cs in RULES.items():
        if g in plugin_guards():
            for cmd, want in cs:
                if want == action:
                    return cmd
    pytest.fail(f"所在 plugin 的 guards/ 沒有預期 {action} 的案例")


def make_env(tmp: Path, *, plugin_root=None, project_files=None):
    """在 tmp 下建 home / project 目錄，回傳 subprocess 用的 env；plugin_root 預設為所在 plugin。"""
    home, project = tmp / "home", tmp / "project"
    (home / ".claude").mkdir(parents=True, exist_ok=True)
    (project / ".claude" / "guards").mkdir(parents=True, exist_ok=True)
    for name, text in (project_files or {}).items():
        (project / ".claude" / "guards" / name).write_bytes(text.encode("utf-8"))
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PLUGIN_ROOT"}
    env.update(HOME=str(home), USERPROFILE=str(home), CLAUDE_PROJECT_DIR=str(project),
               CLAUDE_PLUGIN_ROOT=str(plugin_root or PLUGIN))
    if plugin_root:  # guard.py 只認自己所在的 plugin：假 plugin 要放一份 guard.py 才會被當成「自己」
        (Path(plugin_root) / "hooks").mkdir(parents=True, exist_ok=True)
        shutil.copy(HOOK, Path(plugin_root) / "hooks" / "guard.py")
        env["PH_TEST_HOOK"] = str(Path(plugin_root) / "hooks" / "guard.py")
    return env


def hook_of(env):
    return env.get("PH_TEST_HOOK", str(HOOK))


def fake_plugin(tmp: Path, *, marker=False):
    """tmp 下的假 plugin（帶假 guards）；marker=True 時加 .plugin-only。"""
    root = tmp / "fakeplugin"
    (root / "guards").mkdir(parents=True, exist_ok=True)
    for name, text in FAKE_PLUGIN_GUARDS.items():
        (root / "guards" / name).write_text(text, encoding="utf-8")
    if marker:
        (root / "guards" / ".plugin-only").write_text("", encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def env():
    """假 plugin 層＋專案層假規則：引擎行為測試用，不依賴所在 plugin 帶哪些 guard。"""
    tmp = Path(tempfile.mkdtemp())
    e = make_env(tmp, plugin_root=fake_plugin(tmp), project_files={"fake-token.md": FAKE_RULE})
    yield e
    shutil.rmtree(tmp)


@pytest.fixture(scope="module")
def real_env():
    """所在 plugin 的真 guards，HOME／專案層都是空的。"""
    tmp = Path(tempfile.mkdtemp())
    yield make_env(tmp)
    shutil.rmtree(tmp)


def run(env, tool, **inp):
    r = subprocess.run([sys.executable, hook_of(env)], input=json.dumps({"tool_name": tool, "tool_input": inp}),
                       capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr
    assert "略過" not in r.stderr, r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout else None


# ---- 規則案例（所在 plugin 的真 guards）----

def test_rules_table_covers_plugin_guards():
    """至少跑到一條，且 plugin 帶的每條 guard 都登記在 RULES 表（沒登記就失敗，不算通過）。"""
    have = plugin_guards()
    assert have, "所在 plugin 的 guards/ 沒有任何 guard"
    assert have <= set(RULES), f"RULES 缺少：{sorted(have - set(RULES))}"


@pytest.mark.parametrize("guard,cmd,want", plugin_cases())
def test_rule_cases(real_env, guard, cmd, want):
    assert run(real_env, "Bash", command=cmd) == want


def test_plugin_guards_apply_without_home_or_project_guards(real_env):
    """HOME 和專案都沒有 guards，只有 plugin 層：該 plugin 的第一個案例仍要照預期。"""
    assert not (Path(real_env["HOME"]) / ".claude" / "guards").exists()
    g = next(g for g in RULES if g in plugin_guards())
    cmd, want = next(c for c in RULES[g] if c[1])
    assert run(real_env, "Bash", command=cmd) == want


def test_plugin_guards_with_crlf_copy(tmp_path):
    """plugin 層的 guards 被轉成 CRLF（Windows checkout）時一樣能載入。"""
    fake_root = tmp_path / "plugin"
    (fake_root / "guards").mkdir(parents=True)
    for f in (PLUGIN / "guards").glob("*.md"):
        (fake_root / "guards" / f.name).write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    e = make_env(tmp_path, plugin_root=fake_root)
    ran = 0
    for g, cs in RULES.items():
        if g in plugin_guards():
            cmd, want = next(c for c in cs if c[1])
            assert run(e, "Bash", command=cmd) == want
            ran += 1
    assert ran


# ---- 引擎行為（假 guard）----

def test_deny_wins_over_ask(env):
    assert run(env, "Bash", command="FAKE_ASK_CMD FAKE_DENY_CMD") == "deny"
    assert run(env, "Bash", command="FAKE_ASK_CMD") == "ask"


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
    r = subprocess.run([sys.executable, hook_of(env)], input="not json", capture_output=True, text=True, env=env)
    assert r.returncode == 0 and r.stdout == ""


def test_guard_without_evidence_is_skipped(env, tmp_path):
    d = tmp_path / ".claude" / "guards"
    d.mkdir(parents=True)
    (d / "x.md").write_text("---\ntool: Bash\npattern: 'ls'\naction: deny\n---\n修法\n", encoding="utf-8")
    r = subprocess.run([sys.executable, hook_of(env)], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}),
                       capture_output=True, text=True, encoding="utf-8", env={**env, "CLAUDE_PROJECT_DIR": str(tmp_path)})
    assert r.stdout == "" and "格式不完整" in r.stderr


# ---- 分層 ----

def test_plugin_guards_apply_without_home(tmp_path):
    e = make_env(tmp_path, plugin_root=fake_plugin(tmp_path))
    assert not (Path(e["HOME"]) / ".claude" / "guards").exists()
    assert run(e, "Bash", command="FAKE_DENY_CMD") == "deny"


def test_project_guard_overrides_same_name(tmp_path):
    """專案層同名檔放寬規則（降為 ask）後，以專案層為準。"""
    e = make_env(tmp_path, plugin_root=fake_plugin(tmp_path),
                 project_files={"fake-deny.md": _rule("Bash", "FAKE_DENY_CMD", "ask")})
    assert run(e, "Bash", command="FAKE_DENY_CMD") == "ask"


def test_user_layer_overrides_plugin_layer(tmp_path):
    e = make_env(tmp_path, plugin_root=fake_plugin(tmp_path))
    ug = Path(e["HOME"]) / ".claude" / "guards"
    ug.mkdir(parents=True)
    (ug / "fake-deny.md").write_text(_rule("Bash", "NEVER_MATCHES_XYZ", "deny"), encoding="utf-8")
    assert run(e, "Bash", command="FAKE_DENY_CMD") is None


def test_crlf_guard_file_parses(tmp_path):
    """規則檔存成 CRLF（Windows checkout）時，decide 結果要和 LF 相同。"""
    crlf = FAKE_RULE.replace("\n", "\r\n")
    e = make_env(tmp_path, plugin_root=fake_plugin(tmp_path), project_files={"fake-token.md": crlf})
    assert run(e, "Write", file_path="x", content="FORBIDDEN_TOKEN") == "deny"
    assert run(e, "Write", file_path="x", content="ok") is None


# ---------- agy（Antigravity CLI）：toolCall.name／args 輸入、decision／reason 輸出 ----------

def run_agy(env, name, *, plugin_env=True, **args):
    e = dict(env) if plugin_env else {k: v for k, v in env.items() if k != "CLAUDE_PLUGIN_ROOT"}
    payload = {"toolCall": {"name": name, "args": args}, "workspacePaths": [e["CLAUDE_PROJECT_DIR"]]}
    r = subprocess.run([sys.executable, hook_of(e)], input=json.dumps(payload),
                       capture_output=True, text=True, encoding="utf-8", env=e)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout) if r.stdout else None


def test_agy_run_command_denied(env):
    out = run_agy(env, "run_command", CommandLine="FAKE_DENY_CMD --x", Cwd="/w")
    assert out["decision"] == "deny" and "fake-deny" in out["reason"]
    assert "hookSpecificOutput" not in out


def test_agy_without_plugin_root_env_still_loads_plugin_guards(real_env):
    # agy 不設 CLAUDE_PLUGIN_ROOT，要退回 guard.py 所在的 plugin
    cmd = first_case("deny")
    assert run_agy(real_env, "run_command", plugin_env=False, CommandLine=cmd)["decision"] == "deny"


def test_agy_ask(env):
    assert run_agy(env, "run_command", CommandLine="FAKE_ASK_CMD")["decision"] == "ask"


def test_agy_write_tools_map_to_write_edit(env):
    assert run_agy(env, "write_to_file", TargetFile="a", CodeContent="x FORBIDDEN_TOKEN")["decision"] == "deny"
    assert run_agy(env, "replace_file_content", TargetFile="a", TargetContent="y",
                   ReplacementContent="FORBIDDEN_TOKEN")["decision"] == "deny"
    assert run_agy(env, "multi_replace_file_content", TargetFile="a",
                   ReplacementChunks=[{"ReplacementContent": "ok"}, {"ReplacementContent": "FORBIDDEN_TOKEN"}])["decision"] == "deny"


@pytest.mark.parametrize("name,args", [
    ("run_command", {"CommandLine": "git status"}),
    ("write_to_file", {"TargetFile": "a", "CodeContent": "fine"}),
    ("view_file", {"AbsolutePath": "FAKE_DENY_CMD"}),
])
def test_agy_normal_passes(env, name, args):
    assert run_agy(env, name, **args) is None


# ---- .plugin-only 標記 ----

def _layers(tmp_path, monkeypatch, *, marker):
    """建 plugin（a）、user（b）、專案（c）三層各一條 guard，回傳 (module, project, plugin_root)。"""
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


def test_plugin_only_marker_ignores_leaked_plugin_root_env(tmp_path):
    """CLAUDE_PLUGIN_ROOT 被別的 plugin（帶 .plugin-only）的值汙染時，本 plugin 的 git 紅線仍要生效。"""
    other = tmp_path / "other"
    (other / "guards").mkdir(parents=True)
    (other / "guards" / ".plugin-only").write_text("", encoding="utf-8")
    e = make_env(tmp_path)
    e["CLAUDE_PLUGIN_ROOT"] = str(other)
    assert run(e, "Bash", command=first_case("deny")) == "deny"


@pytest.mark.parametrize("broken", [b"\xff", _rule("Bash", "a{99999999999}", "deny").encode("utf-8")])
def test_broken_file_does_not_disable_other_guards(tmp_path, broken):
    root = fake_plugin(tmp_path)
    env = make_env(tmp_path, plugin_root=root)
    (root / "guards/broken.md").write_bytes(broken)
    for command, expected in [("FAKE_DENY_CMD", "deny"), ("FAKE_ASK_CMD", "ask"), ("git status", None)]:
        r = subprocess.run([sys.executable, hook_of(env)], env=env, capture_output=True,
                           input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}),
                           text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr
        assert "broken.md" in r.stderr and "略過" in r.stderr
        decision = json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] if r.stdout else None
        assert decision == expected
