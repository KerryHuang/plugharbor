# Shared Preludes — 常駐卡

> 每個 skill 都載，故只留要點；案例與細節在 `shared-preludes-details.md`（同名節，命中才讀）。

## 核心原則：問題漏斗——實證 → 顧問 → 使用者
每個要決定的問題依序過三層，前一層解得掉就不往下送：
1. **實證**：先用真實證據驗證**問題本身**。除了查現行方案（①同族既有產出 ②專案慣例 ③上游文件／`analysis/` ④現行 codebase），涉及資料語意或行為的一定要拿一手證據：舊系統原始碼（附行號）、測試環境 DB 實查（SELECT 帶 `DB_NAME()`）、實機畫面／列印／匯出、現行系統行為。證據推翻問題前提 → 撤題；證據直接給出答案（對齊舊系統、平台先例）→ 採用並標依據。
2. **顧問**：實證後仍有判斷空間的（domain 邊界、口徑取捨、方案選擇），問使用者前交顧問（`discovery-domain-advisor`）分流；顧問能裁定的就定案（`拍板`＝顧問）。舊系統移植以舊系統為最終驗收基準，顧問只能往對齊舊系統裁定。
3. **使用者**：只剩前兩層解不了的——偏離舊系統、業務／商業取捨、不可逆、顧問與 SA 意見相左、證據不足。題目附「實證查到什麼、顧問怎麼看」。
**平台／UI 慣例以現行 codebase 為準**（分頁與每頁筆數、空值與數字格式、對話框開法、匯出與列印管道等）：照既有先例直接採用並標檔案路徑，不提問、不記暫定、不以舊系統對齊為由偏離；無先例或先例互相衝突才問。清單見 details 同名節。

## 互動詢問規範
用 `AskUserQuestion`（其他 harness 的對照見 `harness-terms.md`）；推薦項置首標「（推薦）」；**一律一次一題**（每個裁決一次，不列清單讓人批次勾選，回報結尾的提問也一樣）；長內容先以文字收尾一回合再問。

**題目要讓沒跟上前文的人一看就懂：**
- **白話先行、代碼放括號**：表名、欄位、狀態碼、內部編號不單獨出現，先寫意思，例如「出貨單狀態（`ship_status`）」。
- **選項寫後果**：label 說選什麼，description 說選了之後會發生什麼、影響哪些人或資料、有什麼代價；不要只重述 label。
- **一題一件事**：問句要能直接回答，不把兩個決定塞進同一題。
- 對照：✗「`ship_status=B` 要對齊 D-2 嗎？」→ ✓「簡易版出貨清單比完整版少了『退回量』欄。新版要沿用簡易版的精簡欄位，還是統一用完整版？」

**需求題用具體例子問**：一句話帶過的需求題，使用者常答「都可以」或答錯，因為看不到後果。
1. **例子來源**（優先序）：測試環境的真實單據 → 現行系統的實際輸出 → 標明「假設情境」的自造例。落檔時人名改角色。
2. **題型**：情境（誰、何時、數字）→ 問畫面該顯示什麼 → 選項寫結果與代價。例（虛構）：「小林訂了 500 個、已出 300、退回 20，清單的『未出量』要顯示 220 還是 200？」選項：「220：退回視同沒出，業務會再排出貨」「200：退回另走退貨單，未出量不動」。
3. **順序**：先問正常情況，真的會分岔才追邊界，不一次丟所有極端值。
4. **落檔**：確認過的例子直接寫成驗收條件的正反例，後續 QA 沿用同一筆。

## 核心原則：不猜測
先找答案→找不到才問（附建議）→確認後才寫→寫前總清查。當下問不到（subagent 無法問人、使用者暫不答）就在原處標 `[NEEDS CLARIFICATION: 具體問題]`，不自行補值；完稿前清零，殘留即 `spec-check` BLOCKER。不用其他變體（如 `[需要澄清]`）。

## 核心原則：分析嚴謹度閘
下結論（需新建／沒有／根因是 X）前逐項過六條閘：來源查齊、深度到源頭、現況對齊、維度齊全、domain 邊界必叫顧問、證據優先；結論標 Confirmed／Likely／Unknown。全文與踩雷索引見 `analysis-rigor.md`。

## 核心原則：權威來源優先序
①範本與一手證據定格式與結論 ②既有同類產出只給在地化參數 ③`analysis/*.yml`／他人結論只是線索。動手前問：我照的是範本，還是某人上次的產出？

## 核心原則：決策回寫的掃描義務
回寫前列全部落點（設計文件含 `## 變更紀錄`、`analysis/*.yml`、上游既定敘述）。硬性四條：契約異動先枚舉現行契約；yml 與規格同批更新；以語意全檔 grep 不用行號；**取代不追加**——舊敘述必刪，回寫後正文淨增 >10% 在設計文件「決定」記一條理由。

## Step 0.3: Plugin 版本對版
起頭與每個硬性停點，比對已載入的 plugin 版本與 marketplace（`plugharbor`）最新版本。跨 patch 一行告知；跨 minor 以上停下建議 `/reload-plugins`。查不到 marketplace 資訊則略過。

