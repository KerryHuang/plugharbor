#!/usr/bin/env python3
"""github_planning 與 next／planning-read／rank-move 子命令的測試。直接執行：python3 test_github_planning.py"""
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
from planning import load_planning  # noqa: E402
from config import ConfigMissing  # noqa: E402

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
        result = queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return result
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

    def test_draft_pr_and_foreign_have_no_number(self):
        run, _ = fake(page([item("D", kind="DraftIssue"), item("PR", kind="PullRequest"),
                            item("F", 1, repo="example-org/other"),
                            item("A", 2, repo="Example-Org/example-repo")], 4))
        r = gp.fetch_board(PROJ, REPO, None, run)
        self.assertEqual([i["number"] for i in r["items"]], [None, None, None, 2])

    def test_missing_project_is_gh_error(self):
        for data in ({"data": {"repositoryOwner": None}}, {"data": {"repositoryOwner": {"projectV2": None}}}):
            run, _ = fake(data)
            with self.assertRaises(gp.GhError):
                gp.fetch_board(PROJ, REPO, None, run)


def without(d, key):
    return {k: v for k, v in d.items() if k != key}


class BadIssues(unittest.TestCase):
    BAD = {
        "頂層不是 list": {"message": "x"},
        "元素不是物件": [None],
        "state null": [{**issue(1), "state": None}],
        "state 未知": [{**issue(1), "state": "MERGED"}],
        "缺 parent": [without(issue(1), "parent")],
        "parent 空物件": [{**issue(1), "parent": {}}],
        "parent url 不是票": [{**issue(1), "parent": {"number": 2, "url": "x"}}],
        "parent url 是陣列": [{**issue(1), "parent": {"number": 2, "url": [ref(2)["url"]]}}],
        "缺 labels": [without(issue(1), "labels")],
        "label 缺 name": [{**issue(1), "labels": [{}]}],
        "number 是字串": [{**issue(1), "number": "1"}],
        "缺 title": [without(issue(1), "title")],
        "缺 stateReason": [without(issue(1), "stateReason")],
        "缺 body": [without(issue(1), "body")],
    }

    def test_fetch_issues_rejects(self):
        for name, data in self.BAD.items():
            run, _ = fake(data)
            with self.subTest(name), self.assertRaises(gp.GhError):
                gp.fetch_issues(REPO, run)

    def test_real_nulls_accepted(self):
        data = [{**issue(1), "stateReason": "", "parent": None}, {**issue(2), "stateReason": None}]
        run, _ = fake(data)
        self.assertEqual(gp.fetch_issues(REPO, run), data)


class BadGraphql(unittest.TestCase):
    def assert_rejected(self, data, area="領域"):
        run, _ = fake(data)
        with self.assertRaises(gp.GhError):
            gp.fetch_board(PROJ, REPO, area, run)

    def test_errors_with_partial_data(self):
        self.assert_rejected({**page([item("A", 1)], 1), "errors": [{"message": "FORBIDDEN"}]})

    def test_bad_envelope(self):
        conn = lambda d: d["data"]["repositoryOwner"]["projectV2"]["items"]  # noqa: E731
        for key, value in (("nodes", None), ("pageInfo", {}), ("pageInfo", None), ("totalCount", None)):
            data = page([item("A", 1)], 1)
            conn(data)[key] = value
            with self.subTest(key=key, value=value):
                self.assert_rejected(data)
        for data in ([], None, {"data": None}):
            with self.subTest(data=data):
                self.assert_rejected(data)

    def test_bad_node(self):
        good = item("A", 1)
        for name, node in {
                "null": None, "缺 id": without(good, "id"), "缺 content": without(good, "content"),
                "缺 status": without(good, "status"), "缺 area": without(good, "area"),
                "content 空物件": {**good, "content": {}},
                "Issue 缺 number": {**good, "content": {"__typename": "Issue", "repository": {"nameWithOwner": REPO}}},
                "Issue 缺 repository": {**good, "content": {"__typename": "Issue", "number": 1}},
                "欄位不是單選": {**good, "area": {}}, "name 型別錯": {**good, "status": {"name": 1}}}.items():
            with self.subTest(name):
                self.assert_rejected(page([node], 1))


    def test_null_option_name_means_no_value(self):
        run, _ = fake(page([{**item("A", 1), "status": {"name": None}, "area": {"name": None}}], 1))
        self.assertEqual(gp.fetch_board(PROJ, REPO, "領域", run)["items"],
                         [{"item_id": "A", "number": 1, "status": None, "area": None}])


