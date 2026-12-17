# 塔台看板排程分頁 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 塔台看板新增唯讀「排程」分頁，列出本機 launchd（`com.plugharbor.*`）與 Orca automations 的規則、下次／上次執行與結果，失敗＋逾期數標在分頁鈕。

**Architecture:** 新模組 `board_schedules.py` 負責兩個來源的讀取與狀態判定（純函式＋可注入的 runner／路徑／時間）；launchd 每次 `/api/state` 即時讀，Orca 由背景執行緒每 30 秒抓一次存進共用 dict。`board.py` 的 `state()` 多回 `schedules` 鍵，`board.html` 加 `#schedules` 分頁。

**Tech Stack:** Python 3 標準庫（`plistlib`、`threading`、`unittest`），單頁原生 JS／CSS。

**Spec:** `docs/superpowers/specs/2026-12-17-tower-schedule-tab-design.md`

## Global Constraints

- 只看不寫：新增的排程來源只准呼叫 `launchctl print gui/<uid>/<label>`、`orca automations list --json`、`orca automations runs --limit 50 --json`（既有的 `herdr-app`、`hc` 呼叫不受此限、不得改動）。
- 提交切法：repo 規定改 `skills/` 要與 CHANGELOG、版號在同一個 commit。Task 1～3 只跑測試、不 commit；Task 4 一次提交全部改動並 bump 0.63.0。
- launchd 只讀 `~/Library/LaunchAgents/com.plugharbor.*.plist`；非 macOS（`sys.platform != "darwin"`）該來源狀態 `unsupported`，畫面「此平台不支援」。
- Orca 背景每 30 秒一次；未連線／未安裝不進 `errors[]`。
- 逾期寬限 15 分鐘。
- 測試 fixture 只用假路徑（`/Users/example/...`）、假 label，不得出現個人路徑或主機名（validate.py 外洩檢查）。
- 指令一律經 `board_sources.run`（Runner 型別 `Callable[[list[str]], tuple[int, str, str]]`），測試用 `fake()` 注入。

## Review Focus

- launchd plist 的 `StartCalendarInterval` 缺 `Hour` 或 `Minute`（萬用）→ 不得崩潰，規則顯示原始設定、不算下次與逾期（Task 1 `test_wildcard_calendar_is_not_guessed`）。
- 從沒跑過（無 log 檔）→ 不判逾期、上次執行空白（Task 1 `test_no_log_is_not_overdue`）。
- `last exit code = (never exited)` → `exit_code` 為 None、不算失敗（Task 1 `test_never_exited`）。
- plist 損毀或讀不到 → 跳過該檔並在來源訊息註明，其餘照列（Task 1 `test_broken_plist_skipped`）。
- Orca 回非 JSON 或逾時 → 來源 `unavailable`，看板其他分頁照常（Task 2 `test_orca_garbage_output`、Task 3 `test_state_survives_schedule_failure`）。

---

### Task 1: launchd 來源與狀態判定

**Files:**
- Create: `plugins/agent-ops/skills/tower/scripts/board_schedules.py`
- Test: `plugins/agent-ops/skills/tower/scripts/test_board_schedules.py`（unittest，結尾 `unittest.main()`，CI 以 `python <檔>` 跑；`fake()` 照 `test_board.py` 寫一份）

**Interfaces:**
- Produces:
  - `GRACE = timedelta(minutes=15)`
  - `describe_rule(plist: dict) -> str`
  - `next_and_prev(plist: dict, now: datetime) -> tuple[datetime | None, datetime | None]`（now 為帶時區的本地時間；回傳同時區）
  - `parse_launchctl(code: int, out: str) -> dict`：`{"loaded": bool, "running": bool, "exit_code": int | None, "runs": int | None}`
  - `launchd_items(run: Runner, now: datetime, agents_dir: Path | None = None, platform: str = sys.platform, uid: int | None = None) -> tuple[dict, list[dict]]`：第一個是來源狀態 `{"source": "launchd", "status": "ok" | "unsupported", "message": str}`，第二個是項目清單
  - 項目 dict 欄位（Task 2、4 共用）：`source`、`id`、`name`、`rule`、`next_run`（ISO 或 None）、`last_run`（ISO 或 None）、`exit_code`、`state`（`failed`｜`overdue`｜`running`｜`ok`｜`unloaded`）、`repo`（路徑或 None）、`copy`（點列要複製的字串）
  - `sort_items(items: list[dict]) -> list[dict]`：`failed`、`overdue` 在前，其餘依 `next_run`（None 最後）

