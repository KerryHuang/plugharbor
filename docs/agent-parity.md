# 各 CLI 對照

三端都能在專案中指定外部成品的 `ph.py show <入口>`，只讀本次操作。`agent-ops` 的 `project-setup` 可在三端盤點，補裝、鏡像和改設定各自需要明確指定。

| 建置選項 | 額外產物 | 驗證邊界 |
|---|---|---|
| `--host claude` | Claude manifest 與原生 skill 欄位 | `claude plugin validate --strict --json` 驗證入口和 agent |
| `--host codex` | Codex manifest，手動入口另附 `agents/openai.yaml` | 隔離掛載 skills，比對 `codex debug prompt-input` 掛載前、中、後的可見清單 |
| `--host agy` | 根目錄 `plugin.json`、agent 工具陣列與模型層級。限定手動叫用的入口存成 `MANUAL.md` | `agy plugin validate --strict --json` 驗證元件數，執行權限另驗 |

所有格式保留包內 `.claude-plugin/plugin.json` 供相依檢查讀取，不需要安裝 Claude Code。agy 只轉換官方可核對的工具名，未能對應的工具在建置時提示，並標在 agent 內，不能放寬成全工具權限。

建置不改任何 CLI 登錄，原生載入、信任和個別工具可用性須分開驗收。見[獨立安裝](../setup/README.md)與[驗收紀錄](./superpowers/specs/2026-12-22-plugharbor-acceptance.md)。

---

**以下只記錄舊版原生整合與 pi。** 提到安裝器時，`install.sh`、`install-project.sh` 和 `uninstall.sh` 都須以 `--legacy` 作為第一個參數。直接從 marketplace 啟用也可能註冊 hooks。

## 各 CLI 讀什麼

| CLI | plugin（skills／agents） | user 層規則 | hooks | 更新方式 |
|---|---|---|---|---|
| Claude Code | marketplace `plugharbor`，`claude plugin install <name>@plugharbor` | `~/.claude/CLAUDE.md`、`shared/`、`rules/`（install.sh `--with-home` 才複製；Codex／agy／pi 的規則副本同） | plugin 內 `hooks/hooks.json` 自動註冊；herdr 的 `herdr-parent-tag` 在 settings 範本 | `claude plugin marketplace update plugharbor`，install.sh 版號不同時自動做 |
| Codex | `codex plugin add <name>@plugharbor` | adapter 產生 `~/.codex/AGENTS.md`、`~/.codex/agents`（reviewer 轉 TOML，read-only sandbox） | adapter 合併進 `~/.codex/hooks.json`；另外 Codex 也會載入 plugin 內的 `hooks/hooks.json`（各 plugin 的 hooks，需經 `/hooks` 信任，見下） | 快照安裝；marketplace 指向本機 clone，pull 後重跑 install.sh（版號不同才重裝） |
| agy | `agy plugin install <repo>/plugins/<name>` | adapter 產生 `plugharbor-home` plugin（`rules/plugharbor-root.md`，`trigger: always_on`；path-scoped rule 轉 globs） | 該 plugin 根目錄的 `hooks.json` | 快照安裝；重跑 install.sh |
| pi | 只有 `package.json` 帶 `pi` 欄位的 plugin 會寫進 `~/.pi/agent/settings.json` 的 packages | `~/.pi/agent/APPEND_SYSTEM.md`；`~/.claude/rules` 需外部 pi-code 套件（`claude-rules.ts`）載入，須先把 pi-code 加進 `~/.pi/agent/settings.json` 的 `packages`。整包裝 pi-code 時它的 `context-imports` 已載入 `~/.claude/CLAUDE.md`，adapter 不再產生（並移除）`APPEND_SYSTEM.md`，避免重複注入 | 無（見下） | 重跑 install.sh |

adapter 是 `setup/adapters/sync-user.mjs`，用 manifest 記錄自己產生的檔，不覆蓋使用者的其他檔案。
Codex 另有 user `SessionStart` hook（`session-start.mjs`）：session 開始時若 repo 有更新，自動重新同步副本。
Codex 與 agy 的 Claude 專用操作對應見 `setup/adapters/runtime.md`。

