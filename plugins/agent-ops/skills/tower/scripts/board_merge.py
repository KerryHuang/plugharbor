"""塔台看板的合併規則與總覽（純函式，不碰檔案與子程序）。"""
from __future__ import annotations

from datetime import datetime, timezone
import re

APP_LETTER = {"claude-code": "C", "claude": "C", "codex": "X", "agy": "A", "pi": "P"}
KPI_STATES = ("working", "waiting", "idle", "done", "blocked")
FLIGHT_ORDER = {"flying": 0, "lost": 1, "landed": 2}
LANES = ("attention", "open", "active", "done")


def _norm(path: str | None) -> str:
    """路徑比對鍵：統一斜線；Windows 形式（磁碟代號、UNC）不分大小寫。"""
    text = str(path or "").replace("\\", "/")
    text = text.rstrip("/") or text[:1]
    return text.casefold() if re.match(r"[A-Za-z]:|//", text) else text


def _bare(ident: str | None) -> str:
    """去掉遠端的 `<machine>/` 前綴。"""
    return str(ident or "").rsplit("/", 1)[-1]


def _age(then: float | None, now: datetime) -> int | None:
    return None if then is None else max(0, int(now.timestamp() - then))


def _stamp(text: str | None) -> float | None:
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _row(kind: str, role: str, title: str, state: str, **extra) -> dict:
    return {"kind": kind, "role": role, "app": "", "title": title, "state": state, "age_s": None,
            "terminal": None, "flight": None, "card": None, "progress": None, "subs": [], **extra}


def _terminal_state(terminal: dict) -> str:
    status = terminal.get("status")
    if status == "blocked":  # hc 回報對話框／選單等待中
        return "waiting"
    if "[ ! ]" in (terminal.get("tab_title") or "") and (
            terminal.get("tab_terminals", 1) == 1 or status != "working"):
        return "waiting"
    return status if status in KPI_STATES else "idle"


def _flight_info(flight: dict, now: datetime, repo: str) -> dict:
    return {"id": flight["id"], "goal": flight.get("goal") or "",
            "touched_n": len(flight.get("touched") or []), "state": flight["state"],
            "collision": bool(flight.get("collisions")),
            "with": flight.get("collision_with") or [],
            "landed_age_s": _age(_stamp(flight.get("landed_at")), now), "repo": repo}


class _Machine:
    """單一機器的合併過程：快照索引＋逐步長出的專案。"""

    def __init__(self, snap: dict):
        self.repos = snap.get("repos") or {}
        self.paths = {_norm(k): v for k, v in (snap.get("paths") or {}).items()}
        self.progress = {_norm(k): v for k, v in (snap.get("progress") or {}).items()}
        self.branches = {_norm(v["worktree"]): v.get("branch") or "" for v in self.paths.values()}
        self.projects: dict = {}
        self.known = []  # (比對鍵, worktree, repo 鍵)，供 root 前綴比對
        for key, repo in self.repos.items():
            self.project(key, repo["name"], repo["root"])
            flights = [f.get("worktree") for f in repo["flights"]]
            linked = [v["worktree"] for v in self.paths.values() if v["repo"] == key]
            self.known += [(_norm(w), w, key) for w in [repo["root"], *flights, *linked] if w]

    def project(self, key, name: str, root: str) -> dict:
        return self.projects.setdefault(key, {"name": name, "root": root, "worktrees": {},
                                              "orphans": [], "lost": False})

    def locate(self, cwd: str) -> tuple[str, str] | None:
        """cwd → (repo 鍵, worktree)；先查快照 paths，再以已知 worktree 前綴比對。"""
        target = _norm(cwd)
        if not target:
            return None
        found = self.paths.get(target)
        if found and found["repo"] in self.repos:
            return found["repo"], found["worktree"]
        hits = [k for k in self.known if target == k[0] or target.startswith(k[0].rstrip("/") + "/")]
        if not hits:
            return None
        _, worktree, key = max(hits, key=lambda k: len(k[0]))
        return key, worktree

    def worktree(self, key, path: str, branch: str = "") -> dict:
        return self.projects[key]["worktrees"].setdefault(_norm(path), {
            "path": path, "branch": self.branches.get(_norm(path)) or branch,
            "rows": [], "collisions": set()})


