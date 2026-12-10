"""規劃操作的 GitHub 讀取（gh CLI）。判定邏輯在 planning.py。"""
from __future__ import annotations  # 本機可能是 Python 3.9

import json
import subprocess

LIMIT = 1000
ISSUE_FIELDS = "number,title,state,stateReason,labels,parent,blockedBy,url"


class Incomplete(Exception):
    """讀到的資料可能不全，不能拿來下結論。"""


class GhError(Exception):
    """gh 呼叫失敗或回傳看不懂。"""


def gh_json(args: list[str]) -> object:
    what = f"gh {' '.join(args[:2])}"
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise GhError(f"{what} 失敗：{r.stderr.strip()}")
        return json.loads(r.stdout)
    except (OSError, ValueError) as e:  # 沒裝 gh、輸出不是 JSON
        raise GhError(f"{what} 失敗：{e}") from e


def fetch_issues(repo: str, run=gh_json) -> list[dict]:
    issues = run(["issue", "list", "--repo", repo, "--state", "all", "--limit", str(LIMIT),
                  "--json", ISSUE_FIELDS])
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


def fetch_board(proj: dict, repo: str, area_field: str | None, run=gh_json) -> dict:
    """看板的全部 item（POSITION 順序）。number 只有本 repo 的 Issue 才填。"""
    args = ["api", "graphql", "-f", f"query={_board_query(bool(area_field))}",
            "-f", f"o={proj['owner']}", "-F", f"n={proj['number']}",
            "-f", f"status={proj.get('field', 'Status')}"]
    if area_field:
        args += ["-f", f"area={area_field}"]
    items, cursor = [], None
    while True:
        data = run(args + (["-f", f"after={cursor}"] if cursor else []))
        try:
            project = data["data"]["repositoryOwner"]["projectV2"]
            conn = project["items"]
            total, info = conn["totalCount"], conn["pageInfo"]
        except (KeyError, TypeError) as e:
            raise GhError(f"讀不到看板 {proj['owner']} #{proj['number']}（回傳缺 {e}）") from e
        if total >= LIMIT:
            raise Incomplete(f"看板可能截斷（{total} 個 item，已達上限 {LIMIT}）")
        for node in conn["nodes"]:
            content = node.get("content") or {}
            ours = (content.get("__typename") == "Issue"
                    and content["repository"]["nameWithOwner"].lower() == repo.lower())
            items.append({"item_id": node["id"], "number": content["number"] if ours else None,
                          "status": (node.get("status") or {}).get("name"),
                          "area": (node.get("area") or {}).get("name")})
        if not info["hasNextPage"]:
            break
        if not info["endCursor"] or info["endCursor"] == cursor or not conn["nodes"]:
            raise Incomplete("看板翻頁游標沒有前進")
        cursor = info["endCursor"]
    if len(items) != total:
        raise Incomplete(f"看板翻頁讀到 {len(items)} 個 item，應有 {total} 個")
    return {"project_id": project["id"], "items": items}