class BadPaging(unittest.TestCase):
    def assert_incomplete(self, *pages):
        run, _ = fake(*pages)
        with self.assertRaises(gp.Incomplete):
            gp.fetch_board(PROJ, REPO, None, run)

    def test_duplicate_item(self):
        self.assert_incomplete(page([item("A", 1)], 2, "c1"), page([item("A", 1)], 2))

    def test_cursor_cycle(self):
        self.assert_incomplete(page([item("A", 1)], 4, "c1"), page([item("B", 2)], 4, "c2"),
                               page([item("C", 3)], 4, "c1"), page([item("D", 4)], 4))

    def test_more_items_than_total_stops(self):
        """每頁都是新 item、新游標、永遠 hasNextPage：超過 totalCount 就要停。"""
        run, calls = fake(*[page([item(f"I{n}", n)], 2, f"c{n}") for n in range(1, 6)])
        with self.assertRaises(gp.Incomplete):
            gp.fetch_board(PROJ, REPO, None, run)
        self.assertEqual(len(calls), 3)

    def test_total_changed(self):
        self.assert_incomplete(page([item("A", 1)], 3, "c1"), page([item("B", 2)], 2))


class FetchIssues(unittest.TestCase):
    def test_args(self):
        run, calls = fake([issue(1)])
        self.assertEqual(gp.fetch_issues(REPO, run), [issue(1)])
        self.assertEqual(calls[0], ["issue", "list", "--repo", REPO, "--state", "all", "--limit", "1000",
                                    "--json", "number,title,state,stateReason,labels,parent,blockedBy,url,body"])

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

    def test_incomplete_selection_never_offers_an_actionable_ticket(self):
        first, second = issue(1, ["segment"]), issue(2, ["segment"])
        cut = {**second, "blockedBy": {"totalCount": 1, "nodes": []}}
        for issues, brd in (([first, first], board(1)), ([first, cut], board(1, 2)),
                            ([first], board(1, 2)), ([first], board(1, 1))):
            with self.subTest(issues=issues, brd=brd):
                code, out, _ = self.run_cli("next", issues=issues, brd=brd)
                self.assertEqual((code, out["complete"], out["segments"]), (3, False, []))

    def test_missing_authorization_blocks_writes_before_gh(self):
        with mock.patch.object(gp.subprocess, "run", side_effect=AssertionError("未授權不能執行 gh")):
            code, out, _ = self.run_cli("rank-move", "1")
            self.assertEqual(code, 7)
            self.assertFalse(out["ok"])

    def test_offline_half_input_does_not_contact_gh(self):
        with mock.patch.object(gp.subprocess, "run", side_effect=AssertionError("缺快照不得呼叫 gh")):
            for kwargs in ({"issues": [issue(1, ["segment"])]}, {"brd": board(1)}):
                code, out, _ = self.run_cli("next", **kwargs)
                self.assertEqual((code, out["complete"]), (3, False))

    def test_redacted_board_item_blocks_selection(self):
        nodes = [item("A", 1), {"id": "R", "content": None, "status": None}]
        rows = [[issue(1, ["segment"])], page(nodes, 2)]
        with mock.patch.object(gp.subprocess, "run", side_effect=[
                subprocess.CompletedProcess([], 0, json.dumps(r), "") for r in rows]):
            cfg = {"ticket": {**CFG["ticket"], "planning": {}}}
            code, out, _ = self.run_cli("next", cfg=cfg)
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

    def test_bad_data_exit_3(self):
        issues, b = self.sample()
        for args in (("next",), ("planning-read",)):
            for bad_issues, bad_board in (([{**issues[0], "state": None}], b), ({}, b),
                                          (issues, {"items": [{}]}), (issues, [])):
                code, out, err = self.run_cli(*args, issues=bad_issues, brd=bad_board)
                self.assertEqual((code, out and out["complete"]), (3, False), err)

    def test_board_json_at_limit_exit_3(self):
        for args in (("next",), ("planning-read",)):
            code, out, err = self.run_cli(*args, issues=[issue(1, ["segment"])], brd=board(*range(1, 1001)))
            self.assertEqual((code, out["complete"]), (3, False), err)
            self.assertIn("上限", out["notes"][0])

    def test_marker_rank_exit_2(self):
        cfg = {"ticket": {**CFG["ticket"], "planning": {**CFG["ticket"]["planning"], "rank": {"mode": "marker"}}}}
        issues, b = self.sample()
        for args in (("next",), ("planning-read",)):
            code, out, err = self.run_cli(*args, issues=issues, brd=b, cfg=cfg)
            self.assertEqual((code, out), (2, None))
            self.assertIn("marker", err)

    def test_field_mode_without_field_name_exit_2(self):
        cfg = {"ticket": {**CFG["ticket"], "planning": {**CFG["ticket"]["planning"], "area": {"mode": "field"}}}}
        for args in (("next",), ("planning-read", "--id", "1"), ("rank-move", "1"), ("kind", "segment"),
                     ("area", "會計")):
            with mock.patch.object(gp.subprocess, "run", side_effect=AssertionError("不該呼叫 gh")):
                code, out, err = self.run_cli(*args, cfg=cfg)
            self.assertEqual((code, out), (2, None), args)
            self.assertIn("ticket.planning.area.field", err)

    def label_cfg(self, project=True):
        ticket = {k: v for k, v in CFG["ticket"].items() if project or k != "project"}
        planning = {**ticket["planning"], "areas": ["核心平台", "會計"]}
        if project:
            planning["area"] = {"mode": "label"}
        return {"ticket": {**ticket, "planning": planning}}

    def viewed(self, *names):
        return subprocess.CompletedProcess([], 0, json.dumps({"labels": [{"name": n} for n in names]}), "")

    def test_area_with_id_removes_every_other_area_label_on_ticket(self):
        for project in (True, False):  # False：field 模式沒設 Project，退回 label
            with mock.patch.object(gp.subprocess, "run", return_value=self.viewed(
                    "area:舊領域", "area:會計", "area:核心平台", "segment")) as run:
                code, out, err = self.run_cli("area", "會計", "--id", "5", cfg=self.label_cfg(project))
            self.assertEqual(code, 0, err)
            self.assertEqual(out["labels_add"], ["area:會計"])
            self.assertEqual(out["labels_remove"], ["area:核心平台", "area:舊領域"])
            self.assertEqual(run.call_args[0][0],
                             ["gh", "issue", "view", "5", "--repo", REPO, "--json", "labels"])

    def test_area_without_id_does_not_read(self):
        with mock.patch.object(gp.subprocess, "run", side_effect=AssertionError("不該呼叫 gh")):
            code, out, err = self.run_cli("area", "會計", cfg=self.label_cfg())
        self.assertEqual((code, out["labels_remove"]), (0, ["area:核心平台"]), err)

    def test_area_field_mode_with_id_does_not_read(self):
        with mock.patch.object(gp.subprocess, "run", side_effect=AssertionError("不該呼叫 gh")):
            code, out, err = self.run_cli("area", "會計", "--id", "5")
        self.assertEqual((code, out["mode"]), (0, "field"), err)

    def test_area_with_id_unreadable_ticket_exit_3(self):
        for result in (subprocess.CompletedProcess([], 1, "", "HTTP 502"),
                       subprocess.CompletedProcess([], 0, "{}", "")):
            with mock.patch.object(gp.subprocess, "run", return_value=result):
                code, out, _ = self.run_cli("area", "會計", "--id", "5", cfg=self.label_cfg())
            self.assertEqual((code, out["complete"]), (3, False))
            self.assertNotIn("labels_remove", out)

    def test_config_errors_exit_2(self):
        for tool in ("linear", "jira"):
            code, _, err = self.run_cli("next", cfg={"ticket": {**CFG["ticket"], "tool": tool}})
            self.assertEqual(code, 2)
            self.assertIn(f"{tool} 尚未實作規劃操作", err)
        for drop in ("planning", "repo"):
            cfg = {"ticket": {k: v for k, v in CFG["ticket"].items() if k != drop}}
            code, out, err = self.run_cli("planning-read", cfg=cfg)
            self.assertEqual((code, out), (2, None))
            self.assertIn(f"ticket.{drop}", err)


