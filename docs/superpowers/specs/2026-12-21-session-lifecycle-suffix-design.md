# Session 生命週期與狀態後綴

## 意圖

翻 `/resume` 清單時一眼看出哪些 session 收掉了、哪些還掛著：結束時名稱自動帶狀態後綴。

## 生命週期

| 階段 | 名稱 | 機制 |
|---|---|---|
| 開場 | 內建 ai-title | 不動 |
| 定題 | 卡標題／新主題 | 既有：認領工作卡 `/rename`、主題轉換時的建議標題行 |
| 進行中、❓ 待決、⏳ 等外部、💬 討論中 | 無後綴 | — |
| ✅ 完工後結束 | `<標題>（已完成）` | 新：SessionEnd hook |
| 交接後結束 | `<標題>（已交接）` | 新：SessionEnd hook |
| 已完成又被接回、沒收工就結束 | 拿掉後綴 | 新：SessionEnd hook |

使用者裁決：只標「已完成」「已交接」兩種終點狀態（不標等待中，避免過時）。

## 目標／非目標

- 目標：後綴跟 session 實際的最後狀態一致；不增加常駐 context。
- 非目標：Herdr 分頁名同步（herdr-tab-title 照抄 terminal title，不另做）；改既有開場、定題機制。
- 反目標：手動取的名稱被換掉（只加減後綴，不改本體）。

## 做法比較

1. **回合結束當下改名（Stop hook 輸出 `sessionTitle`）**：2026-12-21 在 Claude Code 2.1.353 實測，Stop 會忽略這個欄位，不可行；官方文件也只列 SessionStart、UserPromptSubmit。
2. **下次送出時套用（既有 auto-session-title）**：時機錯——收工後再送訊息多半是要接著做，反而在這時標上已完成；`/clear` 或關掉又永遠套不到；還要在常駐規則加一句。
3. **SessionEnd hook 補寫名稱紀錄（採用）**：結束時依最後一回合判斷，往 transcript 追加一筆 `{"type":"custom-title","customTitle":…,"sessionId":…}`。實測：`claude -p` 結束時追加後，`--resume` 該 session 時 UserPromptSubmit 收到的 `session_title` 就是追加的名稱。代價：依賴文件說會隨版本變動的 transcript 內部格式。

## 設計

新 hook `plugins/session-style/hooks/session-end-title.py`，掛 SessionEnd：

1. 讀 transcript：本體名稱＝最後一筆 `custom-title`，沒有就取最後一筆 `ai-title`；都沒有就結束。去掉既有後綴（`（已完成）`、`（已交接）`，含半形括號）。
2. 找最後一回合：最後一則真正的使用者 prompt（排除 tool_result 與 `promptSource=system`）之後的 assistant 文字。
3. 判斷：
   - 含「可以收工」→ `（已完成）`（對應回合結尾規則「✅ 完工…明說『可以收工』」）
   - 有行首「已交接：」→ `（已交接）`（handoff 的回報句）
   - 都沒有 → 無後綴
4. 新名稱跟目前名稱相同就不寫；不同才追加一筆 custom-title。任何錯誤一律安靜結束（exit 0）。

handoff skill：「都不在」路徑的回報第 1 行改成「已交接：<交接檔絕對路徑>」，讓手動 `/rename <slug>` → `/clear` 的路徑也有標記；自動路徑本來就回報「已交接：…」。

## 驗收

- 單元測試（`hooks/tests/`）：用合成 transcript 測已完成、已交接、接回後拿掉後綴、本體取 custom-title 優先、無標題不寫、名稱相同不寫、排隊的系統訊息不算 prompt。
- 格式監看：在 `--plugin-dir` 實測腳本裡重跑「SessionEnd 追加 → `--resume` 讀 `session_title`」，Claude Code 升級後失效時看得出來。
- ⚠️ 未驗證，交使用者實機確認：互動模式 `/clear`、關閉視窗時 SessionEnd 有沒有觸發；`/resume` 清單畫面是否顯示新名稱。

## 交給實作者決定

- 單元測試用 pytest 還是 shell，照 session-style 既有 tests 的慣例。
- 版號：session-style minor（新 hook）、agent-ops patch（handoff 文字）。
