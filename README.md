# plugharbor

公開的 Claude Code plugin marketplace，也是 Claude Code、Codex、pi、agy 共用的 AI 工作模式唯一來源：plugin 加上 user 層設定（`setup/`）。
只要 Claude Code 的 plugin 就走 marketplace；要 user 層設定或用其他 CLI，跑 `setup/install.sh`（各 CLI 差異見 [docs/agent-parity.md](./docs/agent-parity.md)）。

plugin 依安裝範圍分兩層：user 層（guardrails、agent-ops、session-style、governance、transcribe、research、graphify、browser、doc-convert、workspace）每個專案都有；其餘是專案層，用 `setup/install-project.sh` 依專案安裝。

## 安裝

新機器一行安裝（clone 到 `~/plugharbor`，再執行 `setup/install.sh`，自動偵測有裝的 CLI）：

```bash
curl -fsSL https://raw.githubusercontent.com/KerryHuang/plugharbor/main/setup/bootstrap.sh | bash
```

只想用 Claude Code 的 plugin、不要 user 層設定：

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install workspace@plugharbor                # user 層
cd <專案> && claude plugin install lifecycle@plugharbor --scope local   # 專案層，只在這個專案啟用
```

任一個 plugin 都能單獨安裝：`claude plugin install <名稱>@plugharbor`，名稱見下表；Codex、agy、pi 的對應指令見 [docs/agent-parity.md](./docs/agent-parity.md) 的安裝表。

安裝後 skills 會自動被發現，用 `/` 或自然語言觸發即可；agents 由主流程按需求派工。
`install.sh` 的行為與 user 層設定見 [setup/README.md](./setup/README.md)，各 CLI 的差異見 [docs/agent-parity.md](./docs/agent-parity.md)。

### 新機器清單

`bootstrap.sh` 只管 plugharbor 本身；認證或機器特定的項目刻意不管，照順序手動做：

1. **前置**：Git（Windows 用 Git for Windows，下列指令在 Git Bash 執行）；Python 3（各 plugin 的 hook（含 guardrails 的 git 紅線 guard）、pi packages 註冊與 `settings.json` 合併都需要；沒有的話 install.sh 會 WARN，但 hook 會靜默放行、guard 形同沒有，務必先裝）；Node（可選，Codex／pi／agy 的 user 層副本需要）；各 CLI 本身（Claude Code、Codex、pi、agy）自行安裝並登入。
2. **一行安裝**：上面的 `curl … | bash`，裝 user 層 10 個 plugin（上列）。可用環境變數 `PLUGHARBOR_SRC` 改 clone 位置、`PLUGHARBOR_PLUGINS="guardrails agent-ops research"` 改 user 層要裝哪些；`install.sh --check` 只比對不改。
   `setup/home`（user 層規則範本）預設不裝；要一起裝就在指令最後加 `-s -- --with-home`（見 [setup/README.md](./setup/README.md)）。
   **專案層**：在常用專案各跑一次 `bash ~/plugharbor/setup/install-project.sh <專案根> lifecycle backend …`（預設只自己用，`--shared` 寫進專案設定與團隊共用）。
3. **其他 marketplace**（Claude Code 登入後）：`claude plugin install superpowers@claude-plugins-official`；其餘依需要。
4. **通用 MCP**（金鑰與登入各自處理，不入版控）：例如 `claude mcp add --scope user chrome-devtools -- npx -y chrome-devtools-mcp@latest`。
5. **終端工具**（macOS，選用）：`brew install herdr`（有裝 herdr，install.sh 會連結側欄 plugin）。
6. **herdr 設定**：`setup/herdr/config.toml` 不會自動覆蓋，對照後手動改 `~/.config/herdr/config.toml`（`new_cwd` 等各機器不同）。有用 pi 的話，把 `setup/herdr/pi/herdr-tree.ts` 加進 `~/.pi/agent/settings.json` 的 `extensions`。
7. **pi 的 user 層規則**（有用 pi 才需要）：adapter 只產生 `APPEND_SYSTEM.md`，`~/.claude/rules` 要靠外部的 pi-code 套件（其 `claude-rules.ts`）載入。依該套件文件，把 pi-code 加進 `~/.pi/agent/settings.json` 的 `packages`，否則 pi 讀不到 rules。整包裝 pi-code 後重跑 install.sh，`APPEND_SYSTEM.md` 會移除（pi-code 已載入同一份 CLAUDE.md）。
8. **Codex**：第一次跑完 install 後，在 Codex 執行 `/hooks` 信任新註冊的 hook，否則不會執行。
9. **開發機**（要改 plugin 才需要）：`git config core.hooksPath scripts/hooks`（pre-commit 驗證；post-merge 在 pull 後跑 `setup/install.sh --check`，落後只提醒）；外洩黑名單從自己的備份放到 `~/.config/plugharbor/leak-denylist`（換機器、重新 clone 都不用再放；repo 根目錄的 `.leak-denylist` 仍可用），否則 pre-commit 的外洩掃描少一層。

之後升級：`bash ~/plugharbor/setup/bootstrap.sh`（pull 後重跑 install；版號變了才重裝）。

## 外掛一覽

查看[外掛與 skill 使用指南](./docs/plugin-guide.md)，依任務選擇工具，查閱適用情境與使用範例。

| 外掛 | 版本 | 內容 |
|------|------|------|
| [lifecycle](./plugins/lifecycle/README.md) | 6.3.4 | 開發主線——規格、規格檢查、實作入口、QA 實機驗收、發版；工程核心交 superpowers，票務、需求會議、交付文件各自獨立成 plugin |
| [tickets](./plugins/tickets/README.md) | 1.13.6 | 票務——建票、改階段、回覆、日報週報、分流、清單對帳；工具可換 Linear／GitHub／Jira |
| [discovery](./plugins/discovery/README.md) | 2.4.3 | 需求與會議——會議記錄、訪談準備、既有系統勘察、HTML 原型 |
| [delivery](./plugins/delivery/README.md) | 1.10.3 | 交付文件——操作手冊（Word／PDF／簡報）與示範影片 |
| [workspace](./plugins/workspace/README.md) | 3.0.3 | git 與工作區工具＋輕量開發核心——commit、worktree、分支清理、暫存檔、品質檢查、跨平台 |
| [backend](./plugins/backend/README.md) | 1.3.0 | 後端——分層架構、CQRS、資料存取、領域模型、API 端點、背景作業、單元測試；附 .NET 附錄 |
| [frontend](./plugins/frontend/README.md) | 1.1.1 | 前端——架構分層、元件邏輯抽取、i18n、執行期除錯；附 Vue 附錄 |
| [database](./plugins/database/README.md) | 1.3.0 | 資料庫——schema 慣例、migration、ORM 同步、資料表說明；附 SQL Server／PostgreSQL／MySQL／SQLite 方言與 EF Core 附錄 |
| [ui-ux](./plugins/ui-ux/README.md) | 2.1.0 | UI/UX 畫面規範——風格與版面細節規則、互動慣例、設計新畫面、唯讀審查；受眾（如兒童）規範以附錄載入 |
| [desktop](./plugins/desktop/README.md) | 1.3.0 | 桌面應用——MVVM、建置與發佈；附 Avalonia 附錄 |
| [guardrails](./plugins/guardrails/README.md) | 0.1.3 | 通用護欄——git 紅線 guard、失敗迴圈提醒、桌面通知 |
| [governance](./plugins/governance/README.md) | 0.4.1 | agent 設定治理——設定健檢、context 瘦身、長對話衛生、記憶整理、回饋佇列、流程回顧與 5 個設定 reviewer |
| [session-style](./plugins/session-style/README.md) | 0.4.0 | 對話風格 hooks——回覆語言、AskUserQuestion 格式、文字問句、context 提醒、自動標題、compact 後指路 handoff |
| [agent-ops](./plugins/agent-ops/README.md) | 0.69.4 | agent 派工與多 session 協作——派工路由、CLI 互測、工作卡、塔台、交接、無人值守、專案設定補裝，與派工類 hook 及 herdr guard |
| [transcribe](./plugins/transcribe/README.md) | 0.3.1 | 本機錄音與語音轉逐字稿（whisper 本機跑、不上雲端）；線上會議可開語音顧問 |
| [research](./plugins/research/README.md) | 0.8.1 | 探索與研究——ai-radar AI 情報雷達（週版＋工作日消化採納待辦的每日版）、plugin-harvest 吸收外部 plugin 做法 |
| [blog](./plugins/blog/README.md) | 0.2.2 | 部落格寫作流程——收素材、寫白話初稿、上線前檢查 |
| [browser](./plugins/browser/README.md) | 0.9.3 | 瀏覽器實機操作——Chrome 實機驅動與畫面勘察、截圖標註與脫敏 |
| [doc-convert](./plugins/doc-convert/README.md) | 0.3.0 | PDF 轉 Word／Excel 且版面內容須一致——回轉驗證迴圈、佔位符範本模式、擬真度審查 |
| [graphify](./plugins/graphify/README.md) | 0.3.0 | 把任何資料夾建成知識圖譜——社群偵測、互動 HTML、GraphRAG JSON；改寫自 Graphify-Labs/graphify（Apache-2.0） |

### skills 與 agents

| 外掛 | skills | agents |
|------|--------|--------|
| lifecycle | `implement` `qa-verify` `release` `spec` `spec-check` | `domain-advisor` `qa-fixture` `qa-planner` `qa-runner-ui` `scout` `spec-sampler` |
| tickets | `qa-sweep` `ticket-create` `ticket-ops` `ticket-reply` `ticket-report` `triage` `feedback-triage` | `report-writer` `silent-failure-hunter` `tickets-scout` |
| discovery | `interview-prep` `meeting-minutes` `prototype-html` `survey-existing-system` | `discovery-report-writer` `discovery-scout` |
| delivery | `demo-video` `operation-manual` | `manual-explorer` `manual-reviewer` `manual-writer` |
| workspace | `commit` `quality-check` `convention-first` `worktree` `triage-branch-cleanup` `submodule-relay` `tmp-scratch` `cross-platform` `cleanup-audit` | — |
| backend | `layered-architecture` `cqrs` `data-access` `domain-model` `api-endpoint` `background-job` `unit-testing` | `architect` `developer` `reviewer` `tester` |
| frontend | `frontend-architecture` `component-logic` `i18n` `runtime-debug` | — |
| database | `schema-conventions` `migration` `orm-sync` `schema-docs` | — |
| ui-ux | `designing-ui` `auditing-ui` | — |
| desktop | `mvvm` `build-publish` | — |
| guardrails | — | — |
| session-style | — | — |
| governance | `config-doctor` `context-diet` `feedback-review` `retrospective` `context-hygiene` `tidy-memory` | `claudemd-reviewer` `hook-reviewer` `rule-reviewer` `skill-reviewer` `subagent-reviewer` |
| agent-ops | `agent-dispatch` `agent-mesh-check` `handoff` `team` `tower` `unattended` `project-setup` `usage-report` | — |
| transcribe | `transcribe` | — |
| research | `ai-radar` `plugin-harvest` | — |
| blog | `blog-capture` `publish-check` `write-post` | — |
| browser | `annotate-screenshot` `live-drive` | `browser-surveyor` |
| doc-convert | `pdf-converter` | `doc-fidelity-reviewer` |
| graphify | `graphify` | — |

## 典型動線

需求進來 → `lifecycle` 的 `spec`（或 superpowers 的 brainstorming）→ `spec-check` → `tickets:ticket-create`（經 `tickets:ticket-ops` 換成專案的票務工具）；
需求還模糊時先用 `discovery` 的 `meeting-minutes`、`interview-prep`、`survey-existing-system` 釐清。
進實作由 `lifecycle` 的 `implement` 起頭（規劃與執行交給 superpowers，建議安裝），技術層面再取用 `backend`、`frontend`、
`database`、`desktop` 等職責外掛（自動載入專案技術棧的附錄），最後以 `workspace` 的 `commit` 與 `lifecycle` 的 `release` 收尾，完工後以 `lifecycle` 的 `qa-verify` 實機驗收，
需要交付客戶的操作手冊與示範影片走 `delivery`。一個功能一份規格、一張票。

## 目錄結構

```
.claude-plugin/marketplace.json   # marketplace 清單（外掛名稱、路徑、版本）
plugins/<plugin>/
  .claude-plugin/plugin.json      # 外掛 metadata
  skills/<skill>/SKILL.md         # skills，自動發現
  agents/<agent>.md               # agents，自動發現
  references/ · templates/        # 共用素材，由 skill 以 ${CLAUDE_PLUGIN_ROOT}/ 引用
  CHANGELOG.md                    # 版本紀錄，最新條目須與 plugin.json 版本一致
