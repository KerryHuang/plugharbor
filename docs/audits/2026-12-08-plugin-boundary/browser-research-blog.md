# 健檢報告：browser-docs／research／blog

範圍：`plugins/browser-docs`（3 skill、2 agent）、`plugins/research`（3 skill）、`plugins/blog`（3 skill）。唯讀盤點，路徑皆相對 ``。

## 0. 結論摘要

| plugin | 版本 | 公司版立場 | 建議 |
|---|---|---|---|
| browser-docs | 0.3.7 | live-drive、browser-surveyor、annotate-screenshot：A／B；pdf-converter：A；plugin 名稱涵蓋太窄、能力三分 | 拆成兩個 plugin（瀏覽器操作與截圖／PDF 轉檔），或至少把 pdf-converter 搬出；不建議再細拆 |
| research | 0.7.0 | graphify：A（但授權待查）；plugin-harvest：B；ai-radar 週版：B 偏 C；ai-radar 每日版：C（plugharbor 維護自動化） | 每日版整套（daily.py、work_profile.py、install-daily.sh、daily.md）移出公開 plugin；ai-radar 與 plugin-harvest 的「基準 repo」邏輯保留為設定 |
| blog | 0.2.1 | write-post、publish-check：B（讀專案 `posts.md`）；blog-capture：C（寫死 Google Drive `blog-inbox`、個人／公司二分） | 個人流程性質濃，建議移出公開 marketplace（或降為個人 user 層 plugin）；公司版不採用 |
| 外洩 | — | 三個 plugin 對本機黑名單（`.leak-denylist`，34 條規則）零命中 | 見 §5 |

## 1. browser-docs

### 1.1 逐項判讀

| 項目 | 核心職責 | 行數 | 過寬？ | 公司版 |
|---|---|---|---|---|
| `live-drive`（skill） | 判環境安全，派 `browser-surveyor` 操作運行中系統，收斂成報告 | 130 | 否；三模式（investigate／e2e／explore）只是派工參數，產出模板在 `references/modes.md` | A（登入設定檔讀 `.claude/live-drive.local.md`，鍵名固定，已是 B） |
| `browser-surveyor`（agent） | 走到畫面、記錄、截圖、量測、落證據檔 | 268 | 偏寬：四模式（survey／capture／investigate／measure，`agents/browser-surveyor.md:112-163`）加個資紅線（214-228）；agent 定義 268 行偏長，但單一職責（只觀察不解讀）成立 | B |
| `annotate-screenshot`（skill） | 以 spec 在既有截圖上畫框、編號、遮罩，或合成示意圖 | 92 | 否 | A |
| `pdf-converter`（skill） | PDF 轉 Word／Excel，附回轉驗證迴圈與範本模式 | 144 | 否，但獨立於瀏覽器 | A |
| `doc-fidelity-reviewer`（agent） | 讀 verify-report 與 diff PNG，給修正指示或放行 | 57 | 否 | A |

### 1.2 plugin 名稱與內容對不對得上：對不上

plugin.json description 寫「瀏覽器實機操作與文件轉檔」（`plugins/browser-docs/.claude-plugin/plugin.json:4`），把兩個領域硬湊成一個名字 `browser-docs`。實際是三塊：

1. **瀏覽器實機操作**：`live-drive`、`browser-surveyor`、`scripts/browser-doctor.py`、`references/browser-setup.md`、`browser-tooling.md`、`find-chrome.sh`。
2. **截圖標註與脫敏**：`annotate-screenshot`、`scripts/annotate.py`、`anonymize-page.js`、`references/annotate-spec.md`、`anonymize-before-capture.md`。需要截圖來源，但技術上只依賴 Pillow，不依賴瀏覽器。
3. **PDF 轉 Word／Excel**：`pdf-converter`、`doc-fidelity-reviewer`、`skills/pdf-converter/scripts/*`。與瀏覽器零關係：依賴 pymupdf、python-docx、openpyxl、Word／LibreOffice（`README.md:17-19`）。

