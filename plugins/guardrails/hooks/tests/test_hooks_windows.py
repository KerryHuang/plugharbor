"""Windows 的 Codex 只跑 hooks.json 的 commandWindows（PowerShell），PATH 上通常沒有 sh、bash 是 WSL。

每一條 hook 的 commandWindows 都由 command 套同一個樣板：自己找 Git for Windows 的 sh.exe／bash.exe，
找不到就 exit 0（fail-open，同 run-py.sh）。做法照 sdlc plugin 已在 Windows 驗證過的 codex-hooks.json。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = HOOKS_DIR.parent
REPO = HOOKS_DIR.parents[2]
PLUGIN_NAME = json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["name"]
# 安裝快取只有 plugin 目錄；在 repo 內缺檔仍要失敗，所以用 marketplace.json 判斷而不是目標檔在不在
IN_REPO = (REPO / ".claude-plugin" / "marketplace.json").is_file()


def hook_entries():
    data = json.loads((HOOKS_DIR / "hooks.json").read_text(encoding="utf-8"))
    return [h for groups in data["hooks"].values() for g in groups for h in g["hooks"]]


def windows_command(command):
    """hooks.json 的 commandWindows 樣板（相容 Windows PowerShell 5.1）。

    先把 stdin／stdout 設成 UTF-8（預設 cp950 會把中文轉壞），讀完 stdin；依序找 Git for Windows 的
    sh.exe（bash 腳本找 bash.exe）：git 所在目錄上兩層的 bin、ProgramFiles、LOCALAPPDATA。
    找不到一律 exit 0：guard 類在 Codex 另有 tool-policy.mjs 擋 git 紅線，這裡擋住會讓每個 Bash 都不能跑。
    """
    shell, path, args = command.split('"')
    exe = {"sh ": "sh.exe", "bash ": "bash.exe"}[shell]
    script = path.rsplit("/", 1)[1]
    return (
        "$u=New-Object Text.UTF8Encoding $false; [Console]::InputEncoding=$u; [Console]::OutputEncoding=$u; $OutputEncoding=$u; "
        "$in=[Console]::In.ReadToEnd(); "
        "$sh=$null; foreach ($c in @($(try { Join-Path (Split-Path (Split-Path (Get-Command git -ErrorAction Stop).Source)) "
        f"'bin\\{exe}' }} catch {{ '' }}), \"$env:ProgramFiles\\Git\\bin\\{exe}\", \"$env:LOCALAPPDATA\\Programs\\Git\\bin\\{exe}\")) "
        "{ if ($c -and (Test-Path $c)) { $sh=$c; break } }; "
        "if (-not $sh) { exit 0 }; "
        f'$in | & $sh "$env:CLAUDE_PLUGIN_ROOT/hooks/{script}"{args}; exit $LASTEXITCODE'
    )


# ---- 探針：每個 plugin 挑一支有固定可觀察輸出的 hook，Windows 上實跑 commandWindows ----
# 本檔在各 plugin 是逐位元組相同的副本，依 plugin.json 的 name 查表；查不到就失敗（新 plugin 必須登記）。
# 值：(腳本, 準備函式 tmp -> (payload, 額外環境變數), stdout 必含字串)

def _plain(payload):
    return lambda tmp: (payload, {})


def _lifecycle_probe(tmp):
    repo = tmp / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".plugharbor").mkdir()
    (repo / ".plugharbor" / "lifecycle.yml").write_text("spec:\n  dir: docs\n", encoding="utf-8")
    transcript = tmp / "t.jsonl"
    transcript.write_text("", encoding="utf-8")
    payload = {"tool_name": "Skill", "tool_input": {"skill": "superpowers:writing-plans"}, "cwd": str(repo),
               "transcript_path": str(transcript), "session_id": "probe-1"}
    return payload, {"IMPLEMENT_GATE_STATE_DIR": str(tmp / "state")}


def _workspace_probe(tmp):
    (tmp / "repo" / ".tmp").mkdir(parents=True)
    payload = {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "cwd": str(tmp / "repo"),
               "tool_input": {"command": "rm -f .tmp/x"}}
    return payload, {}


def _governance_probe(tmp):
    # memory-context：非 Claude 的 transcript（這裡沒給）才會讀 ~/.claude/projects/<slug>/memory/MEMORY.md 注入
    repo = tmp / "repo"
    repo.mkdir()
    index = tmp / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(repo)) / "memory" / "MEMORY.md"
    index.parent.mkdir(parents=True)
    index.write_text("- [probe](probe.md) — 探針記憶\n", encoding="utf-8")
    return {"hook_event_name": "SessionStart", "cwd": str(repo)}, {}


PROBES = {
    "agent-ops": ("agent-model-guard.py", _plain({"tool_name": "Agent", "tool_input": {"subagent_type": "general-purpose", "prompt": "中文"}}), "sonnet"),
    "guardrails": ("guard.py", _plain({"tool_name": "Bash", "tool_input": {"command": "git add -A"}}), "deny"),
    "session-style": ("ask-question-guard.py", _plain({"tool_name": "AskUserQuestion", "tool_input": {"questions": [{"question": "太短", "options": []}]}}), "deny"),
    "workspace": ("rm-scratch-allow.py", _workspace_probe, "allow"),
    "lifecycle": ("implement-gate.py", _lifecycle_probe, "lifecycle:implement"),
    "governance": ("memory-context.py", _governance_probe, "探針記憶"),
}


class WindowsCommand(unittest.TestCase):
    def test_every_hook_has_windows_command(self):
        for h in hook_entries():
            with self.subTest(cmd=h["command"]):
                self.assertEqual(h.get("commandWindows"), windows_command(h["command"]))

    def test_commands_single_quote_level(self):
        # 樣板靠 split('"') 拆出腳本與參數：command 只能有一層雙引號
        for h in hook_entries():
            with self.subTest(cmd=h["command"]):
                self.assertRegex(h["command"], r'^(sh|bash) "\$\{CLAUDE_PLUGIN_ROOT\}/hooks/[\w.-]+\.sh"( [\w.-]+)?$')

    def test_bash_scripts_use_git_bash(self):
        # 裸 bash 在 Windows 會解析成 WSL 的 /bin/bash，讀不到 C:/ 路徑
        for h in hook_entries():
            if h["command"].startswith("bash "):
                with self.subTest(cmd=h["command"]):
                    self.assertIn("bin\\bash.exe", h["commandWindows"])
                    self.assertNotIn("sh.exe", h["commandWindows"].replace("bash.exe", ""))


class Probe(unittest.TestCase):
    def test_plugin_registered(self):
        self.assertIn(PLUGIN_NAME, PROBES, "新 plugin 必須在 PROBES 登記探針")

    def test_probe_script_is_a_hook_of_this_plugin(self):
        script = PROBES[PLUGIN_NAME][0]
        self.assertTrue(any(h["command"].endswith(f" {script}") for h in hook_entries()), script)

    @unittest.skipIf(sys.platform == "win32", "Windows 由 WindowsRun 實跑 commandWindows")
    def test_probe_has_observable_output(self):
        script, prepare, needle = PROBES[PLUGIN_NAME]
        with tempfile.TemporaryDirectory() as d:
            payload, extra = prepare(Path(d))
            env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(PLUGIN_ROOT), HOME=d, **extra)
            p = subprocess.run(["sh", str(HOOKS_DIR / "run-py.sh"), script], input=json.dumps(payload).encode("utf-8"),
                               capture_output=True, env=env, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        self.assertIn(needle, p.stdout.decode("utf-8"))


class LineEndings(unittest.TestCase):
    """Windows clone 預設 core.autocrlf=true：run-py.sh 變 CRLF 後 `S=...\\r` 找不到腳本，所有 hook 靜默不跑。"""

    @unittest.skipUnless(IN_REPO, "不在 plugharbor repo 內（安裝快取沒有根目錄 .gitattributes）")
    def test_gitattributes_forces_lf_for_sh(self):
        attrs = (REPO / ".gitattributes").read_text(encoding="utf-8").split("\n")
        self.assertIn("*.sh text eol=lf", attrs)

    def test_hook_scripts_have_no_cr(self):
        for f in HOOKS_DIR.glob("*.sh"):
            with self.subTest(f=f.name):
                self.assertNotIn(b"\r", f.read_bytes())


@unittest.skipUnless(sys.platform == "win32", "commandWindows 只在 Windows 實跑")
class WindowsRun(unittest.TestCase):
    """用 Windows PowerShell 5.1 與 pwsh 7（有裝的話）實跑 commandWindows。"""

    shells = [s for s in (shutil.which("powershell"), shutil.which("pwsh")) if s]

    def run_cmd(self, shell, script, payload, env_extra=None):
        # Windows 的環境變數名稱不分大小寫；覆寫一律用大寫，免得子程序拿到兩份
        env = {k.upper(): v for k, v in os.environ.items()}
        env["CLAUDE_PLUGIN_ROOT"] = str(HOOKS_DIR.parent)
        env.update(env_extra or {})
        return subprocess.run([shell, "-NoProfile", "-Command", script], input=json.dumps(payload).encode("utf-8"),
                              capture_output=True, env=env, timeout=60)

    def probe(self):
        script, prepare, needle = PROBES[PLUGIN_NAME]
        cmd = next(h["commandWindows"] for h in hook_entries() if h["command"].endswith(f" {script}"))
        return cmd, prepare, needle

    def test_python_hook_runs(self):
        self.assertTrue(self.shells, "找不到 powershell 或 pwsh")
        cmd, prepare, needle = self.probe()
        for shell in self.shells:
            with self.subTest(shell=shell), tempfile.TemporaryDirectory() as d:
                payload, extra = prepare(Path(d))
                p = self.run_cmd(shell, cmd, payload, {"HOME": d, "USERPROFILE": d, **extra})
                self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
                self.assertIn(needle.encode("utf-8"), p.stdout)

    @unittest.skipUnless((HOOKS_DIR / "notification.sh").is_file(), "本 plugin 沒有 notification.sh")
    def test_notification_exits_zero(self):
        cmd = next(h["commandWindows"] for h in hook_entries() if h["command"].endswith("notification.sh\""))
        for shell in self.shells:
            with self.subTest(shell=shell):
                p = self.run_cmd(shell, cmd, {"stop_hook_active": True}, {"HC_TERMINAL_ID": "test"})
                self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))

    def test_missing_sh_fails_open(self):
        # Windows 會替每個新程序重設 ProgramFiles，從外面覆寫不了，所以把候選路徑換成不存在的目錄
        system = os.environ.get("SystemRoot", r"C:\Windows")
        nowhere = {"PATH": f"{system}\\System32;{system}\\System32\\WindowsPowerShell\\v1.0"}
        cmd = self.probe()[0]
        script = cmd.replace("\\Git\\bin\\", "\\NoSuchGit\\bin\\")
        self.assertNotEqual(script, cmd)
        for shell in self.shells:
            with self.subTest(shell=shell):
                p = self.run_cmd(shell, script, {"tool_name": "Bash", "tool_input": {}}, nowhere)
                self.assertEqual((p.returncode, p.stdout), (0, b""), p.stderr)


if __name__ == "__main__":
    unittest.main()