MOVED = {"data": {"updateProjectV2ItemPosition": {"clientMutationId": None}}}
SEGMENTS = [issue(1, ["segment"]), issue(2, ["segment"]), issue(3)]


def ordered(*ids):
    """看板一頁：I<票號> 是本 repo 的票，D 是草稿，F 是別 repo 撞號的票。"""
    nodes = [item(i, kind="DraftIssue") if i == "D" else item(i, 2, repo="example-org/other") if i == "F"
             else item(i, int(i[1:])) for i in ids]
    return page(nodes, len(nodes))


def mutations(calls):
    return [c for c in calls if any("updateProjectV2ItemPosition" in a for a in c)]


def writes(calls):
    return [c for c in calls if c in mutations(calls) or c[:2] == ["project", "item-add"]]


class RankMove(unittest.TestCase):
    P = load_planning(CFG)

    def move(self, issue_id, after_id, *results, proj=PROJ, p=None):
        run, self.calls = fake(*results)
        self.sleeps = []
        return gp.rank_move(p or self.P, proj, REPO, issue_id, after_id, run, self.sleeps.append)

    def test_to_top_omits_after_id(self):
        r = self.move(1, None, SEGMENTS, ordered("D", "I2", "I1"), MOVED, ordered("I1", "D", "I2"))
        self.assertEqual(r, {"ok": True, "added": False})
        (m,) = mutations(self.calls)
        self.assertFalse(any("afterId" in a or a.startswith("a=") for a in m))
        self.assertIn("p=P", m)
        self.assertIn("i=I1", m)
        self.assertEqual(self.sleeps, [])

    def test_after_uses_that_tickets_own_item_id(self):
        self.move(1, 2, SEGMENTS, ordered("I1", "D", "I2", "F"), MOVED, ordered("D", "I2", "I1", "F"))
        (m,) = mutations(self.calls)
        self.assertTrue(any("afterId:$a" in a for a in m))
        self.assertIn("a=I2", m)
        self.assertIn("i=I1", m)

    def test_not_on_board_is_added_first(self):
        r = self.move(1, 2, SEGMENTS, ordered("I2"), {"id": "NEW"}, MOVED,
                      page([item("I2", 2), item("NEW", 1)], 2))
        self.assertEqual(r, {"ok": True, "added": True})
        self.assertEqual(self.calls[2], ["project", "item-add", "3", "--owner", "example-org",
                                         "--url", SEGMENTS[0]["url"], "--format", "json"])
        self.assertIn("i=NEW", mutations(self.calls)[0])

    def test_readback_retries_until_visible(self):
        r = self.move(1, None, SEGMENTS, ordered("I2"), {"id": "I1"}, MOVED,
                      ordered("I2"), ordered("I2", "I1"), gp.GhError("HTTP 502"), ordered("I1", "I2"))
        self.assertEqual(r, {"ok": True, "added": True})
        self.assertEqual(self.sleeps, [2, 2, 2])

    def test_readback_mismatch_is_gh_error(self):
        for after, wrong in ((None, ordered("I2", "I1")), (2, ordered("I2", "D", "I1")),
                             (2, ordered("I1", "I2")), (2, ordered("I2"))):
            with self.subTest(after=after, wrong=wrong), self.assertRaises(gp.GhError):
                self.move(1, after, SEGMENTS, ordered("I2", "I1"), MOVED, *[wrong] * 5)
            self.assertEqual((len(self.calls), self.sleeps), (8, [2] * 4))

    def test_readback_unreadable_says_write_happened(self):
        with self.assertRaisesRegex(gp.Incomplete, "寫入已送出.*HTTP 502"):
            self.move(1, None, SEGMENTS, ordered("I2", "I1"), MOVED, *[gp.GhError("HTTP 502")] * 5)

    # 跨兩頁的看板：after（I2）是第一頁最後一個，目標（I1）是第二頁第一個
    FIRST = page([item("D", kind="DraftIssue"), item("I2", 2)], 4, "c1")
    SECOND = page([item("I1", 1), item("X", kind="DraftIssue")], 4)
    SHORT = page([item("D", kind="DraftIssue")], 4, "cD")  # 只讀到 anchor 前一個，拿它的游標

    def test_pair_across_pages_is_confirmed_in_one_response(self):
        confirm = page([item("I2", 2), item("I1", 1)], 4, "c9")
        r = self.move(1, 2, SEGMENTS, ordered("I1", "I2"), MOVED, self.FIRST, self.SECOND, self.SHORT, confirm)
        self.assertEqual(r, {"ok": True, "added": False})
        short, last = self.calls[-2:]
        self.assertTrue(any("items(first:1," in a for a in short))
        self.assertFalse(any(a.startswith("after=") for a in short))
        self.assertTrue(any("items(first:100," in a for a in last))
        self.assertIn("after=cD", last)

    def test_stitched_pages_are_not_success(self):
        moved = page([item("I2", 2), item("D2", kind="DraftIssue")], 4, "c9")
        with self.assertRaisesRegex(gp.GhError, "順序仍不符"):
            self.move(1, 2, SEGMENTS, ordered("I1", "I2"), MOVED, *[self.FIRST, self.SECOND, self.SHORT, moved] * 5)

    def test_anchor_alone_on_its_page_rereads_from_that_page(self):
        pages = (page([item("D", kind="DraftIssue")], 3, "c1"), page([item("I2", 2)], 3, "c2"),
                 page([item("I1", 1)], 3))
        confirm = page([item("I2", 2), item("I1", 1)], 3)
        self.assertTrue(self.move(1, 2, SEGMENTS, ordered("I1", "I2"), MOVED, *pages, confirm)["ok"])
        self.assertIn("after=c1", self.calls[-1])

    def test_pair_inside_a_later_page_needs_no_extra_read(self):
        pages = (page([item("D", kind="DraftIssue")], 3, "c1"), page([item("I2", 2), item("I1", 1)], 3))
        self.assertTrue(self.move(1, 2, SEGMENTS, ordered("I1", "I2"), MOVED, *pages)["ok"])
        self.assertEqual(len(self.calls), 5)

    def test_confirm_read_failure_says_write_happened(self):
        failed = [self.FIRST, self.SECOND, self.SHORT, gp.GhError("HTTP 502")]
        with self.assertRaisesRegex(gp.Incomplete, "寫入已送出.*HTTP 502"):
            self.move(1, 2, SEGMENTS, ordered("I1", "I2"), MOVED, *failed * 5)

    def test_mutation_without_success_payload_is_write_failure(self):
        for data in (None, {}, [], {"data": None}, {"data": {}}, {"data": {"updateProjectV2ItemPosition": None}}):
            with self.subTest(data=data), self.assertRaisesRegex(gp.GhError, "排序寫入"):
                self.move(1, None, SEGMENTS, ordered("I2", "I1"), data, ordered("I1", "I2"))
            self.assertEqual(self.calls[-1], mutations(self.calls)[0])  # 不讀回

    def test_bad_arguments_write_nothing(self):
        for issue_id, after, brd in ((3, None, ordered("I2", "I3")), (99, None, ordered("I2")),
                                     (1, 3, ordered("I1", "I3")), (1, 99, ordered("I1")),
                                     (1, 2, ordered("I1", "F")), (1, 2, ordered("D")),
                                     (1, 1, ordered("I1"))):
            with self.subTest(issue_id=issue_id, after=after):
                with self.assertRaises(ValueError):
                    self.move(issue_id, after, SEGMENTS, brd)
                self.assertEqual(writes(self.calls), [])

    def test_no_project(self):
        with self.assertRaises(ConfigMissing) as c:
            self.move(1, None, proj=None)
        self.assertEqual((c.exception.key, self.calls), ("ticket.project", []))

    def test_marker_mode(self):
        cfg = {"ticket": {**CFG["ticket"], "planning": {**CFG["ticket"]["planning"], "rank": {"mode": "marker"}}}}
        with self.assertRaisesRegex(ValueError, "marker"):
            self.move(1, None, p=load_planning(cfg))
        self.assertEqual(self.calls, [])

    def test_unreadable_before_write_is_incomplete(self):
        for results in ((gp.GhError("HTTP 502"),), ([],), (SEGMENTS, gp.GhError("HTTP 502")),
                        (SEGMENTS, page([item("I1", 1)], 1000, "c1")), (SEGMENTS, gp.Incomplete("x"))):
            with self.subTest(results=results[-1:]):
                with self.assertRaises(gp.Incomplete):
                    self.move(1, None, *results)
                self.assertEqual(writes(self.calls), [])

    def test_write_failures_are_gh_error(self):
        errors = {**MOVED, "errors": [{"message": "FORBIDDEN"}]}
        for results in ((gp.GhError("item-add 失敗"),), ({},), ({"id": "I1"}, gp.GhError("HTTP 502")),
                        ({"id": "I1"}, errors)):
            with self.subTest(results=results), self.assertRaises(gp.GhError):
                self.move(1, None, SEGMENTS, ordered("I2"), *results)
            self.assertEqual(self.calls[-1], writes(self.calls)[-1])  # 寫失敗就不讀回
        self.assertRaisesRegex(gp.GhError, "已加進看板", self.move, 1, None,
                               SEGMENTS, ordered("I2"), {"id": "I1"}, errors)


    def test_every_failure_after_item_add_says_it_was_added(self):
        for name, error, results in (
                ("讀回不符", gp.GhError, [{"id": "I1"}, MOVED] + [ordered("I2", "I1")] * 5),
                ("讀回失敗", gp.Incomplete, [{"id": "I1"}, MOVED] + [gp.GhError("HTTP 502")] * 5),
                ("item-add 回應沒有 id", gp.GhError, [{}])):
            with self.subTest(name), self.assertRaisesRegex(error, "#1 .*加進看板"):
                self.move(1, None, SEGMENTS, ordered("I2"), *results)

    def test_failure_without_item_add_does_not_claim_it(self):
        with self.assertRaises(gp.GhError) as c:
            self.move(1, None, SEGMENTS, ordered("I2", "I1"), MOVED, *[ordered("I2", "I1")] * 5)
        self.assertNotIn("加進看板", str(c.exception))


