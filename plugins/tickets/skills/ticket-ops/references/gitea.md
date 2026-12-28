# Gitea Issues backend

送出標題與內文（建票、留言、改標題或描述、附圖說明）前先照 SKILL.md §2 做外洩檢查（找不到 denylist 時，以 `GET U/api/v1/repos/R` 的 `.private` 判斷，false 就停下）。

用 REST API，以 `curl` 呼叫（不用 `tea` CLI；Windows 10 以上內建 `curl.exe`）。本檔指令是 bash 語法（`$GITEA_TOKEN`、`/dev/null`），Windows 在 Git Bash 執行。以下 `U` ＝ `ticket.gitea.url`，`R` ＝ `ticket.repo`（`owner/repo`），`T` ＝ 環境變數 `GITEA_TOKEN`（不寫進設定檔，也不印出）。

**token 不放命令列**（同機其他使用者看得到 process list）：寫進權限 600 的暫存檔，curl 用 `-H "@<檔>"` 讀。每次呼叫用這個包法，離開子 shell 即刪檔（`printf` 是 shell 內建，不另起程序）：

```bash
(
  umask 077
  H=$(mktemp) || exit 1
  trap 'rm -f "$H"' EXIT
  printf 'Authorization: token %s\n' "$GITEA_TOKEN" > "$H"
  curl -sS -w "\n%{http_code}" -H "@$H" -H "Content-Type: application/json" "U/api/v1/repos/R/…"
)
```

下文的 `curl` 指令都放在這個子 shell 裡執行（取代其中的 `curl` 那行）。

**成敗看狀態碼**：不帶 `-f` 時 4xx／5xx 不會讓 curl 失敗，每次都用 `-w "%{http_code}"` 取狀態碼判斷（最後一行即狀態碼），不是 2xx 就依下文降級或回報，不當成功。

先 `curl -sS -o /dev/null -w "%{http_code}" -H "@$H" U/api/v1/repos/R`：非 200（含 `GITEA_TOKEN` 沒設）就停下請使用者設好 token，不猜。token 要 `write:issue` 與 `write:repository`；不查 `/api/v1/user`，那要另外的 `read:user`。JSON body 用 `--data-binary @<檔>`（檔由 python 的 `json.dumps` 寫出，避免 shell 跳脫與中文編碼問題）。本檔以 Gitea 28.4 實測。

## 操作對映

| 操作 | 請求 |
|---|---|
| `create` | 先確認 label 都存在並換成 id（見下「label」）；`POST /issues` body `{"title","body","labels":[<id>]}`，`stage` 轉成的 label 一併放入；回 `number`、`html_url`。有 `parent` 見「父子票」。有 `kind`／`area` 見「規劃操作」；有設 `ticket.project` 建完跑「看板」的 `board-sync` |
| `set_stage` | 取 `stage` 轉換結果（SKILL.md §2）：`POST /issues/N/labels` `{"labels":["<名稱>"]}` 加 label（名稱即可）；`labels_remove` 的每個 label 先換成 id 再 `DELETE /issues/N/labels/<id>`（用名稱會 404；沒掛的 label 刪除也回錯，忽略）；`close` 為真 `PATCH /issues/N` `{"state":"closed"}`，否則 `{"state":"open"}`（回 201 不是 200，視為成功）。改完 `GET` 讀回確認。票還有開著的 blocker 時關閉回 412：回報是哪張擋住，不自行解除相依。有設 `ticket.project` 最後跑「看板」的 `board-sync` |
| `comment` | `POST /issues/N/comments` `{"body"}`；回 `id`、`html_url` |
| `attach` | 見「附圖」 |
| `query` | `GET /issues?state=all&type=issues&labels=<a,b>&q=<關鍵字>&since=<ISO>&before=<ISO>&limit=50&page=<n>`；見「query 篩選」「查詢不截斷」 |
| `get` | `GET /issues/N`；`children` 用 `query labels=parent:#N`（`#` 編碼成 `%23`，規則同「query 篩選」）；`parent` 從 label `parent:#<n>` 取 |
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

## query 篩選

- **label 不存在時 Gitea 會忽略該篩選、回全部票**（實測）。`labels=` 帶的每個 label 先查存在（見「label」），有任一個不存在就直接回 `[]`；存在也要把回來的票逐張核對確實掛有該 label，不符的丟掉。
- `filter.stage`：open 階段（backlog、todo、in-progress、in-review）→ `state=open`＋`labels=<ticket.states 對照的 stage label>`；`done`、`canceled` → `state=closed`，取回後依有無 `ticket.states.canceled` 對照的 label 後篩（有＝canceled、無＝done）；canceled 的 label 不存在時，canceled 回 `[]`，done 則為全部 closed 票。
- 其他篩選：`filter.label` → `labels=`；`filter.parent` → `labels=parent:#<n>`；關鍵字 → `q=`；更新時間範圍 → `since`／`before`；建立、完成時間範圍取回後自己過濾（見上）。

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

用原生 issue dependencies：`POST /issues/<id>/dependencies`（`id` 被 `blocker_id` 擋）body `{"index":<blocker_id>,"owner":"<owner>","repo":"<repo>"}`（成功 201）。讀回 `GET /issues/<id>/dependencies`（被誰擋）、`GET /issues/<blocker_id>/blocks`（擋誰）；解除用 `DELETE /issues/<id>/dependencies` 同 body。重複建立回 500 `already exists`，視為已存在。blocker 關閉不通知，要通知就在關閉 blocker 時對被擋票留言。

