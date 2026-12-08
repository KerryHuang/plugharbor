# 沒有 herdr／Herdr.app 時的長任務：Ghostty 分割與背景 worker

`scripts/bg.mjs` 負責這兩層。偵測順序見 SKILL.md「長任務」：herdr／Herdr.app（`mux.py env`）→ Ghostty 分割 → 背景 worker。

## Ghostty 分割（看得見、可互動）

條件：macOS、目前在 Ghostty 裡（`TERM_PROGRAM=ghostty`），Ghostty 1.4 以上（有 AppleScript 字典）。
第一次執行時 macOS 會問要不要允許終端機控制 Ghostty（自動化權限），要同意。

```bash
# 開分割：在 <cwd> 執行 <指令>，印出新分割的 id
node "${CLAUDE_SKILL_DIR}/scripts/bg.mjs" ghostty-split --cwd "<cwd>" "<指令>"
# 收工：用 id 關掉（指令結束後分割不會自己關）
node "${CLAUDE_SKILL_DIR}/scripts/bg.mjs" ghostty-close <id>
```

- `<指令>` 用該 CLI 的互動模式帶初始 prompt，例如 `claude "$(cat <prompt 檔>)"`，讓使用者看得到、必要時能直接在分割裡回答。
- 分割內不設 `AGENT_DISPATCH_RESULT`：互動 worker 有人在場，Stop hook 若在它每次想問人時擋下，它可能寫出「待決」的結果檔被當成完成。
- 完成的證據是結果檔存在。主控不輪詢：Claude worker 寫完結果檔後用 SendMessage 回報；其他 CLI 的 worker 由使用者看到分割結束後告知，或主控用阻塞方式等結果檔。

### Spike 結論（2026-11-04，macOS，Ghostty 1.4.0）

- `ghostty` CLI 的 `+new-window` 在 macOS 不支援，keybind action（`new_split`）也不能從外部觸發。
- Ghostty 的 AppleScript 字典（`Ghostty.app/Contents/Resources/Ghostty.sdef`）有 `split` 指令，可以帶 `surface configuration`，裡面可設 `command`、`initial working directory`、`environment variables`。實測：
  - 在目前視窗開出右側分割。
  - 指令在指定目錄執行，環境變數（含空白的路徑）有正確傳進去。
  - 用 `close (first terminal … whose id is …)` 可以關掉。
- `wait after command` 設 false 時，指令結束後分割仍然留著，所以收工一定要明確關閉。
- 結論：可行，保留這一層。只支援 macOS；Linux 與 Windows 直接跳到背景 worker。

## 背景 worker（看不見、不能中途問人）

只在下面條件都成立時才用：

- 工作不需要中途問人。遇到要決策就停下來，寫進結果檔。
- 只在獨立 git worktree 裡改檔，不改主線、不 push。
- 主控合併前由使用者審過，或專案設定已授權主控在審查與閘門通過後自行合併（如 `agent-ops:unattended`）。
- 用不到 MCP（瀏覽器、DB）：claude worker 只放行 Bash 與編輯，MCP 工具會被拒。

```bash
node "${CLAUDE_SKILL_DIR}/scripts/bg.mjs" start (--repo <repo> | --worktree <既有 worktree>) --name <短名> (--to <cli> | --type <類型>) \
  [--model <模型>] [--effort <等級>] [--agent <plugin>:<agent>] [--timeout <秒，預設 3600>] --ws <工作目錄> <prompt 檔>
node "${CLAUDE_SKILL_DIR}/scripts/bg.mjs" start --continue <上一輪工作目錄> --name <短名> --ws <新工作目錄> [--to <cli> | --type <類型>] [--model <m>] [--effort <e>] <修正 prompt 檔>
node "${CLAUDE_SKILL_DIR}/scripts/bg.mjs" status --ws <工作目錄>   # 只讀，不等待
node "${CLAUDE_SKILL_DIR}/scripts/bg.mjs" wait --ws <工作目錄> [--timeout <秒>]   # 阻塞到結束；done→0、逾時→124、其他→1
```

