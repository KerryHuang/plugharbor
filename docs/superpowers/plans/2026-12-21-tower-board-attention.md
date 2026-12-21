# 塔台看板「要你處理」改版 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 塔台分頁改成「要你處理」清單＋運行／閒置／完成三欄，並能在看板內直接回覆終端、收掉失聯航班。

**Architecture:** 版面邏輯（要你處理、去重、三欄）放 Python 純函式 `board_merge.tower_view`，`/api/state` 多帶 `view`，前端只負責畫；動作走 `board.py` 新增的 token 保護 POST 端點，以參數陣列呼叫 `hc read/send/keys` 與新的 `tower.py release-lost`。

**Tech Stack:** Python 3 標準庫（http.server、unittest）、單檔 `board.html`（vanilla JS）、`hc` CLI、Playwright MCP（前端實測）。

**Spec:** `docs/superpowers/specs/2026-12-21-tower-board-attention-design.md`

路徑寫法：`scripts/…` 指 `plugins/agent-ops/skills/tower/scripts/…`；其餘路徑相對 repo 根。單元測試在 `plugins/agent-ops/skills/tower/scripts` 目錄執行 `python3 -m unittest test_board test_tower -v`。

## Global Constraints

- 仍只聽 `127.0.0.1`；Host 只接受 `127.0.0.1:<port>`、`localhost:<port>`。
- POST 必帶 `X-Tower-Token`（啟動時 `secrets.token_urlsafe(24)`，嵌進 HTML 的 `__TOWER_TOKEN__`），`Origin` 必須是 `http://127.0.0.1:<port>` 或 `http://localhost:<port>`，否則 403；缺 `Origin` 也 403。
- 子程序一律參數陣列，不經 shell。
- 終端位址 regex（GET、POST 共用）：`^(?:(?!\.{1,2}/)[A-Za-z0-9._-]{1,64}/)?t[0-9a-z]{1,8}$`；機器名稱 regex：`^(?!\.{1,2}$)[A-Za-z0-9._-]{1,64}$`。
- 按鍵白名單：`0`～`9`、`up`、`down`、`enter`、`esc`、`tab`；一次 1～10 個。
- 「要你處理」順序：撞檔 → 等你回覆 → 卡住 → 失聯航班；同 kind 依 `age_s` 大到小，`None` 排最後。
- 失聯航班依（機器, repo 根）分組，組內超過 2 筆合併一列。
- 完成欄：落地 86400 秒內的航班在欄內，其餘放 `done_older` 清單（可展開）。
- 卡住只算工作卡 `state == "blocked"`；`vacant`＋`blocked`（`holder_gone`）與 `stale` 不算。
- 只列 agent 終端（`app` 屬 `APP_LETTER`）；一般 shell 不列。
- 單機（machines 只有一台）時不出現機器標籤與「N 機」。
- 畫面文字繁體中文；檔案 I/O 帶 `encoding="utf-8"`。
- agent-ops 版號 minor bump，CHANGELOG 寫「起因：使用者回饋塔台分頁看不出重點、多數人只有一台機器」。

## Review Focus

1. **遠端舊版快照**（沒有 `collision_with`、`landed_at`、`base_state`）：`tower_view` 照常產出，撞檔對象為空清單，落地時間退回 `age_s`。→ Task 3 `test_view_tolerates_old_remote_rows`。
2. **終端在展開前消失或 `hc read` 失敗**：`/api/screen` 回 502＋錯誤文字，前端面板顯示「✗ …」而非空白。→ Task 4 `test_screen_reports_hc_failure`、Task 6 Step 3 的攔截實測。
3. **連按兩次「收掉」**：第二次回 `refused`（找不到航班），不記事件、不回 500。→ Task 1 `test_release_lost_twice`、Task 4 `test_release_maps_exit_codes`。
4. **航班的 repo 根已不存在**：`release-lost` exit 1 附原因，看板回 `refused`。→ Task 1 `test_release_lost_bad_repo`、Task 4 `test_release_maps_exit_codes`。
5. **回覆含中文、引號、換行**：原字串原封不動進 `hc send` 的 argv。→ Task 4 `test_send_passes_text_verbatim`。