「docs」一字只有第三塊對得上，且 pdf-converter 的依賴與瀏覽器 MCP 完全不重疊：想用 PDF 轉檔的公司被迫連帶載入 chrome-devtools 相關說明，反之亦然。使用者端也有訊號：`browser-docs` 被當成「瀏覽器」plugin 使用，toolkit 的 `test_disabled_skills.py` 全拿 `live-drive` 當例子。

建議的拆法（對外引用面小，改動成本可控）：

- `browser-docs` 改名／縮為 **browser**（live-drive、browser-surveyor、annotate-screenshot 及其 scripts、references）。annotate 留在這邊，因為它的輸入就是 surveyor 的截圖，且 `annotate-spec.md` 的座標系章節與 `browser-tooling.md` 耦合（影像寬 ÷ `innerWidth`）。
- **pdf-converter + doc-fidelity-reviewer 搬出**，成 `doc-convert`（或併入未來的文件類 plugin）。
- 引用面：`pdf-converter` 被 tickets、discovery、lifecycle、delivery 的 `shared-preludes.md:62,70`（四份同步副本）以 `browser-docs:pdf-converter` 呼叫並已寫「沒裝見下節可選依賴」退路；改名時只需改這四份副本與 `scripts/ci/shared-copies.json`。

⚠ 另一個合理選擇是不拆、只把名稱改成中性名（如 `browser-tools`），pdf-converter 當雜項。但那就是把不相干的能力放同一個安裝單位，與「能力邊界清楚」的目標不合，不推薦。

### 1.3 與其他 plugin 的重疊

| 對象 | 重疊內容 | 判斷 |
|---|---|---|
| `delivery:manual-explorer`（agent，404 行，`plugins/delivery/agents/manual-explorer.md`） | 同樣是 chrome-devtools 逐畫面記錄元素／預設值／驗證訊息並截圖；`browser-surveyor` 的 `survey`／`capture` 模式（`browser-surveyor.md:114-141`）做的就是這件事 | 高度重疊。差別只有：manual-explorer 要求環境 `writable: true`、會建「操作手冊示範用」資料、輸出固定到 `.tmp/operation-manual/`；surveyor「永不送出」。兩者的瀏覽器連線、isolated context、登入、截圖落地規則是各寫一份。`operation-manual/SKILL.md:15` 自己寫了分工，但只是文字宣告 |
| `lifecycle:qa-runner-ui`（agent，`plugins/lifecycle/agents/qa-runner-ui.md`） | 同樣 chrome-devtools、同樣「只觀察不判定」、同樣唯讀降級（Enter／press_key 限制幾乎逐字相同：對照 `browser-surveyor.md:22` 與 `qa-runner-ui.md` 的 `<law>` 區塊） | 高度重疊。寫入權限判定來源不同（surveyor 看 URL；qa-runner-ui 看 fixtures.yml 的 `環境.允許寫入`） |
| `frontend:runtime-debug`（skill，106 行） | 用 chrome-devtools 看 console／network／state；但它是主 session 直接操作（前置條件寫「dev server」，改用 `claude-in-chrome` 登入頁面），`live-drive` 規定主 session 不碰瀏覽器、一律派 surveyor | 重疊在工具層，職責不同（前者診斷前端程式、後者蒐證）。但兩者對「瀏覽器怎麼接、怎麼隔離」各說各話：`runtime-debug` 沒引用 `browser-docs` 的 `browser-setup.md` |
| `delivery` 的 `annotate.py`、`annotate-spec.md`、`anonymize-before-capture.md`、`anonymize-page.js` | 完整複製（md5 相同） | 已有同步機制：`scripts/ci/shared-copies.json:79-92`，`validate.py` 檢查。合規 |
| `harness-terms.md` | 5 個 plugin 各一份（browser-docs、tickets、discovery、lifecycle、delivery），md5 一致 | 同上，`shared-copies.json:72-76` 管 |

