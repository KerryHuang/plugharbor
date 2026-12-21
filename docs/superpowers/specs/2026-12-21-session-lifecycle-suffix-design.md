# Session 生命週期與狀態後綴
> 實作前檢查：✅ 2026-12-21（內容 3d1b1cdd）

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

1. 讀 transcript：本體名稱＝最後一筆 `custom-title`，沒有就取最後一筆 `ai-title`；都沒有就結束。只有本 hook 寫的名稱才去掉既有後綴：最近一筆帶 `"source":"session-end-title"` 的紀錄，之後沒被改成別的名稱（Claude Code 接回時原樣重寫同名不算改名）。使用者自己取的名稱帶後綴字樣也原樣保留。
2. 找最後一則回覆：最後一則真正的使用者 prompt（排除 tool_result）之後，最後一段 assistant 文字訊息。之後若有 `promptSource=system` 的系統訊息觸發：那段最後回覆帶狀態標記（✅⏳❓💬 開頭的行）就以它為準，沒有任何標記才沿用前一段。
3. 判斷（寧可漏標也不錯標，引言行與程式碼區塊先去掉）：
   - 明確宣告收工：整行只有「可以收工」，或 ✅ 開頭、以「可以收工」作結的行；該行不得有否定字（不、沒、未、無、別、尚、否、勿、莫、非、免）、問句或引號 → `（已完成）`（對應回合結尾規則「✅ 完工…明說『可以收工』」）
   - 有行首「已交接：」（可帶清單編號）→ `（已交接）`（handoff 的回報句）
   - 都沒有 → 無後綴
4. 使用者名稱已帶同義後綴（含半形）就不重複加。新名稱跟目前名稱相同就不寫；檔尾沒有換行（不完整）也不寫；不同才追加一筆 custom-title，加了後綴才帶 `source`（還原成本體名稱時不帶，免得之後剝到使用者的字）。任何錯誤一律安靜結束（exit 0）。

handoff skill：「都不在」路徑的回報第 1 行改成「已交接：<交接檔絕對路徑>」，讓手動 `/rename <slug>` → `/clear` 的路徑也有標記；自動路徑本來就回報「已交接：…」。

## 驗收

以下 AC-01～AC-07、AC-09～AC-12 由 `hooks/tests/` 的單元測試以合成 transcript 執行（hook 讀 stdin 的 `transcript_path`、`session_id`），觀察 transcript 最後一行。

### AC-01 收工後結束加已完成 [unit]
#### 步驟
1. transcript 有 ai-title「看板說明與外觀」；最後一則使用者 prompt 之後的 assistant 文字含「✅ 完工……可以收工」
2. 以 SessionEnd payload 執行 hook
#### 預期
- transcript 最後一行是 custom-title，`customTitle` 為「看板說明與外觀（已完成）」

### AC-02 交接後結束加已交接 [unit]
#### 步驟
1. transcript 有 custom-title「hc-tower」；最後一回合 assistant 文字有一行以「已交接：」開頭
2. 執行 hook
#### 預期
- 最後一行 `customTitle` 為「hc-tower（已交接）」

### AC-03 接回後沒收工就結束拿掉後綴 [unit]
#### 步驟
1. transcript 最後一筆 custom-title 為本 hook 寫的「看板說明與外觀（已完成）」；之後有新的使用者 prompt，最後一回合 assistant 文字不含「可以收工」也沒有「已交接：」行
2. 執行 hook
#### 預期
- 最後一行 `customTitle` 為「看板說明與外觀」

### AC-04 custom-title 優先於較新的 ai-title [unit]
#### 步驟
1. transcript 依序有 ai-title「自動標題」、custom-title「手取名稱」、ai-title「較新的自動標題」；最後一回合含「可以收工」
2. 執行 hook
#### 預期
- 最後一行 `customTitle` 為「手取名稱（已完成）」

