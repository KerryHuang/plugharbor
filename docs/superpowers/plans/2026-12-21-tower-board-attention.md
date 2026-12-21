# 塔台看板「要你處理」改版 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 塔台分頁改成「要你處理」清單＋運行／閒置／完成三欄，並能在看板內直接回覆終端、收掉失聯航班。

**Architecture:** 版面邏輯（要你處理、去重、三欄）放 Python 純函式 `board_merge.tower_view`，`/api/state` 多帶 `view`，前端只負責畫；動作走 `board.py` 新增的 token 保護 POST 端點，以參數陣列呼叫 `hc read/send/keys` 與新的 `tower.py release-lost`。

**Tech Stack:** Python 3 標準庫（http.server、unittest）、單檔 `board.html`（vanilla JS）、`hc` CLI。

**Spec:** `docs/superpowers/specs/2026-12-21-tower-board-attention-design.md`

所有路徑相對 `plugins/agent-ops/skills/tower/`，測試從該目錄的 `scripts/` 執行：`cd plugins/agent-ops/skills/tower/scripts && python3 -m unittest test_board test_tower -v`。

## Global Constraints

- 仍只聽 `127.0.0.1`；Host 只接受 `127.0.0.1:<port>`、`localhost:<port>`。
- POST 必帶 `X-Tower-Token`（啟動時 `secrets.token_urlsafe(24)`，嵌進 HTML 的 `__TOWER_TOKEN__`），`Origin` 必須是 `http://127.0.0.1:<port>` 或 `http://localhost:<port>`，否則 403。
- 子程序一律參數陣列，不經 shell。
- 按鍵白名單：`0`～`9`、`up`、`down`、`enter`、`esc`、`tab`。
- 「要你處理」順序：撞檔 → 等你回覆 → 卡住 → 失聯航班；失聯航班同（機器, 專案）超過 2 筆合併一列。
- 完成欄只列 24 小時（86400 秒）內落地的航班；更早的只給筆數。
- 只列 agent 終端（`app` 屬 `APP_LETTER`）；一般 shell 不列。
- 單機（machines 只有一台）時不出現機器標籤與「N 機」。
- 畫面文字繁體中文；檔案 I/O 帶 `encoding="utf-8"`。
- agent-ops 版號 minor bump，CHANGELOG 寫「起因：使用者回饋塔台分頁看不出重點、多數人只有一台機器」。

## Review Focus

1. **遠端舊版快照**（沒有 `collision_with`、沒有 `base_state`）：`tower_view` 照常產出，撞檔對象為空清單，不丟例外。→ Task 3 `test_view_tolerates_old_remote_rows`。
2. **終端在展開前消失或 `hc read` 失敗**：`/api/screen` 回 502＋錯誤文字，前端顯示錯誤而非空白。→ Task 4 `test_screen_reports_hc_failure`。
3. **連按兩次「收掉」**：第二次回 `refused`（找不到航班），不回 500。→ Task 1 `test_release_lost_missing_flight`、Task 4 `test_release_reports_refused`。
4. **航班的 repo 根已不存在**：`release-lost` exit 1 附原因，看板回 `refused`。→ Task 1 `test_release_lost_bad_repo`。
5. **回覆含中文、引號、換行**：原字串原封不動進 `hc send` 的 argv。→ Task 4 `test_send_passes_text_verbatim`。

---

### Task 1: `tower.py release-lost`

**Files:**
- Modify: `scripts/tower.py`（新增 `cmd_release_lost`，在 `build_parser` 註冊）
- Test: `scripts/test_tower.py`

**Interfaces:**
- Produces: CLI `tower.py release-lost --repo <repo 根> --id <航班 id>`；exit 0＝已收掉（stdout 印 `{"released": "<id>"}`）、1＝找不到 repo／航班、2＝id 格式不符（沿用 `ID_RE`）、3＝航班不是 lost（仍 flying 且有心跳，或已 landed）。判定 lost 用 `state == "flying" and is_lost(f, now)`，或檔內 state 已是 `"lost"`。

