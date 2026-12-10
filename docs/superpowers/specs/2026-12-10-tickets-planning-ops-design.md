# tickets：跨平台的專案規劃操作（段、領域、排序、取下一段）

日期：2026-12-10。狀態：已核可（2026-12-10）。第一個使用者：formwright（見該 repo 的 `docs/superpowers/specs/2026-12-10-project-management-migration-design.md`）。

## 意圖

formwright 的進度原本放在三處：`docs/feature.md`、`docs/roadmap.md`，以及票。三邊要靠規則和腳本對齊，成本很高。使用者決定讓票務系統當唯一來源（2026-12-10），並且要求**在 GitHub、GitLab、Gitea、Azure DevOps 上行為一致**，不能只做 GitHub。

tickets plugin 現在已有七個共用操作（`create`、`set_stage`、`comment`、`attach`、`query`、`get`、`link_blocked_by`），對接 Linear、GitHub、Gitea。不過它只管單張票，沒有「規劃」這一層：哪幾張票組成一段、各段的先後、每張票屬於哪個領域、下一段該做什麼。本設計把這一層補進共用操作，讓 agent-ops（tower、unattended）和各專案都不再讀 `feature.md`／`roadmap.md`。

## 已定決定

| 決定 | 來源 |
|---|---|
| 進度的唯一來源是票務系統，md 清單退場 | 使用者 2026-12-10 |
| 跨 GitHub、GitLab、Gitea、Azure DevOps 行為一致 | 使用者 2026-12-10 |
| 先定共用操作與四平台的對應、退回做法，只實作 GitHub；其餘平台等有專案要用再實作 | 使用者 2026-12-10 |

## 目標、非目標、反目標

- 目標：叫用端（agent-ops、各專案 AGENTS.md）只用共用操作，換平台不必改流程；平台缺的能力由 backend 退回替代做法，並回報「降級」。
- 非目標：
  - 統一各平台的網頁畫面。看板、檢視本來就長得不一樣，使用者在各平台原生介面拖拉、檢視。
  - 估時、sprint、甘特圖。
  - 這一輪實作 GitLab、Gitea、Azure DevOps、Linear 的新操作。
- 反目標：
  - 契約裡出現只有 GitHub 做得到的操作。
  - 平台缺能力時悄悄跳過，回報卻寫成功。
  - 查詢不完整（截斷、0 筆）卻當成「沒有下一段」。

## 概念

| 概念 | 意義 |
|---|---|
| 種類（kind） | `item` 功能項、`segment` 工作段、`chore` 雜事與 bug、`idea` 構想。可多值：`idea` 可和 `item` 並存；`segment` 與 `chore` 互斥，由 backend 檢查 |
| 段 | `kind=segment` 的票；它的子票就是段的範圍（沿用既有的父子票） |
| 領域（area） | 每張票最多一個，值的集合由專案設定 |
| 順序（rank） | 段之間的先後。這一輪只排段，段內子票不排 |
| 依賴 | 沿用既有的 `link_blocked_by` |
| 階段 | 沿用既有的六個抽象階段 |

## 契約新增與修改

| 操作 | 參數 | 回傳 | 說明 |
|---|---|---|---|
| `create`（修改） | 加 `kind?`（字串或清單）、`area?` | 同前 | `kind` 預設 `item` |
| `set_area` | `id`、`area` | 新值、`degraded?` | 不在設定集合內的值會 raise 並列出合法值 |
| `rank_move` | `id`、`after_id`（null＝移到最前） | 是否成功、`degraded?` | 只接受 `segment`。平台的順序掛在看板上時（GitHub），票不在看板就先加入，回報寫明補加了；沒設看板（GitHub 沒有 `ticket.project`）就 raise，不退回隱藏標記 |
| `next` | `n`（預設 3） | `{segments:[{id,title,rank,children:[{id,title,stage}],blockers:[…]}], complete}` | 只列未完成、沒被擋的段；「被擋」指 blocker 還開著（GitHub 的 blocker 關閉後仍會列在 blockedBy）。`complete=false`（截斷、查詢失敗）時，叫用端不得當成「沒有下一段」。腳本退出碼：0 正常、3 不完整 |
| `query`、`get`（修改） | — | 多回 `kind?`（清單）、`area?`、`rank?`、`blockedBy?`（含 blocker 是否還開著） | `next` 靠 `blockedBy` 判斷有沒有被擋，不必逐張讀票 |
| `reconcile`（修改） | 加 `--board-only` | 差異清單 | 不讀任何 md，只檢查：階段和看板一致；段已關時子票也全關；open 的 `item` 都在看板上（平台有看板時）；同一張票掛了兩個 area。查回 0 張票回 3，不回 0。既有的 md 模式這一輪不改 |

