# 開發主線健檢：lifecycle／tickets／discovery／delivery

審查日：2026-12-08。唯讀，沒改 repo。`python3 scripts/ci/validate.py` 實跑 exit 0（14 plugin 通過），所以下列「副本不同步」類問題目前都不存在，問題在設計而非漂移。
路徑縮寫：`P/` ＝ `plugins/`。

## 0. 結論先行

1. 四個 plugin 能各自單獨安裝，tickets→lifecycle 的 44 次引用不是硬依賴。但這個數字是誤導：38 行 `lifecycle` 字樣只有 8 行在 skill／agent 內，且全是「建議下一步」；其餘是 `.plugharbor/lifecycle.yml` 檔名、共用 references 副本、pipeline.md 說明（§1）。
2. 真正的結構問題是共用素材的副本：四個 plugin 帶 85 份副本、約 700 KB（tickets 256 KB、discovery 224 KB、delivery 176 KB、lifecycle 62 KB），由 shared-copies.json 驗證同步（§2）。**delivery 沒有任何 skill／agent 引用其中的 10 份 references 與 4 支腳本（約 130 KB 死重）**（§2.3）。

> ⚠️ 主控複核（2026-12-08）：從 skill／agent 出發做遞移追引用，這 10 份 references 都還能經由其他 references 的文字連到（例如 operation-manual → harness-terms → …），4 支腳本中 `manual_brand.py`、`deps_bootstrap.py` 是以 import 名稱被引用。「可直接刪」不成立；要裁剪得逐條確認每條引用鏈是不是只是「另見」。
3. 4 組重複 agent 是「複製＋改名」，有同步檢查，也合乎 repo 規範；差異只有檔名與內文的 agent 名稱。問題是 discovery 為了 1 句「選用」引用就複製 307 行的 domain-advisor（§2.1）。
4. lifecycle 的 architect／developer／reviewer／tester 沒有任何 lifecycle skill 派發，只被 backend／frontend／unattended 使用。歸屬錯誤，建議搬走（§3）。
5. 公司版：票務工具可換但只實作 Linear／GitHub（Jira 只有未實測範例），沒有擴充點，公司接 Jira／Azure DevOps 要 fork tickets 並改 `ticket_backend.py`。規格範本、票描述範本、會議記錄範本都沒有「專案覆寫」機制（§7）。
6. 最該拆的：triage（單票＋批次）、qa-verify 的 `--sweep`、meeting-minutes 的錄音段；最該收斂的：operation-manual 的事故敘事（§5）。
7. cleanup-audit 不屬於「規格→驗收→發版」主線，建議搬 workspace（§6）。

---

## 1. 四者邊界與耦合

### 1.1 tickets 能不能單獨安裝：能

證據：
- `P/tickets/README.md:8` 明寫「可單獨使用，不需要 lifecycle」；`README.md:25` 把 lifecycle 列為可選。
- `plugin.json` 無 `dependencies`，`validate.py:91` 強制此規則。
- 全部 `lifecycle:` 字樣（grep `lifecycle:`，排除 CHANGELOG 與 pi/roles）共 38 行，在 skills／agents 下只有 8 行。

逐一列出 tickets 對 lifecycle 的「硬」點與退路：

| # | 位置 | 引用 | 是否硬依賴 | 退路 |
|---|------|------|-----------|------|
| 1 | `tickets/skills/ticket-create/SKILL.md:62,85` | 建議 `lifecycle:spec`／`implement` | 否，只是建議文字 | `references/shared-preludes.md:74`：只印建議指令，不叫用 |
| 2 | `tickets/skills/ticket-reply/SKILL.md:88,92` | 回覆後建議跑 `lifecycle:spec-check`，選「是」就叫用 | 軟 | 同上；SKILL 本身沒寫「沒裝時怎麼辦」，要靠 prelude 表。**退路只寫在共用卡，SKILL 內看不出** |
| 3 | `tickets/skills/triage/SKILL.md:18`、`references/ticket-flow.md:66,68,110` | Feature／CR 引導進 `lifecycle:spec` | 軟 | 同 #1；ticket-flow.md:110 的選單直接列「從 lifecycle:spec 開始」，沒裝時選項仍會出現 |
| 4 | `tickets/references/consultant-desk.md:38,53,99`、`advisor-discussion.md:56,57,82` | `subagent_type: "lifecycle:domain-advisor"`、`mux.py spawn --agent lifecycle:domain-advisor` | 軟（tickets 沒有 domain-advisor 副本） | `shared-preludes.md:75`：找不到 agent 就跳過顧問層，結論標 Likely。但 tickets 帶了 14 KB 的 consultant-desk 與 7 KB 的 advisor-discussion，而 tickets 裡沒有任何 skill 載入它們（grep `consultant-desk` 於 tickets/skills 為 0） |
| 5 | `tickets/references/pipeline.md`（18 次） | 描述 lifecycle 全流程 | 否，說明文件 | 無需退路；但它是 tickets 的 reference，只有 triage 引用 |
| 6 | `tickets/scripts/config.py`、`ticket_backend.py`、`test_*.py` | 讀 `.plugharbor/lifecycle.yml`、`spec.dir` 預設 `docs/superpowers/specs` | **硬，但是檔名問題** | 沒有退路：只用 tickets 的公司專案也得建一個叫 lifecycle.yml 的檔 |
| 7 | `tickets/references/feature-checklist.md`、`scripts/feature_checklist.py`（387 行）、`ticket-ops/scripts/reconcile.py:224-225` | `docs/feature.md`、`docs/todo.md` 清單與票雙軌對帳 | 否（可選功能） | 沒有 `docs/feature.md` 就不會觸發；但它是個人 `superpowers.md` 偏好的產物（見 §7） |

