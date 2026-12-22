# lifecycle 設定

專案設定放在專案根的 `.plugharbor/lifecycle.yml`，由 `scripts/config.py` 讀取。退出碼 2 是「缺檔、缺鍵（值為空也算）或格式錯誤」的訊號：呼叫的 skill 依 `harness-terms.md` 的提問方式問使用者，再把答案寫進該檔，不自行猜值。退出碼 3（只找到舊檔 `.plugharbor/delivery-flow.yml`）→ 停下，請使用者改名為 `lifecycle.yml`（或經同意代為 `git mv`），不問鍵、不寫檔。退出碼 6（沒裝 PyYAML）→ 停下，把 stderr 的安裝指令交給使用者，不問鍵、不寫檔。

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/config.py get ticket.tool   # 缺檔、缺鍵或格式錯誤：退出碼 2；只有舊檔：退出碼 3；沒裝 PyYAML：退出碼 6；stderr 一行說明
```

有預設值的鍵（`spec.dir`）缺檔或缺鍵時直接回預設值。專案只有舊檔 `.plugharbor/delivery-flow.yml` 時一律退出碼 3 並提示改名為 `lifecycle.yml`（鍵不變），有預設值的鍵也一樣：不要當成沒設定而重問全部鍵。`spec.dir` 沒設、而專案根 `CLAUDE.md` 有舊鍵 `sdlc-docs-path:` 時沿用其值，stderr 提示改設 `spec.dir`。兩者都沒有而專案規則（AGENTS.md、`.claude/rules/`）指定了設計文件目錄時，`lifecycle:spec` 會把它寫成 `spec.dir`。

## 鍵

「擁有者 plugin」定義該鍵的意義與格式，改鍵由它改；「讀取者」是會讀它的 skill／agent（其他 plugin 的都是可選，沒裝不影響）。skill 裡用 `config.py` 讀的鍵必須列在本表（validate.py 檢查）。

「必填」指**用到時才必填**：沒用到該鍵的流程不檢查，到用的 skill 才因退出碼 2 詢問。例如只跑 `spec` 不需要任何 `ticket.*` 或 `publish-target`。

| 鍵 | 說明 | 預設 | 擁有者 plugin | 讀取者 |
|----|------|------|------|------|
| `spec.dir` | 設計文件的目錄（相對專案根） | `docs/superpowers/specs` | lifecycle | `lifecycle:spec`、`lifecycle:spec-check`、`lifecycle:implement`、`lifecycle:qa-verify` 與探索／顧問 agent；`tickets:ticket-create`、`tickets:ticket-reply`、`tickets:triage`；`discovery:interview-prep`、`discovery:survey-existing-system` |
| `ticket.tool` | 票務工具：`linear`、`github`、`gitea`、`jira` | 無（票務操作時必填：`ticket-ops` 及經它開票、改票的 skill，如 `ticket-create`、`ticket-reply`） | tickets | `tickets:ticket-ops`、`tickets:ticket-report`、`tickets:qa-sweep`；`lifecycle:implement`、`lifecycle:qa-verify` |
| `ticket.team` | Linear 的 team 名稱或 key | 無（`linear` 時必填） | tickets | `tickets:ticket-ops` |
| `ticket.repo` | GitHub Issues 或 Gitea 的 `owner/repo` | 無（`github`、`gitea` 時必填） | tickets | `tickets:ticket-ops` |
| `ticket.gitea.url` | Gitea 根網址（如 `https://gitea.example.com`，不含 `/api/v1`）；token 從環境變數 `GITEA_TOKEN` 讀，不寫進設定檔 | 無（`gitea` 時必填） | tickets | `tickets:ticket-ops` |
| `ticket.project` | 看板。GitHub Projects：`owner`、`number`、`field`（預設 `Status`）、`options`（抽象階段 → 單選欄位的選項名）；Gitea：`number`（或依領域分看板的 `boards`，清單，每項 `{area, number}`，與 `number` 二擇一）、`options`（抽象階段 → 欄位標題）。設了 `ticket-ops` 建票時加進看板、改階段時同步改欄位 | 無（選填，只用於 `github`、`gitea`） | tickets | `tickets:ticket-ops` |
| `ticket.planning` | 專案規劃操作：`kinds`（`segment`、`idea`、`chore` 等 kind → label）、`areas`（領域合法值）、`area.mode`（`field`、`label`、`area-path`）與 `area.field`（`field` 模式的欄位名，掛在 `ticket.project` 的看板）、`rank.mode`（`native`、`marker`）。實作了 `github`、`gitea`（`gitea` 的 `area.mode` 只能是 `label`） | 無（選填；沒設的專案照舊） | tickets | `tickets:ticket-ops`、`agent-ops:unattended`、`agent-ops:tower`、`workspace:commit` |
| `ticket.states` | 抽象階段 → 工具的狀態名（Linear、Jira）或 label（GitHub、Gitea）對照 | 無（票務操作時必填，`ticket-ops` 缺鍵時與 `ticket.tool` 一併詢問） | tickets | `tickets:ticket-ops`、`tickets:ticket-report`、`tickets:qa-sweep` |
| `publish-target` | 會議記錄等文件的發布位置，`file:<相對目錄>` 或 `hedgedoc:<url>` | 無（`meeting-minutes` 發布時必填；詢問時建議 `file:docs/meetings`） | discovery | `discovery:meeting-minutes` |
| `manual-brand` | 操作手冊封面的品牌文字（字串）。`--brand` 優先；留空或不設則封面不印品牌 | 無（選填） | delivery | `delivery:operation-manual` |
| `advisor.escalate` | 顧問分流（`domain-advisor` 的 `mode: triage`）專案追加的轉交條件，字串清單；只能加不能減 plugin 內建條件 | 無（選填） | lifecycle | `lifecycle:domain-advisor`；各 plugin 的 `references/consultant-desk.md` |
| `qa.environments` | `qa-verify` 可驗收的環境清單，每項 `{name, url, writable}`；`writable` 為 true 才允許建資料與送出 | 無（`qa-verify` 必填） | lifecycle | `lifecycle:qa-verify`、`lifecycle:qa-fixture`、`tickets:qa-sweep`、`delivery:operation-manual`、`delivery:manual-explorer` |

