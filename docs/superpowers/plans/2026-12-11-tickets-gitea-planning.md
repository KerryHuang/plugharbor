# tickets Gitea 版規劃操作 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ticket.tool: gitea` 能用 `ticket.planning` 的全部操作，改階段時看板欄位跟著走。

**Architecture:** 新模組 `gitea_planning.py` 負責 REST 讀寫，輸出與 `github_planning.py` 相同的資料形狀，判定邏輯沿用 `planning.py`。`ticket_backend.py`、`reconcile.py` 依 `ticket.tool` 分流。

**Tech Stack:** Python 3.9 相容、只用標準庫（`urllib`）、`unittest`。

**Spec:** `docs/superpowers/specs/2026-12-11-tickets-gitea-planning-design.md`

## Global Constraints

- transport 簽名：`run(method: str, path: str, body: dict | None = None) -> tuple[object, int | None]`（資料、`X-Total-Count`）；`path` 相對於 `<url>/api/v1/repos/<repo>/`。
- 例外沿用 `github_planning.GhError`（寫入失敗／形狀不符）、`Incomplete`（讀不完整）；404 用子類 `NotFound(GhError)`。
- 分頁以 `X-Total-Count` 判完整，不以「這頁不足 50」判；票或看板達 1000 為不完整。
- token 不得出現在任何輸出。
- 公開 repo：範例只用 `example-org/example-repo`、`gitea.example.com`。

## Review Focus

- 伺服器把每頁上限調低於 50：要照 `X-Total-Count` 翻完。
- repo 沒開 Issue Dependencies：`next` 必須 `complete: false`，不是「沒有 blocker」。
- 卡片已在正確欄位時 `board-sync`：不得重加（會掉到欄底、打亂順序）。
- 票號與資料庫 id 不同（多 repo 的實例）：加卡、移卡用 id。
- `GITEA_TOKEN` 沒設或錯：退出碼清楚，訊息不含 token。

---

### Task 1: 讀取（`gitea_planning.py`）

**Files:** Create `plugins/tickets/skills/ticket-ops/scripts/gitea_planning.py`、`test_gitea_planning.py`

**Interfaces — Produces:**
- `connect(cfg: dict) -> run`（缺 `ticket.gitea.url`／`ticket.repo` raise `ConfigMissing`；缺 `GITEA_TOKEN` raise `ValueError`）
- `fetch_issues(cfg, run) -> list[dict]`（`check_issues` 吃得下的形狀，多一個 `db_id: int`，含 `blockedBy`）
- `fetch_board(cfg, run) -> dict`：`{"columns": [{"id","title"}], "items": [{"number": int|None, "db_id": int, "column_id": int, "status": str, "area": None}]}`，items 為整體順序
- `fetch_labels(cfg, issue_id, run) -> set[str]`

- [ ] 測試：分頁（每頁 2、總數 3）、總數不符 raise `Incomplete`、`parent:#4` → `parent.number == 4`、closed＋canceled label → `stateReason == "NOT_PLANNED"`、自訂階段 label `doing` → `stage:in-progress`、dependencies 404 → `Incomplete`、整體順序 in-progress 欄排在 todo 欄前
- [ ] 看測試失敗 → 實作 → 通過

### Task 2: 寫入（`board_sync`、`rank_move`）

**Interfaces — Produces:**
- `board_sync(cfg, issue_id: int, run) -> dict | None`：`{"ok": True, "column": str, "moved": bool}`；沒設 `ticket.project` 回 `None`
- `rank_move(p, cfg, issue_id: int, after_id: int | None, run) -> dict`：`{"ok": True, "added": bool}`

- [ ] 測試：已在正確欄不呼叫 POST；不在看板時 POST 帶 db_id；看板缺欄 raise `ValueError` 列出實際欄位；非段、`--after` 不同欄、自己排自己皆 raise `ValueError`；重排後整欄 `sorting` 為 0..n-1；讀回不符 raise `GhError`
- [ ] 看測試失敗 → 實作 → 通過 → commit

### Task 3: CLI 分流

**Files:** Modify `ticket_backend.py`、`reconcile.py`、`planning.py`（area.mode 錯誤訊息）、既有三個測試裡「gitea 尚未實作」的斷言

- [ ] 測試：`kind`／`area`／`next`／`planning-read`／`rank-move`／`board-sync`／`reconcile --board-only` 在 gitea 設定下的退出碼；`project-option` 在 gitea 回 2；`area.mode: field` 在 gitea 回 2；github 的 `board-sync` 回 2
- [ ] 看測試失敗 → 實作 → 全部測試通過 → commit

### Task 4: 實機驗收

- [ ] 在丟棄式 Gitea 上以 CLI 跑 spec「驗收」整段流程，`reconcile --board-only` 退出碼 0

### Task 5: 文件與發版

- [ ] `gitea.md`（規劃操作、看板）、`contract.md`、`SKILL.md`、`config.md`（`scripts/ci/shared-copies.json` 列的副本一起改）
- [ ] tickets 1.11.0（config.md 有改的其他 plugin 各 bump patch），CHANGELOG 寫起因；`python scripts/ci/validate.py` 通過 → commit
