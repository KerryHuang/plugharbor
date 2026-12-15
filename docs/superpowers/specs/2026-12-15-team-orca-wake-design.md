# 工作卡在 Orca 裡叫得醒、接得住（team／autopilot 走 Orca）

日期：2026-12-15。狀態：使用者已核准（含接受 bypass permissions）。

## 目的

使用者改用 Orca 後，`team deliver`／`wake` 一律回 `no_mux`，只寫收件匣：空缺卡叫不醒，PR 盯場「預約合併、release 卡、等被叫醒」的無人值守流程中斷。
目標：Orca 與 Herdr.app 兩邊都能喚醒、續持卡、看門狗叫得醒。

不做：改 herdr／hc 既有路徑、跨機喚醒、塔台改版（塔台不依賴 pane，只重測）。

## 做法比較

| 做法 | 取捨 | 結果 |
|---|---|---|
| `orca agent launch` 開獨立分頁 | 任何呼叫端都能開、和卡「不是主從」一致；帶不了環境變數與權限參數 | **使用者 2026-12-15 選定** |
| `orchestration worker-start` | 有主從與自動關閉；需要活著的主控，主控結束或換新後回報沒人收 | 不採 |
| `orca terminal create --command` | 和 Herdr 一致、可帶環境變數與權限參數；屬於 12-14 排除過的 terminal 指令路線 | 不採 |

## 使用者裁決（2026-12-15）

- 喚醒開獨立分頁。
- 卡的 repo 沒登錄在 Orca 時自動 `orca repo add`，回報寫明登錄了哪個。

## 行為

### 選後端

1. 呼叫端在 hc／herdr 內：照舊（不變）。
2. 否則 `orca status` 的 runtime 可用：走 Orca（呼叫端不必在 Orca 分頁裡）。
3. 否則：`no_mux`（不變）。

### 喚醒

1. 信任檢查、深度、額度、pane 數、每日、冷卻等護欄照舊。
2. repo 未登錄就 `orca repo add --path <卡的 repo>`。
3. `orca agent launch --agent claude --surface terminal --worktree path:<repo> --model … --effort … --prompt <WAKE_PROMPT> --json`，帳本記回傳的 handle（`mux: orca`）。
4. 環境變數改用檔案：`<狀態目錄>/wake/by-pane/<handle>.json` 記 `{depth, done}`。`own_depth` 與 `dispatch-stop-guard.py` 在環境變數沒設、且有 `ORCA_TERMINAL_HANDLE` 時讀它。「沒人回答提問」仍寫在 prompt 裡（不靠 hook 擋）。
5. prompt 是 launch 的參數，不另外 send。launch 失敗記 `wake_failed`、回 `spawn_failed`，事項留收件匣。

### 持卡者身分與存活

- `teamlib.pane_of`：hc、herdr 之後加 `ORCA_TERMINAL_HANDLE` → `("orca", handle)`。`/clear` 換新沿用 handle，`team-context.py` 既有的接續邏輯直接生效。
- 存活：`orca terminal show`。`connected: true` → 在；`connected: false` 或 `terminal_handle_stale` → 不在；其他錯誤 → 查不到（照現行 4 小時規則）。
- 可關分頁：沿用 `closable`，session id 讀 `plugharbor/orca-sessions/<handle>`，關閉指令用 `orca terminal close`。
- 送訊息給沒有名稱的持有者（非 Claude）：`mux_send` 換成 `orca terminal send`。

### 看門狗（`hooks/autopilot.py`）

`mux.py env` 沒有 self、但有 `ORCA_TERMINAL_HANDLE` 時，pane 記成該 handle；喚醒用 `orca terminal send --enter`，送之前先查狀態，停在對話框或查不到就不送（同 self-rotate）。

## 已知限制

- 喚醒出來的分頁用 Orca 的啟動權限（本機實測是 **bypass permissions**）；Herdr 喚醒用使用者預設權限模式。收件匣文字是別的 session 寫的，護欄剩 prompt 規定與 user 層 guard hooks。
- session-style 的「擋提問」hook 只認環境變數，Orca 喚醒的分頁不會被擋；問了沒人答就停在那裡。
- autopilot 的不閒置檢查看不到 Orca orchestration worker（背景 worker 與 subagent 照樣看得到）。

## 驗收

- `test_team.py`、`test_team_hooks.py`、autopilot 與 stop-guard 測試加 Orca stub：選後端、自動登錄、launch 參數、深度、收尾攔截、存活三態、`/clear` 接續、看門狗送與不送。先紅後綠；herdr／hc 既有案例不變。
- 實機：拋棄式測試 repo 上 deliver 空缺卡 → 分頁開出、認領、收件匣勾掉、release、訊號檔寫出；另在 Herdr.app 重跑同一情境。
