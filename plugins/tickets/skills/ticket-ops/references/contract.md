# 操作契約

叫用端只用下列操作與抽象階段；工具差異由 `linear.md`、`github.md`、`gitea.md` 吸收。

所有寫入都要逐項核對授權並查回，Gitea 的 `board-sync` 例外（不需核准檔，仍要查回）。支援 `--approval` 的操作缺少授權會回 7 和預覽，核對與接續依 [寫入確認](writes.md)。其他操作若無明確授權，僅回傳草稿。

## 抽象階段

`backlog`、`todo`、`in-progress`、`in-review`、`done`、`canceled`（與 `${CLAUDE_PLUGIN_ROOT}/references/config.md` 一致；底線寫法 `in_progress` 視為同義）。`ticket.states` 把它們對照成工具上的實際名稱。

轉換用 `scripts/ticket_backend.py`（`stage_to_native`）：

| 工具 | 回傳 |
|---|---|
| Linear | `{"state": "<state 名稱>"}` |
| GitHub | `{"labels_add": [...], "labels_remove": [...], "close": bool, "reason": "completed"｜"not planned"（僅 close 時）}` |
| Gitea | `{"labels_add": [...], "labels_remove": [...], "close": bool}`（無 `reason`） |

GitHub 慣例：階段用 label `stage:<名稱>` 表示（`ticket.states` 填 `stage:in-progress` 這類值）；`done` 與 `canceled` 不掛 label，改關閉 issue（`done` 以 completed、`canceled` 以 not planned 關閉），並移除所有 `stage:*`。未知階段會 raise 並列出合法值。

Gitea 慣例：階段同樣用 `stage:<名稱>` label；Gitea 沒有關閉理由，`done` 只關閉並移除所有階段 label，`canceled` 關閉並掛 `ticket.states.canceled` 對照的 label（如 `canceled`）。

## 操作

| 操作 | 參數 | 回傳 | 說明 |
|---|---|---|---|
| `create` | `title`、`body`、`parent?`、`labels?`、`stage?`、`kind?`、`area?` | 票 ID、URL | `parent` 為父票 ID；`stage` 預設 `backlog`。`kind`（字串或清單，預設 `item`）、`area` 見下「規劃概念」 |
| `set_stage` | `id`、`stage` | 新階段 | 先轉原生值再套用；規則見各 backend |
| `comment` | `id`、`body` | 留言 ID／URL | 冪等標記（首行固定字串）由叫用端放進 `body` |
| `attach` | `id`、`image_path`、`caption` | 內嵌用 markdown | 上傳後把圖內嵌進描述或留言。**回報必須寫明圖實際在哪、連結是否有效**；沒真正附上就明說，不得回報「已附圖」（GitHub：push 前連結是壞的，見 `github.md`，未 push 回報「圖仍在本機 <path>，未附」） |
| `query` | `filter`（階段、label、parent、更新時間、建立時間範圍、完成時間範圍、關鍵字） | 票清單（ID、標題、階段、labels、parent、updatedAt、url、`assignee?`、`createdAt?`、`completedAt?`、`priority?`、`dueDate?`、`kind?`、`area?`、`rank?`、`blockedBy?`） | 結果大時落檔，回傳路徑。**不得靜默截斷**：後端有筆數上限就分段或分頁取完，取不全要回「query 完整性：可能截斷」，數字標下限（見各 backend）。階段不在 `ticket.states` 對照內回 `unmapped:<name>` |
| `get` | `id` | 標題、body、階段、labels、parent、children ids、url、updatedAt、`board_status?`、`board_mismatch?`、`kind?`、`area?`、`rank?`、`blockedBy?` | 讀單張票全文；`parent` 無則 null，`children` 無則空 list |
| `link_blocked_by` | `id`、`blocker_id` | 是否成功、降級說明 | 見各 backend 的通知語意差異 |
| `set_area` | `id`、`area` | 新值、`degraded?` | 不在 `ticket.planning.areas` 內的值會 raise 並列出合法值 |
| `rank_move` | `id`、`after_id`（null＝移到最前） | `ok`、`added`（是否補加進看板） | 只接受 `segment`。順序掛在看板上的平台（GitHub、Gitea），票不在看板就先加入；沒設看板就 raise，不退回隱藏標記。Gitea 只能排在同一個看板、同一欄的段後面 |
| `next` | `n`（預設 3） | `{segments:[{id,title,rank,children:[{id,title,stage}],blockers:[{id,open}]}], complete, notes}` | 只列未完成、沒被擋的段（blocker 還開著才算被擋）。`complete=false`（截斷、查詢失敗、0 筆）時不得當成「沒有下一段」。降級寫在 `notes` |
| `reconcile` | `board_only?` | 差異清單 | 腳本 `scripts/reconcile.py`。`--board-only` 不讀任何 md，只檢查：階段和看板一致；段已關時子票也全關；open 的 `item` 都在看板上；同一張票掛兩個 area；`segment` 與 `chore` 並存。Gitea 設了多個看板時，open 的票不論類別都要在自己領域的看板上，且不能同時在兩個看板 |

