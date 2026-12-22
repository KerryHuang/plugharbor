"""Session 團隊：工作卡與名冊的核心（只用標準庫）。

狀態目錄（不進任何 repo）：$XDG_STATE_HOME/agent-team，Windows 退回 %LOCALAPPDATA%\\agent-team，
其他退回 ~/.local/state/agent-team；測試用 AGENT_TEAM_DIR 覆寫。
  cards/<id>.md     卡本體：frontmatter 每行「鍵: JSON 值」＋固定六節
  roster.json       名冊快取（以卡為準，每次寫入後重建）
  held/<sid>.json   這個 session 持有哪些卡（續約、被接手提示只讀它）
  archive/          封存的卡
  .lock             寫入互斥鎖（Windows msvcrt、POSIX fcntl）
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

LEASE = timedelta(minutes=30)
NO_PANE_GRACE = timedelta(hours=4)
ARCHIVE_AFTER = timedelta(days=14)
RENEW_SLACK = timedelta(minutes=5)  # 續約節流：上次續約不到 5 分鐘就不寫
SECTIONS = ("職責", "已拍板的決定", "排除過的方向", "進度", "下一步", "收件匣")
FIELDS = ("id", "repo", "title", "scope", "status", "holder", "lease_until", "previous",
          "blocked_reason", "parent", "depth", "updated")
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]*--[a-z0-9][a-z0-9-]*")
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
INBOX_OPEN = re.compile(r"^\s*- \[ \]")


class TeamError(Exception):
    def __init__(self, kind, hint="", **data):
        super().__init__(f"{kind}: {hint}" if hint else kind)
        self.kind, self.hint, self.data = kind, hint, data


# ---- 時間 ----

def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def now_utc():
    return datetime.now(timezone.utc)


def parse_time(s):
    """ISO 字串轉 aware datetime；naive 當 UTC；壞值回 None。"""
    try:
        dt = datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---- 狀態目錄與鎖 ----

def state_dir(env=None):
    env = os.environ if env is None else env
    if env.get("AGENT_TEAM_DIR"):
        return Path(env["AGENT_TEAM_DIR"])
    if env.get("XDG_STATE_HOME"):
        base = Path(env["XDG_STATE_HOME"])
    elif sys.platform == "win32":
        base = Path(env.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path.home() / ".local" / "state"
    return base / "agent-team"


class Lock:
    """state/.lock 的互斥鎖；程序結束時作業系統自動釋放。逾時拋 TeamError("lock_timeout")。"""

    def __init__(self, state, timeout=None):
        self.path = Path(state) / ".lock"
        if timeout is None:
            timeout = float(os.environ.get("TEAM_LOCK_TIMEOUT") or 10)
        self.timeout = timeout
        self.fh = None

    def _try(self):
        if sys.platform == "win32":
            import msvcrt
            self.fh.seek(0)
            msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+b")
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                self._try()
                return self
            except OSError:
                if time.monotonic() >= deadline:
                    self.fh.close()
                    raise TeamError("lock_timeout", f"{self.path} 被占用超過 {self.timeout} 秒")
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            if sys.platform == "win32":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        finally:
            self.fh.close()


def _atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    # Windows：別的程序正開著目標檔讀取時 os.replace 會 PermissionError；讀取都很短，退避重試
    for wait in (0.02, 0.05, 0.1, 0.2, 0.4, 0.8, None):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if wait is None:
                try:
                    tmp.unlink()
                except OSError:
                    pass
                raise
            time.sleep(wait)


# ---- 卡 ----

def blank_card(cid, repo, title, now=None, scope=None, parent="", depth=0):
    now = now or now_utc()
    return {
        "id": cid, "repo": repo, "title": title,
        "scope": scope or {"paths": [], "features": [], "tickets": [], "keywords": []},
        "status": "active", "holder": None, "lease_until": "", "previous": None,
        "blocked_reason": "", "parent": parent, "depth": depth, "updated": iso(now),
        "body": "".join(f"## {s}（最後更新 {iso(now)}）\n\n" if s == "進度" else f"## {s}\n\n"
                        for s in SECTIONS),
    }


def parse_card(text):
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        raise TeamError("corrupt", "缺 frontmatter")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise TeamError("corrupt", "frontmatter 沒有結尾")
    card = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        key, sep, val = line.partition(":")
        if not sep:
            raise TeamError("corrupt", f"frontmatter 行格式錯：{line[:40]}")
        try:
            card[key.strip()] = json.loads(val.strip())
        except ValueError:
            raise TeamError("corrupt", f"{key.strip()} 不是 JSON")
    if not isinstance(card.get("id"), str):
        raise TeamError("corrupt", "缺 id")
    card["body"] = "\n".join(lines[end + 1:])
    return card


def dump_card(card):
    head = [f"{k}: {json.dumps(card.get(k), ensure_ascii=False)}" for k in FIELDS]
    return "---\n" + "\n".join(head) + "\n---\n" + card.get("body", "")


def card_path(state, cid):
    return Path(state) / "cards" / f"{cid}.md"


def load_card(state, cid):
    if not ID_RE.fullmatch(cid or ""):
        raise TeamError("usage", f"卡 id 格式不符：{cid!r}")
    try:
        text = card_path(state, cid).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise TeamError("not_found", f"找不到卡 {cid}")
    return parse_card(text)


def save_card(state, card):
    _atomic_write(card_path(state, card["id"]), dump_card(card))


def load_all(state):
    out = []
    d = Path(state) / "cards"
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.md")):
        try:
            out.append(parse_card(p.read_text(encoding="utf-8")))
        except (TeamError, OSError, UnicodeDecodeError) as e:
            print(f"team: 略過損毀卡檔 {p.name}: {e}", file=sys.stderr)
    return out


def _heading_index(lines, name):
    for i, line in enumerate(lines):
        if line == f"## {name}" or line.startswith(f"## {name}（"):
            return i
    return None


def _section_end(lines, start):
    for j in range(start + 1, len(lines)):
        if lines[j].startswith("## "):
            return j
    return len(lines)


def section_get(body, name):
    lines = body.split("\n")
    i = _heading_index(lines, name)
    if i is None:
        return ""
    return "\n".join(lines[i + 1:_section_end(lines, i)]).strip()


def section_set(body, name, text, append=False, now=None):
    if name not in SECTIONS:
        raise TeamError("usage", f"沒有「{name}」這一節，可用：{'、'.join(SECTIONS)}")
    if any(line.startswith("## ") for line in text.strip().splitlines()):  # 照寫入（strip）與讀回（\r 變換行）後的樣子判
        raise TeamError("usage", "文字裡不能有「## 」開頭的行（會被當成卡的節標題）")
    lines = body.split("\n")
    i = _heading_index(lines, name)
    if append:
        old = section_get(body, name)
        text = f"{old}\n{text}" if old else text
    text = text.strip()
    head = f"## {name}（最後更新 {iso(now or now_utc())}）" if name == "進度" else f"## {name}"
    block = [head, ""] + ([text, ""] if text else [])
    if i is None:
        if lines and lines[-1] != "":
            lines.append("")
        return "\n".join(lines + block)
    return "\n".join(lines[:i] + block + lines[_section_end(lines, i):])


def merge_inbox(old, new):
    """持有者整節改寫收件匣時，把舊節裡未勾、新文字裡完全沒提到的事項補回（讀卡之後別人 deliver 進來的）。"""
    def content(line):
        return re.sub(r"^\s*- \[[ xX]\]\s*", "", line).strip()
    seen = {content(l) for l in new.split("\n") if l.strip()}
    keep = [l for l in old.split("\n") if INBOX_OPEN.match(l) and content(l) not in seen]
    return "\n".join([new.rstrip("\n")] + keep) if keep else new


def inbox_count(body):
    return sum(1 for line in section_get(body, "收件匣").split("\n") if INBOX_OPEN.match(line))


def close_inbox(body):
    """結案：未勾的收件匣事項勾掉並註明沒處理。回 (新本文, 沒處理的事項)。"""
    left, lines = [], []
    for line in section_get(body, "收件匣").split("\n"):
        if INBOX_OPEN.match(line):
            text = re.sub(r"^\s*- \[ \]\s*", "", line).strip()
            left.append(text)
            line = f"- [x] {text}（結案時未處理）"
        lines.append(line)
    return (section_set(body, "收件匣", "\n".join(lines)) if left else body), left


# ---- 名冊 ----

def roster_entry(card):
    return {k: card.get(k) for k in ("id", "repo", "title", "status", "holder", "lease_until",
                                     "updated", "blocked_reason")} | {
        "inbox": inbox_count(card.get("body", ""))}


def _roster(state):
    return {"updated": iso(now_utc()), "cards": [roster_entry(c) for c in load_all(state)]}


def rebuild_roster(state):
    _atomic_write(Path(state) / "roster.json",
                  json.dumps(_roster(state), ensure_ascii=False, indent=2) + "\n")


def read_roster(state):
    """讀名冊快取；讀不到或壞掉就由卡重建（唯讀，不落檔）。"""
    try:
        data = json.loads((Path(state) / "roster.json").read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("cards"), list):
            return data
    except (OSError, ValueError):
        pass
    return _roster(state)


def log_hook_error(exc, where, state=None):
    """hook 仍 fail-open，但把例外留在狀態目錄的 hook-errors.log，壞了查得到。"""
    try:
        p = Path(state or state_dir()) / "hook-errors.log"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(f"{iso(now_utc())} {where} {type(exc).__name__}: {exc}\n")
    except OSError:
        pass


# ---- 身分、租約、持有索引 ----

def pane_of(env):
    if env.get("HC_TERMINAL_ID"):
        return "hc", env["HC_TERMINAL_ID"]
    if env.get("HERDR_ENV") == "1" and env.get("HERDR_PANE_ID"):
        return "herdr", env["HERDR_PANE_ID"]
    if env.get("ORCA_TERMINAL_HANDLE"):
        return "orca", env["ORCA_TERMINAL_HANDLE"]
    return "", ""


# ---- Orca 喚醒的分頁：帶不進環境變數，派工資料記在以 terminal handle 命名的檔 ----

def _pane_record_path(state, handle):
    if not handle or "/" in handle or "\\" in handle or handle.startswith("."):
        return None
    return Path(state) / "wake" / "by-pane" / f"{handle}.json"


def save_pane_record(state, handle, depth, done):
    path = _pane_record_path(state, handle)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"depth": depth, "done": str(done)}), encoding="utf-8")
    os.replace(tmp, path)


def pane_record(env=None):
    """本分頁的派工紀錄 {"depth", "done"}；沒有或讀不懂回 {}。"""
    env = os.environ if env is None else env
    path = _pane_record_path(state_dir(env), env.get("ORCA_TERMINAL_HANDLE") or "")
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def me(env=None, payload=None, sid=None, name="", cli="claude"):
    env = os.environ if env is None else env
    mux, pane = pane_of(env)
    sid = ((payload or {}).get("session_id") or sid or env.get("CLAUDE_CODE_SESSION_ID")
           or env.get("CLAUDE_SESSION_ID") or (f"pane:{mux}:{pane}" if pane else ""))
    if not sid:
        raise TeamError("usage", "認不出自己是哪個 session：加 --sid <自訂代號>")
    return {"sid": sid, "name": name or "", "pane": pane, "mux": mux, "cli": cli}


def holder_label(holder):
    if not holder:
        return "-"
    return holder.get("name") or (holder.get("sid") or "")[:8] or "-"


def effective_state(card, now, alive=None):
    """回 done／vacant／active／blocked／stale（租約過期但持有者未確認不在）。

    alive(holder) 回 True／False／None（查不到）；None 或沒 pane 時，最後心跳超過 4 小時才算空缺。
    """
    status = card.get("status")
    if status == "done":
        return "done"
    holder = card.get("holder")
    if status == "vacant" or not holder:
        return "vacant"
    lease = parse_time(card.get("lease_until"))
    if lease and now <= lease:
        return "blocked" if status == "blocked" else "active"
    if holder.get("pane") and alive:
        found = alive(holder)
        if found is True:
            return "stale"
        if found is False:
            return "vacant"
    last = (lease - LEASE) if lease else parse_time(card.get("updated"))
    if last is None or now - last > NO_PANE_GRACE:
        return "vacant"
    return "stale"


def _held_path(state, sid):
    return Path(state) / "held" / (re.sub(r"[^A-Za-z0-9_.-]", "_", sid) + ".json")


def held_get(state, sid):
    try:
        data = json.loads(_held_path(state, sid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    cards = data.get("cards") if isinstance(data, dict) else None
    return [c for c in cards if isinstance(c, str)] if isinstance(cards, list) else []


def _held_write(state, sid, ids):
    p = _held_path(state, sid)
    if ids:
        _atomic_write(p, json.dumps({"cards": ids}, ensure_ascii=False) + "\n")
    else:
        try:
            p.unlink()
        except FileNotFoundError:
            pass


def held_add(state, sid, cid):
    ids = held_get(state, sid)
    if cid not in ids:
        _held_write(state, sid, ids + [cid])


def held_remove(state, sid, cid):
    ids = held_get(state, sid)
    if cid in ids:
        _held_write(state, sid, [x for x in ids if x != cid])


def _beat_action(card, who, now, throttle):
    """回 None（不用動）、"drop"（卡不見了，靜默移出索引）、"lost"（被接手或被別人釋放）、"renew"。

    自己 release 時已先移出自己的索引，所以索引裡的卡不再由自己持有＝別人動了它。
    """
    if card is None:
        return "drop"
    holder = card.get("holder") or {}
    if card.get("status") in ("vacant", "done") or holder.get("sid") != who["sid"]:
        return "lost"
    lease = parse_time(card.get("lease_until"))
    if throttle and lease and lease - now > LEASE - RENEW_SLACK:
        return None
    return "renew"


def _try_load(state, cid):
    try:
        return load_card(state, cid)
    except TeamError:
        return None


def beat(state, who, now, throttle=True, notify=True):
    """續約自己持有的卡；回 {"renewed": [id], "lost": [{"id","by"}]}（lost 已移出索引，by 空字串＝被釋放）。

    notify=False（Stop：沒辦法輸出提示）只續約，被接手的卡留在索引，等下一個能輸出的事件再回報。
    """
    res = {"renewed": [], "lost": []}
    ids = held_get(state, who["sid"])
    if not ids:
        return res
    # 不上鎖先看一遍：全部都不用動就不拿鎖（hook 每次工具呼叫都會走到這裡）
    acts = [_beat_action(_try_load(state, c), who, now, throttle) for c in ids]
    if all(a is None or (a == "lost" and not notify) for a in acts):
        return res
    with Lock(state):
        for cid in held_get(state, who["sid"]):
            card = _try_load(state, cid)
            act = _beat_action(card, who, now, throttle)
            if act == "lost" and not notify:
                continue
            if act in ("drop", "lost"):
                held_remove(state, who["sid"], cid)
                if act == "lost":
                    h = card.get("holder")
                    res["lost"].append({"id": cid, "by": holder_label(h) if h else ""})
            elif act == "renew":
                card["lease_until"] = iso(now + LEASE)
                save_card(state, card)
                res["renewed"].append(cid)
        if res["renewed"] or res["lost"]:
            rebuild_roster(state)
    return res


def resume_by_pane(state, who, now):
    """/clear 後：同一個 pane 的新 session 接續持有原本的卡；回接續的卡 id。"""
    if not who.get("pane"):
        return []

    def mine(c):
        h = c.get("holder") or {}
        return (c.get("status") in ("active", "blocked") and h.get("pane") == who["pane"]
                and h.get("mux") == who["mux"] and h.get("sid") != who["sid"])

    if not any(mine(c) for c in read_roster(state)["cards"]):
        return []
    out = []
    with Lock(state):
        for card in load_all(state):
            if not mine(card):
                continue
            card["holder"] = dict(card["holder"], sid=who["sid"], name=who.get("name") or "")
            card["lease_until"] = iso(now + LEASE)
            save_card(state, card)
            held_add(state, who["sid"], card["id"])
            out.append(card["id"])
        if out:
            rebuild_roster(state)
    return out


# ---- M2：上限、帳本、範圍比對、信任、額度 ----

DEFAULT_LIMITS = {"max_live_panes": 3, "max_wakes_per_day": 8, "max_depth": 2,
                  "card_wake_cooldown_minutes": 60}
LIVE_WINDOW = timedelta(days=7)      # 只看近 7 天的 wake 算活著的 pane
INFLIGHT = timedelta(minutes=5)      # 已預約、還沒 spawned 的 wake 在這段時間內算活


def load_limits(state):
    """limits.json 缺檔或缺鍵用預設；未知鍵、非整數、負數拋 corrupt（拼錯不能默默失效）。"""
    p = Path(state) / "limits.json"
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return dict(DEFAULT_LIMITS)
    try:
        data = json.loads(text)
    except ValueError:
        raise TeamError("corrupt", f"{p} 不是 JSON")
    if not isinstance(data, dict):
        raise TeamError("corrupt", f"{p} 要是物件")
    out = dict(DEFAULT_LIMITS)
    for k, v in data.items():
        if k not in DEFAULT_LIMITS:
            raise TeamError("corrupt", f"{p} 有不認得的鍵 {k}（可用：{'、'.join(DEFAULT_LIMITS)}）")
        if type(v) is not int or v < 0:
            raise TeamError("corrupt", f"{p} 的 {k} 要是非負整數：{v!r}")
        out[k] = v
    return out


def ensure_limits_file(state):
    p = Path(state) / "limits.json"
    if not p.exists():
        _atomic_write(p, json.dumps(DEFAULT_LIMITS, indent=2) + "\n")


def ledger_append(state, entry, now=None):
    """附加一行帳本（呼叫端持鎖）；回補上 ts 的 entry。"""
    row = {"ts": iso(now or now_utc()), **entry}
    p = Path(state) / "ledger.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def ledger_read(state, since):
    out = []
    try:
        fh = open(Path(state) / "ledger.jsonl", encoding="utf-8")
    except FileNotFoundError:
        return out
    with fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                ts = parse_time(row.get("ts"))
            except (ValueError, AttributeError):
                row, ts = None, None
            if not isinstance(row, dict) or ts is None:
                print(f"team: 略過 ledger.jsonl 第 {n} 行（格式不對）", file=sys.stderr)
                continue
            if ts >= since:
                out.append(row)
    return out


def wake_stats(entries, now, alive):
    """從帳本算：today（本地今天成功預約的 wake 數）、live（還活著的團隊 pane）、
    last_wake（每張卡最近一次 wake）、sends／queued（本地今天）。alive(row) 回 True／False／None。"""
    midnight = now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    failed = {e.get("wid") for e in entries if e.get("action") == "wake_failed"}
    spawned = {e.get("wid"): e for e in entries if e.get("action") == "spawned"}
    st = {"today": 0, "live": [], "last_wake": {}, "sends": 0, "queued": 0}
    for e in entries:
        ts = parse_time(e.get("ts"))
        act = e.get("action")
        if ts is None:
            continue
        if act in ("send", "queued"):
            if ts >= midnight:
                st["sends" if act == "send" else "queued"] += 1
            continue
        if act != "wake" or e.get("wid") in failed:
            continue
        if ts >= midnight and not e.get("attended"):
            st["today"] += 1
        to = e.get("to")
        if to and (to not in st["last_wake"] or ts > st["last_wake"][to]):
            st["last_wake"][to] = ts
        if now - ts > LIVE_WINDOW:
            continue
        sp = spawned.get(e.get("wid"))
        if sp:
            row = {"wid": e["wid"], "pane": sp.get("pane"), "mux": sp.get("mux"), "to": to}
            got = alive(row)
            if got is not False:  # 查不到寧可算活著；另外標出來，上限擋住時才看得出原因
                st["live"].append(row if got else {**row, "unknown": True})
        elif now - ts <= INFLIGHT:
            st["live"].append({"wid": e["wid"], "pane": None, "mux": None, "to": to})
    return st


def user_spoke_after(sid, when, env=None):
    """Claude Code transcript 裡，when 之後使用者有沒有親自打字（含 ! 指令與斜線指令）。
    找不到 transcript、空檔或有讀不懂的行回 None。其他 session 的訊息與背景任務通知不算。"""
    env = os.environ if env is None else env
    root = Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    logs = list(root.glob(f"*/{sid}.jsonl")) if sid else []
    if not logs:
        return None
    seen = False
    for log in logs:
        with open(log, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                    seen = True
                    if d.get("type") != "user" or d.get("isMeta") or d.get("isSidechain"):
                        continue
                    content = d.get("message", {}).get("content")
                    typed = (d.get("origin") or {}).get("kind") == "human" or (
                        isinstance(content, str) and content.startswith(("<bash-input>", "<command-name>")))
                    ts = parse_time(str(d.get("timestamp")).replace("Z", "+00:00"))
                except (ValueError, AttributeError):
                    return None  # 可能是還沒寫完的新訊息
                if typed and (ts is None or ts > when):  # 時間看不懂就當有，寧可不關
                    return True
    return False if seen else None


def _mentions(word, blob):
    """word 出現在 blob（casefold）；結尾是數字的詞不吃更長號碼（#1 不算 #12）。"""
    w = (word or "").casefold()
    if not w:
        return False
    return re.search(re.escape(w) + (r"(?!\d)" if w[-1:].isdigit() else ""), blob) is not None


