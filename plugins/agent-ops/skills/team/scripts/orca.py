"""team 的 Orca 後端：mux.py 認不出終端時，用 orca CLI 查分頁、登錄 repo、開接手 session。
相依宣告在 skill 目錄的 orca-deps.json（沒有 orca 就走 no_mux，不詢問）。

環境變數 TEAM_ORCA 換掉 orca 執行檔（測試用；指到不存在的檔＝沒有 Orca）。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path


def command(*args):
    """回 orca 的 argv；找不到 orca 回 None。"""
    exe = os.environ.get("TEAM_ORCA")
    if exe is None:
        exe = shutil.which("orca")
    if not exe or not Path(exe).is_file():
        return None
    return [*([sys.executable] if exe.endswith(".py") else []), exe, *args]


def _call(*args, timeout=30):
    """跑 orca … --json。回 (result, 錯誤碼)；成功時錯誤碼為空字串。"""
    argv = command(*args, "--json")
    if argv is None:
        return {}, "no_orca"
    try:
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
        data = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return {}, f"no_output: {e}"[:200]
    if not data.get("ok"):
        err = data.get("error") or {}
        return {}, err.get("code") or str(err.get("message") or "failed")[:200]
    return data.get("result") or {}, ""


def available():
    """Orca runtime 可用（更新重啟中、沒開都算不可用）。"""
    runtime = _call("status")[0].get("runtime") or {}
    return runtime.get("reachable") is True and runtime.get("state") == "ready"


def alive(handle):
    """分頁在回 True、確定不在回 False、查不到回 None。"""
    result, error = _call("terminal", "show", "--terminal", handle, timeout=10)
    if error == "terminal_handle_stale":
        return False
    got = (result.get("terminal") or {}).get("connected")
    return got if isinstance(got, bool) else None


def _norm(path):
    return os.path.normcase(os.path.abspath(path))


def ensure_repo(path):
    """repo 沒登錄在 Orca 就 repo add。回 (這次有沒有登錄, 錯誤)。"""
    result, error = _call("repo", "list", "--environment", "local")
    if error:
        return False, f"repo list：{error}"
    if any(_norm(r.get("path") or "") == _norm(path) for r in result.get("repos") or []):
        return False, ""
    kind = "git" if (Path(path) / ".git").exists() else "folder"
    error = _call("repo", "add", "--environment", "local", "--path", str(path), "--kind", kind)[1]
    return (False, f"repo add：{error}") if error else (True, "")


def launch(repo, model, effort, prompt):
    """在 repo 開一個獨立的 claude 分頁。回 (handle, 錯誤)。"""
    result, error = _call("agent", "launch", "--environment", "local", "--agent", "claude",
                          "--surface", "terminal", "--worktree", f"path:{repo}",
                          "--model", model, "--effort", effort, "--prompt", prompt, timeout=180)
    handle = (result.get("outcome") or {}).get("handle")
    return (handle, "") if handle else (None, f"agent launch：{error or '沒有回傳分頁'}")


# Claude Code 的輸入框：橫線後接 ❯，且 ❯ 後面不是對話框的編號選項；下面還要有一條橫線
INPUT_BOX = re.compile(r"^─{4}[^\n]*\n(?=❯(?![^\S\n]*\d+\.))", re.M)


def at_input(handle):
    """畫面上有輸入框。對話框開著時 orca 的 wait 只回 timeout，分不出來，只能看畫面；讀不到回 False。"""
    terminal = _call("terminal", "read", "--terminal", handle, "--screen", timeout=10)[0].get("terminal") or {}
    if terminal.get("source") == "screen-unavailable":
        return False
    parts = INPUT_BOX.split("\n".join(terminal.get("tail") or []))
    return len(parts) > 1 and "\n────" in parts[-1]


def started(handle):
    """剛開的分頁有沒有走到輸入框。停在啟動對話框（信任、外部 CLAUDE.md import…）時一直沒有；
    秒數由 TEAM_ORCA_STARTUP 覆寫（測試用）。"""
    end = time.monotonic() + float(os.environ.get("TEAM_ORCA_STARTUP") or 30)
    while True:
        if at_input(handle):
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(1)


def send(handle, text):
    """送一句話進分頁。停在對話框時打字等於替使用者回答：先查狀態，查不到或被擋就不送。回 (送出與否, 原因)。"""
    result, error = _call("terminal", "wait", "--terminal", handle, "--for", "tui-idle", "--timeout-ms", "1000",
                          timeout=10)
    wait = result.get("wait") or {}
    if error and error != "timeout":  # timeout＝回合還在跑，訊息會排隊
        return False, error
    if not wait.get("satisfied") and wait.get("blockedReason"):
        return False, wait["blockedReason"]
    if not at_input(handle):
        return False, "畫面不在輸入框"
    error = _call("terminal", "send", "--terminal", handle, "--text", text, "--enter")[1]
    return not error, error


def session_of(handle):
    """分頁目前的 session id（agent-ops 的 SessionStart hook 記的）；查不到回 None。"""
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    try:
        return Path(base, "plugharbor", "orca-sessions", handle).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def main(argv):
    """`orca.py send <handle> --text <一句話>`：team deliver 的 mux_send 走這裡。送不出去 exit 1。"""
    if len(argv) != 4 or argv[0] != "send" or argv[2] != "--text":
        print("用法：orca.py send <handle> --text <文字>", file=sys.stderr)
        return 2
    sent, reason = send(argv[1], argv[3])
    print(json.dumps({"sent": sent, "reason": reason}))
    return 0 if sent else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
