# toolkit

通用 hooks 與分層 guard。安裝後自動註冊，不需改 `settings.json`。另附 11 個 skills 與 5 支 reviewer agents（見下）。

## 安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install toolkit@plugharbor
```

需要 `python3`（或 `python`）與 bash；找不到 python 時 hook 一律靜默 exit 0，不影響主流程。

## Hooks

| 事件 | Hook | 作用 |
|------|------|------|
| PreToolUse `Agent` | `agent-model-guard.py` | 檢查派 subagent 時的 model 參數 |
| PreToolUse `Bash\|Write\|Edit\|MultiEdit` | `guard.py` | 依 guard 規則檔攔截（deny／ask） |
| PreToolUse `AskUserQuestion` | `ask-question-guard.py` | 題目太短、選項沒說明、沒標（推薦）就退回 |
| PostToolUseFailure、UserPromptSubmit | `loop-guard.py` | 同一輪同一失敗第 3 次注入「停下重估」提示，之後再犯只提醒使用者；subagent 各自計數，換一則 user 訊息歸零 |
| Notification、Stop | `notification.sh` | 等你回應／完工時的桌面通知與音效（macOS、Linux、Windows Git Bash） |
| Stop | `context-size-reminder.py` | context 越過級距時提醒 |
| PermissionRequest `Bash` | `rm-scratch-allow.py` | `rm` 的目標全在暫存區（session scratchpad、`.tmp/`、`.superpowers/`）、只串唯讀指令時自動核准，免得確認框讓無人值守卡住；其他照常跳確認 |
| Stop | `reply-language-guard.py` | 使用者用中日韓文提問、這回合卻有整段英文回覆時擋下一次，要求用使用者的語言重述 |
| PreToolUse `Bash\|PowerShell` | `reply-language-guard.py` | 同一套判斷套在工具呼叫的 description（使用者看得到的進度說明），英文就退回改寫 |
| Stop | `text-question-guard.py` | 回合以文字問句結尾、這回合又沒呼叫 AskUserQuestion 時擋下一次，要求改用 AskUserQuestion |
| Stop | `dispatch-stop-guard.py` | 被派出的 worker（有 `AGENT_DISPATCH_RESULT`）沒寫結果檔就結束時擋下一次；herdr／Herdr.app 的 worker 另設 `AGENT_DISPATCH_INTERACTIVE=1`，還沒做完可直接再結束一次 |
| UserPromptSubmit | `auto-session-title.py` | 套用上一回合建議的 session 標題，不覆寫手動命名；訊息提到標題時注入目前標題與各來源 |
| Stop | `herdr-tab-title.py` | Herdr.app 內把 session 標題同步成分頁名稱，不覆寫手動命名 |
| UserPromptSubmit | `feedback-capture.py` | 收集使用者糾正，寫入 `~/.claude/feedback-loop/queue.jsonl` |
| SessionStart | `herdr-env-context.py` | 在 herdr 或 Herdr.app 內時注入一行狀態，agent 不必再檢查能否開 worker；Herdr.app 內另記錄 session id 供 `mux.py session` 取用 |
| SessionStart | `team-context.py` | Session 團隊：`/clear` 後同一個 pane 的新 session 接續持有原本的工作卡；本 repo 有卡時印一行摘要（卡數、可認領空缺、收件匣件數） |
| SessionStart | `memory-context.py` | Codex／agy 開場唯讀注入（agy 用 `injectSteps` 格式） Claude Code 的 auto-memory 索引（`~/.claude/projects/<專案>/memory/MEMORY.md` 前 200 行，從 cwd 往上找）；Claude 下不輸出。pi 由 `pi/memory.ts` 以同規則寫進 system prompt 區段 |
| SessionStart、UserPromptSubmit | `disabled-skills.py` | 被明確停用的 plugharbor plugin／skill（如 /doctor 關掉的）：開場一行列名稱；使用者訊息命中其觸發詞（`triggers` 欄位或 description 的「」片語）時提示，先問再用；回「不要」只在該專案忽略 |
| SessionStart `compact` | `compact-context.py` | context 壓縮後提醒沿用使用者指示的語言與格式 |
| SessionStart `startup` | `feedback-reminder.py` | 佇列積壓或久未回顧時提醒 |
| SessionStart `startup` | `retro-due-reminder.py` | retrospective 待驗指標到期時提議回顧（讀 `.plugharbor/toolkit.yml`，驗過且無新證據不重提） |
| PostToolUse、SessionEnd、SessionStart `startup` | `scratch-ledger.py` | agent 暫存生命週期：開 `.tmp`／`.superpowers` 子資料夾時記帳並提示補用途與期限，結束時記大小，開場提議刪除過期的（每專案每天一次、前 4 大），每週或磁碟不到 20 GB 時提議全區掃描（`sweep`）；本身不刪檔 |

所有狀態寫在 `~/.claude/`（`feedback-loop/`、`context-reminder/`、`loop-guard/`、`scratch-ledger/`、`notification-sound.wav`），不寫進 plugin 目錄。

## 分層 guard

每個 `guards/*.md` 是一條規則，frontmatter 欄位 `tool`、`pattern`（regex）、`action`（`deny`／`ask`）、`evidence`（為什麼有這條，缺了不載入），內文是被攔時給 agent 看的修法。

讀取順序：`plugin/guards` → `~/.claude/guards` → `<專案>/.claude/guards`，同名檔由後讀的覆寫；
專案想放寬內建規則，放一個同名檔即可。命中多條時 deny 優先。內建規則：

- `git-add-all`（deny）：擋 `git add -A` / `.` / `--all`
- `git-destructive`（ask）：force push、`reset --hard`、`clean -f`
- `herdr-tab-create`（ask）：`herdr tab create`；手動開新 tab 只留給不回報的獨立 session（第 7 個 worker 起由 `mux.py spawn` 自己開新 tab，不經此 guard）
- `herdr-pane-run-agent`（deny）：`herdr pane run <pane> claude|codex|agy|pi`，改用 `mux.py spawn` 帶模型參數
- `hc-run-agent`（deny）：`hc run … claude|codex|agy|pi`，改用 `mux.py spawn`（漏帶 model／effort、版面與父子紀錄）

## retrospective

檢討 agent 工作流程與 plugin 本身（與 `feedback-review` 並列，共用 `references/improvement-loop.md` 的「先驗上一輪、人審、記帳」原則）。
帳本 `metrics.yml` 與報告放專案內的版控目錄，路徑設在 `.plugharbor/toolkit.yml`：

```yaml
retrospective:
  path: docs/retrospective
  units_glob: "docs/*/*"   # 選填：工作單位目錄樣式