def _terminal_records(machine: _Machine, terminals: list[dict], now: datetime) -> list[dict]:
    records = []
    for terminal in terminals:
        detail = terminal.get("detail") or {}
        cwd = detail.get("cwd") or ""
        found = machine.locate(cwd)
        if found:
            key, path = found
        else:
            key, path = ("space", terminal.get("space")), cwd
            machine.project(key, terminal.get("space") or "", "")
        status_ms = detail.get("status_ms")
        row = _row("terminal", "worker" if terminal.get("name") else "main",
                   detail.get("title") or terminal.get("name") or terminal.get("tab_title") or "",
                   _terminal_state(terminal), app=APP_LETTER.get(terminal.get("app"), ""),
                   age_s=_age(None if status_ms is None else status_ms / 1000, now),
                   terminal=terminal["terminal"])
        records.append({"t": terminal, "key": key, "path": path, "cwd": cwd, "row": row})
    return records


def _attach_flights(machine: _Machine, records: list[dict], sessions: dict, now: datetime) -> list:
    """回 [(航班, 掛載的列, repo 鍵)]；配不上終端的航班成為專案的 orphans。"""
    flights = [(key, f) for key, repo in machine.repos.items() for f in repo["flights"]
               if f["state"] != "released"]
    # 同一終端多班時：flying 優先於 lost、landed，同狀態取心跳最新
    flights.sort(key=lambda item: _stamp(item[1].get("beat")) or 0, reverse=True)
    flights.sort(key=lambda item: FLIGHT_ORDER.get(item[1]["state"], len(FLIGHT_ORDER)))
    attached, rest = [], []

    def pin(record, flight, key):
        # 進度只掛在有航班的列：同 checkout 的其他 session 不是照計畫跑的那個
        record["row"]["flight"] = _flight_info(flight, now, machine.repos[key]["root"])
        record["row"]["progress"] = machine.progress.get(_norm(flight.get("worktree") or record["path"]))

    for key, flight in flights:
        record = next((r for r in records if flight.get("session") and not r["row"]["flight"]
                       and sessions.get(_bare(r["t"]["terminal"])) == flight["session"]), None)
        if record:
            pin(record, flight, key)
            attached.append((flight, record["row"], key))
        else:
            rest.append((key, flight))

    # session 已知屬於某個現存終端的剩餘航班，不可再靠 cwd 改掛
    known = {sessions.get(_bare(r["t"]["terminal"])) for r in records} - {None, ""}
    groups: dict = {}
    for key, flight in rest:
        if flight.get("session") in known:
            continue
        groups.setdefault((key, _norm(flight.get("worktree"))), []).append(flight)
    matched = {}
    for (key, path), group in groups.items():
        # 只看最優先狀態那一層（已排序），舊的 landed 班不擋住正在飛的
        tier = [f for f in group if f["state"] == group[0]["state"]]
        # 候選算 worktree 裡全部終端（含已掛航班的）
        candidates = [r for r in records if r["cwd"] and r["key"] == key and _norm(r["path"]) == path]
        if len(tier) == 1 and len(candidates) == 1 and not candidates[0]["row"]["flight"]:
            matched[id(tier[0])] = candidates[0]

    for key, flight in rest:
        record = matched.get(id(flight))
        if record:
            pin(record, flight, key)
            row = record["row"]
        else:
            state = "working" if flight["state"] == "flying" else flight["state"]
            row = _row("flight", "flight", flight.get("goal") or flight["id"], state,
                       age_s=_age(_stamp(flight.get("beat")), now),
                       flight=_flight_info(flight, now, machine.repos[key]["root"]),
                       worktree=flight.get("worktree"),
                       progress=machine.progress.get(_norm(flight.get("worktree"))))
            machine.projects[key]["orphans"].append(row)
        attached.append((flight, row, key))

    for key, flight in flights:
        if flight["state"] == "lost":
            machine.projects[key]["lost"] = True
        if flight.get("collisions"):
            path = flight.get("worktree") or machine.repos[key]["root"]
            machine.worktree(key, path, flight.get("branch") or "")["collisions"].update(flight["collisions"])
    return attached


