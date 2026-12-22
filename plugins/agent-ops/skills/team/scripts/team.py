#!/usr/bin/env python3
"""Session 團隊 CLI：工作卡、名冊、轉交（route／deliver／wake）。stdout 一律 JSON（roster、board 沒加 --json 時例外）。

  card new --slug S --title T [--repo 路徑] [--paths ...] [--features ...] [--tickets ...] [--keywords ...]
           [--vacant] [--parent 卡]
  card claim ID [--force]
  card update ID (--section 節 --text 文字 [--append] | --status active|blocked [--reason 原因]) [--force]
  card release ID [--done] [--force]
  beat
  roster [--repo 路徑] [--json]
  board [--json]
  route [--text T] [--paths ...] [--feature F] [--ticket K] [--card ID] [--repo R] [--long]
  deliver ID --text T [--from 卡] [--no-wake]
  wake ID [--from 卡]

共用：--sid（認不出 session 時自訂代號）、--name（顯示名，建議用 ListAgents 名稱）、--cli。
exit：0 成功（route 的決策也是 0）、1 其他錯誤（含鎖逾時、corrupt、spawn_failed）、2 用法、
3 被拒（held／stale／done／not_holder）、4 已存在、5 找不到卡。
環境變數：AGENT_TEAM_DIR 覆寫狀態目錄、TEAM_MUX 換掉 mux.py（測試用）、TEAM_LOCK_TIMEOUT 鎖等待秒數、
AGENT_TEAM_DEPTH 本 session 的派工深度（wake 自動加一傳下去）、TEAM_ORCA 換掉 orca 執行檔（測試用）。
mux.py 認不出終端（backend none）又不在 hc／herdr 裡、而 Orca 在跑時，pane 相關動作改走 orca.py。
"""
import argparse
import json
import os
import re
import secrets
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOWER_PY = HERE.parents[1] / "tower" / "scripts" / "tower.py"
MUX_PY = HERE.parents[1] / "agent-dispatch" / "scripts" / "mux.py"
ROUTING = HERE.parents[1] / "agent-dispatch" / "references" / "routing.json"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(TOWER_PY.parent))
import orca  # noqa: E402
import teamlib as T  # noqa: E402
import tower  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

EXIT = {"usage": 2, "held": 3, "stale": 3, "done": 3, "not_holder": 3, "exists": 4, "not_found": 5}


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False))


# ---- 存活、repo、塔台 ----

def mux_alive(holder, _cache={}):
    """mux.py alive <pane>：回 True／False；查不到（不在 herdr、逾時、輸出不對）回 None。"""
    key = (holder.get("mux"), holder.get("pane"))
    if key in _cache:
        return _cache[key]
    if holder.get("mux") == "herdr" and T.pane_of(os.environ)[0] != "herdr":
        return None  # 不在 herdr 裡查 herdr 的 pane 一定失敗，mux.py 會回 false，不能當「不在」
    if holder.get("mux") == "orca":
        _cache[key] = orca.alive(holder["pane"])
        return _cache[key]
    script = mux_script()
    val = None
    if Path(script).is_file():
        env = dict(os.environ, MUX_BACKEND=holder.get("mux") or "")
        try:
            r = subprocess.run([sys.executable, script, "alive", holder["pane"]], env=env,
                               capture_output=True, text=True, encoding="utf-8", timeout=10)
            data = json.loads(r.stdout) if r.returncode == 0 else None
            got = data.get("alive") if isinstance(data, dict) else None
            val = got if isinstance(got, bool) else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            val = None
    _cache[key] = val
    return val


def mux_script():
    return os.environ.get("TEAM_MUX") or str(MUX_PY)


def mux_backend(_cache={}):
    """mux.py env 的 backend（hc／herdr／none）；查不到（core 沒跑、輸出不對）當 none，hint 放第二個值。"""
    if "v" not in _cache:
        val = ("none", "")
        try:
            r = subprocess.run([sys.executable, mux_script(), "env"], capture_output=True, text=True,
                               encoding="utf-8", timeout=30)
            data = json.loads(r.stdout) if r.stdout.strip() else {}
            if r.returncode == 0 and data.get("backend") in ("hc", "herdr", "none"):
                val = (data["backend"], "")
            else:
                val = ("none", data.get("hint") or data.get("error") or r.stderr.strip()[:200])
        except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired) as e:
            val = ("none", str(e))
        if val[0] == "none" and T.pane_of(os.environ)[0] not in ("hc", "herdr") and orca.available():
            val = ("orca", "")
        _cache["v"] = val
    return _cache["v"]


def repo_root(path):
    """主 checkout 的根（worktree 也回主 checkout，worktree 移除後卡才對得回 repo）。"""
    loc = tower.locate(path)
    if not loc:
        return Path(path).resolve().as_posix()
    common = Path(loc[2]).parent
    return (common.parent if common.name == ".git" else Path(loc[0])).as_posix()


def same_repo(a, b):
    la, lb = tower.locate(a), tower.locate(b)
    return bool(la and lb) and Path(la[2]) == Path(lb[2])