## 四平台對應

查證來源：官方文件（2026-12-10，URL 列在文末）。「⚠️」代表文件裡查不到，實作該平台前要先做 spike。

| 能力 | GitHub | GitLab | Gitea | Azure DevOps |
|---|---|---|---|---|
| kind | label（`segment`、`idea`…） | label | label | work item type 或 tag（實作時定） |
| 父子票 | 原生 sub-issue | Tasks／child items（免費版可用；API ⚠️，不行就沿用 Gitea 的 label 退回做法） | 沒有原生（沿用既有的 `parent:#n` label 退回做法） | 原生 Parent／Child |
| 依賴 | 原生 dependencies | blocks 要 Premium；免費版退回成「relates to」加內文標記，回報降級 | 原生 dependencies | 原生 Predecessor／Successor |
| area | Project 的單選欄位；沒設 Project 時退回 `area:<值>` label | 付費版用 scoped label `area::<值>`（平台保證互斥）；免費版用 `area:<值>` label，互斥由 backend 保證 | `area:<值>` label，互斥由 backend 保證 | Area Path |
| rank | Project item 的位置（GraphQL `updateProjectV2ItemPosition`；讀取用 `items` 的 POSITION 排序） | `relative_position`（REST reorder，免費版可用） | 沒有可用 API：退回在內文放隱藏標記 `<!-- rank: <數字> -->`（間隔編號），回報降級 | Stack Rank／Backlog Priority 欄位（用 REST PATCH 改 ⚠️） |
| 看板 | Projects v2（既有 `ticket.project`） | issue board | project board | Boards |

「backend 保證互斥」的意思是：`set_area` 先移除同一張票上其他 `area:*` label 再加新的。兩個 session 同時對同一張票做 `set_area`，仍可能留下兩個 label。這種情況接受，交給 `reconcile --board-only` 事後抓出來。

各平台還有這些限制：

- **完整性**：所有讀取都要有截斷訊號。現有 `reconcile.py` 的 `fetch_board` 用 `item-list --limit 1000`，超過上限會靜默漏項。`next`、`rank_move`、`--board-only` 讀看板時，筆數 ≥ limit 就回 3。Gitea 用 `X-Total-Count` 判斷，其他平台在實作時定義。
- **Gitea**：段的子票要用 `parent:#n` label 多查一次。用隱藏標記排序時要改寫整份內文，每次都先讀回最新版再送出。
- **GitLab**：`relative_position` 是 issue 層級的欄位，段必須是 issue，不能是 task；子票可以是 task。
- **Azure DevOps**：kind 若對應到 work item type，可能和專案既有的 type 衝突，實作時優先考慮用 tag。

### 讀取順序與檢視不一致的風險（GitHub）

GitHub 文件說 board 檢視套用排序後就不能手動重排，所以不同檢視顯示的順序可能不同。契約裡的 rank 指的是 **item 本身的 position**，不是某個檢視的顯示順序。設定上要指定一個「不設排序」的檢視給人拖拉。GitHub 實作的第一步先做 spike：在網頁拖拉後，用 GraphQL 讀回順序比對。如果不一致，退回改用 Project 的數字欄位，`rank_move` 改寫該欄位。

## 設定

`.plugharbor/lifecycle.yml` 的 `ticket` 下加 `planning`（鍵名與細節留給實作者，形狀如下）：