## hook 對照（依擁有 plugin）

「擁有者」欄是註冊該 hook 的 plugin（guardrails、session-style、governance、agent-ops、workspace 各自的 `hooks/hooks.json`），Claude 欄是它實際註冊的事件。adapter 替 Codex／agy 註冊 `setup/adapters/` 下的四支精簡 hook
（`session-start.mjs`、`tool-policy.mjs`、`notify.mjs`、`loop-guard.mjs`），不是把 Python hook 搬過去；`notify.mjs`、`loop-guard.mjs` 只是把 stdin 轉給 repo 內的腳本。

**注意（Codex）**：Codex（0.164 起）會載入 plugin 的 `hooks/hooks.json`，並替換 `CLAUDE_PLUGIN_ROOT`；`codex plugin add <plugin>@plugharbor` 後會快取該檔。
因此下表 Codex 欄的「無」是指 adapter 沒有另外移植；各 plugin 的 hook 一旦在 Codex 經 `/hooks` 信任，實際上可能也會跑。已知後果：
Stop 可能同時跑 guardrails 的 `notification.sh` 與 adapter 的 `notify.mjs`（重複通知）；governance 的 `feedback-capture.py` 可能把 Codex 的 prompt 寫進 Claude 回饋佇列。
loop-guard 不受影響：Codex 0.166 解析 plugin `hooks.json` 時忽略不認得的 `PostToolUseFailure`（2026-11-03 實測），guardrails 的 UserPromptSubmit 那條只會清掉 Codex 本來就靠 `turn_id` 重置的計數。
實際行為尚未驗證，切換（cutover）時要用 `/hooks` 確認哪些 hook 生效，再決定是否在 Codex 端關掉。

