# 機器檔格式參考

**權威來源是 `validate.py` 中的列舉常數與驗證邏輯；本檔是人讀版。改列舉值務必先改程式再改這裡。**

## 三條不變式

1. **空輸入不算通過**：`null`、`{}`、或缺頂層必要鍵會回錯誤，永不回空 list
2. **未知鍵是錯誤**：鍵白名單制，多出來的鍵直接報錯（已知步驟放錯層的教訓）
3. **`結果: null` 只在步驟失敗時合法**：run-ui 檔中 `結果` 為 null 僅當 `步驟失敗次數 > 0`
4. **`注意`／步驟 `注意` 禁結論性文字**：命中 `結果記|結果:|預期|不適用|未送出|規格` 即錯誤——`注意` 只能寫操作機制
   （selector／捲動／全選），寫觀察結果或引用規格會讓下一輪快取帶著上一輪的結論回去餵 runner，防錨定形同失效。

---

## plan（測試計畫檔）

| 鍵 | 型別 | 列舉值 | 必填 | 意義 |
|----|------|--------|------|------|
| meta | dict | | ✓ | 測試計畫元數據 |
| meta.功能 | str | | ✓ | 功能名稱 |
| meta.功能碼 | str | | ✓ | 系統功能代碼 |
| meta.票號 | str / null | | ✗ | 票號（可不填） |
| meta.規格 | dict | | ✓ | 規格文件索引 |
| meta.規格.案例檔 | dict | | ✓ | 驗收案例檔路徑 & sha（必須；票面模式改用 `meta.規格.ticket`，二擇一） |
| meta.規格.案例檔.路徑 | str | | ✓ | 驗收案例檔相對路徑 |
| meta.規格.案例檔.sha | str | | ✓ | 案例檔的 git commit sha 或內容 hash（不可為空） |
| meta.欄位對照 | list | | ✓ | 案例檔用語的欄位 ↔ 實機欄位映射 |
| meta.欄位對照[].規格 | str | | ✓ | 規格中的欄位名 |
| meta.欄位對照[].實機 | str / null | | ✓ | 實機中的欄位名（`信心: 找不到` 時為 null） |
| meta.欄位對照[].信心 | str | `確定`、`找不到` | ✓ | 映射確信度 |
| meta.互動模型 | dict | | ✓ | 規格互動 vs 實機互動模型 |
| meta.互動模型.規格 | str | | ✓ | 規格設計的互動方式 |
| meta.互動模型.實機 | str | | ✓ | 實機實際互動方式 |
| meta.互動模型.一致 | bool | | ✓ | 兩者是否一致 |
| cases | list | | ✓ | 測試個案清單（非空） |
| cases[].id | str | | ✓ | 測試個案 ID（全局唯一） |
| cases[].欄位 | str / null | | ✗ | 測試主要涉及的欄位（須在 meta.欄位對照 裡） |
| cases[].依賴互動模型 | bool | | ✓ | 本個案是否依賴互動模型一致性 |
| cases[].來源 | dict | | ✓ | 規格來源索引 |
| cases[].來源.文件 | str | | ✓ | 文件類別（`案例檔` 或 `ticket`） |
| cases[].來源.章節 | str | | ✓ | 章節號 |
| cases[].來源.規則章節 | str | | ✓ | 適用規則的章節號 |
| cases[].執行器 | str | `ui`、`api` | ✓ | 測試執行器（畫面或 API） |
| cases[].類型 | str | `必填`、`長度`、`唯一`、`格式化`、`狀態鎖`、`流程`、`權限`、`例外`、`範圍`、`自動帶入`、`按鈕狀態` | ✓ | 測試項目類型 |
| cases[].前置資料 | list | | ✓ | 前置條件清單 |
| cases[].前置資料[].條件 | str | | ✓ | 前置條件描述 |
| cases[].前置資料[].用途 | str | | ✓ | 條件用途 |
| cases[].步驟 | list | | ✓ | 測試步驟（非空） |
| cases[].步驟[].動作 | str | | ✓ | 動作名稱（navigate、click 等） |
| cases[].步驟[].注意 | str / null | | ✗ | 只能寫操作機制（selector／捲動／全選），禁寫結論性文字（見上方不變式 4） |
| cases[].預期 | dict | | ✓ | 預期結果 |
| cases[].預期.結果 | str | `擋下`、`放行` | ✓ | 預期系統反應（`未送出`／`不適用` 是觀察值，planner 不得預期這兩種） |
| cases[].預期.訊息 | str / null | | ✓ | 畫面真實出現的訊息文字；列數、合計、欄存在與否等非訊息事實放 `畫面斷言`，不放這裡 |
| cases[].預期.訊息比對 | str | `逐字`、`語意` | ✓ | 訊息對比方式 |
| cases[].預期.欄位變化 | list | | ✓ | 欄位變化清單（規格說「可編輯／可輸入」的欄位寫在這裡：`{欄位, 變化: 值被帶入, 值: null}`，不要用 視覺標記 的 `啟用` 表達） |
| cases[].預期.視覺標記 | list | | ✓ | 視覺標記清單 |
| cases[].預期.畫面斷言 | list | | ✗ | 第四槽，選填（舊檔無此欄合法）：查詢／清單頁的列數、合計、回第 1 頁、欄存在與否等非訊息事實 |
| cases[].預期.畫面斷言[].目標 | str | | ✓ | 要讀的畫面事實名稱（如「列數」「合計列金額」「欄:備註」）；runner 只看得到這個，不寫期望值 |
| cases[].預期.畫面斷言[].期望 | str / 數值 / null | | ✓ | 期望值；`存在`／`不存在` 時可為 null，其餘比對必填 |
| cases[].預期.畫面斷言[].比對 | str | `等於`、`包含`、`不存在`、`存在`、`數值等於`、`等於目標` | ✓ | `數值等於` 會去掉千分位逗號再比；`不存在` 要求 runner 實際為 null；`等於目標` 的 `期望` 寫同槽另一個目標名，比兩邊實際值（「修改後與修改前相同」用這個，不寫期望「是」） |
| cases[].預期.資料斷言 | list | | ✗ | 第五槽，選填：畫面讀不到的 DB 落地事實（如 `WORK_ORDER.STATUS`）。格式與 畫面斷言 相同；runner 不碰，由 fixture 跑完後唯讀查核寫 `db-check.yml` |

