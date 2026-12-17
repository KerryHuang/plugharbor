# 工作卡看板 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 塔台看板多一個唯讀的「工作卡」分頁：卡依狀態排成 Kanban 四欄，點卡看全文，合併本機與遠端機器的卡。

**Architecture:** 快照（`board_sources._cards`）多帶卡的各節內文與原始 status；合併層（`board_merge`）新增純函式算分欄、排序、持有者終端；`board.py` 的 `/api/state` 多一個頂層 `cards`；`board.html` 加分頁切換、Kanban 與彈窗。

**Tech Stack:** Python 3 標準庫（unittest）、原生 JS 單頁。

**Spec:** `docs/superpowers/specs/2026-12-17-team-card-board-design.md`

## Global Constraints

- 唯讀：不新增任何寫入端點，`Handler` 仍只收 GET；看板不得觸發卡的封存（不呼叫 `team.py board` 或 teamlib 的封存函式）。
- 不改 `team.py`／`teamlib.py` 的行為與卡檔格式。
- 卡內文只能以 `textContent`（既有 `h()` helper）插入頁面，禁止 innerHTML。
- 卡讀取失敗不影響塔台分頁（終端、航班照常）。
- 測試 fixture 不得有個人路徑、真實主機名（沿用 `ROOT`、`work-pc` 這類假值）。
- 分欄代號（API 值）：`attention`（要你處理）、`open`（可接手）、`active`（進行中）、`done`（結案）。
- 在 worktree 分支（`../plugharbor-card-board`）上做，各 Task 照常 commit；併回 main 時 squash 成一個 commit，讓 AGENTS.md「改 skills/ 同一 commit 內 bump」成立（Task 5 的 bump 隨 squash 進同一個 commit）。
- 測試照 CI 方式執行：`python3 plugins/agent-ops/skills/tower/scripts/test_board.py`（從 repo 根目錄）。

## Review Focus

1. 卡內文含 `<script>`、`<b>` 等 HTML：應原樣顯示成文字、不執行（Task 4 瀏覽器驗收）。
2. 遠端機器舊版 plugin，快照卡沒有 `sections`：卡照常進欄，卡面與彈窗標「遠端版本過舊」，不報錯（Task 2、Task 4）。
3. 「下一步」一節空白：`next` 為 `""`，卡面顯示「（下一步未填）」而不是空行或 undefined（Task 1、Task 4）。
4. 單張卡檔壞掉：其他卡照常顯示，工作卡分頁頂部橫幅出現錯誤（Task 1 既有行為＋Task 4 橫幅）。
5. 彈窗開著時該卡被封存或消失：彈窗不關、標「此卡已不在」，下一輪輪詢不拋錯（Task 4）。

---

### Task 1: 快照帶卡的內文與原始 status

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/board_sources.py`（`_cards`，約 145-165 行）
- Test: `plugins/agent-ops/skills/tower/scripts/test_board.py`（`CollectLocal`）

**Interfaces:**
- Consumes: `teamlib.SECTIONS`、`teamlib.section_get(body, name) -> str`。
- Produces: 快照每張卡多三個鍵：`status: str`（卡檔原始 status，可能為 `""`）、`sections: dict[str, str]`（鍵為 `teamlib.SECTIONS` 的六個節名，值為該節去頭尾空白的文字）、`next: str`（「下一步」第一個非空行去頭尾空白，沒有則 `""`）。

- [ ] **Step 1: 改既有測試並加新測試**

`test_cards_bring_their_repo_unless_done` 的整 dict 比對改為比對原有八個鍵（不動期望值），另加斷言：

```python
etl = cards["orchard--etl"]
self.assertEqual(etl["status"], "blocked")
self.assertEqual(etl["sections"]["收件匣"], "- [ ] 甲\n- [x] 乙")
self.assertEqual(list(etl["sections"]), list(s.teamlib.SECTIONS))
self.assertEqual(etl["next"], "")
```

新增 `test_card_next_is_first_non_empty_line`：用 `section_set` 把「下一步」設成 `"\n  先跑測試  \n再改文件"`，斷言 `next == "先跑測試"`、`sections["下一步"]` 以 `"先跑測試"` 開頭。

- [ ] **Step 2: 跑測試確認失敗**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board.py CollectLocal -v`
Expected: 新斷言 FAIL（KeyError `status`／`sections`）。