- [ ] **Step 1: 寫失敗的測試**

`describe_rule`：
- `{"StartCalendarInterval": {"Hour": 21, "Minute": 0}}` → `"每天 21:00"`
- Weekday 1–5 各一筆 08:30 → `"平日 08:30"`
- `[{"Weekday": 1, "Hour": 9, "Minute": 0}, {"Weekday": 3, "Hour": 9, "Minute": 0}]` → `"週一、週三 09:00"`；Weekday 0 與 7 都是「週日」
- `{"Day": 1, "Hour": 9, "Minute": 0}` → `"每月 1 日 09:00"`
- `{"StartInterval": 3600}` → `"每 1 小時"`；`900` → `"每 15 分鐘"`
- 兩者都沒有 → `"非排程"`
- `test_wildcard_calendar_is_not_guessed`：`{"Hour": 9}` → 規則含 `Hour=9`，`next_and_prev` 回 `(None, None)`

`next_and_prev`（now＝週三 2026-12-16 10:00 +08:00）：
- 每天 21:00 → next 12-16 21:00，prev 12-15 21:00
- 平日 08:30 → next 12-17 08:30，prev 12-16 08:30
- now 週五 2026-12-18 22:00，平日 08:30 → next 12-21（週一）08:30
- StartInterval 3600 → `(None, None)`（間隔型由逾期邏輯另算）

`parse_launchctl`：
- 含 `state = running`、`last exit code = 1`、`runs = 3` → `{"loaded": True, "running": True, "exit_code": 1, "runs": 3}`；只看第一個 `state =` 行（巢狀區塊也有 `state = active`）
- `test_never_exited`：`last exit code = (never exited)` → `exit_code` None
- 結束碼 113（找不到 service）→ `loaded` False

`launchd_items`（tmp 目錄放假 plist，stdout log 寫入內容並以 `os.utime` 設 mtime，repo 以建 `.git` 目錄模擬；上次執行只認有內容的 `StandardOutPath`，見設計文件）：
- 上次結束碼 1 → `failed`
- 每天 21:00，now 今天 10:00：log mtime 前天 21:01 → `overdue`；昨天 21:01 → `ok`；prev 在 now 前 10 分鐘且 log 早於 prev → 仍 `ok`（寬限）
- StartInterval 3600：log mtime 1 小時 20 分前 → `overdue`；50 分前 → `ok`
- `test_no_log_is_not_overdue`：沒有 log 檔 → `last_run` None、`ok`
- 未載入 → `unloaded`；running → `running`
- 非 `com.plugharbor.` 開頭的 plist 不列
- `repo`：`WorkingDirectory`，沒有就用 log 路徑，往上找第一個含 `.git` 的目錄；都沒有 → None
- `copy`：存在的 stdout，否則存在的 stderr，否則 plist 路徑
- `test_stderr_only_gives_no_last_run`、`test_empty_stdout_gives_no_last_run`：只有 stderr（0 bytes、mtime 很舊）或 stdout 為空 → `last_run` None、`ok`
- `test_broken_plist_skipped`：一壞一好 → 只列好的，來源 `message` 含壞檔名；另以 `patch` 讓讀檔丟 `OSError`，結果相同
- 萬用 calendar 與 `(never exited)` 經 `launchd_items` 驗：前者 `next_run` None、不判逾期；後者 `state == "ok"`
- `platform="linux"` → `({"source": "launchd", "status": "unsupported", ...}, [])`，且沒呼叫 runner