---

### Task 1: `tower.py`：落地時間與 `release-lost`

**Files:**
- Modify: `scripts/tower.py`（`cmd_landed` 寫 `landed_at`；新增 `cmd_release_lost` 並在 `build_parser` 註冊）
- Test: `scripts/test_tower.py`

**Interfaces:**
- Produces:
  - 航班檔落地時多 `"landed_at": now_iso()`。
  - CLI `tower.py release-lost --repo <repo 根> --id <航班 id>`：exit 0＝已收掉（stdout 印 `{"released": "<id>"}`、記 `release` 事件）；1＝repo 不存在／不是 git repo、或航班檔不存在（含刪檔時才發現不存在），stderr 一行原因，不記事件；2＝id 不符 `ID_RE`；3＝航班不是 lost（flying 且有心跳，或已 landed）。lost 判定：`state == "lost"`，或 `state == "flying" and is_lost(f, now)`。刪檔用不帶 `missing_ok` 的 `unlink`，`FileNotFoundError` → exit 1。

- [ ] **Step 1: 寫失敗測試**：`test_landed_records_time`（`landed` 後航班檔有 `landed_at`）、`test_release_lost_removes_lost_flight`（心跳過期 → exit 0、檔消失、events 有 `release`）、`test_release_lost_refuses_live_flight`（剛送心跳 → exit 3、檔還在）、`test_release_lost_refuses_landed`（exit 3）、`test_release_lost_twice`（第二次 exit 1、events 只有一筆 `release`）、`test_release_lost_unlink_race`（以 `unittest.mock.patch` 讓 `Path.unlink` 拋 `FileNotFoundError`，模擬讀檔後被外部刪除 → exit 1、不記事件、stdout 無 `released`）、`test_release_lost_bad_repo`（`--repo` 不存在 → exit 1、stderr 含「repo」）、`test_release_lost_bad_id`（`--id ../x` → exit 2）。fixture 沿用 `test_tower.py` 既有造 repo 與航班的 helper。
- [ ] **Step 2: 跑測試確認失敗**：`python3 -m unittest test_tower -k landed_records -k release_lost -v` → FAIL。
- [ ] **Step 3: 實作**：`cmd_release_lost(args) -> int` 以 `tower_dir(args.repo)` 定位，不用會 `sys.exit` 的 `_context`／`_target`。
- [ ] **Step 4: 跑測試確認通過**：同 Step 2 → PASS；`python3 -m unittest test_tower` 全綠。
- [ ] **Step 5: Commit**：`feat(agent-ops): tower.py 記落地時間、release-lost 只收掉確實失聯的航班`

### Task 2: 快照補撞檔對象與落地時間

**Files:**
- Modify: `scripts/board_sources.py`（`_load_flights`、`_flights`）、`scripts/board_merge.py`（`_flight_info`）
- Test: `scripts/test_board.py`（`CollectLocal`、`Merge`；更新 `test_session_match_beats_cwd` 的整 dict 斷言）

**Interfaces:**
- Produces:
  - 快照航班多 `collision_with: list[{"flight": str, "goal": str, "files": list[str]}]`（依 flight id 排序；`collisions` 檔名清單不變）。
  - 快照航班 `landed_at`：檔內有就用；`state == "landed"` 而沒有時，以航班檔 `stat().st_mtime` 轉 ISO 補上。
  - `_flight_info(flight)` 回傳多 `"with": flight.get("collision_with") or []`、`"landed_age_s": int | None`（`landed_at` 距 now 秒數，沒有則 None）、`"repo": str`（航班**來源** repo 根，取自 `_attach_flights` 回傳的 repo 鍵對應的 `root`，不是終端所在專案）。`_flight_info` 改收 `now` 與 `repo` 參數，呼叫端一併傳入。