結論：tickets 對 lifecycle 沒有功能性硬依賴。**「44 次」的主要來源是檔名 `lifecycle.yml` 與整包副本**，不是流程耦合。

### 1.2 反向：lifecycle 對 tickets

`lifecycle` 7 處（grep `tickets:` 於 skills／agents／references）：
- `qa-verify/references/batch-mode.md`（`--sweep` 整個模式）幾乎全程經 `tickets:ticket-ops`／`ticket-create`，**沒有「沒裝 tickets 時怎麼辦」**；SKILL.md:29 只對單張流程寫了降級（票面模式無法開始、案例檔模式只落報告）。`--sweep` 沒裝 tickets 時的行為是未定義。
- `implement/references/after.md:21`、`cleanup-audit/SKILL.md:18,74`：有退路。
- `spec/SKILL.md:66,77`：建議文字。

這是 `--sweep` 該搬去 tickets 的主要理由之一（§5.2）。

### 1.3 `.plugharbor/lifecycle.yml` 鍵擁有權

現況：
- 四個 plugin 各帶一份**完全相同**的 `references/config.md`（shared-copies.json 同一組）與 `scripts/config.py`，都叫「lifecycle 設定」，列全部 10 個鍵（`P/lifecycle/references/config.md:19-28`）。
- `config.py` 沒有 schema：只有 `DEFAULTS = {"spec.dir": ...}`（`config.py:32`），任何點號鍵都能 `get`。鍵是否合法只靠呼叫端自己記得。
- 沒有「這個鍵屬於哪個 plugin」的標示。我從使用端回推：

| 鍵 | 實際讀取者 |
|---|---|
| `spec.dir` | lifecycle（spec、spec-check、implement）、tickets（ticket-create）、discovery（interview-prep、survey）、顧問 agent |
| `ticket.*` | tickets（ticket-ops、report、create、reply、triage）、lifecycle（implement after.md、qa-verify、cleanup-audit） |
| `publish-target` | 只有 discovery:meeting-minutes |
| `manual-brand` | 只有 delivery:operation-manual |
| `qa.environments` | lifecycle:qa-verify 與 delivery:operation-manual（兩個 plugin 共用，擁有者不明） |
| `advisor.escalate` | 顧問分流，四個 plugin 的 consultant-desk 副本 |

- 風險：(a) 只裝 tickets／discovery／delivery 的專案，設定檔卻叫 lifecycle.yml；它已經因改名（delivery-flow.yml→lifecycle.yml）造成過一次遷移，設有退出碼 3 專門處理。(b) `qa.environments` 同時被兩個 plugin 讀，沒有任何一處宣告「誰定義、誰消費」。(c) 公司版若新增自己的鍵（例如 `ticket.assignee-map`）沒有登記處。

建議：
- 在 `config.md` 的鍵表加兩欄「擁有者 plugin」「讀取者」，並由 validate.py 檢查「skill 內 `config.py get <key>` 的 key 必須出現在表內」（現在是機械可查的）。
- 檔名下個大版本改為中性名稱（例如 `project.yml`），舊名走 alias；這是第二次改名，成本高，列「待決」，不急。

### 1.4 四者邊界是否合理

| plugin | 實質內容 | 判定 |
|---|---|---|
| lifecycle | spec→spec-check→implement→qa-verify→release 的主線；另有 cleanup-audit、4 個通用工程 agent | 主線 5 個 skill 內聚；cleanup-audit 與 4 個 agent 是外來物（§3、§6） |
| tickets | ticket-ops（工具層）＋ 4 個依賴它的 workflow skill ＋ reconcile 對帳 | 內聚。但 ticket-ops 是「可替換的層」，其餘是「流程」，兩者生命週期不同（§7.1） |
| discovery | 會議記錄、訪談準備、現況勘察、原型 | 主題鬆散（共同點是「需求前期」）。survey-existing-system 只有 48 行、全靠派 agent，與 lifecycle:spec 關係比與 meeting-minutes 近；它的三個 agent 副本是 discovery 帶一堆副本的主因 |
| delivery | operation-manual、demo-video | 兩者主題都是「對外交付物」，但完全不共用腳本、deps、agent，只有「瀏覽器操作」相近。可接受 |

---

## 2. 共用副本與重複 agent

### 2.1 四組重複 agent

比對（`diff`）結果：副本與 canonical 唯一差異是 frontmatter `name:`，以及內文互指的 agent 名稱。

| canonical | 副本 | 差異 | 同步檢查 |
|---|---|---|---|
| `lifecycle/agents/scout.md`（155 行） | `tickets/agents/tickets-scout.md`、`discovery/agents/discovery-scout.md` | `name:`、discovery 版 description 的 `discovery-domain-advisor` | shared-copies.json 倒數第 4 組；`aliases` 區塊做改名對照（`scripts/ci/shared-copies.json` aliases） |
| `lifecycle/agents/domain-advisor.md`（307 行） | `discovery/agents/discovery-domain-advisor.md` | `name:`、一行 `scout`→`discovery-scout` | 同上，倒數第 2 組 |
| `tickets/agents/report-writer.md`（175 行；**canonical 是 tickets，不是 lifecycle**） | `discovery/agents/discovery-report-writer.md` | 只有 `name:` | 倒數第 3 組 |
| `tickets/agents/silent-failure-hunter.md`（46 行） | `discovery/agents/discovery-silent-failure-hunter.md` | 只有 `name:` | 最後一組 |