`sort_items`：failed、overdue、ok（next 早）、ok（next 晚）、ok（next None）。

- [ ] **Step 2: 跑測試確認失敗**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board_schedules.py`
Expected: FAIL（`ModuleNotFoundError: board_schedules`）

- [ ] **Step 3: 實作上述函式**

狀態優先序：未載入 → `unloaded`；running → `running`；`exit_code` 非 0 且非 None → `failed`；逾期 → `overdue`；其餘 `ok`。
逾期：calendar 型＝`prev`、`last_run` 都存在、`last_run < prev` 且 `now - prev > GRACE`；interval 型＝`last_run` 存在且 `now - last_run > StartInterval + GRACE`。
`next_and_prev`：逐日掃 now 前後各 366 天（本地日期），每筆 entry 比對 `Month`／`Day`／`Weekday`（7 視同 0，用 `isoweekday() % 7`），符合就產生當日 `Hour:Minute`；取大於 now 的最小值與小於等於 now 的最大值。任一 entry 缺 `Hour` 或 `Minute` 整份回 `(None, None)`。
`uid` 預設 `os.getuid()`；`agents_dir` 預設 `Path.home() / "Library/LaunchAgents"`。

- [ ] **Step 4: 跑測試確認通過**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board_schedules.py`
Expected: OK


### Task 2: Orca 來源與背景輪詢

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/board_schedules.py`
- Test: `plugins/agent-ops/skills/tower/scripts/test_board_schedules.py`

**Interfaces:**
- Consumes: Task 1 的項目 dict 欄位
- Produces:
  - `ORCA_INTERVAL_S = 30`
  - `orca_fetch(run: Runner) -> dict`：`{"source": "orca", "status": "ok" | "unavailable" | "not_installed", "message": str, "fetched_at": ISO, "items": list[dict]}`
  - `class OrcaPoller(threading.Thread)`：`__init__(self, run: Runner, store: dict, interval: float = ORCA_INTERVAL_S, tick: float = 0.5)`、`stop()`；daemon；每 interval 秒把 `orca_fetch` 結果整份換進 `store["orca"]`（模組內 `_ORCA_LOCK` 保護）；例外不讓執行緒死
  - `read_orca(store: dict) -> dict | None`：加鎖取 `store.get("orca")`

- [ ] **Step 1: 取得真實 Orca JSON 當 fixture**

設計文件標 ⚠️：Orca 成功輸出的欄位名未實查。`orca open` 等 runtime 起來，跑 `orca automations list --json` 與 `orca automations runs --limit 50 --json` 存到 scratchpad。沒有任何 automation 時，建一個假排程取樣（`orca automations create --name tower-fixture --trigger daily --time 09:00 ...`，`orca automations run` 跑一次取 runs，抓完 `orca automations remove` 刪掉；這是本機 Orca 上的暫時寫入，開發取樣用，看板本身不做）。兩份輸出改成假 id、假名稱、假路徑後存為測試常數，並記下欄位對應：id、名稱、規則文字、下次執行、repo、最近一次 run 的狀態與時間。`orca open` 起不來就停下回報，不要猜欄位。

- [ ] **Step 2: 寫失敗的測試**

- 成功：fixture → `status == "ok"`，項目 `source == "orca"`、`copy == "orca automations show <id>"`、`name`／`rule`／`next_run`／`repo` 依 Step 1 對應；最近一次 run 失敗 → `failed`、執行中 → `running`、其餘 `ok`（Orca 不判逾期）
- 未連線：`(1, '{"ok": false, "error": {"code": "runtime_unavailable"}}', "")` → `unavailable`、`message == "Orca 未連線"`、items 空
- 未安裝：結束碼 127 → `not_installed`、`message == "未安裝 Orca"`
- `test_orca_garbage_output`：stdout 非 JSON，或結束碼 124 → `unavailable`，message 含原因
- `runs` 指令失敗、`list` 成功 → 項目照列、`last_run` None、`ok`
- 輪詢：照 `test_board.py` 的 `Poller` 類別寫法（`tick=0.01`、`wait()`）驗「啟動立即抓一次」「interval 內不重抓」「runner 丟例外後執行緒仍活著、下輪恢復」

- [ ] **Step 3: 跑測試確認失敗**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board_schedules.py`
Expected: FAIL（`orca_fetch` 未定義）