- [ ] **Step 1: 寫失敗測試**：擴充 `test_two_live_flights_collide_but_landed_does_not`（兩 live 航班互在對方 `collision_with`、`files` 正確、landed 的為 `[]`）；新增 `CollectLocal.test_landed_at_falls_back_to_mtime`（無 `landed_at` 的 landed 航班 → 取檔案 mtime）；新增 `Merge.test_flight_info_carries_partners_and_landed_age`；新增 `Merge.test_flight_repo_is_source_not_terminal_cwd`（航班屬 repo A、以 session 掛在 cwd 為 repo B 的終端 → `flight["repo"]` 為 A 的 root）；`test_session_match_beats_cwd` 預期 dict 補 `"with": []`、`"landed_age_s": None`、`"repo"`。
- [ ] **Step 2: 跑測試確認失敗**：`python3 -m unittest test_board -v 2>&1` 落檔 `.tmp/implement/tower-board-attention/t2-red.txt`，確認上述測試 FAIL。
- [ ] **Step 3: 實作**：`_flights` 在 `hit["kind"] == "path"` 時一併收對象；`_load_flights` 補 mtime。
- [ ] **Step 4: 跑測試確認通過**：`python3 -m unittest test_board` 全綠。
- [ ] **Step 5: Commit**：`feat(agent-ops): 看板航班帶撞檔對象與落地時間`

### Task 3: `tower_view`：要你處理＋三欄

**Files:**
- Modify: `scripts/board_merge.py`（新增 `tower_view`；`_attach_cards` 設 `"blocked"` 前存 `row["base_state"]`；刪 `kpi`）
- Modify: `scripts/board.py`（`state()` 先算 `cards = _guard(...card_board...)` 一次，回傳 `"cards": cards`、`"view"`；移除 `"kpi"`；錯誤備援 body 帶 `EMPTY_VIEW`）
- Test: `scripts/test_board.py`（新 class `TowerView`；刪 `kpi` 相關測試）

**Interfaces:**
- Consumes: `build_machine` 的 machines、`card_board` 的 cards、Task 2 的 `flight["with"]`、`flight["landed_age_s"]`。
- Produces: `tower_view(machines: list[dict], cards: list[dict], now: datetime) -> dict`；`EMPTY_VIEW` 常數放 `board_merge`：

```
{"multi": bool, "machines": int,
 "attention": [Event],
 "columns": {"working": [Card], "idle": [Card], "done": [Card]},
 "done_older": [Card]}
Event = {"key": str, "kind": "collision"|"waiting"|"blocked"|"lost", "title": str, "project": str,
         "machine": str|None, "age_s": int|None, "terminal": str|None,
         "flight": str|None,
         "with": [{"flight", "goal", "files", "terminal": str|None, "machine": str|None}],  # collision
         "card": str|None, "reason": str,                  # blocked
         "repo": str|None, "lost": [{"id": str, "goal": str}]}   # lost
Card  = {"title", "project", "machine", "app", "age_s", "terminal", "state",
         "turn_done": bool, "collision": bool, "flight": str|None, "card": str|None,
         "progress": dict|None, "subs": [Card]}
```

歸屬規則（每個終端列與每個航班只決定一次）：
1. **終端列**（`kind == "terminal"`、`app != ""`）：有效狀態＝`base_state` 或 `state`。`waiting` → 只產生 waiting 事件、不進欄；`working` → working 欄；`idle`／`done` → idle 欄（`done` 標 `turn_done`）；其他（如舊資料的 `blocked`、`lost`）→ idle 欄。終端列掛的航班不另成卡，不論航班 flying 或 landed。
2. **航班列**（`kind == "flight"`，即沒有終端的航班）：`flying` → working 欄；`landed` → `landed_age_s`（沒有則 `age_s`）< 86400 進 done，否則進 `done_older`；`lost` → 只產生 lost 事件。
3. **子列**：進父卡 `subs`（遞迴同樣格式），不單獨成卡、不影響父列歸屬。
4. **撞檔事件**：每個 `flight["collision"]` 為真的航班一筆，`terminal` 取所在列或最近祖先列的終端；所在列的卡（含子卡）`collision=True`。與 waiting 並存時兩筆事件都出。`with` 的每個對象補 `terminal`、`machine`：先對**所有列**（含 waiting 終端、子列、孤兒航班列）建索引 `(machine, flight["repo"], flight id) → 終端`，以同機同 repo 查對方 id，查不到為 None。
5. **lost 事件**：所有 `flight["state"] == "lost"` 的航班（含掛在終端列上的），依（machine, `flight["repo"]`）分組，事件 `repo` 取 `flight["repo"]`、`project` 取該 repo 名稱。
6. **blocked 事件**：每張 `state == "blocked"` 的卡一筆，`reason=blocked_reason or ""`，`terminal` 取卡的 `terminal_row`。
7. **事件鍵 `key`**（全清單唯一）：collision `f"collision:{machine}:{repo}:{flight}"`；waiting `f"waiting:{terminal}"`；blocked `f"blocked:{machine}:{card}"`；lost `f"lost:{machine}:{repo}:{','.join(sorted(ids))}"`（machine 本機為空字串）。
8. **欄內排序**：跨所有機器合併後依 `(project, -(age_s or 0))` 排序，同專案相鄰。