`期望` 不可是整段佔位符（`<該訂單單價>`、`{單號}`）——規劃時不知道的值，改用 `等於目標` 讀畫面上的來源值，或改放 資料斷言。期望也不寫個資原文（地址、email、電話、客戶名）：runner 會遮罩，逐字比對必不成立。
| cases[].寫入 | str | `無`、`建立`、`修改`、`刪除` | ✓ | 是否涉及寫入 |

**畫面斷言範例**（查詢頁「篩選後 3 列、合計 1,200、回第 1 頁」）：

```yaml
# plan.yml 預期
畫面斷言:
  - {目標: 列數, 期望: "3", 比對: 等於}
  - {目標: 合計列金額, 期望: "1200", 比對: 數值等於}
  - {目標: 目前頁碼, 期望: "1", 比對: 等於}
  - {目標: "欄:備註", 期望: null, 比對: 不存在}
# run-ui.yml rules.<TC>
畫面斷言:
  - {目標: 列數, 實際: 3}
  - {目標: 合計列金額, 實際: "1,200"}
  - {目標: 目前頁碼, 實際: "1"}
  - {目標: "欄:備註", 實際: null}
```

---

## fixtures（測試資料補妥檔）

| 鍵 | 型別 | 列舉值 | 必填 | 意義 |
|----|------|--------|------|------|
| 環境 | dict | | ✓ | 測試環境配置 |
| 環境.url | str | | ✓ | 測試環境 URL |
| 環境.租戶 | str | | ✓ | 測試租戶名稱 |
| 環境.允許寫入 | bool | | ✓ | 環境是否允許寫入（取自設定 `qa.environments[].writable`） |
| 環境.含個資 | bool | | ✓ | DB 公司名是否為真實客戶（決定遮罩與 `contains_pii`） |
| 環境.依據 | str | 非空 | ✓ | 可寫性依據，如 `config qa.environments[<name>].writable=false` |
| 環境.查證 | str | 以 `SELECT`／`WITH` 開頭的唯讀查詢（可帶一個開頭的 `[通道]`；禁中途分號與寫入字） | ✗ | 含個資的 DB 查證原文；無 DB 工具就省略，不寫敘事 |
| 解析 | list | | ✓ | 前置資料補妥紀錄（可為空） |
| 解析[].條件 | str | | ✓ | 前置資料條件 |
| 解析[].結果 | str | `找到`、`建立`、`無法備妥` | ✓ | 補妥結果 |
| 解析[].值 | dict / null | | ✗ | 找到或建立的資料（找到/建立 必須有） |
| 解析[].查詢 | str / null | | ✗ | 查詢語句 |
| 解析[].清理 | dict / null | | ✗ | 清理方式（建立 必須有） |
| 解析[].清理.方式 | str | | ✓ | 清理方式 |
| 解析[].清理.鍵 | dict | | ✓ | 清理識別鍵（欄名→值） |
| 解析[].原因 | str / null | | ✗ | 無法備妥的原因（無法備妥 必須有） |