- [ ] **Step 4: 實作 `orca_fetch`、`OrcaPoller`、`read_orca`**

`runs` 取每個 automation 最新一筆。

- [ ] **Step 5: 跑測試確認通過**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board_schedules.py`
Expected: OK


### Task 3: `/api/state` 帶排程

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/board.py`（`state()`、`Handler.do_GET`、`make_server`、`main`）
- Test: `plugins/agent-ops/skills/tower/scripts/test_board.py`（`Board` 類別）

**Interfaces:**
- Consumes: `launchd_items`、`read_orca`、`sort_items`、`OrcaPoller`
- Produces: `state(run, now, cache, remotes, orca_store: dict | None = None)` 多回一鍵
  `"schedules": {"sources": [launchd 來源, orca 來源], "items": [...], "alert": int}`。來源 dict 欄位一律 `source`、`status`、`message`、`fetched_at`（launchd 為 None）；orca 來源＝`orca_fetch` 結果去掉 `items`，尚未抓到第一次時為 `{"source": "orca", "status": "pending", "message": "讀取中", "fetched_at": None}`。`alert`＝`state` 為 `failed` 或 `overdue` 的項目數。
  - `make_server(port, run, cache, remotes, orca_store: dict | None = None)`；`Handler.do_GET` 呼叫 `state(..., server.orca_store)`。`main` 建的同一份 `orca_store` 傳給 `OrcaPoller` 與 `make_server`。`state()` 只讀 store，不呼叫 orca。

- [ ] **Step 1: 寫失敗的測試**

- `test_state_includes_schedules`：`patch("board_schedules.launchd_items", ...)` 回一筆 failed、`orca_store={"orca": {...一筆 ok...}}` → `schedules["alert"] == 1`、items 兩筆且 failed 在前
- `test_state_survives_schedule_failure`：`launchd_items` 丟例外 → `machines`／`cards` 照常，`errors` 含「排程讀取」，`schedules["items"] == []`
- `test_orca_unavailable_not_in_errors`：store 內 orca 為 `unavailable`（Orca 未連線）→ launchd 項目照列、`errors` 沒有含「Orca」的字串
- `test_state_does_not_wait_for_orca`：`OrcaPoller` 的 runner 阻塞在 `threading.Event` 上（未放行），此時呼叫 `state()` 在 1 秒內回傳，orca 來源為 `pending`，`machines`／`cards`／launchd 項目正常
- `test_http_serves_orca_store`：照 `Board` 類別既有 HTTP 測試寫法起 `make_server(..., orca_store={"orca": <一筆 ok 的 orca_fetch 結果>})`，GET `/api/state` 的 orca 來源 `status == "ok"` 且 `fetched_at` 非空、items 含該筆
- `do_GET` 例外分支的 JSON 含 `"schedules": {"sources": [], "items": [], "alert": 0}`
- 傳給 `launchd_items` 的 now 是本地時區（`now.astimezone()`）

- [ ] **Step 2: 跑測試確認失敗**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board.py`
Expected: FAIL（`KeyError: 'schedules'`）

- [ ] **Step 3: 實作**

`state()` 末端以既有 `_guard(errors, "排程讀取", ...)` 包住組裝；`main` 的 `finally` 裡 `OrcaPoller.stop()`。`--snapshot` 不帶排程。

- [ ] **Step 4: 跑兩份測試確認通過**

Run: `python3 plugins/agent-ops/skills/tower/scripts/test_board.py`，再跑 `python3 plugins/agent-ops/skills/tower/scripts/test_board_schedules.py`
Expected: 兩份都 OK


### Task 4: 排程分頁畫面、文件、發版

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/board.html`
- Modify: `plugins/agent-ops/skills/tower/SKILL.md`（「看板」小節第一段補「與『排程』分頁（本機 launchd、Orca 的排程與失敗／逾期）」，不加新段落）
- Modify: `plugins/agent-ops/CHANGELOG.md`、`plugin.json`、`.claude-plugin/marketplace.json`、根 `README.md`（用 `release-plugin` skill，0.62.0 → 0.63.0）

