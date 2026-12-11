# tickets：Gitea 版 ticket.planning 與看板同步

日期：2026-12-11
狀態：無人值守下撰寫，標「待確認」的選擇由接手 session 照推薦做，使用者可推翻

## 目的

一個用 Gitea 的專案決定以「issue＋專案看板」當功能進度的唯一正本。`ticket.planning` 目前只實作 GitHub，Gitea 專案開了這個鍵會直接退出碼 2。本設計補上 Gitea，讓 lifecycle、unattended 等「以票為準」的流程在 Gitea 上可用。前一份設計：`2026-12-10-tickets-planning-ops-design.md`。

## 目標、非目標、反目標

目標：`create` 帶 `kind`／`area`、`set_area`、`query`／`get` 回 `kind`／`area`／`rank`／`blockedBy`、`rank_move`、`next`、`reconcile --board-only`、改階段時同步看板欄位。

非目標：建看板與欄位（網頁建一次即可）、組織層看板、md 雙軌對帳、搬家腳本、`rank.mode: marker`。

反目標：階段與看板欄位各存一份狀態、要人記得手拖；讀不完整卻回「沒有下一段」。

## Gitea 28.4 看板 API 實測

在丟棄式實例上量的（同版執行檔、SQLite），與 GitHub 的差異決定了做法：

- 看板是 `/repos/{owner}/{repo}/projects/{id}`；欄位清單有順序，欄內票清單依排序回傳，分頁帶 `X-Total-Count`。
- 加票、移票用的是票的**資料庫 id**，不是票號。
- `POST …/columns/{column}/issues/{id}`：不在看板就加入；在別欄就搬過去；一律落在該欄**最後**（原本就在該欄也一樣）。
- `POST …/issues/{id}/move {column_id, sorting}`：只改這一張的排序值，不重排其他張；同值時順序不可靠。API 讀不到排序值。不在看板的票回 422。
- 關票不會移動卡片。
- 沒有跨欄的整體順序。

## 做法比較

排序（`rank_move`、`next` 的順序）：

| 做法 | 取捨 |
|---|---|
| **看板欄內順序（採用，待確認）** | 網頁拖拉即可改；只能在同一欄內排，跨欄的先後由欄位對應的階段決定 |
| 內文隱藏標記 `<!-- rank: n -->` | 有整體順序，但看板拖拉不生效，兩份順序必然不同步 |

看板同步的執行者：

| 做法 | 取捨 |
|---|---|
| **腳本 `board-sync <票號>`（採用）** | 從票現在的 label／開關推階段再移卡，冪等；建票、改階段、修對帳差異共用一個指令 |
| 照 `gitea.md` 由 agent 逐步打 curl | 要查欄位 id、換資料庫 id、判斷是否已在欄內，步驟多又容易把卡片搬到欄底 |

## 設定

`ticket.project` 在 Gitea 的形狀：`number`（看板網址 `/<owner>/<repo>/projects/<number>` 的數字）、`options`（抽象階段 → 欄位標題，可多個階段對到同一欄）。沒有 `owner`、`field`。看板一定是 `ticket.repo` 的 repo 層看板。

`ticket.planning.area.mode` 在 Gitea 只能是 `label`（`area:<值>`）。`rank.mode` 只能是 `native` 或不設。

## 行為

- **讀取**：把 Gitea 的票轉成 `planning.py` 已在吃的形狀，判定邏輯與 GitHub 共用。父票取自 `parent:#<n>` label；blocker 取原生 dependencies（逐張查）；關閉的票掛 `ticket.states.canceled` 的 label 算 canceled，否則 done；`ticket.states` 自訂的階段 label 名轉回 `stage:<階段>`。
- **blocker 讀不到**（repo 沒開 Issue Dependencies）：視為不完整（退出碼 3），不當成沒被擋。
- **整體順序**：欄位依它對應的階段排 in-review → in-progress → todo → backlog → done → canceled（一欄多階段取最前面的；沒有對應的欄排最後），欄內照看板順序。`rank` 是這個順序裡段的 1 起算序號。（待確認）
- **`rank-move`**：只接受段；不在看板先依階段加入；`--after` 必須在同一欄，否則退出碼 2 並說明先改階段。做法是把整欄依目標順序重新編號（逐張 `move`），再讀回比對。
- **`board-sync <票號>`**：沒設 `ticket.project` 印 `null`；欄位已正確就不動（避免搬到欄底）；否則移到對應欄並讀回。缺階段對照或看板沒有該欄 → 退出碼 2，列出實際欄位。
- **`reconcile --board-only`**：沿用 `board_diffs`，看板欄位標題當 Status。
- **認證**：與 `gitea.md` 相同，`ticket.gitea.url`＋環境變數 `GITEA_TOKEN`；沒設退出碼 2。
- **退出碼**：沿用現有慣例（0；1 寫入失敗或讀回不符；2 設定或參數錯；3 讀不完整；6 缺 PyYAML）。

## 檔案

新增 `gitea_planning.py`（REST 讀寫與形狀轉換）與測試；`ticket_backend.py`、`reconcile.py` 依 `ticket.tool` 分流；`planning.py` 只放寬錯誤訊息裡寫死的 GitHub 字樣。文件改 `gitea.md`、`contract.md`、`SKILL.md`、`config.md`（四份副本）。

## 驗收

單元測試（假的 transport）＋在丟棄式 Gitea 上跑完整流程：建票帶 kind／area → board-sync → planning-read → next → rank-move → 改階段 → reconcile 差異 0。既有 GitHub 測試全過。
