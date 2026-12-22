# 塔台看板排程分頁加 hc 常駐服務 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 排程分頁多一個來源「hc 常駐服務」：本機 `hc ls --all --json` 列出所有機器有名字的非 agent 終端（含 24 小時內結束的），並加「機器」欄。

**Architecture:** `board_schedules.py` 新增 `hc_items()`（純函式、可注入 runner／時間／快取），`board.py` 的 `schedules()` 併入第三個來源；`board.html` 加 stopped 狀態、hc 來源名與機器欄。

**Tech Stack:** Python 3 標準庫（`json`、`unittest`），單頁原生 JS。

**Spec:** `docs/superpowers/specs/2026-12-17-tower-hc-services-design.md`

## Global Constraints

- 只看不寫：hc 來源只准呼叫 `hc ls --all --json` 與 `hc get <address> --json`。
- 提交切法：改 `skills/` 要與 CHANGELOG、版號同 commit。Task 1～2 只跑測試、不 commit；Task 3 一次提交並 bump agent-ops minor（0.64.0 → 0.65.0）。
- 24 小時窗、agent 名單 `claude-code`、`claude`、`codex`、`agy`、`pi`、`gemini`（檔名去目錄、去 `.exe`／`.cmd`／`.ps1`、小寫比對）。
- hc 來源失敗不進 `errors[]`：exit 127 → `not_installed`「未安裝 hc」；其他失敗或 JSON 壞 → `unavailable`「hc 讀不到（…）」。
- 測試 fixture 不得出現個人路徑（用 `C:\\x\\…`、`/Users/example/…`）。
- 指令一律經注入的 Runner（`Callable[[list[str]], tuple[int, str, str]]`），測試用既有 `fake()`。

## Review Focus

- Windows 路徑的 agent 欄（反斜線、大寫副檔名 `Codex.CMD`）→ 仍判為 agent（Task 1 `test_agent_path_variants`）。
- `hc get` 失敗或缺 `finished_ms` → 照列、不崩潰，下輪重試（不快取失敗）（Task 1 `test_finished_time_unknown_still_listed`）。
- `hc ls` 回 JSON 但沒有 `terminals` 陣列（如 `{}`、`[]`、`{"terminals":"x"}`）→ 視為 `unavailable`，不崩潰（Task 1 `test_unexpected_shape`）。
- 已結束、有 `exit_code` 但沒有 `reason`、exit 0 → 正常；`exit_code` 缺（None）且非 killed → 失敗（Task 1 `test_finished_states`）。
- 去重跨機器不混：`office-pc/pr-watch` 與 `msi/pr-watch` 各一列（Task 1 `test_same_name_other_machine_kept`）。

---

