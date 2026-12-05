#!/usr/bin/env python3
"""自動駕駛的 hook：換手門檻提醒＋主控閒置看門狗。只對「自動駕駛中」的 session 作用，永遠不攔截。

同一支腳本掛 UserPromptSubmit／PostToolUse／PreCompact／Stop／SessionEnd；`watchdog <state> <token>` 是 Stop 開的背景程序。

啟用（寫 state 檔）：使用者或換新腳本送進短句「繼續自動駕駛」「自動駕駛」，或本 session 寫入第一行是
「模式＝自動駕駛」的帳本 plan.md。停用：使用者說「暫停」「停止自動駕駛」，或 session 結束（/clear 除外）。
設定：同目錄 autopilot.json，專案的 .plugharbor/autopilot.json 覆寫（ctx_limit、idle_minutes、max_wakes）。
環境變數（測試用）：AUTOPILOT_STATE_DIR、AUTOPILOT_MUX、AUTOPILOT_NOTIFY、AUTOPILOT_CHECK（秒）。
"""
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE_DIR = Path(os.environ.get("AUTOPILOT_STATE_DIR") or Path.home() / ".claude" / "autopilot-state")
LEDGER_LINE = "模式＝自動駕駛"
WAKE_TAG = "[autopilot 看門狗"
# 腳本自己打進輸入框的訊息：不算使用者插手，不重設喚醒次數
SCRIPT_TAGS = (WAKE_TAG, "[self-rotate")
START_RE = re.compile(r"^(繼續|開始|啟動)?自動駕駛[。！!]?$|^照 ?roadmap ?跑[。！!]?$")
PAUSE_RE = re.compile(r"停止自動駕駛|^暫停(自動駕駛)?[。！!]?$")
# git 的全域選項（-C 路徑、-c k=v、--git-dir 路徑）可夾在 git 與子命令之間；比對前引號內容先換成 Q
QUOTED_RE = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'")
GIT_RE = re.compile(r"\bgit\b(?:\s+(?:(?:-[Cc]|--git-dir|--work-tree)\s+\S+|--?[\w-]+(?:=\S+)?))*\s+(commit|merge|cherry-pick|push)\b(?!-)")
LEDGER_PATH_RE = re.compile(r"[^\s\"'<>|;&=]*plan\.md")
LEDGER_WRITE_RE = re.compile(r">|\btee\b|\bsed\s+-i|\.write")
TAIL_BYTES = 512 * 1024


def git_boundary(command):
    """回傳 (是否 commit 邊界, 是否算有進展)。push 與 --dry-run 不算進展，免得喚醒次數一直歸零。"""
    hits = GIT_RE.findall(QUOTED_RE.sub("Q", command or ""))
    return bool(hits), any(s != "push" for s in hits) and "--dry-run" not in command


@contextlib.contextmanager
def locked():
    """state 的讀改寫要互斥（看門狗與 hook 是不同程序）。持鎖期間不做慢事；拿不到就丟 TimeoutError，不硬闖。"""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    lock, end = STATE_DIR / "lock", time.time() + 5
    while True:
        try:
            lock.mkdir()
            break
        except OSError:
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > 10:  # 持鎖程序被砍掉留下的
                    lock.rmdir()
                    continue
            if time.time() > end:
                raise TimeoutError(f"拿不到 {lock}")
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.rmdir()


def config(cwd):
    cfg = json.loads((HERE / "autopilot.json").read_text(encoding="utf-8"))
    for d in [Path(cwd), *Path(cwd).parents] if cwd else []:
        p = d / ".plugharbor" / "autopilot.json"
        if p.is_file():
            try:
                cfg.update(json.loads(p.read_text(encoding="utf-8")))
            except (ValueError, TypeError, OSError) as e:
                log(f"{p} 讀不了，用預設值：{e}")
            break
    return cfg