- [ ] **Step 1: 寫失敗測試（`TowerView`）**：
  - `test_ac02_mixed_fixture`：一個 waiting 終端、一個 working 終端掛撞檔航班、一張 blocked 卡（卡主 working）、專案 A 3 個 lost、專案 B 1 個 lost → `[e["kind"] for e in attention] == ["collision","waiting","blocked","lost","lost"]`；A 那筆 `title == "3 個航班失聯"`、`len(lost) == 3`；waiting 終端不在任何欄；撞檔終端在 working 欄且 `collision`；卡主在 working 欄。
  - `test_two_lost_not_merged`（同組 2 筆 → 2 事件）、`test_lost_grouped_by_repo_root`（同名不同 root 不合併）。
  - `test_waiting_with_collision_two_events`（同一終端 → 兩筆事件、不在欄）。
  - `test_terminal_with_landed_flight_stays_in_column`（working 終端掛 landed 航班 → 只在 working 欄，done 欄沒有它）。
  - `test_sub_flight_collision_uses_parent_terminal`、`test_collision_partner_terminal_includes_waiting`（A working、B waiting 互撞 → A 事件的 `with[0]["terminal"]` 為 B 的終端）。
  - `test_lost_on_terminal_uses_flight_repo`（lost 航班屬 repo A、掛在 cwd 為 B 的終端 → 事件 `repo` 為 A）。
  - `test_event_keys_unique`（同一終端持有兩張 blocked 卡、兩個撞檔航班共用祖先終端、兩台機器有同 id 的 lost 航班 → 所有 `key` 互異）。
  - `test_columns_group_projects_across_machines`（本機 A、B，遠端 A → working 欄順序 A、A、B）。
  - `test_vacant_blocked_and_stale_cards_excluded`。
  - `test_done_column_24h`（`landed_age_s` 86399 在 done、86400 在 `done_older`）。
  - `test_age_none_sorts_last`、`test_shell_terminal_hidden`、`test_turn_done_goes_idle`、`test_multi_flag`（1 台 False、2 台 True 且 `machines == 2`）。
  - `test_view_tolerates_old_remote_rows`（flight 沒有 `with`／`landed_age_s`、列沒有 `base_state` → 不丟例外）。
  - `test_state_has_view_not_kpi`（`b.state(...)` 有 `"view"`、無 `"kpi"`）。
- [ ] **Step 2: 跑測試確認失敗**：`python3 -m unittest test_board.TowerView -v` → FAIL（AttributeError: tower_view）。
- [ ] **Step 3: 實作**。
- [ ] **Step 4: 跑測試確認通過**：`python3 -m unittest test_board` 全綠。
- [ ] **Step 5: Commit**：`feat(agent-ops): 塔台 view：要你處理與三欄`

### Task 4: 動作端點與 token