根因：「瀏覽器怎麼接、怎麼隔離、環境怎麼判唯讀」這層基礎設施只有 browser-docs 有完整規範（`browser-setup.md`、`browser-tooling.md`、`safety.md`、`browser-doctor.py`），但其他三個消費者（delivery、lifecycle、frontend）各自複寫了一份 agent 規則，只用文字引用 browser-docs（`lifecycle/.../browser-modes.md:7,9`、`delivery/.../operation-manual/SKILL.md:122-125`）。三處「正式環境唯讀、不按 Enter」的規則已經分叉（來源判定不同）。

建議：不合併 agent（領域不同、tool 清單不同），但把「瀏覽器基礎設施」抽成 browser plugin 的唯一規範來源，其餘三個 plugin 的 agent 保留各自的環境判定依據，其餘（連線、isolated、截圖落地）改引用。manual-explorer 與 browser-surveyor 的 `capture`／`survey` 模式可評估合併（manual-explorer 專有的只有「建測試資料」與「第二模式加紅框重拍」）。這屬於後續工作，不阻擋拆 plugin。

### 1.4 耦合與退路

- browser-docs 不宣告 dependencies（`plugin.json` 只有 name／version／description／author／license），符合規範。
- 其他 plugin 引用 browser-docs 的退路都有寫：`shared-preludes.md:69-70`（surveyor／live-drive 退路為「標未取得畫面證據續行」；pdf-converter 退路為「停下告知需安裝」）。
- `scripts/test_manifest.py` 防 package.json 與 plugin.json 版本漂移，但 `package.json` 只是為了 pi 載入。
- `annotate-screenshot/SKILL.md:18,32` 要求座標由 `browser-surveyor`（`mode: measure`）量：annotate 與 surveyor 是軟耦合，沒有退路寫「沒有 surveyor 時自己量」，但寫了「沒座標就請 surveyor 量」，等同硬依賴同 plugin 的 agent；因為同 plugin 內，沒有違規。若拆 plugin，annotate 必須跟 surveyor 同組。

### 1.5 公司版寫死內容（C 級）

| 位置 | 內容 | 說明 |
|---|---|---|
| `skills/live-drive/SKILL.md:49-50`、`references/safety.md:7-8`、`agents/browser-surveyor.md:22` | 以網域含 `-test`／`-staging`／`.local` 判斷可寫環境，其他一律唯讀 | 這是個人／特定公司命名慣例，通用但公司的測試環境網域命名可能不同。建議抽成設定（設定檔列出可寫網域 pattern），預設值才是現在這組 |
| `agents/browser-surveyor.md:220-221` | 寫明「部分專案的測試環境會定期從正式機還原」 | 通用警語，保留 |
| `references/anonymize-before-capture.md:32-41,79-80`、`scripts/anonymize-page.js:42-48` | 登入租戶名一律換成「示範公司」；範例用了假店名 | 屬 operation-manual 流程的產物（已查證與 delivery 副本相同）。通用但「示範公司」「操作手冊示範用」字串寫死，公司可能要改 |
| `references/browser-setup.md`、`scripts/browser-doctor.py:9-10` | MCP 標準註冊含 `--viewport 1680x1000` | 個人偏好的視窗尺寸；`live-drive/SKILL.md:93` 也寫 `emulate 1680x1000x2`。可設定化 |
| `scripts/annotate.py:36-43`、`pdf-converter/references/generation-guide.md:19-25,89` | 字型 fallback 含 PingFang、微軟正黑體、標楷體、新細明體 | 台灣繁中環境預設，通用但帶地區假設 |
| `README.md:42` | 登入設定檔路徑 `.claude/live-drive.local.md` | 已是設定，B 級 |

### 1.6 建議

1. 拆：瀏覽器組（live-drive、surveyor、annotate-screenshot、browser-doctor 與 references）留下，改名 `browser`；pdf-converter 與 doc-fidelity-reviewer 另成 plugin。
2. `-test`／`-staging` 環境判定抽成設定。
3. 其他三個 plugin 的瀏覽器 agent 規則（連線、isolated、截圖落地）改成引用 browser plugin，減少三處分叉。
4. `browser-surveyor` 268 行，可把「個資紅線」（214-228）與「證據檔格式」（174-212）搬到 references，agent 本體留契約與流程。非必要，不急。

