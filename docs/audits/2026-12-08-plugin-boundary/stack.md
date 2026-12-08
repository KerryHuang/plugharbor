# 技術棧 plugin 健檢：backend／frontend／database／desktop／ui-ux

範圍：5 個 plugin、20 個 skill。每個 skill 的 SKILL.md 與主要 references 都讀過。引用格式為 `路徑:行號`，路徑省略 `plugins/`。

## 0. 總結

🔑 整體設計的做法對：SKILL.md 寫通用方法，技術棧寫法放附錄；叫用 lifecycle、workspace、superpowers 都有寫退路，沒有違反「plugin 要能單獨安裝」。問題在三處。

1. **附錄的粒度太粗。** 一份 `dotnet.md` 同時綁定 MediatR、Dapper、EF Core、Hangfire 和自製的 `BaseRepository`／`SqlGenerator`／`APIControllerBase`。公司用 .NET 但框架不同時，只加附錄做不到。
2. **偵測表寫死在每個 SKILL.md，沒有專案層覆蓋。** 公司新增附錄要改 19 個 SKILL.md，或整個 plugin fork。
3. **ui-ux 的來源與 description 有問題。** ui-ux-pro-max 疑似搬自外部 MIT 專案，repo 內沒有任何出處或授權標示。它的 description 宣稱的資料庫並不存在，觸發詞又寬到所有前端工作都會觸發。

## 1. 附錄機制

### 1.1 載入機制（實際讀到的）

- **偵測**：每個 skill 的 §0 有一張寫死的對照表，用建置檔和套件名偵測（`*.csproj`、`package.json` 的 `vue`、連線字串等）。由模型判讀後載入附錄，並在回報第一行寫「附錄：<檔名>」。
  - 例：`backend/skills/layered-architecture/SKILL.md:9-18`、`frontend/skills/component-logic/SKILL.md:10-19`、`database/skills/migration/SKILL.md:11-25`。
- **退路**：沒有對應附錄時，照通用方法加專案既有程式，做完問要不要整理成新附錄。這段文字在 19 個 SKILL.md 各複製一份（grep「沒有對應附錄」得 19 筆；`workspace:convention-first` 的括號說明在各處略有差異）。
- **機械檢查**：`scripts/ci/shared-copies.json` 沒有涵蓋這 19 份，也沒有任何檢查確保改一處會同步其他處。這違反 AGENTS.md「副本一起改」，是漂移風險。frontend 的括號寫法已和 backend／database 不同（有無「沒裝就自己 grep」）。
- **目錄佈局沒有統一**，5 個 plugin 各一套：

| plugin | 佈局 |
|---|---|
| backend | `references/stacks/dotnet.md`（共用）＋各 skill 自己的 `references/dotnet.md` |
| frontend | `references/stacks/vue.md`，4 個 skill 共讀同一份 274 行 |
| database | `references/dialects/*.md`＋`references/orm/ef-core.md`，兩軸要同時載入 |
| desktop | `references/stacks/avalonia.md`，2 個 skill 共讀 |
| ui-ux | `references/audience-kids.md`（平放，命名不同） |

### 1.2 公司用不同技術棧，只加附錄夠不夠？

- **不同語言（Java、Go、Node 後端）：夠，但步驟多。**
  - 附錄放在 plugin 內部，公司不能往 plugharbor 的 plugin 裡加檔，必須在自己的 marketplace 放同名 plugin。
  - backend 要補 1 份共用附錄加 6 份 skill 專屬附錄，還要改 7 個 SKILL.md 的偵測表，否則 `*.csproj` 以外的專案永遠走「沒有對應附錄」。
