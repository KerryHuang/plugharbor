# handoff：Orca 內自己清空接回（短版設計）

日期：2026-12-14　狀態：已核准（2026-12-14）　規模：小改動
工作卡 `plugharbor--orca-orchestration` 第 ② 件。

## 起因與目的

主 session 改跑在 Orca 終端後，`mux.py env` 回 `backend: none`，`handoff` 與 `unattended` 的自動換新（`self-rotate.sh`）一律退回「印接續句、請使用者手動 `/clear`」。無人值守時沒有人能按，context 只能一路長大。
目的：在 Orca 終端裡，handoff 跟 Herdr 下一樣在同一個分頁自己清空並接回。

- 目標：`self-rotate.sh` 多一個 Orca 後端；`handoff` SKILL.md 與 `unattended` 的 autopilot.md 換新條件納入 Orca。
- 非目標：`mux.py` 不加 Orca 後端（派工另走 orchestration，見 `2026-12-14-dispatch-orca-layer-design.md`）；第 ③ 件（team 喚醒、塔台）。
- 反目標：用 `terminal send` 對別的 agent 傳訊（Orca 指南禁止；只送自己的 pane，`orca terminal send --help` 明文允許「your own pane」）。

## 做法（使用者 2026-12-14 選定）

- **A. 同一分頁自己清空接回（已選）**：用 `orca terminal send` 對自己的 pane 送 `/clear`、`/reload-plugins` 與接續句。分頁、標題、工作卡持有都不變（team 的 `/clear` 接續靠同一個 pane）。代價：閒置判斷仍要看畫面。
- B. `worker-start` 開新分頁接手：不用看畫面，但分頁越開越多；新 session 是舊 session 的 worker，舊的不在後提問沒人收；工作卡要重新認領。

## 設計

1. `self-rotate.sh`：`mux.py env` 拿不到 `self`，且有 `ORCA_TERMINAL_HANDLE`、`orca` 在 PATH 上時，走 Orca 後端，四個動作對應：
   - 讀畫面：`orca terminal read --terminal <handle> --screen`
   - 送字：`orca terminal send --terminal <handle> --text <字> --enter`
   - 等閒置：`orca terminal wait --terminal <handle> --for tui-idle --timeout-ms <ms>`，再加現有的「畫面停在輸入框」判斷（同 hc 的背景 shell 情況）。
   - session id：讀 agent-ops SessionStart hook 記的檔（見 2）。
   失敗時的叫醒訊息同樣用 `orca terminal send` 送回自己的 pane。
2. `hooks/herdr-env-context.py`：現在 hc 下會把 `session_id` 記到 `plugharbor/hc-sessions/<HC_TERMINAL_ID>`；Orca 下比照記到 `plugharbor/orca-sessions/<ORCA_TERMINAL_HANDLE>`（**我的決定**：沿用同一個 hook，不新增 hook）。
3. `handoff` SKILL.md Step 3、`unattended/references/autopilot.md` 換新條件：「herdr 或 Herdr.app 內」改為「herdr、Herdr.app 或 Orca 內」，偵測寫法指向 self-rotate 自己判斷（腳本找不到後端就失敗並回報，SKILL 照手動路徑）。description 不變長。
4. 版號：agent-ops minor（feat），CHANGELOG 寫起因。

## 驗收

- `tests/self-rotate.sh` 加 Orca stub 後端，跑同一組情境（swallow、fold、bgshell、blocked…）；Orca 部分不靠 AF_UNIX，Windows 也要能跑（**我的決定**）。
- hook 測試：Orca 環境下寫出 `orca-sessions/<handle>`。
- 實機：在 Orca 用 `worker-start` 起一個 claude haiku worker，任務是跑 `self-rotate.sh`，接續句要它寫一個標記檔；標記檔出現、且 session id 換了才算通過。
- `validate.py`、CI 通過。

## 待查（實作第一步）

- `orca terminal wait --for tui-idle` 在本回合還在跑時會不會提早回來2026-12-14 實測：回合進行中、持續有工具呼叫時沒有提早回來；跳出 AskUserQuestion 時立刻回來，但是 `satisfied: false`、`status: running`、`blockedReason: agent-interactive-prompt`。所以腳本要看 `satisfied`，不能只看它有沒有回來；遇到 `blockedReason` 時比照 hc 的 blocked，不送字。回合正常結束時會不會回 `satisfied: true`，實作時用實機確認。

## 實作結果（2026-12-14）

- 回合正常結束時 `tui-idle` 回 `satisfied: true`。
- Git Bash 會把 `/clear` 這種引數轉成 Windows 路徑，呼叫 `orca` 要帶 `MSYS_NO_PATHCONV=1`。
- 實機驗收改用 `orca terminal create` 加 `--plugin-dir`（`worker-start` 只載得到已安裝的舊版 hook）：標記檔寫出、session id 有換。
- 已知限制（herdr／hc 路徑相同）：換新當下輸入框有打到一半的字，`/clear` 會接在後面一起送出。