scripts/ci/validate.py            # 內容驗證（CI 與 pre-commit 共用）
```

開發慣例見 `.claude/rules/`：外掛結構、skill 撰寫規範（SKILL.md 300 行上限、實作邏輯放 `references/`）、
版本號與 CHANGELOG 規則（改 skill／agent／reference 時同一個 commit 內補 CHANGELOG 並 bump 版號）。

### 驗證

`scripts/ci/validate.py` 會檢查版號一致（plugin.json／marketplace.json／README／CHANGELOG）、frontmatter、
交互引用、README 的 skills 與 agents 表，以及外洩樣式（個人路徑、非範例 email、內網 IP）。
GitHub Actions 在 main 的 push 與 PR 執行腳本測試，並用本機假站驗證回放次數與登入代號。

跨 plugin 的模型測試由本機手動執行 `python3 scripts/ci/check-plugin-behavior.py`。需要已登入的 Claude Code，會使用模型額度。可加案例名單獨重跑，例如 `duplicate`。測試同時載入工作目錄的五個 plugin，只開放 Skill 與模擬 MCP，核對工具順序和判斷，不會開票、錄音或操作正式站。

本機啟用 pre-commit（每個 clone 一次）：

```bash
git config core.hooksPath scripts/hooks
```

pre-commit 另會讀本機外洩黑名單（只存在本機、不進版控），一行一個不得出現的字串，
`regex:` 開頭為正規式；命中即擋下 commit。依序取第一個存在的：環境變數 `LEAK_DENYLIST` 指的檔、
`~/.config/plugharbor/leak-denylist`（建議）、repo 根目錄 `.leak-denylist`（已 gitignore）、主 checkout 根目錄（linked worktree 時）。

## 授權

MIT License — Copyright (c) 2026 Kerry Huang