- [ ] **Step 1: 寫失敗測試**：`test_release_lost_removes_lost_flight`（心跳過期的 flying 航班 → exit 0、航班檔消失、events 記 `release`）、`test_release_lost_refuses_live_flight`（心跳剛送 → exit 3、檔還在）、`test_release_lost_missing_flight`（不存在的 id → exit 1）、`test_release_lost_bad_repo`（`--repo` 指向不存在目錄 → exit 1，stderr 含「repo」）、`test_release_lost_bad_id`（`--id ../x` → exit 2）。航班檔與 tower 目錄照 `test_tower.py` 既有 fixture 造。
- [ ] **Step 2: 跑測試確認失敗**：`python3 -m unittest test_tower -k release_lost -v` → FAIL（invalid choice: release-lost）。
- [ ] **Step 3: 實作 `cmd_release_lost(args) -> int`**：`tower_dir(args.repo)` 取代 `_context` 的 cwd；不呼叫會 `sys.exit` 的 `_target`，自己讀檔以回上列 exit code；刪檔與記事件沿用 `cmd_release` 的寫法。
- [ ] **Step 4: 跑測試確認通過**：同 Step 2 → PASS；再跑整份 `python3 -m unittest test_tower` 全綠。
- [ ] **Step 5: Commit**：`feat(agent-ops): tower.py release-lost 只收掉確實失聯的航班`

### Task 2: 撞檔明細帶對方航班

**Files:**
- Modify: `scripts/board_sources.py:191-207`（`_flights`）、`scripts/board_merge.py`（`_flight_info`）
- Test: `scripts/test_board.py`（`CollectLocal`、`Merge`）

**Interfaces:**
- Produces: 快照中每個航班多 `collision_with: list[{"flight": str, "goal": str, "files": list[str]}]`（依 flight id 排序；`collisions` 檔名清單維持不變）；`_flight_info` 回傳多 `"with": flight.get("collision_with") or []`。

- [ ] **Step 1: 寫失敗測試**：擴充 `test_two_live_flights_collide_but_landed_does_not`，斷言兩個 live 航班互相出現在對方的 `collision_with`、`files` 為撞到的路徑、landed 航班的 `collision_with == []`；新增 `Merge.test_flight_info_carries_collision_partners`（row `flight["with"]` 等於快照的 `collision_with`）。
- [ ] **Step 2: 跑測試確認失敗**：`python3 -m unittest test_board -k collide -k partners -v` → FAIL（KeyError 'collision_with'）。
- [ ] **Step 3: 實作**：`_flights` 迴圈內 `hit["kind"] == "path"` 時一併收 `{"flight": hit["flight"], "goal": hit["goal"], "files": hit["detail"]}`。
- [ ] **Step 4: 跑測試確認通過**：同 Step 2 → PASS；整份 `test_board` 全綠。
- [ ] **Step 5: Commit**：`feat(agent-ops): 看板撞檔資料帶對方航班`

### Task 3: `tower_view`：要你處理＋三欄

**Files:**
- Modify: `scripts/board_merge.py`（新增 `tower_view`；`_attach_cards` 設 blocked 前保留 `row["base_state"]`；刪除 `kpi`）
- Modify: `scripts/board.py`（`state()` 回傳 `"view"`，移除 `"kpi"` 與錯誤備援 body 的 `"kpi"`）
- Test: `scripts/test_board.py`（新 class `TowerView`；改寫引用 `kpi` 的測試）

**Interfaces:**
- Consumes: `build_machine` 產出的 machines（列結構見 `_row`）、`card_board` 產出的 cards、Task 2 的 `flight["with"]`。
- Produces: `tower_view(machines: list[dict], cards: list[dict], now: datetime) -> dict`：

```
{"multi": bool,                       # 機器數 > 1
 "attention": [Event],                # 已排序
 "columns": {"working": [Card], "idle": [Card], "done": [Card]},
 "done_older": int}
Event = {"kind": "collision"|"waiting"|"blocked"|"lost", "title": str, "project": str,
         "machine": str|None,         # 本機為 None
         "age_s": int|None, "terminal": str|None,
         "flight": str|None, "with": list,          # collision
         "card": str|None, "reason": str,           # blocked
         "repo": str|None, "lost": [{"id": str, "goal": str}]}   # lost（1 筆或合併多筆）
Card  = {"title", "project", "machine", "app", "age_s", "terminal", "state",
         "turn_done": bool, "collision": bool, "flight": str|None, "card": str|None,
         "progress": dict|None, "subs": [Card]}
```

