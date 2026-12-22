# 安裝與移除

## 選一包

在含完整 Git 索引的來源執行。建置需要 Bash、Git、Python 3.9 以上及 PyYAML。缺件即停止，不安裝系統工具。Windows 使用 Git Bash。執行單包的 `ph.py` 只需 Python 標準函式庫，個別任務仍可能需要其他工具、登入與寫入權限。

```bash
bash setup/install.sh tickets
pack="$HOME/.plugharbor-packs/tickets"
python3 -B "$pack/ph.py" list
python3 -B "$pack/ph.py" show ticket-ops
python3 -B "$pack/ph.py" verify
bash setup/install.sh --check tickets
bash setup/uninstall.sh tickets
```

- 可同時指定多個名稱，各包獨立更新。沒有名稱時只接受明確設定的 `PLUGHARBOR_PLUGINS`，否則停止。`bootstrap.sh tickets` 以暫存 clone 取來源，用完即清。遠端尚未支援獨立安裝時停止。
- 預設放在 `~/.plugharbor-packs`。`--root` 或 `PLUGHARBOR_ROOT` 可改為工作樹外的套件專用位置。不要放入宿主自動掃描的目錄。成品有安裝路徑，換位置請重新建置。
- `--host portable` 為預設。`claude`、`codex`、`agy` 輸出各自的格式，都不登錄、不新增偏好、rules、hooks、MCP 設定或背景服務。同名同位置一次保留一種格式。
- 以 `bash setup/install-project.sh "$PWD" tickets` 限定專案，依畫面輸出的實際路徑叫用。`list` 和 `show` 限專案內執行。此限制不取代檔案系統權限。移除用 `bash setup/uninstall.sh --project "$PWD" tickets`。兩個命令都可指定相同的 `--root`。
- `--check` 請沿用原安裝參數。一致退出 0，缺少或成品不同退出 3，其他非零表示無法驗證。重新執行安裝可更新，若前次在交換目錄時中斷，先核對備份再恢復。
- 移除前比對位置、路徑、權限與內容。無紀錄、手改、額外檔案、symlink 都會保留並回報。將使用者產物留在包外，執行 Python 腳本用 `-B` 避免寫入快取。來源已不在時，可直接 `python3 -B "$pack/ph.py" remove`。另行啟用的宿主整合須先撤銷，避免失效命令。

## Git 防護另行選用

```bash
bash setup/install.sh guardrails
guard="$HOME/.plugharbor-packs/guardrails/git_guard.py"
python3 -B "$guard" --host claude --project "$PWD" --preview
```

預覽輸出一條 PreToolUse 設定，不自動套用。`--project` 收絕對目錄，涵蓋其子目錄，到下一個 Git repo 為止。`--session` 收宿主發出的當次 ID。兩者並用時任一符合即判斷一次。撤銷其一時用剩下的範圍重產同一條，全部撤銷時只移除自己加的項目。

