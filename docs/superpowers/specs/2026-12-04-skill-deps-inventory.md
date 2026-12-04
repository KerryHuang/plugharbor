# skill 外部相依盤點（2026-12-04）

`2026-12-04-skill-deps-preflight-design.md` 的附件，是遷移各批的工作清單。

- 盤點方式：唯讀 subagent 讀過全部 SKILL.md、skill 腳本、plugin 層共用腳本。主 session 抽查了三項（transcribe／meeting-minutes 的「問過才裝」、pdf-converter 的 numpy、ui-ux-pro-max 缺 `scripts/`），都屬實。
- 沒細讀的部分：27 支 hook，以及 graphify 的 `references/pipeline.md` 第 1 步以後的內容。
- 基本環境不列：python3、node、git、bash、curl、ps。

## 等級定義

| 等級 | 意思 |
|---|---|
| A | 使用前檢查，並自動安裝 |
| B | 使用前檢查，沒裝時給安裝指令或退路 |
| C | 沒檢查，執行時直接失敗 |
| D | 只有文件寫要先裝 |

## 統計

計算單位是「skill × 相依」，共 103 筆，不含 plugin 層。

| 等級 | 筆數 |
|---|---|
| A | 13 |
| B | 73 |
| C | 13 |
| D | 4 |

- skill 數：有外部相依的 39 個，沒有的 30 個。
- 不重複的相依共 54 個。

## 逐筆清單

| plugin | skill | 相依（類別） | 等級 | 證據 |
|---|---|---|---|---|
| backend | unit-testing | dotnet（CLI） | C | `unit-testing/SKILL.md:15` |
| blog | blog-capture | Google Drive connector（MCP） | B | `SKILL.md:67` |
| browser-docs | annotate-screenshot | Pillow（PY） | D | `SKILL.md:60`；`scripts/annotate.py:20` 頂層 import |
| browser-docs | live-drive | chrome-devtools MCP（MCP） | B | `SKILL.md:45`、`scripts/browser-doctor.py` |
| browser-docs | pdf-converter | PyMuPDF、python-docx、openpyxl、Pillow（PY） | A | `SKILL.md:44-57` |
| browser-docs | pdf-converter | numpy（PY） | C | `verify_roundtrip.py:28`；SKILL.md 漏列 |
| browser-docs | pdf-converter | uv（CLI） | B | `SKILL.md:51-57` |
| browser-docs | pdf-converter | LibreOffice（CLI） | B | `converter_select.py:13,39-55`，exit 3 |
| browser-docs | pdf-converter | pywin32（選配 PY） | B | `verify_roundtrip.py:76-80` |
| database | migration | dotnet SDK、dotnet-ef（CLI） | C | `SKILL.md:4`；`references/orm/ef-core.md` |
| database | orm-sync | efcpt（dotnet tool） | D | `references/orm/ef-core.md:236,302` |
| desktop | build-publish | dotnet（CLI） | C | `SKILL.md`、`desktop/references/` |
| frontend | runtime-debug | chrome-devtools MCP | D | `SKILL.md:26` |
| frontend | runtime-debug | claude-in-chrome（選配 MCP） | B | `SKILL.md:27` |
| discovery | interview-prep | Fireflies API key（憑證） | B | `scripts/fireflies_fetch.py:44-56` |
| discovery | meeting-minutes | toolkit:transcribe（選配 plugin） | B | `SKILL.md:78`「問過才裝」 |
| discovery | meeting-minutes | PyYAML | B | `scripts/config.py`，exit 6 |
| delivery | operation-manual | Chrome（CLI） | B | `scripts/ensure-tools.sh:28-40` |
| delivery | operation-manual | node／npx、pandoc（CLI） | A | `ensure-tools.sh:43-60`（只用 brew） |
| delivery | operation-manual | markdown、PyMuPDF、Pillow（PY） | A | `ensure-tools.sh:62-78` |
| delivery | operation-manual | Marp CLI（NODE） | A | `scripts/build-deck.sh:40-41`，用 npx |
| delivery | operation-manual | chrome-devtools MCP | B | `SKILL.md:122` |
| delivery | operation-manual | pdftoppm（選配 CLI） | B | `check-deck-overflow.py:32-45` |
| delivery | demo-video | Chrome、node／npm（CLI） | B | `demo-video/scripts/ensure-tools.sh:16-34` |
| delivery | demo-video | ffmpeg／ffprobe（CLI） | A | `ensure-tools.sh:37-44`（brew） |
| delivery | demo-video | uvx（CLI） | B | `ensure-tools.sh:47` |
| delivery | demo-video | edge-tts（經 uvx） | C | `scripts/demo-video.mjs:26` |
| delivery | demo-video | playwright-core（NODE） | A | `ensure-tools.sh:50-63`；`lib/deps.mjs:14` |
| lifecycle | cleanup-audit | gh（CLI）；tickets（選配 plugin） | B | `SKILL.md:16,72` |
| lifecycle | implement／spec／spec-check | superpowers（選配 plugin）；PyYAML | B | 各 SKILL.md；`scripts/config.py` |
| lifecycle | qa-verify | PyYAML | B | `scripts/preflight.sh:11-12`；`scripts/validate.py:491-495` |
| lifecycle | qa-verify | chrome-devtools MCP；唯讀 DB MCP（選配）；tickets（選配） | B | `SKILL.md:26-27` |
| lifecycle | release | gh、glab（CLI） | C | `references/merge-to-main.md:16-17`、`hotfix.md:31` |
| research | ai-radar | claude CLI | B | `scripts/install-daily.sh:17-18` |
| research | graphify | graphifyy（PY） | A | `references/pipeline.md:11-18` |
| tickets | ticket-ops | gh（CLI，只查登入沒查安裝） | B | `references/github.md:5,34` |
| tickets | ticket-ops | Linear MCP、Jira MCP | B | `references/linear.md:5`；`SKILL.md:30` |
| tickets | ticket-ops／ticket-create／ticket-reply／ticket-report／triage | PyYAML | B | `scripts/config.py`；`references/config.md:6` |
| toolkit | agent-dispatch | claude、codex、agy、pi、herdr、hc（CLI） | B | `ask.mjs:32,118`、`bg.mjs:80,96`、`mux.py:242` |
| toolkit | agent-mesh-check | claude、codex、agy、pi | B | `scripts/mesh.mjs:113` |
| toolkit | config-doctor | codex、agy、pi（選配） | B | `SKILL.md:28` |
| toolkit | handoff | herdr、hc | B | `SKILL.md:47,55` |
| toolkit | retrospective | PyYAML（選配） | B | `references/metrics-ledger.md:34` |
| toolkit | tower | tickets（選配 plugin） | B | `SKILL.md:77` |
| toolkit | transcribe | ffmpeg（CLI） | B | `transcribe.py:225-231`；`SKILL.md:13-15`「問過才裝」 |
| toolkit | transcribe | mlx-whisper／faster-whisper、PyAV<17、opencc（PY） | B | `transcribe.py:233-240,271-272` |
| toolkit | transcribe | catap、BlackHole 2ch、claude | B | `transcribe.py:219`；`advisor.py:563-568` |
| toolkit | transcribe | soundcard（Windows，PY） | C | `transcribe.py:547`（該路徑目前不開放） |
| toolkit | transcribe | whisper 模型 large-v3-turbo | C | `transcribe.py:29,73`，首次執行才下載 |
| ui-ux | ui-ux-pro-max | `scripts/search.py`（repo 內不存在） | D | `SKILL.md:96-101`；`references/cli-workflow.md:3-25` |
| workspace | dual-tool-mirror | codex（CLI） | C | `SKILL.md:22,40` |
| workspace | project-setup | claude、codex、agy、pi | B | `setup/install-project.sh:97,163,219,272` |
| workspace | quality-check | dotnet；專案的 npm／bun／pnpm | C | `SKILL.md:15,43-46` |
| workspace | triage-branch-cleanup | gh、glab、jq | B | `SKILL.md:10` |
| workspace | unattended | herdr、hc、codex、agy；agent-dispatch（選配） | B | `scripts/mux.py:242`；`SKILL.md:41-43` |