## 2. research

### 2.1 逐項判讀

| 項目 | 核心職責 | 行數 | 過寬？ | 公司版 |
|---|---|---|---|---|
| `graphify` | 把資料夾建成知識圖譜並查詢 | SKILL 77；references 共 1180（pipeline 672、query 299、modes 209） | 單一職責成立（建圖＋查圖），但 `pipeline.md` 672 行是上游改寫版（`SKILL.md:9`「這份是 graphify 的改寫版，不是上游原版」）；`--neo4j-push`、`--mcp`、`--wiki`、`--obsidian`、`--svg` 等輸出選項一大串（`SKILL.md:17-42`） | A，但授權待查（見下） |
| `ai-radar` | 每週掃 AI 情報、反查設定、對帳採納待辦 | SKILL 134 + daily 相關 1000+ 行程式 | **過寬**。見 §2.2 | 週版 B 偏 C；每日版 C |
| `plugin-harvest` | 搜尋外部 plugin、深讀、提案、核准後套用、鎖定檔追蹤上游 | SKILL 148；`harvest.py` 270；`plugin-eval.md` 107 | 偏寬：四模式（領域、單一 repo、`--lean`、`--check-lock`）。其中 `--lean` 是為 ai-radar 週報存在；`--check-lock` 是獨立的上游檢查。但主線單一（吸收外部做法），可保留 | B（基準 repo 由 `ai-radar-plugin-baseline` 或當前 repo 決定，`plugin-eval.md:10-13`） |

### 2.2 ai-radar：三件獨立工作被塞在一個 skill

description 就有五個分句（`SKILL.md:3`，約 330 字）：大廠更新掃描、設定反查、知識庫稽核、採納待辦對帳、每日版。實際是：

1. **週報掃描**（區塊 1、2）：WebSearch 掃大廠 changelog 與社群，通用。
2. **設定反查**（區塊 3，`SKILL.md:62-79`）：掃 `~/.claude/` 與專案 `.claude/`。與 toolkit `config-doctor` 的分工已明寫（`SKILL.md:68`），本區塊只做「新發現→現行設定」。與 `toolkit:context-diet` 無重疊（後者量測 context 體積）。
3. **plugin 排行**（區塊 4，`SKILL.md:81-85`）：整段是交棒 plugin-harvest `--lean`，ai-radar 本身不做。
4. **知識庫稽核**（區塊 5，`SKILL.md:87-99`）：**依賴一個本 repo 不存在的 skill `update-knowledge-base`**（grep 全 `plugins/` 只有 `research/references/adoption-backlog.md` 與 `ai-radar/SKILL.md` 提到）。它是某個 DB 專案的私有 skill，寫在公開 plugin 的正文，且內容提到 L1／L2／L3 與 DB 漂移。條件式（沒有就略過），不違規，但屬專案層內容外洩進通用 skill。
5. **採納待辦對帳**（`SKILL.md:101-111`）：與 plugin-harvest 共用 `references/adoption-backlog.md`。
6. **每日版**（`SKILL.md:22-23`，`references/daily.md`，`scripts/daily.py` 630 行、`test_daily.py` 546 行、`work_profile.py` 173 行、`install-daily.sh` 45 行）：與週報在流程上無關，只共用 backlog 檔。

### 2.3 ai-radar 寫死的個人環境

