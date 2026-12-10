# 提交前檢查：文件更新與安全性

`commit` skill 第 3、5 步的對照表。每一列、每一項都要在回報裡寫結論，不能只寫「已檢查」。
專案有 `.claude/commit-checklist.md` 時，它的列與項附加在下面兩張表之後，同樣逐列寫結論。

## 文件更新

對照這次的 diff（含同步帶進來的改動），每列寫「已更新 <檔>」或「不需要，因為 …」。

| 這次的改動 | 要看的文件 |
|---|---|
| 做完或推進一個功能、待辦 | `docs/feature.md`（或專案的進度清單）：狀態符號、數字（測試數、筆數）跟現況一致。`.plugharbor/lifecycle.yml` 有 `ticket.planning` 時改成更新票的階段（`tickets:ticket-ops`；沒裝 tickets 就回報票未更新），不動 feature.md |
| 照某份計畫實作 | 計畫的勾選框；偏離計畫的地方寫回設計文件 |
| 改了行為、介面、資料表讀寫 | 對應的設計文件、API 文件 |
| 新增或改了腳本參數、設定檔、安裝步驟、相依工具 | README、安裝或環境設定文件 |
| 新增或改了專案慣例 | `CLAUDE.md`、`AGENTS.md`、`.claude/rules/` |

改了文件後，用 Grep 搜這次改掉的名詞、數字、狀態，確認沒有其他地方還寫著舊值。
文件內容要使用者決定時（例如業務語意），先問，不要用猜的填。

## 安全性

逐檔 add 之後，先篩出要看的新增行：

```bash
git diff --cached -U0 | grep -E '^\+' | grep -iE '([0-9]{1,3}\.){3}[0-9]{1,3}|password|pwd=|server=|data source|token|secret|[A-Za-z]:\\\\|/Users/|/home/|\b(insert|update|delete|alter|drop|create)\b|"\s*\+|\+\s*"|permissions|allow|--no-verify'
```

沒有輸出只代表 grep 沒命中，不代表安全。再讀 `git diff --cached`，照下表逐項寫結果（無、或在哪一行、怎麼處理）。secret scanner（如 gitleaks）只擋得到密碼和 token，其他項目靠這一步。

| 檢查項目 | 發現時 |
|---|---|
| 密碼、連線字串、token、金鑰 | 移到不進版控的本機設定或機密儲存 |
| 主機 IP、內部主機名稱 | 改成參數或本機設定，不寫預設值 |
| 人名、員編、帳號、email 等個資（grep 抓不到，要用讀的） | 改成代稱（如「員工甲」） |
| 個人絕對路徑 | 改成 repo 相對路徑或專案規定的代號 |
| SQL 字串串接 | 改成參數化 |
| 寫入或改結構的 SQL | 照專案的資料庫規則判斷；沒有依據就停下來問使用者 |
| 授權、權限檢查被拿掉或放寬 | 停下來問使用者 |
| agent 設定（如 `.claude/settings.json`）的 allow 清單新增會寫入或破壞的工具 | 移除，這類工具要每次人工確認 |
| hook、CI、保護規則被關掉或放寬 | 移除這段改動，回報使用者 |
| 不該進版控的本機檔（`*.local.*`、`.env`）進了暫存區 | `git restore --staged` 移出 |