- [Claude Code](https://code.claude.com/docs/en/hooks) 可在單次啟動傳入 `claude --settings "$(python3 -B "$guard" --host claude --project "$PWD" --preview)"`。結束即撤銷。既有政策照常適用。
- [Codex](https://developers.openai.com/codex/hooks) 的專案整合使用受信任的 `.codex/hooks.json` 並須在 `/hooks` 逐項審閱。[agy](https://antigravity.google/docs/hooks/) 的專案整合使用 `.agents/hooks.json`。這兩個位置會寫入專案，僅供另行選用，照宿主規範合併單一設定，不覆蓋其他人的內容。
- 僅處理有送達的 Bash 或 `run_command` 事件。涵蓋受測的整批 staging、強推、刪遠端分支、hard reset 及強制 clean。需要人工核准時先拒絕。不解析任意 shell 程式、別名、人工終端、MCP 或檔案工具。工作目錄取自事件，不能依此判定所有 `git -C` 或複合指令的真正目標。缺信任、未載入、執行器失效或未觀察到拒絕時均視為未受保護。不要因此撤除舊防護。

## 專案流程和外掛啟用

專案可以在 `.plugharbor/lifecycle.yml` 保存票務、規格路徑和 QA 設定。`AGENTS.md` 只放專案自己的規範。兩者都不會自動安裝或啟用外掛。本 repo 的 lifecycle 也由使用者按需選用。

已登錄 Plugharbor marketplace 時，在需要的專案根目錄執行 `claude plugin install lifecycle@plugharbor --scope local`，只為自己的這份專案啟用。若要把已選用的共用安裝改為本機，先安裝並確認 local 版本，再由維護者移除共用宣告。請保留原有的個人覆寫與其他外掛設定。詳見 [Claude Code 安裝範圍](https://code.claude.com/docs/en/plugins/install#choose-an-install-scope)。

## 既有整合

`--legacy` 只用於管理先前的宿主整合，必須放在第一個參數。先看 `bash setup/install.sh --legacy --check` 及 `bash setup/install.sh --legacy --check-projects`。這條路徑涉及 marketplace、CLI 登錄、狀態列、herdr、pi 和 adapter，`--with-home` 另含個人規則。舊版移除包含整體 marketplace 操作，無法保證沒有歷史殘留或其他安裝共用。獨立包的移除不碰這些資料。

- `bash setup/install-project.sh --legacy "<專案根>" lifecycle` 使用 Claude local 範圍，另為已安裝的 pi、Codex、agy 寫入本機設定、連結或副本及 Git 排除。已有 Claude 安裝而只要補其他 CLI 時加 `--no-claude`。
- 只有明確要共用 Claude 啟用設定時才加 `--shared`。這會使用 Claude project 範圍，略過其他 CLI。兩種範圍都不會修改 `AGENTS.md`、`CLAUDE.md` 或自動登錄 marketplace。需要下載時，請先自行選用來源。superpowers 另行安裝，既有偏好及手動加入的流程保留。
- `--check-projects` 依 Claude 的登錄範圍逐一核對路徑和版本。local 另核對對應的 pi 與 Codex／agy 安裝。缺少或落後回傳 3，無法讀取清單時回傳 1。既有安裝不用在共用檔案另外宣告 marketplace、流程段落或 superpowers。

Claude 的受管檔和部分設定按安裝紀錄還原。沒有紀錄或被手改的項目保留。Codex 和 agy 副本依 adapter 紀錄核對。既有權限、信任、手動偏好及無歸屬證據的 hook 不應由新安裝接管。詳見[舊版 CLI 對照](../docs/agent-parity.md)。Windows 的舊版 agy 整合會處理 Git Bash 的絕對路徑，獨立包的原生 hook 尚未在 Windows 實測。

舊版整合的 Claude Code subagent 列由 `config/subagent-row/` 提供，安裝到 `~/.claude/skills/subagent-row/`，顯示類型、模型、effort、進度與 token。僅遷移舊範本的 `subagentStatusLine`，手動設定保留。這個 mod 的 `modules` 為 Claude 專用，避免放進 Codex 也會讀取的 plugin hooks。獨立安裝不註冊此 mod。

## 從舊名升級（邊界重整階段三）

`toolkit` 改名 `agent-ops`、`browser-docs` 改名 `browser`。`setup/install.sh --legacy` 會讓四個 CLI 卸掉舊名、裝上新名（`--check` 先看 `RENAME:` 清單）。
切換前先比對清單，保留舊防護到新 session 驗證通過。

install.sh 不替你搬 plugin 名寫在設定檔鍵裡的偏好，自己加過的要手動改：

| 設定 | 位置 | 怎麼改 |
|---|---|---|
| `skillOverrides` | `~/.claude/settings.json`、各專案 `.claude/settings*.json` | 鍵裡冒號前的 plugin 名換成新名（skill 名不變），舊鍵可刪。保留既有 handoff 停用偏好 |
| `enabledPlugins` | 同上 | `toolkit@plugharbor` 改成 `agent-ops@plugharbor`、`browser-docs@plugharbor` 改成 `browser@plugharbor`。原本停用（`false`）的要在新鍵再寫一次，否則新名是啟用的 |
| 權限規則、自己的 hook 或腳本 | 提到舊 plugin 名的地方（skill／agent 全名、MCP 工具白名單、`plugins/<舊名>/` 路徑） | 換成新名 |

另外：Codex 要重新跑 `/hooks` 信任；開著的舊 session 要 `/reload-plugins`（pi 用 `/reload`）或重開。
專案的 `.plugharbor/toolkit.yml`（governance 的 retrospective 設定）檔名不變，不用改。

同一版另有 skill 搬家，`skillOverrides` 的鍵要照新位置改：

- `unattended`（含自動駕駛 hook）、`project-setup` 從 workspace 搬到 agent-ops；只裝 workspace 的機器不再有無人值守。
- `context-hygiene` 從 workspace 搬到 governance。
- `agent-orchestration` 移除；`dual-tool-mirror` 併入 `project-setup`。專案 `.claude/scripts/` 有舊鏡像腳本 `sync-codex-mirror.mjs` 的，照 agent-ops 的 `skills/project-setup/references/dual-tool.md`「持續同步」換掉。

## herdr

- `herdr/pi/herdr-tree.ts` 重排子智慧體所在 tab：跑 agent-ops 的 `herdr_layout.py`（路徑由同目錄 `layout-path.ts` 從 repo 往上找；
  `HERDR_TREE_LAYOUT=<python 腳本路徑>` 可覆寫，呼叫方式 `python3 <腳本> --main <pane_id>`）。找不到腳本只印警告、不重排，沒有內建版型。
  重排由子智慧體在自己的新 pane 裡執行，pi-herdr-agents 不把父 pi 的環境變數帶過去：覆寫要放在 herdr 新 pane 的 shell 環境（如 shell rc 的 `export`），
  `HERDR_TREE_LAYOUT=… pi` 無效；警告寫到子智慧體的 stderr，會被 pi 的 TUI 蓋掉。
- 側欄 plugin id 為 `plugharbor.sidebar`；`herdr-parent-tag.py` 依這個 id 呼叫 refresh 動作。