規則（照 spec「去重規則」「三欄」）：
- waiting：`kind=="terminal"` 且有效狀態 `waiting` 的列 → 事件，不進三欄。有效狀態＝`base_state` 若有，否則 `state`。
- collision：每個 `flight["collision"]` 為真的航班一筆事件，`terminal` 取該列或最近祖先列的 `terminal`；所屬列照常進欄位且 `collision=True`。
- blocked：`cards` 中 `state=="blocked"` 或（`vacant` 且 `status=="blocked"`）的卡一筆事件，`reason=blocked_reason`；卡主終端照有效狀態進欄位。
- lost：`flight["state"]=="lost"` 的航班，依（machine, project）分組；組內 >2 筆合併成一筆事件（`title=f"{n} 個航班失聯"`），否則每筆一事件；`repo` 為該專案 `root`。
- 欄位：有效狀態 `working` → working；`idle`／`done` → idle（`done` 標 `turn_done=True`）；`kind=="flight"` 且 flying 的孤兒航班 → working；landed 航班 `age_s < 86400` → done，其餘計入 `done_older`。`app==""` 的終端列不列。子列進父卡 `subs`，不單獨成卡。
- 排序：事件依 kind 順序，同 kind 依 `age_s` 由大到小（等最久的在前）；欄內依 `(project, age_s)`。

- [ ] **Step 1: 寫失敗測試（`TowerView`）**：`test_waiting_only_in_attention`、`test_collision_event_keeps_row_in_column`（working 列帶撞檔航班 → 事件一筆＋working 欄有該卡且 `collision=True`）、`test_sub_flight_collision_uses_parent_terminal`、`test_blocked_card_event_and_holder_stays`（卡主原為 working → working 欄有它、事件 `reason` 正確）、`test_lost_grouped_over_two`（同專案 3 筆 → 1 事件 `lost` 長度 3；2 筆 → 2 事件）、`test_attention_order`、`test_done_column_24h`（86399 秒在欄、86400 秒計入 `done_older`）、`test_shell_terminal_hidden`、`test_turn_done_goes_idle`、`test_multi_flag`（1 台 False、2 台 True）、`test_view_tolerates_old_remote_rows`（列的 flight 沒有 `with`、沒有 `base_state` → 不丟例外、`with == []`）、`test_state_has_view_not_kpi`（`b.state(...)` 有 `"view"` 無 `"kpi"`）。資料用 `Merge.build` 與既有 `term`／`flight`／`snap` helper 造。
- [ ] **Step 2: 跑測試確認失敗**：`python3 -m unittest test_board.TowerView -v` → FAIL（AttributeError: tower_view）。
- [ ] **Step 3: 實作 `tower_view`**，`_attach_cards` 改 `row["base_state"] = row["state"]` 後再設 `"blocked"`；刪 `kpi` 與其測試，`state()` 改傳 `"view": _guard(errors, "塔台整理", EMPTY_VIEW, m.tower_view, machines, cards, now)`（`EMPTY_VIEW = {"multi": False, "attention": [], "columns": {"working": [], "idle": [], "done": []}, "done_older": 0}`，備援 body 同樣帶 `EMPTY_VIEW`）。
- [ ] **Step 4: 跑測試確認通過**：`python3 -m unittest test_board -v` 全綠。
- [ ] **Step 5: Commit**：`feat(agent-ops): 塔台 view：要你處理與三欄`

### Task 4: 動作端點與 token

**Files:**
- Modify: `scripts/board.py`（`Handler.parse_request` 放行 POST、`do_GET` 加 `/api/screen` 與 token 置換、新增 `do_POST`；`make_server` 產 token）
- Test: `scripts/test_board.py`（`Board` 擴充；`request` helper 加 `body`、`headers` 參數）

