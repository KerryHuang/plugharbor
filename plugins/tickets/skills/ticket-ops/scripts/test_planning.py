#!/usr/bin/env python3
"""planning 的測試。直接執行：python3 test_planning.py"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import planning as pl  # noqa: E402
from config import ConfigMissing  # noqa: E402  planning 匯入時已把 plugin 的 scripts 放進 sys.path

needs_yaml = unittest.skipUnless(importlib.util.find_spec("yaml"), "未安裝 PyYAML")

PLANNING = {"kinds": {"segment": "segment", "idea": "idea", "chore": "chore"},
            "areas": ["核心平台", "會計"], "area": {"mode": "field", "field": "領域"},
            "rank": {"mode": "native"}}
CFG = {"ticket": {"tool": "github", "repo": "example-org/example-repo",
                  "project": {"owner": "example-org", "number": 3}, "planning": PLANNING}}


def with_planning(**override):
    return {"ticket": {**CFG["ticket"], "planning": {**PLANNING, **override}}}


class LoadPlanning(unittest.TestCase):
    def test_reads_all_fields(self):
        p = pl.load_planning(CFG)
        self.assertEqual(p.kinds, {"item": "item", "segment": "segment", "idea": "idea", "chore": "chore"})
        self.assertEqual(p.areas, ("核心平台", "會計"))
        self.assertEqual((p.area_mode, p.area_field, p.rank_mode), ("field", "領域", "native"))

    def test_empty_planning_uses_key_names_and_none(self):
        p = pl.load_planning(with_planning(kinds=None, areas=None, area=None, rank=None))
        self.assertEqual(p.kinds["segment"], "segment")
        self.assertEqual((p.areas, p.area_mode, p.area_field, p.rank_mode), ((), None, None, None))

    def test_missing_planning_raises(self):
        with self.assertRaises(ConfigMissing):
            pl.load_planning({"ticket": {"tool": "github"}})


    def assert_rejected(self, cfg, key):
        with self.assertRaises(ValueError) as cm:
            pl.load_planning(cfg)
        self.assertIn(key, str(cm.exception))

    def test_wrong_types_name_the_key(self):
        for planning in ("native", ["segment"]):
            self.assert_rejected({"ticket": {"planning": planning}}, "ticket.planning")
        for key, value in (("kinds", ["segment"]), ("area", "label"), ("rank", "native"),
                           ("areas", "核心平台"), ("areas", [2026]), ("areas", {"會計": 1})):
            self.assert_rejected(with_planning(**{key: value}), f"ticket.planning.{key}")
        self.assert_rejected(with_planning(kinds={"segment": ["段"]}), "ticket.planning.kinds.segment")

    def test_field_mode_without_field_name_is_config_missing(self):
        for area in ({"mode": "field"}, {"mode": "field", "field": ""}, {"mode": "field", "field": None}):
            with self.assertRaises(ConfigMissing) as cm:
                pl.load_planning(with_planning(area=area))
            self.assertEqual(cm.exception.key, "ticket.planning.area.field")

    def test_unknown_kind_key_and_modes_rejected(self):
        self.assert_rejected(with_planning(kinds={"epic": "epic"}), "ticket.planning.kinds")
        self.assert_rejected(with_planning(area={"mode": "tag"}), "ticket.planning.area.mode")
        self.assert_rejected(with_planning(rank={"mode": "manual"}), "ticket.planning.rank.mode")


class Kind(unittest.TestCase):
    def test_kind_labels(self):
        p = pl.load_planning(CFG)
        self.assertEqual(pl.kind_labels(p, ["item"]), [])
        self.assertEqual(pl.kind_labels(p, ["segment"]), ["segment"])
        self.assertEqual(pl.kind_labels(p, ["item", "idea"]), ["item", "idea"])
        with self.assertRaises(ValueError):
            pl.kind_labels(p, ["segment", "chore"])
        with self.assertRaises(ValueError):
            pl.kind_labels(p, ["epic"])

    def test_kind_labels_use_configured_label(self):
        p = pl.load_planning(with_planning(kinds={"segment": "type:段"}))
        self.assertEqual(pl.kind_labels(p, ["segment"]), ["type:段"])
        self.assertEqual(pl.kinds_of(p, {"type:段"}), ["segment"])

    def test_kinds_of(self):
        p = pl.load_planning(CFG)
        self.assertEqual(pl.kinds_of(p, {"stage:todo"}), ["item"])
        self.assertEqual(pl.kinds_of(p, {"idea"}), ["idea"])
        self.assertEqual(pl.kinds_of(p, {"idea", "item"}), ["item", "idea"])


class Area(unittest.TestCase):
    def test_area_plan_field(self):
        self.assertEqual(pl.area_plan(CFG, pl.load_planning(CFG), "會計"),
                         {"mode": "field", "owner": "example-org", "number": 3, "field": "領域", "option": "會計"})

    def test_area_plan_label(self):
        cfg = with_planning(area={"mode": "label"})
        self.assertEqual(pl.area_plan(cfg, pl.load_planning(cfg), "會計"),
                         {"mode": "label", "labels_add": ["area:會計"], "labels_remove": ["area:核心平台"]})

    def test_area_plan_without_project_degrades_to_label(self):
        cfg = {"ticket": {k: v for k, v in CFG["ticket"].items() if k != "project"}}
        r = pl.area_plan(cfg, pl.load_planning(cfg), "會計")
        self.assertEqual(r["mode"], "label")
        self.assertEqual(r["labels_add"], ["area:會計"])
        self.assertEqual(r["labels_remove"], ["area:核心平台"])
        self.assertIn("ticket.project", r["degraded"])

    def test_area_unknown_value_lists_valid(self):
        with self.assertRaisesRegex(ValueError, "核心平台.*會計"):
            pl.area_plan(CFG, pl.load_planning(CFG), "行銷")

    def test_area_path_unsupported_on_github(self):
        cfg = with_planning(area={"mode": "area-path"})
        with self.assertRaisesRegex(ValueError, "area-path"):
            pl.area_plan(cfg, pl.load_planning(cfg), "會計")

    def test_area_missing_settings_raise_config_missing(self):
        for override, key in (({"areas": []}, "ticket.planning.areas"),
                              ({"area": None}, "ticket.planning.area.mode")):
            cfg = with_planning(**override)
            with self.assertRaises(ConfigMissing) as cm:
                pl.area_plan(cfg, pl.load_planning(cfg), "會計")
            self.assertEqual(cm.exception.key, key)

    def test_area_of_field_value_with_label_fallback(self):
        p = pl.load_planning(CFG)
        self.assertEqual(pl.area_of(p, {"area:核心平台"}, "會計"), "會計")
        self.assertEqual(pl.area_of(p, {"area:核心平台"}, None), "核心平台")  # 沒有看板時寫的是 label
        self.assertIsNone(pl.area_of(p, {"idea"}, None))

    def test_area_of_label_mode_ignores_field(self):
        p = pl.load_planning(with_planning(area={"mode": "label"}))
        self.assertEqual(pl.area_of(p, {"area:會計"}, "核心平台"), "會計")
        self.assertIsNone(pl.area_of(p, set(), "核心平台"))


REPO = "example-org/example-repo"
P = pl.load_planning(CFG)


def issue(n, labels=(), state="OPEN", parent=None, blockers=(), repo=REPO, body=""):
    return {"number": n, "title": f"票 {n}", "state": state, "stateReason": None,
            "url": f"https://github.com/{repo}/issues/{n}", "body": body,
            "labels": [{"name": x} for x in labels], "parent": parent,
            "blockedBy": {"totalCount": len(blockers), "nodes": list(blockers)}}


def ref(n, state="OPEN", repo=REPO):
    return {"number": n, "state": state, "url": f"https://github.com/{repo}/issues/{n}"}


def board(*numbers):
    return {"project_id": "P", "items": [{"item_id": f"I{n}", "number": n, "status": None, "area": None}
                                         for n in numbers]}


class NextSegments(unittest.TestCase):
    def test_next_orders_by_board_and_skips_blocked_and_closed(self):
        issues = [issue(1, ["segment"]), issue(2, ["segment"], blockers=[ref(9)]),
                  issue(3, ["segment"], blockers=[ref(8, "CLOSED")]), issue(4, ["segment"], state="CLOSED"),
                  issue(5, ["segment"]), issue(6, ["stage:todo"], parent=ref(3))]
        r = pl.next_segments(P, REPO, issues, board(3, 2, 4, 1), n=3)
        self.assertEqual([s["id"] for s in r["segments"]], [3, 1, 5])
        self.assertEqual([s["rank"] for s in r["segments"]], [1, 4, None])
        self.assertEqual(r["segments"][0]["children"], [{"id": 6, "title": "票 6", "stage": "todo"}])
        self.assertEqual(r["segments"][0]["blockers"], [{"id": 8, "open": False}])
        self.assertTrue(r["complete"])
        self.assertTrue(any("#5" in x for x in r["notes"]), r["notes"])

    def test_n_limits_segments(self):
        issues = [issue(1, ["segment"]), issue(2, ["segment"])]
        self.assertEqual([s["id"] for s in pl.next_segments(P, REPO, issues, board(2, 1), n=1)["segments"]], [2])

    def test_foreign_parent_is_not_a_child(self):
        issues = [issue(1, ["segment"]), issue(2, parent=ref(1, repo="example-org/other"))]
        self.assertEqual(pl.next_segments(P, REPO, issues, board(1))["segments"][0]["children"], [])

    def test_repo_name_compare_ignores_case(self):
        issues = [issue(1, ["segment"]), issue(2, parent=ref(1, repo="Example-Org/Example-Repo"))]
        r = pl.next_segments(P, REPO, issues, board(1))
        self.assertEqual([c["id"] for c in r["segments"][0]["children"]], [2])

    def test_foreign_blocker_id_has_repo(self):
        other = "example-org/other"
        blocked = [issue(1, ["segment"], blockers=[ref(1, repo=other)])]
        self.assertEqual(pl.next_segments(P, REPO, blocked, board(1))["segments"], [])
        done = [issue(1, ["segment"], blockers=[ref(1, "CLOSED", repo=other)])]
        self.assertEqual(pl.next_segments(P, REPO, done, board(1))["segments"][0]["blockers"],
                         [{"id": "example-org/other#1", "open": False}])

    def test_incomplete_cases(self):
        cut = issue(1, ["segment"], blockers=[ref(2, "CLOSED")])
        cut["blockedBy"]["totalCount"] = 2
        nostate = issue(1, ["segment"], blockers=[{"number": 2, "url": ref(2)["url"]}])
        missing = issue(1, ["segment"])
        del missing["blockedBy"]
        for issues, b in [([], board()), ([issue(1)], board(1)), ([issue(1, ["segment"])], board()),
                          ([cut], board(1)), ([nostate], board(1)), ([missing], board(1)),
                          ([issue(i, ["segment"]) for i in range(1000)], board(1))]:
            r = pl.next_segments(P, REPO, issues, b)
            self.assertFalse(r["complete"])
            self.assertTrue(r["notes"])

    def test_unknown_blockers_not_listed_as_unblocked(self):
        cut = issue(1, ["segment"], blockers=[ref(2, "CLOSED")])
        cut["blockedBy"]["totalCount"] = 2
        self.assertEqual(pl.next_segments(P, REPO, [cut], board(1))["segments"], [])

    def test_bad_blocker_connection_is_incomplete(self):
        closed = ref(2, "CLOSED")
        for name, data in {
                "total 小於 nodes": {"totalCount": 0, "nodes": [closed]},
                "total 負數": {"totalCount": -1, "nodes": []},
                "達上限": {"totalCount": 1000, "nodes": [closed] * 1000},
                "total 不是整數": {"totalCount": "0", "nodes": []},
                "不是物件": [closed], "nodes 不是 list": {"totalCount": 0, "nodes": {}},
                "node 不是物件": {"totalCount": 1, "nodes": [None]},
                "node 缺 number": {"totalCount": 1, "nodes": [{"state": "CLOSED", "url": closed["url"]}]},
                "url 不是字串": {"totalCount": 1, "nodes": [{**closed, "url": 5}]},
                "url 是陣列": {"totalCount": 1, "nodes": [{**closed, "url": [closed["url"]]}]}}.items():
            with self.subTest(name):
                r = pl.next_segments(P, REPO, [{**issue(1, ["segment"]), "blockedBy": data}], board(1))
                self.assertEqual((r["segments"], r["complete"]), ([], False))

    def test_all_segments_closed_is_complete_and_empty(self):
        r = pl.next_segments(P, REPO, [issue(1, ["segment"], state="CLOSED")], board())
        self.assertEqual((r["segments"], r["complete"]), ([], True))

    def test_without_board_orders_by_number_and_says_degraded(self):
        r = pl.next_segments(P, REPO, [issue(5, ["segment"]), issue(2, ["segment"])], None)
        self.assertEqual([(s["id"], s["rank"]) for s in r["segments"]], [(2, None), (5, None)])
        self.assertEqual(r["notes"], ["降級：沒設 ticket.project，順序是票號不是排序"])
        self.assertTrue(r["complete"])


class BodyRelations(unittest.TestCase):
    """github.md 的退路寫法：內文 `parent: #p`、`blocked-by: #n`。"""

    def test_body_blocker_blocks_and_is_disclosed(self):
        issues = [issue(1, ["segment", "blocked"], body="說明\r\nblocked-by: #9\r\n"), issue(9)]
        r = pl.next_segments(P, REPO, issues, board(1))
        self.assertEqual((r["segments"], r["complete"]), ([], True))
        self.assertEqual(r["notes"], ["降級：用了內文記的關係：#1 blocked-by #9"])

    def test_closed_body_blocker_does_not_block(self):
        issues = [issue(1, ["segment"], body="blocked-by: #9"), issue(9, state="CLOSED")]
        r = pl.next_segments(P, REPO, issues, board(1))
        self.assertEqual(r["segments"][0]["blockers"], [{"id": 9, "open": False}])
        self.assertIn("#1 blocked-by #9", r["notes"][0])

    def test_body_parent_is_a_child(self):
        r = pl.next_segments(P, REPO, [issue(1, ["segment"]), issue(2, body="parent: #1")], board(1))
        self.assertEqual([c["id"] for c in r["segments"][0]["children"]], [2])
        self.assertEqual(r["notes"], ["降級：用了內文記的關係：#2 parent #1"])

    def test_native_relation_is_not_repeated_or_disclosed(self):
        issues = [issue(1, ["segment"], blockers=[ref(9, "CLOSED")], body="blocked-by: #9"),
                  issue(2, parent=ref(1), body="parent: #1"), issue(9, state="CLOSED")]
        r = pl.next_segments(P, REPO, issues, board(1))
        self.assertEqual(r["segments"][0]["blockers"], [{"id": 9, "open": False}])
        self.assertEqual([c["id"] for c in r["segments"][0]["children"]], [2])
        self.assertEqual(r["notes"], [])

    def test_other_wordings_are_not_relations(self):
        body = "- blocked-by: #9\n  blocked-by: #9\nBlocked-by: #9\nblocked-by: #9 之後\nblocked-by:\n#9"
        r = pl.next_segments(P, REPO, [issue(1, ["segment"], body=body), issue(9)], board(1))
        self.assertEqual([s["id"] for s in r["segments"]], [1])

    def test_unknown_referenced_ticket_is_incomplete(self):
        for issues in ([issue(1, ["segment"], body="blocked-by: #99")],
                       [issue(1, ["segment"]), issue(2, body="parent: #99")]):
            r = pl.next_segments(P, REPO, issues, board(1))
            self.assertFalse(r["complete"])
            self.assertIn("#99", r["notes"][0])

    def test_planning_view_includes_body_blockers(self):
        tickets, problems = pl.planning_view(P, REPO, [issue(1, body="blocked-by: #2"), issue(2)], board(1, 2))
        self.assertEqual(tickets[0]["blockedBy"], [{"id": 2, "open": True}])
        self.assertIn("內文", tickets[0]["degraded"])
        self.assertEqual(problems, [])
        _, problems = pl.planning_view(P, REPO, [issue(1, body="blocked-by: #99")], board(1))
        self.assertTrue(problems[0].startswith("#1 "), problems)


class MultiBoardDiffs(unittest.TestCase):
    BOARDS = {"甲": 7, "乙": 8}
    OPTIONS = {"todo": "待辦", "in-progress": "進行中", "done": "完成"}

    def diffs(self, *tickets):
        """tickets：(票號, labels, [(看板, 欄)], 其他欄位)"""
        issues, items = [], []
        for n, labels, cards, extra in tickets:
            url = f"https://gitea.example.com/example-org/example-repo/issues/{n}"
            issues.append({"number": n, "title": f"票{n}", "state": "OPEN", "stateReason": None, "body": "", "url": url,
                           "labels": [{"name": x} for x in labels], "parent": None,
                           "projects": [{"id": p, "closed": False} for p, _ in cards], **extra})
            items += [{"number": n, "status": s, "project": p} for p, s in cards]
        p = pl.load_planning({"ticket": {"tool": "gitea", "planning": {"areas": ["甲", "乙"], "area": {"mode": "label"}}}})
        r = pl.board_diffs(p, "example-org/example-repo", issues, {"items": items}, self.OPTIONS, boards=self.BOARDS)
        self.assertEqual(r["problems"], [])
        return [(d["kind"], d["ref"], d["detail"]) for d in r["diffs"]]

    def test_multi_board_clean(self):
        self.assertEqual(self.diffs((1, ["area:甲", "stage:todo"], [(7, "待辦")], {}),
                                    (2, ["area:乙", "stage:in-progress"], [(8, "進行中")], {}),
                                    (3, ["area:乙"], [(8, "完成")], {"state": "CLOSED", "stateReason": "COMPLETED"})), [])

    def test_multi_board_wrong_board(self):
        [(kind, ref, detail)] = self.diffs((1, ["area:乙", "stage:todo"], [(7, "待辦")], {}))
        self.assertEqual((kind, ref), ("board_area", "#1"))
        self.assertRegex(detail, "看板 7.*應.*看板 8")

    def test_multi_board_open_without_area(self):
        for labels in (["stage:todo"], ["stage:todo", "area:丙"]):
            self.assertEqual([d[0] for d in self.diffs((1, labels, [(7, "待辦")], {}))], ["area"], labels)

    def test_multi_board_open_missing(self):
        for kind in ([], ["segment"], ["chore"], ["idea"]):
            got = self.diffs((1, ["area:甲", "stage:todo", *kind], [], {}))
            self.assertEqual([d[0] for d in got], ["missing_on_board"], kind)

    def test_multi_board_duplicate(self):
        got = self.diffs((1, ["area:乙", "stage:todo"], [(7, "進行中"), (8, "待辦")], {}))
        self.assertEqual([d[0] for d in got], ["board_duplicate"])

    def test_multi_board_duplicate_seen_only_on_boards(self):
        extra = {"projects": [{"id": 7, "closed": False}]}  # 讀票之後、讀看板之前才被加到看板 8
        got = self.diffs((1, ["area:乙", "stage:todo"], [(7, "待辦"), (8, "待辦")], extra))
        self.assertEqual([d[0] for d in got], ["board_duplicate"])

    def test_multi_board_missing_wording(self):
        [(_, _, detail)] = self.diffs((1, ["area:甲", "stage:todo", "segment"], [], {}))
        self.assertIn("開著的票不在看板上", detail)

    def test_multi_board_duplicate_with_unconfigured_open_board(self):
        extra = {"projects": [{"id": 1, "closed": False}, {"id": 7, "closed": False}]}
        self.assertEqual([d[0] for d in self.diffs((1, ["area:甲", "stage:todo"], [(7, "待辦")], extra))], ["board_duplicate"])

    def test_multi_board_ignores_closed_board(self):
        extra = {"projects": [{"id": 1, "closed": True}, {"id": 7, "closed": False}]}
        self.assertEqual(self.diffs((1, ["area:甲", "stage:todo"], [(7, "待辦")], extra)), [])

    def test_multi_board_column_checked_on_right_board(self):
        self.assertEqual([d[0] for d in self.diffs((1, ["area:乙", "stage:in-progress"], [(8, "待辦")], {}))], ["board"])


class Cli(unittest.TestCase):
    def run_cli(self, cfg, *args):
        import yaml
        script = Path(pl.__file__).resolve().parent / "ticket_backend.py"
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".plugharbor").mkdir()
            (Path(d) / ".plugharbor" / "lifecycle.yml").write_text(
                yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
            return subprocess.run([sys.executable, str(script), *args], cwd=d, capture_output=True,
                                  text=True, encoding="utf-8",
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    @needs_yaml
    def test_kind_and_area_print_json(self):
        r = self.run_cli(CFG, "kind", "item,idea")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {"labels_add": ["item", "idea"]})
        r = self.run_cli(CFG, "area", "會計")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["option"], "會計")

    @needs_yaml
    def test_bad_value_exit_2(self):
        r = self.run_cli(CFG, "area", "行銷")
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn("核心平台", r.stderr)

    @needs_yaml
    def test_wrong_types_exit_2_without_traceback(self):
        for key, value, args in (("areas", "核心平台", ("area", "核")), ("areas", [2026], ("area", "會計")),
                                 ("kinds", ["segment"], ("kind", "segment")),
                                 ("area", "label", ("area", "會計")), ("rank", "native", ("kind", "segment"))):
            r = self.run_cli(with_planning(**{key: value}), *args)
            self.assertEqual((r.returncode, r.stdout), (2, ""), r.stderr)
            self.assertIn(f"ticket.planning.{key}", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    @needs_yaml
    def test_other_tools_not_implemented_exit_2(self):
        for tool in ("linear", "jira"):
            r = self.run_cli({"ticket": {**CFG["ticket"], "tool": tool}}, "kind", "segment")
            self.assertEqual(r.returncode, 2)
            self.assertIn(f"{tool} 尚未實作規劃操作", r.stderr)

    @needs_yaml
    def test_missing_planning_exit_2(self):
        cfg = {"ticket": {k: v for k, v in CFG["ticket"].items() if k != "planning"}}
        for args in (("kind", "segment"), ("area", "會計")):
            r = self.run_cli(cfg, *args)
            self.assertEqual((r.returncode, r.stdout), (2, ""))
            self.assertIn("ticket.planning", r.stderr)


if __name__ == "__main__":
    unittest.main()
