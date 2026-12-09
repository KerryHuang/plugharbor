# 瀏覽器工具分工：先偵測、再依情境選 chrome-devtools／Playwright／Claude in Chrome

日期：2026-12-09　狀態：已核准（2026-12-09 計畫階段補定見文末）

## 起因

使用者 2026-12-09 要求：先判斷電腦裝了哪些瀏覽器工具，再依情境決定用哪一個，並把 Playwright 納進來（「可重跑的 e2e 測試」）。使用者給的用法建議（原話）：

- 新功能做完要驗收，例如請假表單送出、首頁卡片顯示：用 Playwright 跑一遍流程並截圖。
- 頁面慢、API 報錯、console 出現紅字：用 chrome-devtools 看 network、console，或錄一段 trace。
- 要操作 Gitea PR 網頁或其他需要登入的後台：用 Claude in Chrome。拿它測本機網站是大材小用，也比較冒險。

現況：agent 一律綁 chrome-devtools（`--isolated`），Claude in Chrome 只給主 session，Playwright 只在 delivery 的 demo-video 錄影時用 `playwright-core`。browser-doctor 只檢查 chrome-devtools。本機已於 2026-12-09 在 Claude Code 與 Codex 的 user 層註冊 Playwright MCP（`npx -y @playwright/mcp@latest --isolated --headless --viewport-size 1680x1000`）。

## 目標

1. 一張情境 → 工具的分工表，所有瀏覽器相關 skill／agent 照它選，不再各寫各的。
2. 開工前偵測：這台機器、這個 CLI 有哪些工具可用；缺了照安裝分級處理（見「偵測與安裝」），不跳過瀏覽器步驟硬做。
3. 驗收（qa-verify）與 e2e（live-drive 的 e2e 模式）改用 Playwright MCP 操作，並把通過的案例寫成目標專案既有 Playwright 設定下的 spec，無頭重跑一次確認綠燈。

## 非目標

- 不做跨瀏覽器（Firefox／WebKit）相容測試。
- 不在沒有 Playwright 的專案自動加測試框架：要先問。
- demo-video 的錄影引擎（`playwright-core` 腳本）不改。
- chrome-devtools 的隔離規則（`isolatedContext`、pageId、emulate）不改，只縮小它的適用情境。

## 反目標（做到了也算失敗）

- 產出的 spec 含帳號、密碼、token，或寫死某個環境的完整網址。
- Claude in Chrome 被用來測本機或測試環境網站。
- 某台機器少裝一種工具，整個流程就停擺（有替代工具時要退回並說明）。
- 同一 session 兩個 agent 同時操作 Playwright MCP，互相踩到分頁或登入狀態。

## 分工表（終點狀態）

| 情境 | 工具 | 理由 |
|---|---|---|
| 驗收、e2e：照步驟跑流程、截圖、產可重跑測試（qa-verify 三個 agent、live-drive e2e 模式） | Playwright MCP | 使用者指定；`--codegen` 讓每個動作附 Playwright 程式碼，可收成 spec |
| 除錯：頁面慢、API 報錯、console 紅字、trace、前端 state（live-drive investigate／explore、frontend:runtime-debug） | chrome-devtools | network／console 細節與 performance trace 只有它有 |
| 需要使用者既有登入的後台：Gitea PR 網頁、第三方管理後台（主 session 人機互動） | Claude in Chrome | 沿用使用者已登入的 Chrome；只限主 session（Codex 沒有、同 session 無隔離） |
| 操作手冊截圖（delivery manual-explorer） | chrome-devtools（不變） | 不屬於三個情境；維持現狀，主控裁決 |

退路（主控裁決）：首選工具不可用時——驗收／e2e 退回 chrome-devtools（只產報告與截圖、不產 spec，報告註明）；除錯退回 Playwright MCP（`--caps devtools` 未開時沒有 network 細節，報告註明）；Claude in Chrome 不可用時不退回別的工具，請使用者自己操作或改在 isolated 瀏覽器內登入，因為另外兩個工具拿不到使用者的登入。

## 偵測與安裝