**Files:**
- Modify: `scripts/board.py`（`Handler.parse_request` 放行 POST、`do_GET` 加 `/api/screen` 與 token 置換、新增 `do_POST`；`make_server` 產 token 與 `release_lock`；`Handler` docstring 與 argparse description 改掉「唯讀」）
- Modify: `scripts/board.html`（只加 `const TOKEN = '__TOWER_TOKEN__';`）
- Test: `scripts/test_board.py`（`Board` 擴充；`request` helper 加 `body`、`headers` 參數，HTTPError 時回傳錯誤 body）

**Interfaces:**
- Consumes: Task 1 CLI；runner `run(argv) -> (code, stdout, stderr)`。
- Produces:
  - `server.token: str`；`GET /` 的 HTML 中 `__TOWER_TOKEN__` 換成 token。
  - `GET /api/screen?terminal=<addr>` → 200 `{"lines": list[str]}`（`hc read <addr> --json` 的 `text`，行尾去空白、連續空行壓成一行，取最後 30 行）；位址不合 → 400 `{"error"}`；hc 非 0 → 502 `{"error": stderr 或 stdout 首行}`。不需 token。
  - `POST /api/send` `{"terminal", "text"}` → `["hc","send",addr,text]`；text 1～4000 字、不含 `\x00`。
  - `POST /api/keys` `{"terminal", "keys"}` → `["hc","keys",addr,*keys]`。
  - `POST /api/release` `{"machine": str|None, "repo": str, "ids": list[str]}`（ids 1～200、皆符 `ID_RE`）→ 200 `{"released": [id], "refused": [{"id", "reason"}]}`。本機 argv `[sys.executable, TOWER, "release-lost", "--repo", repo, "--id", id]`；遠端 `["hc","exec","--on",machine,"--",python,REMOTE_TOWER,"release-lost","--repo",repo,"--id",id]`，`python` 先試 `python`，只有 exit 127 或 9009（找不到直譯器）才改試 `python3`。`REMOTE_TOWER = REMOTE_BOARD` 同目錄的 `tower.py`。exit 0 → released；1／3 → refused（reason＝stderr 首行）；2 或其他 → refused（reason＝`f"exit {code}"`）。整個 release 在 `server.release_lock` 內序列執行。
  - send／keys 成功 200 `{"ok": true}`、hc 失敗 502；驗證不過 400；token／Origin 不符 403；body 非 JSON、> 65536 bytes、未知路徑 → 400／404。

- [ ] **Step 1: 寫失敗測試**：`test_html_has_token`；`test_post_requires_token`（無 token、錯 token、錯 Origin、缺 Origin → 403，runner 未被呼叫）；`test_post_rejects_bad_host`（403）；`test_send_passes_text_verbatim`（`'選 2，"對"\n第二行'` → argv 完全相等）；`test_keys_whitelist`（`["1"]` 過；`["ctrl+c"]`、11 鍵 → 400）；`test_bad_terminal_address`（`"t1;rm"`、`"../t1"`、`"./t1"`、`"a/b/t1"` → 400，GET 與 POST 都驗）；`test_bad_body`（非 JSON、超長、未知路徑）；`test_screen_packs_blank_lines`；`test_screen_reports_hc_failure`（runner code 1 → 502 且 body 有 error）；`test_release_local_and_remote_argv`；`test_release_python3_fallback_only_on_127`（127 → 試 python3；exit 3 → 不重試）；`test_release_maps_exit_codes`（0／1／3 分別進 released／refused／refused，reason 帶 stderr）；`test_release_rejects_bad_ids`（`../x`、201 個 → 400）；改寫 `test_server_routes`（POST 無 token 403；PUT／DELETE／HEAD／OPTIONS／BREW 仍 405）。
- [ ] **Step 2: 跑測試確認失敗**：`python3 -m unittest test_board.Board -v` → 新測試 FAIL。
- [ ] **Step 3: 實作**：token 比對用 `hmac.compare_digest`；驗證全過才呼叫 runner。
- [ ] **Step 4: 跑測試確認通過**：`python3 -m unittest test_board` 全綠。
- [ ] **Step 5: Commit**：`feat(agent-ops): 看板動作端點（讀畫面、回覆、按鍵、收掉失聯航班）與 token`

### Task 5: 前端：要你處理、三欄、收合