def _rel_to(path, repo):
    p = path.replace("\\", "/")
    r = (repo or "").replace("\\", "/").rstrip("/")
    if re.match(r"^(/|[A-Za-z]:/)", p):
        if r and (p.casefold().startswith(r.casefold() + "/")):
            return p[len(r) + 1:]
        return None
    return p[2:] if p.startswith("./") else p


def match_cards(cards, text="", paths=(), feature="", ticket=""):
    """依序比票號 → 功能名 → 路徑 → 關鍵字，回第一個有命中的層的全部卡；結案的卡不比。"""
    tower_dir = str(Path(__file__).resolve().parents[2] / "tower" / "scripts")
    if tower_dir not in sys.path:
        sys.path.insert(0, tower_dir)
    import tower
    blob = (text or "").casefold()
    live = [c for c in cards if c.get("status") != "done"]

    def scope(c, k):
        return [s for s in ((c.get("scope") or {}).get(k) or []) if isinstance(s, str) and s]

    def by_ticket(c):
        return any((ticket and t.casefold() == ticket.casefold()) or _mentions(t, blob)
                   for t in scope(c, "tickets"))

    def by_feature(c):
        return any((feature and f.casefold() == feature.casefold()) or (f.casefold() in blob)
                   for f in scope(c, "features"))

    def by_path(c):
        rels = [r for r in (_rel_to(p, c.get("repo")) for p in paths or ()) if r]
        return any(tower.match(r, g) for r in rels for g in scope(c, "paths"))

    def by_keyword(c):
        return any(k.casefold() in blob for k in scope(c, "keywords"))

    for name, test in (("ticket", by_ticket), ("feature", by_feature), ("path", by_path),
                       ("keyword", by_keyword)):
        hits = [{"id": c["id"], "by": name} for c in live if test(c)]
        if hits:
            return hits
    return []