**注意**：`解析` 陣列可為空。某些功能可能合法地完全不需要前置資料補妥。

---

## run-ui（UI 測試紀錄檔）

| 鍵 | 型別 | 列舉值 | 必填 | 意義 |
|----|------|--------|------|------|
| _meta | dict | | ✓ | 測試環境元數據 |
| _meta.url | str | | ✓ | 測試頁面 URL |
| _meta.surveyed_at | str | | ✓ | 測試時間 |
| _meta.viewport | dict | | ✓ | `{emulate: "1680x1000x2", actual: [w, h, dpr]}`，emulate 後實讀；Playwright 路徑 `emulate` 填 `註冊 1680x1000`，actual 照實讀 |
| _meta.page_closed | bool | | ✓ | 收尾 `close_page` 後 `list_pages` 確認 |
| _meta.步驟不精確 | list | | ✗ | `[{TC, 步驟, 實機}]`：步驟照做不了、實機實際要怎麼做；report.py 據此產 `plan-patch.yml`（去重） |
| _meta.browser | str | `playwright`、`chrome-devtools` | ✗ | runner 用的瀏覽器工具 |
| _meta.login_codegen | str / null | | ✗ | 登入步驟的 Playwright 程式碼；`qa_spec_input.py` 收成 spec 的登入段 |
| rules | dict | | ✓ | 個案觀察紀錄（非空） |
| rules.<case_id> | dict | | ✓ | 單一個案紀錄 |
| rules.<case_id>.結果 | str / null | `擋下`、`放行`、`未送出`、`不適用` | ✓ | 實際系統反應（null 只在步驟失敗時合法）——非送出類 TC（欄位鎖定／自動轉換／對話框開啟／列表載入等）也要依動作判 `擋下`／`放行`，`不適用` 只用在情境根本無法建構，不可因為沒有送出控制項就整條記 `不適用` |
| rules.<case_id>.訊息 | str / null | | ✓ | 實際訊息 |
| rules.<case_id>.訊息位置 | str / null | `欄位下方`、`欄位上方`、`表單頂部`、`toast`、`對話框` | ✓ | 訊息位置 |
| rules.<case_id>.欄位變化 | list | | ✓ | 欄位變化觀察 |
| rules.<case_id>.欄位變化[].欄位 | str | | ✓ | 欄位名 |
| rules.<case_id>.欄位變化[].變化 | str | `值被還原`、`值被清空`、`值被帶入`、`值被截斷`、`值被轉換` | ✓ | 變化類型 |
| rules.<case_id>.欄位變化[].值 | str / null | | ✓ | 變化後的值 |
| rules.<case_id>.視覺標記 | list | | ✓ | 視覺標記清單（必須是結構，不可是散文） |
| rules.<case_id>.視覺標記[].標記類型 | str | `紅星`、`反白`、`變色`、`禁用`、`啟用`、`圖示`、`對話框` | ✓ | 標記類型 |
| rules.<case_id>.視覺標記[].對象欄位 | str | | ✓ | 標記所在欄位 |
| rules.<case_id>.視覺標記[].值 | str / null | | ✓ | 標記內容或屬性 |
| rules.<case_id>.畫面斷言 | list | | ✗ | 對應 plan `預期.畫面斷言`，steps-only 的 `畫面斷言目標` 每項都要記一筆；缺漏＝judge 判 `無法比對` |
| rules.<case_id>.畫面斷言[].目標 | str | | ✓ | 與 steps-only 的 `畫面斷言目標` 逐字相同 |
| rules.<case_id>.畫面斷言[].實際 | str / 數值 / null | | ✓ | 從 DOM 讀到的值；畫面上找不到該元素＝null；無法取得而非找不到就不要寫該筆 |
| rules.<case_id>.描述 | str | | ✓ | 觀察說明 |
| rules.<case_id>.步驟失敗次數 | int | | ✓ | 步驟執行失敗次數（0 表無失敗） |
| rules.<case_id>.記錄讀值次數 | int | | ✓ | 欄位讀值操作次數 |
| rules.<case_id>.網路 | list | | ✓ | 網路請求清單 |
| rules.<case_id>.網路[].方法 | str | | ✓ | HTTP 方法 |
| rules.<case_id>.網路[].路徑 | str | | ✓ | API 路徑 |
| rules.<case_id>.網路[].狀態碼 | int | | ✓ | HTTP 狀態碼 |
| rules.<case_id>.codegen | str / null | | ✗ | 該 TC 成功步驟的 Playwright 程式碼（工具回應原樣）；只有 PASS 且非空的會收進 spec |

