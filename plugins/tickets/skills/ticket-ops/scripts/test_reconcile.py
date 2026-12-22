#!/usr/bin/env python3
"""reconcile 的測試。直接執行：python3 test_reconcile.py"""
import json
import os
import site
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reconcile as rc  # noqa: E402

FEATURE = """# 清單

## 模組 A #1

- [x] 甲 #3
- [ ] 🚧 乙 #4

## 模組 B #2

- [ ] 📋 丙 #5
- [ ] 💡 丁 #6

## 不做

- [-] 戊 #7
"""
TODO = "# 待辦\n\n- 修 X #8\n"


def issue(n, state="OPEN", stage=None, reason=None, labels=(), title=None):
    names = list(labels) + ([f"stage:{stage}"] if stage else [])
    return {"number": n, "state": state, "stateReason": reason, "title": title or f"票 {n}",
            "labels": [{"name": x} for x in names]}


def base_issues():
    return [issue(1, stage="in-progress"), issue(2, stage="todo"),
            issue(3, "CLOSED", reason="COMPLETED"), issue(4, stage="in-progress"),
            issue(5, stage="todo"), issue(6, stage="backlog"),
            issue(7, "CLOSED", reason="NOT_PLANNED"), issue(8, stage="todo", labels=["todo"])]


PARENTS = {3: 1, 4: 1, 5: 2, 6: 2}


def run(issues, feature=FEATURE, todo=TODO, parents=PARENTS, board=None, options=None):
    fc = rc.load_checklist()
    return rc.reconcile(fc.tickets(feature), fc.todo_items(todo), issues, board=board,
                        parents=parents, options=options)


def kinds(r):
    return sorted(d["kind"] for d in r["diffs"])


class Reconcile(unittest.TestCase):
    def test_all_match_zero_diff(self):
        r = run(base_issues())
        self.assertEqual(r["diffs"], [])
        self.assertEqual(r["diff_total"], 0)
        self.assertEqual(r["counts"]["feature"]["done"], [1, 1])
        self.assertEqual(r["counts"]["parent"]["open"], [2, 2])
        self.assertEqual(r["counts"]["todo"]["open"], [1, 1])

    def test_stage_mismatch(self):
        iss = base_issues()
        iss[3] = issue(4, stage="todo")
        self.assertEqual(kinds(run(iss)), ["stage"])

    def test_doing_matches_in_review(self):
        iss = base_issues()
        iss[3] = issue(4, stage="in-review")
        self.assertEqual(run(iss)["diffs"], [])

    def test_missing_ticket(self):
        r = run(base_issues(), feature=FEATURE.replace("- [ ] 💡 丁 #6", "- [ ] 💡 丁"))
        self.assertEqual(kinds(r), ["missing_ticket", "orphan"])  # #6 開著有 stage 卻沒人引用

    def test_ref_to_missing_issue(self):
        r = run(base_issues(), feature=FEATURE + "\n## 模組 C #2\n\n- [ ] 📋 己 #99\n", parents=None)
        self.assertIn("missing_issue", kinds(r))

    def test_orphan_and_exclusions(self):
        iss = base_issues() + [
            issue(20, stage="todo"),                                   # 孤兒
            issue(21, stage="todo", title="[測試] e2e"),               # 測試票
            issue(22, "CLOSED", reason="COMPLETED", labels=["todo"]),  # 已關 todo 票
            issue(23, labels=["triage"]),                              # triage 中
            issue(24, "CLOSED", reason="NOT_PLANNED"),                 # 清單已刪、已關
        ]
        r = run(iss)
        self.assertEqual(kinds(r), ["orphan"])
        self.assertEqual(r["excluded"], {"test": 1, "todo_closed": 1, "triage": 1, "closed_unreferenced": 1})

    def test_exclude_label(self):
        iss = base_issues() + [issue(30, stage="todo", labels=["test"])]
        self.assertEqual(run(iss)["diffs"], [])

    def test_parent_mismatch(self):
        r = run(base_issues(), parents={**PARENTS, 5: 1})
        self.assertEqual(kinds(r), ["parent"])

    def test_parent_state_follows_children(self):
        iss = base_issues()
        iss[0] = issue(1, "CLOSED", reason="COMPLETED")  # 模組 A 還有 🚧 乙，父票不該關
        self.assertEqual(kinds(run(iss)), ["stage"])

    def test_unclassified(self):
        r = run(base_issues() + [issue(9, stage="todo")], parents=None,
                feature=FEATURE + "\n## 模組 C #2\n\n- [ ] 沒標記 #9\n")
        self.assertIn("unclassified", kinds(r))

    def test_board_mismatch(self):
        opts = {"backlog": "Backlog", "todo": "Todo", "in-progress": "In Progress", "in-review": "In Review",
                "done": "Done", "canceled": "Canceled"}
        board = {1: "In Progress", 2: "Todo", 3: "Done", 4: "In Progress", 5: "Todo", 6: "Backlog",
                 7: "Done", 8: "Todo"}
        r = run(base_issues(), board=board, options=opts)
        self.assertEqual([d["ref"] for d in r["diffs"]], ["#7"])
        self.assertEqual(kinds(r), ["board"])

    def test_unreferenced_closed_todo_not_counted(self):
        r = run(base_issues() + [issue(22, "CLOSED", reason="COMPLETED", labels=["todo"])])
        self.assertEqual(r["counts"]["todo"]["closed"], [0, 0])
        self.assertEqual(r["excluded"]["todo_closed"], 1)

    def test_multiple_stage_labels_is_diff(self):
        iss = base_issues()
        iss[4] = issue(5, stage="todo", labels=["stage:backlog"])
        self.assertEqual(kinds(run(iss)), ["stage"])