驗證：`validate.py:303-346` `expected_copy()` 依 aliases 轉換後逐 byte 比對，**有同步測試，且目前通過**。

各副本實際用途（grep skills）：
- `discovery-scout`、`discovery-silent-failure-hunter`、`discovery-domain-advisor`：只被 `survey-existing-system/SKILL.md:26-29` 引用，且 domain-advisor 標「選用」。
- `discovery-report-writer`：只被 `meeting-minutes/SKILL.md:104` 派發。
- `tickets-scout`：`triage/references/ticket-flow.md:76`；`silent-failure-hunter`：`ticket-flow.md:78`；`report-writer`：ticket-report、triage 批次。
- lifecycle 的 `scout`：spec、spec-check、consultant-desk；`domain-advisor`：全部顧問桌流程。

問題：
1. **命名不一致**：scout 是 `lifecycle:scout`／`tickets:tickets-scout`／`discovery:discovery-scout`（加前綴），report-writer 與 silent-failure-hunter 在 tickets 沒加前綴、在 discovery 加前綴。使用者看到的是 `tickets:report-writer`、`discovery:discovery-report-writer`，規則是「副本才加前綴」，但 canonical 的歸屬（tickets 還是 lifecycle）得查 manifest 才知道。
2. **為一行選用引用複製 307 行**：`discovery-domain-advisor` 在 survey-existing-system 只是「選用，有 domain 邊界時依 analysis-rigor 是必經閘」。規範（`.claude/rules/plugin-structure.md`）允許「叫用其他 plugin 一律可選並寫退路」，所以也可以直接叫 `lifecycle:domain-advisor`，沒裝就跳過。複製是更重但更獨立的選擇，代價是 dispatch 時的 agent 名單膨脹（Claude Code 的 agent 清單會同時出現 `domain-advisor` 與 `discovery-domain-advisor`，description 完全相同，容易被自動派發選錯）。
3. **description 近乎相同**：`scout`、`tickets-scout`、`discovery-scout` 三個的 description 只差 agent 名稱；`domain-advisor` 與 `discovery-domain-advisor` 同。常駐 context 被重複計入。
4. **canonical 的位置不自然**：report-writer 與 silent-failure-hunter 的 canonical 在 tickets，但 report-writer 的用途「日報、週報、會議記錄、issue 分流、就緒度」橫跨 tickets 與 discovery。

更好的歸屬（三案，給判斷用）：
- A（最小改動）：維持現況；把 `discovery-silent-failure-hunter`、`discovery-domain-advisor` 的副本刪掉，改成對 `tickets:silent-failure-hunter`／`lifecycle:domain-advisor` 的可選叫用，沒裝就跳過。省兩個副本與兩個 description。
- B：把 scout／domain-advisor／report-writer／silent-failure-hunter 這四個「分析類通用 agent」抽成一個新 plugin（暫名 `analysis`），四個主線 plugin 都改成可選叫用。符合「每 plugin 單獨可裝」（沒裝就降級）；但違反「安裝後立即可用」，使用者要多裝一個，且現有 shared-preludes 的退路文字全部要改。
- C：把 discovery 的 survey-existing-system 搬進 lifecycle（它本來就和 spec 同一流程：「現況文件是這三條路的共同輸入」，見 SKILL.md 末段），discovery 只留會議／訪談／原型，三個 agent 副本自然消失。

我的建議：先做 A，再評估 C。B 改動面太大，且 `.claude/rules/plugin-structure.md` 的「必須單獨安裝」是設計前提，沒有事故佐證前不動。

### 2.2 pi roles 也是副本

`lifecycle/pi/roles/*.md`（10 檔，約 1,500 行）與 `tickets/pi/roles/*.md`（3 檔）是 `gen-pi-roles.py` 產生的衍生物，`test_pi_roles.py` 驗同步。discovery 與 delivery 沒有 `pi/`（沒有 `pi.agents`），所以在 pi 上這兩個 plugin 的 agent 不可用。這是不一致，不是錯誤；公司版若不用 pi 可整個忽略。

### 2.3 delivery 的死重副本（具體證據）

grep delivery 的 `skills/`、`agents/` 對下列檔名的引用數：

| delivery 內的副本 | 大小 | skills／agents 引用 |
|---|---|---|
| references/advisor-discussion.md | 7.1 KB | 0 |
| references/analysis-rigor.md | 4.2 KB | 0 |
| references/analysis-standards.md | 7.7 KB | 0 |
| references/consultant-desk.md | 13.9 KB | 0 |
| references/dispatch-conventions.md | 14.3 KB | 0 |
| references/graphify-integration.md | 3.0 KB | 0 |
| references/legacy-parity.md | 4.2 KB | 0 |
| references/shared-preludes.md | 9.3 KB | 0（只有 `README.md:23` 提到） |
| references/shared-preludes-details.md | 12.4 KB | 0 |
| references/verify-against-source.md | 4.6 KB | 0 |
| scripts/mux.py、app_layout.py、herdr_layout.py、advisor_last_reply.py（＋測試） | 48.8 KB | 0（互相引用除外） |

合計約 130 KB，delivery 的 operation-manual／demo-video／3 個 agent 都不載入它們（operation-manual 只引用 harness-terms、config、annotate-spec、anonymize-before-capture 與自己的 references）。這些副本是拆 plugin 時整包複製過去的（`delivery/CHANGELOG.md` 1.0.0），沒有被裁。
tickets 與 discovery 也有一部分（例如 tickets 的 advisor-discussion、analysis-standards、graphify-integration、verify-against-source、legacy-parity，skill 內引用為 0，只靠 shared-preludes 的「核心原則」間接帶到）。