- [ ] **Step 3: 在 `_cards` 補三個鍵**

`sections` 以 `{name: teamlib.section_get(body, name) for name in teamlib.SECTIONS}` 產生；`next` 取 `sections["下一步"]` 第一個非空行。

- [ ] **Step 4: 跑全部測試**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board.py`
Expected: OK。

- [ ] **Step 5: Commit**（訊息 `feat(agent-ops): 看板快照帶工作卡內文`，逐檔 add）

---

### Task 2: 分欄、排序與持有者終端（合併層）

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/board_merge.py`
- Test: `plugins/agent-ops/skills/tower/scripts/test_board.py`（新 class `CardBoard`）

**Interfaces:**
- Consumes: Task 1 的卡鍵（`status`、`sections`、`next`；可能缺，代表遠端舊版）。
- Produces:
  - `card_lane(card: dict) -> str`：回 `attention`／`open`／`active`／`done`。
  - `build_machine(...)` 回傳的欄多一個鍵 `card_terminals: dict[str, str]`：卡 id → 持有者終端列的 `terminal` 字串（含遠端前綴，與列的 `row["terminal"]` 完全相同）。
  - `card_board(sources: list[tuple[str | None, list[dict], dict[str, str]]], now: datetime) -> list[dict]`：每個 tuple 是（機器名，本機為 None；該機快照的 cards；該機欄的 `card_terminals`）。回攤平、已排序的卡清單。每張卡為快照卡加上：`machine`、`lane`、`terminal_row: str | None`、`holder_gone: bool`、`lease_expired: bool`、`age_s: int | None`、`outdated: bool`（快照卡沒有 `sections` 鍵時 True，並把 `sections` 設 None、`next` 設 None）。

分欄規則（spec「分欄規則」）：

| 條件（依序） | lane |
|---|---|
| `state == "done"` | `done` |
| `state in ("blocked", "stale")`，或 `state == "vacant" and status == "blocked"` | `attention` |
| `state == "vacant"` | `open` |
| 其他 | `active` |

`holder_gone` = `state == "vacant" and status == "blocked"`；`lease_expired` = `state == "stale"`。

排序鍵：先依 lane 順序 attention → open → active → done；欄內：
- attention：`blocked`（含 holder_gone）在 `stale` 前，再依 `updated` 舊到新。
- open：`inbox > 0` 在前，再依 `updated` 新到舊。
- active、done：`updated` 新到舊。

`card_terminals`：對每張非 done 卡，以 `_bare(holder.pane)` 比對 records 的 `_bare(t["terminal"])` 或 `_bare(t.get("pane"))`（與 `_attach_cards` 同規則，但**不受「一列只掛一張卡」限制**）；找到才放進 dict。

- [ ] **Step 1: 寫測試（`CardBoard` class）**

- `test_lanes`：`card_lane` 對 `done`、`blocked`、`stale`、`vacant`+status `blocked`、`vacant`、`active` 各回 `done`、`attention`、`attention`、`attention`、`open`、`active`。
- `test_inbox_does_not_move_lane`：`active` 卡 `inbox=3` 仍為 `active`。
- `test_order_within_lanes`：構造 attention 兩張（一 stale 較舊、一 blocked 較新）→ blocked 在前；open 兩張（一 inbox 0 較新、一 inbox 1 較舊）→ inbox 1 在前；整體 lane 順序正確。
- `test_terminal_row_for_every_card_of_same_pane`：`build_machine` 給一個終端 `term("t1")` 與兩張持有者 pane 都是 `"p-t1"` 的卡 → `card_terminals` 兩張都對到 `"t1"`；遠端 `term("work-pc/t9", machine="work-pc")` 對到 `"work-pc/t9"`。
- `test_done_and_paneless_cards_have_no_terminal`：done 卡與 holder 無 pane 的卡 `terminal_row is None`。
- `test_outdated_remote_card`：卡 dict 沒有 `sections` → `outdated True`、`sections is None`、`next is None`，lane 照算。
- `test_flags`：holder_gone、lease_expired 依上表。
- `test_machine_tag`：本機 tuple 為 `(None, ...)` 時 `machine is None`，遠端為機器名。

