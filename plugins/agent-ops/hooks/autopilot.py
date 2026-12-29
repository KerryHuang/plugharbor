#!/usr/bin/env python3
"""自動駕駛的 hook：換手門檻提醒、不閒置檢查、主控閒置看門狗。只對「自動駕駛中」的 session 作用。
只有不閒置檢查會攔截（Stop exit 2）；判斷不了或腳本出錯一律放行。

同一支腳本掛 UserPromptSubmit／PostToolUse／PreCompact／Stop／SessionEnd；`watchdog <state> <token>` 是 Stop 開的背景程序。

啟用（寫 state 檔）：使用者或換新腳本送進短句「繼續自動駕駛」「自動駕駛」，或本 session 寫入第一行是
「模式＝自動駕駛」的帳本 plan.md。停用：使用者說「暫停」「停止自動駕駛」，或 session 結束（/clear 除外）。
設定：同目錄 autopilot.json，專案的 .plugharbor/autopilot.json 覆寫（ctx_limit、idle_minutes、max_wakes）。
環境變數（測試用）：AUTOPILOT_STATE_DIR、AUTOPILOT_MUX、AUTOPILOT_NOTIFY、AUTOPILOT_CHECK（秒）。
"""
import calendar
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
# 背景回報與別的 session 傳來的訊息（開頭字樣取自 Claude Code 2.1.337 實際的 UserPromptSubmit 輸入）：同樣不是使用者
REPORT_TAGS = ("<task-notification>", "<cross-session-message")
START_RE = re.compile(r"^(?:(?:繼續|開始|啟動)?自動駕駛(?:\s+(?P<ledger>\S.*?))?[。！!]?|照 ?roadmap ?跑[。！!]?)$")
PAUSE_RE = re.compile(r"停止自動駕駛|^暫停(自動駕駛)?[。！!]?$")
# git 的全域選項（-C 路徑、-c k=v、--git-dir 路徑）可夾在 git 與子命令之間；比對前引號內容先換成 Q
QUOTED_RE = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'")
GIT_RE = re.compile(r"\bgit\b(?:\s+(?:(?:-[Cc]|--git-dir|--work-tree)\s+\S+|--?[\w-]+(?:=\S+)?))*\s+(commit|merge|cherry-pick|push)\b(?!-)")
LEDGER_PATH_RE = re.compile(r"[^\s\"'<>|;&=]*plan\.md")
# 指令的寫入目標：stdout 轉向（2>、>&2 不算）、tee 的檔案、sed -i 之後到行尾。只讀帳本不算寫
_WORD = r"""(?:"[^"\n]+"|'[^'\n]+'|[^\s;&|<>()"']+)"""
WRITE_TARGET_RE = re.compile(rf"(?:(?<![\d<>=-])1?|&)>>?\|?[ \t]*({_WORD})|\btee\b((?:[ \t]+{_WORD})+)|\bsed[ \t]+-i([^\n]*)")
SHELL_VAR_RE = re.compile(rf"(?:^|[\s;&|(])([A-Za-z_]\w*)=({_WORD})")
TAIL_BYTES = 512 * 1024
BUDGET = 9  # 秒：慢查詢的總額；hooks.json 的 timeout 是 15，留給取鎖（至多 5）與輸出
PANE_QUIET = ("idle", "done", "gone", "blocked")
ORCA_PANE = "orca:"  # mux.py 不認得 Orca：本分頁記成 orca:<terminal handle>，喚醒走 orca terminal
# 帳本空檔紀錄（格式定在 skills/unattended/references/speed-rules.md「空檔來源與重排」）：行首可有清單符號與時間
IDLE_TAG = "等待工作"
IDLE_RE = re.compile(r"(?:^|[\s-])等待工作｜[^｜]+｜(?:(?:阻塞|問使用者)｜\s*(?P<why>[^\s｜][^｜]*)|選定｜[^｜]+｜[^｜]+｜產出=(?P<out>[^｜]+))$")
AGENT_TASKS = ("subagent", "workflow", "teammate")  # Stop 輸入 background_tasks 的 type；shell（等 CI、閘門）不算
PANE_BUSY = ("working", "timeout")
BLOCK_MSG = ("[autopilot hook] 還有 {who} 在跑，不能就這樣結束回合：先挑空檔工作（skills/unattended/references/speed-rules.md「空檔來源與重排」），"
             "做到產出檔有變動；選不到就寫具體阻塞。帳本 {ledger} 最後一行要是下列之一："
             "`等待工作｜<SHA>｜選定｜<任務>｜<資源>｜產出=<檔案>`（該檔本回合有寫過）、"
             "`等待工作｜<SHA>｜阻塞｜<缺哪個前置或衝突>`、`等待工作｜<SHA>｜問使用者｜<問題>`（這兩種也要本回合寫的）。")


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