建議：delivery 刪掉上述 10 份 references 與 4 支腳本，並從 shared-copies.json 對應群組移除 delivery；把 README 的「可選依賴」改成 delivery 自己的小表。這是最容易兌現的瘦身，且不改任何行為（可用 grep 證明無引用，validate 與 test_harness_neutral 能驗）。

---

## 3. lifecycle 的通用工程 agent

事實：
- `architect`（276 行，opus）、`developer`（139，sonnet）、`reviewer`（136，opus）、`tester`（130，sonnet）。
- **lifecycle 自己的 6 個 skill 都不派發它們**（grep `skills`、`references`、`templates`：除了 `implement/references/plan-review.md:29` 的泛稱「reviewer」，無 `lifecycle:architect|developer|reviewer|tester`）。
- 實際派發者：backend 的 `layered-architecture:58`、`data-access:37`、`unit-testing:110`、`README:41`；frontend 的 `frontend-architecture:100`、`README:34`；workspace:unattended 的 `references/dispatch.md:33`；toolkit 的 `review-prompt.md:65`。**全部都已寫「沒裝 lifecycle 就用 general-purpose＋角色說明」退路。**
- 內容：不綁技術棧，但框架是 Clean Architecture／CQRS／Handler／Repository／Mapper（四檔共 13 處），也就是 backend plugin 的概念；去掉附錄後仍帶這套詞彙。

與 superpowers 重疊：
- `superpowers:requesting-code-review` 的 `code-reviewer.md`（7.0.2）是一個 general-purpose 派發模板（計畫對照、品質、問題分級），**不是命名 agent**。`lifecycle:reviewer` 是「對照分層／用例／資料存取慣例」的檢查清單，兩者目的不同但領域重疊：「審查已完成工作」。實務上同一個 session 會有兩套審查路徑。
- `superpowers:test-driven-development` 管流程（紅綠重構）；`lifecycle:tester` 管覆蓋率目標、命名、mock 策略，重疊只在「TDD Red Phase」一小段。
- `lifecycle:developer` 與 `superpowers:subagent-driven-development` 的 implementer 提示重疊；差別是 developer 帶「慣例優先」「何時反問 architect」。
- `workspace:convention-first` 被這幾個 agent 引用，表示有互補。

判定：歸屬不合理。它們是「工程職責」agent，屬 backend／frontend 的上位（backend 目前 0 個 agent，frontend 0 個），不屬「規格→驗收→發版」。

建議（搬家）：
- 移到 `backend`（architect、developer、tester、reviewer 的框架本來就是 backend 概念），frontend 的引用改指 backend 或保持 general-purpose 退路；或新建一個輕量 `engineering` plugin 專放這 4 個。**不要留在 lifecycle**：lifecycle 4.6.1 的 description 裡（「工程核心交 superpowers」）已宣告不做工程核心，這 4 個 agent 與該宣告矛盾。
- 搬家前要查 `workspace:unattended`、toolkit 的引用（共 8 處），加上 pi roles 與 README 表同步。需要事故／使用統計佐證（repo 規範「要有起因」）：這 4 個 agent 實際被派發的次數我沒有查（⚠️ 未驗證，使用統計不在 repo 內）。

---

## 4. 逐 skill 判定

格式：核心職責／行數／過寬訊號／重疊／公司版立場（A 通用、B 可設定、C 寫死偏好）／建議。

### lifecycle（6 skill）

| skill | 核心職責 | 行數 | 立場 | 建議 |
|---|---|---|---|---|
| spec | 把需求寫成一份七節設計文件 | 89 | **C**：格式固定為 `lean-template.md` 七節＋`票號：#n · 狀態：草稿` 開頭行＋`AC-nn [ui]` 驗收格式（`spec/SKILL.md:49-55`、`lean-template.md`）；無範本覆寫鍵。唯一擴充：專案規則的額外章節放「留給 builder」之前（`SKILL.md:64`） | 保留。若公司要自己的範本，需要「範本路徑」設定（§7.3） |
| spec-check | 實作前檢查設計文件能不能開工；`--sample` 取樣覆蓋度 | 53 + sample.md 147 | C：檢查 #2 直接呼叫 `qa-verify/scripts/spec_to_cases.py`（`SKILL.md:37`），與 lean-template 的驗收格式綁死；`> 實作前檢查：✅ … <8 碼雜湊>` 是 implement 的跳過依據（`implement/SKILL.md:48-54`） | 保留；`--sample` 是另一個工作（取樣程式碼找文件缺漏，派 spec-sampler），可考慮拆 `spec-coverage`，但只有 53 行不急 |
| implement | 開分支＋實作前檢查，其餘交 superpowers | 90 | B：`spec.dir`、`ticket.tool`；分支規則「在 main／develop 上開 `feature/<name>`」（`SKILL.md:38`）寫死 | 保留。薄、內聚，且與 superpowers 分工清楚（有退路 `fallback.md`） |
| qa-verify | 對實機逐案例驗收，機械判定，出 qa-report | 132 + 8 refs + 5 腳本 + 3 agent | B：`qa.environments`、`qa.local.md`；C：`chrome-devtools --isolated` 固定、`curl 127.0.0.1:9222` 與 Chrome 行程檢查（`SKILL.md:128`，個人環境痕跡）、判定名詞（前端未擋）與處置欄「待 PO」（`SKILL.md:124`） | **拆 `--sweep`**（§5.2） |
| release | 分關卡發版／hotfix，中斷可續 | 156 + 5 refs | **C（整體）**：description 第 3 行「前提是 Git Flow＋Semantic Release」，`SKILL.md:11,15`；寫死 `develop`／`main`／`release/x.y.z`／`vx.y.z-rc.N`／`chore(release): x.y.z`／`[skip ci]`（`:107,113,144`）；Red Flags 把 Git Flow 當鐵律（`:138-146`） | 保留但**標明為 Git Flow 專用**；公司若用 trunk-based／GitHub Flow／自有 CI，整個 skill 要取代，不是調設定。建議改名或在 description 首句標「Git Flow」，免得被其他流程誤觸發 |
| cleanup-audit | 盤點重複、壞寫法、dead code、超大檔，只盤不改 | 82 | A（通用，慣例以專案 AGENTS.md 為準，`:17`）；報告落 `docs/cleanup-audit/` 為固定路徑（`:62`） | **搬 workspace**（§6） |