class BoardFromItems(unittest.TestCase):
    def test_filters_other_repo_pr_and_draft(self):
        data = {"items": [
            {"status": "Todo", "content": {"type": "Issue", "number": 5, "repository": "o/r"}},
            {"status": "Done", "content": {"type": "Issue", "number": 5, "repository": "o/other"}},
            {"status": "Done", "content": {"type": "PullRequest", "number": 6, "repository": "o/r"}},
            {"status": "Todo", "content": {"type": "DraftIssue", "title": "草稿"}},
        ]}
        self.assertEqual(rc.board_from_items(data, "o/r", "Status"), {5: "Todo"})


    def test_other_repo_issues_counted_for_warning(self):
        # 起因：xiaoxiao 的票誤掛在 plugharbor 看板，對帳只收本 repo、差異 0 看不出來
        data = {"items": [
            {"status": "Todo", "content": {"type": "Issue", "number": 5, "repository": "o/r"}},
            {"status": "Done", "content": {"type": "Issue", "number": 5, "repository": "o/other"}},
            {"status": "Done", "content": {"type": "Issue", "number": 7, "repository": "o/other"}},
            {"status": "Done", "content": {"type": "PullRequest", "number": 6, "repository": "o/x"}},
            {"status": "Todo", "content": {"type": "DraftIssue", "title": "草稿"}},
        ]}
        self.assertEqual(rc.other_repo_issues(data, "o/r"), {"o/other": 2})
        self.assertEqual(rc.other_repo_issues({"items": []}, "o/r"), {})