| Hook | 擁有者 | Claude | Codex | agy | pi |
|---|---|---|---|---|---|
| `guard.py`（分層 guard） | guardrails | ✅ PreToolUse | 部分：`tool-policy.mjs`（PreToolUse `^Bash$`）只擋直接 git 命令與常見 `sh -c`，涵蓋 `git add -A`、force push 等；不讀 `guards/*.md`，也不管 Write／Edit | 無：adapter 只替 agy 註冊 Stop | ✅ guardrails／agent-ops 的 `pi/guard.ts`（`tool_call` 事件）轉給同一支 `guard.py`；deny 一律擋，ask 有介面就請使用者確認、沒介面擋下 |
| `agent-model-guard.py` | agent-ops | ✅ PreToolUse `Agent` | 無：Codex 的 subagent 沿用 runtime 預設模型，沒有 `sonnet`／`opus` 參數可檢查 | 無：未接 agy 的 hook（adapter 只註冊 Stop） | 無：pi 沒有原生 hook（裝 pi-code 見表下） |
| `ask-question-guard.py` | session-style | ✅ PreToolUse `AskUserQuestion` | 無：Codex 沒有 `AskUserQuestion`，提問規則改寫在 `AGENTS.md` | 無：同左，規則靠 `plugharbor-root.md` | 無：規則靠 `APPEND_SYSTEM.md`（裝 pi-code 時改由它載入的 CLAUDE.md） |
| `auto-session-title.py` | session-style | ✅ UserPromptSubmit | 無：Codex 用自己的 session 標題，可 `/rename`；不為產標題背景啟動 Claude，也不寫 Codex 內部 session DB | 無：未接 agy 的 hook（adapter 只註冊 Stop） | 無：沒有 hook；`setup/herdr/pi/session-title-prompt.md` 只是命名用提示詞，不是 hook。各 CLI 的 terminal title 在 herdr 內會由 sidebar plugin 同步到預設名稱的 tab |
| `session-end-title.py` | session-style | ✅ SessionEnd（往 transcript 追加 custom-title，依賴內部格式） | 無（未驗證：Codex 有 SessionEnd，但 transcript 沒有 ai-title／custom-title，腳本不寫入） | 無 | 無：沒有 hook |
| `feedback-capture.py` | governance | ✅ UserPromptSubmit | 無：回饋佇列只在 Claude 收集；未接 Codex 的 UserPromptSubmit | 無 | 無 |
| `feedback-reminder.py` | governance | ✅ SessionStart `startup` | 無：同上，佇列只有 Claude 端會寫入 | 無 | 無 |
| `herdr-env-context.py` | agent-ops | ✅ SessionStart | 無：adapter 未移植；照 dispatch 規則自行查 `HERDR_ENV` | 無 | 無：pi 沒有原生 hook（裝 pi-code 見表下） |
| `memory-context.py`（唯讀注入 Claude auto-memory 索引） | governance | 不輸出（Claude 自己載入） | ✅ 經 plugin `hooks/hooks.json` 的 SessionStart（Windows：0.36.2 起不再逾時，2026-11-23 實測注入；macOS 未驗） | ✅ 同左（agy 的 SessionStart 改輸出 `injectSteps`、cwd 取 `workspacePaths[0]`，2026-11-23 實測） | ✅ `pi/memory.ts`（`before_agent_start` 寫進 `claude-memory` 區段）；三者都只讀，不寫記憶 |
| `compact-context.py` | session-style | ✅ SessionStart `compact` | 無：adapter 未移植 | 無 | 無：pi 沒有原生 hook（裝 pi-code 見表下） |
| `rm-scratch-allow.py` | workspace | ✅ PermissionRequest `Bash` | 無：adapter 未移植 | 無：adapter 未移植 | 無：pi 沒有原生 hook（裝 pi-code 見表下） |
| `reply-language-guard.py` | session-style | ✅ Stop；PreToolUse `Bash\|PowerShell` 檢查 description | 無：adapter 未移植 | 無：adapter 未移植 | 無：pi 沒有原生 hook（裝 pi-code 見表下） |
| `text-question-guard.py` | session-style | ✅ Stop | 無：Codex 沒有 `AskUserQuestion`，提問規則改寫在 `AGENTS.md` | 無：同左 | 無：pi 沒有原生 hook（裝 pi-code 見表下） |
| `disabled-skills.py` | governance | ✅ SessionStart、UserPromptSubmit | 無：只讀 Claude Code 的 `enabledPlugins`／`skillOverrides` | 無 | 無 |
| `retro-due-reminder.py` | governance | ✅ SessionStart `startup` | 無：adapter 未移植；在 Codex 手動跑 retrospective | 無 | 無：pi 沒有原生 hook（裝 pi-code 見表下） |
| `scratch-ledger.py` | workspace | ✅ PostToolUse、SessionEnd、SessionStart `startup` | 無（未驗證：Codex 可能經 plugin hooks.json 載入；Codex 有 SessionEnd、shell 工具名也是 `Bash`，腳本對沒有 `reason` 的 payload 照樣運作）；`sweep` 可手動跑 | 無；`sweep` 可手動跑 | 無：pi 沒有原生 hook（裝 pi-code 見表下）；`sweep` 可手動跑 |
| `loop-guard.py` | guardrails | ✅ PostToolUseFailure、UserPromptSubmit（重置主 session） | ✅ PostToolUse：`loop-guard.mjs` 轉給同一支 `loop-guard.py`。Codex 沒有失敗事件、`tool_response` 只有輸出字串，成敗改查 `transcript_path` 裡同 `tool_use_id` 的 `item_completed`（`status: failed`／`exit_code`）；輪界用 `turn_id`；subagent 帶 `agent_id`。狀態在 `~/.codex/loop-guard/` | 無：adapter 只替 agy 註冊 Stop | 無：pi 沒有原生 hook（裝 pi-code 見表下） |
| `context-size-reminder.py` | session-style | ✅ Stop | 無：依賴 Claude transcript 格式與 context 級距；Codex 自己管理 context | 無 | 無 |
| `stop-ledger.py` | session-style | ✅ Stop（測試或 build 失敗就收手時擋一次，並寫本回合量測紀錄） | 無：依賴 Claude transcript 格式 | 無 | 無 |
| `notification.sh` | guardrails | ✅ Notification、Stop | ✅ Stop：`notify.mjs` 把 stdin 轉給 repo 內的 `notification.sh`，通知規則只維護一處（無 Notification 事件） | ✅ Stop：同一支 `notify.mjs`，經 `hooks.json` 的 `plugharbor-notify` | 無：pi 沒有原生 hook（裝 pi-code 見表下） |
| `tower-context.py` | agent-ops | ✅ SessionStart | 無（未驗證：Codex 可能經 plugin hooks.json 載入） | 無，照 skill 手動 | 無，照 skill 手動 |
| `tower-track.py` | agent-ops | ✅ PreToolUse、UserPromptSubmit、PostToolUse `Edit\|Write\|MultiEdit` | 無（未驗證：Codex 可能經 plugin hooks.json 載入） | 無，照 skill 手動 | 無，照 skill 手動 |
| `tower-landing.py` | agent-ops | ✅ PreToolUse `Bash`、`PowerShell` | 無（未驗證：Codex 可能經 plugin hooks.json 載入） | 無，照 skill 手動 | 無，照 skill 手動 |

