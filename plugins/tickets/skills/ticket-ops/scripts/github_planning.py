"""規劃操作的 GitHub 讀取與排序寫入（gh CLI）。判定邏輯在 planning.py。"""
from __future__ import annotations  # 本機可能是 Python 3.9

import json
import subprocess
import time

from planning import HINT, ConfigMissing, kinds_of, labels_of, repo_of

LIMIT = 1000
READBACK_TRIES, READBACK_WAIT = 5, 2  # 看板讀取會落後寫入
ISSUE_FIELDS = "number,title,state,stateReason,labels,parent,blockedBy,url,body"


class Incomplete(Exception):
    """讀到的資料可能不全，不能拿來下結論。"""


class GhError(Exception):
    """gh 呼叫失敗，或資料不是預期的形狀。"""


def gh_json(args: list[str], *, body: dict | None = None) -> object:
    """僅在存取 GitHub 時呼叫 gh，缺件處理見同個 skill 的 github-deps.json。"""
    what = f"gh {' '.join(args[:2])}"
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8",
                           input=json.dumps(body) if body is not None else None, timeout=30)
        if r.returncode:
            detail = r.stderr.strip() if body is None else f"exit {r.returncode}"
            raise GhError(f"{what} 失敗：{detail}")
        return json.loads(r.stdout)
    except FileNotFoundError as e:
        raise GhError("缺少 gh，無法存取 GitHub") from e
    except subprocess.TimeoutExpired as e:
        raise GhError(f"{what} 逾時") from e
    except (OSError, ValueError) as e:  # 沒裝 gh、輸出不是 JSON
        raise GhError(f"{what} 失敗：{e}") from e


NULL = type(None)


def _get(obj, key: str, *types):
    """obj[key]；不是物件、缺鍵或型別不符就 raise，不補預設值。合法的 null 要明列 NULL。"""
    if not isinstance(obj, dict) or key not in obj or type(obj[key]) not in types:
        raise GhError(f"資料的 {key} 缺漏或型別不符")
    return obj[key]


def check_snapshots(proj, issues, board, parents=None):
    if ((board or parents) and not issues) or (issues and proj and not board):
        raise Incomplete("離線查詢缺少票或看板快照，不改用 gh")