**Files:**
- Modify: `scripts/board.html`
- Create: `scripts/fixtures/view-multi.json`、`scripts/fixtures/view-single.json`（`/api/state` 樣本，供前端實測攔截用；由 Task 3 的 `tower_view` 對測試資料產生後存檔，機器名用 `work-pc`）
- Test: `scripts/test_board.py`（`test_html_served` 改斷言 `id="attn"`、`id="cols"`、無 `id="kpis"`；新增 `test_fixtures_match_view_schema`：兩個 fixture 的 `view` 鍵與 `EMPTY_VIEW` 相同）

**Interfaces:**
- Consumes: `view`、`cards`、`waits`、`schedules`。
- Produces（Task 6 使用）：`api(path, body) -> Promise<{ok: boolean, data}>`；事件列 `.ai[data-kind][data-terminal]`；欄卡 `.sc[data-terminal]`（子卡也有）；`renderAttention(view)`（Task 6 改為鍵值比對更新）、`renderColumns(view)`。

- [ ] **Step 1: 改 `test_html_served`、加 `test_fixtures_match_view_schema`**，跑 → FAIL。
- [ ] **Step 2: 刪舊版塔台**：移除 `#kpis`、`KPIS`、`machineNode`、`projectNode`、`worktreeNode`、`alertTags`、`#board` 的機器 grid 與 `--others`；`#mc` 改成「[N 機 · ]M 專案 · K 終端」（`multi` 為假不顯示 N 機）。
- [ ] **Step 3: 要你處理**：`#attn` 標題「N 要你處理」（N＝事件數）；空時「✓ 目前沒有要你處理的事」且加 class `clear`（中性邊框）。事件列：原因標籤（撞檔／等你回覆／卡住／失聯航班）、標題、`專案 · 機器(multi 時) · 明細`（撞檔：「與 #<id> 同改 <檔名>」；失聯：航班目標以「、」串）、經過時間、動作按鈕（看衝突／回覆／看卡／收掉或一次收掉，Task 6 接上行為）。
- [ ] **Step 4: 三欄**：`#cols` 三欄「運行／閒置／完成（24h）」各帶件數；卡片含標題、時間、標籤（專案色＝專案名 FNV-1a 雜湊取 HSL 色相、`multi` 時機器、Claude／Codex／agy／pi、✈ 航班、卡、⚠ 撞檔、`turn_done` 時「回合結束」）、進度（沿用 `progressLine`）、working 掃描條；完成欄底「＋ 更早落地 N 筆」點擊展開 `done_older`（展開狀態只存記憶體）。
- [ ] **Step 5: 收合**：`#attn` 與三欄標題可點擊收合，集合存 `localStorage['tower-folded']`；子卡預設收成「▸ N 個子航班 · 含 M 撞檔」（M 為 0 不顯示），展開集合 `openSubs` 只存記憶體。
- [ ] **Step 6: 跳到終端相容**：`jumpTo(terminal)` 改找 `#cols .sc[data-terminal]` 或 `#attn .ai[data-terminal]`；目標在收合的子卡內時先把父卡加入 `openSubs` 重畫再捲動；在收合的欄內時先展開該欄。
- [ ] **Step 7: 底部摘要** `#footer`：「工作卡：N 張空缺可接手 →」（連到 `#cards`）、「等外部：N →」、「排程：全部正常／N 項異常」。
- [ ] **Step 8: 單元測試通過**：`python3 -m unittest test_board` 全綠。
- [ ] **Step 9: 前端實測**（背景跑 `python3 board.py --no-open --port 8790`，Playwright 以 `page.route('**/api/state', …)` 回 fixture）：
  - `view-single.json`：頁面沒有機器標籤、`#mc` 無「機」字（AC-01 前半）。
  - `view-multi.json`：遠端卡片有「work-pc」標籤、`#mc` 有「2 機」（AC-01 後半）。
  - 點「運行」標題 → 重新整理 → 仍收合（AC-03）。
  - 有 2 子航班（1 撞檔）的父卡顯示「▸ 2 個子航班 · 含 1 撞檔」、子卡未展開（AC-03）。
  - 從工作卡分頁對收合子卡的終端「跳到終端」→ 子卡展開並閃示。
  - console 無 error。截圖存 `.tmp/implement/tower-board-attention/`，回報列出。結束停看板、關 Playwright。