class RankMoveCli(unittest.TestCase):
    def run_cli(self, *args, results=(), cfg=CFG):
        queue = [r if isinstance(r, subprocess.CompletedProcess)
                 else subprocess.CompletedProcess([], 0, json.dumps(r), "") for r in results]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(tb, "load_config", return_value=cfg), \
                mock.patch.object(gp.subprocess, "run", side_effect=queue) as run, \
                mock.patch.object(gp.time, "sleep"), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            cmd = ["ticket_backend.py", "rank-move", *args]
            code = tb.main(cmd)
            if code == 7:
                self.assertFalse(run.called)
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "approval.json"
                    path.write_text(json.dumps(json.loads(out.getvalue())["approval"]), encoding="utf-8")
                    out.seek(0)
                    out.truncate()
                    code = tb.main([*cmd, "--approval", str(path)])
        self.calls = [c.args[0][1:] for c in run.call_args_list]
        return code, json.loads(out.getvalue()) if out.getvalue() else None, err.getvalue()

    def test_ok(self):
        code, out, err = self.run_cli("1", "--after", "2",
                                      results=[SEGMENTS, ordered("I1", "I2"), MOVED, ordered("I2", "I1")])
        self.assertEqual((code, out), (0, {"ok": True, "added": False}), err)
        self.assertIn("a=I2", mutations(self.calls)[0])

    def test_exit_codes(self):
        failed = subprocess.CompletedProcess([], 1, "", "HTTP 502")
        code, out, _ = self.run_cli("1", results=[failed])
        self.assertEqual((code, out["ok"], out["complete"]), (3, False, False))
        code, out, _ = self.run_cli("1", results=[SEGMENTS, ordered("I2", "I1"), failed])
        self.assertEqual((code, out["ok"]), (1, False))
        self.assertIn("HTTP 502", out["notes"][0])
        code, out, _ = self.run_cli("1", results=[SEGMENTS, ordered("I2", "I1"), MOVED] + [ordered("I2", "I1")] * 5)
        self.assertEqual((code, out["ok"]), (1, False))

    def test_bad_mutation_response_exit_1(self):
        for data in (None, {}, {"data": {"updateProjectV2ItemPosition": None}}):
            code, out, err = self.run_cli("1", results=[SEGMENTS, ordered("I2", "I1"), data, ordered("I1", "I2")])
            self.assertEqual((code, out["ok"], len(self.calls)), (1, False, 3), err)

    def test_config_and_argument_errors_exit_2(self):
        self.assertEqual(self.run_cli("1", "--after", "1")[0], 2)
        self.assertEqual(self.run_cli()[0], 2)
        self.assertEqual(self.run_cli("x")[0], 2)
        for drop in ("project", "planning", "repo"):
            cfg = {"ticket": {k: v for k, v in CFG["ticket"].items() if k != drop}}
            code, _, err = self.run_cli("1", cfg=cfg)
            self.assertEqual((code, self.calls), (2, []))
            self.assertIn(f"ticket.{drop}", err)
        code, _, err = self.run_cli("1", cfg={"ticket": {**CFG["ticket"], "tool": "linear"}})
        self.assertEqual(code, 2)
        self.assertIn("linear 尚未實作規劃操作", err)


if __name__ == "__main__":
    unittest.main()