| 位置 | 內容 | 級別 |
|---|---|---|
| `scripts/daily.py:19-20,82-86` | 預設路徑：輸出 `~/.claude/ai-radar`、repo `~/Work/projects/plugharbor`、worktree `~/Work/projects/plugharbor-radar`、blog `~/Work/projects/blog`（皆可由環境變數覆寫） | C，預設值即個人目錄慣例 |
| `scripts/daily.py:40`、`scripts/install-daily.sh:10-11` | launchd 標籤 `com.plugharbor.ai-radar-daily`、`~/Library/LaunchAgents`；只支援 macOS（`install-daily.sh:35`） | C，平台綁定 |
| `scripts/daily.py:353`、`references/daily.md:17,20` | 白名單是「`public-tools.txt` 加上 plugharbor 自己 main 上 marketplace 的 plugin 名」；改動範圍限 `plugins/`、`docs/`、`.claude-plugin/`；驗證用 repo 的 `scripts/ci/validate.py`；黑名單走 `~/.config/plugharbor/leak-denylist` | C。每日版**只能對 plugharbor 這個 repo 運作**，等於 plugharbor 的維護自動化，不是通用能力 |
| `scripts/daily.py:424`、`skills/plugin-harvest` 的 `references/plugin-sources.md:9` | 讀個人 blog repo 的 `data/tech-snapshots/<日期>.json`（`$RADAR_BLOG`） | C，依賴 blog repo 的私有資料格式；檔案不存在就略過，所以不影響他人使用 |
| `scripts/work_profile.py:3-5` | 掃 `~/.claude/projects` 的 transcript 統計 skill／CLI／MCP 使用 | B，通用做法，但會把使用資料變成每日版輸入，由白名單過濾（`references/public-tools.txt`，內容含 herdr、superpowers 等個人工具名，屬 C） |
| `references/public-tools.txt` | 18 個工具名白名單（claude-code、codex、pi、agy、herdr、superpowers…） | C，個人工具組 |
| `SKILL.md:64-67` | 掃描範圍含 user 層 `~/.claude/`、專案 `.claude/`；`ai-radar-output`、`ai-radar-extra-scan` 是 `CLAUDE.md` 宣告鍵 | B：已用設定鍵做可客製（`CLAUDE.md` 鍵名帶 `ai-radar-` 字首） |
| `references/sources.md` | 預設來源（Anthropic、OpenAI、Google、Cursor、Copilot、Reddit、HN） | B，已標「可自由增刪」 |

結論：**週版**除了區塊 5 與 user 層設定路徑假設外是通用的；**每日版**整套（約 1400 行程式與測試＋ `daily.md` 65 行）是 plugharbor 作者的個人維護自動化，公司拿到只能刪。

### 2.4 graphify、ai-radar、plugin-harvest 是不是同一個能力群

- **plugin-harvest 與 ai-radar：同群（情報與採納）**。共用 `references/adoption-backlog.md`、共用 `<OUT>`、ai-radar 區塊 4 直接讀 plugin-harvest 的 SKILL.md 照做（`SKILL.md:82-83`，因為被 `disable-model-invocation` 擋住，只能讀檔，這是耦合的痕跡）。
- **graphify：不同群**。建圖與查圖的對象是任意資料夾，跟情報雷達無關；`research` 這個 plugin 名只是「探索與研究」的概括（README 開頭「探索與研究用的三個 skill」）。讀者會因名稱以為 graphify 是 AI 情報工具。lifecycle／tickets／discovery／delivery 另外各有一份 `references/graphify-integration.md`（`scripts/ci/shared-copies.json:113-116` 同步）把 graphify 當選配依賴，這個使用面其實比 ai-radar 大。
- 另外：`graphify/SKILL.md:9` 自述是「上游改寫版」，`pipeline.md:655` 還保留上游作者的 sponsor 連結，但 plugin 內沒有授權聲明或來源版本；`harvest-lock.json`（repo 根）是 plugin-harvest 採納外部做法的紀錄機制，不確定 graphify 是否登記。⚠ 未驗證：上游授權是否允許改寫並於 MIT 倉庫再散布，公司版採用前需查（我沒有網路查證）。

建議的 plugin 邊界：

- `graphify` 獨立（或併入任何「知識／文件」類 plugin）。
- `plugin-harvest` ＋ `ai-radar` 週版留在 research（可改名 `radar`），共用 backlog。
- ai-radar 每日版整套移到 plugharbor 的 `setup/` 或 `scripts/`（它本來就是 plugharbor 維護用，且 `install-daily.sh` 從主 checkout 執行）。