### tickets（5 skill）

| skill | 核心職責 | 行數 | 立場 | 建議 |
|---|---|---|---|---|
| ticket-ops | 把 7 個抽象票務操作對映到 Linear／GitHub | 72 + 4 refs + 2 腳本 | **B（限兩種工具）**：`ticket.tool` 只實作 linear、github；jira 只有「未實測範例」（`SKILL.md:32`、`jira-example.md:1`、`ticket_backend.py:32,47`）。leak 外洩檢查綁 plugharbor 自己的 denylist 慣例（`ticket_backend.py:98-110`、`SKILL.md:36`）；reconcile 綁 GitHub＋`docs/feature.md`（`reconcile.py:5,224`） | 保留為工具層。見 §7.1 擴充點建議 |
| ticket-create | 依描述開票（單張或父子） | 94 + 2 refs | C：票描述範本（`ticket-templates.md`）、`## 參考文件`＋`## 驗收條件（≤5）`格式、`【Bug】`前綴、票源 flag；唯一彈性是「沿用同主題既有票慣例」（`SKILL.md:59`） | 保留；範本應可由專案覆寫 |
| ticket-reply | 讀票上未答問題，以 PM／SA 角色回覆並更新規格 | 101 | C：PM／SA 二分角色表（`:50-54`）；回覆必更新設計文件「決定」（TD-nn） | 保留；角色名稱若公司不同（例如 BA、PO）需改正文。「角色識別：看票團隊歸屬，對不上請使用者指認，不寫死」（`:44`）已有一半彈性 |
| ticket-report | 產 daily／weekly 票務報表 | 103 + 10 refs + 2 腳本 | B：用抽象階段、`blocked` label 與歸戶 label 由「專案約定」（`daily-query.md:36,52`）；C：weekly 三件成品（簡報 HTML＋週報＋明細）與「主軸是客戶／案子」（`weekly-outputs.md:27`）、禁用指標清單 | 見 §5.4：可拆，低優先 |
| triage | 單張票或一批回饋的有效性判定與分類 | 82 + 5 refs（共 334 行） | B／C 混合：分類表 Bug／CR／Feature、有效性 5 類、信心度三級是通用；「客戶變體」「PO 逐項裁決」（`SKILL.md:67`）是專案語言 | **拆兩個**（§5.3） |

### discovery（4 skill）

| skill | 核心職責 | 行數 | 立場 | 建議 |
|---|---|---|---|---|
| meeting-minutes | 即時／事後／錄音三種輸入 → 結構化會議記錄 | 163 + 3 refs | B：`publish-target` 只支援 `file:`／`hedgedoc:`（`SKILL.md:49-50,139-144`），HedgeDoc 發布「未驗證」（`hedgedoc-publish.md:3`）；C：會議類型四選一（客戶／內部／研討會／學習）、狀態標籤「缺陷／待確認／下一階段交付」（`:63,115`，帶專案交付語境）、「小小」顧問（toolkit 的個人化功能，`:88`） | 見 §5.5：把錄音段抽出 |
| interview-prep | 多場素材 → 已知／未知盤點，或訪談大綱 | 122 + 3 refs + 1 腳本 | B：Fireflies 取素材為選配（`fireflies_fetch.py`，175 行）；C：【已確認／待確認／可能推測】三級標示與 A／B 兩模式固定 | 兩模式（A 彙整、B 大綱）產出不同但共用同一套證據標示，可接受；Fireflies 腳本是供應商綁定，公司若用 Teams／Zoom 要換 |
| survey-existing-system | 派 agent 勘察現役系統，彙整現況文件 | 48 | A | 保留，但建議搬 lifecycle（§2.1 案 C） |
| prototype-html | 單檔可點 HTML 原型 | 119 + 5 refs | B：`--design-system` 參數可換；預設中性樣式 | 保留；公司可直接用 |

### delivery（2 skill）

| skill | 核心職責 | 行數 | 立場 | 建議 |
|---|---|---|---|---|
| operation-manual | 手冊＋簡報全流程（探索→標註→撰寫→審查→出檔→gap 分流） | **292**（含 9 refs，另有 3 agent、10 支腳本） | B：範本由專案提供（`操作手冊撰寫範本.md` 在 `{docs-root}/操作手冊/_範本/` 或 CLAUDE.md 指定，`SKILL.md:37-39`）、`qa.environments`、`manual-brand`；C：目錄約定 `{docs-root}/操作手冊/{模組}/{功能}/`（`:24`）、中文檔名後綴 `_操作手冊.md`、假資料字樣「操作手冊示範用」「示範公司」（`:59,64`）、Marp、`puppeteer_dev_chrome_profile`／`claude-shared-chrome`（`:271`，個人環境） | 見 §5.1：事故敘事收斂；公司以自己的範本即可套用 |
| demo-video | 腳本 → 配音字幕 MP4 | 116 | A（有 `tts` 可換語音）；Edge TTS 授權警示已標（`:23-30`） | 保留 |