def _nest_subs(machine: _Machine, records: list[dict]) -> None:
    """同 worktree 的子終端收進父列；找不到的 id 補佔位子列；其餘放進自己的 worktree。"""
    by_id = {_bare(r["t"]["terminal"]): r for r in records}
    parents: dict = {}
    for parent in records:
        for ident in parent["t"].get("subs") or []:
            child = by_id.get(_bare(ident))
            if child is None:
                parent["row"]["subs"].append(_row(
                    "terminal", "sub", ident, parent["t"].get("status") or "idle",
                    progress=parent["row"]["progress"]))
                continue
            ancestor = parent
            while ancestor is not None and ancestor is not child:  # 避免互為子終端時整組消失
                ancestor = parents.get(id(ancestor))
            same = (child["cwd"] and parent["cwd"] and child["key"] == parent["key"]
                    and _norm(child["path"]) == _norm(parent["path"]))
            if ancestor is None and same and id(child) not in parents:
                parents[id(child)] = parent
                if not child["t"].get("name"):
                    child["row"]["role"] = "sub"
                parent["row"]["subs"].append(child["row"])
    for record in records:
        if id(record) not in parents:
            machine.worktree(record["key"], record["path"])["rows"].append(record["row"])


def _on_pane(record: dict, pane: str) -> bool:
    """卡持有者的 pane（已去前綴、非空）是否就是這個終端。"""
    return pane in (_bare(record["t"]["terminal"]), _bare(record["t"].get("pane")))


def _card_terminals(cards: list[dict], records: list[dict]) -> dict[str, str]:
    """卡 id → 持有者終端；同一終端可對到多張卡。"""
    found = {}
    for card in cards:
        pane = _bare((card.get("holder") or {}).get("pane"))
        if card["state"] == "done" or not pane:
            continue
        record = next((r for r in records if _on_pane(r, pane)), None)
        if record:
            found[card["id"]] = record["row"]["terminal"]
    return found


def _attach_cards(machine: _Machine, cards: list[dict], records: list[dict], flights: list,
                  now: datetime) -> None:
    # blocked 先掛：一列只放一張卡，卡住的不能被擠掉
    for card in sorted((c for c in cards if c["state"] != "done"), key=lambda c: c["state"] != "blocked"):
        pane = _bare((card.get("holder") or {}).get("pane"))
        row = next((r["row"] for r in records if pane and not r["row"]["card"] and _on_pane(r, pane)), None)
        holder = row is not None
        if row is None:
            row = next((row for flight, row, _ in flights
                        if flight.get("card") == card["id"] and not row["card"]), None)
        info = {"id": card["id"], "inbox": card.get("inbox") or 0,
                "blocked_reason": card.get("blocked_reason") or "", "holder": holder}
        if row is not None:
            row["card"] = info
            if card["state"] == "blocked":
                row["base_state"] = row["state"]  # 工作卡卡住不改變終端自己的運行狀態
                row["state"] = "blocked"
            continue
        repo = card.get("repo") or ""
        found = machine.locate(repo)
        if found:
            key = found[0]
        else:  # repo 目錄不在了，卡仍要看得到
            key = ("repo", _norm(repo))
            machine.project(key, _norm(repo).rsplit("/", 1)[-1], repo)
        machine.projects[key]["orphans"].append(_row(
            "card", "card", card.get("title") or card["id"], card["state"], card=info,
            age_s=_age(_stamp(card.get("updated")), now)))


def _walk(rows: list[dict]):
    for row in rows:
        yield row
        yield from _walk(row["subs"])


def _project_rows(project: dict):
    for worktree in project["worktrees"]:
        yield from _walk(worktree["rows"])
    yield from _walk(project["orphans"])


