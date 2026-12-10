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
                              ({"area": None}, "ticket.planning.area.mode"),
                              ({"area": {"mode": "field"}}, "ticket.planning.area.field")):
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
        for tool in ("gitea", "linear", "jira"):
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