---

## 5. 過大／包山包海的 skill

### 5.1 operation-manual（292 行）：收斂，不拆

證據：SKILL.md 292 行，已逼近 repo 上限 300（`AGENTS.md`）。8 個階段（S1–S8）是同一條流水線，**職責單一（手冊交付）**，所以不該拆成多個 skill。膨脹來自內嵌的事故細節與 🔴 規則：
- S4 標註一段（`:161-210`）約 50 行，已有 `references/annotation-dispatch.md`（132 行）卻仍在 SKILL.md 保留「七件事」與 caption 對帳全文。
- S2a（`:120-144`）、Laws（`:50-72`）有大量「曾致…」事故敘事。
- 兩處「瀏覽器收尾」重複（`qa-verify/SKILL.md:128` 與 `operation-manual/SKILL.md:271`，後者多了個人環境行程名）。
建議：把 S4 的細節整段移到 annotation-dispatch.md，SKILL.md 只留一行指標與「七件事」標題；事故敘事移 `red-flags.md`／`run-log.md`。目標 ≤200 行。這是改文件，不改行為。

### 5.2 qa-verify：把 `--sweep` 拆出，搬到 tickets

證據：
- SKILL.md:15-18 兩個模式：單張（Step 0–7）與 `--sweep`。
- sweep（`references/batch-mode.md`，110 行＋`backend-verify.md` 50 行）自己說「批次模式不判定 TC」（`:3`）：它是**編排者**，工作是撈票、依 label 分類、改階段、寫回留言、開 Bug 子票。
- 它假設特定票務慣例：labels `Bug`／`Feature`／`Dev`、`Backend*`／`Frontend*`（`:46-50,68`）、抽象階段 in-review／todo／done、父子票與「子票全 done 才推父票待測」規則（`:36-41`）、留言標記 `📌 qa-sweep`（`:26-28`）。
- 與單張流程只有一個介面：呼叫 `qa-verify <票號> --no-comment`。
- 沒裝 tickets 時沒有退路（§1.2）。

建議：拆成 `tickets:qa-sweep`（或 `lifecycle:qa-sweep`，但依賴方向應是「票務流程叫驗收」，所以放 tickets 較合），lifecycle:qa-verify 只留單張流程。好處：qa-verify 不再有對 tickets 的結構性依賴；公司若有自己的票務流程可只換掉 sweep。代價：需同步 pipeline.md、shared-preludes 可選依賴表、README、pi roles、測試。**需要事故佐證**（repo 規範）：目前沒有；理由是依賴方向反了，不是事故。

另：`qa-verify` 的 `spec_to_cases.py`（139 行）被 spec-check 與 implement 直接呼叫（路徑 `skills/qa-verify/scripts/`），等於 qa-verify 的腳本是 spec 與 implement 的共用函式庫。若要整理，轉檔腳本更適合放 plugin 根 `scripts/`。

### 5.3 triage：拆成單票與批次

證據：description 與 SKILL.md:12-15 明寫兩種輸入，流程各自一份 reference：`ticket-flow.md`（144 行，單票：讀票、三面查證、Bug 根因、閘道 A／B、回票、開票）與 `batch-flow.md`（81 行，批次：拆項、三路勘察、分類清單、PO 逐項裁決）。共用的只有「三條原則」與 `classification.md`（42 行）。入口靠「像不像票號」判斷（`:17`），「分不出就問」。
建議：拆 `triage`（單票）與 `feedback-triage`（批次回饋），共用 classification.md（以 references 副本或放 plugin 根 references）。單票流程包含 8 欄處理摘要與狀態機；批次流程輸出 report-writer 分類清單。兩者觸發詞也不同（「分析這張票」vs「問題清單、回饋分類」）。收益是 description 縮短、錯觸發減少。優先序中等。

### 5.4 ticket-report：可拆，低優先

daily 與 weekly 在 SKILL.md:16-23 自述「回答不同的問題，不要混用」，流程檔各自獨立（`daily-flow.md` 77、`weekly-flow.md` 106，加各自的 query／template／outputs）。weekly 還帶 `render_slides.py`（149 行）與 `drawer-template.html`（107 行）。共用部分是「四條不可違反」（SKILL.md:33-52）與 ticket-ops 查詢。已有 `disable-model-invocation: true`，誤觸發風險低。
建議：可拆成 `ticket-daily`／`ticket-weekly`，但單獨看每個 skill 都不超限、也沒有事故，**列為可選**。若公司只要日報或有自己的週報格式，拆開比較容易取代。

### 5.5 meeting-minutes：把錄音段抽成 reference

SKILL.md 163 行，其中 §2C（`:75-92`）占 18 行極密的段落，內容是錄音／線上會議／小小顧問，幾乎全部依賴 `toolkit:transcribe`，與「整理會議記錄」是不同事。三模式（即時／事後／錄音）共用 §3 整理段，但 §2C 的決策（來源、環境、錄音同意、術語檔、小小、散會流程）是另一個工作。
建議：§2C 搬 `references/recording-flow.md`，SKILL.md 留 3 行指標（目標 ≤130 行）；不需拆 skill。HedgeDoc 發布（23 行 reference，標「未驗證」）保留為 `publish-target` 的一種。

### 5.6 release：不拆，但要標示專用

156 行，R0–R8 關卡加 hotfix，職責單一（發版），續做機制設計良好。過寬訊號沒有；問題是**適用範圍窄**（Git Flow＋Semantic Release），description 已寫明前提。保留，僅建議 description 首句改為「Git Flow＋Semantic Release 專案的…」。