### 2.5 plugin-harvest 與 toolkit 的 config-doctor／context-diet 是否重疊

不重疊，互補而非競爭：

| 對象 | 它做什麼 | 與 plugin-harvest 的關係 |
|---|---|---|
| `toolkit:config-doctor` | 健檢既有設定的跨層一致性與時效（`toolkit/skills/config-doctor/SKILL.md:12-17`）；明寫「不審第三方 plugin 內容」 | plugin-harvest 專門審第三方 plugin。分界乾淨 |
| `toolkit:context-diet` | 量測 session 常駐 context，找沒在用的 skill／plugin | plugin-harvest 是找「還沒裝的」；兩者在「該不該裝／該不該留 plugin」的決策上相鄰，但輸入完全不同 |
| `workspace:project-setup` | 裝專案層設定；`docs/superpowers/specs/2026-11-13-project-setup-design.md:24,60` 明寫不取代 plugin-harvest，但用 skills.sh API 與其單一 repo 評估規則找候選 | 輕度共用「skills.sh 查詢」做法。`plugin-harvest/SKILL.md:51` 與 setup 的 home 目錄 `shared/engineering.md:38` 各有一份 skills.sh API 呼叫說明 |

有一個值得追的關聯：toolkit 與 setup 的使用者層規則 `engineering.md:38` 直接叫用 `/research:plugin-harvest`（且指示「讀 SKILL.md 照做、不能用 Skill 工具」），所以 plugin-harvest 是被 user 層規則硬接線的；公司若不裝 research，這條規則要同步刪。

### 2.6 建議

1. 每日版整套移出公開 plugin（或搬到 plugharbor 自己的 `setup/`）。
2. ai-radar 區塊 5（`update-knowledge-base`）與 `adoption-backlog.md` 裡對應段落刪除或搬回使用該 skill 的專案。
3. 把 `graphify` 拆出 research。
4. ai-radar description 縮短（目前 330 字，列了五個區塊與每日版）。常駐 context 不應變長，只能變短。
5. 區塊 4 的「讀檔照做」改成明確宣告：這是兩個 skill 的合併點，建議 `plugin-harvest` 的 `--lean` 與 ai-radar 區塊 4 的交棒關係寫成雙向引用並加同步測試。
6. 授權：graphify 的上游授權與來源版本補在 plugin README（⚠ 未驗證上游授權）。

## 3. blog

### 3.1 逐項判讀

| skill | 核心職責 | 行數 | 過寬？ | 公司版 |
|---|---|---|---|---|
| `blog-capture` | 把當前 session 成果收成素材包存 Google Drive `blog-inbox/`，並交接給寫文章的 session | 80 | 偏寬：收素材（2）、公司專案去識別化（3）、Drive 上傳（4）、跨 session 交接（5，用 herdr＋`toolkit:agent-dispatch`）是四件事 | C |
| `write-post` | 定題、蒐集素材、寫白話初稿、檢查、交稿 | 43 | 否 | B（站台資訊讀專案 `.claude/rules/posts.md` 或 `AGENTS.md`，`write-post/SKILL.md:8-9`） |
| `publish-check` | 上線前檢查與上線後驗證 | 42 | 否 | B（push 分支、部署平台、測試指令依專案 rule，`publish-check/SKILL.md:9`） |

### 3.2 是否個人用途，是否違反「只寫通用內容」

先講結論：**blog-capture 違反，write-post／publish-check 勉強過關。**

證據：