- **同樣是 .NET，但框架不同（Minimal API、Wolverine、Quartz、Dapper 以外）：不夠。**
  - 偵測表把 `*.csproj` 一律對到 `dotnet.md`，沒有「依套件挑附錄」的機制。
  - `dotnet.md` 本身綁死一套自家框架：
    - `backend/references/stacks/dotnet.md:22,55-59`：進入層叫 `WebJob`，DI 註冊檔 `ServiceExtensions.cs`、`DatabaseExtension.cs`、`HangfireExtension.cs`。
    - `backend/skills/data-access/references/dotnet.md:13,64,83-98`：`BaseRepository<TEntity,TKey>`、`SqlGenerator.GenerateInsertQuery`。
    - `backend/skills/api-endpoint/references/dotnet.md:9,100,194-196`：`APIControllerBase`、`BadResponseModel(traceId)`。
    - `backend/skills/domain-model/references/dotnet.md:71,79,86`：`UTIME`、`DELETE_FLAG`、`TIMESTAMP` 欄位。
  - 這份「通用 .NET 附錄」實質是某個既有專案的框架說明（層名 `WebJob` 就是跡象）。
- **Vue 附錄綁了 Quasar、Pinia、TanStack Query**（`frontend/references/stacks/vue.md:1`）。用 Element Plus 或 Vuex 的公司，要把整份 274 行複製再改一半。
- **缺專案層覆蓋機制。** 唯一的覆蓋只有 designing-ui 寫了「專案若有自己的 UI 規則，優先」（`ui-ux/skills/designing-ui/SKILL.md:21`）。其他 18 個 skill 沒有「專案 AGENTS.md／rules 指定附錄路徑就優先載入」這條。

💡 建議（成本低、效益大）：

1. 把 §0 的偵測規則與退路抽成**一份** plugin 層 reference，各 SKILL.md 只留一行指向它。同時消除 19 份副本。
2. 在那份 reference 加一條：專案 AGENTS.md 或 `.claude/rules/` 若指明附錄路徑，優先於內建偵測。公司就能用自己 marketplace 或專案內的附錄，不必 fork。
3. 附錄依「語言＋框架」命名（例如 `dotnet-mediatr-dapper.md`），或拆成 `dotnet.md`（語言通則）和框架附錄。目前的 `dotnet.md` 改名並標明適用條件。

## 2. 通用正文混入的特定慣例

按嚴重度排。

| 位置 | 內容 | 判定 |
|---|---|---|
| `backend/skills/domain-model/SKILL.md:3,23,40,45-54,62,68` | 整個 skill 以「舊系統欄位名映射」「舊主表不可動所以走 Ext 擴充表」「`dbo/` 放舊系統原生表」為主軸；description 也把 legacy 寫進去 | **C**：特定情境（ERP legacy 共存）寫成通用 skill 的核心。新專案用不到，反而被誘導出 Ext 表 |
| `backend/skills/domain-model/SKILL.md:51` | 「禁止在 Handler 直接注入 DbContext」「`I{Entity}ExtRepository`」 | **C**：EF Core＋MediatR 詞彙放在通用正文 |
| `backend/skills/cqrs/SKILL.md:81-83` | 「單號產生、租戶／公司別判斷、組態……禁止在 Handler 內直查設定表」 | **C**：公司專屬規則 |
| `backend/skills/cqrs/SKILL.md:85-96` | `Commands/ Queries/ Notifications/ Mappers/ DataValidation/ Helpers/` 目錄結構 | **C**：專案專屬佈局，標題寫「示意」但沒說明這是某專案的 |
| `backend/skills/cqrs/SKILL.md:3,11,15` | skill 本身就是 MediatR 模式 | **B**：skill 名叫 cqrs，綁 mediator 合理；但「附 .NET（MediatR）」之外沒有 Go／Java 版意義，通用度低 |
| `backend/skills/data-access/SKILL.md:25,69` | 「軟刪除用旗標欄位，每個自訂查詢都要明確帶刪除條件」 | **C**：把 `DeleteFlag` 軟刪除當通則。多數新專案用 `deleted_at` 或不軟刪 |
| `backend/skills/data-access/SKILL.md:52-59` | 分頁寫 `ROW_NUMBER` CTE 與 `NOLOCK` | **B**：標明方言相依，但 `NOLOCK` 是 SQL Server 專屬，放通用正文不妥 |
| `backend/skills/background-job/SKILL.md:44-46` | 「管理頁面分類（銷售、同步、維護）」 | **C**：某系統的管理頁分類，已標「可選」，建議刪 |
| `backend/skills/api-endpoint/SKILL.md:35,40` | `/light` 輕量端點、路由 `api/v1.0/Sales/Order` | **C**：公司專屬的 API 慣例，附錄以外也出現在正文 |
| `database/skills/schema-conventions/SKILL.md:34,36-42` | `Table/**/*.sql` desired-state 目錄、`Table/Alter/{來源}_{YYYYMMDD}.sql`、稽核欄 `CreatedDate`／`ModifiedDate`、`DeleteFlag`、前綴 `PK_／FK_／DF_` | **C**：自稱「可調整的慣例框架」，但沒有設定檔，只靠「專案標準優先」一句話 |
| `database/skills/schema-conventions/SKILL.md:47-48` | view 欄位寫法 `,欄位 AS 英文名 -- 中文說明 (原始欄位) [關聯表] {選項值}` | **C**：這是把舊 ERP 欄位對映成英文名的特定做法，且是 schema-docs 的解析輸入 |
| `database/skills/schema-docs/SKILL.md:26,94-136` | 整個 skill 依賴上述註解格式 | **C**：沒有這個格式的公司用不了。範例 `ORD_MST`、`STATUS_FLG` 是 legacy ERP 命名 |
| `frontend/skills/frontend-architecture/SKILL.md:31-33` | 四層 `Presentation → Application → Domain → Infrastructure` | **C**：特定前端分層。箭頭方向也有問題（見 §4.2） |
| `frontend/skills/frontend-architecture/SKILL.md:88-96` | 「元件復用率 >80%」「互動延遲 <100ms」 | **C**：目標值是某專案的 KPI |
| `frontend/references/stacks/vue.md:1,22` | Quasar、Pinia、TanStack Query 綁在一份 | 見 §1.2 |