---

## 6. cleanup-audit 放 lifecycle 合理嗎

不合理。
- lifecycle description 的範圍是「規格、規格檢查、實作入口、QA 實機驗收、發版」；cleanup-audit 是「全庫技術債盤點」，不是某個功能的流程階段。
- 它的邊界說明引用 `/simplify`（內建）與 `workspace:quality-check`（`SKILL.md:3,45`），顯示它的鄰居在 workspace，不在 lifecycle。
- 耦合：可選叫 `tickets:ticket-ops`／`triage`／`ticket-create`（`:18,74`），有 `gh issue list` 退路；可選叫 `tower.py radar`（toolkit，`:19`）。不依賴 lifecycle 任何東西。
- 公司版立場：A（以專案慣例為準，門檻預設 1000 行）。報告固定落 `docs/cleanup-audit/`。

建議：搬到 `workspace`（與 quality-check 同類）。搬家要處理 README 兩處表、validate 交互引用、CHANGELOG。`P/lifecycle/README.md:35` 目前也在表中。這是「搬家」而非「拆分」。

---

## 7. 公司版：寫死 vs 可設定

### 7.1 票務系統（Jira／Azure DevOps）

現況：
- 設定鍵 `ticket.tool` 接受任意字串，但實作只有 linear、github（`ticket_backend.py:47` 對其他值 raise）。`jira` 在 `stage_to_native` 與 `config.md` 範例中出現，但 `ticket-ops` 先要求使用者確認「只有範例、沒有實測」（`SKILL.md:32`）。
- 契約邊界很乾淨：上層 skill（triage、create、reply、report、qa sweep）只用 `contract.md` 的 7 個操作（create／set_stage／comment／attach／query／get／link_blocked_by）與 6 個抽象階段，並叫 `tickets:ticket-ops`，不直接碰工具。這是好的接縫。
- 但**沒有擴充點**：新增後端需要 (a) 改 `ticket-ops/SKILL.md` 的路由表（`:28-35`），(b) 加 `references/<tool>.md`，(c) 改 `ticket_backend.py` 的 `stage_to_native`，(d) 若要用 reconcile 還要改 `reconcile.py`（綁 `gh`）。四處都在 tickets plugin 裡。
- 另有三個 plugharbor 專屬：leak 外洩檢查綁 plugharbor 的 denylist 查找順序（`ticket_backend.py:98-110`）；reconcile 綁 `docs/feature.md`＋GitHub；`ticket.states` 抽象階段固定 6 個（`config.md:35`），Jira 工作流如果有「Ready for QA」等中間態無法對映。

判定：**公司要接 Jira／Azure DevOps 現在得 fork tickets**（或維護一個同名 plugin 取代）。
建議：
1. 讓 ticket-ops 從專案目錄載入後端：`.plugharbor/ticket-backends/<tool>.md` 優先於 plugin 內建 references（純文件、不寫程式）。`stage_to_native` 對未知 tool 改為讀 `ticket.states` 回 `{"state": 名稱}`（jira 已是這樣處理）。公司只要寫一份 `<tool>.md` 就能接。
2. 或反過來，把 `ticket-ops` 獨立成 plugin（工具層，可被公司版整個取代），tickets 保留流程 skill。公司版 marketplace 提供同介面的 ticket-ops 即可。注意引用名會變（`tickets:ticket-ops`→`ticket-ops:…`），要全域改。
3. 兩案擇一前，先把 contract.md 當作「公司後端必須實作的介面」文件化，並在 test_ticket_backend.py 加一個「契約測試」可被公司後端重用。

### 7.2 流程假設一覽

| 假設 | 位置 | 狀態 |
|---|---|---|
| Git Flow＋Semantic Release | release/SKILL.md:3,11,15 | **寫死**，公司要取代整個 skill |
| Conventional Commits | release、implement | 寫死（Semantic Release 前提） |
| Linear／GitHub Issues | ticket-ops | 可設定（兩種工具內），第三種要 fork（§7.1） |
| 抽象 6 階段 | config.md:35、contract.md | 寫死，用 `ticket.states` 對照 |
| HedgeDoc | meeting-minutes `publish-target` | 可設定（`file:`／`hedgedoc:`），其他發布目標（Confluence、SharePoint）要改 SKILL.md §3.3 |
| Fireflies | interview-prep §A.1a | 選配，供應商綁定 |
| PO／SA／PM／Dev 角色 | ticket-reply:50-54、triage batch:67、qa-verify:124 | 寫在正文；角色名稱不可設定 |
| 設計文件七節範本、`AC-nn [ui]`、票號開頭行 | spec/lean-template.md、spec_to_cases.py | 寫死；`spec-check`、`implement`、`qa-verify` 全部依賴這個格式，不是單一檔案能換 |
| 票描述範本 | ticket-create/references/ticket-templates.md | 寫死（標題前綴 `【Bug】`、AC ≤5） |
| 會議記錄範本與狀態標籤 | discovery/templates/meeting-minutes.md、SKILL.md:63 | 寫死 |
| 操作手冊範本 | operation-manual:37-39 | **可設定**：讀專案提供的範本，找不到才問，退路是內建 style-guide。四個 plugin 中唯一有專案範本機制的 |
| `docs/superpowers/specs` 預設目錄 | config.py:32 | 可設定（`spec.dir`） |
| `docs/feature.md` 清單 | lifecycle/tickets 的 feature-checklist | 寫死，個人偏好（`~/.claude/rules/superpowers.md`）；沒有該檔就不觸發 |
| 本機 Chrome 9222、`claude-shared-chrome` | qa-verify:128、operation-manual:271 | 個人環境痕跡，應移除或參數化 |
| 外洩 denylist | ticket-ops leak | plugharbor 公開 repo 專用；公司私有 marketplace 通常不需要 |