def log(msg):
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with open(STATE_DIR / "log.txt", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%F %T')} {msg}\n")
    except OSError:
        pass


def state_path(sid):
    return STATE_DIR / (re.sub(r"[^\w-]", "_", sid) + ".json")


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(path, st):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def mux(*args, timeout=30):
    script = os.environ.get("AUTOPILOT_MUX") or str(HERE.parent / "skills" / "unattended" / "scripts" / "mux.py")
    try:
        p = subprocess.run([sys.executable, script, *args], capture_output=True, text=True,
                           encoding="utf-8", timeout=timeout)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


PANE = []  # 本次 hook 的 pane；探測可能很慢，main 在拿鎖前先做


def my_pane():
    if PANE:
        return PANE[0]
    try:
        pane = json.loads(mux("env", timeout=8)[1]).get("self")
        PANE.append(pane if isinstance(pane, str) else None)
    except (ValueError, AttributeError):
        PANE.append(None)
    return PANE[0]


def needs_pane(event, data, path):
    st = load(path)
    if st is not None:
        return not st.get("pane") and event in ("UserPromptSubmit", "Stop")
    if event == "UserPromptSubmit":
        prompt = data.get("prompt") or ""
        return "自動駕駛" in prompt or bool(PAUSE_RE.search(prompt.strip()) and any(STATE_DIR.glob("*.json")))
    return event == "PostToolUse" and not data.get("agent_id") and writes_ledger(data)


def bind(path):
    st = load(path)
    if st is None:
        st = {"pane": None, "bound_at": time.time(), "wakes": 0, "token": None, "compacted": False}
        save(path, st)
    st["paused"] = False
    if not st.get("pane"):
        st["pane"] = my_pane()
        save(path, st)
    return st


def active(path):
    st = load(path)
    return None if st is None or st.get("paused") else st


def pause(path):
    """記成暫停而不是刪檔：之後寫帳本不得重新啟用。同 pane 前代（/clear 前）的看門狗一起撤。"""
    st = load(path) or {"bound_at": time.time(), "wakes": 0, "compacted": False}
    pane = st.get("pane") or my_pane()
    st.update(paused=True, token=None, pane=pane)
    save(path, st)
    for other in STATE_DIR.glob("*.json"):
        o = load(other)
        if pane and other != path and o and o.get("pane") == pane:
            other.unlink(missing_ok=True)


def is_ledger(path):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return f.readline().strip().strip("`# ").startswith(LEDGER_LINE)
    except OSError:
        return False


def writes_ledger(data):
    tool, inp = data.get("tool_name"), data.get("tool_input") or {}
    if tool in ("Write", "Edit", "MultiEdit"):
        names = [inp.get("file_path") or ""]
    elif tool == "Bash" and LEDGER_WRITE_RE.search(inp.get("command") or ""):
        names = LEDGER_PATH_RE.findall(inp.get("command") or "")
    else:
        return False
    base = Path(data.get("cwd") or ".")
    return any(n.endswith("plan.md") and is_ledger(base / os.path.expanduser(n)) for n in names)


def context_tokens(transcript):
    try:
        with open(transcript, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - TAIL_BYTES))
            lines = f.read().decode("utf-8", "ignore").splitlines()
    except (OSError, TypeError):
        return None
    for line in reversed(lines):
        try:
            rec = json.loads(line)
            if rec.get("isSidechain"):
                continue
            u = (rec.get("message") or {}).get("usage")
        except (ValueError, AttributeError):
            continue
        if isinstance(u, dict) and "input_tokens" in u:
            return sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return None


def on_prompt(data, path):
    prompt = (data.get("prompt") or "").strip()
    from_script = prompt.startswith(SCRIPT_TAGS)
    if from_script:
        st = bind(path) if "自動駕駛" in prompt and not (load(path) or {}).get("paused") else active(path)
    elif PAUSE_RE.search(prompt) and len(prompt) <= 30:
        if load(path) is not None or any(STATE_DIR.glob("*.json")):  # 沒用過自動駕駛就不留狀態
            pause(path)
        return
    else:
        st = bind(path) if START_RE.match(prompt) else active(path)
    if st:
        st["token"] = None  # 有動靜就解除看門狗，回合結束（Stop）再上
        if not from_script:
            st["wakes"] = 0
        save(path, st)


def on_tool(data, path):
    st = load(path)
    if st and st.get("paused"):
        return
    if data.get("agent_id"):  # subagent 的工具呼叫：算有動靜，但不解除主控的看門狗
        if st:
            st["active_at"] = time.time()
            save(path, st)
        return
    if st is None:
        if not writes_ledger(data):
            return
        st = bind(path)
    st["token"] = None
    tool = data.get("tool_name")
    command = (data.get("tool_input") or {}).get("command") if tool == "Bash" else None
    boundary, progress = (True, True) if tool == "Agent" else git_boundary(command)
    msg = None
    if progress:
        st["wakes"] = 0
    if boundary:
        limit = config(data.get("cwd"))["ctx_limit"]
        n = context_tokens(data.get("transcript_path"))
        if st.get("compacted"):
            msg = f"本 session 發生過自動壓縮，視為 context 已超過門檻 {limit}。"
        elif n is None:
            log(f"讀不到 context：{data.get('transcript_path')}")
        elif n > limit:
            msg = f"context {n} 超過門檻 {limit}。"
    save(path, st)
    if msg:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
              f"[autopilot hook] {msg}在這個 commit 邊界換手：照 workspace:unattended 的 skills/unattended/references/autopilot.md「換新 session」做，段沒做完也換。"
              }}, ensure_ascii=False))