def orca_send(pane, text):
    sys.path.insert(0, str(HERE.parent / "skills" / "team" / "scripts"))
    import orca
    return orca.send(pane.removeprefix(ORCA_PANE), text)


def mux(*args, timeout=30, env=None):
    script = os.environ.get("AUTOPILOT_MUX") or str(HERE.parent / "skills" / "agent-dispatch" / "scripts" / "mux.py")
    try:
        p = subprocess.run([sys.executable, script, *args], capture_output=True, text=True,
                           encoding="utf-8", timeout=timeout, env=env)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


DEADLINE = [float("inf")]  # main 設定；看門狗不受限


def remaining():
    return DEADLINE[0] - time.monotonic()


PANE = []  # 本次 hook 的 pane；探測可能很慢，main 在拿鎖前先做


def my_pane():
    if PANE:
        return PANE[0]
    try:
        pane = json.loads(mux("env", timeout=max(1, min(8, remaining())))[1]).get("self")
        PANE.append(pane if isinstance(pane, str) else None)
    except (ValueError, AttributeError):
        PANE.append(None)
    if PANE[0] is None and os.environ.get("ORCA_TERMINAL_HANDLE"):
        PANE[0] = ORCA_PANE + os.environ["ORCA_TERMINAL_HANDLE"]
    return PANE[0]


def needs_pane(event, data, path):
    st = load(path)
    if st is not None:
        return not st.get("pane") and event in ("UserPromptSubmit", "Stop")
    if event == "UserPromptSubmit":
        prompt = data.get("prompt") or ""
        return "自動駕駛" in prompt or bool(PAUSE_RE.search(prompt.strip()) and any(STATE_DIR.glob("*.json"))) or bool(cleared_states())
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


def cleared_states():
    """/clear 前留下、還等著喚醒接班對話的狀態檔。"""
    return [p for p in STATE_DIR.glob("*.json") if (load(p) or {}).get("cleared")]


def retire_cleared():
    """使用者在 /clear 後的新對話做別的事：同 pane 前代的看門狗撤掉，免得喚醒時把這個對話登記成自動駕駛。"""
    old = cleared_states()
    pane = my_pane() if old else None
    for p in old:
        if pane and (load(p) or {}).get("pane") == pane:
            p.unlink(missing_ok=True)


def is_ledger(path):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return f.readline().strip().strip("`# ").startswith(LEDGER_LINE)
    except OSError:
        return False


def writes_ledger(data):
    return ledger_written(data) is not None


def native(path):
    """Git Bash 指令裡的 /c/… 路徑，Windows 原生 python 讀不到：轉成 c:/…。"""
    path = os.path.expanduser(path)
    return re.sub(r"^/([A-Za-z])/", r"\1:/", path) if os.name == "nt" else path


def write_targets(command):
    """指令裡看起來像帳本的寫入目標。同一段指令內的 VAR=路徑 先代入。"""
    names = {k: v.strip("\"'") for k, v in SHELL_VAR_RE.findall(command)}
    command = re.sub(r"\$(?:\{(\w+)\}|(\w+))", lambda m: names.get(m[1] or m[2], m[0]), command)
    if ".write" in command:  # 內嵌腳本寫檔：看不出目標，提到的帳本都算
        return LEDGER_PATH_RE.findall(command)
    return [n for m in WRITE_TARGET_RE.finditer(command) for n in LEDGER_PATH_RE.findall(m[1] or m[2] or m[3])]