### Task 1: `hc_items` 來源

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/board_schedules.py`（檔尾新增 hc 段落）
- Test: `plugins/agent-ops/skills/tower/scripts/test_board_schedules.py`（新增 `class Hc`）

**Interfaces:**
- Produces: `hc_items(run: Runner, now: datetime, finished_cache: dict | None = None) -> tuple[dict, list[dict]]`；`finished_cache` 為 None 時用模組層 `_HC_FINISHED: dict[str, int]`。
  - 來源：`{"source": "hc", "status": "ok"|"not_installed"|"unavailable", "message": str}`
  - 列：`{"source": "hc", "id": address, "name": name, "machine": <前綴或 "本機">, "rule": "常駐", "next_run": None, "last_run": iso|None, "exit_code": int|None, "state": "running"|"stopped"|"ok"|"failed", "repo": cwd, "copy": f"hc read {address}"}`
- 常數：`HC_LS = ["hc", "ls", "--all", "--json"]`、`HC_WINDOW = timedelta(hours=24)`、`HC_AGENTS = {...}`。

- [ ] **Step 1: 寫失敗測試**（`now = datetime(2026,12,17,12,0,tzinfo=timezone(timedelta(hours=8)))`，`ms(h)` 為 now 減 h 小時的毫秒）
  - `test_lists_remote_service`（AC-01）：ls 回 pr-watch live → 一列 `machine=="office-pc"`、`state=="running"`、`copy=="hc read office-pc/t10d"`，來源 `status=="ok"`。
  - `test_agents_and_unnamed_skipped`（AC-02）：`codex.cmd` 有名字、`zsh` 無名字 → 都不列；`C:\\Program Files\\Git\\bin\\bash.exe` 的 ph-update → 列出。
  - `test_agent_path_variants`：`C:\\x\\Codex.CMD`、`/usr/local/bin/claude`、`claude-code` → 都不列。
  - `test_failed_service`（AC-03）：finished、exit 2、`hc get` 回 `finished_ms=ms(1)` → `state=="failed"`、`exit_code==2`、`last_run` 為該時刻 ISO。
  - `test_window`（AC-04）：exit 0、`ms(23)` → 列出且 `state=="ok"`；`ms(25)` → 不列。
  - `test_restart_keeps_live`（AC-05）：同機器 t105 finished killed exit 1 ＋ t10d live → 只一列 `id=="office-pc/t10d"`。
  - `test_same_name_other_machine_kept`：`office-pc/t1` 與 `msi/t2` 同名都 live → 兩列。
  - `test_killed_is_stopped`（AC-06）：只有 t105 killed exit 1、`ms(0.2)` → `state=="stopped"`。
  - `test_finished_states`：無 reason、exit 0 → ok；無 reason、exit_code 缺 → failed。
  - `test_finished_time_unknown_still_listed`：`hc get` 分三種失敗——exit 1、exit 0 回 `{}`、exit 0 回 `{"finished_ms": null}`——各自照列、`last_run is None`，且快取沒有該 address（用計次的 runner 驗兩輪各打一次 `hc get`）；成功回 `finished_ms` 一次後第二輪不再打。
  - `test_finished_dedupe_keeps_newest`：同機器同名兩筆 finished——`ms(1)` exit 2、`ms(2)` exit 0——保留 exit 2 那筆（`state=="failed"`）；兩筆輸入順序對調結果相同；其中一筆 `finished_ms` 未知（`hc get` 失敗）時保留未知那筆。
  - `test_local_machine`：address `t14w`（無斜線）→ `machine=="本機"`。
  - `test_ls_missing`（AC-07 反例）：ls exit 127 → `status=="not_installed"`、`message=="未安裝 hc"`、無列。
  - `test_ls_failed`（AC-07）：ls exit 1 → `status=="unavailable"`、message 以「hc 讀不到（」開頭。
  - `test_unexpected_shape`：ls 回 `{}`、`{"terminals": []}` 與 `not json` → 都是 `unavailable`。

- [ ] **Step 2: 跑測試確認失敗**
Run: `python3 -m unittest test_board_schedules.Hc -v`（在 scripts 目錄）
Expected: FAIL／ERROR，`module 'board_schedules' has no attribute 'hc_items'`

- [ ] **Step 3: 實作 `hc_items`**：先過濾（有 name、非 agent），live 不打 `hc get`；finished 才查 `finished_ms`（成功才寫快取），超過 24 小時丟掉；再以 `(machine, name)` 去重（live 優先，否則 `finished_ms` 大者，未知視為最新）。

- [ ] **Step 4: 跑測試確認通過**
Run: `python3 -m unittest test_board_schedules -v`
Expected: 全部 PASS

### Task 2: 併入看板與前端

**Files:**
- Modify: `plugins/agent-ops/skills/tower/scripts/board.py`（`schedules()`）
- Modify: `plugins/agent-ops/skills/tower/scripts/board.html`（`SCHED_STATES`、`SCHED_SOURCES`、`schedRow`、`renderSchedules` 表頭）
- Test: `plugins/agent-ops/skills/tower/scripts/test_board.py`

**Interfaces:**
- Consumes: Task 1 的 `sc.hc_items(run, now)`。
- Produces: `/api/state` 的 `schedules.sources` 依序為 launchd、orca、hc；每列都有 `machine`（launchd、Orca 填「本機」）；`alert` 計 failed＋overdue（stopped 不計）。

- [ ] **Step 1: 寫失敗測試**（`Board`／排程相關 setUp 另 patch `sc.hc_items` 回 `({"source":"hc","status":"ok","message":""}, [])`，讓既有測試不碰真的 hc）
  - 改既有 `test_state_includes_schedules`（約 `test_board.py:790`）：來源斷言由 `["launchd","orca"]` 改為 `["launchd","orca","hc"]`。
  - `test_hc_alert_counts`：hc_items 只回 failed 一列 → `alert==1`；只回 stopped 一列 → `alert==0`；兩列都回 → `alert==1`。
  - `test_hc_failure_keeps_others`（AC-07）：launchd 回一列、Orca store 有一列；hc 端分三種——`hc_items` 丟 RuntimeError、假 runner 讓 `hc ls` exit 1、exit 127（這兩種不 patch `hc_items`，改給 `fake()` runner）——每種都斷言 launchd 與 Orca 列仍在、`errors` 長度與 hc 正常時相同；exit 1 與例外時 hc `status=="unavailable"`、message 以「hc 讀不到（」開頭，exit 127 時 `status=="not_installed"`、message `未安裝 hc`。
  - `test_items_have_machine`：launchd 列與 Orca 列 `machine=="本機"`；hc live 列 `rule=="常駐"`、`next_run is None`、`last_run is None`。

- [ ] **Step 2: 跑測試確認失敗**
Run: `python3 -m unittest test_board -v`
Expected: 新測試 FAIL

- [ ] **Step 3: 實作**：`schedules()` 比照 launchd 用 try/except 包 `sc.hc_items`；launchd、Orca 列補 `machine: "本機"`。前端：`SCHED_STATES.stopped = ['var(--idle)','已停止']`；`SCHED_SOURCES.hc = 'hc 常駐服務'`；表頭改 `['來源','機器','名稱','規則','下次執行','上次執行','結果','位置']`，`schedRow` 在來源後加 `item.machine || '本機'`。

- [ ] **Step 4: 跑測試確認通過**
Run: `python3 -m unittest test_board test_board_schedules`
Expected: OK（既知 flaky：`Poller.test_bad_entry_records_error_and_others_still_fetched`，失敗時單獨重跑確認）

- [ ] **Step 5: 實機看一次**：`python3 board.py --port 8799 --no-open` 背景起，Playwright 開 `http://127.0.0.1:8799/?v=3` 點「排程」，應看到 office-pc 的 pr-watch「執行中」；截圖後關掉自己起的看板行程。