### 7.3 公司有自己的規格範本：現在能不能靠設定接上

不能。`spec`、`spec-check`、`implement`、`qa-verify` 共用同一個格式契約（`lean-template.md` ↔ `spec_to_cases.py` 的 `## 驗收`／`###` 案例／`####` 欄位解析），沒有「範本路徑」或「驗收章節對映」設定鍵。公司的做法有三種：
1. 把規格寫成 `## 驗收` 格式（最小代價，其餘章節可自訂，因為 spec-check 只硬查 NEEDS CLARIFICATION、驗收可測、既有元件存在三件事，`spec-check/SKILL.md:34-38`）。
2. 用專案規則加額外章節（`spec/SKILL.md:64` 支援）。
3. fork lifecycle 換掉 `lean-template.md` 與 `spec_to_cases.py`。
建議新增設定鍵 `spec.template`（範本路徑）與 `spec.acceptance-heading`（驗收章節標題，預設 `## 驗收`），把這兩個格式耦合點從寫死改為可設定；需要公司真的需求佐證才做（repo 規範「預防性改動先延後」）。

### 7.4 各 plugin 公司版歸類

| plugin | 通用可直接用（A） | 靠設定（B） | 寫死偏好（C），公司應自做或抽設定 |
|---|---|---|---|
| lifecycle | implement、spec-check（格式吻合時）、cleanup-audit、scout、qa-planner／fixture／runner 的機制 | spec（`spec.dir`）、qa-verify（`qa.environments`） | **release（Git Flow）**、spec 範本、`docs/feature.md` 回填、四個工程 agent（Clean Architecture 詞彙） |
| tickets | triage 判型邏輯、ticket-report 的指標紀律（禁用指標、存量／流量口徑） | ticket-ops（Linear／GitHub）、`ticket.states` | 票描述範本、ticket-reply 的 PM／SA 角色、reconcile／feature-checklist |
| discovery | prototype-html、survey-existing-system | meeting-minutes（`publish-target`）、prototype（`--design-system`） | 會議記錄範本與標籤、Fireflies、小小顧問、interview-prep 的三級標示（可保留當方法論） |
| delivery | demo-video | operation-manual（專案範本、`qa.environments`、`manual-brand`） | 目錄約定 `操作手冊/{模組}/{功能}/`、假資料字樣、Marp 簡報、個人環境行程名 |

---

## 8. 建議清單（依投報比）

| # | 動作 | 類型 | 風險 | 證據／起因 |
|---|------|------|------|-----------|
| 1 | delivery 刪 10 份未引用的 references 與 4 支腳本（約 130 KB），同步 shared-copies.json | 瘦身 | 低 | §2.3 grep 全為 0 |
| 2 | 刪 `discovery-domain-advisor`、`discovery-silent-failure-hunter` 副本，survey-existing-system 改可選叫用 `lifecycle:domain-advisor`／`tickets:silent-failure-hunter` | 瘦身 | 低 | §2.1 只有一處選用引用；需補退路文字 |
| 3 | lifecycle 的 architect／developer／reviewer／tester 搬到 backend（或新 `engineering`） | 搬家 | 中（8 處外部引用） | §3 lifecycle skill 零派發 |
| 4 | cleanup-audit 搬 workspace | 搬家 | 低 | §6 |
| 5 | operation-manual 收斂到 ≤200 行（細節移 references） | 收斂 | 低 | §5.1 292 行逼近上限 |
| 6 | qa-verify `--sweep` 搬 tickets 成獨立 skill | 拆分 | 中 | §5.2 依賴方向相反且無退路 |
| 7 | triage 拆單票與批次 | 拆分 | 中 | §5.3 |
| 8 | meeting-minutes §2C 抽 reference | 收斂 | 低 | §5.5 |
| 9 | config.md 加「擁有者」欄，validate 檢查 key 都有登記 | 治理 | 低 | §1.3 |
| 10 | ticket-ops 後端可由專案目錄載入 | 擴充點 | 中 | §7.1，要有公司實際需求再做 |
| 11 | release description 首句標 Git Flow；移除 9222／claude-shared-chrome 個人環境字串 | 文件 | 低 | §4、§7.2 |
| 12 | `spec.template`／`spec.acceptance-heading` 設定鍵 | 擴充點 | 中 | §7.3，等公司需求 |

1–5、8、9、11 沒有事故佐證也能做（純瘦身或文件）；6、7、10、12 依 AGENTS.md「要有起因」原則需先有事故或公司實際需求，目前我手上沒有，標 ⚠️ 未驗證。

## 9. 限制與未驗證

- 沒有跑任何 skill 的實際行為測試，所有「無引用」結論來自 grep（對 skills／agents／templates／scripts 的檔名字串搜尋）；動態組路徑的引用 grep 抓不到，刪除前要再跑一次 validate 與各 plugin 測試。
- 4 個工程 agent 的實際派發頻率、各 skill 的觸發率沒有使用統計可查。
- 沒有逐檔審閱 agent 內文（只讀了 developer／reviewer／tester／architect／domain-advisor 的開頭與關鍵段、scout／report-writer／silent-failure-hunter 以 diff 比對）。
- 沒有審閱 `discovery/templates/*`、`prototype-html/references/*`、`operation-manual/references/*` 逐檔內容，立場判定依 SKILL.md 與抽樣。
- `pi/roles`、`package.json` 的 Pi 相容性只看到結構差異，沒驗證執行。