- **browser-doctor 擴充**：`--host claude|codex|both` 之外，輸出改成逐項列 `chrome-devtools`、`playwright` 兩個 MCP 的註冊狀態（有沒有、是否 `--isolated`），整體 OK／FAIL 依呼叫端要的工具判定（新增 `--need chrome-devtools|playwright|any`，預設維持只看 chrome-devtools 以相容舊呼叫）。Playwright MCP 標準註冊：`npx -y @playwright/mcp@latest --isolated --headless --viewport-size 1680x1000`（Windows 用 `cmd /c npx …`，比照 chrome-devtools）。
- **Claude in Chrome**：只能在 session 內知道，用 `ToolSearch("select:mcp__claude-in-chrome__tabs_context_mcp")` 判斷；doctor 不檢查。
- **目標專案的 Playwright**：有 `playwright.config.{ts,js,mjs,cjs}` 且 `package.json` 有 `@playwright/test` 才算「既有 Playwright」，testDir 從 config 讀。
- **安裝分級**（沿用 skill-deps-preflight 已定案）：MCP 註冊與 Node 屬系統級，先問；專案內 `npm install` 輕量、不問；`npx playwright install` 下載瀏覽器屬大檔，先問。Playwright MCP 預設用系統 Chrome，裝了 Chrome 就不必下載。
- 各 skill 的 `deps.json`：live-drive 增 `playwright`（kind mcp、tier ask，e2e 模式才必要）；qa-verify 增 `playwright`（必要）、chrome-devtools 改為選配（退路用）。

## qa-verify 改動

- qa-planner、qa-fixture、qa-runner-ui 的 `tools` 從 `mcp__chrome-devtools__*` 換成 Playwright MCP 對應工具（`browser_navigate`、`browser_snapshot`、`browser_click`、`browser_type`、`browser_fill_form`、`browser_select_option`、`browser_press_key`、`browser_take_screenshot`、`browser_evaluate`、`browser_network_requests`、`browser_console_messages`、`browser_wait_for`、`browser_tabs`、`browser_close` 等，實作時以 `@playwright/mcp` 實際工具清單為準）。退路用的 chrome-devtools 工具保留在清單內。
- **隔離**：Playwright MCP 一個 session 一個瀏覽器；`browser_tabs(action: new, isolatedContext: <名>)` 可開獨立 context（2026-12-09 實測 cookie／localStorage 互不可見），但所有工具沒有分頁 id、一律作用在「目前分頁」。規則：同一 session 的 Playwright agent **一律依序派、不並行**；每個 agent 開場用自己的 `isolatedContext` 開分頁、自己登入，收尾關自己開的分頁並回報 `分頁已關`。chrome-devtools 的四條規則只在退路時適用。
- **viewport**：註冊時 `--viewport-size 1680x1000`；回報仍附實讀 `[innerWidth, innerHeight, devicePixelRatio]`（DPR 不再固定 2，截圖倍率照實讀）。
- **步驟 DSL**：詞彙不變，執行語意改寫成 Playwright 對應（例：`fill` 在 Playwright 是整欄取代，原本「先全選」的權宜做法在 Playwright 路徑不需要；保留給 chrome-devtools 退路）。
- **產 spec**（新 Step，判定與報告之後）：
  1. runner 在 `run-ui.yml` 每條 TC 新增 `codegen`：該 TC 成功步驟的 Playwright 程式碼（取自工具回應的 codegen 段，原樣）。
  2. 新腳本 `emit_spec.py`：只收 PASS 的 TC，把 codegen 包成 `test('<TC 編號> <標題>', async ({ page }) => { … })`，一個案例檔一支 spec，檔名 `<功能碼>.qa.spec.ts`，寫到目標專案 testDir 下（目錄已有同名檔就覆寫前先列差異、經使用者同意）。
  3. 機械清理：登入步驟的帳號密碼換成 `process.env.<ENV>_USERNAME`／`_PASSWORD`（名稱照 `qa.environments` 的環境名大寫）；環境網址換成相對路徑並依賴 config 的 `baseURL`（config 沒設 baseURL 就用 `process.env.BASE_URL`）。清理後掃描 spec，出現任何 `qa.local.md` 內的值即拋錯、不落檔。
  4. 用專案自己的指令無頭跑這支 spec 一次（`npx playwright test <檔> --reporter=line`），結果寫進報告；失敗不改 spec、在報告列出，由使用者決定。
  5. 專案沒有既有 Playwright：產到工作區 `.tmp/qa-verify/<…>/spec/`，報告問要不要初始化，不自行 `npm init playwright`。
