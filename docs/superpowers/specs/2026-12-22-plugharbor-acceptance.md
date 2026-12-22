# Plugharbor 獨立安裝與跨端驗收

2026-12-22。本機實作涵蓋 P0 至 P4，舊版尚未切換。對照[責任邊界 A1 至 A9](./2026-12-22-plugharbor-boundaries-design.md)和[防護案例 G1 至 G6](./2026-12-22-plugharbor-hook-audit.md)。P3 的 agy 實機操作仍受額度限制，P4 先組裝及驗證隔離成品，不以格式檢查放行上線。

## 重跑方式

在含 PyYAML 的虛擬環境執行。宿主檢查另外需要三個 CLI。測試使用暫存 HOME，票務使用本機替身。

```bash
bash scripts/ci/run-tests.sh
python3 -B setup/tests/packs.py --hosts
```

單獨重跑斷線測試可對同一個拋棄式目錄分三次執行，每步可以換 CLI。保留同一份測試狀態，首步的 board 目錄不能已存在。

```bash
bash setup/install.sh tickets
test_script="$HOME/.plugharbor-packs/tickets/skills/ticket-ops/scripts/test_handoff.py"
state="$(mktemp -d)/board"
python3 -B "$test_script" start "$state"
python3 -B "$test_script" interrupt "$state"
python3 -B "$test_script" resume "$state"
```

## 觀察結果

| 範圍 | 已看到的結果 | 尚未證明 |
|---|---|---|
| P0 安裝、移除，A3、A5 | 未指定套件即停止。預設只寫專用目錄。檢查重裝、切換格式、交換中斷、重複移除、專案前後快照、同名異主、手改、symlink 和既有目錄。舊版另測精確移除同組 hook、保留第三方項目 | 既有 marketplace 登錄不全有歸屬紀錄，不以 `--legacy` 自動遷移。Windows 實機未驗 |
| P1 既有專案，A1 | 乾淨 clone 無 Plugharbor。根目錄、後端子目錄各通過四個專案自有案例。建置、後端 69 例、前端 1 例及瀏覽器登入登出 1 例通過。待辦、對帳與外洩資料為測試資料 | 未在三個 AI 各自跑完所有建置與交付，未對正式系統寫入 |
| P2 tickets，A2、A6、A7 | 三張初始票只選出 1 號，截斷、缺件、內容異常、逾時均停止。模擬留言、建票、關票送出後失去回應，反序重試後仍各一次。核准目標不符時零寫入 | 核准摘要綁定請求內容，授權人身分仍由呼叫端保證。真實遠端與其他後端沒有同等演練 |
| P3 三端，A1、A7、A8 | Claude Code 起始，Codex 模擬中斷，Claude Code 接手確認。每次均由 CLI 呼叫相同的專案測試和離線票務程序 | agy 回 HTTP 429，無模型執行證據。重跑時須讓 agy 實際接續，並交換次序驗證 |
| P4 單包，A2 至 A5、A9 | 20 包分別建置，核對入口、直接指向的資源、相依宣告與移除。30 份 skill 相依宣告在各格式解析，成品不允許自動安裝相依。六份舊 manifest 有 46 個 handler，獨立安裝註冊 0 個 | 未逐一執行所有外部工具或量測模型 token、耗時，尚未驗過各舊 hook 的完整行為替代和所有雙包組合 |

## 成品與入口

原始碼有 70 個 skills、25 個 agents。另兩個純 hook 套件各有一個手動入口。直接執行 `ph.py list` 和 `show` 時只需要單包本身。預設不把入口掛進任何宿主。

| 測項 | 方法與界線 |
|---|---|
| Claude Code 2.1.354 | [原生格式](https://code.claude.com/docs/en/skills)以 `plugin validate --strict --json` 比對名稱。72 入口含 9 個有手動限定欄位，25 個 agent |
| Codex 0.179.0 | 依[官方 skill 政策](https://developers.openai.com/codex/skills)保留 9 個手動限定。只在測試專案暫掛單包 skills，`debug prompt-input` 觀察掛載前 0、期間合計 63、移除後 0。沒有證明原生 agent 的可用性 |
| agy 1.6.1 | [官方 skill 文件](https://antigravity.google/docs/skills/)未確認有對等欄位。9 個入口用 `ph.py show`，其餘 63 個由 `plugin validate --strict --json` 計數。25 個 agent 可解析。[官方提醒](https://antigravity.google/docs/subagents/)未知工具名可能造成停滯。未確認的搜尋、URL 和個別 MCP 工具會標記缺件，不擴大權限 |

| 成品 | 單包的責任與操作前提 |
|---|---|
| tickets、lifecycle、discovery、delivery | 分別處理票務、開發驗收、需求、交付。共用專案輸入格式，讀取各自附帶的程式。票務連線、瀏覽器、文件產製只在相應步驟檢查 |
| backend、frontend、database、desktop、ui-ux、workspace | 取用本包技術指引或專案命令。workspace 自帶 .NET 檢查附錄，副本由 CI 比對 |
| agent-ops、governance、guardrails、session-style | 專案盤點、指定設定診斷、Git 防護、指定草稿檢查分開叫用。既有自動派工、回饋、改名和通知只在舊整合保留 |
| blog、research、browser、transcribe、doc-convert、graphify | 各自按指定輸入啟動。需要外部來源、瀏覽器、語音模型、文件工具或建圖環境時，缺件不能宣稱完成 |

移除和退回方式見[安裝說明](../../../setup/README.md)。上述範圍未涵蓋所有既有使用者的遷移，未完成盤點與回退彩排前保留舊版。

## Git 防護

三端皆對預覽輸出的單一 handler 實際送入事件。測試涵蓋專案、子目錄、巢狀 repo、無關專案、session、重疊、範圍變更、正常指令、整批 staging、強制更新、刪除遠端分支、畸形資料與規則執行器缺失。預覽不會變更宿主信任或 Git 設定。

另在拋棄式 repo 用 `git status --short` 和 `git clean -nfx` 做唯讀預演，測試檔保留。[Claude Code](https://code.claude.com/docs/en/hooks) 使用單次 `--settings`，前者成功，後者收到本包拒絕。[Codex](https://developers.openai.com/codex/hooks) 未經信任確認的隔離測試兩條都執行，該範圍未受保護。[agy](https://antigravity.google/docs/hooks/) 的選用設定經驗證器辨識為一個 hook，未在實際模型呼叫中觀察到攔截。未完成 G1 至 G6 的三端實機矩陣，不能移除任何既有防護。