- blog-capture 把 Google Drive 資料夾名稱 `blog-inbox` 寫死（`SKILL.md:65-68`；`write-post/SKILL.md:14,43` 也引用 `blog-inbox/` 與 `blog-inbox/done/`）；沒有設定鍵可換名稱或換儲存位置（沒有 Drive 時只能貼在回覆，「不要改存到其他地方」，`SKILL.md:68`）。
- 流程假設使用者有「個人專案／公司專案」二分，且要把公司專案「去識別化」後才能公開（`SKILL.md:10-17,53-61`）：這是個人部落格作者的流程，不是公司的流程；公司內部技術文章通常不需要去識別化，要的是審查。第 1 步以 git remote 是否指向「公司內部的 git 主機」判斷，是個人環境假設。
- 第 5 步把交接目標限定為「有 `.claude/rules/posts.md` 的專案」，並依賴 `~/.claude.json` 記錄過的專案（`scripts/find_blog_project.py:13-24`），再用 herdr 開 worker（`SKILL.md:75`，已寫退路：沒裝 toolkit 或不在 herdr 內就提醒使用者）。
- `write-post` 的結構預設「真實場景開場→第二段講結論→分段→收穫→名詞解釋」（`write-post/SKILL.md:24`）與「每個專有名詞都有白話解釋」是個人文風偏好，雖有「專案規則有規定就以它為準」的覆寫。
- README 開頭自述「plugin 本身不內建任何站台資訊」（`README.md:3-4`），這個設計是對的，也是為什麼 write-post／publish-check 勉強過關。

CHANGELOG 佐證個人性質：

- 0.2.0（`CHANGELOG.md:11-12`）：起因寫「使用者 2026-11-18 收完素材後要求直接接到寫文章的專案開新 session」，並把 blog 裝在 user 層。
- 0.2.1（`CHANGELOG.md:7`）：「blog 退回專案層（撤回 0.2.0 的 user 層安裝）。起因：使用者 2026-11-18 決定保留 claude.ai 帳號層的個人版 blog-capture（claude.ai 對話也要用），兩份並存時 Claude Code 可能觸發到沒有自動交接的那份；改由個人版補上同樣的交接步驟。本 plugin 的 blog-capture 第 5 步保留，供只裝 plugharbor 的人使用。」
- 目前 `setup/lib.sh:35` 的 `PH_USER_PLUGINS="toolkit research browser-docs workspace"` 沒有 blog，與 0.2.1 一致。

### 3.3 與 claude.ai 個人版的關係

- 現況是**同名同功能兩份並存**：plugin 版（`blog:blog-capture`）與 claude.ai 帳號層的個人版（`blog-capture:blog-capture`，本 session 的 skill 清單即可見，其 description 內含使用者姓名，與 plugin 版的「使用者」不同）。兩份在同一個 session 同時載入時 description 重複，toolkit 也有 `disabled_skills` 觸發提示之類的檢查會同時看到兩個。
- 兩份內容已經分叉：0.2.1 起因就是「個人版沒有自動交接，要由個人版補」，而記憶也寫「交接步驟改動要同步貼到 claude.ai」。這是一份手動同步的副本，沒有任何 CI 檢查（`scripts/ci/shared-copies.json` 沒有涵蓋 blog；claude.ai 那份根本不在 repo）。
- 判斷：plugin 版的存在理由只剩「只裝 plugharbor 的人也能用」（0.2.1 自述）。但目前看不到除作者外的使用者；公開 marketplace 上這個 plugin 對公司沒有價值。

### 3.4 耦合與退路

- blog 不宣告 dependencies。叫用其他 plugin 皆有退路：`toolkit:agent-dispatch` 沒裝或不在 herdr 內「跳到第 6 步提醒使用者」（`SKILL.md:75`）；Google Drive connector 缺時貼在回覆（`SKILL.md:68`）。合規。
- `write-post/SKILL.md:35` 開 subagent 驗稿沒指定 model（派工模型紀律：可降 sonnet），小問題。
- `scripts/__pycache__` 有 `.pyc` 被放在 plugin 目錄（`blog/skills/blog-capture/scripts/__pycache__/`），不是 blog 獨有，browser-docs、research 也有；已驗 `git ls-files` 0 筆且被 gitignore，不進版控。

### 3.5 建議