def read_snapshot(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Incomplete("離線快照無法讀取或解析") from e


def check_issues(issues) -> list[dict]:
    """gh issue list 的入口檢查。blockedBy 由 planning.blockers_of 逐張判定。"""
    if not isinstance(issues, list):
        raise GhError("票的資料不是清單")
    seen = set()
    for i in issues:
        number = _get(i, "number", int)
        if number in seen:
            raise Incomplete(f"重複票號 #{number}")
        seen.add(number)
        _get(i, "title", str)
        _get(i, "url", str)
        _get(i, "body", str, NULL)
        _get(i, "stateReason", str, NULL)
        if _get(i, "state", str) not in ("OPEN", "CLOSED"):
            raise GhError(f"票 #{i['number']} 的 state 是未知值 {i['state']!r}")
        for label in _get(i, "labels", list):
            _get(label, "name", str)
        if (parent := _get(i, "parent", dict, NULL)) is not None:
            _get(parent, "number", int)
            if repo_of(parent) is None:
                raise GhError(f"票 #{i['number']} 的父票 url 分不出是哪個 repo")
    return issues


def check_board(board) -> dict:
    """--board-json 的入口檢查（fetch_board 的輸出形狀）。"""
    items = _get(board, "items", list)
    if len(items) >= LIMIT:
        raise Incomplete(f"看板可能截斷（{len(items)} 個 item，已達上限 {LIMIT}）")
    for x in items:
        _get(x, "number", int, NULL)
        _get(x, "area", str, NULL)
    return board


def fetch_issues(repo: str, run=gh_json) -> list[dict]:
    issues = check_issues(run(["issue", "list", "--repo", repo, "--state", "all", "--limit", str(LIMIT),
                               "--json", ISSUE_FIELDS]))
    if len(issues) >= LIMIT:
        raise Incomplete(f"票可能截斷（取得 {len(issues)} 張，已達上限 {LIMIT}）")
    return issues


def fetch_labels(repo: str, issue_id: int, run=gh_json) -> set[str]:
    """一張票現在掛著的 label。"""
    data = run(["issue", "view", str(issue_id), "--repo", repo, "--json", "labels"])
    return {_get(label, "name", str) for label in _get(data, "labels", list)}


def _board_query(with_area: bool) -> str:
    value = "{... on ProjectV2ItemFieldSingleSelectValue{name}}"
    return ("query($o:String!,$n:Int!,$status:String!,$after:String" + (",$area:String!" if with_area else "") + "){"
            "repositoryOwner(login:$o){... on ProjectV2Owner{projectV2(number:$n){id "
            "items(first:100,after:$after,orderBy:{field:POSITION,direction:ASC}){"
            "totalCount pageInfo{hasNextPage endCursor} nodes{id "
            "content{__typename ... on Issue{number repository{nameWithOwner}}} "
            f"status:fieldValueByName(name:$status){value} "
            + (f"area:fieldValueByName(name:$area){value} " if with_area else "")
            + "}}}}}}")


def _board_item(node, repo: str, with_area: bool) -> dict:
    """GraphQL 的一個 node。欄位可以沒值，看不到內容則無法排除本 repo 的票。"""
    def option(key):  # 非單選欄位會回 {}，在這裡擋下
        value = _get(node, key, dict, NULL)
        return None if value is None else _get(value, "name", str, NULL)  # schema 允許 name:null

    number = None
    content = _get(node, "content", dict, NULL)
    if content is None or _get(content, "__typename", str) not in ("Issue", "DraftIssue", "PullRequest"):
        raise Incomplete("看板含無法辨識或沒有權限讀取的項目")
    if content["__typename"] == "Issue":
        if _get(_get(content, "repository", dict), "nameWithOwner", str).lower() == repo.lower():
            number = _get(content, "number", int)
    return {"item_id": _get(node, "id", str), "number": number,
            "status": option("status"), "area": option("area") if with_area else None}


def _connection(data, proj: dict) -> tuple[dict, dict]:
    """看板查詢的一次回應 → (projectV2, items)。"""
    if isinstance(data, dict) and data.get("errors"):
        raise GhError(f"讀看板 {proj['owner']} #{proj['number']} 回傳 errors：{data['errors']}")
    project = _get(_get(_get(data, "data", dict), "repositoryOwner", dict), "projectV2", dict)
    return project, _get(project, "items", dict)


def fetch_board(proj: dict, repo: str, area_field: str | None, run=gh_json) -> dict:
    """看板的全部 item（POSITION 順序）。number 只有本 repo 的 Issue 才填。"""
    args = ["api", "graphql", "-f", f"query={_board_query(bool(area_field))}",
            "-f", f"o={proj['owner']}", "-F", f"n={proj['number']}",
            "-f", f"status={proj.get('field', 'Status')}"]
    if area_field:
        args += ["-f", f"area={area_field}"]
    items, cursor, total = [], None, None
    seen_ids, seen_cursors = set(), set()
    while True:
        data = run(args + (["-f", f"after={cursor}"] if cursor else []))
        project, conn = _connection(data, proj)
        info, count = _get(conn, "pageInfo", dict), _get(conn, "totalCount", int)
        if total not in (None, count):
            raise Incomplete(f"翻頁途中看板 item 數從 {total} 變成 {count}")
        total = count
        if total >= LIMIT:
            raise Incomplete(f"看板可能截斷（{total} 個 item，已達上限 {LIMIT}）")
        nodes = _get(conn, "nodes", list)
        for node in nodes:
            item = _board_item(node, repo, bool(area_field))
            if item["item_id"] in seen_ids:
                raise Incomplete("看板翻頁讀到重複的 item")
            seen_ids.add(item["item_id"])
            items.append(item)
        if len(items) > total:
            raise Incomplete(f"看板翻頁讀到超過 {total} 個 item")
        if not _get(info, "hasNextPage", bool):
            break
        cursor = _get(info, "endCursor", str, NULL)
        if not cursor or cursor in seen_cursors or not nodes:
            raise Incomplete("看板翻頁游標沒有前進")
        seen_cursors.add(cursor)
    if len(items) != total:
        raise Incomplete(f"看板翻頁讀到 {len(items)} 個 item，應有 {total} 個")
    return {"project_id": _get(project, "id", str), "items": items}


def _move_item(project_id: str, item_id: str, after_item: str | None, run) -> None:
    """after_item=None：不帶 afterId，移到最前。"""
    head, field = (",$a:ID!", ",afterId:$a") if after_item else ("", "")
    query = (f"mutation($p:ID!,$i:ID!{head}){{updateProjectV2ItemPosition("
             f"input:{{projectId:$p,itemId:$i{field}}}){{clientMutationId}}}}")
    data = run(["api", "graphql", "-f", f"query={query}", "-f", f"p={project_id}", "-f", f"i={item_id}"]
               + (["-f", f"a={after_item}"] if after_item else []))
    if isinstance(data, dict) and data.get("errors"):
        raise GhError(f"排序寫入回傳 errors：{data['errors']}")
    result = data.get("data") if isinstance(data, dict) else None
    if not isinstance(result, dict) or not isinstance(result.get("updateProjectV2ItemPosition"), dict):
        raise GhError(f"排序寫入沒有成功回應：{data!r}")


def _adjacent(order: list, pair: list) -> bool:
    return any(order[i:i + 2] == pair for i in range(len(order)))


def _followed_by(proj: dict, repo: str, pair: list, run) -> bool:
    """看板上 pair 是否相鄰，且在同一次回應裡看得到（跨頁拼出的順序可能從沒存在過）。"""
    reads = []

    def record(args):
        reads.append((args, run(args)))
        return reads[-1][1]

    def ids(data):
        return [_get(n, "id", str) for n in _get(_connection(data, proj)[1], "nodes", list)]

    if not _adjacent([x["item_id"] for x in fetch_board(proj, repo, None, record)["items"]], pair):
        return False
    pages = [(args, ids(data)) for args, data in reads]
    if any(_adjacent(page, pair) for _, page in pages):
        return True
    # 剛好跨頁：從 anchor 前一個的游標再讀一頁，讓兩個落在同一次回應
    args, page = next((a, page) for a, page in pages if page[-1:] == pair[:1])
    if len(page) > 1:  # 游標＝同一頁只讀到 anchor 前一個時的 endCursor
        short = [a.replace("items(first:100,", f"items(first:{len(page) - 1},") for a in args]
        cursor = _get(_get(_connection(run(short), proj)[1], "pageInfo", dict), "endCursor", str)
        args = reads[0][0] + ["-f", f"after={cursor}"]
    return _adjacent(ids(run(args)), pair)


def rank_move(p, proj: dict | None, repo: str, issue_id: int, after_id: int | None,
              run=gh_json, sleep=None) -> dict:
    """把段 issue_id 排到段 after_id 後面（None＝最前），讀回確認。
    ValueError／ConfigMissing：參數或設定錯；Incomplete：讀不完整；GhError：寫入失敗或讀回不符。"""
    if p.rank_mode == "marker":
        raise ValueError("GitHub 尚未支援 ticket.planning.rank.mode marker（可用 native）")
    if not proj:
        raise ConfigMissing("ticket.project", HINT.format(key="ticket.project"))
    if issue_id == after_id:
        raise ValueError(f"--after 不能是自己（#{issue_id}）")
    try:  # 寫入前的讀取失敗都算「讀不完整」，與寫入失敗分開
        issues = fetch_issues(repo, run)
        if not issues:
            raise Incomplete("repo 查回 0 張票")
        by_number = {i["number"]: i for i in issues}
        for n in (issue_id, after_id):
            if n is None:
                continue
            if n not in by_number:
                raise ValueError(f"repo 沒有票 #{n}")
            if "segment" not in kinds_of(p, labels_of(by_number[n])):
                raise ValueError(f"票 #{n} 不是段，只有段能排序")
        board = fetch_board(proj, repo, None, run)
    except GhError as e:
        raise Incomplete(str(e)) from e
    items = {x["number"]: x["item_id"] for x in board["items"] if x["number"] is not None}
    if after_id is not None and after_id not in items:
        raise ValueError(f"票 #{after_id} 不在看板上，不能排在它後面")
    after_item, item_id = items.get(after_id), items.get(issue_id)

    added = item_id is None
    if added:  # 用回傳的 id：剛加的 item 不一定馬上讀得到
        response = run(["project", "item-add", str(proj["number"]), "--owner", proj["owner"],
                        "--url", by_number[issue_id]["url"], "--format", "json"])
        try:
            item_id = _get(response, "id", str)
        except GhError as e:
            raise GhError(f"#{issue_id} 可能已加進看板（item-add 回應看不懂），沒有排序：{e}") from e
    note = f"#{issue_id} 已加進看板；" if added else ""
    try:
        _move_item(board["project_id"], item_id, after_item, run)
    except GhError as e:
        raise GhError(f"{note}排序失敗：{e}" if added else str(e)) from e

    for attempt in range(READBACK_TRIES):
        if attempt:
            (sleep or time.sleep)(READBACK_WAIT)
        try:
            if after_item is None:  # 第一個 item 一定在第一次回應裡
                moved = [x["item_id"] for x in fetch_board(proj, repo, None, run)["items"][:1]] == [item_id]
            else:
                moved = _followed_by(proj, repo, [after_item, item_id], run)
        except (GhError, Incomplete) as e:
            unread = e
            continue
        unread = None
        if moved:
            return {"ok": True, "added": added}
    if unread:
        raise Incomplete(f"{note}寫入已送出，但讀回無法完成，順序未確認：{unread}")
    raise GhError(f"{note}寫入已送出，但讀回 {READBACK_TRIES} 次順序仍不符（#{issue_id}）")
