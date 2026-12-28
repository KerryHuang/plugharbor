#!/usr/bin/env python3
"""三個 CLI 可分別執行 start、interrupt、resume。只替換 gh 程序，狀態留在指定的空白測試目錄。"""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ticket_backend as tb  # noqa: E402

REPO = "sample/board"
ROOT = f"repos/{REPO}/issues"
LOGIN = "tester[offline]"
ACTIONS = [
    {"op": "comment", "id": 1, "body": "本機驗收通過", "actor": LOGIN},
    {"op": "create", "title": "後續工作", "body": "補充說明", "actor": LOGIN, "labels": ["backlog"]},
    {"op": "close", "id": 1, "reason": "completed", "actor": LOGIN},
]


def issue(n):
    return {"number": n, "title": f"工作 {n}", "state": "OPEN", "stateReason": None, "parent": None,
            "body": "", "url": f"https://github.com/{REPO}/issues/{n}", "labels": [{"name": "segment"}],
            "blockedBy": {"nodes": [], "totalCount": 0}}


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class Board:
    def __init__(self, root):
        self.path = root / "board.json"
        self.data = json.loads(self.path.read_text(encoding="utf-8"))
        self.mode = "ok"

    def __call__(self, cmd, **kwargs):
        assert cmd[0] == "gh" and kwargs["timeout"] > 0, cmd
        if self.mode == "missing":
            raise FileNotFoundError("gh")
        if self.mode == "timeout":
            raise subprocess.TimeoutExpired(cmd, 30)
        if self.mode == "invalid":
            return subprocess.CompletedProcess(cmd, 0, "{", "")
        d, args = self.data, cmd[1:]
        issues, comments = d["issues"], d["comments"]
        if args[:2] == ["issue", "list"]:
            assert args[args.index("--repo") + 1] == REPO
            out = [] if self.mode == "empty" else issues
        elif args[:2] == ["api", "graphql"] and "hasIssuesEnabled" in args[3]:
            out = {"data": {"repository": {"nameWithOwner": REPO, "hasIssuesEnabled": True,
                                            "issues": {"totalCount": len(issues)}}}}
        elif args[:2] == ["api", "graphql"]:
            nodes = [{"id": str(i), "content": {"__typename": "Issue", "number": i,
                      "repository": {"nameWithOwner": REPO}}, "status": None} for i in (2, 1, 3)]
            out = {"data": {"repositoryOwner": {"projectV2": {"id": "P", "items": {
                "nodes": nodes, "totalCount": 4 if self.mode == "cut" else 3,
                "pageInfo": {"hasNextPage": False, "endCursor": None}}}}}}
        elif args == ["api", "user"]:
            out = {"login": LOGIN}
        elif args[0] == "api" and "--input" in args:
            path, method = args[1], args[args.index("--method") + 1]
            body = json.loads(kwargs["input"])
            assert args[args.index("--input") + 1] == "-"
            if path == ROOT + "/1/comments" and method == "POST":
                out = {"id": len(comments) + 10, "body": body["body"], "user": {"login": LOGIN},
                       "issue_url": f"https://api.github.com/{ROOT}/1"}
                comments.append(out)
                op = "comment"
            elif path == ROOT and method == "POST":
                out = issue(len(issues) + 1)
                out.update(title=body["title"], body=body["body"], labels=[{"name": x} for x in body["labels"]])
                issues.append(out)
                op = "create"
            elif path == ROOT + "/1" and method == "PATCH":
                assert body == {"state": "closed", "state_reason": "completed"}
                out = issues[0]
                out.update(state="CLOSED", stateReason="COMPLETED")
                op = "close"
            else:
                raise AssertionError(cmd)
            d["writes"].append(op)
            save(self.path, d)
            if self.mode == "disconnect":
                raise subprocess.TimeoutExpired(cmd, 30)
            if self.mode == "stale":
                self.data = {**d, "comments": []}
        elif args[:2] == ["api", ROOT + "/1/comments?per_page=100"]:
            assert "--paginate" in args and "--slurp" in args
            out = [[]] if self.mode == "cut-comments" else [comments]
        elif args[0] == "api" and args[1].startswith(ROOT + "/"):
            n = int(args[1].split("/")[-1])
            out = {"number": n, "comments": len(comments), "html_url": issues[n-1]["url"], "user": {"login": LOGIN}}
        else:
            raise AssertionError(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")


def setup(root):
    root.mkdir()
    (root / "repo/.plugharbor").mkdir(parents=True)
    save(root / "repo/.plugharbor/lifecycle.yml", {"ticket": {"tool": "github", "repo": REPO,
         "project": {"owner": "sample", "number": 7}, "planning": {}, "states": {"done": "closed"}}})
    (root / "deny").write_text("private-fixture\n", encoding="utf-8")
    ready, blocked, done = map(issue, [1, 2, 3])
    blocked["blockedBy"] = {"nodes": [{"number": 1, "state": "OPEN", "url": ready["url"]}], "totalCount": 1}
    done.update(state="CLOSED", stateReason="COMPLETED")
    save(root / "board.json", {"issues": [ready, blocked, done], "comments": [], "writes": []})


def call(root, board, code, *argv):
    output, err, cwd = io.StringIO(), io.StringIO(), Path.cwd()
    try:
        os.chdir(root / "repo")
        with patch.dict(os.environ, {"HOME": str(root), "USERPROFILE": str(root),  # Windows 的 Path.home() 讀 USERPROFILE
                                     "LEAK_DENYLIST": str(root / "deny"),
                                     "GH_HOST": "github.com"}, clear=True), \
             patch.object(subprocess, "run", side_effect=board), \
             contextlib.redirect_stdout(output), contextlib.redirect_stderr(err):
            actual = tb.main(["ticket_backend.py", *argv])
    finally:
        os.chdir(cwd)
    if actual != code:
        raise AssertionError((argv, actual, code, output.getvalue(), err.getvalue()))
    return json.loads(output.getvalue())


def request(root, op):
    return ["github-write", str(root / (op + ".json"))]


def approved(root, op):
    return [*request(root, op), "--approval", str(root / (op + ".allow"))]


def run_step(step, root):
    if step == "start":
        setup(root)
    board = Board(root)
    if step == "start":
        ready = call(root, board, 0, "next")
        assert ready["complete"] and [s["id"] for s in ready["segments"]] == [1]
        for mode in ("cut", "missing", "invalid", "timeout"):
            board.mode = mode
            result = call(root, board, 3, "next")
            assert result["complete"] is False and result["segments"] == []
        board.mode = "missing"
        assert call(root, board, 0, "stage", "done")["close"]
        for action in ACTIONS:
            op = action["op"]
            save(root / (op + ".json"), action)
            preview = call(root, board, 7, *request(root, op))
            save(root / (op + ".allow"), preview["approval"])
        assert not board.data["writes"]
        return {"step": step, "ready": [1], "writes": [], "rejected": ["cut", "missing", "invalid", "timeout"]}
    if step == "interrupt":
        assert not board.data["writes"]
        board.mode = "disconnect"
        for action in ACTIONS:
            result = call(root, board, 3, *approved(root, action["op"]))
            assert result["ok"] is False and result["uncertain"]
    elif step == "resume":
        assert board.data["writes"] == ["comment", "create", "close"]
        board.mode = "cut-comments"
        assert call(root, board, 3, *approved(root, "comment"))["ok"] is False
        board.mode = "ok"
        for action in reversed(ACTIONS):
            result = call(root, board, 0, *approved(root, action["op"]))
            assert result["ok"] and not result["written"]
    else:
        raise ValueError(step)
    data = Board(root).data
    assert data["writes"] == ["comment", "create", "close"] and len(data["comments"]) == 1
    assert [i["state"] for i in data["issues"]] == ["CLOSED", "OPEN", "CLOSED", "OPEN"]
    return {"step": step, "writes": data["writes"], "comments": len(data["comments"]), "issues": len(data["issues"])}


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "state"
        run_step("start", self.root)
        self.board = Board(self.root)

    def test_mismatched_authority_cannot_write(self):
        cmd = approved(self.root, "comment")
        for change in ({"id": 2}, {"body": "另一個內容"}, {"actor": "other"}):
            save(self.root / "comment.json", {**ACTIONS[0], **change})
            call(self.root, self.board, 7, *cmd)
        save(self.root / "comment.json", ACTIONS[0])
        save(self.root / "repo/allow", json.loads((self.root / "comment.allow").read_text(encoding="utf-8")))
        call(self.root, self.board, 7, *cmd[:-1], str(self.root / "repo/allow"))
        self.assertEqual(self.board.data["writes"], [])

    def test_denylist_and_target_fail_closed(self):
        for op, changes, code in (("comment", {"actor": "other"}, 3),
                                  ("comment", {"body": "private-fixture"}, 4),
                                  ("close", {"id": 2}, 3),
                                  ("close", {"id": 3, "reason": "not_planned"}, 3)):
            spec = next(action for action in ACTIONS if action["op"] == op)
            save(self.root / (op + ".json"), {**spec, **changes})
            preview = call(self.root, self.board, 7, *request(self.root, op))
            save(self.root / (op + ".allow"), preview["approval"])
            call(self.root, self.board, code, *approved(self.root, op))
        (self.root / "deny").write_text("", encoding="utf-8")
        call(self.root, self.board, 5, *approved(self.root, "create"))
        self.assertEqual(self.board.data["writes"], [])

    def test_read_after_write_and_replay(self):
        for action in ACTIONS:
            cmd = approved(self.root, action["op"])
            self.assertTrue(call(self.root, self.board, 0, *cmd)["written"])
            self.assertFalse(call(self.root, self.board, 0, *cmd)["written"])
        self.assertEqual(self.board.data["writes"], ["comment", "create", "close"])

    def test_stale_read_never_reposts(self):
        self.board.mode = "stale"
        for _ in range(2):
            result = call(self.root, self.board, 3, *approved(self.root, "comment"))
            self.assertTrue(result["uncertain"])
        self.assertEqual(self.board.data["writes"], ["comment"])

    def test_create_rejects_empty_or_foreign_issue_list(self):
        self.board.mode = "empty"
        call(self.root, self.board, 3, *approved(self.root, "create"))
        self.board.mode = "ok"
        self.board.data["issues"][0]["url"] = "https://github.com/sample/other/issues/1"
        call(self.root, self.board, 3, *approved(self.root, "create"))
        self.assertEqual(self.board.data["writes"], [])

    def test_first_issue_needs_independent_empty_repo_confirmation(self):
        self.board.data["issues"] = []
        cmd = approved(self.root, "create")
        self.assertTrue(call(self.root, self.board, 0, *cmd)["written"])
        self.assertFalse(call(self.root, self.board, 0, *cmd)["written"])
        self.assertEqual(self.board.data["writes"], ["create"])

    def test_leak_without_site_packages_or_gh(self):
        result = subprocess.run([sys.executable, "-IBS", str(HERE / "ticket_backend.py"),
                                 "leak", str(self.root / "comment.json")],
                                cwd=self.root, capture_output=True, text=True, timeout=30,
                                env={"PATH": str(self.root), "HOME": str(self.root), "USERPROFILE": str(self.root),
                                     "LEAK_DENYLIST": str(self.root / "deny")})
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_three_processes_without_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "standalone"
            shutil.copytree(HERE.parents[2], package, ignore=shutil.ignore_patterns("__pycache__", ".venv"))
            demo = package / "skills/ticket-ops/scripts/test_handoff.py"
            for step in ("start", "interrupt", "resume"):
                p = subprocess.run([sys.executable, "-I", str(demo), step, str(root / "state")], cwd=root,
                                   capture_output=True, text=True, encoding="utf-8", timeout=30)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(json.loads(p.stdout)["step"], step)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("驗收需要 Python 啟用 assert，請勿加 -O")
    if len(sys.argv) == 3 and sys.argv[1] in ("start", "interrupt", "resume"):
        print(json.dumps(run_step(sys.argv[1], Path(sys.argv[2]).resolve())))
    else:
        unittest.main()
