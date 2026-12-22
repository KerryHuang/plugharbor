"""規劃操作與看板同步的 Gitea REST 讀寫。判定邏輯在 planning.py，資料形狀轉成和 github_planning 一樣。

以 Gitea 28.4 實測：看板的加票、移票用資料庫 id（不是票號）；POST columns/<c>/issues/<id> 一律落在欄底；
move 只改單張的排序值，要排序就得整欄重新編號。
"""
from __future__ import annotations  # 本機可能是 Python 3.9

import http.client
import json
import os
import urllib.error
import urllib.request

from planning import AREA_PREFIX, HINT, ConfigMissing, boards_of, kinds_of, labels_of  # 要最先 import：它把 config 的目錄加進 sys.path
from config import require
from github_planning import LIMIT, GhError, Incomplete
from reconcile import gh_stage, stage_labels

PAGE = 50
# 看板沒有跨欄的整體順序：欄位依它對應的階段排，越前面越接近「正在做」
STAGE_ORDER = ("in-review", "in-progress", "todo", "backlog", "done", "canceled")


class NotFound(GhError):
    """Gitea 回 404。"""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib 轉址時會沿用 Authorization，token 可能送到別的主機：一律不跟。"""

    def redirect_request(self, *args, **kwargs):
        return None


def connect(cfg: dict):
    """→ run(method, path, body=None) -> (資料, X-Total-Count)；path 相對於 repo 的 API 根。"""
    root = f"{require(cfg, 'ticket.gitea.url').rstrip('/')}/api/v1/repos/{require(cfg, 'ticket.repo')}/"
    token = os.environ.get("GITEA_TOKEN", "").strip()
    if not token:
        raise ValueError("環境變數 GITEA_TOKEN 沒設")
    if not (token.isascii() and token.isprintable() and " " not in token):
        raise ValueError("環境變數 GITEA_TOKEN 含空白或不可見字元")  # 不回顯值
    opener = urllib.request.build_opener(_NoRedirect)

    def run(method: str, path: str, body: dict | None = None):
        what = f"{method} {path.split('?')[0]}"
        request = urllib.request.Request(
            root + path, method=method, data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"token {token}", "Content-Type": "application/json"})
        try:
            with opener.open(request, timeout=30) as response:
                raw, total = response.read(), response.headers.get("X-Total-Count")
            return (json.loads(raw) if raw else None), (None if total is None else int(total))
        except urllib.error.HTTPError as e:
            kind = NotFound if e.code == 404 else GhError
            raise kind(f"{what} 回 {e.code}") from e
        except (OSError, ValueError, http.client.HTTPException) as e:  # 連不上、回應不是 JSON、傳到一半斷線
            # 只給例外種類：訊息內容可能帶著 header
            raise GhError(f"{what} 失敗（{type(e).__name__}）") from None

    return run


def _paged(run, path: str) -> list:
    """分頁取完。伺服器的每頁上限可能低於要求的，所以用總數判斷，不用「這頁不足」。"""
    sep = "&" if "?" in path else "?"
    rows, total, page = [], None, 1
    while True:
        data, count = run("GET", f"{path}{sep}limit={PAGE}&page={page}")
        if not isinstance(data, list) or count is None:
            raise Incomplete(f"{path.split('?')[0]} 的回應沒有清單或總數")
        if total not in (None, count):
            raise Incomplete(f"翻頁途中總數從 {total} 變成 {count}")
        total = count
        if total >= LIMIT:
            raise Incomplete(f"可能截斷（{total} 筆，已達上限 {LIMIT}）")
        if not all(isinstance(r, dict) and type(r.get("id")) is int for r in data):
            raise GhError(f"{path.split('?')[0]} 的項目缺 id 或型別不符")
        rows += data
        if len(rows) >= total or not data:
            break
        page += 1
    if len(rows) != total or len({r["id"] for r in rows}) != total:
        raise Incomplete(f"{path.split('?')[0]} 翻頁讀到 {len(rows)} 筆，應有 {total} 筆")
    return rows


def _raw_labels(issue: dict) -> set[str]:
    """Gitea 一定回 labels（沒有就是空清單），缺鍵代表資料不對，不能當成沒有。"""
    try:
        if not isinstance(issue["labels"], list):
            raise TypeError("labels 不是清單")
        return {x["name"] for x in issue["labels"]}
    except (KeyError, TypeError) as e:
        raise GhError(f"票的 labels 缺漏或型別不符：{e!r}") from e


def _projects(issue: dict) -> list[dict]:
    """票掛著的全部看板，含設定以外的；用來找出同時掛在兩個看板的票。"""
    rows = issue["projects"]  # 缺鍵照樣報錯
    if rows is None:  # Gitea 28.4：沒掛任何看板時回 null
        return []
    if not isinstance(rows, list) or not all(
            isinstance(r, dict) and type(r.get("id")) is int and isinstance(r.get("is_closed"), bool) for r in rows):
        raise TypeError("projects 型別不符")
    return [{"id": r["id"], "closed": r["is_closed"]} for r in rows]


def _normalize(cfg: dict, issue: dict) -> dict:
    """Gitea 的 issue → planning 吃的形狀。階段 label 一律改成 stage:<抽象階段>。"""
    try:
        states = require(cfg, "ticket.states")
        names = {states[s]: f"stage:{s}" for s in STAGE_ORDER[:4] if states.get(s)}
        raw = _raw_labels(issue)
        for key, kind in (("number", int), ("id", int), ("title", str), ("html_url", str), ("body", (str, type(None)))):
            if not isinstance(issue[key], kind):
                raise TypeError(f"{key} 型別不符")
        if issue["state"] not in ("open", "closed"):
            raise TypeError("state 是未知值")
        closed = issue["state"] == "closed"
        parent = next((int(x[len("parent:#"):]) for x in sorted(raw)
                       if x.startswith("parent:#") and x[len("parent:#"):].isdigit()), None)
        url = issue["html_url"]
        return {
            "number": issue["number"], "db_id": issue["id"], "title": issue["title"], "url": url,
            "body": issue["body"], "state": "CLOSED" if closed else "OPEN",
            "stateReason": ("NOT_PLANNED" if states.get("canceled") in raw else "COMPLETED") if closed else None,
            "labels": [{"name": names.get(x, x)} for x in sorted(raw)],
            "parent": None if parent is None else
                      {"number": parent, "url": f"{url.rsplit('/', 1)[0]}/{parent}"},
            **({"projects": _projects(issue)} if _is_multi(cfg) else {}),
        }
    except (KeyError, TypeError, AttributeError) as e:
        raise GhError(f"票的資料缺漏或型別不符：{e!r}") from e


def _blocked_by(run, number: int) -> dict:
    try:
        rows = _paged(run, f"issues/{number}/dependencies")
    except NotFound as e:  # 沒開功能時 404；當成「沒有 blocker」會讓 next 誤判
        raise Incomplete(f"#{number} 的 dependencies 讀不到（repo 設定沒開 Issue Dependencies？）") from e
    try:
        nodes = [{"number": b["number"], "state": b["state"].upper(), "url": b["html_url"]} for b in rows]
    except (KeyError, AttributeError) as e:
        raise GhError(f"#{number} 的 dependencies 資料缺漏或型別不符：{e!r}") from e
    return {"totalCount": len(nodes), "nodes": nodes}


def fetch_issues(cfg: dict, run, blockers: bool = True) -> list[dict]:
    """全部的票（不含 PR）。blockers 要逐張查，用不到的呼叫端關掉。"""
    issues = [_normalize(cfg, i) for i in _paged(run, "issues?state=all&type=issues")]
    if blockers:
        for issue in issues:
            issue["blockedBy"] = _blocked_by(run, issue["number"])
    return sorted(issues, key=lambda i: i["number"])


def fetch_issue(cfg: dict, issue_id: int, run) -> dict:
    try:
        data, _ = run("GET", f"issues/{issue_id}")
    except NotFound as e:
        raise ValueError(f"repo 沒有票 #{issue_id}") from e
    return _normalize(cfg, data)


def fetch_labels(cfg: dict, issue_id: int, run) -> set[str]:
    """一張票現在掛著的 label（原名）。"""
    data, _ = run("GET", f"issues/{issue_id}")
    return _raw_labels(data)


def _options(cfg: dict) -> dict:
    options = require(cfg, "ticket.project.options")
    if not isinstance(options, dict):
        raise ValueError("ticket.project.options 不是對照表")
    return options


def _is_multi(cfg: dict) -> bool:
    return "boards" in ((cfg.get("ticket") or {}).get("project") or {})


def _areas(issue: dict) -> list[str]:
    return sorted(x for x in labels_of(issue) if x.startswith(AREA_PREFIX))


def board_for(cfg: dict, issue: dict) -> int:
    """票該在的看板號：多看板由唯一的 area label 決定。"""
    boards = boards_of(cfg)
    if not _is_multi(cfg):
        return boards[0][1]
    areas = _areas(issue)
    number = dict(boards).get(areas[0][len(AREA_PREFIX):]) if len(areas) == 1 else None
    if number is None:
        raise ValueError(f"票 #{issue['number']} 要剛好掛一個 ticket.project.boards 裡的 area label，"
                         f"現在是：{'、'.join(areas) or '（沒有）'}")
    return number


def fetch_board(cfg: dict, run) -> dict | None:
    """{"columns": [...], "items": [...]}，items 是整體順序；number 只有本 repo 的 issue 才填。"""
    boards = boards_of(cfg)
    if boards is None:
        return None
    options = _options(cfg)
    repo = require(cfg, "ticket.repo").lower()
    columns = []
    for _, number in boards:
        own = [{"id": c["id"], "title": c.get("title"), "project": number}
               for c in _paged(run, f"projects/{number}/columns")]
        if not all(isinstance(c["title"], str) for c in own):
            raise GhError("看板欄位缺標題")
        titles = [c["title"] for c in own]
        # 對帳與同步都只比標題：設定用到的每個標題要剛好有一欄
        if bad := sorted({str(t) for t in options.values() if titles.count(t) != 1}):
            raise ValueError(f"ticket.project.options 的欄位 {'、'.join(bad)} 在看板 {number} 上要剛好一欄，"
                             f"實際欄位：{'、'.join(titles) or '（沒有欄位）'}")
        columns += own

    def order(column):
        return min((i for i, s in enumerate(STAGE_ORDER) if options.get(s) == column["title"]),
                   default=len(STAGE_ORDER))

    items = []
    for column in sorted(columns, key=order):  # 排序穩定：同階段的欄照看板的設定順序
        for card in _paged(run, f"projects/{column['project']}/columns/{column['id']}/issues"):
            try:
                own = not card.get("pull_request") and card["repository"]["full_name"].lower() == repo
                card_number = card["number"] if own else None
            except (KeyError, TypeError, AttributeError) as e:
                raise GhError(f"看板卡片資料缺漏或型別不符：{e!r}") from e
            items.append({"number": card_number, "db_id": card["id"],
                          "column_id": column["id"], "status": column["title"], "area": None,
                          "project": column["project"]})
    return {"columns": columns, "items": items}


def check_segments(p, cfg: dict, issues: list[dict]) -> None:
    """多看板時，開著的段對不到看板就排不出先後：算不完整。"""
    if not boards_of(cfg) or not _is_multi(cfg):
        return
    problems = []
    for issue in issues:
        if issue["state"] == "OPEN" and "segment" in kinds_of(p, labels_of(issue)):
            try:
                board_for(cfg, issue)
            except ValueError as e:
                problems.append(str(e))
    if problems:
        raise Incomplete("；".join(problems))


def _target_column(issue: dict, options: dict, columns: list) -> dict:
    n = issue["number"]
    if issue["state"] == "OPEN" and len(stage_labels(issue)) > 1:
        raise ValueError(f"票 #{n} 同時掛多個階段 label {stage_labels(issue)}，先改成一個")
    stage = gh_stage(issue)
    if stage is None:
        raise ValueError(f"票 #{n} 沒有階段 label，不知道要放哪一欄")
    want = options.get(stage)
    if not want:
        raise ValueError(f"ticket.project.options 缺階段 {stage}")
    return next(c for c in columns if c["title"] == want)  # fetch_board 已驗過剛好一欄


def _only(board: dict, number: int) -> dict:
    return {key: [x for x in board[key] if x["project"] == number] for key in ("columns", "items")}


def _place(cfg: dict, issue: dict, board: dict, number: int, run) -> tuple[dict, bool]:
    """讓票在看板 number 上它階段對應的欄 → (欄, 有沒有移動)。已經在那欄就不動：重加會掉到欄底。"""
    board = _only(board, number)
    column = _target_column(issue, _options(cfg), board["columns"])
    here = [x for x in board["items"] if x["db_id"] == issue["db_id"]]
    if here and here[0]["column_id"] == column["id"]:
        return column, False
    run("POST", f"projects/{number}/columns/{column['id']}/issues/{issue['db_id']}")
    return column, True


def _elsewhere(board: dict, issue: dict, number: int) -> list[dict]:
    """票在其他（設定內的）看板上的卡片。"""
    return [x for x in board["items"] if x["db_id"] == issue["db_id"] and x["project"] != number]


def _leave(issue: dict, cards: list[dict], number: int, run) -> None:
    """確定已在看板 number 之後，才從其他看板移除；中斷時重跑 board-sync 會接著做。"""
    for card in cards:
        old, column_id = card["project"], card["column_id"]
        try:
            run("DELETE", f"projects/{old}/columns/{column_id}/issues/{issue['db_id']}")
            gone = issue["db_id"] not in _column_cards(old, column_id, run)
        except (GhError, Incomplete) as e:
            raise GhError(f"#{issue['number']} 已在看板 {number}，但從看板 {old} 移除未確認，"
                          f"請重跑 board-sync：{e}") from e
        if not gone:
            raise GhError(f"#{issue['number']} 移除已送出，但讀回還在看板 {old}")


def _column_cards(number: int, column_id: int, run) -> list[int]:
    return [c["id"] for c in _paged(run, f"projects/{number}/columns/{column_id}/issues")]


def board_sync(cfg: dict, issue_id: int, run) -> dict | None:
    """把票移到它現在領域的看板、階段對應的欄，讀回確認。沒設看板回 None。"""
    if boards_of(cfg) is None:
        return None
    _options(cfg)  # 設定錯要在讀取之前就說
    multi = _is_multi(cfg)
    try:  # 同 rank_move：寫入前讀不到算「讀不完整」
        issue = fetch_issue(cfg, issue_id, run)
        board = fetch_board(cfg, run)
    except GhError as e:
        raise Incomplete(str(e)) from e
    number = board_for(cfg, issue)
    column, moved = _place(cfg, issue, board, number, run)
    if moved or _elsewhere(board, issue, number):  # 移除舊卡之前也要重新核對，別的 session 可能正在搬同一張
        try:
            cards = _column_cards(number, column["id"], run)
            if multi:
                board = fetch_board(cfg, run)  # 舊看板的卡片以現況為準
            now = fetch_issue(cfg, issue_id, run)  # 途中有人改階段的話，剛才可能把卡搬回舊欄
        except (GhError, Incomplete, ValueError) as e:
            if not moved:
                raise Incomplete(f"#{issue_id} 移除舊卡前讀取失敗：{e}") from e
            raise GhError(f"#{issue_id} 移動已送出，但讀回失敗：{e}") from e
        if issue["db_id"] not in cards:
            raise GhError(f"#{issue_id} {'移動已送出，但' if moved else ''}讀回不在 {column['title']!r} 欄")
        if gh_stage(now) != gh_stage(issue):
            raise GhError(f"#{issue_id} 的階段在同步途中改了，請重跑 board-sync")
        if multi and _areas(now) != _areas(issue):
            raise GhError(f"#{issue_id} 的領域在同步途中改了，請重跑 board-sync")
    old = _elsewhere(board, issue, number)
    _leave(issue, old, number, run)
    if old:  # 沒有鎖可用：兩個 session 各刪一邊時，至少要有一邊發現卡片不見了
        try:
            kept = issue["db_id"] in _column_cards(number, column["id"], run)
        except (GhError, Incomplete) as e:
            raise GhError(f"#{issue_id} 已從舊看板移除，但讀回看板 {number} 失敗，請重跑 board-sync：{e}") from e
        if not kept:
            raise GhError(f"#{issue_id} 移除舊卡後已不在看板 {number}（可能同時有別人在搬），請重跑 board-sync")
    result = {"ok": True, "column": column["title"], "moved": moved or bool(old)}
    return {**result, "project": number} if multi else result


def rank_move(p, cfg: dict, issue_id: int, after_id: int | None, run) -> dict:
    """把段 issue_id 排到同一欄的段 after_id 後面（None＝欄頂），整欄重新編號後讀回。"""
    if p.rank_mode == "marker":
        raise ValueError("Gitea 尚未支援 ticket.planning.rank.mode marker（可用 native）")
    if boards_of(cfg) is None:
        raise ConfigMissing("ticket.project", HINT.format(key="ticket.project"))
    options = _options(cfg)
    if issue_id == after_id:
        raise ValueError(f"--after 不能是自己（#{issue_id}）")
    try:  # 寫入前的讀取失敗都算「讀不完整」，與寫入失敗分開
        issues = {n: fetch_issue(cfg, n, run) for n in (issue_id, after_id) if n is not None}
        board = fetch_board(cfg, run)
    except GhError as e:
        raise Incomplete(str(e)) from e
    for n, issue in issues.items():
        if "segment" not in kinds_of(p, labels_of(issue)):
            raise ValueError(f"票 #{n} 不是段，只有段能排序")
    number = board_for(cfg, issues[issue_id])
    if old := _elsewhere(board, issues[issue_id], number):
        raise ValueError(f"票 #{issue_id} 應該在看板 {number}，現在在看板 {old[0]['project']}，先跑 board-sync")
    if after_id is not None:
        after_board = board_for(cfg, issues[after_id])
        if old := _elsewhere(board, issues[after_id], after_board):
            raise ValueError(f"票 #{after_id} 應該在看板 {after_board}，現在在另一個看板 {old[0]['project']}，先跑 board-sync")
        if after_board != number:
            raise ValueError(f"票 #{after_id} 在另一個看板 {after_board}，只能排在看板 {number} 的票後面")
    board = _only(board, number)
    cards = {x["db_id"]: x for x in board["items"]}
    moving = issues[issue_id]["db_id"]
    column = (next(c for c in board["columns"] if c["id"] == cards[moving]["column_id"])
              if moving in cards else _target_column(issues[issue_id], options, board["columns"]))
    after = None
    if after_id is not None:
        after = issues[after_id]["db_id"]
        if after not in cards:
            raise ValueError(f"票 #{after_id} 不在看板上，不能排在它後面")
        if cards[after]["column_id"] != column["id"]:
            raise ValueError(f"Gitea 只能在同一欄內排序：#{issue_id} 在 {column['title']!r}、"
                             f"#{after_id} 在 {cards[after]['status']!r}，先改階段")

    added = moving not in cards
    note = f"#{issue_id} 已加進看板；" if added else ""
    try:
        if added:
            run("POST", f"projects/{number}/columns/{column['id']}/issues/{moving}")
        order = [i for i in _column_cards(number, column["id"], run) if i != moving]
        order.insert(0 if after is None else order.index(after) + 1, moving)
        for sorting, card in enumerate(order):
            run("POST", f"projects/{number}/issues/{card}/move", {"column_id": column["id"], "sorting": sorting})
        # 讀兩次：跨頁拼出來的順序可能從沒存在過
        got, again = (_column_cards(number, column["id"], run) for _ in range(2))
    except (GhError, Incomplete, ValueError) as e:  # ValueError：途中 after 被別人移走
        raise GhError(f"{note}排序失敗，欄內順序可能只改了一部分：{e}") from e
    if got != order or again != order:
        raise GhError(f"{note}寫入已送出，但讀回順序不符（#{issue_id}）")
    return {"ok": True, "added": added}
