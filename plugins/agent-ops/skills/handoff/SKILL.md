---
name: handoff
description: 任務未完、context 太大或輪替提醒時寫交接檔；herdr／Orca 內自己清空接回，否則請使用者 /clear 接手。
argument-hint: "[slug，例如 pr-123-triage]"
---

# 交接再清空

長 session 每一輪都整份重送 context。任務還沒做完、但 context 已經很大時，
與其帶著整段探索過程繼續跑，不如把**接手需要的結論**寫成一頁，`/clear` 後讓新 session 讀檔接著做。
同一件工作換新 session 續做（持有工作卡時也是）走這裡，不走 `agent-ops:team` 的 `deliver`／`wake`。

先跑 `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py" handoff`，單獨一次呼叫：不串接其他指令、不與其他工具並行，看到 exit code 照 `${CLAUDE_PLUGIN_ROOT}/references/deps-preflight.md` 處置後才繼續。

## Step 1：決定交接檔位置

- 專案規則有規定跨 session 暫存區（例如 `.tmp/<YYYYMMDD>-<slug>/`）→ 照它放，檔名 `handoff.md`。
- 沒有 → `~/.claude/handoffs/<YYYYMMDD>-<slug>.md`。
- slug 取 `$ARGUMENTS`；沒給就依任務內容取，全小寫 ASCII、連字號。
- 同一路徑已有交接檔 → 先讀，延續它的結構改寫，不另開一份。

## Step 2：寫交接檔

固定五節，每節只寫結論與指路，**不貼檔案全文、工具輸出、討論過程**——
新 session 需要時自己讀原始檔，那些正是要清掉的部分。

```markdown
# 交接：<任務名>（<日期 時間>）

## 目標與驗收標準
## 已完成（含 commit hash／檔案路徑／版本號）
## 驗收狀態（已跑的驗收／結果或證據路徑／未驗證項）
## 已拍板的決定（下一棒不要重問）
## 試過但排除的方向（與原因）
## 下一步（第一個動作要具體到檔案或指令；含待使用者決定的事項）

## 收工清理
使用者說「收工」「完工」「結束此對話」之類，或驗收標準達成、回報完成時，在同一輪刪除本檔與同名的 `.rotate.log`；
所在資料夾若只為這次交接而開，連資料夾一起刪。資料夾內使用者提供的輸入檔不刪，列出來問使用者。
使用者只是結束某一段、還要接著做別的（「這段收工，接下來做 B」），不刪。
```

寫完自己重讀一次，問：「只看這份檔，接手的人能不能直接開始第一步？」不能就補。
未 commit 的改動要列出檔案清單，提醒接手者先看 `git status`。

## Step 3：換新或印出接續句

接續句固定是：`讀 <交接檔絕對路徑>，從「下一步」接著做；完工或我說收工時，照檔末「收工清理」刪掉它。`

**在 herdr、Herdr.app 或 Orca 內自己換新**（`"$(command -v python || command -v python3)" ${CLAUDE_PLUGIN_ROOT}/skills/agent-dispatch/scripts/mux.py env` 的 `backend` 不是 `none`，或 `ORCA_TERMINAL_HANDLE` 非空）：使用者打了 `/handoff`、在 AskUserQuestion 同意換新，或是無人值守（沒人在場）時。先確認沒有還在跑的 subagent、背景工作、CI 等待（`/clear` 會讓它們變孤兒），有就等它們收完。啟動前依目前 CLI 設定環境變數。Codex 設 `ROTATE_CLI=codex` 並保留目前的 `CODEX_THREAD_ID`，Claude Code 設 `ROTATE_CLI=claude`。先核對交接檔存在且非空，接續句含絕對路徑。

接著前景跑 `sh <本 skill 的 Base directory>/scripts/self-rotate.sh --check`（PowerShell：`& 'C:\Program Files\Git\bin\bash.exe' $script --check`）。exit 非 0（例如找不到自己的終端）就不啟動、不回報「已交接…自動接回」，改照下面「都不在」回報三行。

```
nohup sh <本 skill 的 Base directory>/scripts/self-rotate.sh '<接續句>' <交接檔路徑>.rotate.log >/dev/null 2>&1 &
```

PowerShell 改用以下方式，`$script`、`$message`、`$log` 依序是腳本絕對路徑、接續句、紀錄檔絕對路徑。接續句使用中文引號，避免內嵌 ASCII 雙引號或換行。

```powershell
$env:ROTATE_CLI = if ($env:CODEX_THREAD_ID) { 'codex' } else { 'claude' }
$argsText = '"{0}" "{1}" "{2}"' -f $script.Replace('\','/'), $message, $log
Start-Process -WindowStyle Hidden -FilePath 'C:\Program Files\Git\bin\bash.exe' -ArgumentList $argsText
```

回報一行「已交接：<交接檔路徑>，這一回合結束後自動清空並接回」，然後直接結束回合，不再呼叫工具。腳本等 pane 閒置（後端回閒置，或畫面停在輸入框）後送 `/clear`。Claude Code 重載 plugin 後送接續句。Codex 等空白首頁後只送一次接續句，再核對新 session ID 和訊息。Codex 不使用會詢問 worktree 的 `/new`。失敗時（`.rotate.log` 最後一行是「失敗：…」）腳本嘗試發系統通知，Claude Code 另往本 pane 送一則 `[self-rotate …]` 開頭的訊息：那不是使用者說的，收到就回報失敗步驟與下面三行；沒人在場就在原 session 照接續句接著做。Codex 失敗時不重送，若已清空，以交接檔接回，或用原 session ID 執行 `codex resume <原 ID>`。訊息送不進來（停在對話框、後端掛了）時，使用者照下面三行手動接回。

**都不在**（`backend` 是 `none` 且沒有 `ORCA_TERMINAL_HANDLE`，或 `core_not_running`）：回報三行，最後一行用程式碼區塊包起來方便複製：

1. 已交接：<交接檔絕對路徑>（session 結束時 session-style 據此在名稱加「（已交接）」）。
2. 建議動作：`/rename <slug>` → `/clear`。
3. 新 session 要貼的第一句：

```
讀 <交接檔絕對路徑>，從「下一步」接著做；完工或我說收工時，照檔末「收工清理」刪掉它。
```

這種情況（含 Herdr.app 的 core 沒跑）不要自己執行 `/clear`（做不到）。交接檔在任務完成前不刪；完成後由接手的 session 依「收工清理」刪除——指示寫在檔內與接續句，接手者一開工就讀到，不另設 hook。

## 搬對話到別的專案目錄

`scripts/move-session.sh <目標目錄> <log>`：同一套後端，等回合結束後 `/exit`、複製對話檔、在同一個 pane `cd` 並 `claude --resume`。只支援 Claude Code，啟動方式與流程見 governance 的 `context-hygiene/references/move-session.md`；腳本自己的說明在檔頭。