乾淨的部分：backend 的 `layered-architecture`、`unit-testing`（脫敏替換表用台灣範例值，公司若在台灣可用）；frontend 的 `i18n`、`runtime-debug`、`component-logic` 正文；desktop 兩個 skill 正文；database 的 `migration`、`orm-sync` 正文，通用做法與方言附錄切得乾淨。

## 3. 各 skill 判定表

編號含義：①職責 ②過寬 ③重疊 ⑥立場（A 通用／B 可設定／C 寫死）⑦建議。

### backend（7）

| skill | ① 核心職責 | ② 過寬？ | ③ 重疊 | ⑥ | ⑦ |
|---|---|---|---|---|---|
| layered-architecture（71 行） | 規範分層與依賴方向 | description「Use when 新增功能、建立實體、定義介面」等於所有後端工作都觸發（`:3`） | 與 `frontend-architecture` 概念重複；與 `lifecycle:architect` 分工清楚 | A | 保留；description 收斂成「檢查／決定分層與依賴方向」 |
| cqrs（104 行） | 拆 Command／Query／Notification | 「實作 CRUD 操作」太寬（`:3`） | 無 | B（綁 mediator） | 保留；移除 §7、§8 的公司專屬內容；description 去掉 CRUD |
| data-access（72 行） | 規範 Repository 與查詢 | 單一職責，但 description 含 raw sql、分頁、複雜 SQL | 軟刪除與 database:schema-conventions 的 `DeleteFlag` 互不引用 | B | 保留；軟刪除改成「專案若有」；`NOLOCK` 移到附錄 |
| domain-model（71 行） | 定義 Entity 與資料表映射 | 兩件事：Entity 定義、legacy／Ext 表策略 | **與 database:orm-sync 矛盾**（見 §4.1）；與 `lifecycle:architect §3` 的擴充表段（`architect.md:93-102`）重複 | **C** | 拆：通用 Entity 部分留下，legacy／Ext 策略移到 architect 或附錄；補一句「Entity 若由 scaffold 產生，改走 database:orm-sync」 |
| api-endpoint（73 行） | 規範 REST 端點 | 否 | 無 | B（路由與 `/light` 寫死） | 保留；`/light`、路由範例移到附錄 |
| background-job（54 行） | 規範背景作業與排程 | 否 | 無 | B | 保留；刪 §4 管理頁面分類 |
| unit-testing（118 行） | 寫單元測試並剪枝低價值案例 | 流程含 Step 0～5、決策矩陣、脫敏、TDD；偏長但仍同一件事 | 見 §4.3 | A（流程）／B（附錄） | 保留；是 lifecycle:tester 的規則來源 |