def ledger_written(data):
    """這次工具呼叫寫到的帳本路徑；沒寫帳本回 None。"""
    tool, inp = data.get("tool_name"), data.get("tool_input") or {}
    if tool in ("Write", "Edit", "MultiEdit"):
        names = [inp.get("file_path") or ""]
    elif tool == "Bash":
        names = write_targets(inp.get("command") or "")
    else:
        return None
    base = Path(data.get("cwd") or ".")
    for n in names:
        if n.endswith("plan.md") and is_ledger(base / native(n)):
            return str(base / native(n))
    return None


def spawned_pane(data):
    """mux.py spawn 的輸出 {"id":…,"visible":…} → pane worker id。"""
    if data.get("tool_name") != "Bash" or "spawn" not in ((data.get("tool_input") or {}).get("command") or ""):
        return None
    out = (data.get("tool_response") or {})
    for line in str(out.get("stdout") if isinstance(out, dict) else out).splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and isinstance(rec.get("id"), str) and "visible" in rec:
            return rec["id"]
    return None


def find_ledger(st, cwd):
    """state 記得的帳本；沒記過就在 cwd 往上的 .tmp/*/plan.md 找最新的一份。"""
    if st.get("ledger"):
        p = Path(st["ledger"])
        return p if is_ledger(p) else None
    for d in [Path(cwd), *Path(cwd).parents] if cwd else []:
        found = [p for p in d.glob(".tmp/*/plan.md") if is_ledger(p)]
        if found:
            return max(found, key=lambda p: p.stat().st_mtime)
    return None


def open_ledgers(cwd):
    """cwd 往上的 .tmp/*/plan.md 中，是帳本且最後一行不是「模式結束」的（接回候選）。"""
    for d in [Path(cwd), *Path(cwd).parents] if cwd else []:
        found = [p for p in d.glob(".tmp/*/plan.md") if is_ledger(p) and not mode_ended(p)]
        if found:
            return sorted(found, key=lambda p: -p.stat().st_mtime)
    return []


def resume_check(prompt_ledger, cwd):
    """接回訊息的帳本：回 (路徑或 None, 擋下訊息或 None)。有多份未結案帳本卻沒指定、或指定的不是帳本就擋。"""
    if prompt_ledger:
        p = Path(cwd or ".") / native(prompt_ledger.strip("`\"'"))
        if is_ledger(p):
            return str(p), None
        return None, f"[autopilot hook] 接回訊息指定的帳本不存在或第一行不是「{LEDGER_LINE}」：{prompt_ledger}。請用「繼續自動駕駛 <帳本路徑>」指定正確的帳本。"
    found = open_ledgers(cwd)
    if len(found) > 1:
        names = "、".join(str(p) for p in found)
        return None, f"[autopilot hook] 有 {len(found)} 份未結案的自動駕駛帳本（{names}），接回訊息沒指定是哪一份。請列給使用者問，或改送「繼續自動駕駛 <帳本路徑>」。"
    return None, None


def mode_ended(ledger):
    """帳本最後一行寫了「模式結束」：沒有事可接著做。"""
    if not ledger:
        return False
    lines = [x for x in ledger.read_text(encoding="utf-8-sig", errors="replace").splitlines() if x.strip()]
    return bool(lines) and "模式結束" in lines[-1]


def pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":  # Windows 的 os.kill(pid, 0) 會送 Ctrl+C，不能用來探測
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return True


def bg_running(ledger):
    """帳本資料夾 bg/ 底下還在跑的背景 worker（判法同 bg.mjs statusOf）。回 (名稱清單, 問題清單)。"""
    names, problems = [], []
    for f in sorted(ledger.parent.glob("bg/*/status.json")):
        try:
            s = json.loads(f.read_text(encoding="utf-8"))
            if s.get("state") != "running":
                continue
            if not isinstance(s.get("pid"), int):
                problems.append(f"{f} 是 running 卻沒有 pid")
                continue
            if not pid_alive(s["pid"]):
                continue
            job = load(f.with_name("job.json")) or {}
            started = s.get("startedAt")
            if started and job.get("timeout"):
                began = calendar.timegm(time.strptime(started[:19], "%Y-%m-%dT%H:%M:%S"))
                if time.time() > began + float(job["timeout"]) + 60:
                    continue
            names.append(f.parent.name)
        except (OSError, ValueError, TypeError, AttributeError) as e:
            problems.append(f"{f} 讀不了（{type(e).__name__}）")
    return names, problems