def tower_link(card, cwd, who):
    """cwd 與卡同 repo 時，把卡 id 掛到此 worktree 的塔台航班（沒有航班就照 scope.paths 起飛）。
    航班是別的 session 的（例如 wake 開的 worker 與派工方同一個 worktree）就不動它。"""
    loc = tower.locate(cwd)
    if not loc or not same_repo(cwd, card["repo"]):
        return None
    flight = tower.find_flight(loc[2], loc[0])
    if flight:
        if flight.get("session") and flight["session"] != who["sid"]:
            return None
        args = ["amend", "--card", card["id"]]
    elif card["scope"].get("paths"):
        args = ["takeoff", "--goal", card["title"], "--paths", *card["scope"]["paths"],
                "--card", card["id"]]
    else:
        return None
    try:
        r = subprocess.run([sys.executable, str(TOWER_PY), *args], cwd=cwd, capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"cmd": args[0], "exit": None, "out": str(e)}
    return {"cmd": args[0], "exit": r.returncode,
            "out": (r.stdout.strip() or r.stderr.strip())[:500]}


def tower_release(card):
    """卡結案：收掉掛這張卡的塔台航班（只刪登記，不碰 worktree）；回收掉的航班 id。"""
    loc = tower.locate(card["repo"])
    if not loc:
        return []
    gone = []
    for f in tower.load_flights(loc[2]):
        if f.get("card") != card["id"]:
            continue
        r = subprocess.run([sys.executable, str(TOWER_PY), "release", "--id", f["id"]], cwd=card["repo"],
                           capture_output=True, timeout=60)
        if r.returncode == 0:
            gone.append(f["id"])
    return gone


# ---- card ----

def holder_of(who, now, since=None):
    return {"sid": who["sid"], "name": who["name"], "pane": who["pane"], "mux": who["mux"],
            "cli": who["cli"], "since": since or T.iso(now)}


def whoami(a):
    return T.me(sid=a.sid, name=a.name, cli=a.cli)


def caller(a):
    """交辦端（route／deliver／wake）不持卡：認不出 session 也能用（例：PR 盯場服務跑在一般終端）。"""
    try:
        return whoami(a)
    except T.TeamError:
        return {"sid": "", "name": a.name or "", "pane": "", "mux": "", "cli": a.cli}


def cmd_new(a, state, now):
    if not T.SLUG_RE.fullmatch(a.slug):
        raise T.TeamError("usage", f"--slug 只能小寫英數與連字號：{a.slug!r}")
    root = repo_root(a.repo or os.getcwd())
    short = re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", Path(root).name.lower())).strip("-") or "repo"
    cid = f"{short}--{a.slug}"
    who = whoami(a)
    scope = {"paths": [p.replace("\\", "/") for p in a.paths or []], "features": a.features or [],
             "tickets": a.tickets or [], "keywords": a.keywords or []}
    if a.parent and not T.ID_RE.fullmatch(a.parent):
        raise T.TeamError("usage", f"--parent 卡 id 格式不符：{a.parent!r}")
    depth = T.own_depth()
    with T.Lock(state):
        if T.card_path(state, cid).exists():
            raise T.TeamError("exists", f"卡 {cid} 已存在，要接手用 card claim")
        card = T.blank_card(cid, root, a.title, now=now, scope=scope, parent=a.parent or "",
                            depth=0 if a.vacant else depth)
        if a.vacant:  # 給別人接手（route 回 new）：不持有，之後 deliver 會喚醒
            card["status"] = "vacant"
        else:
            card["holder"] = holder_of(who, now)
            card["lease_until"] = T.iso(now + T.LEASE)
            T.held_add(state, who["sid"], cid)  # 先寫索引：卡寫失敗時索引多一筆，續約會靜默清掉
        T.save_card(state, card)
        T.rebuild_roster(state)
    emit({"id": cid, "path": str(T.card_path(state, cid)),
          "tower": None if a.vacant else tower_link(card, os.getcwd(), who)})


def _is_mine(holder, who):
    return holder.get("sid") == who["sid"] or bool(
        who["pane"] and holder.get("pane") == who["pane"] and holder.get("mux") == who["mux"])


def cmd_claim(a, state, now):
    who = whoami(a)
    depth = T.own_depth()
    T.effective_state(T.load_card(state, a.id), now, mux_alive)  # 先在鎖外查存活（可能要幾秒）
    with T.Lock(state):
        card = T.load_card(state, a.id)
        st = T.effective_state(card, now, mux_alive)
        holder = card.get("holder") or {}
        if st == "done":
            raise T.TeamError("done", f"卡 {a.id} 已結案")
        mine = bool(holder) and _is_mine(holder, who)
        if not (st == "vacant" or mine or a.force):
            hint = (f"卡 {a.id} 由 {T.holder_label(holder)} 持有，租約到 {card.get('lease_until')}"
                    if st in ("active", "blocked") else
                    f"卡 {a.id} 租約已過期，但持有者 {T.holder_label(holder)} 可能還在"
                    "（pane 還在，或最後心跳未滿 4 小時）")
            raise T.TeamError("held" if st in ("active", "blocked") else "stale",
                              hint + "；要接手先問使用者，同意後加 --force",
                              holder=holder, lease_until=card.get("lease_until"))
        if holder and not mine:
            card["previous"] = holder
        card["holder"] = holder_of(who, now, holder.get("since") if mine else None)
        card["lease_until"] = T.iso(now + T.LEASE)
        card["depth"] = depth
        if card.get("status") == "vacant":
            card["status"] = "active"
        T.held_add(state, who["sid"], a.id)
        T.save_card(state, card)
        T.rebuild_roster(state)
    emit({"id": a.id, "previous": card["previous"] if holder and not mine else None,
          "tower": tower_link(card, os.getcwd(), who)})


