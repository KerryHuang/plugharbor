#!/usr/bin/env python3
"""Session 團隊 CLI：工作卡與名冊（M1）。stdout 一律 JSON（roster、board 沒加 --json 時例外）。

  card new --slug S --title T [--repo 路徑] [--paths ...] [--features ...] [--tickets ...] [--keywords ...]
  card claim ID [--force]
  card update ID (--section 節 --text 文字 [--append] | --status active|blocked [--reason 原因]) [--force]
  card release ID [--done] [--force]
  beat
  roster [--repo 路徑] [--json]
  board [--json]

共用：--sid（認不出 session 時自訂代號）、--name（顯示名，建議用 ListAgents 名稱）、--cli。
exit：0 成功、1 其他錯誤（含鎖逾時）、2 用法、3 被拒（held／stale／done／not_holder）、4 已存在、5 找不到卡。
環境變數：AGENT_TEAM_DIR 覆寫狀態目錄、TEAM_MUX 換掉 mux.py（測試用）、TEAM_LOCK_TIMEOUT 鎖等待秒數。
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOWER_PY = HERE.parents[1] / "tower" / "scripts" / "tower.py"
MUX_PY = HERE.parents[1] / "agent-dispatch" / "scripts" / "mux.py"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(TOWER_PY.parent))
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
    script = os.environ.get("TEAM_MUX") or str(MUX_PY)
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


def tower_link(card, cwd):
    """cwd 與卡同 repo 時，把卡 id 掛到此 worktree 的塔台航班（沒有航班就照 scope.paths 起飛）。"""
    loc = tower.locate(cwd)
    if not loc or not same_repo(cwd, card["repo"]):
        return None
    if tower.find_flight(loc[2], loc[0]):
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


# ---- card ----

def holder_of(who, now, since=None):
    return {"sid": who["sid"], "name": who["name"], "pane": who["pane"], "mux": who["mux"],
            "cli": who["cli"], "since": since or T.iso(now)}


def whoami(a):
    return T.me(sid=a.sid, name=a.name, cli=a.cli)


def cmd_new(a, state, now):
    if not T.SLUG_RE.fullmatch(a.slug):
        raise T.TeamError("usage", f"--slug 只能小寫英數與連字號：{a.slug!r}")
    root = repo_root(a.repo or os.getcwd())
    short = re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", Path(root).name.lower())).strip("-") or "repo"
    cid = f"{short}--{a.slug}"
    who = whoami(a)
    scope = {"paths": [p.replace("\\", "/") for p in a.paths or []], "features": a.features or [],
             "tickets": a.tickets or [], "keywords": a.keywords or []}
    with T.Lock(state):
        if T.card_path(state, cid).exists():
            raise T.TeamError("exists", f"卡 {cid} 已存在，要接手用 card claim")
        card = T.blank_card(cid, root, a.title, now=now, scope=scope)
        card["holder"] = holder_of(who, now)
        card["lease_until"] = T.iso(now + T.LEASE)
        T.held_add(state, who["sid"], cid)  # 先寫索引：卡寫失敗時索引多一筆，續約會靜默清掉
        T.save_card(state, card)
        T.rebuild_roster(state)
    emit({"id": cid, "path": str(T.card_path(state, cid)), "tower": tower_link(card, os.getcwd())})


def _is_mine(holder, who):
    return holder.get("sid") == who["sid"] or bool(
        who["pane"] and holder.get("pane") == who["pane"] and holder.get("mux") == who["mux"])


def cmd_claim(a, state, now):
    who = whoami(a)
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
        if card.get("status") == "vacant":
            card["status"] = "active"
        T.held_add(state, who["sid"], a.id)
        T.save_card(state, card)
        T.rebuild_roster(state)
    emit({"id": a.id, "previous": card["previous"] if holder and not mine else None,
          "tower": tower_link(card, os.getcwd())})


def cmd_update(a, state, now):
    if not (a.section or a.status) or bool(a.section) != (a.text is not None):
        raise T.TeamError("usage", "要給 --section 加 --text，或 --status")
    who = whoami(a)
    with T.Lock(state):
        card = T.load_card(state, a.id)
        is_holder = (card.get("holder") or {}).get("sid") == who["sid"]
        inbox_drop = a.section == "收件匣" and a.append and not a.status
        if not (is_holder or a.force or inbox_drop):
            raise T.TeamError("not_holder", f"卡 {a.id} 不是你持有；只能 --section 收件匣 --append",
                              holder=card.get("holder"))
        if a.section:
            card["body"] = T.section_set(card["body"], a.section, a.text, a.append, now)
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
        T.save_card(state, card)
        T.rebuild_roster(state)
    emit({"id": a.id, "status": card["status"]})


def cmd_beat(a, state, now):
    emit(T.beat(state, whoami(a), now, throttle=False))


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
    """空缺或結案超過 14 天、收件匣沒有未勾項目的卡搬到 archive/；回封存的 id。"""
    for c in T.load_all(state):
        T.effective_state(c, now, mux_alive)  # 先在鎖外查存活
    out = []
    with T.Lock(state):
        for c in T.load_all(state):
            if T.effective_state(c, now, mux_alive) not in ("vacant", "done"):
                continue
            if T.inbox_count(c.get("body", "")):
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


def cmd_board(a, state, now):
    archived = archive_idle(state, now) if (Path(state) / "cards").is_dir() else []
    groups = {}
    for c in T.load_all(state):
        row = T.roster_entry(c) | {"state": T.effective_state(c, now, mux_alive)}
        groups.setdefault(c["repo"], []).append(row)
    if a.json:
        emit({"repos": groups, "archived": archived})
        return
    if not groups:
        print("（沒有工作卡）")
    for repo, rows in sorted(groups.items(), key=lambda kv: Path(kv[0]).name.lower()):
        print(f"== {Path(repo).name}  ({repo})")
        for r in rows:
            blocked = f"  卡住：{r['blocked_reason']}" if r["state"] == "blocked" and r["blocked_reason"] else ""
            who = T.holder_label(r["holder"])
            if r["state"] == "vacant" and r["holder"]:
                who = f"-（原 {who}）"  # 租約過期、持有者確認不在，只是還沒人接
            print(f"{r['id']}  {r['title']}  {r['state']}  {who}  "
                  f"{_local(r['updated'])}  收件匣 {r['inbox']}{blocked}")
    if archived:
        print(f"已封存 {len(archived)} 張：{'、'.join(archived)}")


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