- 對象：`--to` 指定一家，額度用盡照實回 `quota`、不改派；`--type` 查路由表（濾掉沒裝、未通過 agent-mesh-check、封鎖中的），監督程序遇到額度用盡、key 失效或啟動參數錯誤（模型名不存在、參數不支援，輸出很短）就封鎖那一家、在**同一個 worktree** 改派下一個候選（prompt 加一句「worktree 可能有前一位沒做完的改動」）。候選全被濾掉時 `start` exit 75。
- `start` 第一行固定是 `[bg] 交給 <cli>（<模型>／<等級>），理由：…`；改派後的實際對象看 `status.json` 的 `cli` 與 `line`（`…；改派自 claude-api（quota）`），`attempts` 記被跳過的各家與原因（`quota`／`auth`／`key`／`launch`）；`launch` 封 1 小時，多半是路由表的模型名與該 CLI 版本對不上，要修 `routing.json`。
- `--worktree`：在既有 worktree 跑（如無人值守的單元 worktree），不新建 `dispatch/<短名>` 分支；不是 git worktree 就報錯。
- `--continue`（修正輪）：沿用上一輪的 worktree 與派工方式（`--to`／`--type`，可覆寫）；沒覆寫派工方式時也沿用上一輪實際跑的模型與等級（`status.json` 的 `model`／`effort`，只套在同一家；上一輪因帳號不支援模型而改用預設的，沿用預設與 `modelNote`），`--model`／`--effort` 逐項覆寫。上一輪由 claude 或 claude-api 跑完的，用 `--resume` 接續它的 session（同一份 session 檔，換計費方式也接得上，`status.json` 記 `resumed: true`）；session 不見了就同一家開新 session 重跑。改派到別家時是新 session，所以修正 prompt 仍要自足（錯誤情境、通過條件、目前 SHA、上一輪結果檔路徑）。上一輪還在跑時不能續派。

- `--agent <plugin>:<agent>`：只對 claude／claude-api 透傳 `claude -p --agent`。實測：套上該定義的指示與 `tools` 白名單，`--permission-mode acceptEdits`／`--allowedTools Bash` 照常疊加；命令列的 `--model`／`--effort` 蓋過定義的 `model`。`--continue` 沿用上一輪的 agent（接續 session 時不重帶旗標：session 本來就是那個角色，且 `--resume` 下帶不存在的名稱也不報錯）；`--agent` 換成別的就開新 session。codex／agy／pi 沒有這個旗標，或 claude 回 `--agent '…' not found`（plugin 在該 worktree 沒啟用）時，同一家改成 prompt 叫它讀定義檔，`status.json` 記 `agentApplied: false` 與 `agentNote`；未驗證：agy／pi 實際讀不讀得到定義檔。
- `--ws` 是這個 worker 專用的工作目錄。多個 worker 放在同一個上層目錄下，並行上限以那一層計算；放在不同上層目錄的 worker 互相不計。`start` 用那一層的 `.agent-dispatch.lock` 目錄當鎖，避免同時 start 都通過上限檢查；鎖超過 60 秒沒釋放視為過期。
- `--timeout` 要是正數；參數或 prompt 檔有問題時在建 worktree 之前就報錯，不留孤兒分支。
- 工作目錄內容：
  - `wt/`：worktree，分支 `dispatch/<短名>`（用 `--worktree`／`--continue` 時沒有，改在指定的 worktree）。
  - `job.json`：派工設定。
  - `status.json`：狀態，`running`／`done`／`failed`／`quota`；另記實際對象 `cli`／`model`／`effort`、回報行 `line`、claude 系的 `sessionId`、有 `--agent` 時的 `agent`／`agentApplied`／`agentNote`。監督程序已不在卻仍寫 running 時，`status`／`wait` 顯示 `failed`（`note: supervisor gone`）；超過 `startedAt`＋timeout＋60 秒仍是 running（pid 被重用）也顯示 `failed`（`note: stale…`）。
  - `result.md`：worker 寫的結果。
  - `log.txt`：CLI 的完整輸出。
- 並行上限：
  - 預設 4（`routing.json` 的 `maxParallel`）。
  - 遇到額度用盡或逾時就降 1，最低 1，寫進狀態檔（`maxParallel`、`parallelResetAt`）。
  - 1 小時後自動恢復成路由表的值；要提早恢復就刪掉狀態檔裡這兩個欄位。
