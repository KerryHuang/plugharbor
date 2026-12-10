#!/usr/bin/env python3
"""github_planning 與 next／planning-read 子命令的測試。直接執行：python3 test_github_planning.py"""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import github_planning as gp  # noqa: E402
import ticket_backend as tb  # noqa: E402
from test_planning import CFG, REPO, board, issue, ref  # noqa: E402

PROJ = {"owner": "example-org", "number": 3}


def item(item_id, number=None, kind="Issue", repo=REPO, status=None, area=None):
    content = {"__typename": kind}
    if kind == "Issue":
        content.update(number=number, repository={"nameWithOwner": repo})
    return {"id": item_id, "content": content,
            "status": status and {"name": status}, "area": area and {"name": area}}


def page(nodes, total, cursor=None):
    return {"data": {"repositoryOwner": {"projectV2": {"id": "P", "items": {
        "totalCount": total, "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
        "nodes": nodes}}}}}


def fake(*pages):
    calls, queue = [], list(pages)

    def run(args):
        calls.append(args)
        return queue.pop(0)
    return run, calls


class FetchBoard(unittest.TestCase):
    def test_two_pages_keep_order(self):
        run, calls = fake(page([item("A", 3, status="Todo", area="會計")], 2, "c1"), page([item("B", 1)], 2))
        r = gp.fetch_board(PROJ, REPO, "領域", run)
        self.assertEqual(r, {"project_id": "P", "items": [
            {"item_id": "A", "number": 3, "status": "Todo", "area": "會計"},
            {"item_id": "B", "number": 1, "status": None, "area": None}]})
        self.assertIn("after=c1", calls[1])
        self.assertNotIn("after=c1", calls[0])
        self.assertIn("area=領域", calls[0])
        self.assertIn("status=Status", calls[0])
        self.assertTrue(any("direction:ASC" in a and "field:POSITION" in a for a in calls[0]))

    def test_without_area_field_query_has_no_area(self):
        run, calls = fake(page([item("A", 1)], 1))
        gp.fetch_board(PROJ, REPO, None, run)
        self.assertFalse(any("$area" in a for a in calls[0]))

    def test_total_at_limit_is_incomplete(self):
        run, _ = fake(page([item("A", 1)], 1000, "c1"))
        with self.assertRaises(gp.Incomplete):
            gp.fetch_board(PROJ, REPO, None, run)

    def test_fewer_than_total_is_incomplete(self):
        run, _ = fake(page([item("A", 1)], 2))
        with self.assertRaises(gp.Incomplete):
            gp.fetch_board(PROJ, REPO, None, run)

    def test_next_page_without_cursor_is_incomplete(self):
        broken = page([item("A", 1)], 2, "c1")
        broken["data"]["repositoryOwner"]["projectV2"]["items"]["pageInfo"]["endCursor"] = None
        run, _ = fake(broken)
        with self.assertRaises(gp.Incomplete):
            gp.fetch_board(PROJ, REPO, None, run)

    def test_draft_pr_foreign_and_redacted_have_no_number(self):
        redacted = {"id": "R", "content": None, "status": None}
        run, _ = fake(page([item("D", kind="DraftIssue"), item("PR", kind="PullRequest"),
                            item("F", 1, repo="example-org/other"), redacted,
                            item("A", 2, repo="Example-Org/example-repo")], 5))
        r = gp.fetch_board(PROJ, REPO, None, run)
        self.assertEqual([i["number"] for i in r["items"]], [None, None, None, None, 2])

    def test_missing_project_is_gh_error(self):
        for data in ({"data": {"repositoryOwner": None}}, {"data": {"repositoryOwner": {"projectV2": None}}}):
            run, _ = fake(data)
            with self.assertRaises(gp.GhError):
                gp.fetch_board(PROJ, REPO, None, run)


class FetchIssues(unittest.TestCase):
    def test_args(self):
        run, calls = fake([issue(1)])
        self.assertEqual(gp.fetch_issues(REPO, run), [issue(1)])
        self.assertEqual(calls[0], ["issue", "list", "--repo", REPO, "--state", "all", "--limit", "1000",
                                    "--json", "number,title,state,stateReason,labels,parent,blockedBy,url"])

    def test_at_limit_is_incomplete(self):
        run, _ = fake([issue(i) for i in range(1000)])
        with self.assertRaises(gp.Incomplete):
            gp.fetch_issues(REPO, run)


class GhJson(unittest.TestCase):
    def test_failures_raise_gh_error(self):
        bad = subprocess.CompletedProcess([], 1, "", "HTTP 401")
        garbled = subprocess.CompletedProcess([], 0, "not json", "")
        for effect in ([bad], [garbled], FileNotFoundError("gh")):
            with mock.patch.object(gp.subprocess, "run", side_effect=effect):
                with self.assertRaises(gp.GhError):
                    gp.gh_json(["issue", "list"])