def build_machine(name: str, local: bool, terminals: list[dict], snap: dict | None,
                  fetched_at: str | None, error: str | None, now: datetime | None = None) -> dict:
    """把一台機器的 Herdr 終端與快照合併成看板的一欄；now 只供算經過時間。"""
    now = now or datetime.now(timezone.utc)
    snap = snap or {}
    machine = _Machine(snap)
    records = _terminal_records(machine, terminals, now)
    flights = _attach_flights(machine, records, snap.get("sessions") or {}, now)
    _nest_subs(machine, records)
    _attach_cards(machine, snap.get("cards") or [], records, flights, now)
    card_terminals = _card_terminals(snap.get("cards") or [], records)

    projects = []
    for data in machine.projects.values():
        root = _norm(data["root"])
        worktrees = [{**w, "collisions": sorted(w["collisions"])}
                     for _, w in sorted(data["worktrees"].items(), key=lambda kv: (kv[0] != root, kv[0]))
                     if w["rows"] or w["collisions"]]
        if not worktrees and not data["orphans"]:
            continue  # 沒有任何可看的東西就不佔版面
        project = {"name": data["name"], "root": data["root"], "worktrees": worktrees,
                   "orphans": data["orphans"]}
        project["alert"] = (data["lost"] or any(w["collisions"] for w in worktrees)
                            or any(r["state"] in ("lost", "blocked", "waiting")
                                   for r in _project_rows(project)))
        projects.append(project)
    projects.sort(key=lambda p: 0 if p["alert"] else
                  1 if any(r["state"] == "working" for r in _project_rows(p)) else 2)
    return {"name": name, "local": local, "fetched_at": fetched_at, "error": error, "projects": projects,
            "card_terminals": card_terminals}


def card_lane(card: dict) -> str:
    """卡在看板上的分欄；收件匣不影響分欄。"""
    state = card.get("state")
    if state == "done":
        return "done"
    if state in ("blocked", "stale") or (state == "vacant" and card.get("status") == "blocked"):
        return "attention"
    return "open" if state == "vacant" else "active"


def _card_order(card: dict) -> tuple:
    """欄序 → 欄內優先項 → 更新時間（要處理的舊到新，其餘新到舊）。"""
    lane = card["lane"]
    updated = _stamp(card.get("updated")) or 0
    first = (card["lease_expired"] if lane == "attention"
             else not card.get("inbox") if lane == "open" else False)
    return LANES.index(lane), first, updated if lane == "attention" else -updated


def card_board(sources: list[tuple[str | None, list[dict], dict[str, str]]], now: datetime) -> list[dict]:
    """各機器的（機器名, 快照 cards, card_terminals）攤平成排序好的工作卡清單。"""
    cards = []
    for machine, snapshot_cards, terminals in sources:
        for card in snapshot_cards:
            outdated = "sections" not in card  # 遠端舊版快照沒有內文
            entry = {**card, "machine": machine, "lane": card_lane(card),
                     "terminal_row": terminals.get(card["id"]),
                     "holder_gone": card.get("state") == "vacant" and card.get("status") == "blocked",
                     "lease_expired": card.get("state") == "stale",
                     "age_s": _age(_stamp(card.get("updated")), now), "outdated": outdated}
            if outdated:
                entry.update(sections=None, next=None)
            cards.append(entry)
    return sorted(cards, key=_card_order)


EMPTY_VIEW = {"multi": False, "machines": 0, "attention": [],
              "columns": {"working": [], "idle": [], "done": []}, "done_older": []}
_EVENT_ORDER = {"collision": 0, "waiting": 1, "blocked": 2, "lost": 3}
DONE_WINDOW_S = 86400


def _can_reply(row: dict) -> bool:
    """可回覆＝有終端且該列有 AI app；一般 shell 只能顯示、不能送字。三欄、事件與回覆目標共用這個判定。"""
    return bool(row.get("terminal") and row.get("app"))


def reply_terminals(machines: list[dict]) -> set[str]:
    """快照中可回覆的終端位址；回覆端點據此核對。"""
    return {row["terminal"] for machine in machines for project in machine["projects"]
            for row in _project_rows(project) if _can_reply(row)}


def flight_sources(machines: list[dict]) -> set[tuple[str | None, str]]:
    """快照中航班來源的（機器名, repo），本機為 None；收掉端點據此核對。"""
    return {(None if machine.get("local") else machine["name"], row["flight"]["repo"])
            for machine in machines for project in machine["projects"]
            for row in _project_rows(project) if row.get("flight")}


def _walk_terminal(rows: list[dict], inherited: str | None = None):
    """走訪整棵列樹，附上列自己的終端或最近祖先列的終端。"""
    for row in rows:
        terminal = row.get("terminal") or inherited
        yield row, terminal
        yield from _walk_terminal(row.get("subs") or [], terminal)