降級：dependencies 端點回 **404**（實測）或 403 時，**先 `GET /issues/<id>` 與 `GET /issues/<blocker_id>` 確認兩張票都存在**（票號打錯也是 404，不是未開啟；有一張不存在就回報票號錯誤，不降級）；兩張都在才判定 repo 沒開「Enable Issue Dependencies」（或權限不足），改在被擋票留言 `blocked by #<blocker_id>`，回報寫「dependencies 未開啟，已降級為留言」。要開在 repo 設定的 Issues 區，或 `PATCH /repos/R` `{"has_issues":true,"internal_tracker":{"enable_issue_dependencies":true,"enable_time_tracker":true,"allow_only_contributors_to_track_time":true}}`（`has_issues` 不帶設定不生效；internal_tracker 要寫全）。

## 附圖

Gitea 有 issue 附件 API，圖真的上傳，不需 push：

```bash
curl -sS -w "\n%{http_code}" -H "@$H" -F "attachment=@<圖檔>" "U/api/v1/repos/R/issues/N/assets?name=<檔名>"
```

回 `browser_download_url`；把 `![<caption>](<browser_download_url>)` 貼進描述或留言。連結只有登入且有權限的人看得到圖。上傳回非 201 就回報「圖仍在本機 <path>，未附」，不得回報已附圖。

## 看板

`ticket.project`：`number`（看板網址 `/<owner>/<repo>/projects/<number>` 的數字）、`options`（抽象階段 → 欄位標題，多個階段可對到同一欄）。看板是 `ticket.repo` 的 repo 層專案，看板與欄位先在網頁建好。

要依領域分成多個看板時，以 `boards` 取代 `number`（二擇一），每項是 `{area, number}`：領域要和 `ticket.planning.areas` 完全相同、不能重複，每個看板都要有 `options` 用到的欄位。清單順序就是看板的先後。票放哪個看板由它唯一的 `area:<值>` label 決定，沒掛、掛兩個或對不到看板都報錯。

關票、改 label 都不會移動卡片。建票與改階段之後在專案根跑下列指令，讀環境變數 `GITEA_TOKEN`。同步只讓卡片跟上票的階段與領域，不需核准檔；排序（`rank-move`）須依[寫入確認與接續](writes.md)指定 `--approval`，未核准時退出碼 7。

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/ticket_backend.py" board-sync <票號>
```

它從票現在的 label 與開關推出階段，移到對應欄（不在看板就加入，已在對的欄就不動）→ `{"ok","column","moved"}`；沒設看板印 `null`。多個看板時多回 `project`（看板號）；改領域（`set_area`）後也要跑，它先加進新看板、讀回確認，再從設定內的其他看板移除，中斷了重跑即可。不在設定裡的看板不會動。同一張票不要由兩個 session 同時同步：沒有鎖，撞到時會報錯要求重跑。退出碼 1 寫入失敗或讀回不符、3 讀不完整（原因在 stdout 的 `notes`）；2 設定或參數錯（缺階段對照、看板沒有該欄或欄位重名、票沒有或有多個階段 label，原因在 stderr）。照實回報，不自行移卡。不要直接打看板 API：加卡用的是資料庫 id，且重加會把卡片丟到欄底。

## 規劃操作

`.plugharbor/lifecycle.yml` 有 `ticket.planning` 才用。指令、輸出與退出碼同 `github.md`「規劃操作」（`kind`、`area`、`next`、`planning-read`、`rank-move`、`reconcile.py --board-only`），以下只列差異：

- label 先照「label」確認存在（`kind` 回傳的、各個 `area:<值>`）；`set_area` 的 `labels_remove` 照 `set_stage` 的方式以 id 刪。
- `ticket.planning.area.mode` 只能是 `label`；`rank.mode` 只能是 `native` 或不設。
- 父子看 label `parent:#<n>`、blocker 看原生 dependencies；repo 沒開 Issue Dependencies 時 `next`、`planning-read` 退出碼 3（開法見「blocked-by」）。降級寫成留言的 blocker 讀不到，內文整行 `blocked-by: #n` 才認。
- `--issues-json`／`--board-json` 不支援；`reconcile.py` 的 `--repo` 要和 `ticket.repo` 相同。
- 順序是看板的，只在欄內：整體順序依欄位對應的階段 in-review → in-progress → todo → backlog → done → canceled（沒有對應的欄排最後），欄內照看板，網頁拖拉即可改。多個看板時先比階段，再比 `boards` 的順序，最後比欄內位置。
- `rank-move` 的 `--after` 必須在同一個看板的同一欄（跨欄先改階段）；票不在自己領域的看板時先跑 `board-sync`；沒給 `--after` 是移到自己那欄的最上面。不在看板的段會依階段加入（`added: true`，欄位已正確，不必再補）。
- 對帳列出的看板差異用 `board-sync <票號>` 修。多個看板時另外檢查 `area`（開著的票對不到看板）、`board_area`（放錯看板）、`board_duplicate`（同時在兩個開著的看板；多出來的看板不在設定裡時要手動移除），開著的票不論類別都要在看板上；已關閉的看板不算。

## 其他落差

- 沒有關閉理由：canceled 以 closed ＋ `ticket.states.canceled` 對照的 label 表示（見 `stage_to_native`）。
- 沒有 estimate；priority 用 label。
- 編輯描述：`PATCH /issues/N` `{"body"}` 整份取代，先 `GET` 讀回原文再改。