```yaml
ticket:
  planning:
    kinds: {segment: segment, idea: idea, chore: chore}   # kind → 平台上的 label／type
    areas: [核心平台, 進銷存, 會計]                          # 合法值
    area: {mode: field, field: 領域}                         # field｜label｜area-path；GitHub 的 field 掛在 ticket.project 指的同一個 Project，欄位名只寫在這裡一處
    rank: {mode: native}                                     # native｜marker
```

沒有 `planning` 的專案照舊。新操作沿用 `ConfigMissing` raise「未設定 planning」，退出碼 2，不猜值。新鍵要補進 `references/config.md` 的鍵表（`validate.py` 會檢查）。

## 叫用端要跟著改（plugharbor 內）

`docs/feature.md`／`docs/roadmap.md` 只保留給沒有設定 `ticket.planning` 的專案用。有設定的專案改走以下方式：

- ticket-ops 的 `SKILL.md`（含 description）與 `contract.md` 寫死「七個操作」，要一併改。
- agent-ops `unattended`：`references/autopilot.md` 的開場檢查（roadmap 存在）、每段開工前讀 roadmap 與 `feature_checklist.py --open`、帳本記 roadmap 路徑、佔位段、段收尾改 roadmap 的 commit，都要在有 `ticket.planning` 時改成 `next` 與關票。
- agent-ops `tower`：`tower.py` 的 `feature_warnings`、`_feature_unchecked` 會讀 `docs/feature.md`，在有 `ticket.planning` 時略過；共用跑道清單不必改。
- tickets 與 lifecycle 的 `feature-checklist`、workspace `commit` 的提交前檢查（`skills/commit/references/pre-commit-checks.md`）：有 `ticket.planning` 時跳過 feature.md 相關檢查。
- `setup/home` 裡的 `rules/superpowers.md`：規則改成「專案有 `ticket.planning` 就以票務系統為準，否則用 `docs/feature.md`」，改完重裝到本機。

## 驗收（這一輪：契約＋GitHub）

1. 新操作與 `--board-only` 的單元測試：照 `test_ticket_backend.py`、`test_reconcile.py` 既有的做法，用假資料覆蓋正常、降級、未設定、截斷（回 3）、0 筆（回 3）。
2. GitHub 實測：在拋棄式測試 Project 上跑 `create`（含 kind、area）、子票、`rank_move` 三次、`next`。結果要和網頁看到的順序一致。這一步同時完成上面的排序 spike。
3. contract.md 的能力差異表補上四平台的新欄位，⚠️ 的格子照實標明。
4. 叫用端改完後，在一個沒有 `planning` 的專案跑 tower 和 commit 檢查，行為要和改之前一樣（回歸測試）。

## 留給實作者

- `planning` 設定的確切鍵名。
- `rank_move`、`next` 寫成 `ticket_backend.py` 的子命令；邏輯抽成純函式，用假資料測試；平台呼叫寫在各平台的 reference 文件。
- Azure DevOps 的 kind 要對應到 work item type 還是 tag：等實作該平台時再定。
- 隱藏標記退回做法的間隔編號規則（建議從 10000 開始、每次加 10000，插入時取中點，空隙不夠就整批重編）。

## 查證來源

- GitHub：docs.github.com 的 graphql/reference/projects、rest/issues/sub-issues、rest/issues/issue-dependencies、projects 的 single-select fields、board layout、using-the-api-to-manage-projects；cli.github.com/manual/gh_project
- GitLab：docs.gitlab.com 的 api/issues、user/work_items/linked_items、user/tasks、user/work_items/custom_fields、user/project/labels、user/project/issue_board、cli/commands
- Gitea：docs.gitea.com 的 api（repo-add-issue-to-project-column、issue tags）；blog.gitea.com 的 1.6.0、1.26.0 release notes
- Azure DevOps：learn.microsoft.com 的 boards/backlogs（overview、create-your-backlog）、queries/planning-ranking-priorities、link-type-reference、rest work/backlogs、cli/azure/boards/work-item
