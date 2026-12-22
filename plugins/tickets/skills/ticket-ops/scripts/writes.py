"""票務寫入的授權核對。GitHub 的建票、留言、關票以現況確認結果，不憑成功回應判定。"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from github_planning import Incomplete, fetch_issues, gh_json, _get
from planning import all_blockers
from config import require


class Denied(Exception):
    """未獲對應操作的明確授權。"""


@dataclass(frozen=True)
class Approval:
    path: Path
    digest: str

    @property
    def sent(self) -> Path:
        # 放在授權者指定的目錄。原子建立後即視為可能已送出，不記票文、憑證。
        return self.path.with_name(f".tickets-{self.digest}.sent")


def authorize(cfg: dict, request: dict, path: Path | None) -> Approval:
    tool = require(cfg, "ticket.tool")
    repo = require(cfg, "ticket.repo")
    if not isinstance(repo, str) or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or any(
            x in (".", "..") or x.startswith("-") for x in repo.split("/")):
        raise ValueError("ticket.repo 必須是 owner/repo")
    if tool == "github":
        host = os.environ.get("GH_HOST") or "github.com"
        if request["op"] != "rank-move" and host != "github.com":
            raise ValueError("github-write 僅支援 github.com")
    else:
        host = require(cfg, "ticket.gitea.url").rstrip("/")
        if urlsplit(host).username is not None:
            raise ValueError("ticket.gitea.url 不可含帳密")
    target = {"tool": tool, "host": host, "repo": repo, "op": request["op"], "id": request.get("id")}
    payload = json.dumps([target, request], sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(payload).hexdigest()
    expected = {**target, "sha256": digest}
    if path is not None and path.is_absolute() and path.is_file() and not path.is_symlink():
        if Path.cwd().resolve() in path.resolve().parents:
            raise Denied(expected)
        try:
            approved = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Denied(expected) from None
        if approved == expected:
            return Approval(path, digest)
    raise Denied(expected)


def _issue(repo: str, number: int) -> dict:
    issue = gh_json(["api", f"repos/{repo}/issues/{number}"])
    if (_get(issue, "number", int) != number or "pull_request" in issue or
            _get(issue, "html_url", str).lower() != f"https://github.com/{repo}/issues/{number}".lower()):
        raise Incomplete("回傳的票不是授權目標")
    return issue


def _comment(repo: str, req: dict) -> int | None:
    number = req["id"]
    count = _get(_issue(repo, number), "comments", int)
    endpoint = f"repos/{repo}/issues/{number}"
    pages = gh_json(["api", f"{endpoint}/comments?per_page=100", "--paginate", "--slurp"])
    if not isinstance(pages, list) or not pages or not all(isinstance(page, list) for page in pages):
        raise Incomplete("留言分頁資料不全")
    comments = [c for page in pages for c in page]
    if len(comments) != count or len({_get(c, "id", int) for c in comments}) != count:
        raise Incomplete("留言數量與票上紀錄不符或有重複")
    matches = []
    for c in comments:
        if _get(c, "issue_url", str).lower() != f"https://api.github.com/{endpoint}".lower():
            raise Incomplete("留言不屬於授權目標")
        if _get(c, "body", str) == req["body"] and _get(_get(c, "user", dict), "login", str) == req["actor"]:
            matches.append(c["id"])
    if len(matches) > 1:
        raise Incomplete("同內容留言超過一則，需先核對")
    return matches[0] if matches else None


def _current(repo: str, req: dict) -> int | None:
    """已達成回傳物件 ID。只有完整、未達成且可安全送出的情況才回 None。"""
    if req["op"] == "comment":
        return _comment(repo, req)
    issues = fetch_issues(repo)
    if not issues and req["op"] == "create":
        owner, name = repo.split("/")
        query = ("query($o:String!,$n:String!){repository(owner:$o,name:$n){"
                 "nameWithOwner hasIssuesEnabled issues(first:1){totalCount}}}")
        data = gh_json(["api", "graphql", "-f", f"query={query}", "-f", f"o={owner}", "-f", f"n={name}"])
        obj = _get(_get(data, "data", dict), "repository", dict)
        if (not data.get("errors") and _get(obj, "nameWithOwner", str).lower() == repo.lower()
                and _get(obj, "hasIssuesEnabled", bool) and _get(_get(obj, "issues", dict), "totalCount", int) == 0):
            return None
    if not issues or any(i["url"].lower() != f"https://github.com/{repo}/issues/{i['number']}".lower()
                         for i in issues):
        raise Incomplete("無法核對票單，查回 0 張或包含其他 repo 的票")
    by_number = {i["number"]: i for i in issues}
    if req["op"] == "create":
        matches = [i for i in issues if i["title"] == req["title"]]
        if not matches:
            return None
        i = matches[0]
        if (len(matches) != 1 or i["body"] != req["body"] or
                _get(_get(_issue(repo, i["number"]), "user", dict), "login", str) != req["actor"] or
                not set(req.get("labels", [])).issubset({x["name"] for x in i["labels"]})):
            raise Incomplete("已有同名票，無法唯一確認作者、內容與標籤")
        return i["number"]
    n = req["id"]
    i = by_number.get(n)
    if not i:
        raise Incomplete("讀不到授權關閉的票")
    if i["state"] == "CLOSED":
        if i["stateReason"] != req["reason"].upper():
            raise Incomplete("已關閉，理由與本次授權不符")
        return n
    blockers, _, problem = all_blockers(i, repo, by_number)
    if problem or any(b["open"] for b in blockers):
        raise Incomplete(problem or "仍有未解除的 blocker，不關票")
    return None


def validate_request(req: dict) -> None:
    fields = {"create": {"title", "body"}, "comment": {"id", "body"}, "close": {"id", "reason"}}
    if not isinstance(req, dict) or not isinstance(req.get("op"), str) or req["op"] not in fields:
        raise ValueError("github-write 只支援 create、comment、close")
    required = fields[req["op"]] | {"op", "actor"}
    if set(req) - required - ({"labels"} if req["op"] == "create" else set()):
        raise ValueError("請求含不支援的欄位")
    if any(not isinstance(req.get(k), str) or not req[k].strip() for k in required - {"id"}):
        raise ValueError("缺少必要字串欄位")
    if "id" in required and (type(req.get("id")) is not int or req["id"] < 1):
        raise ValueError("id 必須是正整數")
    if req["op"] == "close" and req["reason"] not in ("completed", "not_planned"):
        raise ValueError("關閉理由只能為 completed 或 not_planned")
    if "labels" in req and (not isinstance(req["labels"], list) or
                            not all(isinstance(x, str) and x.strip() for x in req["labels"])):
        raise ValueError("labels 必須是字串清單")


@dataclass(frozen=True)
class Result:
    id: int
    written: bool


def github_write(repo: str, req: dict, approval: Approval) -> Result:
    if _get(gh_json(["api", "user"]), "login", str) != req["actor"]:
        raise Incomplete("登入者與授權帳號不符")
    existing = _current(repo, req)
    if existing is not None:
        return Result(existing, False)
    endpoint = f"repos/{repo}/issues"
    method = "POST"
    if req["op"] == "create":
        body = {k: req[k] for k in ("title", "body", "labels") if k in req}
    elif req["op"] == "comment":
        endpoint += f"/{req['id']}/comments"
        body = {"body": req["body"]}
    else:
        endpoint += f"/{req['id']}"
        method = "PATCH"
        body = {"state": "closed", "state_reason": req["reason"]}
    try:
        approval.sent.touch(exist_ok=False, mode=0o600)
    except FileExistsError:
        raise Incomplete("先前可能已寫入，目前仍查不到結果，不重送") from None
    gh_json(["api", endpoint, "--method", method, "--input", "-"], body=body)
    confirmed = _current(repo, req)
    if confirmed is None:
        raise Incomplete("已送出，尚未查到結果，不重送")
    return Result(confirmed, True)