---

## db-targets／db-check（資料斷言查核）

`strip_plan.py <plan> <steps-only> <db-targets>` 在有 資料斷言 時另寫 `db-targets.yml`：`{meta, cases: {<TC>: {目標: [..], 前置條件: [..], 步驟: [..]}}}`，不含期望。fixture 跑完 runner 後依它查 DB，寫 `db-check.yml`：

| 鍵 | 型別 | 必填 | 意義 |
|----|------|------|------|
| _meta.通道 | str | ✓ | `[<DB 工具> <連線名>]` |
| rules.<case_id> | list | ✓ | 該 TC 每個資料斷言目標一筆 |
| rules.<case_id>[].目標 | str | ✓ | 與 db-targets 逐字相同 |
| rules.<case_id>[].實際 | str / 數值 / null | ✓ | 查得的值；查無列＝null；判不出是哪一列就不寫該筆（judge 判無法比對） |
| rules.<case_id>[].查詢 | str | ✓ | SQL 原文（唯讀） |

---

## run-api（API 測試紀錄檔）

| 鍵 | 型別 | 列舉值 | 必填 | 意義 |
|----|------|--------|------|------|
| _meta | dict | | ✓ | 測試元數據 |
| _meta.url | str | | ✓ | API 端點 URL |
| rules | dict | | ✓ | 個案測試紀錄（非空） |
| rules.<case_id> | dict | | ✓ | 單一個案紀錄 |
| rules.<case_id>.請求 | dict | | ✓ | HTTP 請求 |
| rules.<case_id>.請求.方法 | str | | ✓ | HTTP 方法 |
| rules.<case_id>.請求.路徑 | str | | ✓ | API 路徑 |
| rules.<case_id>.請求.body摘要 | str / null | | ✓ | 請求體摘要 |
| rules.<case_id>.回應 | dict | | ✓ | HTTP 回應 |
| rules.<case_id>.回應.狀態碼 | int | | ✓ | HTTP 狀態碼 |
| rules.<case_id>.回應.錯誤碼 | str / null | | ✓ | 應用層錯誤碼 |
| rules.<case_id>.回應.欄位 | list[str] | | ✓ | 錯誤涉及的欄位清單（字串陣列） |

---

## steps（測試步驟拆解檔）

| 鍵 | 型別 | 列舉值 | 必填 | 意義 |
|----|------|--------|------|------|
| 規格 | dict | | ✓ | 規格引用 |
| 規格.案例檔_sha | str | | ✓ | 案例檔的 git commit sha 或內容 hash（脫鉤偵測用） |
| 欄位對照 | list | | ✓ | 案例檔用語的欄位 ↔ 實機欄位映射 |
| 欄位對照[].規格 | str | | ✓ | 規格欄位名 |
| 欄位對照[].實機 | str | | ✓ | 實機欄位名 |
| 欄位對照[].信心 | str | `確定`、`找不到` | ✓ | 映射確信度 |
| cases | dict | | ✓ | 個案步驟（非空） |
| cases.<case_id> | list | | ✓ | 單一個案的步驟清單（非空） |
| cases.<case_id>[].動作 | str | | ✓ | 動作名稱 |

---

## acceptance（中性驗收案例檔）

`qa-verify` 的輸入格式，不屬於機器檔鏈；planner 讀它產 plan。完整寫法與範例見 `acceptance-format.md`，驗證：`validate.py acceptance <檔>`（`.md` 走 markdown 解析，其餘當 YAML）。

| 鍵 | 型別 | 必填 | 意義 |
|----|------|------|------|
| cases | list | ✓ | 案例清單（非空） |
| cases[].id | str | ✓ | 案例 ID（全檔唯一） |
| cases[].title | str | ✓ | 案例標題 |
| cases[].preconditions | list[str] | ✗ | 前置條件，無則省略 |
| cases[].steps | list[str] | ✓ | 操作步驟（非空） |
| cases[].expected | list[str] | ✓ | 預期結果（非空） |
| cases[].channel | str | ✗ | 通道標記，如 `ui`、`api`；markdown 寫在標題尾的 `[ui]` |
