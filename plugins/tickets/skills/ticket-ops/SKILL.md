---
name: ticket-ops
description: "票務工具層：對 Linear／GitHub／Gitea 操作票與排段，依 ticket.tool 設定載入做法。其他 skill 需要操作票時叫用，不單獨觸發。觸發：「開票」「改票狀態」「在票上留言」「ticket-ops」。"
argument-hint: "<操作名> [參數…]"
model: sonnet
---

# 票務工具層（ticket-ops）

> 非 Claude Code（如 Pi）執行時，先讀 `../../references/harness-terms.md`（相對本檔實體路徑：symlink 先 `realpath`，同目錄有 `.plugharbor-root` 就以其內容為 plugin 根；Claude Code 為 `${CLAUDE_PLUGIN_ROOT}/references/harness-terms.md`，照字面執行可略過），把 Claude 專屬工具與路徑換成對應項。

其他 skill（`triage`、報表、規格類 skill）只說「建票／改階段／留言…」，實際怎麼打工具由本 skill 依設定決定。

## 0. 讀設定

先跑 `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py" ticket-ops`，單獨一次呼叫：不串接其他指令、不與其他工具並行，看到 exit code 照 `${CLAUDE_PLUGIN_ROOT}/references/deps-preflight.md` 處置後才繼續。

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/config.py get ticket.tool
```

退出碼 3（只找到舊檔 `.plugharbor/delivery-flow.yml`）→ 停下，請使用者改名為 `lifecycle.yml`（或經同意代為 `git mv`），不問鍵、不寫檔。
退出碼 6（沒裝 PyYAML）→ 停下，把 stderr 的安裝指令交給使用者，不問鍵、不寫檔；下面 `ticket_backend.py stage` 也一樣。
退出碼 2（缺檔、缺鍵或格式錯誤）→ 依 `${CLAUDE_PLUGIN_ROOT}/references/harness-terms.md` 的提問方式問使用者：`ticket.tool`，以及對應的 `ticket.team`（Linear）、`ticket.repo`（GitHub）或 `ticket.gitea.url`＋`ticket.repo`（Gitea），再逐階段問 `ticket.states` 對照（格式與範例見 `${CLAUDE_PLUGIN_ROOT}/references/config.md`），寫入 `.plugharbor/lifecycle.yml`。不自行猜值。

## 1. 載入對應 reference

| `ticket.tool` | 讀 |
|---|---|
| `linear` | `${CLAUDE_SKILL_DIR}/references/linear.md` |
| `github` | `${CLAUDE_SKILL_DIR}/references/github.md` |
| `gitea` | `${CLAUDE_SKILL_DIR}/references/gitea.md` |
| `jira` | **先告知「Jira 只有設定對照範例（`${CLAUDE_SKILL_DIR}/references/jira-example.md`），沒有實測過的實作」，使用者明確確認要繼續才往下**；確認後依範例與 Jira MCP／REST 自行對映，結果標「未實測」 |
| 其他值 | 停下，列出合法值請使用者更正設定 |

操作名稱、參數與回傳一律以 `${CLAUDE_SKILL_DIR}/references/contract.md` 為準：`create`、`set_stage`、`comment`、`attach`、`query`、`get`、`link_blocked_by`、`set_area`、`rank_move`、`next`、`reconcile`。

`set_area`、`rank_move`、`next` 與 `kind`／`area`／`rank` 欄位要有 `ticket.planning`，實作了 GitHub 與 Gitea，指令見該 backend reference 的「規劃操作」。腳本退出碼 2（沒設定、其他工具）→ 回報 stderr，不自行用別的做法代替。

## 2. 執行

1. 叫用端給操作名與參數；缺必填參數就問，不猜。
2. `set_stage`、建票帶 `stage` 時，先換成工具原生值：

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/ticket_backend.py stage <stage>
   ```

   輸出 JSON（Linear：`{"state": 名稱}`；GitHub：`labels_add`／`labels_remove`／`close`／`reason`，Gitea 無 `reason`）。退出碼 2 → 階段名不合法或 `ticket.states` 缺該階段，把 stderr 回報給叫用端，不自行補值。
3. **外洩檢查**：`create`、`comment`、改標題或描述、`attach` 的 caption 送出前，把要送的標題與內文一起寫進暫存檔再跑：

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/ticket_backend.py leak <檔>
   ```

   退出碼 4 → 停下，把命中列給叫用端，不送出、不自動改寫。退出碼 5（依序找 `$LEAK_DENYLIST` 指的檔、`~/.config/plugharbor/leak-denylist`、repo 根目錄與主 checkout 的 `.leak-denylist`，都找不到）→ GitHub 先查 `gh repo view <repo> --json visibility -q .visibility`，`PUBLIC` 就停下請使用者建 denylist，建議放 `~/.config/plugharbor/leak-denylist`（一行一個字串，`regex:` 開頭為正規式），否則警告後繼續；Gitea 先查 `GET <url>/api/v1/repos/<repo>` 的 `.private`，為 false 就停下請使用者建 denylist，否則警告後繼續；Linear 警告後繼續。
4. 照 reference 的對應步驟呼叫工具（Linear MCP、`gh` 或 Gitea REST）。
5. 回傳票 ID／URL 與實際做了什麼；工具降級（例如舊版 gh 沒有 `--parent`，父子票退回內文慣例）時明講落差。

## 對帳（雙軌時）

repo 清單為準、GitHub 跟著同步的專案，定期（建議每天）在 repo 根目錄跑：

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/reconcile.py --repo <owner/repo> [--log <jsonl>]
```

比對清單與 todo 的行尾 `#n` 對票的階段、parent、看板 Status，列出缺票號、孤兒票、未分類項。🚧 對 `in-progress` 或 `in-review` 都算一致；「[測試]」票、掛 `--exclude-label`（預設 `test`）的票、已關的 todo 票、還在 triage（掛 `triage` 或沒有 `stage:*`）的票不計。parent 預設讀 issue 的原生 parent 欄位，內文慣例的 repo 用 `--parents-json`（票號 → 父票號）覆寫；有設 `ticket.project` 才比看板，只收本 repo 的 Issue。退出碼 0 差異 0、1 有差異、3 查詢可能截斷（不得當成對帳結果）。

## 對帳（`--board-only`）

有 `ticket.planning` 的專案不比 md，改跑：

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/reconcile.py --repo <owner/repo> --board-only [--log <jsonl>]
```

檢查項目見 contract 的 `reconcile`；「[測試]」票、`--exclude-label`、還在 triage 的開著的票只計張數。退出碼 0 差異 0、1 有差異、2 設定或參數錯（含設了 `ticket.project` 卻缺 `options` 或用得到的階段對照）、3 查詢不完整（含 `gh` 失敗、0 張票、截斷、內文關係指到查不到的票，不得當成對帳結果）、6 缺 PyYAML。Gitea 讀 `GITEA_TOKEN`，看板用 `ticket.project.number` 與 `options`。輸出有「降級」行（沒設 `ticket.project`、用了內文記的父子關係）時照實回報。

## 紅線

- 外洩檢查命中就不送出。
- 改描述前先讀回原文再整份送回；送出後讀回確認有寫入（成功回應不等於寫入）。
- 不替叫用端改階段語意：階段只用 contract 的六個名字。
- 工具不支援的能力一律明講降級方式，不默默略過。
