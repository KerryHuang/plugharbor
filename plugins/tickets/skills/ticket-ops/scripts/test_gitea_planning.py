#!/usr/bin/env python3
"""gitea_planning 與 gitea 設定下規劃子命令的測試。直接執行：python3 test_gitea_planning.py"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gitea_planning as gt  # noqa: E402
import reconcile  # noqa: E402
import ticket_backend as tb  # noqa: E402
from config import ConfigMissing  # noqa: E402
from github_planning import GhError, Incomplete  # noqa: E402
from planning import load_planning  # noqa: E402

REPO = "example-org/example-repo"
CFG = {"ticket": {
    "tool": "gitea", "repo": REPO, "gitea": {"url": "https://gitea.example.com/"},
    "states": {"backlog": "stage:backlog", "todo": "stage:todo", "in-progress": "doing",
               "in-review": "stage:in-review", "done": "closed", "canceled": "canceled"},
    "project": {"number": 7, "options": {"backlog": "待辦", "todo": "待辦", "in-progress": "進行中",
                                         "in-review": "審查中", "done": "完成", "canceled": "完成"}},
    "planning": {"kinds": {"segment": "segment"}, "areas": ["甲", "乙"], "area": {"mode": "label"}},
}}
COLUMNS = {1: "待辦", 2: "進行中", 3: "審查中", 4: "完成"}
TWO_BOARDS = {7: COLUMNS, 8: {c + 10: t for c, t in COLUMNS.items()}}


def cfg_with(**ticket):
    return {"ticket": {**CFG["ticket"], **ticket}}


MULTI = cfg_with(project={"boards": [{"area": "甲", "number": 7}, {"area": "乙", "number": 8}],
                          "options": CFG["ticket"]["project"]["options"]})


class Fake:
    """記憶體裡的 Gitea：只實作本模組用到的端點。資料庫 id ＝ 票號 + 100。"""

    def __init__(self, page_size=2, deps_disabled=False, ignore_move=False, boards=None):
        self.issues, self.deps, self.calls = {}, {}, []
        self.boards = boards or {7: COLUMNS}
        self.columns = {c: [] for cols in self.boards.values() for c in cols}  # column id → [db id]
        self.other_projects = {}  # 票號 → 設定以外的看板
        self.page_size, self.deps_disabled, self.ignore_move = page_size, deps_disabled, ignore_move
        self.sorting = {}

    def add(self, n, *labels, state="open", column=None, title=None):
        self.issues[n] = {"number": n, "id": n + 100, "title": title or f"票{n}", "state": state, "body": "",
                          "html_url": f"https://gitea.example.com/{REPO}/issues/{n}",
                          "labels": [{"name": x} for x in labels], "repository": {"full_name": REPO}}
        if column:
            self.columns[column].append(n + 100)
        return self

    def by_db(self, db):
        return self.issues[db - 100]

    def shown(self, n):
        """多看板時票會帶 projects：由卡片位置推出，再加上設定以外的看板。"""
        if len(self.boards) == 1:
            return self.issues[n]
        on = [{"id": b, "is_closed": False} for b, cols in self.boards.items()
              if any(n + 100 in self.columns[c] for c in cols)]
        # 真的 Gitea 在票沒掛任何看板時回 null，不是空清單
        return {**self.issues[n], "projects": on + self.other_projects.get(n, []) or None}

    def page(self, rows, query):
        size = min(int(query.get("limit", ["30"])[0]), self.page_size)
        start = (int(query.get("page", ["1"])[0]) - 1) * size
        return rows[start:start + size], len(rows)

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        url = urlsplit(path)
        route, query = url.path, parse_qs(url.query)
        if route == "issues":
            return self.page([self.shown(n) for n in self.issues], query)
        if m := re.fullmatch(r"issues/(\d+)", route):
            n = int(m[1])
            if n not in self.issues:
                raise gt.NotFound("404")
            return self.shown(n), None
        if m := re.fullmatch(r"issues/(\d+)/dependencies", route):
            if self.deps_disabled:
                raise gt.NotFound("404")
            return self.page([self.issues[b] for b in self.deps.get(int(m[1]), [])], query)
        if m := re.fullmatch(r"projects/(\d+)/(.+)", route):
            return self.project(method, self.boards[int(m[1])], m[2], query, body)
        raise AssertionError(f"沒預期的呼叫 {method} {path}")

    def project(self, method, cols, route, query, body):
        if route == "columns":
            return self.page([{"id": c, "title": t} for c, t in cols.items()], query)
        if m := re.fullmatch(r"columns/(\d+)/issues", route):
            assert int(m[1]) in cols, "欄位不屬於這個看板"
            return self.page([self.by_db(db) for db in self.columns[int(m[1])]], query)
        if m := re.fullmatch(r"columns/(\d+)/issues/(\d+)", route):
            column, db = int(m[1]), int(m[2])
            assert column in cols, "欄位不屬於這個看板"
            if method == "DELETE":
                self.columns[column].remove(db)
                return None, None
            for c in cols:
                if db in self.columns[c]:
                    self.columns[c].remove(db)
            self.columns[column].append(db)
            return None, None
        if m := re.fullmatch(r"issues/(\d+)/move", route):
            db, column = int(m[1]), body["column_id"]
            assert column in cols, "欄位不屬於這個看板"
            if not self.ignore_move:
                self.sorting[db] = body["sorting"]
                self.columns[column].sort(key=lambda i: self.sorting.get(i, 10 ** 6))
            return None, None
        raise AssertionError(f"沒預期的呼叫 {method} {route}")

    def writes(self):
        return [c for c in self.calls if c[0] != "GET"]

    def numbers(self, column):
        return [db - 100 for db in self.columns[column]]


class Connect(unittest.TestCase):
    def test_missing_token(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "GITEA_TOKEN"):
                gt.connect(CFG)

    def test_missing_url(self):
        with self.assertRaises(ConfigMissing):
            gt.connect(cfg_with(gitea={}))


class FetchIssues(unittest.TestCase):
    def test_pages_until_total(self):
        fake = Fake().add(1).add(2).add(3)
        self.assertEqual([i["number"] for i in gt.fetch_issues(CFG, fake)], [1, 2, 3])

    def test_short_read_is_incomplete(self):
        def run(method, path, body=None):
            return ([], 3)
        with self.assertRaises(Incomplete):
            gt.fetch_issues(CFG, run)

    def test_missing_total_is_incomplete(self):
        def run(method, path, body=None):
            return ([], None)
        with self.assertRaises(Incomplete):
            gt.fetch_issues(CFG, run)

    def test_shape(self):
        fake = Fake().add(4, "segment").add(5, "parent:#4", "doing").add(6, "canceled", state="closed")
        fake.add(7, state="closed")
        fake.deps[5] = [4]
        got = {i["number"]: i for i in gt.fetch_issues(CFG, fake)}
        self.assertEqual(got[5]["parent"]["number"], 4)
        self.assertEqual(got[5]["db_id"], 105)
        self.assertIn({"name": "stage:in-progress"}, got[5]["labels"])
        self.assertEqual(got[5]["blockedBy"]["totalCount"], 1)
        self.assertEqual(got[5]["blockedBy"]["nodes"][0]["state"], "OPEN")
        self.assertEqual((got[6]["state"], got[6]["stateReason"]), ("CLOSED", "NOT_PLANNED"))
        self.assertEqual(got[7]["stateReason"], "COMPLETED")
        self.assertIsNone(got[4]["parent"])

    def test_dependencies_disabled_is_incomplete(self):
        with self.assertRaisesRegex(Incomplete, "Dependencies"):
            gt.fetch_issues(CFG, Fake(deps_disabled=True).add(1))


class FetchBoard(unittest.TestCase):
    def test_overall_order_follows_stage(self):
        fake = Fake().add(1, column=1).add(2, column=2).add(3, column=1).add(4, column=4).add(5, column=3)
        board = gt.fetch_board(CFG, fake)
        self.assertEqual([x["number"] for x in board["items"]], [5, 2, 1, 3, 4])
        self.assertEqual(board["items"][1]["status"], "進行中")

    def test_no_project(self):
        self.assertIsNone(gt.fetch_board(cfg_with(project=None), Fake()))


class MultiBoardRead(unittest.TestCase):
    def test_boards_single_number_unchanged(self):
        self.assertEqual(gt.boards_of(CFG), [(None, 7)])
        self.assertIsNone(gt.boards_of(cfg_with(project=None)))

    def test_boards_in_configured_order(self):
        self.assertEqual(gt.boards_of(MULTI), [("甲", 7), ("乙", 8)])

    def test_boards_config_errors(self):
        a, b = {"area": "甲", "number": 7}, {"area": "乙", "number": 8}
        for project in ({"number": 7, "boards": [a, b]}, {"boards": []}, {"boards": {"甲": 7}}, {"boards": ["甲"]},
                        {"boards": [a, {**b, "area": "甲"}]}, {"boards": [a, {**b, "number": 7}]},
                        {"boards": [a, {**b, "number": "8"}]}, {"boards": [a, {**b, "number": True}]},
                        {"boards": [a]}, {"boards": [a, b, {"area": "丙", "number": 9}]}):
            with self.assertRaisesRegex(ValueError, "ticket.project.boards", msg=project):
                gt.boards_of(cfg_with(project={**project, "options": {}}))

    def test_fetch_board_merges_by_stage_then_board(self):
        fake = Fake(boards=TWO_BOARDS).add(1, column=1).add(2, column=2).add(3, column=11).add(4, column=12)
        board = gt.fetch_board(MULTI, fake)
        self.assertEqual([(x["number"], x["project"]) for x in board["items"]], [(2, 7), (4, 8), (1, 7), (3, 8)])

    def test_fetch_board_empty_board_ok(self):
        board = gt.fetch_board(MULTI, Fake(boards=TWO_BOARDS).add(1, column=1))
        self.assertEqual([x["number"] for x in board["items"]], [1])

    def test_fetch_board_one_board_fails(self):
        fake = Fake(boards=TWO_BOARDS).add(1, column=1)

        def run(method, path, body=None):
            if path.startswith("projects/8/"):
                raise GhError("500")
            return fake(method, path, body)
        with self.assertRaises(GhError):
            gt.fetch_board(MULTI, run)

    def test_missing_column_names_board(self):
        fake = Fake(boards={7: COLUMNS, 8: {11: "待辦", 13: "審查中", 14: "完成"}})
        with self.assertRaisesRegex(ValueError, "看板 8.*進行中|進行中.*看板 8"):
            gt.fetch_board(MULTI, fake)


    def test_projects_shape(self):
        fake = Fake(boards=TWO_BOARDS).add(1, column=1)
        fake.other_projects[1] = [{"id": 1, "is_closed": True}]
        self.assertEqual(gt.fetch_issue(MULTI, 1, fake)["projects"],
                         [{"id": 7, "closed": False}, {"id": 1, "closed": True}])
        self.assertEqual(gt.fetch_issue(MULTI, 2, fake.add(2))["projects"], [])
        for bad in ({}, "", [None], [{"id": 1}], [{"id": "1", "is_closed": False}], [{"id": 1, "is_closed": None}]):
            with self.assertRaises(GhError, msg=bad):
                gt._normalize(MULTI, {**fake.issues[1], "projects": bad})
        with self.assertRaises(GhError):
            gt._normalize(MULTI, fake.issues[1])


class BoardSync(unittest.TestCase):
    def test_adds_with_db_id(self):
        fake = Fake().add(1, "doing")
        self.assertEqual(gt.board_sync(CFG, 1, fake), {"ok": True, "column": "進行中", "moved": True})
        self.assertEqual(fake.writes(), [("POST", "projects/7/columns/2/issues/101", None)])

    def test_right_column_is_left_alone(self):
        fake = Fake().add(1, "stage:todo", column=1).add(2, "stage:todo", column=1)
        self.assertFalse(gt.board_sync(CFG, 1, fake)["moved"])
        self.assertEqual(fake.writes(), [])

    def test_closed_goes_to_done_column(self):
        fake = Fake().add(1, "canceled", state="closed", column=2)
        self.assertEqual(gt.board_sync(CFG, 1, fake)["column"], "完成")

    def test_no_stage_label(self):
        with self.assertRaisesRegex(ValueError, "階段"):
            gt.board_sync(CFG, 1, Fake().add(1))

    def test_missing_column_lists_actual(self):
        cfg = cfg_with(project={"number": 7, "options": {"todo": "Todo"}})
        with self.assertRaisesRegex(ValueError, "待辦"):
            gt.board_sync(cfg, 1, Fake().add(1, "stage:todo"))

    def test_no_project(self):
        self.assertIsNone(gt.board_sync(cfg_with(project=None), 1, Fake().add(1)))

    def test_read_failure_is_incomplete(self):
        def run(method, path, body=None):
            raise GhError("GET issues/1 回 401")
        with self.assertRaises(Incomplete):
            gt.board_sync(CFG, 1, run)

    def test_unknown_issue(self):
        with self.assertRaisesRegex(ValueError, "#9"):
            gt.board_sync(CFG, 9, Fake())


class RankMove(unittest.TestCase):
    def fake(self, **kw):
        fake = Fake(**kw)
        for n in (1, 2, 3):
            fake.add(n, "segment", "stage:todo", column=1)
        return fake.add(4, "segment", "doing", column=2).add(5, "stage:todo", column=1)

    def move(self, fake, issue_id, after_id, cfg=CFG):
        return gt.rank_move(load_planning(cfg), cfg, issue_id, after_id, fake)

    def test_after(self):
        fake = self.fake()
        self.assertEqual(self.move(fake, 1, 3), {"ok": True, "added": False})
        self.assertEqual(fake.numbers(1), [2, 3, 1, 5])
        self.assertEqual([c[2]["sorting"] for c in fake.writes()], [0, 1, 2, 3])

    def test_first(self):
        fake = self.fake()
        self.move(fake, 3, None)
        self.assertEqual(fake.numbers(1), [3, 1, 2, 5])

    def test_not_on_board_is_added(self):
        fake = self.fake().add(6, "segment", "stage:todo")
        self.assertTrue(self.move(fake, 6, 1)["added"])
        self.assertEqual(fake.numbers(1), [1, 6, 2, 3, 5])

    def test_rejections(self):
        for issue_id, after_id, text in ((5, None, "不是段"), (1, 5, "不是段"), (1, 4, "同一欄"),
                                         (1, 1, "自己"), (1, 99, "#99")):
            fake = self.fake()
            with self.assertRaisesRegex(ValueError, text):
                self.move(fake, issue_id, after_id)
            self.assertEqual(fake.writes(), [])

    def test_needs_project(self):
        with self.assertRaises(ConfigMissing):
            self.move(self.fake(), 1, 2, cfg_with(project=None))

    def test_readback_mismatch(self):
        with self.assertRaises(GhError):
            self.move(self.fake(ignore_move=True), 1, 3)


class MultiBoardWrite(unittest.TestCase):
    def fake(self, **kw):
        return Fake(boards=TWO_BOARDS, **kw)

    def test_board_for(self):
        fake = self.fake().add(1, "area:乙")
        self.assertEqual(gt.board_for(MULTI, gt.fetch_issue(MULTI, 1, fake)), 8)
        self.assertEqual(gt.board_for(CFG, gt.fetch_issue(CFG, 1, fake)), 7)

    def test_board_for_area_errors(self):
        for labels in ((), ("area:甲", "area:乙"), ("area:丙",)):
            fake = self.fake().add(1, "stage:todo", *labels)
            with self.assertRaisesRegex(ValueError, "#1 .*area", msg=labels):
                gt.board_sync(MULTI, 1, fake)
            self.assertEqual(fake.writes(), [])

    def test_board_sync_adds_to_area_board(self):
        fake = self.fake().add(1, "doing", "area:乙")
        self.assertEqual(gt.board_sync(MULTI, 1, fake),
                         {"ok": True, "column": "進行中", "moved": True, "project": 8})
        self.assertEqual(fake.writes(), [("POST", "projects/8/columns/12/issues/101", None)])

    def test_board_sync_right_place_is_left_alone(self):
        fake = self.fake().add(1, "doing", "area:乙", column=12)
        self.assertFalse(gt.board_sync(MULTI, 1, fake)["moved"])
        self.assertEqual(fake.writes(), [])

    def test_board_sync_moves_between_boards(self):
        fake = self.fake().add(1, "doing", "area:乙", column=1)
        self.assertTrue(gt.board_sync(MULTI, 1, fake)["moved"])
        self.assertEqual(fake.writes(), [("POST", "projects/8/columns/12/issues/101", None),
                                         ("DELETE", "projects/7/columns/1/issues/101", None)])
        between = fake.calls[fake.calls.index(fake.writes()[0]) + 1:fake.calls.index(fake.writes()[1])]
        self.assertTrue(any(c[1].startswith("projects/8/columns/12/issues") for c in between), "移除前要先讀回")
        self.assertEqual((fake.numbers(1), fake.numbers(12)), ([], [1]))

    def test_board_sync_server_already_left_old_board(self):
        fake = self.fake().add(1, "doing", "area:乙", column=1)

        def run(method, path, body=None):
            result = fake(method, path, body)
            if method == "POST":
                fake.columns[1].clear()
            return result
        self.assertTrue(gt.board_sync(MULTI, 1, run)["ok"])
        self.assertEqual([c[0] for c in fake.writes()], ["POST"])

    def test_board_sync_resumes_after_partial_move(self):
        fake = self.fake().add(1, "doing", "area:乙", column=1)

        def run(method, path, body=None):
            if method == "DELETE":
                raise GhError("DELETE 回 500")
            return fake(method, path, body)
        with self.assertRaisesRegex(GhError, "重跑 board-sync"):
            gt.board_sync(MULTI, 1, run)
        self.assertEqual((fake.numbers(1), fake.numbers(12)), ([1], [1]))
        fake.calls.clear()
        self.assertTrue(gt.board_sync(MULTI, 1, fake)["moved"])
        self.assertEqual([c[0] for c in fake.writes()], ["DELETE"])
        self.assertEqual((fake.numbers(1), fake.numbers(12)), ([], [1]))

    def test_board_sync_removal_not_effective(self):
        fake = self.fake().add(1, "doing", "area:乙", column=1)

        def run(method, path, body=None):
            return (None, None) if method == "DELETE" else fake(method, path, body)
        with self.assertRaisesRegex(GhError, "看板 7"):
            gt.board_sync(MULTI, 1, run)

    def test_board_sync_leaves_unconfigured_boards(self):
        fake = self.fake().add(1, "doing", "area:乙", column=12)
        fake.other_projects[1] = [{"id": 1, "is_closed": False}]
        self.assertFalse(gt.board_sync(MULTI, 1, fake)["moved"])
        self.assertEqual(fake.writes(), [])

    def test_area_changed_during_sync(self):
        fake = self.fake().add(1, "doing", "area:乙")

        def run(method, path, body=None):
            result = fake(method, path, body)
            if method == "POST":
                fake.issues[1]["labels"] = [{"name": "doing"}, {"name": "area:甲"}]
            return result
        with self.assertRaisesRegex(GhError, "重跑"):
            gt.board_sync(MULTI, 1, run)

    def test_concurrent_syncs_never_both_succeed_with_card_lost(self):
        fake = self.fake().add(1, "doing", "area:乙", column=2)
        fake.columns[12].append(101)  # 上次換領域中斷：兩個看板都有卡
        other = []

        def run(method, path, body=None):
            if method == "DELETE" and not other:  # A 要移除 7 之前，B 改了領域並完整跑完
                other.append(1)
                fake.issues[1]["labels"] = [{"name": "doing"}, {"name": "area:甲"}]
                self.assertTrue(gt.board_sync(MULTI, 1, fake)["ok"])
            return fake(method, path, body)
        with self.assertRaisesRegex(GhError, "重跑 board-sync"):
            gt.board_sync(MULTI, 1, run)

    def test_area_changed_before_removal_only_run(self):
        fake = self.fake().add(1, "doing", "area:乙", column=2)
        fake.columns[12].append(101)
        reads = []

        def run(method, path, body=None):
            result = fake(method, path, body)
            if path == "issues/1" and not reads:
                reads.append(1)
                fake.issues[1] = {**fake.issues[1], "labels": [{"name": "doing"}, {"name": "area:甲"}]}
            return result
        with self.assertRaisesRegex(GhError, "領域.*重跑"):
            gt.board_sync(MULTI, 1, run)
        self.assertEqual(fake.writes(), [])

    def ranked(self):
        fake = self.fake()
        for n, area, column in ((1, "甲", 1), (2, "乙", 11), (3, "乙", 11), (4, "乙", 1)):
            fake.add(n, "segment", "stage:todo", f"area:{area}", column=column)
        return fake

    def move(self, fake, issue_id, after_id):
        return gt.rank_move(load_planning(MULTI), MULTI, issue_id, after_id, fake)

    def test_rank_move_multi_board(self):
        fake = self.ranked()
        self.assertEqual(self.move(fake, 3, None), {"ok": True, "added": False})
        self.assertEqual((fake.numbers(11), fake.numbers(1)), ([3, 2], [1, 4]))
        self.assertTrue(all(c[1].startswith("projects/8/") and c[2]["column_id"] == 11 for c in fake.writes()))

    def test_rank_move_adds_to_area_board(self):
        fake = self.ranked().add(5, "segment", "stage:todo", "area:乙")
        self.assertTrue(self.move(fake, 5, 2)["added"])
        self.assertEqual(fake.numbers(11), [2, 5, 3])

    def test_rank_move_rejections(self):
        for issue_id, after_id, text in ((2, 1, "另一個看板"), (4, None, "board-sync"), (2, 4, "另一個看板"),
                                         (1, 4, "#4 .*board-sync")):
            fake = self.ranked()
            with self.assertRaisesRegex(ValueError, text):
                self.move(fake, issue_id, after_id)
            self.assertEqual(fake.writes(), [])


class Hardening(unittest.TestCase):
    """跨家族審查找到的 fail-open 與 token 外洩路徑。"""

    def test_token_with_inner_space_is_rejected_without_echo(self):
        with mock.patch.dict(os.environ, {"GITEA_TOKEN": "abc\ndef"}):
            with self.assertRaises(ValueError) as cm:
                gt.connect(CFG)
        self.assertNotIn("abc", str(cm.exception))

    def test_redirect_is_not_followed(self):
        import http.server
        import threading
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            cfg = cfg_with(gitea={"url": f"http://127.0.0.1:{server.server_port}"})
            with mock.patch.dict(os.environ, {"GITEA_TOKEN": "t0ken", "NO_PROXY": "127.0.0.1"}):
                with self.assertRaisesRegex(GhError, "302"):
                    gt.connect(cfg)("GET", "issues")
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(len(seen), 1)

    def test_missing_keys_are_not_defaulted(self):
        for key in ("labels", "body"):
            fake = Fake().add(1)
            del fake.issues[1][key]
            with self.assertRaises(GhError, msg=key):
                gt.fetch_issues(CFG, fake)

    def test_wrong_types(self):
        for key, value in (("labels", {}), ("labels", ""), ("body", ["x"]), ("title", None),
                           ("number", "1"), ("html_url", None), ("state", "x")):
            fake = Fake().add(1)
            fake.issues[1][key] = value
            with self.assertRaises(GhError, msg=f"{key}={value!r}"):
                gt.fetch_issues(CFG, fake, blockers=False)

    def test_transport_error_text_is_not_echoed(self):
        with mock.patch.dict(os.environ, {"GITEA_TOKEN": "t0ken"}):
            opener = mock.Mock()
            opener.open.side_effect = ValueError("Invalid header value b'token t0ken'")
            with mock.patch("urllib.request.build_opener", return_value=opener):
                with self.assertRaises(GhError) as cm:
                    gt.connect(CFG)("GET", "issues")
        self.assertNotIn("t0ken", str(cm.exception))

    def test_truncated_response_is_gh_error(self):
        import http.client
        response = mock.MagicMock()
        response.__enter__.return_value.read.side_effect = http.client.IncompleteRead(b"x", 9)
        with mock.patch.dict(os.environ, {"GITEA_TOKEN": "t0ken"}), \
                mock.patch("urllib.request.build_opener", return_value=mock.Mock(open=mock.Mock(return_value=response))):
            with self.assertRaisesRegex(GhError, "IncompleteRead"):
                gt.connect(CFG)("GET", "issues")

    def test_missing_options_is_reported_before_reading(self):
        fake = Fake().add(1, "stage:todo")
        with self.assertRaises(ConfigMissing):
            gt.board_sync(cfg_with(project={"number": 7}), 1, fake)
        self.assertEqual(fake.calls, [])

    def test_missing_configured_column(self):
        def run(method, path, body=None):
            return ([{"id": 1, "title": "待辦"}], 1)
        with self.assertRaisesRegex(ValueError, "進行中"):
            gt.fetch_board(CFG, run)

    def test_readback_failure_after_write_is_not_a_config_error(self):
        for fail in ("issues/1", "projects/7/columns/1/issues"):
            fake = Fake().add(1, "stage:todo")
            real = fake.__call__

            def run(method, path, body=None):
                if method == "GET" and path.split("?")[0] == fail and fake.writes():
                    raise gt.NotFound("404")
                return real(method, path, body)

            with self.assertRaisesRegex(GhError, "已送出", msg=fail):
                gt.board_sync(CFG, 1, run)

    def test_bad_shapes_are_gh_errors(self):
        fake = Fake().add(1).add(2)
        fake.deps[1] = [2]
        fake.issues[2]["state"] = None
        with self.assertRaises(GhError):
            gt._blocked_by(fake, 1)
        for rows in ([{}], [None]):
            with self.assertRaises(GhError):
                gt._paged(lambda *a, **k: (rows, 1), "issues")
        with self.assertRaises(GhError):
            gt.fetch_board(CFG, lambda *a, **k: ([{"id": 1}], 1))

    def test_duplicate_column_title(self):
        def run(method, path, body=None):
            return ([{"id": 1, "title": "待辦"}, {"id": 2, "title": "待辦"}], 2)
        with self.assertRaisesRegex(ValueError, "待辦"):
            gt.fetch_board(CFG, run)

    def test_stage_changed_during_sync(self):
        fake = Fake().add(1, "stage:todo")
        real = fake.__call__

        def run(method, path, body=None):
            result = real(method, path, body)
            if method == "POST":
                fake.issues[1]["labels"] = [{"name": "doing"}]
            return result

        with self.assertRaisesRegex(GhError, "重跑"):
            gt.board_sync(CFG, 1, run)

    def test_torn_readback_is_not_success(self):
        fake = Fake().add(1, "segment", "stage:todo", column=1).add(2, "segment", "stage:todo", column=1)
        real, reads = fake.__call__, []

        def run(method, path, body=None):
            data, total = real(method, path, body)
            if method == "GET" and path.startswith("projects/7/columns/1/issues") and fake.writes():
                reads.append(path)
                if len(reads) > 1:
                    data = list(reversed(data))
            return data, total

        fake.page_size = 50
        with self.assertRaises(GhError):
            gt.rank_move(load_planning(CFG), CFG, 2, None, run)


class Cli(unittest.TestCase):
    def run_cli(self, *argv, fake=None, cfg=CFG, main=tb.main):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("config.load_config", return_value=cfg), \
                mock.patch.object(tb, "load_config", return_value=cfg), \
                mock.patch.object(gt, "connect", return_value=fake), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["ticket_backend.py", *argv] if main is tb.main else list(argv))
        return code, out.getvalue(), err.getvalue()

    def seeded(self):
        return Fake().add(1, "segment", "stage:todo", "area:甲", column=1) \
            .add(2, "parent:#1", "doing", column=2)

    def test_kind_and_area(self):
        self.assertEqual(json.loads(self.run_cli("kind", "segment")[1]), {"labels_add": ["segment"]})
        code, out, _ = self.run_cli("area", "乙", "--id", "1", fake=self.seeded())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["labels_remove"], ["area:甲"])

    def test_area_field_mode_rejected(self):
        cfg = cfg_with(planning={"areas": ["甲"], "area": {"mode": "field", "field": "領域"}})
        code, _, err = self.run_cli("area", "甲", cfg=cfg)
        self.assertEqual(code, 2)
        self.assertIn("label", err)

    def test_next(self):
        code, out, _ = self.run_cli("next", fake=self.seeded())
        self.assertEqual(code, 0)
        segment = json.loads(out)["segments"][0]
        self.assertEqual((segment["id"], segment["rank"]), (1, 1))
        self.assertEqual(segment["children"], [{"id": 2, "title": "票2", "stage": "in-progress"}])

    def test_planning_read(self):
        code, out, _ = self.run_cli("planning-read", "--id", "1", fake=self.seeded())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"id": 1, "kind": ["segment"], "area": "甲", "rank": 1, "blockedBy": []})

    def test_next_incomplete(self):
        code, out, _ = self.run_cli("next", fake=Fake(deps_disabled=True).add(1, "segment"))
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)["segments"], [])
        self.assertFalse(json.loads(out)["complete"])

    def test_board_sync(self):
        # 不需核准檔：只把卡片移到票現在階段的欄位
        code, out, _ = self.run_cli("board-sync", "1", fake=Fake().add(1, "doing"))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["column"], "進行中")
        code, out, _ = self.run_cli("board-sync", "1", cfg=cfg_with(project=None), fake=Fake())
        self.assertEqual((code, out.strip()), (0, "null"))

    def test_board_sync_is_gitea_only(self):
        code, _, err = self.run_cli("board-sync", "1", cfg=cfg_with(tool="github"))
        self.assertEqual(code, 2)
        self.assertIn("project-option", err)

    def test_project_option_points_to_board_sync(self):
        code, _, err = self.run_cli("project-option", "todo")
        self.assertEqual(code, 2)
        self.assertIn("board-sync", err)

    def authorized(self, *args, fake):
        code, out, _ = self.run_cli(*args, fake=fake)
        self.assertEqual((code, fake.writes()), (7, []))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "approval.json"
            path.write_text(json.dumps(json.loads(out)["approval"]), encoding="utf-8")
            return self.run_cli(*args, "--approval", str(path), fake=fake)

    def test_rank_move(self):
        fake = Fake().add(1, "segment", "stage:todo", column=1).add(2, "segment", "stage:todo", column=1)
        code, out, _ = self.authorized("rank-move", "2", fake=fake)
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))
        self.assertEqual(fake.numbers(1), [2, 1])

    def reconcile_cli(self, fake, cfg=CFG):
        return self.run_cli("--repo", REPO, "--board-only", fake=fake, cfg=cfg, main=reconcile.main)

    def test_next_multi_board(self):
        fake = Fake(boards=TWO_BOARDS).add(1, "segment", "stage:todo", "area:甲", column=1) \
            .add(2, "segment", "doing", "area:乙", column=12)
        code, out, _ = self.run_cli("next", fake=fake, cfg=MULTI)
        self.assertEqual((code, [s["id"] for s in json.loads(out)["segments"]]), (0, [2, 1]))

    def test_area_without_board_fails_before_any_call(self):
        for areas in (["甲", "乙", "丙"], ["甲", 123]):
            cfg = {"ticket": {**MULTI["ticket"], "planning": {**CFG["ticket"]["planning"], "areas": areas}}}
            for args, main in ((("area", "甲", "--id", "1"), tb.main), (("next",), tb.main), (("planning-read",), tb.main),
                               (("board-sync", "1"), tb.main), (("--repo", REPO, "--board-only"), reconcile.main)):
                fake = Fake(boards=TWO_BOARDS).add(1, "area:甲", column=1)
                code, _, err = self.run_cli(*args, cfg=cfg, main=main, fake=fake)
                self.assertEqual((code, fake.calls), (2, []), (areas, args))
                self.assertIn("areas", err)

    def test_next_rejects_segment_without_board(self):
        for labels in ((), ("area:甲", "area:乙"), ("area:丙",)):
            fake = Fake(boards=TWO_BOARDS).add(1, "segment", "stage:todo", *labels, column=1)
            code, out, _ = self.run_cli("next", fake=fake, cfg=MULTI)
            self.assertEqual((code, json.loads(out)["segments"]), (3, []), labels)
            self.assertIn("#1", json.loads(out)["notes"][0])

    def test_next_ignores_area_of_closed_and_non_segment(self):
        fake = Fake(boards=TWO_BOARDS).add(1, "segment", "stage:todo", "area:甲", column=1) \
            .add(2, "segment", state="closed").add(3, "stage:todo")
        code, out, _ = self.run_cli("next", fake=fake, cfg=MULTI)
        self.assertEqual((code, [s["id"] for s in json.loads(out)["segments"]]), (0, [1]))

    def test_github_rejects_boards(self):
        cfg = {"ticket": {**MULTI["ticket"], "tool": "github"}}
        for args, main in ((("next",), tb.main), (("project-option", "todo"), tb.main),
                           (("rank-move", "1"), tb.main), (("--repo", REPO, "--board-only"), reconcile.main)):
            code, _, err = self.run_cli(*args, cfg=cfg, main=main)
            self.assertEqual(code, 2, args)
            self.assertIn("ticket.project.boards", err, args)

    def test_reconcile_clean(self):
        code, out, _ = self.reconcile_cli(self.seeded())
        self.assertEqual(code, 0, out)
        self.assertIn("差異 0", out)

    def test_reconcile_multi_board(self):
        fake = Fake(boards=TWO_BOARDS).add(1, "stage:todo", "area:甲", column=1).add(2, "doing", "area:乙", column=12)
        fake.other_projects[1] = [{"id": 1, "is_closed": True}]
        code, out, _ = self.reconcile_cli(fake, MULTI)
        self.assertEqual(code, 0, out)
        code, out, _ = self.reconcile_cli(fake.add(3, "doing", "area:乙", column=2), MULTI)
        self.assertEqual(code, 1, out)
        self.assertIn("[board_area] #3", out)

    def test_reconcile_wrong_column(self):
        fake = Fake().add(1, "doing", column=1)
        code, out, _ = self.reconcile_cli(fake)
        self.assertEqual(code, 1, out)
        self.assertIn("進行中", out)


if __name__ == "__main__":
    unittest.main()