- 結束時：
  - 結果檔在 → `done`（不論輸出內容）。
  - 沒寫結果檔、輸出尾段是額度錯誤（claude-api 含 key 失效）→ 封鎖該家；`--type` 改派下一個候選，`--to` 或候選用完就是 `quota`。
  - 沒寫結果檔、短輸出裡是啟動參數錯誤（`invalid model selection` 等）→ 封鎖該家 1 小時（`launch`）；`--type` 改派下一個候選，`--to` 或候選用完就是 `failed`，`tail` 有原文。
  - 其他 → `failed`，並附輸出最後 2000 字元；監督程序本身出錯也寫 `failed` 與 `error`。
  - 最終狀態先寫，再改共用狀態檔（封鎖、降並行）；後者失敗只在 `status.json` 加 `stateError`，不改變最終狀態。
- CLI 參數用 `worker` 模式：claude `--permission-mode acceptEdits --allowedTools Bash`、pi `--tools read,bash,edit,write`，codex／agy 同 driver。
- **worker 內不用背景工作**：claude／claude-api 的 worker 帶 `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1`（Bash 沒有 `run_in_background`，逾時的指令直接被砍、不轉背景），`BASH_DEFAULT_TIMEOUT_MS` 至少 600000、`BASH_MAX_TIMEOUT_MS` 至少整輪 `--timeout`。原因：無頭 session 裡前景指令逾時會自動轉背景，背景約 10 分鐘就被停掉，worker 反覆空等到整輪逾時。各家的 prompt 尾段另寫明測試與建置前景跑；要常駐的服務用 `nohup … &` 起、自己關。`--timeout` 要含長測試的時間。
- **信任模型、不是沙箱**：上面的權限讓 worker 能跑任意 shell，「只改 worktree、不 push、不動主線」主要靠 prompt。腳本另有兩道防線，都只對 worker 程序生效、不寫進 repo 設定：
  - 不傳推送用 token：`GH_TOKEN`、`GITHUB_TOKEN`、`GH_ENTERPRISE_TOKEN`、`GITHUB_ENTERPRISE_TOKEN`、`GITLAB_TOKEN`、`GLAB_TOKEN`。確定要傳就設 `AGENT_DISPATCH_KEEP_ENV=名1,名2`。
  - 用 `GIT_CONFIG_COUNT`／`KEY`／`VALUE` 設 `protocol.allow=never`（含 file、git、ssh、http、https、ext 各自的 `protocol.<名>.allow`）：git 的 push 與 fetch 都會失敗，remote 明設 `pushurl` 也一樣。worker 需要 fetch 的工作不要用背景 worker。
  - 擋不住的：worker 自己清掉這些環境變數，或繞過 git 推送（如 `gh` 用 keychain 裡的登入、`curl` 打 API）。需要硬隔離就改用容器或另一個帳號。
- 等結束（不分平台）：呼叫者是 agent 時，`start` 後**立刻**用背景執行掛 `wait --ws <工作目錄> --timeout <start 的 timeout＋300>`，指令結束才叫得醒主控（沒有背景執行的主控如 pi 改前景跑、工具逾時設得更長，不結束回合）；`start` 最後一行印出帶好路徑與秒數的指令。`--timeout` 是每個候選各算一次，改派後可能超過：`wait` exit 124（印出 `state: timeout`）就跑 `status`，仍是 running 就重掛。換 session 接回時，對還在 running 的工作目錄重掛。
- macOS 另跳桌面通知，只給人看，不是主控的訊號。
- 收工：
  1. 使用者審 `wt/` 的改動（或照專案授權的審查與閘門）。
  2. 由主控合併。
  3. `git worktree remove <ws>/wt`，刪除分支 `dispatch/<短名>`（用 `--worktree` 的由該 worktree 的主人照它的流程清）。
  4. 刪除工作目錄。
- Windows（Git Bash）：用 node 的 detached spawn，不依賴 shell 背景工作。實機驗證見 CHANGELOG。

## macOS 防睡眠（herdr／Herdr.app 的 pane 與背景 worker 都適用）

- 長任務期間不要蓋上螢幕。蓋上會進 Clamshell Sleep，`caffeinate` 用什麼旗標都擋不住；它只擋閒置睡眠（`-i`），`-s` 也只在接電源時有效。
- 一定要蓋螢幕，就接電源並接外接螢幕（closed-display mode）。
- `sudo pmset disablesleep 1` 是系統設定，由使用者自己決定要不要開，agent 不代為執行。
- 懷疑睡過頭：`pmset -g log | grep -iE "sleep|wake"` 看睡眠原因（Clamshell、Idle、Low Power）。