class Cli(unittest.TestCase):
    def run_cli(self, *args, issues=None, brd=None, cfg=CFG):
        with tempfile.TemporaryDirectory() as d:
            extra = []
            for flag, data in (("--issues-json", issues), ("--board-json", brd)):
                if data is not None:
                    f = Path(d) / f"{flag[2:]}.json"
                    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                    extra += [flag, str(f)]
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(tb, "load_config", return_value=cfg), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = tb.main(["ticket_backend.py", *args, *extra])
        return code, json.loads(out.getvalue()) if out.getvalue() else None, err.getvalue()

    def sample(self):
        b = board(3, 6, 1)
        b["items"][1]["area"] = "會計"
        return [issue(1, ["segment"], blockers=[ref(7)]), issue(3, ["segment"]), issue(6, parent=ref(3))], b

    def test_next_ok(self):
        issues, b = self.sample()
        code, out, err = self.run_cli("next", issues=issues, brd=b)
        self.assertEqual(code, 0, err)
        self.assertEqual([s["id"] for s in out["segments"]], [3])

    def test_next_n(self):
        issues = [issue(1, ["segment"]), issue(2, ["segment"])]
        self.assertEqual(len(self.run_cli("next", "--n", "1", issues=issues, brd=board(1, 2))[1]["segments"]), 1)

    def test_next_incomplete_exit_3(self):
        code, out, _ = self.run_cli("next", issues=[], brd=board())
        self.assertEqual((code, out["complete"]), (3, False))

    def test_gh_failure_exit_3(self):
        failed = subprocess.CompletedProcess([], 1, "", "HTTP 502")
        for args in (("next",), ("planning-read",)):
            with mock.patch.object(gp.subprocess, "run", return_value=failed):
                code, out, _ = self.run_cli(*args)
            self.assertEqual((code, out["complete"]), (3, False))
            self.assertIn("HTTP 502", out["notes"][0])

    def test_without_project_next_degrades_and_skips_board(self):
        cfg = {"ticket": {k: v for k, v in CFG["ticket"].items() if k != "project"}}
        with mock.patch.object(gp.subprocess, "run", side_effect=AssertionError("不該呼叫 gh")):
            code, out, err = self.run_cli("next", issues=[issue(1, ["segment"])], cfg=cfg)
            self.assertEqual(code, 0, err)
            self.assertIn("降級", out["notes"][0])
            code, one, err = self.run_cli("planning-read", "--id", "1", issues=[issue(1, ["segment"])], cfg=cfg)
        self.assertEqual((code, one["rank"]), (0, None), err)
        self.assertIn("ticket.project", one["degraded"])

    def test_planning_read_one(self):
        issues, b = self.sample()
        code, out, err = self.run_cli("planning-read", "--id", "6", issues=issues, brd=b)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, {"id": 6, "kind": ["item"], "area": "會計", "rank": None, "blockedBy": []})

    def test_planning_read_all(self):
        issues, b = self.sample()
        code, out, err = self.run_cli("planning-read", issues=issues, brd=b)
        self.assertEqual(code, 0, err)
        self.assertEqual([(t["id"], t["rank"]) for t in out], [(1, 2), (3, 1), (6, None)])
        self.assertEqual(out[0]["blockedBy"], [{"id": 7, "open": True}])

    def test_planning_read_incomplete_exit_3(self):
        cut = issue(1, ["segment"], blockers=[ref(2)])
        cut["blockedBy"]["totalCount"] = 2
        for args, issues in ((("planning-read",), [cut]), (("planning-read",), []),
                             (("planning-read",), [issue(i) for i in range(1000)])):
            code, out, _ = self.run_cli(*args, issues=issues, brd=board(1))
            self.assertEqual((code, out["complete"]), (3, False))

    def test_bad_arguments_exit_2(self):
        issues, b = self.sample()
        self.assertEqual(self.run_cli("planning-read", "--id", "99", issues=issues, brd=b)[0], 2)
        self.assertEqual(self.run_cli("next", "--n", "0", issues=issues, brd=b)[0], 2)
        self.assertEqual(self.run_cli("next", "--bogus")[0], 2)

    def test_config_errors_exit_2(self):
        for tool in ("gitea", "linear", "jira"):
            code, _, err = self.run_cli("next", cfg={"ticket": {**CFG["ticket"], "tool": tool}})
            self.assertEqual(code, 2)
            self.assertIn(f"{tool} 尚未實作規劃操作", err)
        for drop in ("planning", "repo"):
            cfg = {"ticket": {k: v for k, v in CFG["ticket"].items() if k != drop}}
            code, out, err = self.run_cli("planning-read", cfg=cfg)
            self.assertEqual((code, out), (2, None))
            self.assertIn(f"ticket.{drop}", err)


if __name__ == "__main__":
    unittest.main()