`scale` 已在 3.0.0 移除：用 `config.py` 讀它固定回 `lean`；設定檔有這個鍵時 stderr 提示，可以刪掉。

抽象階段固定為 `backlog`、`todo`、`in-progress`、`in-review`、`done`、`canceled`；skill 只用這些名字，由 `ticket.states` 轉成工具上的實際名稱。

## 範例

規格目錄（巢狀寫法，不寫成 `spec.dir:`）：

```yaml
spec:
  dir: docs/design
```

Linear：

```yaml
ticket:
  tool: linear
  team: Platform
  states:
    backlog: Backlog
    todo: Todo
    in-progress: In Progress
    in-review: In Review
    done: Done
    canceled: Canceled
publish-target: file:docs/meetings
```

新建的 Linear team 預設 workflow 沒有 In Review：先到 team 的 Settings → Workflow 補上，否則改到 `in-review` 時 ticket-ops 會查不到狀態而停下。

GitHub Issues（狀態用 label `stage:<名稱>`，`done`、`canceled` 改為關閉 issue，對照值僅作記號）：

```yaml
ticket:
  tool: github
  repo: example-org/example-repo
  states:
    backlog: "stage:backlog"
    todo: "stage:todo"
    in-progress: "stage:in-progress"
    in-review: "stage:in-review"
    done: closed
    canceled: "closed: not planned"
  project:              # 選填：同步 GitHub Projects 看板
    owner: example-org
    number: 3
    field: Status
    options:
      backlog: Backlog
      todo: Todo
      in-progress: In Progress
      in-review: In Review
      done: Done
      canceled: Canceled
  planning:             # 選填：規劃操作（段、領域、排序）
    kinds: {segment: segment, idea: idea, chore: chore}   # kind → label
    areas: [核心平台, 進銷存, 會計]                          # 合法值
    area: {mode: field, field: 領域}                         # GitHub：field｜label；沒設 project 時 field 退回 area:<值> label
    rank: {mode: native}                                     # native｜marker
```