backend 總評：7 個 skill 邊界清楚，各管一層。問題不在拆分，在附錄綁定和 domain-model 的 legacy 偏重。

### frontend（4）

| skill | ① 核心職責 | ② 過寬？ | ③ 重疊 | ⑥ | ⑦ |
|---|---|---|---|---|---|
| frontend-architecture（106 行） | 決定前端分層、元件選型、狀態放置、重構與效能 | **是**：5 個核心職責（`:21-27`），再加主題系統、快速參考 | 主題段（`:82-84`）與 `component-logic:43-46`、`designing-ui:41-46`、`vue.md:24-33` 重複；分層與 backend:layered-architecture 概念重疊 | B／C（四層、KPI） | 收斂：主題段刪，改指向 component-logic 或 ui-ux；重構策略可獨立。四層改成「依專案既有分層」 |
| component-logic（57 行） | 把業務邏輯抽成單元 | 否 | 「語意狀態色彩」與主題系統重複 | A | 保留；主題與語意色彩段移到單一處 |
| i18n（64 行） | 偵測硬寫字串、組織翻譯 key | 否 | 與 designing-ui「多語言預留 30–40%」輕微重疊 | A | 保留 |
| runtime-debug（106 行） | 用 chrome-devtools 查前端問題 | 7 種情境各自成立，但同屬「除錯」 | 與 `browser-docs:live-drive`（見 §4.4）；工具對照表（`:31-43`）占 13 行 | A | 保留；與 live-drive 劃清分工；工具對照表可移到 references |

### database（4）

| skill | ① 核心職責 | ② 過寬？ | ③ 重疊 | ⑥ | ⑦ |
|---|---|---|---|---|---|
| schema-conventions（67 行） | 規範 table／view DDL 寫法 | 含 table、view、安全規則三塊 | 安全規則與 migration、orm-sync 重複（見 §5） | **C**（見 §2） | 抽成「專案設定可覆寫」；至少把 desired-state 目錄與命名前綴明講為預設值 |
| migration（93 行） | 管 migration 全流程與診斷 | **偏寬**：一般流程＋特殊診斷＋緊急回滾，description 316 字 | 與 orm-sync 銜接清楚 | A／B | 保留；診斷段落可移到附錄；description 精簡 |
| orm-sync（74 行） | 用 DB-first 同步 entity | 否，但 description 338 字（全 plugin 最長之一） | 與 backend:domain-model 矛盾 | B（efcpt 工具鏈） | 保留；與 domain-model 互指 |
| schema-docs（173 行） | 由 view 檔產 Markdown 結構說明 | 否（description 最短） | 依賴 schema-conventions 的註解格式 | **C** | 公司沒用該格式就用不了。保留但標明前提；範例換成中性命名 |

database 總評：migration、orm-sync 是好的通用 skill；schema-conventions／schema-docs 這對寫死了一套 ERP 遺留的 view 註解規範。

### desktop（2）

| skill | ① 核心職責 | ② 過寬？ | ③ 重疊 | ⑥ | ⑦ |
|---|---|---|---|---|---|
| mvvm（74 行） | 規範 View／ViewModel 分工 | 否 | 無 | A | 保留 |
| build-publish（78 行） | 規範桌面應用建置發佈流程 | **description 太寬**（`:3`）：「建置」「build」「編譯」「發佈」「publish」「打包」「單一檔案」這些詞在任何專案的建置工作都會觸發，卻只適用桌面 | 與 `workspace:quality-check`（建置／測試 gate）、`workspace:cross-platform` 輕微重疊 | A | 保留；description 必須加上「桌面」「安裝包」「簽章」等限定，去掉泛用的「建置／build／編譯」 |

desktop 總評：最乾淨的 plugin。若公司不做桌面應用，整個 plugin 不裝即可。