## 核心原則：技術中立
只寫做什麼、輸入輸出、規則與**約束**；選型與**手段**（framework、快取、鎖、佇列、儲存位置、併發原語、重試做法）由 RD／PG 決定——規格遇到手段層問題寫成 **TD 留置**（約束＋現況＋陷阱，記在設計文件「決定」、`（拍板：待實作）`），不定案；完工後回寫、TD 轉已定案並註「完工回寫：實作對齊」。

## Step 0.5: Docs 同步
若 docs 在獨立 repo，開工前先 pull 一次（每 session 一次）；docs 在本 repo 則略過。

## Step 0.6: 落檔位置
規格一律落 `spec.dir`（見 spec Step 0，不分模組）。會議記錄看 `publish-target`（見 `config.md`）；開發流程產物（ADR／code review／debug／brainstorming 草稿）依專案既有目錄慣例落檔；
除 `spec.dir` 外**一律不得自建 docs 第一階目錄**，都不適用就問使用者。

## Step 0.7: Graphify 查詢（選配）
依 `graphify-integration.md` Query 區塊，同功能每 session 一次，未安裝靜默跳過。

## Step 0.8: 分析落檔與共用
勘察一律落 `{spec.dir}/analysis/`：DB 結構事實 `db-analysis.yml` 全站共用，其餘（`reuse-scan.yml`／`ui-survey.md`／`consultant-notes.md`）每個功能一份放 `analysis/<feature>/`，下游先讀同功能的檔只補缺，不沿用別的功能的結論。每筆記 `source`／`scanned_at`；否定結論標 `confirmed`／`not_found_by`。**`db-analysis.yml` 首段 `_index:` 列 tables，下游 `grep -n '^  {TABLE}:'` 只讀該表段**。

## 顧問桌
唯一定義在 `consultant-desk.md`。

## PDF 轉檔通則
一律 `doc-convert:pdf-converter`，產出放功能 docs 目錄；沒裝見下節「可選依賴」。

## 可選依賴
本 plugin 單獨安裝就能用；其他 plugin（`superpowers`、`browser-docs`、`toolkit`、同套的 lifecycle／tickets／discovery 等）都是可選。標註與換假資料工具在 delivery。判斷有沒有裝：可用 skill／agent 清單有 `<plugin>:<名稱>` 才算有（Pi 的名稱不帶前綴，看 `<名稱>`），派工回報找不到 subagent_type 或 skill 也視為沒裝。沒裝時照下表降級，並在回報一行告知「未安裝 <plugin>，已改用 …」，不另外發明近似做法：

| 用到 | 哪裡 | 沒裝時 |
|---|---|---|
| `browser-docs:browser-surveyor`、`live-drive` | spec 蒐證步驟的畫面勘察 | 跳過勘察，標「未取得畫面證據」續行，改依既有規格與程式碼推導 |
| `doc-convert:pdf-converter` | PDF 轉 Word／Excel | 停下告知需安裝 doc-convert，或請使用者提供可編輯原檔；仍不土法手轉 |
| `toolkit:agent-dispatch` | 顧問討論的 herdr／Herdr.app pane 模式的補充說明（`mux.py` 與版面腳本已隨本 plugin） | 照 `advisor-discussion.md` 做；只有不在 herdr 內（`mux.py env` 的 `backend` 是 `none`）才改 subagent 模式 |
| `superpowers:writing-plans` | implement 的規劃到收尾 | 照 `lifecycle:implement` 的極簡退路，並建議安裝 superpowers |
| `tickets:ticket-ops` 等票務 skill | implement 收尾同步票、qa-verify 開缺陷票、spec 回寫票、operation-manual 當場開票 | 只更新清單，把要開或要改的票列給使用者，不呼叫票務工具，並建議安裝 tickets（設定有 `ticket:` 區塊時，重跑 `setup/install-project.sh <專案根> lifecycle` 會自動補裝） |
| `lifecycle:spec`、`spec-check`、`implement` | triage、survey-existing-system、ticket-reply、ticket-create 建議下一步 | 只給建議與要點（規格、驗證、實作），只印出建議的指令，不叫用 |
| 顧問 `discovery:discovery-domain-advisor`、勘察 `discovery:discovery-scout` | triage 根因分析、顧問桌（consultant-desk） | 可用清單裡沒有該 agent 就跳過顧問層（勘察改由主 session 直接查），結論標 Likely、該題交使用者 |
| `tickets:triage`、`feedback-triage` | meeting-minutes、interview-prep、survey-existing-system 建議分流 | 列出建議與要點，請使用者裝 tickets 或手動分流 |
| `discovery:meeting-minutes` | feedback-triage、ticket-report 引用會議記錄 | 請使用者貼上會議內容或記錄檔路徑 |

## 引用方式（在 SKILL.md 中）
`> 核心原則 / 前置步驟：依 ${CLAUDE_PLUGIN_ROOT}/references/shared-preludes.md。`