backend 另有 6 個 skill（api-endpoint、background-job、cqrs、data-access、domain-model、layered-architecture），透過 `references/stacks/dotnet.md` 用到 dotnet build／test／format，等級 C，計入上述 30 個「無」裡。

## plugin 層共用腳本

| 位置 | 相依 | 等級 |
|---|---|---|
| delivery／discovery／lifecycle／tickets 的 `scripts/config.py` | PyYAML | B（exit 6） |
| 6 份 `mux.py`／`herdr_layout.py`／`app_layout.py` | herdr、hc | B |
| 4 份 `references/graphify-integration.md` | graphify（選配） | B |
| delivery `scripts/build-manual-pdf.py` | PyMuPDF、markdown | B |
| delivery `scripts/check-deck-overflow.py` | Pillow | B |
| delivery、browser-docs 的 `scripts/annotate.py` | Pillow | C |
| delivery `scripts/build-manual-docx.sh` | pandoc | B |
| delivery `scripts/make-docx-reference.py` | pandoc | C |
| toolkit hooks | hc、ffmpeg、音效／通知工具 | B |
| browser-docs `browser-doctor.py`、`find-chrome.sh` | Chrome、npx、chrome-devtools MCP | B |

## 需要特別處理的相依

- **要 sudo 或會改系統**：
  - BlackHole 2ch（驅動），裝完要 `sudo killall coreaudiod`。
  - LibreOffice、Chrome。
  - 全域 `dotnet tool install -g`。
  - `brew services start herdr`。
  - ai-radar 的 launchd 排程。
- **很大**：whisper 模型、mlx-whisper／faster-whisper、LibreOffice、dotnet SDK、Chrome、PyMuPDF、numpy。
- **要登入或憑證**：gh（要有 project scope）、claude／codex／agy／pi 的登入、Fireflies key、Google Drive／Linear／Jira 的 connector、macOS 錄音權限。

## 既有機制（第 3 批要收編）

- delivery 的兩支 `ensure-tools.sh`：只支援 brew。
- lifecycle qa-verify 的 `preflight.sh`。
- transcribe／advisor 的 `doctor`。
- browser-docs 的 `browser-doctor.py`、`converter_select.py`。
- toolkit 的 `mesh.mjs`、`hooks/run-py.sh`（找不到 python 就靜默略過）。
- 4 份 `config.py` 的 `DependencyMissing`（exit 6）。
- `setup/windows/install-packages.ps1`：只有 Windows，要手動跑。macOS／Linux 沒有對應的套件清單。