- `steps.yml` 快取維持（下輪零探索仍有用）；validate.py 對 `run-ui.yml` 的 `codegen` 欄做格式檢查（字串、可空）。

## live-drive 改動

- e2e 模式改由 Playwright MCP 執行：browser-surveyor 的 `tools` 加上 Playwright MCP 工具，派工 prompt 寫明「e2e 模式只用 Playwright 工具，其餘模式只用 chrome-devtools」（主控裁決：不另開新 agent，以免常駐 description 增加）。
- e2e 產出照 qa-verify 同一套 emit_spec 規則（複製一份腳本並加同步測試，因為 plugin 必須能單獨安裝）。
- investigate／explore 不變。
- `references/browser-tooling.md` 的「誰用什麼」表換成本設計的分工表；`browser-setup.md` 加 Playwright MCP 標準註冊與 Codex 寫法。

## 其他引用

- `frontend:runtime-debug`：拿掉「需登入頁面改用 claude-in-chrome」，改為「在 chrome-devtools 的 isolated 瀏覽器內自己登入；要沿用使用者既有登入的外部後台才用 Claude in Chrome」。
- 各 plugin 的 `harness-terms.md` 若有瀏覽器工具對照，補 Playwright MCP 一列。
- `docs/agent-parity.md`：Playwright MCP 在 Claude Code／Codex 可用；pi、agy 未驗證。

## 驗收

- AC-1：browser-doctor 在「兩個 MCP 都註冊」「只有 chrome-devtools」「只有 playwright」「都沒有」四種假設定下，輸出與 exit code 符合 `--need` 的定義（單元測試）。
- AC-2：emit_spec.py 對含登入步驟的 codegen 產出不含 `qa.local.md` 任何值、網址為相對路徑；含秘密時拋錯不落檔（單元測試）。
- AC-3：在一個有 Playwright 的範例專案（scratchpad fixture，靜態頁＋假登入）跑 qa-verify：三個 agent 用 Playwright MCP 完成、產 spec、無頭重跑綠燈；`run-ui.yml` 通過 validate。
- AC-4：同一案例在沒有 Playwright MCP 的設定下走退路：chrome-devtools 完成驗收、不產 spec、報告註明。
- AC-5：全 repo grep：除錯情境的 skill 沒有指向 Playwright、驗收情境沒有指向 Claude in Chrome；分工表只有 browser-tooling.md 一份正本，其他地方引用它。
- AC-6：validate.py exit 0；改到的 plugin 版號與 CHANGELOG 同步（qa-verify、agent 工具清單改變算 BREAKING：lifecycle major，browser 0.x 升 minor）。

## 做法比較（已選）

- **A. 首次用 chrome-devtools 探索、存 steps.yml，再由腳本轉成 Playwright spec**：沿用快取、不動隔離規則；代價是要寫 DSL→Playwright 轉譯器。未選。
- **B. runner 改用 Playwright MCP 即時操作，用 codegen 收成 spec**：使用者 2026-12-09 選定。工具與情境一致；代價是隔離規則要改寫成「依序派」、agent 工具清單與 doctor 要改。
- **C. runner 邊探索邊寫 Playwright 腳本**：找元素只能反覆跑腳本，成本高、不穩。未選。
- 接點：使用者選「接在 live-drive e2e 模式」而非另開 skill（不增常駐 context）；使用者選「qa-verify 一起改」。

## 使用者裁決（2026-12-09）

1. 調整起因：把 Playwright 納進來。
2. Playwright 負責可重跑的 e2e 測試。
3. 測試檔寫進目標專案既有的 Playwright 設定。
4. 接在 live-drive e2e 模式，不另開 skill。
5. qa-verify 一起改。
6. qa-verify 的 runner 改用 Playwright MCP（做法 B）。
7. 驗收跑完用 codegen 產 spec 進專案。
8. 本機安裝 Playwright（已完成：Claude Code、Codex user 層註冊）。