def pane_env():
    """主 session 在 Orca 時 worker 開在 Herdr.app（agent-dispatch 第 5 節），mux.py 要指定 hc 才查得到。"""
    e = os.environ
    if e.get("ORCA_TERMINAL_HANDLE") and not (e.get("HC_TERMINAL_ID") or e.get("HERDR_PANE_ID") or e.get("MUX_BACKEND")):
        return {**e, "MUX_BACKEND": "hc"}
    return None


def pane_running(panes):
    problems = []
    env = pane_env()
    for ident in reversed(panes):
        if remaining() < 1:
            problems.append("pane worker 太多或後端太慢，沒查完")
            break
        out = mux("wait", ident, "--timeout", "1", timeout=min(5, remaining()), env=env)[1]
        try:
            status = json.loads(out)["status"]
        except (ValueError, KeyError, TypeError):
            status = None
        if status in PANE_BUSY:
            return ident, problems
        if status not in PANE_QUIET:
            problems.append(f"查不到 pane {ident} 的狀態")
    return None, problems


def idle_verdict(line, ledger, cwd, since):
    """帳本最後一行：ok／idle／drift（格式認不得）；後兩者都要擋。阻塞、問使用者行要本回合寫的（看帳本修改時間）。"""
    if IDLE_TAG not in line:
        return "idle"
    m = IDLE_RE.search(line.strip().rstrip("`"))
    if not m:
        return "drift"
    if m.group("why"):
        return "ok" if ledger.stat().st_mtime >= since - 0.05 else "idle"
    out = Path(native(m.group("out").strip().strip("`")))
    for p in [out] if out.is_absolute() else [ledger.parent / out, Path(cwd or ".") / out]:
        if p.is_file() and p.resolve() != ledger.resolve() and p.stat().st_mtime >= since - 0.05:  # 容許檔案系統時間粒度
            return "ok"
    return "idle"


def agents_running(data):
    """Stop 輸入裡還在跑的 subagent／workflow／teammate 的 id（沒有 id 給空字串）。"""
    return [t.get("id", "") for t in data.get("background_tasks") or []
            if isinstance(t, dict) and t.get("type") in AGENT_TASKS and t.get("status", "running") == "running"]


def idle_check(data, st):
    """回傳 (擋下訊息, 提示訊息)。st 是唯讀快照；在鎖外呼叫（查 pane 可能很慢）。"""
    if data.get("stop_hook_active"):
        return None, None
    who = [f"subagent {i}".strip() for i in agents_running(data)]
    ledger = find_ledger(st, data.get("cwd"))
    problems = []
    if ledger:
        names, problems = bg_running(ledger)
        who += [f"背景 worker {n}" for n in names]
    pane, more = pane_running(st.get("panes", []))
    problems += more
    if pane:
        who.append(f"pane worker {pane}")
    note = "；".join(problems)
    if not ledger:
        note = "；".join(filter(None, ["找不到帳本（.tmp/*/plan.md，第一行要是「模式＝自動駕駛」）", note]))
    elif who:
        lines = [x for x in ledger.read_text(encoding="utf-8-sig", errors="replace").splitlines() if x.strip()]
        line = lines[-1] if lines else ""
        verdict = idle_verdict(line, ledger, data.get("cwd"), st.get("turn_at") or st.get("bound_at", 0))
        if verdict != "ok":
            msg = BLOCK_MSG.format(who="、".join(who), ledger=ledger)
            if verdict == "drift":
                msg += f" 目前最後一行格式認不得：{line.strip()[:80]}"
            return msg, None
    return None, f"autopilot 不閒置檢查放行，但這次沒查完整：{note}" if note else None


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
    from_report = prompt.startswith(REPORT_TAGS)  # 內文的「暫停」「自動駕駛」不當成使用者指令
    if from_report:
        st = active(path)
    elif from_script:
        st = bind(path) if "自動駕駛" in prompt and not (load(path) or {}).get("paused") else active(path)
    elif PAUSE_RE.search(prompt) and len(prompt) <= 30:
        if load(path) is not None or any(STATE_DIR.glob("*.json")):  # 沒用過自動駕駛就不留狀態
            pause(path)
        return
    else:
        m = START_RE.match(prompt)
        ledger = None
        if m and "自動駕駛" in prompt:
            ledger, why = resume_check(m.groupdict().get("ledger"), data.get("cwd"))
            if why:  # 擋下這則接回訊息，不啟用；系統通知讓離開的使用者看得到
                log(why)
                notify(why[:120])
                print(why, file=sys.stderr)
                sys.exit(2)
        st = bind(path) if m else active(path)
        if st is not None and ledger:
            st["ledger"] = ledger
        if st is None and load(path) is None:
            retire_cleared()
    if st:
        st.pop("cleared", None)  # /resume 回到 /clear 過的對話：又活了
        st["token"] = None  # 有動靜就解除看門狗，回合結束（Stop）再上
        st["turn_at"] = time.time()  # 背景工作回報也會觸發本事件，一樣算新回合
        if not (from_script or from_report):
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
    if writes_ledger(data):
        st["ledger"] = ledger_written(data)
    pane = spawned_pane(data)
    if pane and pane not in st.get("panes", []):
        st["panes"] = st.get("panes", []) + [pane]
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
              f"[autopilot hook] {msg}在這個 commit 邊界換手：照 agent-ops:unattended 的 skills/unattended/references/autopilot.md「換新 session」做，段沒做完也換。"
              }}, ensure_ascii=False))