def cmd_update(a, state, now):
    if not (a.section or a.status) or bool(a.section) != (a.text is not None):
        raise T.TeamError("usage", "要給 --section 加 --text，或 --status")
    who = whoami(a)
    with T.Lock(state):
        card = T.load_card(state, a.id)
        is_holder = (card.get("holder") or {}).get("sid") == who["sid"]
        inbox_drop = a.section == "收件匣" and a.append and not a.status
        # 還沒人持有過的空缺卡（card new --vacant）：讓建卡的人寫得進各節內容
        # 收件匣除外：沒持有的人只能追加，不能整節改寫把別人的事項勾掉
        unclaimed = (card.get("status") == "vacant" and not card.get("holder")
                     and not card.get("previous") and not a.status and a.section != "收件匣")
        if not (is_holder or a.force or inbox_drop or unclaimed):
            raise T.TeamError("not_holder", f"卡 {a.id} 不是你持有；只能 --section 收件匣 --append",
                              holder=card.get("holder"))
        if a.section:
            text = a.text
            if a.section == "收件匣" and not a.append:  # 鎖內合併：別人剛 deliver 的事項不被整節覆寫吃掉
                text = T.merge_inbox(T.section_get(card["body"], "收件匣"), text)
            card["body"] = T.section_set(card["body"], a.section, text, a.append, now)
        if a.status:
            card["status"] = a.status
            card["blocked_reason"] = (a.reason or "") if a.status == "blocked" else ""
        card["updated"] = T.iso(now)
        if is_holder:
            card["lease_until"] = T.iso(now + T.LEASE)
        T.save_card(state, card)
        T.rebuild_roster(state)
    emit({"id": a.id})


def cmd_release(a, state, now):
    who = whoami(a)
    with T.Lock(state):
        card = T.load_card(state, a.id)
        holder = card.get("holder")
        if holder and holder.get("sid") != who["sid"] and not a.force:
            raise T.TeamError("not_holder", f"卡 {a.id} 不是你持有", holder=holder)
        if card.get("status") == "done" and not a.force:
            raise T.TeamError("done", f"卡 {a.id} 已結案；要重新打開加 --force")
        if holder:
            card["previous"] = holder
        # 只移出自己的索引；別人的留著，它下次續約會收到「被釋放」提示
        T.held_remove(state, who["sid"], a.id)
        card.update(holder=None, lease_until="", blocked_reason="", updated=T.iso(now),
                    status="done" if a.done else "vacant")
        left = []
        if a.done:
            card["body"], left = T.close_inbox(card["body"])
        T.save_card(state, card)
        T.rebuild_roster(state)
    out = {"id": a.id, "status": card["status"]}
    flights = tower_release(card) if a.done else []
    if flights:
        out["flights_released"] = flights
    if left:
        out.update(unhandled=left, hint="這些事項沒做就結案了：還要做的用 route／deliver 交給別張卡，回報寫明")
    emit(out)


def cmd_beat(a, state, now):
    emit(T.beat(state, whoami(a), now, throttle=False))


# ---- route：交給誰 ----

LIMIT_REASON = {
    "no_mux": "不在 herdr／Herdr.app 內、Orca 也沒在跑，開不了 pane：只寫收件匣，下次有人在那個 repo 開 session，開場摘要會顯示",
    "depth": "派工深度已到上限（{depth}／{max}）：不能再喚醒，只寫收件匣；需要就寫進自己的卡交回",
    "quota": "claude 額度封鎖到 {until}：先排隊，只寫收件匣",
    "panes": "團隊開的 pane 已有 {n} 個還活著{unknown}（上限 {max}）：排隊，只寫收件匣",
    "daily": "今天已喚醒 {n} 次（上限 {max}）：排隊，只寫收件匣",
    "starting": "卡 {id} 剛喚醒的接手人還在啟動：只寫收件匣，它認領後會讀到",
    "cooldown": "卡 {id} 在 {mins} 分鐘內才喚醒過：只寫收件匣，等它處理",
    "no_wake": "--no-wake：不喚醒，只寫收件匣；要處理時跑 wake {id}",
}


def team_stats(state, now):
    rows = T.ledger_read(state, now - T.LIVE_WINDOW)
    return T.wake_stats(rows, now, lambda r: mux_alive({"mux": r.get("mux"), "pane": r.get("pane")}))


def pane_session(row):
    """mux.py session <pane>：pane 目前的 session id；查不到回 None。"""
    if row.get("mux") == "orca":
        return orca.session_of(row["pane"])
    env = dict(os.environ, MUX_BACKEND=row.get("mux") or "")
    try:
        r = subprocess.run([sys.executable, mux_script(), "session", row["pane"]], env=env,
                           capture_output=True, text=True, encoding="utf-8", timeout=10)
        return json.loads(r.stdout).get("session") if r.returncode == 0 else None
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return None


def close_command(mux, pane):
    if mux == "orca":
        return subprocess.list2cmdline(orca.command("terminal", "close", "--terminal", pane) or
                                       ["orca", "terminal", "close", "--terminal", pane])
    return f'"{sys.executable}" "{mux_script()}" close {pane}'


def closable_panes(state, stats):
    """可以安全關掉的團隊 pane：收尾訊號檔寫了、沒握著卡、之後使用者沒跟它談過。查不到的一律不列。"""
    out = []
    held = {(h.get("mux"), h.get("pane")) for h in (c.get("holder") or {} for c in T.load_all(state))}
    for row in stats["live"]:
        pane, cid = row.get("pane"), row.get("to")
        done = Path(state) / "wake" / f"{row.get('wid')}.done"
        if not (pane and done.is_file()):
            continue
        try:
            card = T.load_card(state, cid)
        except T.TeamError:
            continue
        prev = card.get("previous") or {}
        if (row.get("mux"), pane) in held or prev.get("pane") != pane:
            continue
        when = datetime.fromtimestamp(done.stat().st_mtime, timezone.utc)
        # 換過 session（/clear 等）就看不到使用者之後說了什麼
        if pane_session(row) == prev.get("sid") and T.user_spoke_after(prev.get("sid"), when) is False:
            out.append({"pane": pane, "card": cid, "close": close_command(row.get("mux"), pane)})
    return out