def _top_rows(project: dict) -> list[dict]:
    return [r for w in project["worktrees"] for r in w["rows"]] + list(project["orphans"])


def _basename(path: str | None) -> str:
    return _norm(path).rsplit("/", 1)[-1]


def _age_key(age: int | None) -> tuple:
    return (age is None, -(age or 0))


def _view_card(row: dict, project: str, machine: str | None, done_age: int | None = None) -> dict:
    flight = row.get("flight") or {}
    state = row.get("base_state") or row["state"]
    return {"title": row["title"], "project": project, "machine": machine, "app": row.get("app") or "",
            "age_s": row.get("age_s") if done_age is None else done_age,
            "terminal": row.get("terminal"), "reply": _can_reply(row), "worktree": row.get("worktree"),
            "state": state, "turn_done": state == "done",
            "collision": bool(flight.get("collision")), "flight": flight.get("id"),
            "card": (row.get("card") or {}).get("id"), "progress": row.get("progress"),
            "subs": [_view_card(sub, project, machine) for sub in row.get("subs") or []]}


def tower_view(machines: list[dict], cards: list[dict], now: datetime) -> dict:
    """塔台分頁的版面：要你處理清單＋運行／閒置／完成三欄（歸屬規則見實作計畫 Task 3）。"""
    label = lambda machine: None if machine.get("local") else machine["name"]  # noqa: E731
    targets = reply_terminals(machines)
    index: dict = {}  # (機器, repo, 航班 id) → 終端；所有列都收，含 waiting、子列、孤兒列
    for machine in machines:
        for project in machine["projects"]:
            for row, terminal in _walk_terminal(_top_rows(project)):
                flight = row.get("flight")
                if flight:
                    index[(label(machine), flight.get("repo") or "", flight["id"])] = terminal

    events, lost_groups = [], {}
    columns = {"working": [], "idle": [], "done": []}
    done_older = []
    card_project = {}  # (機器, 卡 id) → 專案名稱
    for machine in machines:
        who = label(machine)
        names = {_norm(p["root"]): p["name"] for p in machine["projects"] if p["root"]}
        for project in machine["projects"]:
            top = _top_rows(project)
            for row, terminal in _walk_terminal(top):
                if row.get("card"):
                    card_project[(who, row["card"]["id"])] = project["name"]
                flight = row.get("flight")
                if not flight:
                    continue
                repo = flight.get("repo") or ""
                if flight.get("collision"):
                    partners = [{"flight": p.get("flight"), "goal": p.get("goal") or "",
                                 "files": p.get("files") or [], "machine": who,
                                 "terminal": index.get((who, repo, p.get("flight")))}
                                for p in flight.get("with") or []]
                    for partner in partners:
                        partner["reply"] = partner["terminal"] in targets
                    events.append({
                        "key": f"collision:{who or ''}:{repo}:{flight['id']}", "kind": "collision",
                        "title": flight.get("goal") or flight["id"], "project": project["name"],
                        "machine": who, "age_s": row.get("age_s"), "terminal": terminal,
                        "flight": flight["id"], "with": partners, "card": None, "reason": "",
                        "repo": repo or None, "lost": []})
                if flight.get("state") == "lost":
                    lost_groups.setdefault((who, repo), []).append(
                        (flight, row, names.get(_norm(repo)) or _basename(repo) or project["name"]))
            for row in top:
                _place(row, project["name"], who, events, columns, done_older)

    for (who, repo), group in lost_groups.items():
        ordered = [group] if len(group) > 2 else [[g] for g in group]
        for part in ordered:
            ids = [f["id"] for f, _, _ in part]
            ages = [r.get("age_s") for _, r, _ in part if r.get("age_s") is not None]
            single = len(part) == 1
            events.append({
                "key": f"lost:{who or ''}:{repo}:{','.join(sorted(ids))}", "kind": "lost",
                "title": (part[0][0].get("goal") or ids[0]) if single else f"{len(part)} 個航班失聯",
                "project": part[0][2], "machine": who, "age_s": max(ages) if ages else None,
                "terminal": part[0][1].get("terminal") if single else None,
                "flight": ids[0] if single else None, "with": [], "card": None, "reason": "",
                "repo": repo or None,
                "lost": [{"id": f["id"], "goal": f.get("goal") or ""} for f, _, _ in part]})

    for card in cards:
        if card.get("state") != "blocked":
            continue
        who = card.get("machine")
        events.append({
            "key": f"blocked:{who or ''}:{card['id']}", "kind": "blocked", "title": card.get("title") or card["id"],
            "project": card_project.get((who, card["id"])) or _basename(card.get("repo")),
            "machine": who, "age_s": card.get("age_s"), "terminal": card.get("terminal_row"),
            "flight": None, "with": [], "card": card["id"], "reason": card.get("blocked_reason") or "",
            "repo": None, "lost": []})

    for event in events:  # 事件的終端可能繼承自父列，故依位址判定而非來源列
        event["reply"] = event["terminal"] in targets

    events.sort(key=lambda e: (_EVENT_ORDER[e["kind"]], *_age_key(e["age_s"])))
    _mark_on_board(cards, columns, done_older, events)
    order = lambda c: (c["project"], *_age_key(c["age_s"]))  # noqa: E731
    return {"multi": len(machines) > 1, "machines": len(machines), "attention": events,
            "columns": {k: sorted(v, key=order) for k, v in columns.items()},
            "done_older": sorted(done_older, key=order)}