**Interfaces:**
- Consumes: Task 1 CLI；`s.run` 形式的 runner `run(argv) -> (code, stdout, stderr)`。
- Produces:
  - `make_server(...)` 後 `server.token: str`；`GET /` 回的 HTML 中 `__TOWER_TOKEN__` 換成 token。
  - `GET /api/screen?terminal=<addr>` → 200 `{"lines": list[str]}`（`hc read <addr> --json` 的 `text`，連續空行壓成一行，取最後 30 行）；位址不合 `^(?:[A-Za-z0-9._-]{1,64}/)?t[0-9a-z]{1,8}$` → 400；hc 失敗 → 502 `{"error": str}`。GET 不需 token（唯讀）。
  - `POST /api/send` `{"terminal", "text"}` → `hc send <addr> <text>`；text 1～4000 字、不得含 `\x00`。
  - `POST /api/keys` `{"terminal", "keys": list[str]}` → `hc keys <addr> *keys`；1～10 個、皆在白名單。
  - `POST /api/release` `{"machine": str|None, "repo": str, "ids": list[str]}` → 200 `{"released": [id], "refused": [{"id", "reason"}]}`；本機跑 `[sys.executable, TOWER, "release-lost", "--repo", repo, "--id", id]`，遠端跑 `["hc", "exec", "--on", machine, "--", python, REMOTE_TOWER, ...]`，`python` 依序試 `python`、`python3`（同 `fetch_remote`）；`REMOTE_TOWER` 為 `REMOTE_BOARD` 同目錄的 `tower.py`；machine 名稱限 `[A-Za-z0-9._-]{1,64}`；ids 1～20 個。
  - 成功回 200 `{"ok": true}`（send／keys）；hc 失敗回 502 `{"error"}`；驗證不過回 400；token／Origin 不符回 403；body 非 JSON 或 > 65536 bytes 回 400。

- [ ] **Step 1: 寫失敗測試**：`test_post_requires_token`（無 token、錯 token、錯 Origin → 403；runner 未被呼叫）、`test_html_has_token`（頁面含 `server.token`、不含 `__TOWER_TOKEN__`）、`test_send_passes_text_verbatim`（text `'選 2，"對"\n第二行'` → runner 收到 `["hc","send","ms-1822/t126", 同字串]`）、`test_keys_whitelist`（`["1"]` 通過；`["ctrl+c"]`、11 個鍵 → 400）、`test_bad_terminal_address`（`"t1;rm"`、`"../t1"` → 400）、`test_screen_packs_blank_lines`、`test_screen_reports_hc_failure`（runner 回 code 1 → 502 有 error）、`test_release_local_and_remote_argv`（本機 argv 以 `sys.executable` 開頭；遠端以 `hc exec --on msi --` 開頭）、`test_release_reports_refused`（runner 對第二個 id 回 exit 3 → `refused` 有該 id 與 reason）；改寫 `test_server_routes`：POST 不再是 405（無 token 時 403），PUT／DELETE／HEAD／OPTIONS／BREW 仍 405。
- [ ] **Step 2: 跑測試確認失敗**：`python3 -m unittest test_board.Board -v` → 新測試 FAIL。
- [ ] **Step 3: 實作**：token 比對用 `hmac.compare_digest`；`do_POST` 依 path 分派，驗證不過即回，不呼叫 runner。
- [ ] **Step 4: 跑測試確認通過**：`python3 -m unittest test_board -v` 全綠。
- [ ] **Step 5: Commit**：`feat(agent-ops): 看板動作端點（回覆、按鍵、收掉失聯航班）與 token`

### Task 5: 前端：要你處理、三欄、收合

**Files:**
- Modify: `scripts/board.html`（塔台分頁：刪 `#kpis`、`KPIS`、`machineNode`／`projectNode`／`worktreeNode` 系列；新增 `#attn`、`#cols`、`#footer` 與對應 render）
- Test: `scripts/test_board.py`（`test_html_served` 改斷言 `id="attn"`、`id="cols"`，不再有 `id="kpis"`）

**Interfaces:**
- Consumes: `/api/state` 的 `view`（Task 3）、`cards`／`waits`／`schedules`（底部摘要）。
- Produces（Task 6 使用）：全域 `TOKEN = '__TOWER_TOKEN__'`；`api(path, body) -> Promise<{ok: boolean, data}>`（POST、帶 `X-Tower-Token`）；事件列 DOM 有 `data-kind` 與 `data-terminal`；`render(state)` 每輪重畫但保留 `openReply`（展開中的終端位址）。

畫面規格照 spec「版面」與 mockup：標題列「N 要你處理」＋事件列（原因標籤、標題、`專案 · 機器 · 明細`、經過時間、動作按鈕）；三欄卡片（標題、時間、標籤：專案〔名稱雜湊取色〕、多機時機器、Claude／Codex、⚠ 撞檔）；子卡收成「▸ N 個子航班 · 含 M 撞檔」；完成欄底「＋ 更早落地 N 筆」；區塊標題可收合，狀態存 `localStorage['tower-folded']`；底部摘要「工作卡：N 張空缺可接手 → 工作卡分頁 · 等外部：N → · 排程：…」。