- [ ] **Step 2: 跑測試確認失敗**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board.py CardBoard -v`
Expected: FAIL（`card_lane` 不存在）。

- [ ] **Step 3: 實作 `card_lane`、`card_board`，並在 `build_machine` 產 `card_terminals`**

`age_s` 用既有 `_age(_stamp(card.get("updated")), now)`。`build_machine` 在 `_attach_cards` 之後算 `card_terminals`，加進回傳 dict；`board.py._column` 的退路 dict 也補 `"card_terminals": {}`。

- [ ] **Step 4: 跑全部測試**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board.py`
Expected: OK（若既有測試整 dict 比對欄而失敗，改成比對既有鍵，不改期望值）。

- [ ] **Step 5: Commit**（`feat(agent-ops): 看板工作卡分欄與持有者終端對應`）

---

### Task 3: `/api/state` 多一個 `cards`

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/board.py`（`state()`、`do_GET` 的錯誤退路）
- Test: `plugins/agent-ops/skills/tower/scripts/test_board.py`（`Board`）

**Interfaces:**
- Consumes: Task 2 的 `m.card_board`、欄的 `card_terminals`。
- Produces: `/api/state` 頂層 `cards: list[dict]`（`card_board` 的輸出）。合併失敗以 `_guard(errors, "工作卡整理", [], ...)` 包住，錯誤進 `errors`、`cards` 為 `[]`。`do_GET` 例外退路的 JSON 也帶 `"cards": []`。

- [ ] **Step 1: 寫測試**

- `test_state_cards_local_and_remote`：本機用 `teamlib.blank_card` 存一張卡（`AGENT_TEAM_DIR` 已隔離），遠端 `remotes["work-pc"]["snap"]` 放一張沒有 `sections` 的卡 → `state["cards"]` 兩張，`machine` 分別為 `None` 與 `"work-pc"`，遠端那張 `outdated True`。
- `test_state_cards_failure_is_reported`：`patch.object(b.m, "card_board", side_effect=ValueError("壞"))` → `cards == []`、`errors` 含「工作卡整理」，且 `machines` 照常有本機欄。

- [ ] **Step 2: 跑測試確認失敗**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board.py Board -v`
Expected: FAIL（KeyError `cards`）。

- [ ] **Step 3: 在 `state()` 收集每台機器的（名稱、快照 cards、欄的 card_terminals），呼叫 `m.card_board`**

本機名稱傳 None；遠端用 `seen.get("snap")` 的 cards（snap 為 None 時傳 `[]`）。

- [ ] **Step 4: 跑全部測試**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board.py`
Expected: OK。

- [ ] **Step 5: Commit**（`feat(agent-ops): 看板 API 帶工作卡清單`）

---

### Task 4: 前端工作卡分頁

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/board.html`（若超過約 700 行，工作卡分頁的 JS 拆到 `cards.js`，`board.py` 加 `/cards.js` GET 路由並補一條路由測試）

**Interfaces:**
- Consumes: `/api/state` 的 `cards`（Task 3）、每個塔台終端列的 `row.terminal`。

需求（spec「卡面」「全文彈窗」「前端」）：