看板的選項要自己先在 Project 建好（名稱與 `options` 一致），並關掉 Project 內建的 workflow（Project → Workflows 的 Item closed、Item reopened、Auto-add 等），否則它會和 ticket-ops 搶著改 Status，把 not planned 關閉的票也改成 Done。gh token 要有 `project` scope（`gh auth refresh -s project`）。

Gitea Issues（階段用 label `stage:<名稱>`；`done` 只關閉 issue，`canceled` 關閉並掛 label，Gitea 沒有關閉理由；token 放環境變數 `GITEA_TOKEN`）：

```yaml
ticket:
  tool: gitea
  gitea:
    url: https://gitea.example.com
  repo: example-org/example-repo
  states:
    backlog: "stage:backlog"
    todo: "stage:todo"
    in-progress: "stage:in-progress"
    in-review: "stage:in-review"
    done: closed
    canceled: canceled
  project:              # 選填：同步 repo 層專案看板（欄位先在網頁建好）
    number: 1           # 看板網址 /<owner>/<repo>/projects/<number>
    options: {backlog: 待辦, todo: 待辦, in-progress: 進行中, in-review: 審查中, done: 完成, canceled: 完成}
  planning:             # 選填：規劃操作
    kinds: {segment: segment, idea: idea, chore: chore}
    areas: [核心平台, 進銷存]
    area: {mode: label}
```

Jira 對照範例（**未實測**，僅供參考；`config.py` 接受 `jira`，但沒有對應的票務層實作驗證過）：

```yaml
ticket:
  tool: jira
  states:
    backlog: Backlog
    todo: To Do
    in-progress: In Progress
    in-review: In Review
    done: Done
    canceled: Won't Do
```

## qa.environments

`qa-verify` 的環境可寫性只看這個鍵，不看網址、不查任何環境表，也與有無 DB 工具無關（沒有 DB 工具只影響 `含個資` 與資料斷言查核）。判準是**環境歸屬**：團隊自有、資料可任意異動的測試環境設 `writable: true`；含真實客戶資料（或自正式環境還原）的環境設 `false`。不在清單上的環境一律視為不可寫。

```yaml
qa:
  environments:
    - {name: dev, url: "https://dev.example.test/", writable: true}
    - {name: customer-copy, url: "https://copy.example.test/", writable: false}
```

登入帳密不進設定檔，放專案根的 `.plugharbor/qa.local.md`（本機檔，須加進 `.gitignore`），一個環境兩行：

```
dev-username: qa-user
dev-password: <密碼>
```

## 跨 plugin 依賴的決定

lifecycle 的實機驗收、delivery 的操作手冊等流程會叫用 `browser` 的 skill 與 agent，PDF 轉檔叫用 `doc-convert`，`agent-ops` 亦同。`plugin.json` 不宣告 `dependencies`：每個 plugin 都要能單獨安裝，叫用其他 plugin 一律可選，沒裝時照 `shared-preludes.md`「可選依賴」降級。

- 跨 plugin 叫用用命名空間 `browser:<skill>`。
- `${CLAUDE_PLUGIN_ROOT}` 只指向擁有該檔的 plugin，不能用它讀 `browser` 的檔案；因此 `harness-terms.md` 等共用素材在需要的 plugin 各放一份，由 repo 根 scripts/ci 的 validate.py 依 shared-copies.json 驗內容一致。