- [ ] **Step 1: 改 `test_html_served` 斷言**，跑 `python3 -m unittest test_board.Board.test_html_served` → FAIL。
- [ ] **Step 2: 實作 render**。
- [ ] **Step 3: 跑測試確認通過**，再以本機看板實測：`python3 board.py --no-open --port 8790`（背景），用 Playwright 開 `http://127.0.0.1:8790/`：無 console error；`#attn` 與三欄出現；點欄標題收合後重新整理仍收合；單機時頁面無機器標籤。截圖附在回報。
- [ ] **Step 4: Commit**：`feat(agent-ops): 塔台分頁改為要你處理＋三欄`

### Task 6: 前端：回覆面板、看衝突、收掉失聯

**Files:**
- Modify: `scripts/board.html`

**Interfaces:**
- Consumes: Task 4 端點、Task 5 的 `api()`、`openReply`、事件 DOM。

行為照 spec「動作」：
- 等你回覆「回覆」：展開面板，每 2 秒 `GET /api/screen`；選項偵測 regex `/^[\s❯›>]*(\d)[.)] /gm` → 數字按鈕送 `/api/keys`；固定 ↑ ↓ Enter Esc；輸入框 Enter 或「送出」走 `/api/send`；結果訊息「✓ 已送出「…」」或「✗ <error>」；輸入框有未送出文字時，該終端即使離開 waiting，也保留面板並標「已不在等你」；面板角落「複製 attach 指令」沿用既有 `copy()`。
- 撞檔「看衝突」：沿用 `#modal`，列撞到的檔案與雙方（id、目標、終端、機器），有終端的一方給「回覆」（關 modal、展開該終端面板；若該終端不在事件清單則在 modal 內展開同一面板），沒終端顯示「無終端」。
- 卡住「看卡」：切到 `#cards` 並開該卡 modal（沿用既有開卡流程）。
- 失聯「收掉／一次收掉」：用頁內確認列（不用瀏覽器原生 `confirm`），列出航班目標，確認後 `POST /api/release`，顯示收掉 N 筆／拒絕原因。

- [ ] **Step 1: 實作**。
- [ ] **Step 2: 實測（spec 驗收 4、6）**：開 demo 終端——shell：`hc run --bg --name tower-demo-shell sh -c '...'`（同 spike：問 1 或 2 的迴圈）；Claude：`agent-dispatch` 的 `mux.py spawn --name tower-demo-claude --kind claude --cwd <scratch> -- --model haiku --effort low`，再 `mux.py send --text` 要它用 AskUserQuestion 問一題。看板中對兩者各送一次：打字送出、數字鍵選中選單（以 `hc read` 確認答案）、↑↓Enter。造一個心跳過期的假航班（scratch repo＋`tower.py takeoff` 後改 `beat`），按「收掉」→ 下一輪 `/api/state` 不再出現。用 `curl` 驗無 token POST 回 403。結束後 `mux.py close`、`hc kill`＋`hc rm` demo，停看板，刪 scratch。
- [ ] **Step 3: Commit**：`feat(agent-ops): 看板內回覆終端、看衝突與收掉失聯航班`

### Task 7: 文件、版號、全套驗證

**Files:**
- Modify: `skills/tower/SKILL.md`（「純看」那條改寫：可直接回覆終端、收掉失聯航班；防護為 token＋Origin＋固定動作；塔台分頁描述改為要你處理＋三欄）
- Modify: `plugins/agent-ops/CHANGELOG.md`、`plugin.json`、`.claude-plugin/marketplace.json`、根 `README.md`（用 `release-plugin` skill 同步 minor bump）
- Modify: `plugins/agent-ops/README.md`（若有塔台看板描述，同步改）

- [ ] **Step 1: 改文件與版號**；`SKILL.md` 不超過 300 行。
- [ ] **Step 2: 驗證**：`python3 scripts/ci/validate.py` exit 0；`scripts/ci/run-tests.sh` exit 0（輸出落檔再看，不接管線）。
- [ ] **Step 3: Commit**：`docs(agent-ops): 塔台看板改版說明與版號（0.x.0）`

### Task 8: 驗收對照與回填

- [ ] 照 lifecycle plugin 的 `skills/implement/references/after.md` 做（本 repo 內為 `plugins/lifecycle/skills/implement/references/after.md`；設計文件見上方 **Spec** 欄）。