```

附 `chain_cost.py`：統計某個工作單位花了幾個 session、幾輪、多少 token。只支援 Claude Code，只讀本機 `~/.claude/projects`。

## team

跨 repo 的工作卡與名冊（`skills/team/scripts/team.py`）：session 靠 30 分鐘租約持有卡，`card new／claim／update／release`、`beat`、`roster`、`board`。卡放機器本機的狀態目錄（`$XDG_STATE_HOME/agent-team/`，Windows `%LOCALAPPDATA%\agent-team\`），不進 repo。租約過期後，持有者有 pane 就用 `mux.py alive` 確認不在、沒有 pane 就等最後心跳滿 4 小時，才算空缺；認領用跨平台檔案鎖互斥。`board` 依 repo 分組，空缺或結案滿 14 天、收件匣無未勾項目的卡自動封存。Claude Code 由 `team-context.py`（SessionStart）與 `tower-track.py`（續約、被接手提示）自動配合。

轉交：`route` 依票號 → 功能名 → 路徑 → 關鍵字找出負責的卡，回 `self`／`send`／`wake`／`new`／`none`／`limit`／`untrusted`；`deliver` 寫進對方收件匣，持有者在就回傳 SendMessage 位址（其他 CLI 給 `mux.py send` 指令），卡空缺就自己用 `mux.py spawn` 開新 claude pane、送接手 prompt。防失控上限在狀態目錄的 `limits.json`（同時活著的團隊 pane 3、每日喚醒 8、派工深度 2、同卡 1 小時 1 次），每次 send／wake／排隊記進 `ledger.jsonl`，`board` 最後一行是今日派工額度。不在 herdr／Herdr.app 內時只寫收件匣。

## tower

多 session 塔台：動工前 `takeoff` 登記目標與範圍，看到與他班重疊就提醒使用者，落地前 `land-check` 核對，收工 `release`。登記表在 git common dir 的 `tower/`，同一 repo 的所有 worktree 共用（`skills/tower/scripts/tower.py`）。

Claude Code 另有三支 hook 自動配合：`tower-context.py`（SessionStart 摘要在飛航班）、`tower-track.py`（心跳與改動追蹤，撞檔提醒帶出對方的工作卡 id；也負責 team 的續約）、`tower-landing.py`（commit／merge／rebase 到預設分支、push 預設分支前跑 land-check，超出範圍、撞檔、落後時擋下或詢問）。專案可用 `.plugharbor/tower.yml` 的區塊式 `shared:` 清單登記共用檔（改了不算撞檔）。其他 CLI 沒有自動追蹤與硬擋，要手動跑 `land-check`。

## implement-gate

`implement-gate.py`（Claude Code PreToolUse，matcher `Skill`）：repo 有 `.plugharbor/lifecycle.yml` 時，session 第一次叫 `superpowers:writing-plans`／`executing-plans`／`subagent-driven-development` 會被擋一次，提示先叫 `lifecycle:implement`；重叫同一個 skill 即放行。沒裝 lifecycle 的 repo 沒有該檔，不作用。

## transcribe

本機語音轉逐字稿（`skills/transcribe/scripts/transcribe.py`）：Mac Apple Silicon 用 mlx-whisper、其他平台用 faster-whisper，輸出經 OpenCC `s2twp` 轉台灣繁體，每段 `[hh:mm:ss] 文字`。依賴（ffmpeg、轉錄套件、`opencc-python-reimplemented`）由使用者自裝，`transcribe.py doctor` 列出缺件與安裝指令。不上雲端、不分講者。另有 `record devices|start|status|stop`：背景用麥克風錄音、每 300 秒一個 16 kHz wav 分段，錄音與 session 脫鉤，`stop` 合併成無損的 `recording.flac`，長度核對一致後刪除分段；錄音需要 ffmpeg（`doctor --record` 檢查）。線上會議可用 `record start --source system|both` 一併錄系統播放的對方聲音（Mac 需 macOS 14.2+、Python 3.11+、`catap`，用 Core Audio tap，不必裝虛擬音訊驅動；Windows 尚未驗證、暫不開放），`live start` 會在錄音中逐段轉錄到 `transcript.md`。會議 AI 顧問「小小」（`advisor.py`，Mac）：在 `--source both` 錄音上偵測「嘿，小小」，以場合檔限定的唯讀工具呼叫 `claude -p`，用 `say` 經 BlackHole 2ch 與聚合裝置把回答送進會議，發言另存 `advisor.md`；`advisor.py doctor` 做開會前檢查。

## agent-dispatch

把工作交給另一個 agent CLI。路由規則在 `skills/agent-dispatch/references/routing.json`：任務類型 × 難度（top／standard／cheap）查表，得出 CLI＋模型＋思考等級的候選順序，並濾掉 agent-mesh-check 沒通過的 CLI 與額度封鎖中的 CLI。

- **短問答**（`scripts/ask.mjs`）：額度用盡自動改派下一家，輸出超過 16000 字元只回摘要、全文落檔。審查材料裡有單行或過大的 diff 檔會先提醒（`scripts/diff-size.mjs`）。
- **長任務**：依序用 herdr／Herdr.app 的 pane（一律經 `skills/agent-dispatch/scripts/mux.py`：`env`、`spawn`、`send`、`wait`、`read`、`alive`、`session`、`close`、`attach-hint`，後端自動判斷）、Ghostty 分割（macOS）、背景 worker（`scripts/bg.mjs`，在獨立或指定的 git worktree 執行；`--type` 查表並在額度用盡時改派，`--continue` 續派修正輪，`--agent` 套 Agent 定義）。
- **跨專案收件**：改走 `toolkit:team` 的 `route`／`deliver`（舊的 `xdispatch.py` 與 dispatch-registry 已移除）。
- **claude-api**：設 `AGENT_DISPATCH_CLAUDE_API_KEY_CMD`（印 key 的指令）後，非互動派工可走 API 額度（同一支 claude、API key 計費）；沒設則與以前相同。
- **其他**：
  - 改動碰到安全、資料、DB 結構、公開介面，或超過 300 行時，挑不同家族的模型審查。
  - 額度狀態存在 `~/.local/state/agent-dispatch/state.json`；Windows 存在 `%LOCALAPPDATA%`。

## 測試

```bash
node --test plugins/toolkit/skills/agent-dispatch/dispatch.test.mjs plugins/toolkit/skills/agent-mesh-check/agent-mesh.test.mjs
"$(command -v python || command -v python3)" -m pytest plugins/toolkit/hooks/tests -v
"$(command -v python || command -v python3)" plugins/toolkit/skills/retrospective/scripts/test_chain_cost.py
"$(command -v python || command -v python3)" -m pytest plugins/toolkit/skills/transcribe/tests -v   # 需 opencc-python-reimplemented
for t in plugins/toolkit/hooks/tests/*.sh plugins/toolkit/skills/agent-dispatch/tests/*.sh; do bash "$t" || exit 1; done
```
