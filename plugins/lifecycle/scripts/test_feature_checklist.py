#!/usr/bin/env python3
"""功能清單統計腳本的測試。直接執行：python3 test_feature_checklist.py"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "feature_checklist.py"

SAMPLE = """# 示範專案功能清單

總計：舊數字。

說明文字。

## 模組 A

完成 9／共 9。驗收見 phase1。

- [x] 新增 — 說明
- [ ] 🚧 匯入 — 部分完成
- [ ] 📋 匯出 — 見 docs/specs/export.md
- [-] 列印 — 不做：改用瀏覽器列印

## 模組 B

- [ ] 💡 通知 — 討論中提到（待確認）
- [ ] 沒標狀態的項目
- [x] 登入
"""

ROADMAP = """# Roadmap

### 工作段

| 工作段 | 內容 | 狀態 |
|---|---|---|
| t1a | 任務 | 已上線（含補強） |
| p1 | 公開 repo | 進行中 |

### 簽核

| 工作段 | 內容 | 狀態 |
|---|---|---|
| a2c、a2d | 重新比對 | 未開始 |
| p2 | Demo | 未開始 |
| p2 | 重複 | 未開始 |
"""

DEPS = """# 清單

Roadmap：[roadmap](specs/roadmap.md#工作段)

## A

- [x] 甲（段 a2c） — 已勾但 roadmap 未開始
- [ ] 📋 丙（段 a2c） — 第二順位
- [ ] 📋 乙（段 p1） — 第一順位
- [ ] 📋 戊（段 t1a） — roadmap 已上線
- [ ] 📋 丁 — 說明 ⛔ 等：p2、裁決 C1
- [ ] 💡 己 — ⛔ 等：不存在
- [ ] 📋 庚 — ⛔ 等：甲
"""


def load():
    spec = importlib.util.spec_from_file_location("fc", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestFeatureChecklist(unittest.TestCase):
    def setUp(self):
        self.fc = load()

    def test_counts(self):
        r = self.fc.analyze(SAMPLE)
        t = r["total"]
        self.assertEqual(t["done"], 2)
        self.assertEqual(t["doing"], 1)
        self.assertEqual(t["planned"], 1)
        self.assertEqual(t["idea"], 1)
        self.assertEqual(t["dropped"], 1)
        self.assertEqual(t["unlabeled"], 1)
        self.assertEqual(t["total"], 6)  # 不含決定不做
        self.assertEqual(r["sections"][0]["name"], "模組 A")
        self.assertEqual(r["sections"][0]["counts"]["total"], 3)
        self.assertEqual(len(r["pending"]), 1)
        self.assertEqual(len(r["unlabeled"]), 1)

    def test_write_updates_summary_and_subtotals(self):
        out = self.fc.rewrite(SAMPLE, today="2026-11-11")
        self.assertIn("總計：完成 2／共 6（另有 1 項決定不做）", out)
        self.assertIn("進行中 1、已規劃 1、構想 1、未分類 1；待確認 1 項。更新於 2026-11-11。", out)
        self.assertIn("完成 1／共 3。驗收見 phase1。", out)  # 保留小計後的文字
        self.assertIn("## 模組 B\n\n完成 1／共 3。\n\n- [ ] 💡", out)  # 缺小計就補
        self.assertNotIn("舊數字", out)
        self.assertEqual(self.fc.rewrite(out, today="2026-11-11"), out)  # 冪等

    def test_keeps_summary_prefix_and_skips_dropped_only_section(self):
        text = "# 清單\n\n依據 abc123。總計：舊。\n\n## A\n\n- [x] 甲\n\n## 決定不做\n\n共 1 項。\n\n- [-] 乙 — 理由\n"
        out = self.fc.rewrite(text, today="2026-11-11")
        self.assertIn("依據 abc123。總計：完成 1／共 1（另有 1 項決定不做）", out)
        self.assertEqual(out.count("總計："), 1)
        self.assertIn("## 決定不做\n\n共 1 項。", out)

    def test_open_lists_ready_items_with_section(self):
        out = subprocess.run([sys.executable, str(SCRIPT), "-", "--open"], input=SAMPLE,
                             capture_output=True, text=True, check=True).stdout
        ready, unplanned = out.split("## 未排段")  # 沒 roadmap：非 💡 都可開工，💡 歸未排段
        self.assertTrue(ready.startswith("## 可開工\n\n- [ ] 🚧 匯入"))
        self.assertIn("- [ ] 📋 匯出 — 見 docs/specs/export.md［模組 A］", ready)
        self.assertIn("- [ ] 沒標狀態的項目［模組 B］", ready)
        self.assertIn("- [ ] 💡 通知", unplanned)
        self.assertNotIn("新增", out)
        self.assertNotIn("列印", out)
        self.assertNotIn("被擋", out)
        self.assertNotIn("完成 ", out)  # 只列項目，不印報表

    def test_roadmap_order_blockers_and_drift(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "specs").mkdir()
            (d / "specs" / "roadmap.md").write_text(ROADMAP, encoding="utf-8")
            p = d / "feature-checklist.md"
            p.write_text(DEPS, encoding="utf-8")
            run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), str(p), *a], capture_output=True, text=True)
            out = run("--open").stdout
            ready, rest = out.split("## 依序等待")
            queued, rest = rest.split("## 被擋")
            blocked, unplanned = rest.split("## 未排段")
            # 第一個未完成段是 p1：t1a（已上線但未勾）與 p1 可開工，a2c 排後面
            self.assertLess(ready.index("戊"), ready.index("乙"))
            self.assertIn("丙", queued)
            self.assertNotIn("丙", ready)
            self.assertIn("庚", unplanned)  # 等的已完成，但沒段號＝未排段
            self.assertIn("丁", blocked)
            self.assertIn("← 等：p2、裁決 C1", blocked)
            self.assertIn("己", blocked)  # 💡 被擋仍列被擋
            rep = run()
            self.assertIn("庚：等「甲」已完成，可刪 ⛔", rep.stdout)
            self.assertIn("找不到「不存在」", rep.stdout)
            self.assertIn("甲：清單已勾，roadmap 段 a2c 是「未開始」", rep.stdout)
            self.assertIn("戊：roadmap 段 t1a 是「已上線（含補強）」，清單未勾", rep.stdout)
            self.assertNotIn("丙：", rep.stdout)  # a2c 未開始、清單未勾＝一致
            self.assertIn("roadmap 段號重複：p2", rep.stdout)
            subprocess.run([sys.executable, str(SCRIPT), str(p), "--write"], check=True, capture_output=True)
            self.assertEqual(run("--check").returncode, 1)  # 數字對了，但不同步仍失敗

    def test_done_status_with_check_mark_and_br(self):
        rm = self.fc.parse_roadmap("| 工作段 | 狀態 |\n|---|---|\n"
                                   "| d1 | ✅ 已上線（2026-11-20）；<br>回退安全 |\n"
                                   "| d2 | ✅完成 |\n| m1 | 進行中 |\n")
        self.assertEqual(rm["d1"][1], "✅ 已上線（2026-11-20）；<br>回退安全")
        self.assertTrue(self.fc.seg_done(rm["d1"][1]))
        self.assertTrue(self.fc.seg_done(rm["d2"][1]))
        self.assertFalse(self.fc.seg_done(rm["m1"][1]))
        self.assertFalse(self.fc.seg_done("✅ 進行中"))

    def test_parallel_window_and_order_conflict(self):
        roadmap = ("| 工作段 | 內容 | 狀態 | 設計 |\n|---|---|---|---|\n"
                   "| d1 | 已做 | 已上線 | [d](d.md) |\n"
                   "| m1 | 主線 | 未開始 | [m](m.md) |\n"
                   "| x1 | 有設計 | 未開始 | [x1](x1.md) |\n"
                   "| x2 | 佔位 | 未開始（設計待寫） | — |\n"
                   "| x3 | 有設計但等後面 | 未開始 | [x3](x3.md) |\n"
                   "| x4 | 窗外 | 未開始 | [x4](x4.md) |\n")
        checklist = ("# 清單\n\n## A\n\n"
                     "- [ ] 📋 主（段 m1）\n- [ ] 📋 平甲（段 x1）\n- [ ] 📋 佔（段 x2）\n"
                     "- [ ] 📋 平乙（段 x3） — ⛔ 等：x4\n- [ ] 📋 遠（段 x4）\n")
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "roadmap.md").write_text(roadmap, encoding="utf-8")
            p = d / "feature-checklist.md"
            p.write_text(checklist, encoding="utf-8")
            out = subprocess.run([sys.executable, str(SCRIPT), str(p), "--open"],
                                 capture_output=True, text=True, check=True).stdout
            ready, rest = out.split("## 可平行")
            parallel, rest = rest.split("## 依序等待")
            queued, rest = rest.split("## 被擋")
            self.assertIn("主", ready)
            self.assertIn("平甲", parallel)  # 往後 3 段內、有設計、沒被擋
            self.assertNotIn("佔", parallel)  # 佔位段（沒設計連結）不平行
            self.assertIn("佔", queued)
            self.assertIn("遠", queued)  # 窗外（第 4 段）照順序等
            self.assertNotIn("平乙", parallel)
            self.assertIn("平乙", rest)  # 被擋
            self.assertIn("## 列序矛盾", rest)
            self.assertIn("平乙（段 x3）排在段 x4 前面，卻等 x4", rest)

    def test_batch_adjacent_same_spec(self):
        roadmap = ("| 工作段 | 內容 | 狀態 | 設計 |\n|---|---|---|---|\n"
                   "| m1 | 主線 | 未開始 | [s](s.md#a) |\n"
                   "| b1 | 同設計 | 未開始 | [s](s.md#b) |\n"
                   "| b2 | 同設計 | 未開始 | [s](s.md) |\n"
                   "| b3 | 同設計但超過 3 段 | 未開始 | [s](s.md) |\n"
                   "| x1 | 別的設計 | 未開始 | [t](t.md) |\n")
        checklist = ("# 清單\n\n## A\n\n- [ ] 📋 主（段 m1）\n- [ ] 📋 合一（段 b1）\n- [ ] 📋 合二（段 b2）\n"
                     "- [ ] 📋 超量（段 b3）\n- [ ] 📋 別線（段 x1）\n")
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "roadmap.md").write_text(roadmap, encoding="utf-8")
            p = d / "feature-checklist.md"
            p.write_text(checklist, encoding="utf-8")
            out = subprocess.run([sys.executable, str(SCRIPT), str(p), "--open"],
                                 capture_output=True, text=True, check=True).stdout
            ready, rest = out.split("## 可合批")
            batch, rest = rest.split("## 可平行")
            self.assertIn("主", ready)
            self.assertIn("合一", batch)
            self.assertIn("合二", batch)
            self.assertNotIn("超量", batch)  # 含主線最多 3 段
            self.assertNotIn("別線", batch)
            self.assertIn("別線", rest)

    def test_batch_stops_at_blocked_or_other_spec(self):
        roadmap = ("| 工作段 | 內容 | 狀態 | 設計 |\n|---|---|---|---|\n"
                   "| m1 | 主線 | 未開始 | [s](s.md) |\n"
                   "| x1 | 別的設計 | 未開始 | [t](t.md) |\n"
                   "| b1 | 同設計但不相鄰 | 未開始 | [s](s.md) |\n")
        checklist = "# 清單\n\n## A\n\n- [ ] 📋 主（段 m1）\n- [ ] 📋 別線（段 x1）\n- [ ] 📋 不鄰（段 b1）\n"
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "roadmap.md").write_text(roadmap, encoding="utf-8")
            p = d / "feature-checklist.md"
            p.write_text(checklist, encoding="utf-8")
            out = subprocess.run([sys.executable, str(SCRIPT), str(p), "--open"],
                                 capture_output=True, text=True, check=True).stdout
            self.assertNotIn("## 可合批", out)

    def test_multi_segment_items(self):
        roadmap = self.fc.parse_roadmap(
            "| 工作段 | 狀態 |\n|---|---|\n"
            "| pb2 | 已上線 |\n| pb3 | 完成 |\n| kr1、kr2、kr3 | 已完成 |\n"
            "| s2e-b1 | 已完成 |\n| a09 | 完成 |\n| a10 | 完成 |\n")
        done = "".join(f"- [x] {n}（段 {s}）\n" for n, s in (
            ("頓號", "pb2、pb3"), ("半形逗號", "pb2,pb3"), ("全形逗號", "pb2，pb3"),
            ("短破折號", "kr1–kr3"), ("連字號", "kr1-kr3"), ("波浪號", "kr1～kr3"),
            ("帶連字號的段號", "s2e-b1"), ("補零", "a09–a10"), ("混用", "pb2、kr1–kr2")))
        d = self.fc.deps(done, roadmap)
        self.assertEqual(d, {"resolved": [], "unknown": [], "drift": []})
        self.assertEqual([i["name"] for i in self.fc.items(done)][0], "頓號")

    def test_multi_segment_unknown_lists_only_missing(self):
        roadmap = self.fc.parse_roadmap("| 工作段 | 狀態 |\n|---|---|\n| kr1 | 完成 |\n| pb2 | 完成 |\n")
        d = self.fc.deps("- [x] 缺一（段 pb2、pb9）\n- [x] 範圍缺（段 kr1–kr3）\n"
                         "- [x] 前綴不同（段 kr1–pb2）\n- [x] 倒序（段 kr3–kr1）\n", roadmap)
        self.assertEqual(d["unknown"], [
            "缺一：roadmap 沒有段 pb9", "範圍缺：roadmap 沒有段 kr2、kr3",
            "前綴不同：roadmap 沒有段 kr1–pb2", "倒序：roadmap 沒有段 kr3–kr1"])
        self.assertEqual(d["drift"], [])

    def test_multi_segment_drift_needs_all_done(self):
        roadmap = self.fc.parse_roadmap("| 工作段 | 狀態 |\n|---|---|\n| m1 | 完成 |\n| m2 | 進行中 |\n")
        d = self.fc.deps("- [x] 已勾（段 m1、m2）\n- [ ] 📋 未勾（段 m1、m2）\n- [ ] 📋 該勾（段 m1,m1）\n", roadmap)
        self.assertEqual(d["drift"], [
            "已勾：清單已勾，roadmap 段 m2 是「進行中」",
            "該勾：roadmap 段 m1 是「完成」，清單未勾"])

    def test_multi_segment_open_order(self):
        roadmap = self.fc.parse_roadmap(
            "| 工作段 | 狀態 |\n|---|---|\n| d0 | 完成 |\n| m1 | 進行中 |\n| x1 | 未開始 |\n| x2 | 未開始 |\n")
        out = self.fc.open_items("- [ ] 📋 跨段（段 d0、m1）\n- [ ] 📋 後面（段 x1–x2）\n"
                                 "- [ ] 📋 缺段（段 m1、zz）\n- [ ] 📋 等跨段（段 m1） — ⛔ 等：後面\n", roadmap)
        ready, rest = out.split("## 依序等待")
        queued, rest = rest.split("## 被擋")
        self.assertIn("跨段", ready)  # 排在第一個還沒做完的段
        self.assertIn("後面", queued)
        self.assertIn("缺段", rest.split("## 未排段")[1].split("## 列序矛盾")[0])
        self.assertIn("等跨段（段 m1）排在段 後面 前面", rest)

    def test_segment_literal_in_roadmap_wins_over_split(self):
        roadmap = self.fc.parse_roadmap("| 工作段 | 狀態 |\n|---|---|\n| kr1–kr3 | 進行中 |\n")
        text = "- [ ] 📋 甲（段 kr1–kr3）\n"
        self.assertEqual(self.fc.deps(text, roadmap)["unknown"], [])
        self.assertTrue(self.fc.open_items(text, roadmap).startswith("## 可開工\n\n- [ ] 📋 甲"))

    def test_segment_only_separators_or_huge_range_reported(self):
        roadmap = self.fc.parse_roadmap("| 工作段 | 狀態 |\n|---|---|\n| d1 | 完成 |\n")
        d = self.fc.deps("- [x] 空（段 、）\n- [x] 巨（段 d1-d2000000）\n", roadmap)
        self.assertEqual(d["unknown"], ["空：roadmap 沒有段 、", "巨：roadmap 沒有段 d1-d2000000"])

    def test_hyphenated_segments_and_ranges(self):
        self.assertEqual(self.fc.split_segments("s2e-a、s2d-1g"), ["s2e-a", "s2d-1g"])
        self.assertEqual(self.fc.split_segments("s2e-b1-s2e-b2"), ["s2e-b1", "s2e-b2"])
        self.assertEqual(self.fc.split_segments("s2d-1–s2d-3"), ["s2d-1", "s2d-2", "s2d-3"])

    def test_multi_segment_uses_first_unfinished_and_last_row_for_blockers(self):
        roadmap = self.fc.parse_roadmap(
            "| 工作段 | 狀態 |\n|---|---|\n| d0 | 完成 |\n| m1 | 進行中 |\n| w1 | 未開始 |\n| x2 | 未開始 |\n")
        out = self.fc.open_items("- [ ] 📋 跳過完成段（段 d0、x2）\n- [ ] 📋 被等（段 m1、x2）\n"
                                 "- [ ] 📋 等者（段 w1） — ⛔ 等：被等\n", roadmap)
        queued = out.split("## 依序等待")[1].split("## 被擋")[0]
        self.assertIn("跳過完成段", queued)
        self.assertIn("等者（段 w1）排在段 被等 前面", out)  # 被等項目要到最後一段才算做完

    def test_blocked_multi_segment_stops_batch(self):
        roadmap = self.fc.parse_roadmap("| 工作段 | 狀態 | 設計 |\n|---|---|---|\n| m1 | 進行中 | [s](s.md) |\n"
                                        "| b1 | 未開始 | [s](s.md) |\n")
        out = self.fc.open_items("- [ ] 📋 主（段 m1）\n- [ ] 📋 合（段 b1）\n"
                                 "- [ ] 📋 擋（段 m1、b1） — ⛔ 等：裁決 C1\n", roadmap)
        self.assertNotIn("## 可合批", out)

    def test_default_sibling_roadmap(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "roadmap.md").write_text(ROADMAP, encoding="utf-8")
            p = d / "feature-checklist.md"
            p.write_text("# 清單\n\n## A\n\n- [ ] 📋 乙（段 a2d）\n- [ ] 📋 甲（段 p1）\n", encoding="utf-8")
            out = subprocess.run([sys.executable, str(SCRIPT), str(p), "--open"],
                                 capture_output=True, text=True, check=True).stdout
            # 沒寫連結也讀到同目錄 roadmap.md；a2d 與 a2c 同列，排在 p1 之後
            self.assertLess(out.index("甲"), out.index("依序等待"))
            self.assertLess(out.index("依序等待"), out.index("乙"))

    def test_missing_roadmap_link_fails(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "feature-checklist.md"
            p.write_text("# 清單\n\nRoadmap：[roadmap](nope.md)\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPT), str(p)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("找不到 roadmap", r.stderr)

    def test_check_mode_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "feature-checklist.md"
            p.write_text(SAMPLE, encoding="utf-8")
            stale = subprocess.run([sys.executable, str(SCRIPT), str(p), "--check"], capture_output=True, text=True)
            self.assertEqual(stale.returncode, 1, stale.stdout + stale.stderr)
            subprocess.run([sys.executable, str(SCRIPT), str(p), "--write"], check=True, capture_output=True)
            ok = subprocess.run([sys.executable, str(SCRIPT), str(p), "--check"], capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("未分類", ok.stdout)


TICKETS = """# 清單

## 模組 A #5

完成 0／共 0。

- [x] 新增 — 說明 #11
- [ ] 🚧 匯入功能 #13
- [ ] 📋 匯出 — 見 x #12
- [ ] 💡 行動版 — 討論中（待確認） #7
- [-] 列印 — 不做 #8
- [ ] 沒標記 #4
- [ ] 📋 報表 — 見 #12 的討論

## 模組 B

- [ ] 📋 B — ⛔ 等：匯入功能
"""


class Tickets(unittest.TestCase):
    def setUp(self):
        self.fc = load()
        self.t = {i["name"]: i for i in self.fc.tickets(TICKETS)}

    def test_trailing_ticket_stripped_from_name(self):
        self.assertEqual(self.t["匯出"]["ticket"], 12)
        self.assertEqual(self.t["匯入功能"]["ticket"], 13)

    def test_section_ticket(self):
        i = self.t["匯出"]
        self.assertEqual((i["section"], i["section_ticket"]), ("模組 A", 5))
        self.assertIsNone(self.t["B"]["section_ticket"])
        r = self.fc.analyze(TICKETS)
        self.assertEqual(r["sections"][0]["name"], "模組 A")
        out = self.fc.rewrite(TICKETS, "2026-11-14")
        self.assertIn("## 模組 A #5\n\n完成 1／共 6。", out)

    def test_mid_line_ref_ignored(self):
        self.assertIsNone(self.t["報表"]["ticket"])

    def test_pending_with_ticket(self):
        i = self.t["行動版"]
        self.assertEqual((i["ticket"], i["stage"]), (7, "backlog"))
        self.assertEqual(len(self.fc.analyze(TICKETS)["pending"]), 1)

    def test_stage_mapping(self):
        got = {n: self.t[n]["stage"] for n in ("新增", "匯入功能", "匯出", "行動版", "列印", "沒標記")}
        self.assertEqual(got, {"新增": "done", "匯入功能": "in-progress", "匯出": "todo",
                               "行動版": "backlog", "列印": "canceled", "沒標記": "unclassified"})

    def test_blocker_name_with_ticket(self):
        text = TICKETS.replace("- [ ] 🚧 匯入功能 #13", "- [x] 匯入功能 #13")
        d = self.fc.deps(text)
        self.assertEqual(d["unknown"], [])
        self.assertTrue(any("匯入功能" in r for r in d["resolved"]))

    def test_blocked_line_with_own_ticket(self):
        text = TICKETS.replace("- [ ] 📋 B — ⛔ 等：匯入功能", "- [ ] 📋 B — ⛔ 等：匯入功能 #14").replace(
            "- [ ] 🚧 匯入功能 #13", "- [x] 匯入功能 #13")
        b = next(i for i in self.fc.items(text) if i["name"] == "B")
        self.assertEqual(b["blockers"], ["匯入功能"])
        self.assertTrue(any("匯入功能" in r for r in self.fc.deps(text)["resolved"]))

    def test_todo_items(self):
        got = self.fc.todo_items("# 待辦\n\n說明\n\n- 修 X：脈絡 #9\n- 查 Y\n- [ ] 不是 todo 行\n")
        self.assertEqual(got, [{"text": "修 X：脈絡", "ticket": 9}, {"text": "查 Y", "ticket": None}])

    def test_cli_tickets_and_todo(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "feature.md"
            f.write_text(TICKETS, encoding="utf-8")
            t = Path(d) / "todo.md"
            t.write_text("# 待辦\n\n- 修 X #9\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPT), str(f), "--tickets"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(json.loads(r.stdout)), 8)
            r = subprocess.run([sys.executable, str(SCRIPT), "--todo", str(t)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), [{"text": "修 X", "ticket": 9}])


class DefaultPath(unittest.TestCase):
    """不給路徑：預設 docs/feature.md，沒有就退回舊名 docs/feature-checklist.md（2026-11-14 改名）。"""

    def run_in(self, name):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "docs").mkdir()
            (Path(d) / "docs" / name).write_text("# 功能清單\n\n## A\n\n- [x] 做完的事\n- [ ] 📋 規劃中\n", encoding="utf-8")
            return subprocess.run([sys.executable, str(SCRIPT)], cwd=d, capture_output=True, text=True)

    def test_new_name(self):
        r = self.run_in("feature.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("完成 1／共 2", r.stdout)

    def test_falls_back_to_old_name(self):
        r = self.run_in("feature-checklist.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("完成 1／共 2", r.stdout)

if __name__ == "__main__":
    unittest.main()