def _mark_on_board(cards: list[dict], columns: dict, done_older: list, events: list) -> None:
    """卡的 on_board：持有者終端在塔台分頁上有列可跳。與能否回覆分開判定；卡住事件列只代表卡本身，不算。"""
    shown = {e["terminal"] for e in events if e["kind"] != "blocked"}
    pending = [c for column in (*columns.values(), done_older) for c in column]
    while pending:
        item = pending.pop()
        shown.add(item["terminal"])
        pending += item["subs"]
    shown.discard(None)
    for card in cards:
        card["on_board"] = card.get("terminal_row") in shown


def _waiting_event(row: dict, project: str, who: str | None) -> dict:
    flight = row.get("flight") or {}
    return {"key": f"waiting:{row['terminal']}", "kind": "waiting", "title": row["title"],
            "project": project, "machine": who, "age_s": row.get("age_s"),
            "terminal": row["terminal"], "flight": flight.get("id"), "with": [],
            "card": (row.get("card") or {}).get("id"), "reason": "", "repo": None, "lost": []}


def _is_waiting(row: dict) -> bool:
    return (row.get("base_state") or row["state"]) == "waiting"


def _place_terminal(row: dict, project: str, who: str | None, events: list, columns: dict) -> None:
    """父列等你回覆時不進欄，子列各自決定（有 AI app 的提升為頂層卡）；否則整棵進欄，子列等你回覆另出事件。"""
    if _is_waiting(row) or not _can_reply(row):  # 沒 app 的子終端不成卡，底下的子列照樣決定
        if _can_reply(row):
            events.append(_waiting_event(row, project, who))
        for sub in row["subs"]:
            if sub.get("terminal"):  # 佔位子列沒有終端
                _place_terminal(sub, project, who, events, columns)
        return
    # 子卡仍留在父卡 subs 內
    events += [_waiting_event(sub, project, who) for sub in _walk(row["subs"])
               if _can_reply(sub) and _is_waiting(sub)]
    state = row.get("base_state") or row["state"]
    columns["working" if state == "working" else "idle"].append(_view_card(row, project, who))


def _place(row: dict, project: str, who: str | None, events: list, columns: dict, done_older: list) -> None:
    """最上層列只決定一次：進欄、或只產生事件（等你回覆的列，子列另外各自決定）。"""
    if row["kind"] == "terminal":
        if _can_reply(row):  # 一般 shell 不列
            _place_terminal(row, project, who, events, columns)
    elif row["kind"] == "flight":
        flight = row.get("flight") or {}
        state = flight.get("state") or row["state"]
        if state == "flying":
            columns["working"].append(_view_card(row, project, who))
        elif state == "landed":
            age = flight.get("landed_age_s")
            age = row.get("age_s") if age is None else age
            card = _view_card(row, project, who, age)
            (columns["done"] if age is None or age < DONE_WINDOW_S else done_older).append(card)