- 頁首加「塔台／工作卡」切換；`location.hash === '#cards'` 顯示工作卡分頁，重新整理後保留。切換不重載頁面。
- `rowNode` 給有 `row.terminal` 的列加 `data-terminal` 屬性。
- Kanban 四欄：欄名「要你處理」「可接手」「進行中」「結案」，欄頂顯示張數；空欄顯示淡字「沒有要你處理的卡」等；結案欄預設摺疊只顯示張數，點欄頭展開。
- 卡面：標題（無則 id）、`repo 名稱 · 機器`（machine 為 null 顯示「本機」；repo 名稱取路徑最後一段，`\` 與 `/` 都要切）、卡住原因、`holder_gone` 顯示「持有者已離開」、`lease_expired` 顯示「租約過期」、`next`（空字串顯示「（下一步未填）」、`outdated` 顯示「遠端版本過舊」）、收件匣數（>0）、更新距今。
- 彈窗：頂端卡 id、repo、機器、持有者顯示名（`holder.name`，沒有就 `holder.sid`）、狀態；內文依序「下一步、收件匣、進度、已拍板的決定、排除過的方向、職責」，每節以 `white-space: pre-wrap` 純文字呈現；收件匣行 `- [ ]`／`- [x]` 顯示為 ☐／☑。`outdated` 時內文區只顯示「遠端版本過舊，更新該機器的 agent-ops 後可看全文」。
- `terminal_row` 非 null 時顯示「跳到終端」：清掉 hash 回塔台分頁、捲到 `[data-terminal="…"]`（用 `CSS.escape`）並閃一下標示。
- 輪詢更新時：彈窗保持開啟，內容換成同 `machine`＋`id` 的最新卡；找不到時在彈窗頂端標「此卡已不在」。Esc 或點背景關閉。
- 工作卡分頁頂部橫幅：`errors` 中含「工作卡」字樣的項目。

- [ ] **Step 1: 準備假資料環境**

在 scratchpad 建臨時 `AGENT_TEAM_DIR`，用 `teamlib.blank_card`／`save_card` 存五張卡：blocked（有原因）、blocked 且 lease 過期 5 小時無 pane（holder_gone）、vacant 有收件匣未勾、active 的「下一步」空白、done。其中一張的「進度」含 `<script>alert(1)</script><b>粗</b>`。

- [ ] **Step 2: 實作 board.html 改動**

- [ ] **Step 3: 起 server 實測**

Run: `AGENT_TEAM_DIR=<臨時目錄> python3 plugins/agent-ops/skills/tower/scripts/board.py --no-open --port 0`（背景），用瀏覽器 MCP 開印出的網址。
Expected（逐項截圖或 snapshot 佐證）：
1. `#cards` 顯示四欄，五張卡各在正確欄，holder_gone 那張在「要你處理」並標「持有者已離開」。
2. 重新整理後仍在工作卡分頁。
3. 點卡開彈窗，節順序正確；含 HTML 的進度原樣顯示為文字、無 alert、無粗體。
4. 等兩輪輪詢彈窗未關；從臨時目錄刪掉該卡檔後，彈窗標「此卡已不在」。
5. 「下一步」空白的卡顯示「（下一步未填）」。
6. 放一個壞卡檔（無 frontmatter）→ 工作卡分頁頂部出現錯誤橫幅，其他卡照常。
7. 塔台分頁仍正常。
8. 跳到終端：本機有 Herdr 時，把一張卡的 holder.pane 設為 `herdr-app ls` 中任一終端 id，按鈕可切回塔台並標示那列；沒有 Herdr 時記為「未驗證」。

- [ ] **Step 4: 關掉自己起的 server 與瀏覽器分頁，跑全部測試**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board.py`
Expected: OK。

- [ ] **Step 5: Commit**（`feat(agent-ops): 塔台看板工作卡分頁`）

---

### Task 5: 文件與版號

**Files:**
- Modify: `plugins/agent-ops/README.md`（看板一節）、`plugins/agent-ops/skills/tower/SKILL.md`（「看板」小節，約 81-83 行）、`plugins/agent-ops/skills/team/SKILL.md`（「使用者問『團隊現況』」那行）、`plugins/agent-ops/CHANGELOG.md`、`plugin.json`、`.claude-plugin/marketplace.json`、根 `README.md` 版本欄

- [ ] **Step 1: 文件各補一句**：塔台看板有「工作卡」分頁（Kanban 四欄、點卡看全文、跨機器、唯讀）；team SKILL.md 補「也可開塔台看板的工作卡分頁」。skill description 不動。
- [ ] **Step 2: 用 release-plugin skill bump agent-ops 0.61.3 → 0.62.0**，CHANGELOG 寫「起因：使用者 2026-12-17 要以工作為主軸鳥瞰並看卡的內文」。（開工前先 `git fetch`，若 main 上版號已變，以最新版號升 minor。）
- [ ] **Step 3: 驗證**

Run: `python3 scripts/ci/validate.py`
Expected: exit 0。

- [ ] **Step 4: Commit**（`feat(agent-ops): 塔台看板工作卡分頁（agent-ops 0.62.0）`），push 前照 AGENTS.md 用 `claude --plugin-dir plugins/agent-ops` 確認「開塔台看板」能開到新版。