### ui-ux（3）

見 §6。

## 4. 跨 plugin 重疊

### 4.1 backend:domain-model／data-access vs database:orm-sync／schema-conventions

- **直接矛盾：**
  - `database/skills/orm-sync/SKILL.md:9`「Entity 是資料庫 schema 的鏡射，不手改自動產生的檔」。
  - `backend/skills/domain-model` 完整教人手寫帶 `[Column]`／`[Display]` 的 Entity，全文沒有提「Entity 可能由 efcpt 產生」。grep 兩個 plugin：backend 對 `efcpt|scaffold|auto generated` 零命中，database 也沒有引用 backend。
  - 同一個 .NET 專案載入兩邊，模型會得到互相衝突的指示。
- **軟刪除各說各話**：data-access（旗標欄位）、domain-model 附錄（`DELETE_FLAG`）、schema-conventions（`DeleteFlag bit`）講同一件事，三處互不引用，名稱略有不同。
- 💡 domain-model 加一句分流：「若 Entity 由 scaffold 產生（檔頭有 auto generated），不手寫，走 `database:orm-sync`」；同時 orm-sync 描述裡加上 domain-model。兩個 plugin 互相引用要寫成「可選」。

### 4.2 backend:layered-architecture vs frontend:frontend-architecture vs lifecycle:architect

- layered-architecture 是規則與檢查清單，architect 是做選型推理並產出 ADR，兩者分工清楚（layered-architecture `:58` 只在系統性違規時才派 architect）。
- 與 frontend-architecture 是**概念重複、方向有疑義**：
  - backend 明寫「依賴由外向內，Domain 最內」（`layered-architecture:22-29`）。
  - frontend 寫 `Presentation → Application → Domain → Infrastructure`（`frontend-architecture:32`），Infrastructure 在最右，若箭頭表示依賴方向，就是 Domain 依賴 Infrastructure，與 backend 相反。同一個詞「Infrastructure」在兩邊的內外位置不一致。
  - 文中沒有說明箭頭含義。
- 💡 frontend 改寫成與 backend 同一套說法（外層依賴內層），或明說箭頭是呼叫方向。

### 4.3 backend:unit-testing vs superpowers:test-driven-development vs lifecycle:tester

- unit-testing `:110` 把 Red-Green-Refactor 完整做法交給 superpowers TDD（可選），自己只提供紅燈骨架與測試價值剪枝。分工正確。
- **lifecycle:tester 重複了 unit-testing 的規則**，而不是只引用：
  - `lifecycle/agents/tester.md:35` AAA、`:42-48` Mock 決策表、`:69-76` Mock Data 與脫敏、`:84` 檢查表，與 unit-testing 的 §1、§3、§4 同內容。
  - `tester.md:123` 價值複審用「見 backend:unit-testing（可選）」，沒裝就沒有複審規則。
  - 兩份沒有同步檢查，已出現措辭差異（tester 的 Repository 列寫「記憶體 DB 或真實 DB」，unit-testing 寫「記憶體 DB 可接受、真實 DB 首選」）。
- 缺口：tester 自稱「後端與前端皆適用」，但前端沒有對應的 unit-testing skill，frontend 的 4 個 skill 沒有測試相關內容。
- 💡 把 Mock 決策表與脫敏表放單一處，另一處引用；或補同步測試。

### 4.4 frontend:runtime-debug vs browser-docs:live-drive

- 兩者都用 chrome-devtools MCP 操作執行中的前端：看 console、network、重現問題。
- 分工看似是：live-drive 重現與蒐證並交棒，runtime-debug 偏前端 state 檢視（Pinia、TanStack Query 在附錄）。
- 實際重疊：runtime-debug 的 console 分流、API 檢查、表單互動、視覺回歸（`:56-91`），live-drive 的 investigate 模式都做；兩邊 description 的觸發詞「頁面壞了幫我看」vs「重現這個 bug」會互搶。
- 兩者沒有互相引用（frontend 的相依只寫 lifecycle 與 workspace）。
- 💡 runtime-debug 縮成「框架專屬 state 檢視」（附錄就是主體），console／network／截圖那一半交給 live-drive；或至少互相引用。

