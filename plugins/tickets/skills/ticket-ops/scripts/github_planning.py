"""規劃操作的 GitHub 讀取（gh CLI）。判定邏輯在 planning.py。"""
from __future__ import annotations  # 本機可能是 Python 3.9

import json
import subprocess

from planning import repo_of

LIMIT = 1000
ISSUE_FIELDS = "number,title,state,stateReason,labels,parent,blockedBy,url"


class Incomplete(Exception):
    """讀到的資料可能不全，不能拿來下結論。"""


class GhError(Exception):
    """gh 呼叫失敗，或資料不是預期的形狀。"""


def gh_json(args: list[str]) -> object:
    what = f"gh {' '.join(args[:2])}"
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise GhError(f"{what} 失敗：{r.stderr.strip()}")
        return json.loads(r.stdout)
    except (OSError, ValueError) as e:  # 沒裝 gh、輸出不是 JSON
        raise GhError(f"{what} 失敗：{e}") from e


NULL = type(None)


def _get(obj, key: str, *types):
    """obj[key]；不是物件、缺鍵或型別不符就 raise，不補預設值。合法的 null 要明列 NULL。"""
    if not isinstance(obj, dict) or key not in obj or type(obj[key]) not in types:
        raise GhError(f"資料的 {key} 缺漏或型別不符")
    return obj[key]


def check_issues(issues) -> list[dict]:
    """gh issue list 的入口檢查。blockedBy 由 planning.blockers_of 逐張判定。"""
    if not isinstance(issues, list):
        raise GhError("票的資料不是清單")
    for i in issues:
        _get(i, "number", int)
        _get(i, "title", str)
        _get(i, "url", str)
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
    for x in _get(board, "items", list):
        _get(x, "number", int, NULL)
        _get(x, "area", str, NULL)
    return board


def fetch_issues(repo: str, run=gh_json) -> list[dict]:
    issues = check_issues(run(["issue", "list", "--repo", repo, "--state", "all", "--limit", str(LIMIT),
                               "--json", ISSUE_FIELDS]))
    if len(issues) >= LIMIT:
        raise Incomplete(f"票可能截斷（取得 {len(issues)} 張，已達上限 {LIMIT}）")
    return issues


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
    """GraphQL 的一個 node。合法 null：content（沒權限看的 item）、欄位沒值。"""
    def option(key):  # 非單選欄位會回 {}，在這裡擋下
        value = _get(node, key, dict, NULL)
        return None if value is None else _get(value, "name", str, NULL)  # schema 允許 name:null

    number = None
    content = _get(node, "content", dict, NULL)
    if content is not None and _get(content, "__typename", str) == "Issue":
        if _get(_get(content, "repository", dict), "nameWithOwner", str).lower() == repo.lower():
            number = _get(content, "number", int)
    return {"item_id": _get(node, "id", str), "number": number,
            "status": option("status"), "area": option("area") if with_area else None}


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
        if isinstance(data, dict) and data.get("errors"):
            raise GhError(f"讀看板 {proj['owner']} #{proj['number']} 回傳 errors：{data['errors']}")
        project = _get(_get(_get(data, "data", dict), "repositoryOwner", dict), "projectV2", dict)
        conn = _get(project, "items", dict)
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
