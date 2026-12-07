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
    if any(line.startswith("## ") for line in text.split("\n")):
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


def inbox_count(body):
    return sum(1 for line in section_get(body, "收件匣").split("\n") if INBOX_OPEN.match(line))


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
    return "", ""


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
