# 塔台看板：排程分頁加 hc 常駐服務

> 實作前檢查：✅ 2026-12-17（內容 5a827450）

## 意圖

排程分頁（agent-ops 0.63.0）只列本機 launchd 與 Orca。使用者在 office-pc 用 hc 終端常駐跑服務（如 `pr-watch`，定時輪詢 PR 的 pwsh 迴圈），看板上看不到它活著沒有。要在任一台的看板上看到所有機器的 hc 常駐服務，最重要的是「服務死了」看得出來。

## 目標／非目標

- 目標：排程分頁多一個來源「hc 常駐服務」，列 hc 認得的所有機器（本機與遠端）上有名字、不是 agent 的終端。
- 非目標：Windows 工作排程器（使用者 2026-12-17 明確不要）；啟動、停止、重開服務（看板仍唯讀）。
- 反目標：把 agent 終端或沒名字的互動 shell 當成服務列出來，淹沒真正的服務。

## 做法

考慮過三種：(A) 各台 `board.py --snapshot` 多帶自己的排程；(B) 看板對每台遠端 `hc exec` 查詢；(C) 各台跑看板、經 HTTP 互抓。使用者拿掉 Windows 工作排程器後，剩下的 hc 服務本機一支 `hc ls --all --json` 就涵蓋所有機器（實測回傳 `office-pc/…`、`msi/…` 位址），不必經遠端，三種都不需要；採「本機直讀 hc」。

## 決定

- **來源**：背景執行緒每 5 秒跑一次 `hc ls --all --json`，看板請求只讀結果（比照 Orca；第一輪前標籤「讀取中」）。總審發現結束終端的 `hc get` 碰到離線遠端會等到逾時、拖住整個看板，所以不放在請求路徑。欄位：`address`、`agent`、`cwd`、`exit_code`、`name`、`reason`、`state`（`live`／`finished`）。
- **認定為服務**（使用者裁決）：有 `name`，且 `agent` 不是 agent CLI。agent 判定：取 `agent` 的檔名（去目錄、去 `.exe`／`.cmd`／`.ps1`、小寫）屬於 `claude-code`、`claude`、`codex`、`agy`、`pi`、`gemini`。例：`C:\…\node\codex.cmd` → agent，不列；`pwsh`、`C:\Program Files\Git\bin\bash.exe` → 服務。
- **含剛結束的**（使用者裁決）：`finished` 的終端在結束後 24 小時內列出，超過就不列。結束時間取 `hc get <address> --json` 的 `finished_ms`，依 address 快取（結束後不會再變）；讀不到時照列（寧可多列不漏）。
- **同名去重**：同一台機器同名的多筆只留一筆——有 live 就留 live，否則留 `finished_ms` 最新的。服務重開後舊的那筆（`killed`、exit 1）不再顯示成失敗。
- **機器欄**：位址有 `<機器>/` 前綴就是該機器名，沒有就是「本機」。
- **狀態**：
  - `live` → 執行中（running）
  - `finished`、`reason` 為 `killed` → 已停止（新狀態 stopped，不計告警）
  - `finished`、`exit_code` 為 0 → 正常（ok）
  - `finished`、其他 → 失敗（failed，計入告警）
- **列內容**：名稱＝`name`；規則欄＝「常駐」；下次執行＝「—」；上次＝結束時間（live 為「—」）；點列複製 `hc read <address>`。
- **來源標籤**：`hc ls` 成功 → ok；找不到 hc（exit 127）→ 未安裝（not_installed，「未安裝 hc」）；其他失敗或 JSON 壞 → 讀不到（unavailable，「hc 讀不到（…）」），不進 errors[]，與 launchd 一致。

## 驗收

單元測試放 `test_board_schedules.py`（hc 來源）與 `test_board.py`（API 組裝）。

### AC-01 列出遠端的常駐服務
#### 步驟
1. `hc ls --all --json` 回 `{"address":"office-pc/t10d","agent":"pwsh","name":"pr-watch","state":"live"}`，讀取排程
#### 預期
- 有一列 機器「office-pc」、名稱「pr-watch」、狀態「執行中」、來源「hc 常駐服務」

### AC-02 agent 與沒名字的終端不列
#### 步驟
1. hc ls 回 `{"address":"office-pc/t107","agent":"C:\\x\\codex.cmd","name":"rotation-smoke-cli","state":"live"}` 與 `{"address":"t14w","agent":"zsh","state":"live"}`（無 name），讀取排程
#### 預期
- 兩者都不出現
- 反例：`{"address":"msi/t3h","agent":"C:\\Program Files\\Git\\bin\\bash.exe","name":"ph-update","state":"live"}` 會列出

### AC-03 失敗的服務計入告警
#### 步驟
1. hc ls 回 `{"address":"msi/t3h","agent":"bash.exe","name":"ph-update","state":"finished","exit_code":2}`，`hc get` 的 `finished_ms` 為 1 小時前，讀取排程
#### 預期
- 該列狀態「失敗」，分頁鈕數字 1

### AC-04 超過 24 小時的結束終端不列
#### 步驟
1. 同名服務 finished、exit 0，`finished_ms` 為 23 小時前，讀取排程
#### 預期
- 列出，狀態「正常」
- 反例：`finished_ms` 為 25 小時前時不列

### AC-05 重開的服務只顯示新的
#### 步驟
1. 同機器同名兩筆：`office-pc/t105`（finished、reason killed、exit 1）與 `office-pc/t10d`（live），讀取排程
#### 預期
- 只有一列 pr-watch，狀態「執行中」

### AC-06 被停掉的服務
#### 步驟
1. 只有 `office-pc/t105`（finished、reason killed、exit 1，10 分鐘前），讀取排程
#### 預期
- 狀態「已停止」，分頁鈕數字 0

### AC-07 讀不到 hc 不影響其他來源
#### 步驟
1. `hc ls` exit 1，讀取排程
#### 預期
- hc 來源標籤顯示「hc 讀不到（…）」，launchd 與 Orca 照常列出，errors[] 不增加
- 反例：`hc ls` exit 127 時標籤顯示「未安裝 hc」

## 留給 builder

- 放在 `board_schedules.py`（新增 `hc_items(run, now, finished_cache)`），由 `board.py` 的 `schedules()` 併入；`finished_ms` 快取掛在看板行程的生命週期。
- 前端只加 stopped 狀態的文字與樣式、機器欄。既有 launchd／Orca 列的機器欄顯示「本機」（Orca 的 runContext 也在本機）。