- [ ] **Step 10: Commit**：`feat(agent-ops): 塔台分頁改為要你處理＋三欄`

### Task 6: 前端：回覆面板、看衝突、看卡、收掉失聯

**Files:**
- Modify: `scripts/board.html`

**Interfaces:**
- Consumes: Task 4 端點、Task 5 的 `api()`、`renderAttention`、事件 DOM。

- [ ] **Step 1: 事件列改為鍵值比對更新**：`renderAttention` 不再整批 `replaceChildren`；每列以事件的 `key`（後端保證唯一）存在 `rows: Map<key, HTMLElement>`。每輪：既有鍵的節點更新文字子節點、`data-terminal`（無終端時移除該屬性），並把最新事件物件存回節點（`node.event = e`），所有動作按鈕在點擊當下讀 `node.event`，不閉包建列時的事件；面板與輸入節點不動；新鍵建節點；消失的鍵移除節點（例外見 Step 2）；重排時**含 `document.activeElement` 的列與保留草稿的列不搬動**，以它為錨點把其他列 `insertBefore`／`after` 到正確相對位置；順序沒變就不動 DOM。標題件數與空狀態（「✓ 目前沒有要你處理的事」＋`clear`）一律以畫面上實際顯示的列數（含保留草稿列）判定。回覆面板是事件列節點的子節點，因此跟著列一起保留，草稿、焦點、輸入法組字與按鈕都不受輪詢影響。
- [ ] **Step 2: 回覆面板**：按「回覆」在該列內建立面板（每列最多一個），面板含 `.screen`、選項數字按鈕（偵測 `/^[\s❯›>]*(\d)[.)] /gm`，送 `/api/keys`）、固定 ↑ ↓ Enter Esc、輸入框＋「送出」（Enter 同效，送 `/api/send`，成功後清空輸入框）、「收起」（移除面板、丟棄草稿）、「複製 attach 指令」（`copy('hc attach ' + terminal)`）、訊息區（「✓ 已送出「…」」／「✗ <error>」）。面板開著時每 2 秒 `GET /api/screen` 只更新 `.screen` 與選項按鈕；失敗時 `.screen` 顯示「✗ <error>」。該 waiting 事件從 `view` 消失時：面板輸入框有字 → 列保留在原位置，列標題加「已不在等你」；輸入框沒字 → 照常移除該列。
- [ ] **Step 3: 看衝突**：沿用 `#modal`，列撞到的檔案與雙方（id、目標、機器、終端）；雙方終端直接取事件本身的 `terminal` 與 `with[].terminal`／`with[].machine`（後端已涵蓋 waiting 與子列），前端不另查；有終端的一方給「回覆」：該終端有 waiting 事件 → 關 modal、展開該列面板；否則在 modal 內建立同款面板；沒終端顯示「無終端」。
- [ ] **Step 4: 看卡**：切到 `#cards` 並開該卡 modal（沿用工作卡分頁開卡的既有函式）。
- [ ] **Step 5: 收掉失聯**：按鈕後在該列下方展開頁內確認列（列出航班目標，「確認收掉」／「取消」），確認一次後把 `ids` 每 200 筆切一批依序 `POST /api/release`（`machine`、`repo` 取自事件），彙總所有批次後顯示「已收掉 N 筆」與每筆 refused 原因；某批 HTTP 失敗時停止後續批次並顯示已完成的部分。
- [ ] **Step 6: 實測 AC-04、AC-06、Review Focus 2**：
  - AC-04：`agent-dispatch` 的 `mux.py spawn --name tower-demo-claude --kind claude --cwd <scratch 目錄，需已受信任> -- --model haiku --effort low`，`mux.py send --text` 要它照 spec AC-04 步驟 1 問三題。看板中依序：數字「2」→ ↓＋Enter → 打字「塔台測試」Enter。每步確認看板出現「✓ 已送出」，並以 `hc read <id>` 確認答案、截圖；第三題若沒進要你處理，記為發現。
  - AC-06：在 scratch git repo 以 `tower.py takeoff` 建航班，改其 `beat` 為 2 小時前；看板要從 scratch repo 啟動才會蒐集到它（`state()` 以 `os.getcwd()` 補蒐集目錄）：`(cd <scratch repo> && python3 <repo 根>/plugins/agent-ops/skills/tower/scripts/board.py --no-open --port 8791)`；先以 `curl /api/state` 確認失聯事件存在 → 收掉並確認 → 回應 `released` 含該 id → 下一輪 `/api/state` 的 `view.attention` 不含該 id。
  - AC-05 端到端：`curl` 對 `/api/send` 不帶 token → 403。
  - Review Focus 2：Playwright 攔截 `/api/screen` 回 502 → 面板顯示「✗」訊息。
  - 面板生命週期（Playwright 攔截 `/api/state` 回可切換的 fixture、攔截 `/api/send` 計數並回 200）：輸入框打「草稿」並保持聚焦，等 3 輪輪詢 → 值仍是「草稿」、`document.activeElement` 仍是該輸入框；保持聚焦跨一輪輪詢後用滑鼠點「送出」→ `/api/send` 恰好 1 次、輸入框清空；再打「草稿」後把該終端改成 working 的 fixture → 該列仍在、標「已不在等你」；清空輸入框再等一輪 → 該列移除；另開一個面板按「收起」→ 面板移除。另測：(c) 撞檔事件同 `key`、終端由 `t1` 變為 `null` → 該列不再有 `data-terminal`、`jumpTo('t1')` 不命中它、點「看衝突」顯示「無終端」；(a) 有 3 筆事件、在第 2 筆面板輸入並保持聚焦時，fixture 讓第 1 筆消失、新增一筆排在最前 → 焦點與草稿仍在、其他列順序正確；(b) 唯一一筆 waiting 消失但有草稿 → 標題為「1 要你處理」、不顯示空狀態；清空後 → 顯示「✓ 目前沒有要你處理的事」。
  - 收尾：`mux.py close`、停看板、關 Playwright、刪 scratch repo；回報列出清掉的項目。
