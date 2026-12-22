# setup：plugin 帶不了的 user 層設定

`setup/install.sh [--check] [--force] [--yes] [--with-home]` 會把這裡的東西裝進 `~/.claude/`，並替有裝的 CLI（claude、codex、agy、pi、herdr）註冊 user 層 plugin。`setup/uninstall.sh` 處理這套 user 層安裝。舊版 `~/.claude/` 檔案仍按內容判斷，移除前要留意同內容的自有檔案。

adapter 用 `~/.codex/plugharbor-manifest.json` 記錄寫入的副本和新增的 Codex hook。重裝不認領原本就相同的檔案或 handler。依 [Codex hook 格式](https://developers.openai.com/codex/hooks)，同一個 matcher 可有多個 handler。卸載只移除與紀錄相符的那一項，保留同組其他項目的順序。只有安裝時新建、內容未變且移除後會清空的 `hooks.json` 才整份刪除。

若 `~/.codex/hooks.json` 仍引用本機 Plugharbor 支援腳本，但缺少安裝紀錄、內容有變或有重複項目，卸載會列出事件並在移除前停止（exit 1）。舊版沒有逐項紀錄，重裝也不會補認領。先比對列出的事件與原有備份，確認仍需保留的防護有替代方案，再處理衝突。不要刪掉整組 hook 或整份設定。

`home/` 是一套 user 層規則範本（繁中回覆、溝通與派工偏好等），**預設不裝**，免得既有的 user 層被混進這些規則（`rules/` 會自動載入）。
要裝就加 `--with-home`：會留標記檔 `~/.config/plugharbor/with-home`，之後重跑 install.sh 和 Codex 的 session-start 同步都照裝，`uninstall.sh` 會移除這個標記。
沒有標記、但 `~/.claude/CLAUDE.md` 與 `home/CLAUDE.md` 完全相同的舊機器，視為已經採用，自動補上標記。
想參考的人可以直接讀 `home/`，挑需要的放進自己的 `~/.claude/`。

`--check`（install.sh 與 install-project.sh 都有）只報不改，exit code：0 一致、3 有差異、1 有步驟失敗、2 用法錯誤。

`install.sh --check-projects` 找出這台機器上落後的專案：從 `claude plugin list --json` 裡帶 `projectPath` 的 plugharbor 項目推算裝過專案層 plugin 的專案，逐一跑 `install-project.sh --check`，落後的印出修正指令，目錄已不存在的報 `STALE:`。清單不另存，每台機器讀自己的狀態；exit code 同 `--check`。更新後，開著的舊 session 要 `/reload-plugins`（pi 用 `/reload`）才會載入新版。

## plugin 分層

- **user 層**（`lib.sh` 的 `PH_USER_PLUGINS`：guardrails、agent-ops、session-style、governance、transcribe、research、graphify、browser、doc-convert、workspace）：install.sh 裝進四個 CLI。`PLUGHARBOR_PLUGINS` 可覆寫要裝哪些。從只裝 agent-ops 的舊機器升級，guardrails 等新增項目一律隨 `PH_USER_PLUGINS` 補裝。
- **專案層**（其餘的 plugin）：install.sh 發現它們裝在 user 層會自動移除（`PLUGHARBOR_PLUGINS` 明確指定的除外；`--check` 只報 `STALE:`），改用：

  ```bash
  setup/install-project.sh [--shared] [--no-claude] [--check] <專案根> <plugin…>
  ```

  `--no-claude` 略過整段 Claude Code（含 marketplace，`--check` 也不報），只裝 pi、Codex、agy（照預設 local 規則）；不可與 `--shared` 併用（exit 2）。通常先 `--shared` 裝 Claude，再 `--no-claude` 補另外三個 CLI。

  | CLI | 預設（只自己用） | `--shared`（進 git，團隊共用） |
  |---|---|---|
  | Claude Code | `plugin install --scope local` | 專案 scope 登記 marketplace 後 `plugin install --scope project` |
  | pi | 寫 `<專案>/.pi/settings.json` 的 packages，並加進 `.git/info/exclude` | 略過 |
  | Codex、agy | 在 `<專案>/.agents/skills/` 建 symlink 或複本（見下），並加進 `.git/info/exclude` | 略過 |

  Codex 與 agy 都讀 `<專案>/.agents/skills/<skill>/SKILL.md`，兩者共用一份；Codex 跟隨 symlink：
  `.agents/plugharbor/<plugin>` 指向 clone 的 `plugins/<plugin>`，`.agents/skills/<skill>` 指向 `../plugharbor/<plugin>/skills/<skill>`。
  skill 的 plugin 根以 SKILL.md 的 realpath 往上兩層為準，所以 references 讀得到。
  已存在、不是 plugharbor 的同名項目（例如設定鏡像 `mirror.py` 產生的 skill）一律 `SKIP:` 不動；指向 plugharbor 但失效的 link，`--check` 報 `BROKEN:`、實跑移除。
  建不了 symlink（Windows 沒開開發人員模式）時改複製 skill，同目錄寫 `.plugharbor-root` 記 plugin 根，印 WARN；plugharbor 更新後要重跑。
  agy 不載入 symlink 的 skill，所以本機有 agy 時預設複製並印 NOTE；要 symlink 就設 `PLUGHARBOR_LINK_MODE=symlink`。

  `--shared` 且含 lifecycle 時另做專案層接點（邏輯在 `setup/lib/project_hooks.py`）：`AGENTS.md` 寫入 lifecycle 段落（`<!-- plugharbor-lifecycle begin/end -->` 標記內，標記外不動；標記不成對則 `FAIL:` 不寫）、`CLAUDE.md` 已存在且缺 `@AGENTS.md` 時補一行（不存在不建）、`.claude/settings.json` 的 `enabledPlugins` 加 `superpowers@claude-plugins-official`（已設 false 尊重；壞檔不動）；`--check` 只報 `MISSING:`／`DIFF:`。

  pi 的 packages 是本機絕對路徑，所以 `--shared` 不寫；該檔已進版控時也不寫，只印 WARN。第一次在 pi 開該專案要信任專案。

  從 lifecycle 3.x 升上來：lifecycle 拆出 tickets（ticket 流程），專案 `.plugharbor/lifecycle.yml` 有 `ticket:` 區塊時，install-project 對 lifecycle 自動補裝 tickets（`--check` 也會報）；失效的舊 skill link 會移除並重建。用 discovery／delivery 的專案要自己跑 `setup/install-project.sh <專案根> lifecycle discovery delivery`，`--check` 不會報它們。

  lifecycle 與 superpowers 並存：工程流程交 superpowers，lifecycle 管做之前與做之後（3.0.0 起不再停用 superpowers）。
  舊版曾在 `<專案>/.claude/settings.local.json` 寫入 `superpowers@…: false` 的專案，重跑不會自動改回；要恢復就手動刪掉那幾個鍵。
- 專案層移除：在專案根 `claude plugin uninstall <p>@plugharbor --scope local`（或 `project`），pi 從 `.pi/settings.json` 刪掉對應項，Codex／agy 刪掉 `.agents/skills/` 下對應的 link 與 `.agents/plugharbor/<p>`。
- **改名對照**：plugin 改名時在 `lib.sh` 的 `PH_RENAMES_DEFAULT` 加 `舊名:新名`（空白分隔）。目前開放：`backend-dotnet→backend`、`frontend-vue→frontend`、`database-sqlserver→database`、`desktop-avalonia→desktop`、`kid-ui→ui-ux`、
  `sa-flow→lifecycle`、`delivery-flow→lifecycle`、`dev-flow→workspace`、`toolkit→agent-ops`、`browser-docs→browser`。
  install.sh 把 user 層的舊名從四個 CLI 卸掉、新名照常安裝（已是最新就不重裝）。claude、codex、agy 要新名裝好才卸舊名，沒裝成功就印 `KEEP:` 保留，排除原因後重跑；`uninstall.sh` 也會卸舊名。install-project.sh 對本專案裝著的舊名先卸再裝新名，命令列給舊名會自動換新名。
  多個舊名對同一新名時各卸一次、新名只裝一次（例如專案同時裝著 sa-flow 與 delivery-flow，只裝一次 lifecycle）。
  dev-flow 原本在 user 層，通用部分已併進 user 層的 workspace，由 install.sh 處理；sa-flow、delivery-flow 是專案層，要在各專案跑 install-project.sh。
  `--check` 以 `RENAME: <cli> <舊> → <新>` 列出待處理的舊名。

## 從舊名升級（邊界重整階段三）

`toolkit` 改名 `agent-ops`、`browser-docs` 改名 `browser`。pull 後跑一次 `setup/install.sh`：四個 CLI 卸掉舊名、裝上新名（`--check` 先看 `RENAME:` 清單）。
marketplace 開著 autoUpdate、或 pi 直接讀 clone 的機器，pull 後馬上跑，中間別開新 session。

install.sh 不替你搬 plugin 名寫在設定檔鍵裡的偏好，自己加過的要手動改：

| 設定 | 位置 | 怎麼改 |
|---|---|---|
| `skillOverrides` | `~/.claude/settings.json`、各專案 `.claude/settings*.json` | 鍵裡冒號前的 plugin 名換成新名（skill 名不變），舊鍵可刪。handoff 的 `off` 由 install.sh 移除（見下方 skillOverrides 段） |
| `enabledPlugins` | 同上 | `toolkit@plugharbor` 改成 `agent-ops@plugharbor`、`browser-docs@plugharbor` 改成 `browser@plugharbor`。原本停用（`false`）的要在新鍵再寫一次，否則新名是啟用的 |
| 權限規則、自己的 hook 或腳本 | 提到舊 plugin 名的地方（skill／agent 全名、MCP 工具白名單、`plugins/<舊名>/` 路徑） | 換成新名 |

另外：Codex 要重新跑 `/hooks` 信任；開著的舊 session 要 `/reload-plugins`（pi 用 `/reload`）或重開。
專案的 `.plugharbor/toolkit.yml`（governance 的 retrospective 設定）檔名不變，不用改。

同一版另有 skill 搬家，`skillOverrides` 的鍵要照新位置改：

- `unattended`（含自動駕駛 hook）、`project-setup` 從 workspace 搬到 agent-ops；只裝 workspace 的機器不再有無人值守。
- `context-hygiene` 從 workspace 搬到 governance。
- `agent-orchestration` 移除；`dual-tool-mirror` 併入 `project-setup`。專案 `.claude/scripts/` 有舊鏡像腳本 `sync-codex-mirror.mjs` 的，照 agent-ops 的 `skills/project-setup/references/dual-tool.md`「持續同步」換掉。

## 只裝通用層

只要通用能力、不要對話風格與派工偏好時，只裝這幾個。直接 `claude plugin install <p>@plugharbor` 最乾淨；用 `PLUGHARBOR_PLUGINS` 跑 install.sh 也行，但 install.sh 仍會合併 settings 範本（statusLine、autoCompactWindow、`herdr-parent-tag` hook、skillOverrides 等），不想要就別用：

- guardrails：git 紅線 guard、失敗迴圈提醒、通知
- workspace：commit、worktree、品質檢查等工作流
- governance：設定健檢、context 瘦身、記憶整理、回饋佇列
- transcribe：本機錄音與語音轉逐字稿
- browser：瀏覽器實機操作與截圖標註
- doc-convert：PDF 轉 Word／Excel
- graphify：資料夾轉知識圖譜（上游授權已確認為 Apache-2.0，需保留 NOTICE）

不裝 session-style（對話風格）與 agent-ops（派工、多 session 協作）。

## Claude Code 的 marketplace 來源

Claude Code 的 `plugharbor` marketplace 指向 GitHub（`PLUGHARBOR_REPO`，預設 `https://github.com/KerryHuang/plugharbor.git`），是快取副本：push 並 bump 版號後，`install.sh` 或 `claude plugin marketplace update plugharbor` 才拿得到新版。
舊的本機目錄來源（就地載入、版號不起作用）會被 install.sh 移除後改成 GitHub 來源。改 plugin 時，push 前用 `claude --plugin-dir plugins/<name>` 測。Codex 仍從 clone 快照安裝，pi、agy 讀 clone。

| 目錄 | 內容 | 裝到 |
|---|---|---|
| `home/` | `CLAUDE.md`、`shared/`、`rules/`（工作原則與語言規則範本，`--with-home` 才裝） | `~/.claude/` |
| `config/claude-settings.template.json` | settings 範本，深度合併進 `~/.claude/settings.json` | `~/.claude/settings.json` |
| `config/statusline.sh` | 狀態列 | `~/.claude/statusline.sh` |
| `config/subagent-statusline.sh` | agent 面板每列（類型、模型／effort、進度、token） | `~/.claude/subagent-statusline.sh` |
| `herdr/` | herdr 設定、側欄 plugin、pi 擴充 | herdr／pi 各自的設定目錄 |
| `tests/` | `statusline.sh`（含 subagent 列），CI 會跑 | |

## install.sh 的升級與舊 hook

- **toolkit 0.51.0 起必須重跑一次 install.sh**：git 紅線、通知、語言／提問 guard、feedback 收集等 hook 搬到 guardrails、session-style、governance，只升 toolkit 這些 hook 會消失。升級後立刻跑 `setup/install.sh`（或手動 `claude plugin install guardrails@plugharbor`，再裝 session-style、governance、transcribe）；marketplace 開著 autoUpdate 或 pi 直接讀 clone 的機器，pull 後馬上跑，中間別開新 session。
- 版號不同才重裝；claude 重裝前先 `plugin marketplace update plugharbor`，失敗只印 WARN。codex 的 marketplace 是本機 clone 目錄，`plugin add` 直接讀，不需要（也無法）`marketplace upgrade`。
- pi 的路徑交給 python 前，Git Bash 上（有 `cygpath`）先轉成 `C:/...`，Windows 原生 python 才認得。
  這段只用 stub 測過，真 CLI 的升級行為在切換（cutover）步驟實機驗證。
- 舊 claude-home 的 hook 逐擁有者判定，只在擁有者 plugin 在 claude 這次裝好（或已是最新）後才備份移除，沒裝好的只印 `STALE:` 並保留：`guard.py`、`notification.sh` → guardrails；`agent-model-guard.py` → agent-ops；`ask-question-guard.py`、`auto-session-title.py`、`context-size-reminder.py` → session-style；`feedback-capture.py`、`feedback-reminder.py` → governance。例如 guardrails 裝好、session-style 失敗，`guard.py` 移除、`ask-question-guard.py` 保留。
- agy（只在 Windows，以有 `cygpath` 判斷）：`agy plugin install` 會丟掉 hooks.json 的 `commandWindows`，只留 `sh "./hooks/…"`，而 agy 用 cmd 跑 hook、PATH 常沒有 sh，每個工具呼叫都會失敗。install.sh 每次跑完都用 `setup/lib/agy_hooks.py` 把這類指令改成 Git `sh.exe`／`bash.exe` 與 plugin 根的絕對路徑（冪等，`--check` 報 `DIFF: agy hooks …`）。macOS／Linux 不動。

## settings 範本的 hooks

大部分 hook（guard、通知、feedback 等）已由各 plugin 的 `hooks/hooks.json`（guardrails、session-style、governance、agent-ops、workspace）註冊，範本裡不再放。
範本只保留 herdr 的 `herdr-parent-tag`（PreToolUse／PostToolUse，matcher `Bash`），
因為它依賴 herdr 環境，不屬於任何 plugin。hook 檔在 `herdr/hooks/herdr-parent-tag.py`，
安裝時要複製到 `~/.claude/hooks/herdr-parent-tag.py`（範本的 command 指向這個路徑）。

## skillOverrides（未驗證）

範本把 ai-radar 關掉（只該手動叫用）。handoff 不關：agent 要自己叫用它來換新 session；舊範本寫進去的 `handoff`、`agent-ops:handoff`、`toolkit:handoff` 為 `off` 時，install.sh 會移除（2026-12-21 起，改成其他值的不動）。key 的寫法 2026-10-30 實測**沒有任何一種能讓 plugin 的 skill 消失**：

- 用 `claude -p --plugin-dir <agent-ops> --plugin-dir <research> --settings '{"skillOverrides":…}' --output-format stream-json --verbose`，
  看 init 事件的 `slash_commands`。
- 對照組：`{"simplify":"off","loop":"off"}` 能讓這兩個內建 skill 消失，所以機制本身有效。
- `handoff`／`ai-radar`、`agent-ops:handoff`／`research:ai-radar`、`agent-ops/handoff`、`*:handoff` 都試過，
  `agent-ops:handoff`、`research:ai-radar` 仍在清單。已有 `handoff: off` 的 user settings 下，`agent-ops:handoff` 同樣沒被擋，
  可見裸名稱 key 只管 user 層 skill。
- 限制：測試用 `--plugin-dir`（source 為 `agent-ops@inline`），不是 marketplace 安裝的 plugin，且不能裝進使用者設定，
  所以無法排除「inline plugin 不吃 skillOverrides」。

因此範本同時寫 `ai-radar`／`research:ai-radar` 兩個 key，等 marketplace 安裝後再複測、留下有效的那組。
附帶效果：裸名稱 key 會關掉 user 層舊的 `~/.claude/skills/handoff`、`ai-radar`。

## herdr

- `herdr/pi/herdr-tree.ts` 重排子智慧體所在 tab：跑 agent-ops 的 `herdr_layout.py`（路徑由同目錄 `layout-path.ts` 從 repo 往上找；
  `HERDR_TREE_LAYOUT=<python 腳本路徑>` 可覆寫，呼叫方式 `python3 <腳本> --main <pane_id>`）。找不到腳本只印警告、不重排，沒有內建版型。
  重排由子智慧體在自己的新 pane 裡執行，pi-herdr-agents 不把父 pi 的環境變數帶過去：覆寫要放在 herdr 新 pane 的 shell 環境（如 shell rc 的 `export`），
  `HERDR_TREE_LAYOUT=… pi` 無效；警告寫到子智慧體的 stderr，會被 pi 的 TUI 蓋掉。
- 側欄 plugin id 為 `plugharbor.sidebar`；`herdr-parent-tag.py` 依這個 id 呼叫 refresh 動作。