## 5. 重複的安全規則（database）

「唯讀優先、DDL 前確認備份、先在測試環境彩排、大量異動分批」在以下位置各寫一份：

- `database/skills/schema-conventions/SKILL.md:53-58`
- `database/skills/migration/SKILL.md:27-33`
- `database/skills/orm-sync/SKILL.md:61-65`
- `database/README.md` 的「安全規則」一節
- user 層 rule `mssql-safety.md`（用戶層，同樣內容）

改一處要改 4 到 5 處，沒有機械檢查。建議收斂為 database plugin 一份 reference，3 個 skill 各留一行引用。

## 6. ui-ux

### 6.1 三個 skill 的分工與重疊

| skill | 內容 | 風格 |
|---|---|---|
| ui-ux-pro-max（179 行） | 8 類優先級速查、Tailwind／web 規則、交付前檢查表 | 英文 slug＋web／Tailwind 專用（`cursor-pointer`、`bg-white/80`、`max-w-6xl`、Heroicons） |
| designing-ui（83 行） | 9 條核心原則、文字、主題、響應式、失敗處理、做新畫面的步驟 | 跨平台、中文 |
| auditing-ui（50 行）＋checklist（47 行） | 唯讀審查；`context: fork`、`disable-model-invocation: true` | 跨平台 |

重疊（同一概念在 3 處）：

- 對比 4.5:1：`designing-ui:32`、`auditing-ui/references/checklist.md`「視覺與版面」、`ui-ux-pro-max:36,166`。
- 點擊區大小：designing-ui #8、checklist、pro-max `touch-target-size`。
- 載入／空／錯誤狀態：designing-ui #4、checklist「狀態」、pro-max `loading-states`、`error-feedback`。
- 顏色 token、不寫死：designing-ui「視覺與主題」、checklist、pro-max「Light／Dark Mode」，再加上 frontend 的主題段（§3 frontend 表）。**主題 token 規則共出現在 5 處**。
- 一致性：designing-ui #7、pro-max `consistency`。

designing-ui ↔ auditing-ui 關係正確：同一份 checklist 一邊自查、一邊審查。但 designing-ui `:74` 用相對路徑 `../auditing-ui/references/checklist.md` 跨 skill 讀檔，一旦 skill 目錄結構改變就斷（auditing-ui 自己用 `${CLAUDE_SKILL_DIR}`）。

### 6.2 ui-ux-pro-max 的來源與授權

- **疑似搬自外部專案，但 repo 內沒有任何出處。** 我查證的內容：
  - 名稱、內容結構與 GitHub 上 `nextlevelbuilder/ui-ux-pro-max-skill` 相符。該專案 README 自稱 MIT（我用 WebFetch 讀其 README，未讀 LICENSE 檔，也未核對著作權人）。
  - description 的 67 styles／96 palettes／56 font pairings／98 UX guidelines 與該專案**現行** README 的數字不同（現為 80／194／74／141，只有 25 charts 相同），推測是較舊版本。
  - ⚠️ 「搬自該專案」這件事是從名稱與內容推論，repo 內沒有證據（無 git 紀錄指向來源，首次進 repo 是 `9575f64` 從 `kerryhuang-plugins` 搬入）。
- **repo 內的出處與授權紀錄全無：**
  - `harvest-lock.json` 沒有 ui-ux 條目（grep 無命中）。
  - `ui-ux/README.md`、`plugin.json` 沒有出處；根目錄 `LICENSE` 只有 Kerry Huang 單一著作權人。
  - plugin 層沒有 LICENSE 檔。