- [ ] **Step 7: Commit**：`feat(agent-ops): 看板內回覆終端、看衝突、看卡與收掉失聯航班`

### Task 7: 文件、版號、全套驗證

**Files:**
- Modify: `plugins/agent-ops/skills/tower/SKILL.md`（「純看」那條與 `:101` 附近「只讀」敘述改寫：可直接回覆終端、收掉失聯航班；防護為 token＋Origin＋Host＋固定動作；塔台分頁描述改為要你處理＋三欄）
- Modify: `plugins/agent-ops/CHANGELOG.md`、`plugins/agent-ops/.claude-plugin/plugin.json`、`.claude-plugin/marketplace.json`、`README.md`（用 `release-plugin` skill 同步 minor bump）
- Modify: `plugins/agent-ops/README.md`（有塔台看板描述就同步）

- [ ] **Step 1: 改文件與版號**；`grep -n "唯讀\|只讀\|純看" plugins/agent-ops/skills/tower/SKILL.md plugins/agent-ops/README.md plugins/agent-ops/skills/tower/scripts/board.py` 確認沒有過時敘述；`SKILL.md` ≤ 300 行。
- [ ] **Step 2: 驗證**：`python3 scripts/ci/validate.py > .tmp/implement/tower-board-attention/validate.txt 2>&1` exit 0；`scripts/ci/run-tests.sh > .tmp/implement/tower-board-attention/run-tests.txt 2>&1` exit 0。
- [ ] **Step 3: Commit**：`docs(agent-ops): 塔台看板改版說明與版號`

### Task 8: 驗收對照與回填

- [ ] 照 lifecycle plugin 的 `skills/implement/references/after.md` 做（本 repo 內為 `plugins/lifecycle/skills/implement/references/after.md`；設計文件見上方 **Spec** 欄）。
