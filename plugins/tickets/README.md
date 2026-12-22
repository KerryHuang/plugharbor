# tickets

票務：建票、改階段、回覆、日報週報、分流、清單對帳。票務工具可換（Linear／GitHub／Gitea／Jira），所有動作經 `ticket-ops`。
自 `lifecycle` 3.0.0 拆出（1.0.0），命名空間一律 `tickets:`。

## 定位

票務操作可單包執行。使用 Claude Code、Codex 或 agy，只需指定本包位置及目標專案，不必載入其他 plugin、安裝全域 hook 或保留原始碼 checkout。

## 單獨使用

在目標專案根目錄執行。下例的 `TICKETS` 為展開後的套件絕對路徑。需要 Python 3.9 以上及已備妥 PyYAML 的環境。讀寫 GitHub 才需要 gh 和對應帳號權限，Gitea 用 `GITEA_TOKEN`，Linear 由呼叫端提供 MCP，Jira 僅有設定範例。

```bash
T="$TICKETS/skills/ticket-ops/scripts"
python3 "$T/ticket_backend.py" stage done
python3 "$T/ticket_backend.py" next
python3 "$T/ticket_backend.py" github-write request.json
```

`stage` 只轉換設定，`next` 需 `ticket.planning` 且要讀取完整看板。讀不完整時退出碼 3，不可宣稱沒有工作。最後一行只預覽授權範圍。1.14.0 起 `rank-move`、`board-sync` 及 GitHub 建票、留言、關票命令改用[逐次核准與查回](skills/ticket-ops/references/writes.md)。缺核准退出碼 7，原本無人值守的寫入須先調整，不能自動核准。

### 離線驗收

使用全新的測試目錄，三端各執行一步。每一步都呼叫實際的 ticket_backend，只有 gh 由本機測試替身接手。不讀真實帳號、不呼叫 GitHub。也可以只跑 `python3 "$T/test_handoff.py"`，用三個程序驗證獨立副本。

```bash
python3 "$T/test_handoff.py" start "$STATE"
python3 "$T/test_handoff.py" interrupt "$STATE"
python3 "$T/test_handoff.py" resume "$STATE"
```

第一步只選出 #1，並驗證缺頁、缺工具、無效回應、逾時。第二步模擬三次寫入成功後回應遺失，最後反向重試。結束時應有四張票、一則留言，只有 #1 從開啟變成關閉。測試目錄由驗收者管理，不能用其中的核准檔做真實操作。

切換回舊版時，先查完待確認的寫入，再改指向舊套件路徑。舊版沒有逐次核准機制，不能用它重送未確認的操作。

## 選用 Claude Code 原生安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
cd <專案> && claude plugin install tickets@plugharbor --scope local
```

## 設定

專案根 `.plugharbor/lifecycle.yml` 的 `ticket:` 區塊，鍵與預設值見 `references/config.md`。重點：

- `ticket.tool`：`linear`、`github`、`gitea`、`jira`。

## 可選依賴

`lifecycle`（triage、feedback-triage、ticket-create 建議的下一步 `spec`、`spec-check`、`implement`）、`superpowers`、`browser`、`agent-ops` 都是可選。缺少這些套件時可用專案既有流程。畫面驗收沒有可核對的逐票結果就記待人工。

## Skills（7）

| Skill | 用途 |
|-------|------|
| `qa-sweep` | 批次驗收待測票：撈票、分類、逐張驗後寫回階段與留言；FAIL 經確認後開子票 |
| `ticket-create` | 依自然語言描述開票：預設一張票，使用者要拆或已有父票時才建子票 |
| `ticket-ops` | 票務工具層：對 Linear、GitHub Issues 或 Gitea 做建票（含父子）、改階段、留言、附圖、查詢、blocked-by，以及排段（area、rank、next、board 對帳，限 GitHub、Gitea），依 ticket.tool 設定 |
| `ticket-reply` | 票上有 Dev 或 AI 的未回覆留言需 PM／SA 回應時使用：讀取未答留言、判角色、逐題預覽草稿確認後回票，並更新對應規格再建議跑 spec-check |
| `ticket-report` | 票務進度報表：daily 列今天變壞的事、weekly 上週回顧＋本週計劃（手動） |
| `triage` | 單票分流：給一張票號，先判有效性再判型，Feature／CR 引導進規格，Bug 找根因，確認後回票並視情況開票 |
| `feedback-triage` | 批次回饋分流：會議記錄、需求清單逐項對照現況分類，產分類清單（原 `triage` 的批次模式） |

## Agents（3）

| Agent | 用途 |
|-------|------|
| `report-writer` | 報表撰寫：吃備妥的資料集、範本與輸出路徑，產一份報表檔 |
| `silent-failure-hunter` | 靜默失敗獵手：審查程式路徑中「錯誤被吞掉、資料悄悄流失」的模式，回答「為什麼欄位空了／資料少了但沒有任何錯誤」 |
| `tickets-scout` | 證據蒐集：codebase／DB／文件勘察結果，只列證據不解讀（lifecycle `scout` 的副本，供 triage 派發） |
