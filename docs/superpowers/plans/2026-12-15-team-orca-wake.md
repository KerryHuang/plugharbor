# 工作卡在 Orca 裡喚醒與續持 Implementation Plan

> 執行方式：本 session 直接做（superpowers:executing-plans），最後派一次跨家族審查。

**Goal:** Orca 裡 `team deliver`／`wake` 開得出接手 session、`/clear` 後續持卡、自動駕駛看門狗叫得醒。

**Architecture:** Orca 指令集中在 `skills/team/scripts/orca.py`；`team.py` 在 `mux.py env` 回 `none` 時改走它。環境變數帶不進 Orca 分頁，改用 `wake/by-pane/<handle>.json`。

**Spec:** `docs/superpowers/specs/2026-12-15-team-orca-wake-design.md`

## Global Constraints

- hc／herdr 路徑與既有測試不改行為。
- 測試不碰真的 Orca：`TEAM_ORCA` 指到假腳本；Windows 與 Linux 都要過。
- 查不到狀態或停在對話框時不送字。

## Review Focus

- Orca runtime 沒開或正在更新重啟：照 `no_mux` 只寫收件匣，不丟例外（Task 2）。
- `orca repo add` 或 `agent launch` 失敗：記 `wake_failed`，事項留收件匣（Task 2）。
- `by-pane` 檔壞掉：hook 放行、depth 當 0（Task 1）。
- 持有者分頁查詢出錯（非 stale handle）：不可判成空缺（Task 2）。
- 看門狗遇到停在對話框的分頁：不送字（Task 3）。

### Task 1: 持卡者身分與派工紀錄（teamlib、stop guard）

**Files:** Modify `skills/team/scripts/teamlib.py`、`hooks/dispatch-stop-guard.py`；Test `skills/team/scripts/test_team.py`、`hooks/tests/test_dispatch_stop_guard.py`

**Produces:** `teamlib.pane_of(env)` 多回 `("orca", handle)`（hc、herdr 優先）；`teamlib.pane_record(env=None) -> dict`（讀 `state_dir(env)/"wake"/"by-pane"/f"{handle}.json"`，沒有、壞掉、handle 含路徑字元回 `{}`）；`teamlib.save_pane_record(state, handle, depth:int, done:str)`。

- [ ] 測試：pane_of 三種優先序；`own_depth` 在沒設 `AGENT_TEAM_DEPTH` 時讀紀錄、環境變數優先、壞檔回 0；stop guard 沒有 `AGENT_DISPATCH_RESULT` 但有紀錄且 done 不存在 → block（互動文案），done 存在或沒紀錄 → 無輸出。
- [ ] 跑紅 → 實作 → 跑綠。

### Task 2: team 的 Orca 後端

**Files:** Create `skills/team/scripts/orca.py`；Modify `team.py`；Test `test_team.py`

**Consumes:** Task 1。

**Produces:** `orca.py`：`available() -> bool`（`status --json` 的 `result.runtime.reachable` 且 `state=="ready"`）、`alive(handle) -> bool|None`（`connected` True／False；錯誤碼 `terminal_handle_stale` → False；其他 → None）、`ensure_repo(path) -> (added: bool, error: str)`、`launch(repo, model, effort, prompt) -> (handle|None, error)`、`command(*args) -> list[str]`（給 `close`、`mux_send` 用的 argv）、`session_of(handle) -> str|None`（讀 `plugharbor/orca-sessions/<handle>`）。

`team.py`：`mux_backend()` 在 mux.py 回 `none` 且 `orca.available()` → `("orca","")`；`mux_alive`、`pane_session`、`closable_panes`、`_send` 依 `mux=="orca"` 分流；`do_wake` 的 orca 路徑：`ensure_repo` → `launch`（prompt 即 WAKE_PROMPT）→ `save_pane_record` → 帳本 `spawned`（`mux: orca`），新登錄時輸出加 `repo_added`。`LIMIT_REASON["no_mux"]` 文字補 Orca。

- [ ] 測試（假 orca 記錄 argv、由環境變數控制回應）：選後端（herdr 優先於 orca；runtime 不可用 → no_mux）；未登錄先 `repo add` 再 launch、已登錄不 add；launch argv 含 `--surface terminal`、`--worktree path:<repo>`、`--model`、`--effort`、`--prompt`；紀錄檔 depth/done；add 或 launch 失敗 → `spawn_failed`＋`wake_failed`；alive 三態；orca 持有者 claim 被擋／放行；無名持有者的 `mux_send`；closable 用 `orca terminal close`。
- [ ] 跑紅 → 實作 → 跑綠（整支 `test_team.py`、`test_team_hooks.py`）。

### Task 3: 自動駕駛看門狗

**Files:** Modify `hooks/autopilot.py`；Test `hooks/tests/autopilot.sh`

**Produces:** `my_pane()` 在 `mux env` 沒有 self 且有 `ORCA_TERMINAL_HANDLE` 時回 `orca:<handle>`；看門狗對 `orca:` 開頭的 pane 用 `orca.py` 查 `terminal wait --for tui-idle`，idle／working／timeout 才 `terminal send --text … --enter`。`pane_running` 不受影響（worker pane 只來自 mux.py spawn）。

- [ ] 測試：Orca 環境下 state 記到 `orca:<handle>`；閒置送出；blocked 或查詢錯誤不送只記 log。
- [ ] 跑紅 → 實作 → 跑綠。

### Task 4: 文件、版號

- [ ] `skills/team/SKILL.md`（deliver／wake 的 Orca 行為、`repo_added`、限制）、`skills/unattended/SKILL.md`（Orca worker 走 agent-dispatch 的 Orca 層）、`references/autopilot.md`（看門狗與換新含 Orca）、`CHANGELOG.md`、三處版號 0.59.0。
- [ ] `python3 scripts/ci/validate.py` 通過。