def spawn_watchdog(path, token):
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.name == "nt":
        kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "watchdog", str(path), token], **kw)


def on_stop(data, path):
    st = active(path)
    if st is None:
        return
    cfg = config(data.get("cwd"))
    if not st.get("pane"):
        st["pane"] = my_pane()
    now = time.time()
    st.update(token=f"{now:.6f}-{os.getpid()}", active_at=now,
              idle_seconds=float(cfg["idle_minutes"]) * 60, max_wakes=int(cfg["max_wakes"]))
    save(path, st)
    spawn_watchdog(path, st["token"])


def notify(text):
    cmd = os.environ.get("AUTOPILOT_NOTIFY")
    title = "plugharbor 自動駕駛閒置"
    body = re.sub(r"[\"\\\n]", " ", text)
    try:
        if cmd:
            subprocess.run([sys.executable, cmd, body], timeout=15)
        elif shutil.which("osascript"):
            subprocess.run(["osascript", "-e", f'display notification "{body}" with title "{title}" sound name "Glass"'], timeout=15)
        elif shutil.which("notify-send"):
            subprocess.run(["notify-send", title, body], timeout=15)
        else:
            log(f"沒有系統通知工具：{body}")
    except (OSError, subprocess.SubprocessError) as e:
        log(f"通知失敗：{e}")


def superseded(path, st):
    """同一個 pane 之後另有自動駕駛 session（換新成功），舊的看門狗就收掉。"""
    if not st.get("pane"):
        return False
    for other in STATE_DIR.glob("*.json"):
        o = load(other) if other != path else None
        if o and o.get("pane") == st["pane"] and o.get("bound_at", 0) > st.get("bound_at", 0):
            return True
    return False


def watchdog(path, token):
    check = float(os.environ.get("AUTOPILOT_CHECK") or 60)
    while True:
        left, wake = check, False
        with contextlib.suppress(TimeoutError), locked():
            st = load(path)
            if st is None or st.get("token") != token:
                return
            if superseded(path, st):
                path.unlink(missing_ok=True)
                return
            left = st["active_at"] + st["idle_seconds"] - time.time()
            wake = left <= 0 and st["wakes"] < st["max_wakes"]
            if wake:
                st["wakes"] += 1
                st["active_at"] = time.time()
                save(path, st)
        if left > 0:
            time.sleep(min(left, check))
            continue
        mins = f"{st['idle_seconds'] / 60:g}"
        if not wake:
            notify(f"主控閒置超過 {mins} 分鐘，已喚醒 {st['wakes']} 次仍沒有進展，不再喚醒")
            return
        pane = st.get("pane")
        notify(f"主控閒置超過 {mins} 分鐘" + ("，嘗試喚醒" if pane else "（沒有 pane，無法喚醒）"))
        if not pane:
            return
        if (load(path) or {}).get("token") != token:  # 通知期間被暫停或有新回合
            return
        text = (f"{WAKE_TAG}訊息，不是使用者] 主控閒置超過 {mins} 分鐘。這不代表使用者回來了："
                "對帳本，查背景 worker 與 pane worker 是否已結束或逾時、換新是否失敗，然後繼續自動駕駛；"
                "確實只能等外部時，在帳本記一行在等什麼後結束回合。")
        code, out = mux("send", pane, "--text", text)
        log(f"喚醒 {pane}：exit {code} {out.strip()[:200]}")


def main():
    if sys.argv[1:2] == ["watchdog"]:
        watchdog(Path(sys.argv[2]), sys.argv[3])
        return
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    sid, event = data.get("session_id"), data.get("hook_event_name")
    if not sid:
        return
    path = state_path(sid)
    if needs_pane(event, data, path):
        my_pane()
    with locked():
        handle(event, data, path)


def handle(event, data, path):
    if event == "UserPromptSubmit":
        on_prompt(data, path)
    elif event == "PostToolUse":
        on_tool(data, path)
    elif event == "PreCompact" and data.get("trigger") == "auto":
        st = active(path)
        if st:
            st["compacted"] = True
            save(path, st)
    elif event == "Stop":
        on_stop(data, path)
    elif event == "SessionEnd" and data.get("reason") != "clear":
        # /clear 是換新：舊看門狗留著，新 session 沒接上時由它喚醒
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        main()
    except Exception as e:  # hook 不得擋住 session；失敗記在 log 並讓使用者看得到
        log(f"例外：{type(e).__name__}: {e}")
        print(json.dumps({"systemMessage": f"autopilot hook 失敗（{type(e).__name__}），換手提醒與看門狗可能沒作用；見 {STATE_DIR / 'log.txt'}"}, ensure_ascii=False))