def _real(path):
    return os.path.normcase(os.path.realpath(os.path.expanduser(str(path))))


def trusted(path, env=None):
    """path 或任一上層通過 Claude Code 信任對話框（~/.claude.json 的 hasTrustDialogAccepted）。"""
    env = os.environ if env is None else env
    base = env.get("CLAUDE_CONFIG_DIR")
    home = env.get("HOME") or env.get("USERPROFILE") or str(Path.home())
    f = Path(base, ".claude.json") if base else Path(home, ".claude.json")
    try:
        projects = json.loads(f.read_text(encoding="utf-8")).get("projects", {})
    except (OSError, ValueError, AttributeError):
        return False
    if not isinstance(projects, dict):
        return False
    ok = {_real(k) for k, v in projects.items() if isinstance(v, dict) and v.get("hasTrustDialogAccepted")}
    p = Path(_real(path))
    return any(str(d) in ok for d in (p, *p.parents))


def dispatch_state_path(env=None):
    """agent-dispatch 的額度封鎖狀態檔（與 route.mjs statePath 同規則）。"""
    env = os.environ if env is None else env
    if env.get("XDG_STATE_HOME"):
        return Path(env["XDG_STATE_HOME"], "agent-dispatch", "state.json")
    if sys.platform == "win32":
        return Path(env.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local", "agent-dispatch", "state.json")
    return Path.home() / ".local" / "state" / "agent-dispatch" / "state.json"


def quota_blocked(cli, now, env=None):
    """cli 在 agent-dispatch 封鎖中就回到期時間（ISO），否則 None。狀態檔讀不到＝沒封鎖。"""
    try:
        data = json.loads(dispatch_state_path(env).read_text(encoding="utf-8"))
        until = data["blocks"][cli]["until"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(until, (int, float)):
        return None
    t = datetime.fromtimestamp(until / 1000, timezone.utc)
    return iso(t) if t > now else None


def wake_model(routing_path):
    """routing.json 的 implement 那一級裡第一個 claude 候選：(model, effort)。"""
    try:
        r = json.loads(Path(routing_path).read_text(encoding="utf-8"))
        tier = r["tiers"][r["types"]["implement"]]
    except (OSError, ValueError, KeyError, TypeError):
        raise TeamError("corrupt", f"讀不到 {routing_path} 的 implement 等級")
    for c in tier:
        if isinstance(c, dict) and c.get("cli") == "claude" and c.get("model") and c.get("effort"):
            return c["model"], c["effort"]
    raise TeamError("corrupt", f"{routing_path} 的 implement 等級沒有 claude 候選")


def own_depth(env=None):
    env = os.environ if env is None else env
    raw = env.get("AGENT_TEAM_DEPTH") or str(pane_record(env).get("depth") or 0)
    if not raw.isdigit():
        raise TeamError("usage", f"AGENT_TEAM_DEPTH 不是非負整數：{raw!r}")
    return int(raw)