class ParentsFromIssues(unittest.TestCase):
    def test_reads_native_parent_field(self):
        iss = [dict(issue(3), parent={"number": 1}), dict(issue(1), parent=None), issue(9)]
        self.assertEqual(rc.parents_from_issues(iss), {3: 1, 1: None, 9: None})

    def test_none_when_field_absent_everywhere(self):
        self.assertIsNone(rc.parents_from_issues([issue(1), issue(2)]))

    def test_cli_uses_issue_parent_without_parents_json(self):
        iss = [dict(i, parent={"number": PARENTS[i["number"]]} if i["number"] in PARENTS else None)
               for i in base_issues()]
        iss[4]["parent"] = {"number": 1}  # 丙 #5 應在 #2 下
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "issues.json"
            f.write_text(json.dumps(iss), encoding="utf-8")
            (Path(d) / "feature.md").write_text(FEATURE, encoding="utf-8")
            r = subprocess.run([sys.executable, str(Path(rc.__file__).resolve()), "--repo", "o/r",
                                "--feature", str(Path(d) / "feature.md"), "--todo", str(Path(d) / "none.md"),
                                "--issues-json", str(f)], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("[parent] #5", r.stdout)


class Cli(unittest.TestCase):
    def cli(self, d, issues, *extra):
        f = Path(d) / "issues.json"
        f.write_text(json.dumps(issues), encoding="utf-8")
        (Path(d) / "feature.md").write_text(FEATURE, encoding="utf-8")
        (Path(d) / "todo.md").write_text(TODO, encoding="utf-8")
        p = Path(d) / "parents.json"
        p.write_text(json.dumps(PARENTS), encoding="utf-8")
        return subprocess.run([sys.executable, str(Path(rc.__file__).resolve()), "--repo", "o/r",
                               "--feature", str(Path(d) / "feature.md"), "--todo", str(Path(d) / "todo.md"),
                               "--issues-json", str(f), "--parents-json", str(p), *extra],
                              cwd=d, capture_output=True, text=True)

    def test_zero_diff_exit_0(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.cli(d, base_issues())
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip().splitlines()[-1], "差異 0")

    def test_diff_exit_1(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.cli(d, base_issues() + [issue(20, stage="todo")])
            self.assertEqual(r.returncode, 1)
            self.assertEqual(r.stdout.strip().splitlines()[-1], "差異 1")

    def test_incomplete_issue_list_exit_3(self):
        for rows in ([], [*base_issues(), base_issues()[0]]):
            with self.subTest(size=len(rows)), tempfile.TemporaryDirectory() as d:
                self.assertEqual(self.cli(d, rows).returncode, 3)

    def test_truncated_exit_3(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.cli(d, base_issues() + [issue(100 + i, title="[測試] x") for i in range(992)])
            self.assertEqual(r.returncode, 3)
            self.assertIn("query 完整性：可能截斷", r.stdout)

    def test_board_json_uses_config_options(self):
        import yaml
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".plugharbor").mkdir()
            cfg = {"ticket": {"tool": "github", "repo": "o/r", "states": {s: f"stage:{s}" for s in rc.STAGES},
                              "project": {"owner": "o", "number": 1, "options": {s: s.title() for s in rc.STAGES}}}}
            (Path(d) / ".plugharbor" / "lifecycle.yml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
            b = Path(d) / "board.json"
            b.write_text(json.dumps({str(n): "WRONG" for n in range(1, 9)}), encoding="utf-8")
            r = self.cli(d, base_issues(), "--board-json", str(b))
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("[board]", r.stdout)

    def test_board_without_options_is_noted(self):
        with tempfile.TemporaryDirectory() as d:
            b = Path(d) / "board.json"
            b.write_text(json.dumps({"1": "WRONG"}), encoding="utf-8")
            r = self.cli(d, base_issues(), "--board-json", str(b))
            self.assertIn("未比對看板", r.stdout)

    def test_log_appends(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "log.jsonl"
            self.cli(d, base_issues(), "--log", str(log))
            self.cli(d, base_issues(), "--log", str(log))
            rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 2)
            self.assertEqual(set(rows[0]), {"date", "repo", "counts", "diff_total"})
            self.assertEqual(rows[0]["diff_total"], 0)


REPO = "example-org/example-repo"
OPTS = {"backlog": "Backlog", "todo": "Todo", "in-progress": "In Progress", "in-review": "In Review",
        "done": "Done", "canceled": "Canceled"}
PLANNING = {"kinds": {"segment": "segment", "chore": "chore", "idea": "idea"}, "areas": ["甲", "乙"],
            "area": {"mode": "label"}, "rank": {"mode": "native"}}


def pissue(n, state="OPEN", stage="todo", labels=(), title=None, parent=None, repo=REPO, body=""):
    reason = "COMPLETED" if state == "CLOSED" else None
    i = issue(n, state, stage if state == "OPEN" else None, reason, labels, title)
    i["body"] = body
    i["url"] = f"https://github.com/{REPO}/issues/{n}"
    i["parent"] = parent and {"number": parent, "url": f"https://github.com/{repo}/issues/{parent}"}
    return i


def board_of(*pairs):
    return {"project_id": "P", "items": [{"item_id": f"I{n}", "number": n, "status": s, "area": None}
                                         for n, s in pairs]}


def board_issues():
    return [pissue(1, labels=["segment"]), pissue(2, parent=1, labels=["area:甲"]),
            pissue(3, "CLOSED", parent=1)]


GOOD_BOARD = board_of((1, "Todo"), (2, "Todo"), (3, "Done"))


class BoardDiffs(unittest.TestCase):
    def diffs(self, issues, board=GOOD_BOARD, options=OPTS):
        import planning
        p = planning.load_planning({"ticket": {"planning": PLANNING}})
        return planning.board_diffs(p, REPO, issues, board, options)

    def one(self, r, kind, ref):
        self.assertEqual([(d["kind"], d["ref"]) for d in r["diffs"]], [(kind, ref)], r["diffs"])
        self.assertEqual(r["diff_total"], 1)

    def test_all_match_zero_diff(self):
        r = self.diffs(board_issues())
        self.assertEqual((r["diffs"], r["diff_total"]), ([], 0))
        self.assertEqual(r["excluded"], {"test": 0, "triage": 0})

    def test_board_status(self):
        self.one(self.diffs(board_issues(), board_of((1, "Todo"), (2, "Done"), (3, "Done"))), "board", "#2")

    def test_board_multiple_stage_labels(self):
        iss = board_issues()
        iss[1] = pissue(2, parent=1, labels=["stage:backlog"])
        self.one(self.diffs(iss, board_of((1, "Todo"), (2, "Backlog"), (3, "Done"))), "board", "#2")

    def test_option_missing_for_a_needed_stage_raises(self):
        opts = {k: v for k, v in OPTS.items() if k != "done"}
        with self.assertRaisesRegex(ValueError, "options 缺階段 done"):
            self.diffs(board_issues(), board_of((1, "Todo"), (2, "Todo"), (3, None)), opts)

    def test_body_parent_counts_and_is_disclosed(self):
        iss = [pissue(1, "CLOSED", labels=["segment"]), pissue(2, body="parent: #1")]
        r = self.diffs(iss, board_of((1, "Done"), (2, "Todo")))
        self.one(r, "segment_closed", "#1")
        self.assertEqual(r["notes"], ["降級：用了內文記的關係：#2 parent #1"])
        self.assertEqual(r["problems"], [])

    def test_unknown_body_parent_is_a_problem(self):
        r = self.diffs([pissue(2, body="parent: #99")], board_of((2, "Todo")))
        self.assertIn("#99", r["problems"][0])

    def test_segment_closed_with_open_child(self):
        iss = [pissue(1, "CLOSED", labels=["segment"]), pissue(2, parent=1), pissue(3, "CLOSED", parent=1)]
        self.one(self.diffs(iss, board_of((1, "Done"), (2, "Todo"), (3, "Done"))), "segment_closed", "#1")

    def test_other_repo_parent_is_not_a_child(self):
        iss = [pissue(1, "CLOSED", labels=["segment"]), pissue(2, parent=1, repo="example-org/other-repo")]
        self.assertEqual(self.diffs(iss, board_of((1, "Done"), (2, "Todo")))["diffs"], [])

    def test_missing_on_board_only_open_items(self):
        iss = board_issues() + [pissue(4), pissue(5, labels=["chore"]), pissue(6, "CLOSED"),
                                pissue(7, labels=["segment"])]
        self.one(self.diffs(iss), "missing_on_board", "#4")

    def test_two_areas(self):
        iss = board_issues()
        iss[1] = pissue(2, parent=1, labels=["area:甲", "area:乙"])
        self.one(self.diffs(iss), "area", "#2")

    def test_segment_and_chore(self):
        iss = board_issues()
        iss[0] = pissue(1, labels=["segment", "chore"])
        self.one(self.diffs(iss), "kind", "#1")

    def test_excluded_only_counted(self):
        bad = ["area:甲", "area:乙", "segment", "chore"]
        no_stage = pissue(12, stage=None, labels=bad, parent=1)
        iss = [pissue(1, "CLOSED", labels=["segment"]), pissue(10, title="[測試] x", labels=bad, parent=1),
               pissue(11, labels=["triage"], parent=1), no_stage, pissue(13, labels=["test"], parent=1)]
        r = self.diffs(iss, board_of((1, "Done"), (10, "WRONG")))
        self.assertEqual(r["diffs"], [])
        self.assertEqual(r["excluded"], {"test": 2, "triage": 2})

    def test_no_board_skips_board_checks(self):
        iss = board_issues() + [pissue(4, labels=["area:甲", "area:乙"])]
        self.one(self.diffs(iss, None, None), "area", "#4")


class BoardOnlyCli(unittest.TestCase):
    def cli(self, d, issues, board=GOOD_BOARD, planning=PLANNING, tool="github", extra=(),
            project={"owner": "example-org", "number": 1, "options": OPTS}):
        import yaml
        d = Path(d)
        (d / ".plugharbor").mkdir(exist_ok=True)
        ticket = {"tool": tool, "repo": REPO, "states": {s: f"stage:{s}" for s in rc.STAGES}}
        if project:
            ticket["project"] = project
        if planning:
            ticket["planning"] = planning
        (d / ".plugharbor" / "lifecycle.yml").write_text(
            yaml.safe_dump({"ticket": ticket}, allow_unicode=True), encoding="utf-8")
        args = ["--feature", str(d / "no-such.md")]
        for name, data in (("issues", issues), ("board", board)):
            if data is not None:
                (d / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
                args += [f"--{name}-json", str(d / f"{name}.json")]
        # PATH 清空：萬一沒用到 json 檔也打不到真的 gh
        env = {**os.environ, "PATH": str(d), "PYTHONUSERBASE": site.getuserbase()}
        return subprocess.run([sys.executable, str(Path(rc.__file__).resolve()), "--repo", REPO, "--board-only",
                               *args, *extra], cwd=d, env=env, capture_output=True, text=True, encoding="utf-8")

    def code(self, want, *args, **kw):
        with tempfile.TemporaryDirectory() as d:
            r = self.cli(d, *args, **kw)
            self.assertEqual(r.returncode, want, r.stdout + r.stderr)
            return r

    def test_zero_diff_exit_0(self):
        r = self.code(0, board_issues())
        self.assertEqual(r.stdout.strip().splitlines()[-1], "差異 0")
        self.assertIn("不計入：test 0、triage 0", r.stdout)

    def test_diff_exit_1(self):
        r = self.code(1, board_issues() + [pissue(4)])
        self.assertIn("[missing_on_board] #4", r.stdout)

    def test_zero_issues_exit_3(self):
        self.code(3, [])

    def test_truncated_exit_3(self):
        self.code(3, [pissue(n) for n in range(1, 1001)])

    def test_gh_failure_exit_3(self):
        self.code(3, None, None)  # 未指定離線快照且缺 gh

    def test_missing_half_of_snapshot_never_uses_gh(self):
        self.assertIn("離線", self.code(3, None).stdout)
        self.assertIn("離線", self.code(3, board_issues(), None).stdout)

    def test_bad_board_json_shape_exit_3(self):
        self.code(3, board_issues(), {"items": [{"number": 1, "area": None}]})

    def test_body_parent_note_and_diff(self):
        iss = [pissue(1, "CLOSED", labels=["segment"]), pissue(2, body="parent: #1")]
        r = self.code(1, iss, board_of((1, "Done"), (2, "Todo")))
        self.assertIn("降級：用了內文記的關係：#2 parent #1", r.stdout)

    def test_unknown_body_parent_exit_3(self):
        self.assertIn("#99", self.code(3, [pissue(2, body="parent: #99")], board_of((2, "Todo"))).stdout)

    def test_board_json_at_limit_exit_3(self):
        board = board_of((1, "Todo"))
        board["items"] += [{"item_id": f"D{n}", "number": None, "status": None, "area": None} for n in range(999)]
        self.code(3, [pissue(1)], board)

    def test_project_without_usable_options_exit_2(self):
        for options in (None, {}, "Todo", {k: v for k, v in OPTS.items() if k != "todo"}):
            with self.subTest(options=options):
                project = {"owner": "example-org", "number": 1, "options": options}
                self.assertIn("options", self.code(2, board_issues(), project=project).stderr)

    def test_without_project_is_disclosed_downgrade(self):
        r = self.code(0, board_issues(), None, project=None)
        self.assertIn("降級：沒設 ticket.project", r.stdout)

    def test_no_planning_exit_2(self):
        self.code(2, board_issues(), planning=None)

    def test_other_tool_exit_2(self):
        self.assertIn("linear 尚未實作規劃操作", self.code(2, board_issues(), tool="linear").stderr)

    def test_log(self):
        with tempfile.TemporaryDirectory() as d:
            self.cli(d, board_issues(), extra=("--log", str(Path(d) / "log.jsonl")))
            row = json.loads((Path(d) / "log.jsonl").read_text(encoding="utf-8"))
            self.assertEqual((row["mode"], row["diff_total"]), ("board-only", 0))


if __name__ == "__main__":
    unittest.main()
