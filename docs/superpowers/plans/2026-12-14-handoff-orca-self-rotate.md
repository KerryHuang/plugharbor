# handoff Orca 自動換新 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans。Steps use checkbox (`- [ ]`) syntax.

**Goal:** 在 Orca 終端裡，`self-rotate.sh` 能在同一個分頁自己清空並接回。

**Architecture:** `self-rotate.sh` 在 `mux.py env` 拿不到 `self`、且有 `ORCA_TERMINAL_HANDLE` 與 `orca` 時走 Orca 後端；後端只換 `sid`／`screen`／`tsend`／`twait` 四個函式，`twait` 回傳沿用 mux.py 的 `{"status": …}` 形狀，原有流程不動。

**Tech Stack:** POSIX sh、python（解析 orca `--json`）、perl。

**Spec:** `docs/superpowers/specs/2026-12-14-handoff-orca-self-rotate-design.md`

## Global Constraints

- `mux.py` 不加 Orca 後端；herdr／hc 行為不變。
- `orca terminal send` 只送自己的 pane。
- Orca 部分的測試在 Windows（Git Bash）也要能跑。
- skill description 不變長。agent-ops 升 minor（0.58.0）。

## Review Focus

- Git Bash 把 `/clear` 轉成 Windows 路徑 → 呼叫 orca 一律帶 `MSYS_NO_PATHCONV=1`。
- 停在對話框時送字等於替使用者回答 → 送字前查 `blockedReason`，有就不送（含失敗喚醒）。
- session 沒載到新版 hook，記不到 session id → 送 `/clear` 之前就失敗。
- `--screen` 回 `source: screen-unavailable`（拿到的是累積輸出，不是畫面）→ 當作讀不到。
- Orca 裡跑 herdr／Herdr.app → mux 後端優先，不呼叫 orca。

---

### Task 1: hook 記 Orca 的 session id

**Files:** Modify `plugins/agent-ops/hooks/herdr-env-context.py`；Test `plugins/agent-ops/hooks/tests/test_herdr_env_context.py`

**Produces:** `$XDG_STATE_HOME（預設 ~/.local/state）/plugharbor/orca-sessions/<ORCA_TERMINAL_HANDLE>`，內容一行 session id。

- [ ] 測試 `test_records_session_id_under_orca`：`ORCA_TERMINAL_HANDLE=term_a`、stdin `{"session_id":"abc"}` → 檔案內容 `abc`、stdout 空（不注入 herdr 訊息）。既有測試的乾淨環境清單加 `ORCA_TERMINAL_HANDLE`。
- [ ] `python plugins/agent-ops/hooks/tests/test_herdr_env_context.py` → 新測試 FAIL
- [ ] `record_session_id()` 對 `(HC_TERMINAL_ID, hc-sessions)`、`(ORCA_TERMINAL_HANDLE, orca-sessions)` 兩組各記一次；stdin 只讀一次，驗證規則與原子換名照舊。
- [ ] 重跑 → PASS；commit

### Task 2: self-rotate.sh 的 Orca 後端

**Files:** Modify `plugins/agent-ops/skills/handoff/scripts/self-rotate.sh`、`…/handoff/tests/self-rotate.sh`

**Consumes:** Task 1 的檔案。

**orca 介面（2026-12-14 實測）：**

- `orca terminal read --terminal H --screen --json` → `result.terminal.tail`（行陣列）、`source`
- `orca terminal send --terminal H --text T --enter`
- `orca terminal wait --terminal H --for tui-idle --timeout-ms N --json` → `result.wait.satisfied`／`blockedReason`；逾時 `ok:false`、`error.code:"timeout"`、exit 1

| wait 結果 | `twait` 輸出 |
|---|---|
| `satisfied: true` | `{"status": "idle"}` |
| 有 `blockedReason` | `{"status": "blocked"}`（原流程：不看畫面、不送字，到逾時失敗） |
| `satisfied: false` 無原因 | `{"status": "working"}` |
| `error.code: timeout` | `{"status": "timeout"}` |
| 其他 | `{"error": "<code>"}` |

- [ ] 測試：Windows 不再整支 SKIP，改成只跑 `orca` 後端（Unix 跑 `herdr hc orca`）；PATH 加 python 所在目錄；非 orca 的案例一律 `env -u ORCA_TERMINAL_HANDLE`。加 orca stub（共用 `lib.sh`）。
- [ ] 共用情境全部套到 orca；`blocked` 的 orca 期望是「完全沒有送字」，只有系統通知。
- [ ] orca 專屬斷言：`orca 呼叫都帶 MSYS_NO_PATHCONV=1`；`沒記到 session id 就不送 /clear`（log `失敗：讀不到 session id`）；`screen-unavailable 不送 /clear`（stub mode `noscreen`，wait 回逾時）；`herdr 後端時即使有 ORCA_TERMINAL_HANDLE 也不呼叫 orca`。
- [ ] `bash plugins/agent-ops/skills/handoff/tests/self-rotate.sh` → orca 案例 FAIL
- [ ] 實作：`SELF` 為空時判 orca；檔頭註解與找不到後端的訊息納入 Orca。
- [ ] 重跑 → 全 PASS；commit

### Task 3: 換新條件文件與版號

**Files:** Modify `plugins/agent-ops/skills/handoff/SKILL.md`、`skills/unattended/references/autopilot.md`、`CHANGELOG.md`、`.claude-plugin/plugin.json`、`.claude-plugin/marketplace.json`、`README.md`

- [ ] 換新條件：「herdr 或 Herdr.app 內」→「herdr、Herdr.app 或 Orca 內」；判斷式為 `mux.py env` 的 `backend` 不是 `none`，或 `ORCA_TERMINAL_HANDLE` 非空。
- [ ] 版號 0.58.0 三處同步＋CHANGELOG（含起因）。
- [ ] `python scripts/ci/validate.py` → exit 0；commit

### Task 4: 實機驗收

- [ ] `worker-start` 起 claude haiku worker，任務：跑本 worktree 的 `self-rotate.sh`，接續句要它寫標記檔。worker 載到的是已安裝的舊版 hook，需先確認 `--plugin-dir` 或手動餵 session id 的做法。
- [ ] 通過條件：標記檔出現、且 session id 換了。