### AC-05 名稱不變就不寫 [unit]
#### 步驟
1. transcript 最後一筆 custom-title 為「看板說明與外觀（已完成）」，最後一回合含「可以收工」
2. 執行 hook
#### 預期
- transcript 行數不變

### AC-06 沒有任何標題就不寫 [unit]
#### 步驟
1. transcript 沒有 ai-title 也沒有 custom-title；最後一回合含「可以收工」
2. 執行 hook
#### 預期
- transcript 行數不變，exit code 0

### AC-07 系統訊息不算回合邊界 [unit]
#### 步驟
1. 最後一則真正的使用者 prompt 之後，assistant 文字含「可以收工」；其後還有一筆 `promptSource=system` 的 user 紀錄（task-notification）與一則不含標記的 assistant 文字
2. 執行 hook
#### 預期
- 最後一行 `customTitle` 帶「（已完成）」

### AC-09 使用者名稱的後綴字樣不動 [unit]
#### 步驟
1. 使用者取的 custom-title「資料移轉（已完成）」與「資料移轉(已完成)」各一份，最後回覆不含標記，各執行 hook
2. custom-title「資料移轉(已完成)」、最後回覆含「可以收工」，執行 hook
3. 使用者取的「資料移轉（已完成）」遇到交接，接著接回、沒收工結束兩次
4. 本 hook 寫「看板（已完成）」後 Claude Code 原樣重寫同名，接著接回、沒收工結束
#### 預期
- 第 1、2 步 transcript 行數都不變
- 第 3 步依序為「資料移轉（已完成）（已交接）」「資料移轉（已完成）」，第二次結束行數不變
- 第 4 步最後一行 `customTitle` 為「看板」

### AC-10 引用、否定、問句、程式碼區塊不算 [unit]
#### 步驟
1. 最後回覆分別是「目前還不能說『可以收工』，仍在等 CI。」「還沒驗完，不能說可以收工。」「這樣可以收工嗎？」「規則寫明說「可以收工」。」「目前無法確認可以收工，仍在等 CI。」「✅ 測試過了，但還不能說可以收工。」「✅ 請勿宣告可以收工。」「> 已交接：/tmp/example/handoff.md」，以及程式碼區塊裡的「已交接：」「✅ 可以收工」
2. 各執行 hook
#### 預期
- transcript 行數都不變

### AC-11 以最後一則回覆為準 [unit]
#### 步驟
1. 同一回合先回「這部分可以收工了。」，tool_result 之後最後回覆「⏳ 等外部：部署失敗，等你處理權限。」
2. 執行 hook；再以本 hook 寫的「看板（已完成）」為名稱重跑同樣內容
3. 本 hook 寫的「看板（已完成）」，回覆收工後來了系統通知，最後回覆「⏳ 等外部：部署失敗，等待處理權限。」
#### 預期
- 第一次 transcript 行數不變；第二、三次最後一行 `customTitle` 為「看板」

### AC-12 檔尾不完整不寫 [unit]
#### 步驟
1. transcript 最後一行是沒有換行的半筆 JSON，前一回合含「可以收工」
2. 執行 hook
#### 預期
- transcript 位元組數不變

### AC-08 Claude Code 讀得到補寫的名稱 [e2e]
#### 步驟
1. `claude -p --settings <只掛本 hook 的 SessionEnd>` 跑一回合，回覆含「可以收工」
2. 以 `--resume <該 session>` 再跑一回合，另掛 UserPromptSubmit hook 記下 stdin
#### 預期
- 記下的 `session_title` 結尾為「（已完成）」

互動模式實測（2026-12-21，Herdr pane）：`/clear`、關閉 pane 都會觸發 SessionEnd 並補上後綴，`/resume` 清單顯示新名稱。另外 `/clear` 後的新 session 會沿用原名稱（不含後綴），收工時再各自加。

## 交給實作者決定

- 單元測試用 pytest 還是 shell，照 session-style 既有 tests 的慣例。
- 版號：session-style minor（新 hook）、agent-ops patch（handoff 文字）。