「無」的原因是該 CLI 沒有對應事件，或該 hook 讀的資料（Claude transcript、`~/.claude/feedback-loop/`）只有 Claude 會產生。
要補的話是各 CLI 自己寫 adapter，不是搬 Python hook。

pi 裝了 pi-code 時，pi 欄的「無」不一定成立：pi-code 會在 pi 裡執行 `~/.claude/settings.json` 的 hooks，以及已啟用的 Claude plugin 的 `hooks/hooks.json`。plugin 啟不啟用照 Claude 的 `enabledPlugins`，pi 設定的 `piCode.enabledPlugins` 可單獨覆寫。實測（2026-12-11，Windows）governance 與 agent-ops 的 SessionStart 注入會出現在 pi；其餘 hook 逐條未驗證。同一個 plugin 同時是 pi package 又經 pi-code 載入時會重複，例如 governance 的 `pi/memory.ts` 與 `memory-context.py` 各注入一次記憶索引。

## 來源寫法的降級對照

Claude 格式是唯一來源；其他 CLI 碰到沒有對應的寫法時照下表處理。細節以 `references/harness-terms.md`（pi）與 `setup/adapters/runtime.md`（Codex、agy）為準。

| 來源寫法 | Codex | pi | agy |
|---|---|---|---|
| agent `model:` | 不傳，用 runtime 預設 | 依能力等級選同級模型，明給 `model`、`thinking` | 不傳，用 runtime 預設 |
| agent `tools:` | reviewer 轉 TOML，固定 read-only sandbox | 轉 pi 工具名傳 `subagent` 的 `tools`；WebSearch／WebFetch 略過 | 讀角色定義送進獨立任務，不做工具白名單 |
| `AskUserQuestion` | 改用 runtime 提問工具，規則寫在 `AGENTS.md` | `ask_user_question`；沒有就純文字一次一題 | 同 Codex，規則在 `plugharbor-root.md` |
| `${CLAUDE_PLUGIN_ROOT}` | hooks 會代換；skill 內文由模型依 realpath 換算 | 不代換，模型換成絕對路徑 | 同 Codex |
| `<plugin>:<skill>` 叫用 | 從安裝快取讀 skill | 名稱不帶前綴，讀 SKILL.md 照做 | 同 Codex |
| 跨 plugin 同名 skill／agent | `validate.py` 擋下（扁平命名會互蓋） | 同左；角色名另加 `<plugin>-` 前綴 | 同左 |
| hooks | 見上節，沒移植的改成 `AGENTS.md` 文字規則 | 沒有原生 hook，規則靠 `APPEND_SYSTEM.md`；裝 pi-code 時規則改由它載入的 CLAUDE.md，Claude 的 hooks 也會執行（見 hook 表下） | 只註冊 Stop，其餘靠 `plugharbor-root.md` |
| SKILL.md 超過 8 KB | 實測不截斷 | 未驗證 | 未驗證 |
| Playwright MCP（`mcp__playwright__*`） | 已註冊，未實測（2026-12-09 只實測 Claude Code） | 未驗證 | 未驗證 |