## 主控裁決（待確認）

- qa-planner、qa-fixture 也改用 Playwright MCP（一次驗收只用一種工具）。
- manual-explorer 維持 chrome-devtools。
- 首選工具不可用時的退路規則（見分工表下方）。
- Playwright MCP 註冊用 `--isolated --headless --viewport-size 1680x1000`。
- browser-surveyor 加 Playwright 工具、不新增 agent。
- spec 檔名 `<功能碼>.qa.spec.ts`、秘密換 `process.env`、網址靠 `baseURL`。

## 實作者檢查後補定（主控裁決，2026-12-09）

- **codegen**：`@playwright/mcp` 的 `--codegen` 預設就是 `typescript`（已用 `--help` 確認），標準註冊不必另加；doctor 若看到 `--codegen none` 判 FAIL（產 spec 需要它）。
- **MCP server 名稱**：標準名固定 `playwright`（agent `tools` 前綴 `mcp__playwright__`）；doctor 找不到 `playwright` 這個名稱就判未註冊，不認別名，比照 chrome-devtools。
- **doctor 輸出**：每個工具一行 `<工具> OK|FAIL|MISSING <原因>`，最後一行整體 `OK`／`FAIL <原因>`（依 `--need`）；`--need any` 是任一可用即 OK，逐項行讓 skill 判斷退路。不帶 `--need` 時只看 chrome-devtools，輸出維持舊的單行，相容現有呼叫。
- **spec 每條 test 自給自足**：emit_spec 把 runner 第一次登入的 codegen（秘密換 `process.env`）抽成 `test.beforeEach` 登入；每條 TC 的 test 只放該 TC 自己的步驟。fixture 準備的前置資料不在 spec 內重建：spec 檔頭註解列出依賴的前置資料（取自 fixtures.yml 的鍵名，不含值），資料不在時測試會紅，屬預期。只收 PASS 的 TC。
- **chrome-devtools 有、Playwright 路徑要補的能力**：
  - 確認對話框：用 `browser_handle_dialog`，規則同現行（唯讀只按取消）。
  - emulate：現行只用來定 viewport，由註冊的 `--viewport-size` 取代；步驟 DSL 若出現行動裝置等其他 emulate 需求，該案例退回 chrome-devtools 跑、不產 spec，報告註明。
  - header 遮罩：Playwright MCP 沒有 `--redact-network-headers`，runner 的 `網路` 欄只記方法、URL、狀態碼（現行規則本來就只要這些），禁止把 `browser_network_requests` 的 headers 或回應內文寫進任何檔案或回傳。
- **版號**：lifecycle 升 major（agent 工具清單與 deps.json 必要依賴改變）；browser 升 minor；frontend 只改文字升 patch。

## 計畫階段實測與補定（2026-12-09）

以 `@playwright/mcp` 0.0.86 實測，細節見 `docs/superpowers/plans/2026-12-09-browser-tool-selection.md` 同名節。

- codegen：動作回應含 `### Ran Playwright code` 段（```` ```js ```` 圍欄、一行一個 `await …;`）；`browser_close`、`browser_evaluate` 也會產碼，收 spec 時濾掉。
- 隔離：有 `isolatedContext`、無分頁 id，見上方「qa-verify 改動 → 隔離」。
- 汙染：預設把快照寫進工作目錄的 `.playwright-mcp/`；標準註冊加 `--output-dir <絕對暫存路徑>`，doctor 缺此旗標只警告。
- 使用者裁決：spec 從 plan 補訊息斷言（`預期.訊息比對 = 逐字` 且訊息非空才補）；live-drive e2e 在可寫環境、經使用者確認後可送出，刪除與批次仍禁止。

## 留給實作者

- Playwright MCP 工具的確切名稱與參數（以安裝版本的工具清單為準），DSL 動作對照表的細節。
- codegen 段落在工具回應裡的確切格式與擷取方式（實測後寫進 runner 指示）。
- browser-doctor 解析 Playwright MCP 註冊的細節（Windows `cmd /c` 形式）。