- MIT 要求保留原著作權聲明。若確為改寫自該專案，目前缺授權標示。💡 請使用者確認來源後，補出處與原 MIT 聲明（或改成自寫內容、不再沿用該專案的數字與結構）。
- **description 宣稱的能力不存在。**
  - 宣稱 67 種風格、96 組配色等資料庫，但 `scripts/search.py` 與 `data/` 從未納入（`ui-ux/README.md:29-31`；`scripts/ci/validate.py:40-42` 以 KNOWN_MISSING 豁免）。
  - 宣稱「橫跨 13 種技術棧」，同一行只列 9 種，未納入的資料庫也無法查。
  - 宣稱「整合 shadcn/ui MCP」，SKILL.md 全文沒有 MCP 的任何用法，只在 `cli-workflow.md:147` 的 stack 清單出現 `shadcn` 一詞。
  - `references/cli-workflow.md`（211 行）全部在講不存在的 CLI，等於死重。
  - docs 已記錄這件事等使用者裁決（`docs/superpowers/specs/2026-12-04-skill-deps-preflight-design.md:159`）。
- **description 過寬**：702 字，約 70 個觸發詞，含「UI 設計」「版面」「配色」「動畫」「互動」「hover」「陰影」，加上「plan／build／create／design／implement／review／fix／improve／optimize／refactor UI code」，加上「.html／.tsx／.vue／.svelte」。任何前端工作都會觸發，和 designing-ui、frontend-architecture 的 description 搶觸發，也是 context 負擔最大的單一 skill description。frontmatter 的 `triggers` 欄只有 4 個詞，與 description 脫節。

💡 建議：

1. 縮成約 150 字、只講它實際提供的（速查規則、通用規則、交付前檢查表），拿掉資料庫數字與 shadcn 宣稱。
2. 刪 `cli-workflow.md`，或標明「需另行安裝 CLI 才有用」。
3. 與 designing-ui 合併。pro-max 獨有的只有 web／Tailwind 專用規則（`:107-141`）和 8 類速查，可併成 designing-ui 的 `references/web-tailwind.md`，其餘與 designing-ui 重複的刪掉。合併後 ui-ux 剩 2 個 skill（設計、審查）。
4. 查清出處與授權後補標示。

### 6.3 兒童受眾附錄（audience-kids.md，192 行）

- 載入機制是對的：只有使用者明說兒童或專案標明才載入（`designing-ui:17-19`），不影響一般專案。
- 內容分兩塊：
  - **可通用的兒童 UI 原則**（`:7-95`）：一步一件事、念題、防誤觸 300ms、遮罩分兩種、版面尺寸。
  - **個人 app 系列的規範**（`:96-130, :175-178`）：「同系列 app 的一致性」「要一致的元件」整張表（深紫標題 `#2b1d4e`、PWA 🔄 更新、主題依月份自動切換、存檔失敗提示文字「關掉 App 後進度會不見」、新功能通知給「老玩家」）、「通知其他 app 的維護者」。這是一人維護多個兒童 app 的內部規範，不是通用兒童受眾規範。
  - 預設「小一、平板橫放」（`:5`）也是特定設定。
- 判定：後半是**個人專案偏好**。
- 💡 把 `:96-130, :175-178` 拆出去：放個人專案的 `this-app.md`（附錄 `:5` 本來就設計了讀它），或搬到個人 marketplace。留下的通用原則改叫「兒童受眾」即可，預設年齡改成「請使用者提供」。

## 7. description 過寬清單

| skill | 字數 | 問題 | 建議 |
|---|---|---|---|
| ui-ux-pro-max | 702 | 約 70 個觸發詞，涵蓋整個前端 | 縮到 150 字（見 §6.2） |
| orm-sync | 338 | 「加表」「更新實體」「or when a file with auto generated header must be changed」混多個情境 | 保留「scaffold／同步 Entity」，其餘刪 |
| migration | 316 | 一般流程加 4 種特殊診斷全寫進去 | 精簡成流程名稱＋「診斷」一詞 |
| runtime-debug | 307 | 「頁面壞了幫我看」與 live-drive 重疊 | 加「前端框架 state」限定 |
| schema-conventions | 295 | 還行，但「怎麼建表」會觸發 | 保留 |
| build-publish | 251 | 「建置」「build」「編譯」「發佈」「publish」在任何專案都會觸發 | 加「桌面」「安裝包」「簽章」，去掉泛詞 |
| layered-architecture | 205 | 「新增功能」「建立實體」等於所有後端工作 | 改成「檢查分層」 |
| cqrs | 209 | 「實作 CRUD 操作」 | 去掉 CRUD |
| domain-model | 190 | 「建立新資料庫 Entity」與 orm-sync「加表」互搶 | 補「手寫」限定 |