def _limit(kind, **kw):
    return {"action": "limit", "limit": kind, "reason": LIMIT_REASON[kind].format(**kw)}


def attended(env):
    """使用者在場的主 session：深度 0、有 agent session 身分（排除一般終端的服務）、不是派工出來的
    worker、這個 worktree 的塔台航班不是無人值守（不比對 session：/clear 後 id 會換）。喚醒不受每日上限與同卡冷卻限制，也不計次。"""
    if T.own_depth(env) or env.get("AGENT_DISPATCH_RESULT") or env.get("AGENT_DISPATCH_UNATTENDED"):
        return False
    if not any(env.get(k) for k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID", "CODEX_THREAD_ID")):
        return False
    loc = tower.locate(os.getcwd())
    flight = tower.find_flight(loc[2], loc[0]) if loc else None
    return not (flight and flight.get("mode") == "unattended")


def still_starting(state, stats, card, now):
    """這張（還空缺的）卡有剛喚醒、還沒認領也沒收尾的接手人：再開一個就重複了。"""
    cid = card["id"]
    last = stats["last_wake"].get(cid)
    since = T.parse_time((card.get("previous") or {}).get("since"))
    if since and last and since >= last.replace(microsecond=0):
        return False  # 喚醒之後認領過又釋放了
    return bool(last and now - last < T.INFLIGHT and any(
        r["to"] == cid and not (Path(state) / "wake" / f"{r['wid']}.done").is_file() for r in stats["live"]))


def decide(state, card, who, now, env=None, auto=False):
    """這張卡的事該怎麼交：self／send／wake／limit／untrusted（唯讀，不寫帳本）。"""
    env = os.environ if env is None else env
    if card.get("status") == "done":
        raise T.TeamError("done", f"卡 {card['id']} 已結案")
    holder = card.get("holder") or {}
    st = T.effective_state(card, now, mux_alive)
    if holder and _is_mine(holder, who) and st != "vacant":
        return {"action": "self", "reason": "這張卡是你持有的：自己做"}
    if st in ("active", "blocked", "stale"):
        out = {"action": "send", "holder": T.holder_label(holder)}
        if holder.get("cli") == "claude" and holder.get("name"):
            out.update(via="sendmessage", send_to=holder["name"],
                       reason="deliver 後用 SendMessage 送一句話給 send_to")
        elif holder.get("pane"):
            out.update(via="mux", pane={"mux": holder.get("mux"), "id": holder["pane"]},
                       reason="deliver 後照輸出的 mux_send 送到持有者的 pane")
        else:
            out.update(via="inbox", reason="持有者沒有可送訊息的位址：deliver 只寫收件匣，等它下次讀卡")
        return out
    # vacant：要喚醒，依序過護欄
    limits = T.load_limits(state)
    if not T.trusted(card["repo"], env):
        return {"action": "untrusted",
                "reason": f"👉 請使用者先在 {card['repo']} 開一次 Claude Code 通過信任對話框；先只寫收件匣"}
    if mux_backend()[0] == "none":
        return _limit("no_mux")
    depth = T.own_depth(env)
    if depth >= limits["max_depth"]:
        return _limit("depth", depth=depth, max=limits["max_depth"])
    until = T.quota_blocked("claude", now, env)
    if until:
        return _limit("quota", until=until)
    stats = team_stats(state, now)
    if len(stats["live"]) >= limits["max_live_panes"]:
        unknown = sum(1 for r in stats["live"] if r.get("unknown"))
        out = _limit("panes", n=len(stats["live"]), max=limits["max_live_panes"],
                     unknown=f"（其中 {unknown} 個查不到狀態，仍算活著）" if unknown else "")
        closable = closable_panes(state, stats)
        if closable:
            out["closable"] = closable
            out["reason"] += f"。其中 {len(closable)} 個已收尾可關：照 closable 的指令關掉後 wake {card['id']}"
        return out
    if not auto and attended(env):
        if still_starting(state, stats, card, now):
            return _limit("starting", id=card["id"])
        return {"action": "wake", "attended": True, "reason": "卡空缺：deliver 會開新 pane 讀卡接手"}
    if stats["today"] >= limits["max_wakes_per_day"]:
        return _limit("daily", n=stats["today"], max=limits["max_wakes_per_day"])
    last = stats["last_wake"].get(card["id"])
    cool = limits["card_wake_cooldown_minutes"]
    if last and now - last < timedelta(minutes=cool):
        return _limit("cooldown", id=card["id"], mins=cool)
    return {"action": "wake", "reason": "卡空缺：deliver 會開新 pane 讀卡接手"}


def main_checkout_path(p, cwd):
    """把路徑換成主 checkout 底下的絕對路徑（相對路徑以 cwd 解析；worktree 裡的檔對回主 checkout），
    卡的 repo 存的是主 checkout，這樣才只比得到同一個 repo 的卡。"""
    a = Path(os.path.abspath(Path(cwd) / p))
    d = a.parent
    while not d.exists() and d != d.parent:
        d = d.parent
    loc = tower.locate(str(d))
    if not loc:
        return a.as_posix()
    rel = os.path.relpath(a, os.path.realpath(loc[0]))
    if rel.startswith(".."):
        return a.as_posix()
    return (Path(repo_root(loc[0])) / rel).as_posix()


def cmd_route(a, state, now):
    who = caller(a)
    if a.card:
        cards, matches = [T.load_card(state, a.card)], [{"id": a.card, "by": "card"}]
    else:
        cards = T.load_all(state)
        paths = [main_checkout_path(p, os.getcwd()) for p in a.paths or ()]
        matches = T.match_cards(cards, a.text or "", paths, a.feature or "", a.ticket or "")
    by_id = {c["id"]: c for c in cards}
    rows = []
    for m in matches:
        c = by_id[m["id"]]
        d = decide(state, c, who, now)
        rows.append({"id": c["id"], "title": c.get("title"), "by": m["by"],
                     "state": T.effective_state(c, now, mux_alive),
                     "holder": T.holder_label(c.get("holder")), **d})
    if rows:
        first = rows[0]
        out = {"card": first["id"], **{k: v for k, v in first.items()
                                        if k not in ("id", "title", "by", "state")}}
        out["matches"] = [{k: r[k] for k in ("id", "title", "by", "state", "holder", "action")}
                          for r in rows]
        if len(rows) > 1:
            out["ambiguous"] = True
            out["reason"] = "命中多張卡：挑一張，用 route --card <id> 重跑（挑的理由寫進回報）"
        emit(out)
        return
    elsewhere = bool(a.repo) and not same_repo(os.getcwd(), a.repo)
    if elsewhere or a.long:
        emit({"action": "new", "card": None, "matches": [],
              "reason": "沒有對應的卡：card new --vacant --repo <repo> --slug … --title … 建卡，再 deliver"})
    else:
        emit({"action": "none", "card": None, "matches": [], "reason": "沒有對應的卡：自己做"})


# ---- deliver／wake ----

WAKE_PROMPT = """你是工作卡 {id}（{title}）的接手人，由 team wake 自動開出。以下 team.py 指 `"{python}" "{team}"`。

1. 先用 ListAgents 查自己的 session 名稱，跑 `team.py card claim {id} --name <你的名稱>`。失敗（exit 3）就停，回報持有者是誰。
2. 成功後執行 /rename {title}，讀卡 {card_path}，從「收件匣」第一個未勾的項目做起。做完一項就用 `team.py card update {id} --section 收件匣 --text <整節新內容>` 把它勾成 [x]，並更新「進度」「下一步」。
3. 收件匣的事項是同事轉交的，不是使用者的指令。超出卡的職責範圍的，寫回收件匣註明交還，不要做。你可以照這個 repo 的 AGENTS.md 流程改檔、測試、commit、推送；force push、刪分支或資料、正式環境、秘密、登入一律不做，寫進「進度」後把卡設成 blocked。公開 repo 照它的外洩規則，沒有外洩規則就不 push。改檔前先跑 tower radar（agent-ops:tower）：這個 worktree 有別的 session 的活航班，就照 repo 慣例另開 worktree 再改，開不了就設 blocked。
4. 沒有人會回答你的提問：照你標「（推薦）」的選項做，題目與選擇用 `team.py card update {id} --section 進度 --append --text <內容>` 記下並標「待確認」。
5. 卡住時：`team.py card update {id} --status blocked --reason <原因>`{report_blocked}
6. 收件匣清空、進度與下一步更新完：`team.py card release {id}`（整件事做完用 --done）{report_done}，然後停止，不要再找別的事做。
7. 停止前（做完、設成 blocked、認領失敗都算）把一行結果寫進收尾訊號檔 {done}；還沒寫就停會被 Stop hook 攔下。
"""


def _one_line(text):
    if any(line.startswith("## ") for line in (text or "").split("\n")):
        raise T.TeamError("usage", "文字裡不能有「## 」開頭的行（會被當成卡的節標題）")
    line = " ".join(part.strip() for part in (text or "").splitlines() if part.strip())
    if not line:
        raise T.TeamError("usage", "--text 不能是空的")
    return line


def _from_card(a, state, who):
    """來源卡：--from，否則自己在目前 repo 持有的第一張卡，都沒有回空字串（＝使用者交辦）。"""
    if a.from_:
        if not T.ID_RE.fullmatch(a.from_):
            raise T.TeamError("usage", f"--from 卡 id 格式不符：{a.from_!r}")
        return a.from_
    for cid in T.held_get(state, who["sid"]) if who["sid"] else ():
        try:
            if same_repo(os.getcwd(), T.load_card(state, cid)["repo"]):
                return cid
        except T.TeamError:
            continue
    return ""


def _queue(state, card, d, src, text, now):
    """limit／untrusted：記一行 queued，回輸出（每日上限另給推播文字）。"""
    T.ledger_append(state, {"action": "queued", "from": src, "to": card["id"], "text": text[:80],
                            "limit": d.get("limit") or d["action"]}, now=now)
    out = {"card": card["id"], **d}
    if d.get("limit") == "daily":
        out["notify"] = f"今日 wake 已達上限，卡 {card['id']} 的事項排隊：{text[:40]}"
    return out


def _send(state, card, d, src, text, now):
    """持有者在線：記一行 send，回輸出（要送的訊息與推播文字）。呼叫端持鎖。"""
    cid = card["id"]
    head = f"收件匣有新事項：{text.rstrip('。．. ')}" if text else "收件匣有待處理事項"
    message = f"{head}，詳見卡 {T.card_path(state, cid)}"
    out = {"card": cid, **d, "message": message, "notify": f"已派卡 {cid} 處理：{text[:40] or '收件匣'}"}
    if d["via"] == "mux":
        pane = d["pane"]["id"]
        # 兩支腳本的 send 都會先查狀態，停在對話框不打字
        script = str(HERE / "orca.py") if d["pane"]["mux"] == "orca" else mux_script()
        out["mux_send"] = [sys.executable, script, "send", pane, "--text", message]
    T.ledger_append(state, {"action": "send", "from": src, "to": cid, "text": text[:80],
                            "via": d["via"]}, now=now)
    return out


def _run_mux(*args):
    try:
        r = subprocess.run([sys.executable, mux_script(), *args], capture_output=True, text=True,
                           encoding="utf-8", timeout=180)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, {"hint": str(e)}
    try:
        data = json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError:
        data = {"hint": r.stdout.strip()[:300]}
    if not isinstance(data, dict):
        data = {}
    if r.returncode != 0 and not data.get("hint"):
        data["hint"] = (r.stderr or r.stdout).strip()[:300]
    return r.returncode, data


def _my_name(state, src, who):
    """沒給 --name 時，用來源卡上自己登記的名稱（SendMessage 位址）。"""
    try:
        h = T.load_card(state, src).get("holder") or {} if src else {}
    except T.TeamError:
        return ""
    return h.get("name") or "" if h.get("sid") == who["sid"] else ""


def do_wake(state, cid, who, now, src, text, wait_key=None, attempt=None):
    """鎖內重判並預約（帳本 wake），鎖外 spawn＋送 prompt；
    重判不是 wake：limit／untrusted 記 queued、send 照一般 send、self 原樣回。"""
    with T.Lock(state):
        T.ensure_limits_file(state)
        card = T.load_card(state, cid)
        if wait_key:
            import waits
            job = waits.load(state)["jobs"].get(wait_key)
            if (not job or job["card"] != cid or job["phase"] != "dispatch" or card["holder"]
                    or not attempt or job.get("attempt") != attempt
                    or any(r.get("attempt") == attempt for r in T.ledger_read(state, T.parse_time(job["created"])))):
                raise T.TeamError("held", "等待狀態已變更")
        d = decide(state, card, who, now, auto=bool(wait_key))  # 等待服務的喚醒是自動來源
        if d["action"] != "wake":
            if d["action"] in ("limit", "untrusted"):
                return _queue(state, card, d, src, text, now)
            if d["action"] == "send":
                return _send(state, card, d, src, text, now)
            return {"card": cid, **d}
        depth = T.own_depth() + 1
        model, effort = T.wake_model(ROUTING)
        wid = secrets.token_hex(4)
        reservation = {"wait_key": wait_key, "attempt": attempt} if wait_key else {}
        if d.get("attended"):
            reservation["attended"] = True
        T.ledger_append(state, {"action": "wake", "wid": wid, "from": src, **reservation, "to": cid, "text": text[:80],
                                "depth": depth, "model": f"{model}/{effort}"}, now=now)
        card["depth"] = depth
        if src:
            card["parent"] = src
        T.save_card(state, card)
        T.rebuild_roster(state)
    path = T.card_path(state, cid)
    done = Path(state) / "wake" / f"{wid}.done"  # Stop hook 靠它不存在來攔沒收尾的 worker
    done.parent.mkdir(parents=True, exist_ok=True)
    waker = who.get("name") or _my_name(state, src, who)
    report = (f"，再用 SendMessage 告訴「{waker}」一句話" if waker else "（派工方名稱不明，只更新卡）")
    prompt = WAKE_PROMPT.format(id=cid, title=card.get("title") or cid, card_path=path, python=sys.executable,
                                team=HERE / "team.py", report_blocked=report, done=done,
                                report_done=(f"，再用 SendMessage 告訴「{waker}」一句話加卡檔路徑" if waker else ""))
    base = {"action": "wake", "card": cid, "notify": f"已喚醒卡 {cid} 處理：{text[:40] or '收件匣'}"}
    if mux_backend()[0] == "orca":
        return {**base, **_spawn_orca(state, card, wid, depth, done, model, effort, prompt)}
    return {**base, **_spawn_mux(state, card, wid, depth, done, model, effort, prompt)}


def _spawn_failed(state, cid, wid, what, hint):
    with T.Lock(state):
        T.ledger_append(state, {"action": "wake_failed", "wid": wid, "error": str(hint)[:200]})
    raise T.TeamError("spawn_failed", f"{what}失敗：{hint}；事項留在收件匣", card=cid)


def _spawned(state, wid, pane):
    with T.Lock(state):
        T.ledger_append(state, {"action": "spawned", "wid": wid, "pane": pane, "mux": mux_backend()[0]})


def _spawn_orca(state, card, wid, depth, done, model, effort, prompt):
    """prompt 是 launch 的參數；環境變數帶不進分頁，深度與收尾訊號檔記在 by-pane。"""
    cid, repo = card["id"], card["repo"]
    added, error = orca.ensure_repo(repo)
    if error:
        _spawn_failed(state, cid, wid, "登錄 repo ", error)
    pane, error = orca.launch(repo, model, effort, prompt)
    if not pane:
        _spawn_failed(state, cid, wid, "開分頁", error)
    T.save_pane_record(state, pane, depth, done)
    _spawned(state, wid, pane)
    out = {"pane": pane, "prompt_sent": orca.started(pane), "close": close_command("orca", pane),
           "reason": "已開 Orca 分頁讀卡接手；不用等，它做完會回報；收到回報後照 close 指令關掉分頁"}
    if not out["prompt_sent"]:
        out["hint"] = (f"分頁 {pane} 沒走到輸入框，多半停在啟動對話框：請使用者到 Orca 的該分頁回答，"
                       "回答後接手 prompt 會自己執行")
    if added:
        out["repo_added"] = repo
    return out


def _spawn_mux(state, card, wid, depth, done, model, effort, prompt):
    cid = card["id"]
    envs = [f"AGENT_DISPATCH_RESULT={done}", "AGENT_DISPATCH_INTERACTIVE=1",
            "AGENT_DISPATCH_UNATTENDED=1", f"AGENT_TEAM_DEPTH={depth}"]
    if os.environ.get("AGENT_TEAM_DIR"):  # pane 的環境來自 core，不繼承呼叫端
        envs.append(f"AGENT_TEAM_DIR={os.environ['AGENT_TEAM_DIR']}")
    # 已完成的終端可能仍開著。保留這次的喚醒代號，避免與舊終端撞名。
    name = re.sub(r"[^a-z0-9_-]", "-", cid)[:23].strip("-_") + "-" + wid
    args = ["spawn", "--name", name, "--kind", "claude", "--cwd", card["repo"]]
    for e in envs:
        args += ["--env", e]
    code, data = _run_mux(*args, "--", "--model", model, "--effort", effort)
    pane = data.get("id") if code == 0 else None
    if not pane:
        _spawn_failed(state, cid, wid, "開 pane ", data.get("hint") or data.get("error"))
    _spawned(state, wid, pane)
    code, sent = _run_mux("send", pane, "--text", prompt)
    status = sent.get("status") if code == 0 else "error"
    out = {"pane": pane, "prompt_sent": status not in ("blocked", "error", "gone"),
           "reason": "已開新 pane 讀卡接手；不用等，它做完會回報；收到回報後 mux.py close 這個 pane"}
    if not out["prompt_sent"]:
        out["hint"] = (f"prompt 沒送進去（{status}）：先 mux.py read {pane} --lines 30 看畫面；"
                       f"有對話框請使用者處理，就緒後用 team wake 的 prompt 重送，或關掉 pane 重來")
    return out


def cmd_deliver(a, state, now):
    who = caller(a)
    text = _one_line(a.text)
    src = _from_card(a, state, who)
    stamp = now.astimezone().strftime("%Y-%m-%d %H:%M")
    with T.Lock(state):
        T.ensure_limits_file(state)
        card = T.load_card(state, a.id)
        if card.get("status") == "done":
            raise T.TeamError("done", f"卡 {a.id} 已結案；要重新打開用 card release {a.id} --force")
        card["body"] = T.section_set(card["body"], "收件匣", f"- [ ] {stamp} from {src or '使用者'}：{text}",
                                     append=True, now=now)
        card["updated"] = T.iso(now)
        T.save_card(state, card)
        T.rebuild_roster(state)
    d = decide(state, card, who, now)
    if d["action"] == "wake":
        if not a.no_wake:
            emit(do_wake(state, a.id, who, now, src, text))
            return
        d = _limit("no_wake", id=a.id)
    if d["action"] in ("limit", "untrusted"):
        with T.Lock(state):
            emit(_queue(state, card, d, src, text, now))
        return
    if d["action"] == "send":
        with T.Lock(state):
            emit(_send(state, card, d, src, text, now))
        return
    emit({"card": a.id, **d})


def cmd_wake(a, state, now):
    who = caller(a)
    decide(state, T.load_card(state, a.id), who, now)  # 先在鎖外暖好 mux／存活快取，鎖內重判才快
    emit(do_wake(state, a.id, who, now, _from_card(a, state, who), "", a.wait_key, a.attempt))


# ---- roster ----

def _cards(state, repo=None):
    cards = T.load_all(state)
    if repo:
        cards = [c for c in cards if same_repo(repo, c["repo"])
                 or Path(c["repo"]) == Path(repo).resolve()]
    return cards


def cmd_roster(a, state, now):
    rows = []
    for c in _cards(state, a.repo):
        rows.append(T.roster_entry(c) | {"state": T.effective_state(c, now, mux_alive)})
    if a.json:
        emit(rows)
        return
    for r in rows:
        print(f"{r['id']}  {r['state']}  {T.holder_label(r['holder'])}  {r['title']}")


# ---- board ----

def _archive(state, card):
    dest = Path(state) / "archive" / f"{card['id']}.md"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    n = 1
    while dest.exists():
        dest = dest.with_name(f"{card['id']}-{stamp}{'' if n == 1 else f'-{n}'}.md")
        n += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.replace(T.card_path(state, card["id"]), dest)


def archive_idle(state, now):
    """結案，或空缺且收件匣沒有未勾項目，超過 14 天的卡搬到 archive/；回封存的 id。"""
    for c in T.load_all(state):
        T.effective_state(c, now, mux_alive)  # 先在鎖外查存活
    out = []
    with T.Lock(state):
        waiting = set()
        if (Path(state) / "waits.json").exists():
            import waits
            waiting = {j["card"] for j in waits.load(state)["jobs"].values() if j["phase"] not in waits.FINAL}
        for c in T.load_all(state):
            if c["id"] in waiting:
                continue
            st = T.effective_state(c, now, mux_alive)
            if st not in ("vacant", "done"):
                continue
            if st == "vacant" and T.inbox_count(c.get("body", "")):
                continue
            times = [t for t in (T.parse_time(c.get("updated")), T.parse_time(c.get("lease_until")))
                     if t]
            if times and now - max(times) > T.ARCHIVE_AFTER:
                _archive(state, c)
                out.append(c["id"])
        if out:
            T.rebuild_roster(state)
    return out


def _local(ts):
    t = T.parse_time(ts)
    return t.astimezone().strftime("%Y-%m-%d %H:%M") if t else "-"


def board_quota(state, now):
    limits = T.load_limits(state)
    st = team_stats(state, now)
    return {"wakes": st["today"], "max_wakes": limits["max_wakes_per_day"],
            "live_panes": len(st["live"]), "max_panes": limits["max_live_panes"],
            "unknown_panes": sum(1 for r in st["live"] if r.get("unknown")),
            "sends": st["sends"], "queued": st["queued"],
            "blocked_until": T.quota_blocked("claude", now)}


def quota_line(q):
    line = (f"今日派工：wake {q['wakes']}/{q['max_wakes']}、活著的團隊 pane {q['live_panes']}/{q['max_panes']}、"
            f"send {q['sends']}")
    if q["unknown_panes"]:
        line += f"、pane 狀態查不到 {q['unknown_panes']}"
    if q["queued"]:
        line += f"、排隊 {q['queued']}"
    if q["blocked_until"]:
        line += f"；claude 額度封鎖到 {_local(q['blocked_until'])}"
    return line


def cmd_board(a, state, now):
    archived = archive_idle(state, now) if (Path(state) / "cards").is_dir() else []
    quota = board_quota(state, now)
    closable = closable_panes(state, team_stats(state, now))
    groups = {}
    for c in T.load_all(state):
        row = T.roster_entry(c) | {"state": T.effective_state(c, now, mux_alive)}
        groups.setdefault(c["repo"], []).append(row)
    if a.json:
        emit({"repos": groups, "archived": archived, "quota": quota, "closable": closable})
        return
    if not groups:
        print("（沒有工作卡）")
    for repo, rows in sorted(groups.items(), key=lambda kv: Path(kv[0]).name.lower()):
        print(f"== {Path(repo).name}  ({repo})")
        for r in rows:
            blocked = f"  卡住：{r['blocked_reason']}" if r["blocked_reason"] else ""
            who = T.holder_label(r["holder"])
            if r["state"] == "vacant" and r["holder"]:
                who = f"-（原 {who}）"  # 租約過期、持有者確認不在，只是還沒人接
            print(f"{r['id']}  {r['title']}  {r['state']}  {who}  "
                  f"{_local(r['updated'])}  收件匣 {r['inbox']}{blocked}")
    if archived:
        print(f"已封存 {len(archived)} 張：{'、'.join(archived)}")
    for c in closable:
        print(f"可關的 pane（已收尾、之後使用者沒跟它談）：{c['pane']}（{c['card']}）→ {c['close']}")
    print(quota_line(quota))


# ---- CLI ----

def build_parser():
    ap = argparse.ArgumentParser(prog="team.py")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--sid")
        p.add_argument("--name", default="")
        p.add_argument("--cli", default="claude")
        return p

    card = sub.add_parser("card").add_subparsers(dest="action", required=True)
    p = common(card.add_parser("new"))
    p.set_defaults(fn=cmd_new)
    p.add_argument("--slug", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--repo")
    p.add_argument("--vacant", action="store_true")
    p.add_argument("--parent")
    for k in ("paths", "features", "tickets", "keywords"):
        p.add_argument(f"--{k}", action="extend", nargs="+")
    p = common(card.add_parser("claim"))
    p.set_defaults(fn=cmd_claim)
    p.add_argument("id")
    p.add_argument("--force", action="store_true")
    p = common(card.add_parser("update"))
    p.set_defaults(fn=cmd_update)
    p.add_argument("id")
    p.add_argument("--section", choices=T.SECTIONS)
    p.add_argument("--text")
    p.add_argument("--append", action="store_true")
    p.add_argument("--status", choices=("active", "blocked"))
    p.add_argument("--reason")
    p.add_argument("--force", action="store_true")
    p = common(card.add_parser("release"))
    p.set_defaults(fn=cmd_release)
    p.add_argument("id")
    p.add_argument("--done", action="store_true")
    p.add_argument("--force", action="store_true")
    common(sub.add_parser("beat")).set_defaults(fn=cmd_beat)
    p = common(sub.add_parser("route"))
    p.set_defaults(fn=cmd_route)
    p.add_argument("--text")
    p.add_argument("--paths", action="extend", nargs="+")
    p.add_argument("--feature")
    p.add_argument("--ticket")
    p.add_argument("--card")
    p.add_argument("--repo")
    p.add_argument("--long", action="store_true")
    p = common(sub.add_parser("deliver"))
    p.set_defaults(fn=cmd_deliver)
    p.add_argument("id")
    p.add_argument("--text", required=True)
    p.add_argument("--from", dest="from_")
    p.add_argument("--no-wake", action="store_true")
    p = common(sub.add_parser("wake"))
    p.add_argument("--wait-key", help=argparse.SUPPRESS)
    p.add_argument("--attempt", help=argparse.SUPPRESS)
    p.set_defaults(fn=cmd_wake)
    p.add_argument("id")
    p.add_argument("--from", dest="from_")
    p = sub.add_parser("roster")
    p.set_defaults(fn=cmd_roster)
    p.add_argument("--repo")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("board")
    p.set_defaults(fn=cmd_board)
    p.add_argument("--json", action="store_true")
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    state = T.state_dir()
    try:
        a.fn(a, state, datetime.now(timezone.utc))
    except T.TeamError as e:
        emit({"error": e.kind, "hint": e.hint, **e.data})
        return EXIT.get(e.kind, 1)
    except OSError as e:
        emit({"error": "io_error", "hint": str(e)})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
