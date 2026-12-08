# 多工具設定鏡像（Claude Code ↔ Codex 等）

**原則：事實來源只有 `.claude/`，其他工具讀到的檔案全是產出物。** 動手之前先確認自己在改的是來源還是副本。手抄副本一定會漂移，所以副本只由腳本產生。

## 誰是來源、誰是副本

| 來源（改這裡） | 副本（別手改） | 產生者 |
|---|---|---|
| `.claude/skills/` | `.agents/skills/`（相對 symlink，建不了就複製） | `mirror.py` |
| `.claude/agents/*.md` | `.codex/agents/*.toml`（`tools`／`model` 不帶） | `mirror.py --sync` |
| `.claude/rules/` | `.agents/rules/`（補 `trigger: always_on`） | `mirror.py --sync` |
| `.claude/rules/`＋`~/.claude/CLAUDE.md`＋`~/.claude/rules/` | 不落檔，Codex SessionStart 時注入 context | `codex-rules.mjs` |

Codex 只讀 `.agents/skills` 與 `AGENTS.md`，不會自動載入 `.claude/rules` 與 user 層 `~/.claude/CLAUDE.md`（用 `codex debug prompt-input` 實測）。副本解決 skill 看不到，注入解決 rule 看不到。

`codex-rules.mjs`：無 `paths:` 的 rule 整份內嵌；有 `paths:` 的只列一行「動到哪些路徑前必讀」。user 層規則已由別的機制（如另行生成的 `~/.codex/AGENTS.md`）載入時加 `--no-user`。

## 覆寫規則

`mirror.py` 不覆寫不是自己寫的內容：

- 副本不存在才建立；已存在且內容相同就認領。
- `--sync` 另會更新、清除「自己建立且之後沒被改過」的副本；自己寫過哪些 toml／rule 記在 `.agents/.mirror-manifest.json`。
- 其他情況一律不動，列在 `skipped`。確認內容已在 `.claude/` 後刪掉副本，下次就會重建。
- 副本位置解開 symlink 後就是 `.claude/` 裡（例如 `.agents/skills -> ../.claude/skills`）時什麼都不寫，只列 `skipped`；那裡的檔就是來源，不要刪。
- 比對內容時略過 `__pycache__`、`*.pyc`、`.DS_Store`。
- 來源目錄空了（不存在或 checkout 中途）時，不清 skills 與 rules 副本；agent 的 toml 照清。

## 一次性鏡像

```bash
"$(command -v python || command -v python3)" "${CLAUDE_PLUGIN_ROOT}/skills/project-setup/scripts/mirror.py" <root> --sync
```

## 持續同步（使用者要求才裝）

1. 把兩支腳本複製進專案並版控（Codex 的 hook 拿不到 plugin 安裝路徑）：
   ```bash
   mkdir -p .claude/scripts
   cp "${CLAUDE_PLUGIN_ROOT}/skills/project-setup/scripts/mirror.py" "${CLAUDE_PLUGIN_ROOT}/skills/project-setup/scripts/codex-rules.mjs" .claude/scripts/
   ```
2. 兩邊的 SessionStart hook 掛鏡像，Codex 另掛注入（Windows 把 `python3` 換成 `python`）：
   - Claude Code（`.claude/settings.json`）：`python3 .claude/scripts/mirror.py "$CLAUDE_PROJECT_DIR" --hook`
   - Codex（`.codex/hooks.json`）：`python3 .claude/scripts/mirror.py --hook`、`node .claude/scripts/codex-rules.mjs`
3. 副本（`.agents/`、`.codex/agents/`，含 manifest）要 commit，沒跑過 hook 的 clone 才拿得到。symlink 進版控後，Windows 沒開 `core.symlinks` 的 checkout 會變成純文字檔；團隊有 Windows 時改在各機自己跑鏡像，不 commit `.agents/skills`。
4. 驗收：
   - 開新 session 後 `git status` 看到副本，內容與來源一致。
   - `codex debug prompt-input` 的 skill roots 含 `<專案>/.agents/skills`，context 裡有 rule 內文。
   - 改 hook 後 Codex 會要求重新信任（`trusted_hash` 失效），是預期行為。

兩支腳本都 fail-open：失敗只寫 stderr、exit 0，不擋 session，所以第 4 步要真的做。

**從舊的 `sync-codex-mirror.mjs` 換過來**：兩邊的 hook 都改掛上面的指令，並刪掉 `.claude/scripts/sync-codex-mirror.mjs`；舊腳本會直接覆寫與刪除副本，不能和 `mirror.py` 並用。舊副本與來源一致的會自動認領，不一致的列 `skipped`。

## 專案指示：內容只寫在 AGENTS.md

專案指示只寫一份 `AGENTS.md`，工具不同的地方並列寫（「Claude Code 用 X；Codex 用 Y」）。`CLAUDE.md` 只放一行 `@AGENTS.md`，不放副本。

Claude Code 自動載入 `AGENTS.md` 有前提：從專案根往上整條路徑都沒有 `CLAUDE.md` 或 `CLAUDE.local.md`。出現任何一個就不載入且不提示（2.1.322 實測）。所以不要直接刪 `CLAUDE.md`，留一行 import。

既有專案有兩份平行檔時照順序切換：

1. 先查讀取端：grep plugin、腳本、hook 有沒有寫死讀專案 `CLAUDE.md` 內文（腳本不展開 `@AGENTS.md`）；有就先讓它也讀 `AGENTS.md`，或那些鍵先留在 `CLAUDE.md`。
2. 兩份的差異併進 `AGENTS.md`，`CLAUDE.md` 改成一行 `@AGENTS.md`。
3. 寫著「兩份人工同步」的 rule、README 一起改寫。
4. 驗收在真實專案跑（有 `CLAUDE.local.md` 就保留）：`claude -p` 搭 `--disallowedTools Read Bash Grep Glob`，問一句只寫在 `AGENTS.md` 的內容，答得出來才算過。

不要用腳本機械替換工具名來產生另一份：會波及路徑與指令。

## 兩邊各自維護、容易漏的

| 項目 | Claude Code | Codex |
|---|---|---|
| plugin | `enabledPlugins` 指向 marketplace，可 autoUpdate | `codex plugin add` 複製快照；bump 後要重跑 |
| MCP | `~/.claude.json`、專案 `.mcp.json` | `~/.codex/config.toml`、專案 `.codex/config.toml` |
| 寫入類工具的人工確認 | permissions／hook | 各 MCP tool 的 `approval_mode = "prompt"`（設在各機 user 層） |

- 新增 MCP server 兩邊都要加。
- 移除或改名 Claude 端 marketplace 前，先在 Codex 端移除引用它的 plugin 與 marketplace；Codex 的 marketplace root 指著 Claude 的目錄時，刪掉後 Codex 會整個列不出 plugin。
- `<plugin>@<marketplace>` 用該 repo `marketplace.json` 宣告的 `name`；啟用不等於安裝，改完實測 skill 清單。

## 規則該放哪一層

鏡像只解決「讀同一份」，不解決「該寫在哪」。分層判準在 `governance:context-hygiene` 的 config-layering（有裝 governance 才讀；沒裝就照一句話：只在這個專案成立的寫專案層，跨專案都成立的寫 user 層）。