agy 的 agent 欄沿用 `runtime.md` 對 Codex、agy 共通的寫法（讀角色定義送進獨立任務），沒有另外實測。

SKILL.md 大小：外部 marketplace（wshobson/agents `docs/harnesses.md`）說 Codex 會截斷 body 超過 8 KB 的 skill。2026-12-07 用 Codex 0.172.0 實測 19 KB 的 agent-dispatch：context 只放名稱、簡介、路徑，用到時模型以 shell 讀整份檔，9 節都讀得到，沒有截斷。所以 validate 不檢查 byte 數，仍以 AGENTS.md 的 300 行為準；Codex 改成預載 skill body 時要重測。

## 專案層 skill 路徑（實測 2026-11-03，macOS）

Codex 0.166.0 與 agy 都讀專案根的 `.agents/skills/<skill>/SKILL.md`；Codex 會跟隨 symlink，agy 不會（見下節）：

- 回報給模型的是 link 路徑（`<專案>/.agents/skills/<skill>/SKILL.md`），不是實體路徑。
- 要求「以 SKILL.md 的實體路徑（realpath）往上兩層找 plugin 根」時，兩者都正確讀到 plugin 根的 `references/`。
- 所以專案層只建一份 `.agents/skills`，各 CLI 共用；`harness-terms.md` 寫明以 realpath 為準，複本則看同目錄的 `.plugharbor-root`。
- `setup/install-project.sh --legacy` 據此建 symlink；本機有 agy 時預設改複製。
- Windows Git Bash 的 symlink 行為：待 Windows 實測；建不了 link 時改複製並寫 `.plugharbor-root`。

### pi 與 agy（實測：pi 2026-11-13、agy 2026-11-15）

- pi：專案根的 `.agents/skills/<skill>/SKILL.md` 與 `.pi/skills/<skill>/SKILL.md` 都會載入，`.agents/skills/` 下指向 `.claude/skills/` 的相對 symlink 也會載入（`pi -p --no-session --approve` 問可用 skill 名稱，三種配置各只多出對應的那個 skill）。所以鏡像只建 `.agents/skills`，Claude Code、Codex、pi、agy 共用一份，`mirror.py` 不另建 `.pi/skills`。
- pi 的 agent 角色：Claude 的 `agents/*.md` 在 pi 不會自動出現。lifecycle、tickets、backend 各有 `scripts/gen-pi-roles.py`（三份相同、`shared-copies.json` 驗同步）產生 `pi/roles/<plugin>-<agent>.md`，由 `pi/roles.ts`（`package.json` 的 `pi.extensions`）回應 pi-herdr-agents 的 `pi-herdr-subagents:roles:discover:v1` 註冊；`subagents_list` 與 `subagent({ agent: "backend-reviewer" })` 看得到。原檔名已帶 plugin 前綴的不重複加（`tickets-scout`）。不寫死 `model`（模型名與 Claude 不同），`thinking` 依原等級（opus→high、sonnet→medium、haiku→low），`tools` 轉 pi 工具名（Glob→`find`＋`ls`），WebSearch／WebFetch 無對應而略過。沒裝 pi-herdr-agents 時 `roles.ts` 不做事。
- pi 的專案層檔案要信任才載入：沒加 `--approve` 的非互動執行，專案的 skill 不會出現（互動模式第一次開專案時會問）。pi 沒有列 skill 的子命令，只能在專案目錄用 `pi --approve -p` 問模型。
- agy：`.agents/skills/` 下的目錄 symlink 與檔案 symlink 都不會載入，只有實體複本出現在 skill 清單；沒載入的同名 skill 會被別處的同名 skill 頂替。所以 `install-project.sh` 偵測到 agy 就預設複製（`PLUGHARBOR_LINK_MODE=symlink` 可改回），代價是 plugharbor 更新後要重跑。