**Interfaces:**
- Consumes: `/api/state` 的 `schedules`（Task 3）

- [ ] **Step 1: 實作分頁**

- `#tabs` 加 `<button data-tab="#schedules">排程</button>`；按鈕內 `<span class="badge">` 顯示 `schedules.alert`，0 隱藏。
- `showTab()` 改成依 hash 設 body class（`cards`／`schedules`／無），CSS 比照 line 133 的規則隱藏其他區塊；離開工作卡分頁照舊 `closeModal(false)`。
- 新 `<section id="schedulesView">`：頂部每個來源一個狀態標籤（`unsupported`→「launchd：此平台不支援」、`unavailable`／`not_installed`→ 來源 message、`pending`→「Orca：讀取中」、Orca ok 時附資料時間「Ns 前」）；下方表格欄位依序：來源、名稱、規則、下次執行（本地 `MM-DD HH:MM`＋相對時間）、上次執行（相對時間，空白顯示「—」）、結果、repo（取最後一段目錄名）。
- 結果標籤與色：失敗（附結束碼）／逾期 `--bad`、執行中 `--work`、未載入 `--idle`、正常 `--done`。
- 點一列呼叫既有 `copy(item.copy)`；沒有項目時顯示「沒有排程」。

- [ ] **Step 2: 手動驗收（本機）**

背景執行 `python3 plugins/agent-ops/skills/tower/scripts/board.py --no-open`，用瀏覽器開印出網址加 `#schedules`。
Expected：
- 列出 `com.plugharbor.d1-reconcile`（每天 21:00）與 `com.plugharbor.formwright-ticket-report`（平日 08:30），結束碼與 `launchctl print gui/$(id -u)/<label>` 的 `last exit code` 一致。
- Orca 關著 → 顯示「Orca 未連線」；切回塔台、工作卡分頁正常。
- `orca open` 後 30 秒內 Orca 來源轉為已連線、顯示資料時間「Ns 前」並列出其排程（無排程則 0 筆）。
- 以假資料驗畫面（瀏覽器 console 對 `render()` 餵一份含 failed＋結束碼 1 的 state）：該列顯示「失敗（1）」、分頁鈕數字 1；alert 0 時數字隱藏；點列複製出 `copy` 欄位內容。
- 截圖存 scratchpad；驗完關掉自己起的 board.py 與分頁。

- [ ] **Step 3: SKILL.md、CHANGELOG、bump**

用 `release-plugin` skill bump agent-ops 到 0.63.0；CHANGELOG 寫「新增看板『排程』分頁…；起因：使用者 2026-12-17 要在看板看本機背景定期跑的排程（launchd、Orca）」。

- [ ] **Step 4: 驗證**

Run: `python3 scripts/ci/validate.py`
Expected: exit 0。另跑 `test_board.py`、`test_board_schedules.py` 都 OK。

- [ ] **Step 5: Commit**

逐檔 `git add`（board_schedules.py、test_board_schedules.py、board.py、test_board.py、board.html、SKILL.md、CHANGELOG.md、plugin.json、marketplace.json、README.md），`git status` 確認後：

```bash
git commit -m "feat(agent-ops): 塔台看板排程分頁（agent-ops 0.63.0）"
```

### Task 5: 對照驗收與回填

- [ ] **Step 1:** 照 `~/.claude/plugins/cache/plugharbor/lifecycle/<版本>/skills/implement/references/after.md` 做（設計文件見上方 **Spec**；`<feature>` 用 `tower-schedule-tab`）。
