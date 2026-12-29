# agent-ops

agent 派工與多 session 協作：9 個 skills（agent-dispatch、agent-mesh-check、team、tower、handoff、unattended、project-setup、usage-report、model-guide）、派工類 hook 與 herdr guard。獨立安裝不註冊 hook。以下自動行為只適用已啟用原生整合的舊版。

## 安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install agent-ops@plugharbor
```

需要 `python3`（或 `python`）與 bash；找不到 python 時 hook 一律靜默 exit 0，不影響主流程。

## Hooks

| 事件 | Hook | 作用 |
|------|------|------|
| PreToolUse `Agent` | `agent-model-guard.py` | 檢查派 subagent 時的 model 參數 |
| PreToolUse `Bash\|Write\|Edit\|MultiEdit` | `guard.py` | 依 plugin 自己的 guard 規則檔攔截（deny／ask）；有 `guards/.plugin-only`，不讀 user 層與專案層 |
| PreToolUse `.*`、PostToolUse `Edit\|Write\|MultiEdit`、UserPromptSubmit、Stop | `tower-track.py` | 塔台心跳與改動追蹤，撞檔提醒帶出對方的工作卡 id；也負責 team 的租約續約與被接手提示 |
| PreToolUse `Bash`、`PowerShell` | `tower-landing.py` | commit／merge／rebase 到預設分支、push 預設分支前跑 land-check（限 Bash），超出範圍、撞檔、落後時擋下；放行撞檔的指令要使用者按確認 |
| Stop | `dispatcher-stop-guard.py` | 派工者端：自己開的 worker pane（`hc ls` 的 parent 是本終端）已 done／idle、沒關、本回合最後一則回覆也沒提到它的 address 或 name 時擋一次，要求關掉或用 AskUserQuestion 交給使用者；`hc` 失敗一律放行 |
| Stop | `dispatch-stop-guard.py` | 被派出的 worker（有 `AGENT_DISPATCH_RESULT`）沒寫結果檔就結束時擋下一次（在等背景 subagent 等會叫醒它的工作時放行）；herdr／Herdr.app 的 worker 另設 `AGENT_DISPATCH_INTERACTIVE=1`，還沒做完可直接再結束一次 |
| Stop | `herdr-tab-title.py` | Herdr.app 內把「terminal 代號＋session 標題」同步成分頁名稱，不覆寫手動命名 |
| SessionStart | `herdr-env-context.py` | 在 herdr 或 Herdr.app 內時注入一行狀態，agent 不必再檢查能否開 worker；Herdr.app 與 Orca 內另記錄 session id（供 `mux.py session` 與換新腳本取用） |
| SessionStart | `tower-context.py` | 摘要在飛航班 |
| SessionStart | `team-context.py` | Session 團隊：`/clear` 後同一個 pane 的新 session 接續持有原本的工作卡；本 repo 有卡時印一行摘要（卡數、可認領空缺、收件匣件數） |
| PostToolUse `SendMessage` | `send-retry-hint.py` | 收件人找不到（改名後）時提示用 ListAgents 找回目前名稱、重送一次 |
| UserPromptSubmit、PostToolUse `Bash\|Write\|Edit\|MultiEdit\|Agent`、PreCompact `auto`、Stop、SessionEnd | `autopilot.py` | 只在自動駕駛中的 session 作用：commit 邊界超過 context 門檻時提醒換手；有 worker 在跑、帳本沒有空檔紀錄時擋下結束回合（只有這項會攔截，判斷不了就放行）；主控閒置太久時喚醒並發系統通知。設定見 `hooks/autopilot.json` 與 `skills/unattended/references/autopilot.md` |

回覆語言、提問格式、context 提醒、自動標題、compact 後指路等對話風格 hook 在 `session-style` plugin；回饋收集、memory 注入、停用 skill 補救與 retrospective 到期提醒（含 config-doctor、context-diet、tidy-memory、feedback-review、retrospective 與 5 支 reviewer agents）在 `governance` plugin；暫存區 hook（`scratch-ledger`、`rm-scratch-allow`）在 `workspace`，`implement-gate` 在 implement 所屬的 plugin，transcribe skill 在 `transcribe` plugin。

## 分層 guard

每個 `guards/*.md` 是一條規則，frontmatter 欄位 `tool`、`pattern`（regex）、`action`（`deny`／`ask`）、`evidence`（為什麼有這條，缺了不載入），內文是被攔時給 agent 看的修法。

通用的 git 紅線（`git-add-all`、`git-destructive`）、loop-guard、桌面通知在 `guardrails` plugin。
`guard.py` 的讀取順序是 `plugin/guards` → `~/.claude/guards` → `<專案>/.claude/guards`，同名檔由後讀的覆寫、命中多條時 deny 優先；
但 agent-ops 的 `guards/` 放了 `.plugin-only`，只讀自己這幾條，user 層與專案層交給 guardrails 評估，避免同一條規則被兩個 plugin 各跑一次。因此沒裝 guardrails 時，user 層與專案層 guard（含 git 紅線）不會被評估，退路是一起裝 guardrails。內建規則：
- `herdr-tab-create`（ask）：`herdr tab create`；手動開新 tab 只留給不回報的獨立 session（第 7 個 worker 起由 `mux.py spawn` 自己開新 tab，不經此 guard）
- `herdr-pane-run-agent`（deny）：`herdr pane run <pane> claude|codex|agy|pi`，改用 `mux.py spawn` 帶模型參數
- `hc-run-agent`（deny）：`hc run … claude|codex|agy|pi`，改用 `mux.py spawn`（漏帶 model／effort、版面與父子紀錄）

## team

跨 repo 的工作卡與名冊（`skills/team/scripts/team.py`）：session 靠 30 分鐘租約持有卡，`card new／claim／update／release`、`beat`、`roster`、`board`。卡放機器本機的狀態目錄（`$XDG_STATE_HOME/agent-team/`，Windows `%LOCALAPPDATA%\agent-team\`），不進 repo。租約過期後，持有者有 pane 就用 `mux.py alive` 確認不在、沒有 pane 就等最後心跳滿 4 小時，才算空缺；認領用跨平台檔案鎖互斥。`board` 依 repo 分組，結案、或空缺且收件匣無未勾項目的卡滿 14 天自動封存；`card release --done` 順便收掉未勾收件匣與該卡的塔台航班。Claude Code 由 `team-context.py`（SessionStart）與 `tower-track.py`（續約、被接手提示）自動配合。

轉交：`route` 依票號 → 功能名 → 路徑 → 關鍵字找出負責的卡，回 `self`／`send`／`wake`／`new`／`none`／`limit`／`untrusted`；`deliver` 寫進對方收件匣，持有者在就回傳 SendMessage 位址（其他 CLI 給 `mux.py send` 指令），卡空缺就自己用 `mux.py spawn` 開新 claude pane、送接手 prompt。防失控上限在狀態目錄的 `limits.json`（同時活著的團隊 pane 3、每日喚醒 8、派工深度 2、同卡 1 小時 1 次），每次 send／wake／排隊記進 `ledger.jsonl`，`board` 最後一行是今日派工額度，已收尾、可安全關掉的團隊 pane 另列指令。不在 herdr／Herdr.app 內時只寫收件匣。

## tower

多 session 塔台：動工前 `takeoff` 登記目標與範圍，看到與他班重疊就提醒使用者，落地前 `land-check` 核對，收工 `release`。登記表在 git common dir 的 `tower/`，同一 repo 的所有 worktree 共用（`skills/tower/scripts/tower.py`）。`skills/tower/scripts/board.py` 開本機網頁看板，看各機器、各專案的終端、航班、工作卡與計畫進度；「塔台」分頁以「要你處理」清單（撞檔→等你回覆→卡住→失聯）加運行／閒置／完成三欄呈現，可直接回覆終端、收掉失聯航班（token＋Origin＋Host 防護）；另有「工作卡」分頁（Kanban 四欄、點卡看全文、跨機器、跳到終端）。

Claude Code 另有三支 hook 自動配合：`tower-context.py`（SessionStart 摘要在飛航班）、`tower-track.py`（心跳與改動追蹤，撞檔提醒帶出對方的工作卡 id；也負責 team 的續約）、`tower-landing.py`（commit／merge／rebase 到預設分支、push 預設分支前跑 land-check，超出範圍、撞檔、落後時擋下；撞檔經使用者確認後可用 `override --kind collision` 放行並留紀錄）。專案可用 `.plugharbor/tower.yml` 的區塊式 `shared:` 清單登記共用檔（改了不算撞檔）。其他 CLI 沒有自動追蹤與硬擋，要手動跑 `land-check`。

### 看板的啟動與關閉

看板只看得到自己機器的資料（Herdr 連著的遠端機器除外），只聽 127.0.0.1，要在哪台看就在哪台開。需要 Python 3，不用另裝套件。

- **請 agent 開**：在 Claude Code 說「開塔台看板」，agent 會在背景啟動並回報網址。跟它說「關看板」就會關，關掉該 session 也會一起停。
- **自己開**：在終端機執行下列指令，會印出 `http://127.0.0.1:<port>/` 並開啟瀏覽器。在該視窗按 Ctrl+C 或關掉視窗就會停。

  ```bash
  # macOS／Linux
  python3 ~/.claude/plugins/marketplaces/plugharbor/plugins/agent-ops/skills/tower/scripts/board.py
  ```

  ```powershell
  # Windows（PowerShell）
  python "$HOME\.claude\plugins\marketplaces\plugharbor\plugins\agent-ops\skills\tower\scripts\board.py"
  ```

- 參數：`--port N` 固定 port（預設由系統挑，固定後網址可加書籤）、`--no-open` 不自動開瀏覽器。
- 看板沒有閒置自動關閉，會一直跑到被關掉為止。網頁打開過一次後，即使沒人在看，也會每 30 秒抓一次遠端機器。想常駐（例如登入就啟動）要自己用排程工作或 launchd 設定，plugin 不代管。
- Windows 執行 `python` 跳出 Microsoft Store，表示沒裝 Python。遠端機器要裝 agent-ops 0.61 以上，且能執行 `python` 或 `python3`，才會顯示航班與卡。

## unattended

使用者不在時連續推進工作單元，回來時交報告；「自動駕駛」照 `docs/roadmap.md` 段序推進到喊暫停。專案細節放 `.plugharbor/unattended.md`。裝了 `workspace` 時暫存位置與 worktree 清理照它的 skill。

## project-setup

Claude Code、Codex、agy 都可直接盤點。只有明確指定補裝、外部搜尋或設定鏡像才執行對應操作。既有檔案、Git 與全域偏好不隨盤點變動。

## agent-dispatch

把工作交給另一個 agent CLI。路由規則在 `skills/agent-dispatch/references/routing.json`：任務類型 × 難度（top／standard／cheap）查表，得出 CLI＋模型＋思考等級的候選順序，並濾掉 agent-mesh-check 沒通過的 CLI 與額度封鎖中的 CLI。

- **短問答**（`scripts/ask.mjs`）：額度用盡自動改派下一家，輸出超過 16000 字元只回摘要、全文落檔。審查材料裡有單行或過大的 diff 檔會先提醒（`scripts/diff-size.mjs`）。
- **長任務**：主 session 在 Orca 時開在 Herdr.app，其他環境依序用 herdr／Herdr.app 的 pane（一律經 `skills/agent-dispatch/scripts/mux.py`：`env`、`spawn`、`send`、`wait`、`read`、`alive`、`session`、`close`、`attach-hint`，後端自動判斷）、Ghostty 分割（macOS）、背景 worker（`scripts/bg.mjs`，在獨立或指定的 git worktree 執行；`--type` 查表並在額度用盡時改派，`--continue` 續派修正輪，`--agent` 套 Agent 定義）。
- **跨專案收件**：改走 `agent-ops:team` 的 `route`／`deliver`（舊的 `xdispatch.py` 與 dispatch-registry 已移除）。
- **claude-api**：設 `AGENT_DISPATCH_CLAUDE_API_KEY_CMD`（印 key 的指令）後，非互動派工可走 API 額度（同一支 claude、API key 計費）；沒設則與以前相同。
- **其他**：
  - 改動碰到安全、資料、DB 結構、公開介面，或超過 300 行時，挑不同家族的模型審查。
  - 額度狀態存在 `~/.local/state/agent-dispatch/state.json`；Windows 存在 `%LOCALAPPDATA%`。

## usage-report

統計本機 claude、codex、agy、pi 的用量：`node skills/usage-report/scripts/usage.mjs --range 1d|7d|30d` 產出 HTML 圖表報表與 `usage.json`，agent 再寫文字解讀，看訂閱額度花在哪。只讀本機紀錄、不連網；各家單位與限制見 `skills/usage-report/references/sources.md`（agy 只有 step 數）。

## model-guide

輸入 `/model-guide` 查清各家 AI 目前的模型，產出 `~/.claude/model-guide/<日期>/report.html`：各種工作建議用哪個模型、派工表「現在 → 建議」、規格與價格、與上次的差異。派工建議先實際呼叫一次，成功的才寫進 `routing.json` 並開 PR，不自行合併；不在 plugharbor repo 時只產報告。資料格式見 `skills/model-guide/references/data-format.md`。

## 測試

```bash
node --test plugins/agent-ops/skills/agent-dispatch/dispatch.test.mjs plugins/agent-ops/skills/agent-mesh-check/agent-mesh.test.mjs plugins/agent-ops/skills/usage-report/usage-report.test.mjs plugins/agent-ops/skills/model-guide/model-guide.test.mjs
for t in plugins/agent-ops/skills/project-setup/scripts/test_*.py; do python3 "$t" || exit 1; done
"$(command -v python || command -v python3)" -m pytest plugins/agent-ops/hooks/tests -v
for t in plugins/agent-ops/hooks/tests/*.sh plugins/agent-ops/skills/*/tests/*.sh; do bash "$t" || exit 1; done
```