`query` 回傳欄位中 `?` 表示後端有才回；`completedAt` 只在階段為 `done` 時非 null；`priority` 一律正規化為 `urgent`／`high`／`medium`／`low`／`none`。`estimate` 不在契約內。`kind`（清單）、`area`、`rank`、`blockedBy`（`[{id,open}]`）只在有設 `ticket.planning` 時回。`board_status`／`board_mismatch` 只在 GitHub 設了 `ticket.project` 時回：看板上的欄位值，與依 label／開關推出的值不同時 `board_mismatch` 為 true。

## 規劃概念

有設 `ticket.planning`（鍵見 `${CLAUDE_PLUGIN_ROOT}/references/config.md`）的專案才能用 `set_area`、`rank_move`、`next`、`reconcile --board-only` 與上表的規劃欄位；沒設就退出碼 2。實作了 GitHub 與 Gitea，其他 `ticket.tool` 退出碼 2。

| 概念 | 意義 |
|---|---|
| kind | `item` 功能項、`segment` 工作段、`chore` 雜事與 bug、`idea` 構想。可多值（`idea` 可和 `item` 並存）；`segment` 與 `chore` 互斥。沒有任何 kind label 的票就是 `item` |
| 段 | `kind=segment` 的票，子票就是段的範圍。內文要有一行 `設計：<repo 相對路徑>` |
| area | 每張票最多一個，合法值由 `ticket.planning.areas` 設定 |
| rank | 段之間的先後（看板順序裡段的 1 起算序號，含已關的段）；段內子票不排 |

## 能力差異摘要

| 能力 | Linear | GitHub Issues | Gitea |
|---|---|---|---|
| 階段 | team 自訂 state（先查 ID） | `stage:*` label＋open／closed | `stage:*` label＋open／closed，canceled 另掛 label |
| 父子票 | `parentId`，子票進度自動 rollup | 原生 sub-issue（`--parent`）；只有進度摘要，不自動關父票；舊版 gh 退回內文慣例 | 無原生；label `parent:#<n>` ＋內文首行「父票：#<n>」（降級） |
| blocked-by | 原生 `blockedBy`，blocker 完成時推通知 | 原生 dependencies（`--add-blocked-by`），blocker 關閉無通知 | 原生 dependencies（`POST /issues/<id>/dependencies`），blocker 關閉無通知；repo 沒開回 404（或 403）且兩張票都存在時降級為留言 |
| 讀單張票 | `get_issue`；子票另用 `list_issues(parentId)` | `gh issue view --json parent,subIssues` | `GET /issues/N`；子票用 `labels=parent:#N` 查 |
| 附圖 | 三步簽名上傳 | 無官方 API，圖存 repo、push 後再貼連結 | 原生 issue 附件 API，真上傳、不需 push |
| priority／estimate／dueDate | 原生欄位 | 無，需要時用 label | dueDate 原生；priority 用 label；無 estimate |

## 規劃能力

GitHub、Gitea 已實作；其他欄是實作時要照的對應。⚠️ 表示官方文件查不到，實作該平台前要先 spike。Linear 的規劃操作也未實作。

| 能力 | GitHub | GitLab（未實作） | Gitea | Azure DevOps（未實作） |
|---|---|---|---|---|
| kind | label | label | label | work item type 或 tag（實作時定，優先 tag） |
| 父子票 | 原生 sub-issue | Tasks／child items（免費版可用；API ⚠️，不行就沿用 Gitea 的 label 做法） | 無原生，沿用 `parent:#n` label | 原生 Parent／Child |
| 依賴 | 原生 dependencies | blocks 要 Premium；免費版退回「relates to」加內文標記，回報降級 | 原生 dependencies | 原生 Predecessor／Successor |
| area | Project 單選欄位；沒設 Project 退回 `area:<值>` label | 付費版 scoped label `area::<值>`；免費版 `area:<值>` label | `area:<值>` label | Area Path |
| rank | Project item 的位置 | `relative_position`（REST reorder，免費版可用；段必須是 issue） | 看板欄內順序（沒有跨欄順序：整體依欄位對應的階段排，見 `gitea.md`） | Stack Rank／Backlog Priority 欄位（REST PATCH ⚠️） |
| 看板 | Projects v2 | issue board | project board | Boards |

用 label 表示 area 的平台，互斥由 backend 保證（先移除其他 `area:*` 再加）；兩個 session 同時改仍可能留下兩個，由 `reconcile --board-only` 事後抓出。