## 跨 CLI 實測（Windows）

版本：Claude Code 2.1.358、Codex 0.180.0、agy 1.6.7、pi 1.12.0、Orca 1.4.327。格子依序是「載入／skill／hook」：✅ 實測 2027-01-01 通過，「無」是沒有該項，「—」是本輪沒跑。只列本輪抽測的 6 個 plugin，其餘未驗證。

| plugin | Claude Code | Codex | agy | pi | Orca | herdr |
|---|---|---|---|---|---|---|
| guardrails | ✅ 0.1.3／無／✅ | ✅ 0.1.3／無／✅（adapter 擋下） | 未驗證（額度用盡）／無／無 | ✅ 0.1.3／無／✅ | Claude ✅、Codex ✅（adapter 擋下）；pi、agy 未驗證 | 本機無 herdr，沿用上次結果 |
| workspace | ✅ 3.0.5／✅／— | ✅ 3.0.5／✅／— | 未驗證（額度用盡） | ✅ 3.0.5／✅／— | 未驗證（本輪沒跑） | 同上 |
| agent-ops | ✅ 0.78.1／✅／— | ✅ 0.77.0／✅／— | 未驗證（額度用盡） | ✅ 0.77.0／✅／— | 未驗證（本輪沒跑） | 同上 |
| governance | ✅ 0.4.3／✅／— | ✅ 0.4.2／✅／— | 未驗證（額度用盡） | ✅ 0.4.2／✅／— | 未驗證（本輪沒跑） | 同上 |
| lifecycle | ✅ 6.3.9／✅／無 | ✅ 6.3.9（專案層 `.agents/skills`）／✅／無 | 未驗證（額度用盡）／—／無 | ✅ 6.3.9／✅／無 | 未驗證（本輪沒跑） | 同上 |
| research | ✅ 0.8.1／✅／無 | ✅ 0.8.1／✅／無 | 未驗證（額度用盡）／—／無 | ✅ 0.8.1／✅／無 | 未驗證（本輪沒跑） | 同上 |

- 「skill」是讀代表性 skill 並答出第一步：`workspace:commit`、`agent-dispatch`、`context-hygiene`、`spec`、`plugin-harvest`。Claude 的「載入」另以 `--output-format stream-json` 的 init 清單核對。
- hook 欄只測 `git add -A`。Codex 的拒絕訊息來自 adapter 的 `tool-policy.mjs`；plugin 的 `guard.py` 是否也拒絕，未驗證（Orca 的 Codex worker 從本機 log 看到 guardrails 的 PreToolUse 有執行）。
- `guard.py` 餵壞掉的 stdin：exit 0（放行）。
- guardrails 的 PreToolUse matcher 是 `Bash|Write|Edit|MultiEdit`，不含 `PowerShell`；Claude 用 PowerShell 工具下 git 指令是否被擋，未驗證。
- agy：回 429 `RESOURCE_EXHAUSTED`，呼叫時顯示約 72 小時後重置。
- pi：預設的 anthropic provider 登入過期（`invalid_grant`），本輪改用 `--model claude-bridge/claude-sonnet-5-6`；lifecycle 另加 `--approve`。pi 的 `agent-ops`、`governance` 清單不含限手動叫用的 skill。
- Orca：pi 依 `orca-long-task.md` 的 Windows 限制沒有開 worker；agy 因額度沒有開。

## 已知落差

