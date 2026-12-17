# plugharbor 改用票務看板

日期：2026-12-17。狀態：使用者 2026-12-17 核准。

## 意圖

功能清單 `docs/feature.md` 與 `docs/roadmap.md` 要和 issue 兩邊同步，自編票號反覆撞號。改成 issue＋GitHub Project 為唯一正本，做法沿用 `2026-12-10-tickets-planning-ops-design.md`。

## 做法（只有一種合理：一次搬完）

分階段搬會讓清單和看板繼續並存，正是要拿掉的成本。

- `.plugharbor/lifecycle.yml` 加 `ticket.planning`：`segment` label，順序用看板原生排序。不設 area（選填，issue 標題已帶 plugin 名稱）。
- 清單裡沒有票的 5 項補開並關閉。
- 段：M3（#95）、T2（#26）掛 `segment`；D1（#32）、D2（#33）以 not planned 關閉（驗證雙軌同步，清單廢掉後沒有東西可驗）。子項全關的父票一併關閉。
- 刪 `docs/feature.md`、`docs/roadmap.md`、`scripts/ci/check_feature_tickets.py`、其測試與 CI 步驟。
- `.claude/commit-checklist.md`、`.plugharbor/unattended.md` 改指看板。
- 不搬：完成數統計行、沒有票的「決定不做」條目。

## 非目標

不改 lifecycle／tickets 等 plugin 的清單功能（其他專案仍在用）。

## 驗收

- AC-1：`reconcile.py --repo KerryHuang/plugharbor --board-only` 差異 0。
- AC-2：`ticket_backend.py next` 退出碼 0，列出 M3、T2。
- AC-3：兩份清單與檢查腳本不存在；`git grep` 在 `.claude/`、`.plugharbor/`、`.github/` 找不到指向它們的字串。
- AC-4：`validate.py` exit 0、CI 綠。