其餘 skill 的 description 長度與範圍可接受。另外 frontend 4 個 skill 與 desktop 的 build-publish、ui-ux 的 auditing-ui 沒有 `triggers` 欄（其他 plugin 的 skill 都有）；`triggers` 供 toolkit 在 plugin 被停用時比對用，前三者在 plugin 被停用後就找不到。

## 8. lifecycle 退路檢查（backend 派發 agent）

- backend skill 內實際派發的只有 3 處，都有明確退路與「要帶附錄絕對路徑」的提醒：
  - `layered-architecture:58` → `lifecycle:architect`
  - `data-access:37` → `lifecycle:architect`
  - `unit-testing:110` → `lifecycle:tester`
  - 退路都是「沒裝 lifecycle 用 general-purpose agent，prompt 帶角色說明」。✅ 符合「可選並寫退路」。
- **README 說的比實際多**：`backend/README.md:41` 列出 `lifecycle:architect／developer／reviewer／tester`，但 SKILL.md 內沒有任何地方派發 developer 或 reviewer（grep 無命中）。README 應刪這兩個，或補上對應派發。
- 退路是一句話角色描述（「架構顧問，給 2–3 方案」），遠不如 `architect.md` 的 276 行 ADR 框架。沒裝 lifecycle 時行為降級很多，但屬可接受的退路。
- 反向耦合：lifecycle agents 用「呼叫端 prompt 傳附錄路徑」取得 backend 附錄（`architect.md:16-20`），沒傳就「照既有程式」。`backend/references/stacks/dotnet.md:3` 寫明這份附錄供 lifecycle agent 共用，但 backend README 聲稱「與 lifecycle 互不依賴」。實際是 lifecycle→backend 是單向的軟依賴（10 處引用，全寫「可選」），沒有違規。

## 9. 公司版立場彙總

| plugin | 立場 | 說明 |
|---|---|---|
| desktop | A | 直接用；不做桌面就不裝 |
| frontend | A（正文）／B（附錄綁 Quasar 套件）｜frontend-architecture 的四層與 KPI 為 C | 公司換 UI 框架需自己加附錄 |
| backend | 正文 A／B；`domain-model`、`cqrs` §7～8、`background-job` §4 為 C；`dotnet.md` 附錄為 C（綁自家框架） | 公司若用不同 .NET 框架要換附錄；不同語言要加 |
| database | migration、orm-sync 為 A／B；schema-conventions、schema-docs 為 C | 公司有自己的 DDL 規範就用自己的取代這兩個 |
| ui-ux | designing-ui、auditing-ui 為 A；ui-ux-pro-max 見授權疑慮；兒童附錄後半為 C | 公司不做兒童產品不需要附錄 |

## 10. 建議優先順序

1. 👉 確認 ui-ux-pro-max 的來源，補授權與出處，或改寫為自有內容。同時縮短 description、刪 `cli-workflow.md`。（授權風險，最優先）
2. 把 19 份重複的 §0 退路與偵測規則抽成單一 reference，加「專案指定附錄優先」一條。（公司版客製化的關鍵）
3. domain-model 與 orm-sync 互相分流，消除矛盾；domain-model 的 legacy／Ext 內容移出通用正文。
4. `dotnet.md` 改名並標明綁定的框架；公司用不同 .NET 框架時能用「依套件挑附錄」。
5. 收斂 description：build-publish、layered-architecture、cqrs、ui-ux-pro-max。
6. 去重：database 安全規則（5 處）、主題 token 規則（5 處）、lifecycle:tester 與 unit-testing 的 Mock 決策表與脫敏表。
7. 兒童附錄 `:96-130, :175-178` 搬回個人專案。
8. runtime-debug 與 live-drive 劃清並互相引用；frontend-architecture 分層箭頭方向修正；backend README 刪未使用的 developer／reviewer。
