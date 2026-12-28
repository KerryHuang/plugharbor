# plugharbor

按任務選一包給 Claude Code、Codex 或 agy 使用。專案自己的開發、測試與交付命令應能在沒有 Plugharbor 時運作。

## 獨立安裝

從這份 Git checkout 執行，使用有 PyYAML 的 Python 3.9 以上環境。以下只安裝 tickets，不會啟用宿主整合、改使用者設定或寫入專案。

```bash
bash setup/install.sh tickets
python3 -B "$HOME/.plugharbor-packs/tickets/ph.py" list
python3 -B "$HOME/.plugharbor-packs/tickets/ph.py" show ticket-ops
bash setup/uninstall.sh tickets
```

只把選定入口交給 AI，依該操作檢查必要工具和權限。單包可離開來源獨立使用。專案限定、版本比對、Git 防護及舊版移轉見 [安裝與移除](./setup/README.md)。[三端驗收](./docs/superpowers/specs/2026-12-22-plugharbor-acceptance.md) 分開記錄格式、可見性和實際操作。

下表列的是原始套件。直接用 marketplace 或 `--legacy` 仍會走原有的宿主整合，可能啟用 hooks。獨立安裝不載入這些註冊，也不會替換已啟用的防護。

## 外掛一覽

查看[外掛與 skill 使用指南](./docs/plugin-guide.md)，依任務選擇工具，查閱適用情境與使用範例。

| 外掛 | 版本 | 內容 |
|------|------|------|
| [lifecycle](./plugins/lifecycle/README.md) | 6.3.7 | 開發主線——規格、規格檢查、實作入口、QA 實機驗收、發版；工程核心交 superpowers，票務、需求會議、交付文件各自獨立成 plugin |
| [tickets](./plugins/tickets/README.md) | 1.15.0 | 票務——建票、改階段、回覆、日報週報、分流、清單對帳；工具可換 Linear／GitHub／Jira |
| [discovery](./plugins/discovery/README.md) | 2.4.5 | 需求與會議——會議記錄、訪談準備、既有系統勘察、HTML 原型 |
| [delivery](./plugins/delivery/README.md) | 1.10.6 | 交付文件——操作手冊（Word／PDF／簡報）與示範影片 |
| [workspace](./plugins/workspace/README.md) | 3.0.4 | git 與工作區工具＋輕量開發核心——commit、worktree、分支清理、暫存檔、品質檢查、跨平台 |
| [backend](./plugins/backend/README.md) | 1.3.0 | 後端——分層架構、CQRS、資料存取、領域模型、API 端點、背景作業、單元測試；附 .NET 附錄 |
| [frontend](./plugins/frontend/README.md) | 1.1.2 | 前端——架構分層、元件邏輯抽取、i18n、執行期除錯；附 Vue 附錄 |
| [database](./plugins/database/README.md) | 1.3.0 | 資料庫——schema 慣例、migration、ORM 同步、資料表說明；附 SQL Server／PostgreSQL／MySQL／SQLite 方言與 EF Core 附錄 |
| [ui-ux](./plugins/ui-ux/README.md) | 2.1.0 | UI/UX 畫面規範——風格與版面細節規則、互動慣例、設計新畫面、唯讀審查；受眾（如兒童）規範以附錄載入 |
| [desktop](./plugins/desktop/README.md) | 1.3.0 | 桌面應用——MVVM、建置與發佈；附 Avalonia 附錄 |
| [guardrails](./plugins/guardrails/README.md) | 0.1.3 | 通用護欄——git 紅線 guard、失敗迴圈提醒、桌面通知 |
| [governance](./plugins/governance/README.md) | 0.4.2 | agent 設定治理——設定健檢、context 瘦身、長對話衛生、記憶整理、回饋佇列、流程回顧與 5 個設定 reviewer |
| [session-style](./plugins/session-style/README.md) | 0.4.0 | 對話風格 hooks——回覆語言、AskUserQuestion 格式、文字問句、context 提醒、自動標題、compact 後指路 handoff |
| [agent-ops](./plugins/agent-ops/README.md) | 0.76.0 | agent 派工與多 session 協作——派工路由、CLI 互測、工作卡、塔台、交接、無人值守、專案設定補裝，與派工類 hook 及 herdr guard |
| [transcribe](./plugins/transcribe/README.md) | 0.3.2 | 本機錄音與語音轉逐字稿（whisper 本機跑、不上雲端）；線上會議可開語音顧問 |
| [research](./plugins/research/README.md) | 0.8.1 | 探索與研究——ai-radar AI 情報雷達（週版＋工作日消化採納待辦的每日版）、plugin-harvest 吸收外部 plugin 做法 |
| [blog](./plugins/blog/README.md) | 0.2.2 | 部落格寫作流程——收素材、寫白話初稿、上線前檢查 |
| [browser](./plugins/browser/README.md) | 0.11.0 | 瀏覽器實機操作——Chrome 實機驅動與畫面勘察、截圖標註與脫敏 |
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
| agent-ops | `agent-dispatch` `agent-mesh-check` `handoff` `team` `tower` `unattended` `project-setup` `usage-report` `model-guide` | — |
| transcribe | `transcribe` | — |
| research | `ai-radar` `plugin-harvest` | — |
| blog | `blog-capture` `publish-check` `write-post` | — |
| browser | `annotate-screenshot` `live-drive` | `browser-surveyor` |
| doc-convert | `pdf-converter` | `doc-fidelity-reviewer` |
| graphify | `graphify` | — |

## 依需求選入口

從專案現有流程接手。整理需求可用 `discovery`，核對規格或執行 QA 可用 `lifecycle`，處理票務用 `tickets`，整理交付物用 `delivery`。已有規格、票號、測試紀錄或驗收結果就沿用，缺哪項才補哪項。各包不需要按順序安裝。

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