1. **blog-capture 移出公開 marketplace**（改放個人 user 層 plugin 或專案 repo），或抽成設定：素材收件位置（Drive 資料夾名／本機路徑／repo 目錄）、去識別化開關與規則來源、交接專案的標記檔名（目前寫死 `.claude/rules/posts.md`）。不抽就違反「只寫通用內容」。
2. `write-post`、`publish-check` 保留，但合併是否合理值得評估：publish-check 42 行，是「部署前個資掃描＋push＋驗證」，與 `lifecycle:release`（部署）及 `delivery` 的重疊待另一份報告判斷。
3. 解決 plugin 版與 claude.ai 版並存：二選一，不要兩份都留（0.2.1 已知問題）。若選 claude.ai 版為主，plugin 版整個 blog plugin 可刪（write-post／publish-check 另行安置）。

## 4. 重疊與歸屬彙整

| 項目 | 現況 | 建議 |
|---|---|---|
| browser-docs ←→ delivery:manual-explorer、lifecycle:qa-runner-ui | 三份瀏覽器 agent 規則分叉 | 瀏覽器基礎設施以 browser plugin 為唯一規範；agent 各留，評估 manual-explorer 與 surveyor 合併 |
| browser-docs 的 pdf-converter | 與瀏覽器零關係 | 拆出 |
| research 的 graphify | 與情報雷達無關，且被 4 個 plugin 當選配依賴 | 拆出，獨立 |
| research 的 ai-radar 每日版 | plugharbor 維護自動化 | 移出公開 plugin |
| research 的區塊 5 | 引用不存在的 `update-knowledge-base` | 刪除或搬回專案 |
| blog-capture | 個人流程 | 移出公開 marketplace |
| blog（plugin 版）←→ claude.ai 個人版 | 同名並存、手動同步 | 二選一 |
| toolkit config-doctor／context-diet ←→ plugin-harvest | 不重疊 | 保留 |

## 5. 外洩風險檢查

方法：以本機黑名單 `.leak-denylist`（repo 根目錄，34 條規則，含 regex）逐檔比對 `plugins/browser-docs`、`plugins/research`、`plugins/blog`（排除 `__pycache__`）；另用 grep 查絕對路徑、email、內網 IP、使用者姓名。不貼出命中值。

- 黑名單命中：**0 筆**（三個 plugin 全部檔案）。⚠ `~/.config/plugharbor/leak-denylist`（AGENTS.md 建議位置）不存在，只有一個 0 位元組的 `with-home` 檔；我用的是 repo 根目錄 `.leak-denylist`（gitignore）。若這是唯一一份，換機器或重新 clone 會失效（0.7.0 起因就是這件事）。
- 絕對路徑 `/Users/`、`/home/`：只出現在 `research/skills/ai-radar/scripts/daily.py:179`（外洩偵測規則本身）與 `browser-docs/scripts/test_browser_doctor.py:42-49`（Windows 路徑，使用假名 `John Doe`、`username`，屬範例）。
- 個人 email：只有 `t@example.com`（`test_harvest.py:13-14`、`test_daily.py:27-28`，測試用）；`daily.py:179` 是 email 偵測的正規式。
- 內網 IP：`test_daily.py:460` 的 `10.0.0.1` 是反向測試資料。
- 使用者姓名：只出現在 `plugin.json` 的 `author.name`、README 的 marketplace URL（GitHub 帳號，倉庫本身是公開的），屬預期。
- 個人網域、blog 網域、公司名稱：黑名單比對 0 命中；`anonymize-before-capture.md:41` 的「青禾商行」是示範用假店名（⚠ 未驗證是否為真實店家；從上下文「導覽列 `<App>` │ 青禾商行」看是範例）。
- 非洩漏但值得知道的個人環境耦合：`research` 預設路徑 `~/Work/projects/plugharbor`、`~/Work/projects/blog` 等（`daily.py:83-85`）屬環境慣例而非個資；`public-tools.txt` 列出作者使用的工具組。
- `__pycache__/*.pyc` 在工作樹內存在，但 `git ls-files` 0 筆、`git check-ignore` 確認被忽略，不進版控。

## 6. 回報用發現（精簡）

見回傳訊息。