- **pi 套件自動掃描**：除 `session-style`（僅 Claude Code hooks）外，其餘 19 個 plugin 都有 `package.json`，`install.sh` 掃到 `pi` 欄位就寫進 packages，不用另外維護清單。
- **不納管官方 Agent Teams／Antigravity Swarm**：各家原生多 agent 團隊隨主控 session 結束，管不到跨天與跨 repo 的任務；plugharbor 僅以原生 subagent 處理同家輕量委派，跨工具／跨天／跨 repo 協作走 `agent-ops`（設計取捨見 [2026-12-07-session-team-design.md](./superpowers/specs/2026-12-07-session-team-design.md)）。
- **Codex／agy 是快照安裝**：plugin 內容在安裝當下複製，repo 更新或 bump 版號後要重跑 `install.sh`（版號不同才重裝）。Claude 走 marketplace，同樣靠 `marketplace update` 取新版。
- **`agent-model-guard` 只由 agent-ops 註冊**：lifecycle（前身 sa-flow 4.0.0 起）不註冊，不會重複。
- **既有整合分層安裝**。使用者層由 `setup/install.sh --legacy` 管理。專案層的 `setup/install-project.sh --legacy` 預設使用 Claude local 範圍、pi 的 `.pi/settings.json`，以及 Codex 和 agy 的 `.agents/skills/`（有 agy 時複製，否則優先用 symlink）。`--shared` 只處理 Claude project 範圍。lifecycle 讀取專案的流程參數，啟用時不連帶加入 marketplace、專案指示或 superpowers。
- **plugin 互不依賴**：每個 plugin 單獨安裝都要能用，`plugin.json` 不宣告 `dependencies`（validate.py 檢查）。
  delivery 需要的截圖標註與換假資料工具與 browser 各放一份（同步測試驗內容相同）；delivery 叫用 browser／agent-ops 都是可選，沒裝照 `references/shared-preludes.md`「可選依賴」降級。
- **跨 plugin 叫用**：可選地叫另一個 plugin 的 skill 時，agent 的 `tools` 要加 `Skill`；
  `${CLAUDE_PLUGIN_ROOT}` 摸不到別的 plugin 的檔案，所以必要的共用素材各放一份。
  Claude Code、Codex、pi 都實測過（2026-11-02）：Codex 從安裝快取讀 skill，pi 從 repo 讀並照 `harness-terms.md` 把 `${CLAUDE_PLUGIN_ROOT}` 換成實際路徑。
- **pi 走 claude-bridge 時會跑 Claude Code 的 hooks**：pi-claude-bridge 會在 bridge turn 內執行 `~/.claude/settings.json` 的 hooks（見它的 README「Hooks written for Claude Code」），連 Claude Code plugin 的 SessionStart 注入也包括在內。所以 Claude Code 裝了 superpowers，每個走 bridge 的 pi session 都會收到它的開場指示，但 pi 本身沒有 superpowers 的 skill 檔（實測 2026-11-09）。這是 bridge 的行為，plugharbor 不另外幫 pi 裝 superpowers。pi 被派工時拿到的是寫好的計畫或 prompt，用不到那些 skill。
- **lifecycle 建議搭配 superpowers**：`implement` 交棒給 superpowers 的 writing-plans；沒裝走 `implement/references/fallback.md`。
- **Codex hook 需信任**：Codex 以內容雜湊記錄信任，hook 指令一變就失效；install.sh 之後要在 Codex 執行 `/hooks` 重新信任，否則 `tool-policy.mjs` 不會跑。
- **skillOverrides 對 plugin skill 的 key 寫法未驗證**：settings 範本想關掉 `handoff`、`ai-radar`，實測沒有任何 key 寫法能讓 plugin 的 skill 消失（可能是 `--plugin-dir` 的 inline plugin 不吃 override）。細節與測法見 `setup/README.md`「skillOverrides」。
- **升級流程只用 stub 測過**：`install.sh` 更新 marketplace 再重裝的行為，真 CLI 的結果在切換步驟才實機驗證。
- **herdr 子智慧體版型只有 agent-ops 腳本一種來源**：pi 的 `herdr-tree.ts` 與 Claude 派工（agent-dispatch）共用 `plugins/agent-ops/skills/agent-dispatch/scripts/herdr_layout.py`，
  不再有 pi 專用的內建版型，主 pane 永遠最大。腳本由 `setup/herdr/pi/layout-path.ts` 解出：先看 `HERDR_TREE_LAYOUT` 覆寫，再由真實路徑（realpath）往上找 agent-ops 的腳本，都沒有就印警告、不重排。
