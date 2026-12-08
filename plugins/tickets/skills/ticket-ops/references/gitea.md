# Gitea Issues backend

送出標題與內文（建票、留言、改標題或描述、附圖說明）前先照 SKILL.md §2 做外洩檢查（找不到 denylist 時，以 `GET U/api/v1/repos/R` 的 `.private` 判斷，false 就停下）。

用 REST API，以 `curl` 呼叫（不用 `tea` CLI；Windows 10 以上內建 `curl.exe`，PowerShell 要寫 `curl.exe`）。以下 `U` ＝ `ticket.gitea.url`，`R` ＝ `ticket.repo`（`owner/repo`），`T` ＝ 環境變數 `GITEA_TOKEN`（不寫進設定檔，也不印出）。每次呼叫帶：

```bash
curl -sS -H "Authorization: token $GITEA_TOKEN" -H "Content-Type: application/json" "U/api/v1/repos/R/…"
```

先 `curl -sS -o /dev/null -w "%{http_code}" -H "Authorization: token $GITEA_TOKEN" U/api/v1/user`：非 200（含 `GITEA_TOKEN` 沒設）就停下請使用者設好 token，不猜。JSON body 用 `--data-binary @<檔>`（檔由 python 的 `json.dumps` 寫出，避免 shell 跳脫與中文編碼問題）。本檔以 Gitea 28.4 實測。

## 操作對映

| 操作 | 請求 |
|---|---|
| `create` | 先確認 label 都存在並換成 id（見下「label」）；`POST /issues` body `{"title","body","labels":[<id>]}`，`stage` 轉成的 label 一併放入；回 `number`、`html_url`。有 `parent` 見「父子票」 |
| `set_stage` | 取 `stage` 轉換結果（SKILL.md §2）：`POST /issues/N/labels` `{"labels":["<名稱>"]}` 加 label（名稱即可）；`labels_remove` 的每個 label 先換成 id 再 `DELETE /issues/N/labels/<id>`（用名稱會 404；沒掛的 label 刪除也回錯，忽略）；`close` 為真 `PATCH /issues/N` `{"state":"closed"}`，否則 `{"state":"open"}`（回 201 不是 200，視為成功）。改完 `GET` 讀回確認 |
| `comment` | `POST /issues/N/comments` `{"body"}`；回 `id`、`html_url` |
| `attach` | 見「附圖」 |
| `query` | `GET /issues?state=all&type=issues&labels=<a,b>&q=<關鍵字>&since=<ISO>&before=<ISO>&limit=50&page=<n>`；見「查詢不截斷」 |
| `get` | `GET /issues/N`；`children` 用 `query labels=parent:#N`（`#` 要編碼成 `%23`；label 不存在時 Gitea 會**忽略篩選、回全部票**，所以先確認 label 存在，不存在回 `[]`，存在也要逐張核對票真的掛該 label）；`parent` 從 label `parent:#<n>` 取 |
| `link_blocked_by` | 見「blocked-by」 |

回傳欄位對映（`query`、`get`）：

- 階段：issue 為 open 取 `stage:*` label 並用 `ticket.states` 反查；closed 時有 `ticket.states.canceled` 對照的 label 為 `canceled`，否則為 `done`。label 不在對照內回 `unmapped:<name>`。
- `completedAt`：`done`（closed 且無 canceled label）才填 `closed_at`，其餘 null。`createdAt`、`updatedAt`、`url`（`html_url`）直接取；`assignee` 取 `assignee.login`，無則 null；`dueDate` 取 `due_date`（無則 null）；`priority` 取自 label `priority:<level>`（urgent／high／medium／low），無為 `none`。
- 時間範圍：`since`／`before` 只過濾 **updated** 時間；`created_after`、`created_before` 之類參數**不支援，會被靜默忽略**。建立時間、完成時間範圍一律取回後依 `created_at`、`closed_at` 自己過濾。

## label

issue 建立只收 label **id**；`stage:*`、`canceled`、`parent:#<n>`、`priority:*` 都先確認存在：

1. `GET /labels?limit=50&page=<n>` 分頁取完（`X-Total-Count`），建 名稱→id 對照。
2. 缺的 `POST /labels` `{"name","color":"#cccccc"}`（201 回 id）。
3. 之後用對照表換 id。

## 查詢不截斷

單頁上限 50（`limit=100` 也只回 50；不帶預設 30），所以：

1. 帶 `limit=50`，`page` 從 1 起，直到某頁回傳不足 50 筆（或沒有 `Link` header 的 `rel="next"`）。
2. 取完把累計筆數與第一頁的 `X-Total-Count` 比對：相符視為完整；不符（被 `q` 之外的條件分頁漂移、取的當中有人改票等）→ 回「query 完整性：可能截斷」，數字標下限。
3. 回傳附一行 `query 完整性：完整｜可能截斷`，報表要帶進去。

## 父子票

沒有原生 sub-issue，降級為慣例（回報要寫明降級）：

- 子票掛 label `parent:#<n>`，內文首行寫「父票：#<n>」。
- 換 parent：移除舊 `parent:#*` label 再加新的，並改內文首行。
- `get` 的 `children`：`query labels=parent:#<n>`（含 closed；label 不存在就回 `[]`，並逐張核對回傳的票確實掛該 label，見上）；`parent`：從 label 解析。
- 沒有 rollup：父票不會因子票全關而自動關，由叫用端照規則關。

## blocked-by

用原生 issue dependencies：`POST /issues/M/dependencies` body `{"index":<N>,"owner":"<owner>","repo":"<repo>"}`（M 被 N 擋；成功 201）。讀回 `GET /issues/M/dependencies`（M 被誰擋）、`GET /issues/N/blocks`（N 擋誰）；解除用 `DELETE /issues/M/dependencies` 同 body。重複建立回 500 `already exists`，視為已存在。blocker 關閉不通知，要通知就在關閉 blocker 時對被擋票留言。

降級：repo 設定「Enable Issue Dependencies」關閉時，dependencies 端點回 **404**（實測；權限不足時另有 403 的可能），這時改在被擋票留言 `blocked by #<N>`，回報寫「dependencies 未開啟，已降級為留言」。要開在 repo 設定的 Issues 區，或 `PATCH /repos/R` `{"has_issues":true,"internal_tracker":{"enable_issue_dependencies":true,"enable_time_tracker":true,"allow_only_contributors_to_track_time":true}}`（`has_issues` 不帶設定不生效；internal_tracker 要寫全）。

## 附圖

Gitea 有 issue 附件 API，圖真的上傳，不需 push：

```bash
curl -sS -H "Authorization: token $GITEA_TOKEN" -F "attachment=@<圖檔>" "U/api/v1/repos/R/issues/N/assets?name=<檔名>"
```

回 `browser_download_url`；把 `![<caption>](<browser_download_url>)` 貼進描述或留言。連結只有登入且有權限的人看得到圖。上傳回非 201 就回報「圖仍在本機 <path>，未附」，不得回報已附圖。

## 其他落差

- 沒有關閉理由：canceled 以 closed ＋ `ticket.states.canceled` 對照的 label 表示（見 `stage_to_native`）。
- 沒有 estimate；priority 用 label。
- 編輯描述：`PATCH /issues/N` `{"body"}` 整份取代，先 `GET` 讀回原文再改。