def spawn_watchdog(path, token):
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.name == "nt":
        # 不用 DETACHED_PROCESS：沒有主控台的看門狗，每開一個子程序 Windows 就彈一個視窗
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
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
    if mode_ended(find_ledger(st, data.get("cwd"))):
        st["token"] = None
        save(path, st)
        return
    if agents_running(data):  # 交回時有新回合、Stop 會再開看門狗；長時間推理沒有工具呼叫，不該當閒置
        st["token"] = None
        save(path, st)
        return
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
            if st.get("cleared"):  # 放棄喚醒：沒有接班對話要等了
                path.unlink(missing_ok=True)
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
        if pane.startswith(ORCA_PANE):
            sent, why = orca_send(pane, text)
            log(f"喚醒 {pane}：{'已送出' if sent else '沒送出 ' + why}")
        else:
            code, out = mux("send", pane, "--text", text)
            log(f"喚醒 {pane}：exit {code} {out.strip()[:200]}")


def main():
    if sys.argv[1:2] == ["watchdog"]:
        watchdog(Path(sys.argv[2]), sys.argv[3])
        return
    DEADLINE[0] = time.monotonic() + BUDGET
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    sid, event = data.get("session_id"), data.get("hook_event_name")
    if not sid:
        return
    path = state_path(sid)
    if needs_pane(event, data, path):
        my_pane()
    block = note = None
    st = active(path) if event == "Stop" else None
    if st is not None:
        try:
            block, note = idle_check(data, st)
        except Exception as e:  # 檢查壞了就放行，看門狗照開
            log(f"不閒置檢查例外：{type(e).__name__}: {e}")
            note = f"autopilot 不閒置檢查失敗（{type(e).__name__}），這次放行"
        with locked():  # 查詢期間被暫停或有新回合：這次判斷作廢，也不替新回合開看門狗
            now = active(path)
            if now is None or now.get("turn_at") != st.get("turn_at"):
                return
    if block:
        print(block, file=sys.stderr)
        sys.exit(2)
    if note:
        log(note)
        print(json.dumps({"systemMessage": note}, ensure_ascii=False))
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
    elif event == "SessionEnd" and data.get("reason") == "clear":
        # /clear 是換新：舊看門狗留著，新 session 沒接上時由它喚醒；使用者改做別的事就撤（retire_cleared）
        st = load(path)
        if st and st.get("token"):  # 沒有看門狗在等就不用標
            st["cleared"] = True
            save(path, st)
    elif event == "SessionEnd":
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
        main()
    except Exception as e:  # hook 不得擋住 session；失敗記在 log 並讓使用者看得到
        log(f"例外：{type(e).__name__}: {e}")
        print(json.dumps({"systemMessage": f"autopilot hook 失敗（{type(e).__name__}），換手提醒與看門狗可能沒作用；見 {STATE_DIR / 'log.txt'}"}, ensure_ascii=False))
