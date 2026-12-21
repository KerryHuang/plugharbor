# Plugharbor 外掛與 skill 使用指南

[回到首頁](../README.md) · [安裝與設定](../setup/README.md) · [各 CLI 支援差異](agent-parity.md)

先安裝並啟用需要的 plugin。下方以 Claude Code 的 `/plugin:skill` 示範，請把票號、路徑、網址與版本換成自己的資料。使用其他 CLI 時，可指名完整 skill 名稱並附上同樣的任務描述。點選 skill 名稱可查完整流程與參數。

## 從任務選入口

- **客戶提出需求**：用 [discovery](#discovery) 整理訪談、試用互動原型，再用 [lifecycle](#lifecycle) 寫規格與驗收案例。
- **收到異常回報**：用 [tickets](#tickets) 分流、[browser](#browser) 重現操作、[frontend](#frontend) 查執行期錯誤。
- **多人同時改程式**：用 [agent-ops](#agent-ops) 確認分工，再用 [workspace](#workspace) 隔離分支與驗證改動。

### 多 Agent 協作模式速查

先看任務特性決定模式（簡單、單一 context 能完成的任務交給一個 agent 就夠）：

| 協作模式 | 何時用 | 對應入口 |
|---|---|---|
| **並行開發** | 任務可獨立拆分、整合成本可控（先約定共同介面契約） | [worktree](#worktree) 隔離分支＋[tower](#tower) 避撞檔；連續推進交 [unattended](#unattended) |
| **接手開發** | 額度用盡、對話過長、換 CLI 接續 | [handoff](#handoff)（五節交接檔＋自動輪替）或 `agent-dispatch` 停寫握手 |
| **審查與迭代** | 改動需獨立把關、退回修正與複測 | [agent-dispatch](#agent-dispatch) `ask.mjs --reviewer`（高風險／大改動走跨家族審查） |
| **委派協作** | 主 session 保留設計權，交出唯讀調查取摘要 | 原生 subagent 或 [agent-dispatch](#agent-dispatch) 短問答（唯讀） |
| **競合與決策** | 架構選型或高代價分岔，需多家獨立提案比較 | [agent-dispatch](#agent-dispatch) `ensemble.mjs`（匿名評比，人拍板） |

## 目錄

- [discovery](#discovery)　需求訪談與原型
- [lifecycle](#lifecycle)　規格、實作與發版
- [tickets](#tickets)　票務協作
- [ui-ux](#ui-ux)　畫面設計與審查
- [frontend](#frontend)　前端工程
- [backend](#backend)　後端工程
- [database](#database)　資料庫結構與同步
- [desktop](#desktop)　桌面應用
- [browser](#browser)　瀏覽器實測與截圖
- [delivery](#delivery)　教學與交付
- [workspace](#workspace)　Git 與工作區
- [agent-ops](#agent-ops)　多個 agent 與工作交接
- [governance](#governance)　設定與流程治理
- [transcribe](#transcribe)　錄音與逐字稿
- [doc-convert](#doc-convert)　PDF 轉檔
- [graphify](#graphify)　知識圖譜
- [research](#research)　情報與工具研究
- [blog](#blog)　部落格寫作
- [guardrails](#guardrails)　操作防護
- [session-style](#session-style)　對話風格

## discovery

**需求訪談與原型**　從會議素材釐清需求，讓受訪者確認現況與預期畫面。 [設定與說明](../plugins/discovery/README.md)

### [meeting-minutes](../plugins/discovery/skills/meeting-minutes/SKILL.md)

會後筆記零散，要整理結論與待辦。

`/discovery:meeting-minutes 整理 notes.md`

### [interview-prep](../plugins/discovery/skills/interview-prep/SKILL.md)

第二輪訪談前，區分已確認事項、推測與缺口。

`/discovery:interview-prep 依 notes.md 擬一份給倉管人員的訪談大綱，附問題來源。`

### [survey-existing-system](../plugins/discovery/skills/survey-existing-system/SKILL.md)

改版前需要現況分析文件。

`/discovery:survey-existing-system 追查退貨從送出到回補庫存的現行流程，標出例外分支。`

### [prototype-html](../plugins/discovery/skills/prototype-html/SKILL.md)

客戶想先試點流程，用假資料做成單檔 HTML。

`/discovery:prototype-html 退貨申請 --from notes.md`

## lifecycle

**規格、實作與發版**　以驗收案例串起設計、開發與實機驗證。先確認專案的規格目錄與分支策略。 [設定與說明](../plugins/lifecycle/README.md)

### [spec](../plugins/lifecycle/skills/spec/SKILL.md)

新需求要寫成可驗收的設計文件。

`/lifecycle:spec 退貨申請，含超過期限與重複送出的案例`

### [spec-check](../plugins/lifecycle/skills/spec-check/SKILL.md)

開工前比對規格、程式與資料結構，找出無法實作或測試的條件。

`/lifecycle:spec-check docs/returns-design.md`

### [implement](../plugins/lifecycle/skills/implement/SKILL.md)

規格已定，要開分支、審查計畫並依案例實作。

`/lifecycle:implement docs/returns-design.md`

### [qa-verify](../plugins/lifecycle/skills/qa-verify/SKILL.md)

開發完成，要逐條實測單張票並產出 qa-report.md。

`/lifecycle:qa-verify APP-42`

### [release](../plugins/lifecycle/skills/release/SKILL.md)

準備發版或線上急修，依序檢查分支、品質、合併與 CI。

`/lifecycle:release release 1.4.0`

## tickets

**票務協作**　先設定 ticket.tool 並確認看板權限。開票、回覆與批次驗收都可能寫入外部系統。 [設定與說明](../plugins/tickets/README.md)

### [feedback-triage](../plugins/tickets/skills/feedback-triage/SKILL.md)

一次收到多項回饋，要逐項分成錯誤、改善或新功能。

`/tickets:feedback-triage notes.md`

### [triage](../plugins/tickets/skills/triage/SKILL.md)

已有單張票，要確認問題是否成立、追根因或轉入規格流程。

`/tickets:triage APP-42`

### [ticket-create](../plugins/tickets/skills/ticket-create/SKILL.md)

問題已確認，要建立一張可重現的票。

`/tickets:ticket-create 退貨頁連按兩次送出會建兩張單，預期只建一張。`

### [ticket-ops](../plugins/tickets/skills/ticket-ops/SKILL.md)

其他 skill 需要讀票、留言或改階段時使用的共用介面。

由 ticket-create 等流程依 ticket.tool 選擇對應操作，使用者從上層流程進入。

### [ticket-reply](../plugins/tickets/skills/ticket-reply/SKILL.md)

開發者在票上提問，需要逐題確認回覆草稿並同步規格。

`/tickets:ticket-reply APP-42`

### [qa-sweep](../plugins/tickets/skills/qa-sweep/SKILL.md)

有一批指派給自己的待測票，先預覽範圍，再決定是否正式驗收並回寫。

`/tickets:qa-sweep --dry-run`

### [ticket-report](../plugins/tickets/skills/ticket-report/SKILL.md)

週會需要上週進度、本週計畫與票務明細。查當日卡點可改用 daily。

`/tickets:ticket-report weekly`

## ui-ux

**畫面設計與審查**　調整使用者看得見的版面、互動與錯誤回饋。 [設定與說明](../plugins/ui-ux/README.md)

### [designing-ui](../plugins/ui-ux/skills/designing-ui/SKILL.md)

新增或修改畫面時，依受眾與裝置設計操作流程。

`/ui-ux:designing-ui 為手機設計退貨確認視窗，含送出失敗與返回操作。`

### [auditing-ui](../plugins/ui-ux/skills/auditing-ui/SKILL.md)

既有頁面要做唯讀審查，按嚴重度列出問題與依據。

`/ui-ux:auditing-ui 退貨確認頁`

## frontend

**前端工程**　處理元件分工、狀態、翻譯與執行期問題。 [設定與說明](../plugins/frontend/README.md)

### [frontend-architecture](../plugins/frontend/skills/frontend-architecture/SKILL.md)

頁面愈寫愈大，需釐清元件、狀態與資料取得的責任。

`/frontend:frontend-architecture 檢查訂單頁的依賴方向，提出拆分順序。`

### [component-logic](../plugins/frontend/skills/component-logic/SKILL.md)

多個元件重複同一套邏輯，想抽成可重用單元。

`/frontend:component-logic 抽出兩個列表共用的分頁邏輯，保留各自的 API 呼叫。`

### [i18n](../plugins/frontend/skills/i18n/SKILL.md)

切換語言後仍混有原文，需找出硬寫字串。

`/frontend:i18n 掃描結帳頁和插值訊息，按功能整理翻譯 key。`

### [runtime-debug](../plugins/frontend/skills/runtime-debug/SKILL.md)

能重現問題，需要用 DevTools 追查前端原因。

`/frontend:runtime-debug 在測試站追查列表空白，比對 console、API 回應與頁面狀態。`

## backend

**後端工程**　從分層與資料模型一路處理到 API、排程和測試。 [設定與說明](../plugins/backend/README.md)

### [layered-architecture](../plugins/backend/skills/layered-architecture/SKILL.md)

新增功能前要決定每層職責和依賴方向。

`/backend:layered-architecture 列出退款用例各層要新增的類別與 DI 註冊位置。`

### [domain-model](../plugins/backend/skills/domain-model/SKILL.md)

舊表欄位名與業務名稱不同，要建立實體映射。

`/backend:domain-model 依訂單表定義 Order，標示型別、必填與驗證規則。`

### [cqrs](../plugins/backend/skills/cqrs/SKILL.md)

讀寫需求不同，要分開處理命令與查詢。

`/backend:cqrs 拆分取消訂單與查詢訂單，標明交易範圍和事件。`

### [data-access](../plugins/backend/skills/data-access/SKILL.md)

要實作安全的查詢、動態排序與分頁。

`/backend:data-access 為訂單列表寫參數化查詢，限制可排序欄位。`

### [api-endpoint](../plugins/backend/skills/api-endpoint/SKILL.md)

要定義對外端點的請求、回應和錯誤契約。

`/backend:api-endpoint 新增退貨申請端點，列出驗證錯誤與重複送出的狀態碼。`

### [background-job](../plugins/backend/skills/background-job/SKILL.md)

定時任務可能失敗重跑，需避免重複處理。

`/backend:background-job 設計每日對帳排程，說明重試和冪等策略。`

### [unit-testing](../plugins/backend/skills/unit-testing/SKILL.md)

服務缺少分支測試，要決定哪些依賴需要模擬。

`/backend:unit-testing 為退款服務補上逾期、重複申請與成功案例。`

## database

**資料庫結構與同步**　提供資料庫種類、版本與相關 SQL。套用變更前先確認目標環境、備份及回退方式。 [設定與說明](../plugins/database/README.md)

### [schema-conventions](../plugins/database/skills/schema-conventions/SKILL.md)

建表或寫 view 時要統一命名與約束。

`/database:schema-conventions 檢查 orders.sql 的主鍵、稽核欄位與軟刪除設計。`

### [migration](../plugins/database/skills/migration/SKILL.md)

結構變更要審查正向與回滾 SQL。

`/database:migration 為訂單新增備註欄，產生 migration 與回退腳本，先不套用。`

### [orm-sync](../plugins/database/skills/orm-sync/SKILL.md)

資料庫已變更，要依實際 schema 校正 ORM。

`/database:orm-sync 比對訂單實體和測試庫，列出金額精度及可空性差異。`

### [schema-docs](../plugins/database/skills/schema-docs/SKILL.md)

報表欄位來源不清楚，需要 Markdown 對照文件。

`/database:schema-docs 解析 sales_view.sql，列出來源表、關聯與計算公式。`

## desktop

**桌面應用**　分開處理畫面邏輯與各平台的安裝包。 [設定與說明](../plugins/desktop/README.md)

### [mvvm](../plugins/desktop/skills/mvvm/SKILL.md)

畫面事件與業務邏輯混在一起，需要整理繫結。

`/desktop:mvvm 把儲存按鈕改成 ViewModel 命令，處理忙碌狀態。`

### [build-publish](../plugins/desktop/skills/build-publish/SKILL.md)

準備跨平台發佈，要確認版號、簽章與產物。

`/desktop:build-publish 列出 Windows 和 macOS 的建置驗證與打包步驟。`

## browser

**瀏覽器實測與截圖**　操作執行中的系統需要瀏覽器 MCP。正式環境只做唯讀操作。 [設定與說明](../plugins/browser/README.md)

### [live-drive](../plugins/browser/skills/live-drive/SKILL.md)

從使用者操作重現問題。跑端到端測試用 e2e，探索介面用 explore。

`/browser:live-drive investigate https://example.com/orders 切到第二頁後篩選條件消失`

### [annotate-screenshot](../plugins/browser/skills/annotate-screenshot/SKILL.md)

手冊截圖要標出操作位置並遮蔽個資，保留原圖。

`/browser:annotate-screenshot orders.png 框出匯出按鈕，遮住姓名欄。`

## delivery

**教學與交付**　以可操作的測試環境製作教材，先準備示範帳號與假資料。 [設定與說明](../plugins/delivery/README.md)

### [operation-manual](../plugins/delivery/skills/operation-manual/SKILL.md)

要交付含標註截圖的手冊與訓練簡報，並整理規格落差。

`/delivery:operation-manual https://example.com/orders`

### [demo-video](../plugins/delivery/skills/demo-video/SKILL.md)

已有旁白和操作步驟，要錄製 MP4 影片與 SRT 字幕。

`/delivery:demo-video 訂單查詢 https://example.com/orders`

## workspace

**Git 與工作區**　從開工前查慣例、隔離分支到提交與清理，按工作階段選用。 [設定與說明](../plugins/workspace/README.md)

### [convention-first](../plugins/workspace/skills/convention-first/SKILL.md)

在陌生專案加功能，先找可沿用的寫法。

`/workspace:convention-first 找兩個現有匯出功能，比對後再寫訂單匯出。`

### [worktree](../plugins/workspace/skills/worktree/SKILL.md)

需要並行修另一個分支，或移除已知的工作目錄。

`/workspace:worktree 為 fix/export 建立獨立 worktree，先檢查分支是否已被占用。`

### [tmp-scratch](../plugins/workspace/skills/tmp-scratch/SKILL.md)

測試產物或中間檔需要暫放與清理。

`/workspace:tmp-scratch 安排這次匯出比對的暫存目錄，標明何時清理。`

### [cross-platform](../plugins/workspace/skills/cross-platform/SKILL.md)

腳本換作業系統就失敗。

`/workspace:cross-platform 檢查安裝腳本的路徑大小寫、換行、編碼與 shell 語法。`

### [quality-check](../plugins/workspace/skills/quality-check/SKILL.md)

合併前要確認建置、測試和型別檢查結果。

`/workspace:quality-check 跑專案品質檢查，按阻擋程度整理失敗項目。`

### [commit](../plugins/workspace/skills/commit/SKILL.md)

一組修改已完成，要核對差異並依 Conventional Commits 提交。

`/workspace:commit 只提交匯出修正與對應測試，排除其他改動。`

### [submodule-relay](../plugins/workspace/skills/submodule-relay/SKILL.md)

子模組與上層 repo 都要同步，或懷疑指標倒退。

`/workspace:submodule-relay 比對 pull 前後的子模組指標，確認上層引用的提交已推送。`

### [triage-branch-cleanup](../plugins/workspace/skills/triage-branch-cleanup/SKILL.md)

分支和 worktree 太多，要交叉核對 PR 與票務狀態。

`/workspace:triage-branch-cleanup 列出可清理項目與依據，逐項確認後再刪。`

### [cleanup-audit](../plugins/workspace/skills/cleanup-audit/SKILL.md)

要排定技術債優先順序，只盤點程式碼。

`/workspace:cleanup-audit 掃描最近一個月的重複實作、未用程式與超大檔案。`

## agent-ops

**多個 agent 與工作交接**　team 管工作歸屬，tower 查同一個 repo 的修改範圍，agent-dispatch 負責派工。 [設定與說明](../plugins/agent-ops/README.md)

### [project-setup](../plugins/agent-ops/skills/project-setup/SKILL.md)

Claude Code 專案缺設定，或不同 CLI 看到的 skill 不一致。

`/agent-ops:project-setup 檢查專案設定，列出 Codex 共用設定缺少的項目。`

### [agent-mesh-check](../plugins/agent-ops/skills/agent-mesh-check/SKILL.md)

新機器或登入變更後，要驗證各 CLI 能否互相呼叫。

`/agent-ops:agent-mesh-check --full`

### [team](../plugins/agent-ops/skills/team/SKILL.md)

跨專案找負責人或認領工作卡。

`/agent-ops:team 顯示團隊看板，找出匯出功能由誰負責。`

### [tower](../plugins/agent-ops/skills/tower/SKILL.md)

多個 session 同時動工，需避開相同檔案。

`/agent-ops:tower 查目前有哪些 session 在改訂單模組。`

### [agent-dispatch](../plugins/agent-ops/skills/agent-dispatch/SKILL.md)

任務範圍明確，想交給另一個 CLI。

`/agent-ops:agent-dispatch 請另一個 agent 唯讀審查匯出流程，回報風險與檔案位置。`

### [unattended](../plugins/agent-ops/skills/unattended/SKILL.md)

離開前安排連續工作，先指定可做範圍與停止條件。

`/agent-ops:unattended 依 roadmap 依序補測試，遇到需求疑義就停，不合併或部署。`

### [handoff](../plugins/agent-ops/skills/handoff/SKILL.md)

對話已長，任務還沒完成，要保存進度與接續步驟。

`/agent-ops:handoff order-export`

### [usage-report](../plugins/agent-ops/skills/usage-report/SKILL.md)

想知道近期各 CLI 的用量分布，取得 HTML 圖表與解讀。

`/agent-ops:usage-report 7d`

## governance

**設定與流程治理**　新對話一開始就太長用 context-diet，只有當前對話太長用 context-hygiene。 [設定與說明](../plugins/governance/README.md)

### [config-doctor](../plugins/governance/skills/config-doctor/SKILL.md)

Claude Code 設定或 hook 行為異常，先快速檢查使用者與專案設定。

`/governance:config-doctor --quick`

### [context-diet](../plugins/governance/skills/context-diet/SKILL.md)

每次啟動都載入太多內容，需量測來源。

`/governance:context-diet 列出常駐規則與 skill 描述的占用量，提出精簡順序。`

### [context-hygiene](../plugins/governance/skills/context-hygiene/SKILL.md)

長對話反覆碰到同一錯誤，或即將切換任務。

`/governance:context-hygiene 整理已排除的假設，判斷哪些內容要留給下一輪。`

### [tidy-memory](../plugins/governance/skills/tidy-memory/SKILL.md)

記憶索引過長、連結失效或內容互相矛盾。

`/governance:tidy-memory 找出孤兒檔與過時記憶，附證據供我確認。`

### [feedback-review](../plugins/governance/skills/feedback-review/SKILL.md)

使用者多次糾正相同行為，需檢視回饋佇列。

`/governance:feedback-review 驗證上輪修正，再把新回饋分群提出修改建議。`

### [retrospective](../plugins/governance/skills/retrospective/SKILL.md)

想驗收上輪流程改善成效，再分析反覆發生的問題。

`/governance:retrospective 先驗到期指標，再整理根因與改善提案。`

## transcribe

**錄音與逐字稿**　使用本機 Whisper。若需要會議結論與待辦，可把逐字稿交給 discovery 的 meeting-minutes。 [設定與說明](../plugins/transcribe/README.md)

### [transcribe](../plugins/transcribe/skills/transcribe/SKILL.md)

有音檔要轉成帶時間戳的 Markdown。現場錄音可用 record。

`/transcribe:transcribe meeting.wav --out notes.md`

## doc-convert

**PDF 轉檔**　需要保留原始排版時，透過回轉比對檢查內容與版面。 [設定與說明](../plugins/doc-convert/README.md)

### [pdf-converter](../plugins/doc-convert/skills/pdf-converter/SKILL.md)

表單要轉成可編輯的 Word。試算表可改用 excel，製作佔位符範本可加 --template。

`/doc-convert:pdf-converter form.pdf --to word`

## graphify

**知識圖譜**　從資料夾建立互動圖譜、分析報告和 GraphRAG JSON。 [設定與說明](../plugins/graphify/README.md)

### [graphify](../plugins/graphify/skills/graphify/SKILL.md)

文件分散，想找出主題群與跨文件關聯。已有圖譜時可加 --update 增量更新。

`/graphify:graphify docs/`

## research

**情報與工具研究**　從外部資訊找出適合現有工作流程的做法。 [設定與說明](../plugins/research/README.md)

### [ai-radar](../plugins/research/skills/ai-radar/SKILL.md)

想看近期 AI 動態與可採納項目。數字代表回溯天數。

`/research:ai-radar 7`

### [plugin-harvest](../plugins/research/skills/plugin-harvest/SKILL.md)

要比較某領域的外部 plugin，取得逐項可審核的改進提案。

`/research:plugin-harvest 文件轉換 --top 3`

## blog

**部落格寫作**　從工作紀錄整理出可公開的文章。收集素材前先確認 Google Drive 存取權與可分享範圍。 [設定與說明](../plugins/blog/README.md)

### [blog-capture](../plugins/blog/skills/blog-capture/SKILL.md)

剛完成實驗，想保留結果供日後寫作。

`/blog:blog-capture 把這次效能實驗整理成素材包，存到 Google Drive 的 blog-inbox。`

### [write-post](../plugins/blog/skills/write-post/SKILL.md)

已有素材或草稿，要定題、改寫與交稿。

`/blog:write-post 用效能實驗素材寫一篇給初學者的文章，說明測量限制。`

### [publish-check](../plugins/blog/skills/publish-check/SKILL.md)

文章準備上線或剛部署完，需要驗證。

`/blog:publish-check 發布前檢查個資、Git 狀態與 build，先不推送。`

## guardrails

**操作防護**　透過 hook 檢查高風險 Git 操作、提醒重複失敗並提供桌面通知。啟用後照常操作，遇到攔截時依提示檢查指令與變更範圍。 [設定與說明](../plugins/guardrails/README.md)

此 plugin 只有 hook，沒有需要手動呼叫的 skill。

## session-style

**對話風格**　透過 hook 提醒回覆語言、提問格式與 context 用量，並協助設定標題。對話壓縮後可依提示找回交接檔。 [設定與說明](../plugins/session-style/README.md)

此 plugin 只有 hook，沒有需要手動呼叫的 skill。