### Task 3: 文件、版號、提交

**Files:**
- Modify: `plugins/agent-ops/skills/tower/SKILL.md`（排程分頁那句補「hc 常駐服務」）
- Modify: `plugins/agent-ops/CHANGELOG.md`、`plugins/agent-ops/.claude-plugin/plugin.json`、`.claude-plugin/marketplace.json`、`README.md`

- [ ] **Step 1:** CHANGELOG 新增 `## [0.65.0] - 2026-12-17`，起因：office-pc 用 hc 終端常駐跑 pr-watch，排程分頁看不到它是否活著。三處版號同步（release-plugin）。
- [ ] **Step 2:** Run: `python3 scripts/ci/validate.py` → Expected: `✓ … 驗證通過`
- [ ] **Step 3:** 逐檔 `git add`、`git status` 確認、`git commit`（`feat(agent-ops): 塔台排程分頁加 hc 常駐服務（agent-ops 0.65.0）`）。

### Task 4: 對照驗收與回填

- [ ] **Step 1:** 照 `~/.claude/plugins/cache/plugharbor/lifecycle/6.3.0/skills/implement/references/after.md`（該版不在就用 `claude plugin list` 顯示的 lifecycle 版本） 做（設計文件見上方 **Spec**；`<feature>` 用 `tower-hc-services`）。
