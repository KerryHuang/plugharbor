# skill 相依檢查第 2 批 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把第 1 批的 deps preflight 接到 8 個還沒檢查相依的 skill（Pillow、dotnet 系列、gh／glab），補 pdf-converter 的 numpy，刪掉 ui-ux-pro-max 不存在的 CLI 引用。

**Architecture:** 不改 `ensure-deps.py`、`deps_bootstrap.py`、守衛本身；只新增宣告檔、複製共用素材到新 plugin、在 SKILL.md 加固定句型。Pillow 走 auto（plugin venv＋re-exec），其他都是 tier ask、optional，fallback 寫明「只有某類專案才需要」。

**Tech Stack:** Python 3.9+ 標準庫、JSON 宣告檔、Markdown。

**Spec:** `docs/superpowers/specs/2026-12-04-skill-deps-preflight-design.md`（§「分批」第 2 點底下的「第 2 批定案」，與 `## 驗收` 的 B2-01～B2-08）

## Global Constraints

- SKILL.md 的 preflight 句型逐字照 `scripts/ci/validate.py` 的 `PREFLIGHT`（用 `preflight_line("<skill>")` 產生），放在 skill 流程第一步之前。
- skill 層 `deps.json` 只在該 plugin 有 plugin 層 `deps.json` 時才寫 `"include": ["plugin"]`；本批只有 browser-docs 與 lifecycle 有。plugin 層 `deps.json` 不得有 `include`。
- 非 python／node 的相依一律 `"tier": "ask"`、`"optional": true`，`install` 用 `{darwin, win32, linux}` 三鍵，`fallback` 寫明：什麼專案才需要、互動時用 AskUserQuestion 問、無人值守（`AGENT_DISPATCH_UNATTENDED=1`）停下寫進結果檔、不繞路。句型照 `plugins/tickets/skills/ticket-ops/deps.json`。唯一例外見 Task 3 的 cleanup-audit。
- 新接上的 plugin 一律複製三份共用素材：`scripts/ensure-deps.py`、`scripts/deps_bootstrap.py`（ensure-deps 會無條件載入它）、`references/deps-preflight.md`，逐位元同 toolkit，並登記進 `scripts/ci/shared-copies.json` 對應群組。
- 每個 commit 內同步版號（AGENTS.md「版號同步」）：接上 preflight 的 plugin minor bump，只改文件或腳本的 patch；CHANGELOG 新條目寫「起因：缺 pandoc 時 agent 自行繞路（2026-12-04），盤點出的第 2 批相依」。
- 每個 task 結束前 `python3 scripts/ci/validate.py` exit 0。
- 不碰 `make-docx-reference.py`、whisper、pdf-converter 的 deps 宣告、`ensure-tools.sh`、`doctor`（第 3 批）。

## Review Focus

1. 沒有 .NET 的專案叫用 quality-check：preflight 回 12 後必須繼續跑該專案自己的 gate，不能卡住 → Task 2 Step 4（exit code）＋ Task 5 Step 2（端對端）。
2. annotate.py 在 delivery 有一份副本：只改一份會讓 shared-copies 檢查失敗 → Task 1 Step 3 兩份一起改，Step 7 的 validate.py 驗。
3. 呼叫端 python 沒有 Pillow 且 plugin venv 也還沒建：bootstrap 本身不得崩潰，annotate.py 照舊以 PIL 的 ModuleNotFoundError 非 0 退出 → Task 1 Step 5。
4. release 的本機模式（沒有 remote）不需要 gh／glab：preflight 回 12 後要進 R0、判定本機模式，不要求安裝 → Task 3 Step 3（fallback 字串）＋ Task 5 Step 2（只跑到 R0 的端對端）。
5. ui-ux 刪節後還有殘留引用 → Task 4 Step 2 的 grep。

---

### Task 1: browser-docs 接上 Pillow，pdf-converter 補 numpy

**Files:**
- Create（複製）：`plugins/browser-docs/scripts/ensure-deps.py`、`plugins/browser-docs/scripts/deps_bootstrap.py`、`plugins/browser-docs/references/deps-preflight.md`
- Create: `plugins/browser-docs/deps.json`、`plugins/browser-docs/skills/annotate-screenshot/deps.json`
- Modify: `plugins/browser-docs/scripts/annotate.py`、`plugins/delivery/scripts/annotate.py`（兩份一致）
- Modify: `plugins/browser-docs/skills/annotate-screenshot/SKILL.md`、`plugins/browser-docs/skills/pdf-converter/SKILL.md`
- Modify: `scripts/ci/shared-copies.json`、版號四處（browser-docs minor、delivery patch）

**Interfaces:**
- Consumes: `deps_bootstrap.reexec_in_venv(anchor: str) -> None`（第 1 批；呼叫方式照 `plugins/lifecycle/scripts/config.py`，整段包 `try/except Exception`）

- [ ] **Step 1:** 複製三份共用素材，登記進 shared-copies 的三個群組。
- [ ] **Step 2:** `plugins/browser-docs/deps.json` 為 `{"deps": [{"name":"Pillow","kind":"python","tier":"auto","optional":false,"check":"import PIL","install":"pillow"}]}`；annotate-screenshot 的 `deps.json` 為 `{"include":["plugin"],"deps":[]}`。
- [ ] **Step 3:** 兩份 annotate.py 在 `from PIL import …` 之前呼叫 bootstrap（anchor 為 `__file__`），delivery 那份與 browser-docs 逐位元相同。
- [ ] **Step 4:** annotate-screenshot SKILL.md：流程第一步前插入 `preflight_line("annotate-screenshot")`，刪掉「需要 Pillow：`pip install pillow`」那行。
- [ ] **Step 5:** 實測 B2-02，輸出存 `.tmp/implement/skill-deps-batch2/live-b2-02.log`：
  - 正常：`XDG_DATA_HOME` 指向新暫存目錄 A、用沒有 Pillow 的暫存 venv python 跑 `ensure-deps.py annotate-screenshot`，預期 exit 0、Pillow 在 `A/plugharbor/venv/browser-docs`；再用同一支 python 跑 annotate.py 處理一份最小 spec，預期產出 `-annotated.png`，呼叫端 `python -c "import PIL"` 仍 exit 1。
  - 未建 venv：`XDG_DATA_HOME` 換成另一個空目錄 B，直接跑 annotate.py，預期非 0、stderr 含 `No module named 'PIL'`，沒有來自 deps_bootstrap 的錯誤。
- [ ] **Step 6:** pdf-converter SKILL.md「執行環境」：依賴套件列加 `numpy`；驗證指令改成 `<PY> -c "import fitz, docx, openpyxl, PIL, numpy"`；`uv pip install` 那行結尾加 `numpy`；「無 `uv` 時」那句改成完整指令 `<PY> -m pip install --user pymupdf python-docx openpyxl pillow numpy`（B2-05）。不加 preflight 句型、不加 deps.json。
- [ ] **Step 7:** `python3 plugins/browser-docs/scripts/test_annotate.py`、`python3 scripts/ci/validate.py` 皆 exit 0。
- [ ] **Step 8:** bump browser-docs minor、delivery patch，CHANGELOG 寫起因；commit `feat(browser-docs): annotate-screenshot 接上 deps preflight（Pillow）、pdf-converter 補 numpy`。

### Task 2: .NET 類 skill 接上 dotnet、dotnet-ef、efcpt

**Files:**
- Create（複製，每個 plugin 三份）：`plugins/{backend,database,desktop,workspace}/scripts/ensure-deps.py`、`…/scripts/deps_bootstrap.py`、`…/references/deps-preflight.md`
- Create: `plugins/backend/skills/unit-testing/deps.json`、`plugins/database/skills/migration/deps.json`、`plugins/database/skills/orm-sync/deps.json`、`plugins/desktop/skills/build-publish/deps.json`、`plugins/workspace/skills/quality-check/deps.json`（都不寫 include）
- Modify: 上述 5 個 SKILL.md、`scripts/ci/shared-copies.json`、版號（backend、database、desktop、workspace minor）

- [ ] **Step 1:** 複製三份共用素材到四個 plugin，登記 shared-copies。
- [ ] **Step 2:** 宣告（全部 `kind: cli`、`tier: ask`、`optional: true`）：
  - dotnet：`check: "dotnet --version"`；install 三平台都是 `https://dotnet.microsoft.com/download`；fallback 寫「依專案 TargetFramework 或 global.json 選 SDK 版本」。宣告在 unit-testing、migration、build-publish、quality-check。
  - dotnet-ef：`check: "dotnet ef --version"`；install 三平台都是 `dotnet tool install --global dotnet-ef --version <專案 EF Core 主版號>.*`。宣告在 migration。
  - efcpt：`check: "python3 -c \"import shutil,sys; sys.exit(shutil.which('efcpt') is None)\""`（`efcpt --version` 會回 1；`dotnet tool list -g` 只看登記、不保證 PATH 找得到，都不能用）；install 三平台都是 `dotnet tool install --global ErikEJ.EFCorePowerTools.Cli --version <專案 EF Core 主版號>.*`。宣告在 orm-sync。
  - fallback 一律以「.NET 專案才需要」開頭；dotnet-ef、efcpt 接著寫「且要跑 EF Core migration／EF Core Power Tools 時；版本對照 `references/orm/ef-core.md`」，再寫「先依專案解析出版本號，把佔位符換成實際版本，給使用者看完整指令後才執行」；efcpt 另加「已用 dotnet tool 裝過仍判缺件：把 `~/.dotnet/tools`（Windows 為 `%USERPROFILE%\.dotnet\tools`）加進 PATH」。其餘照 Global Constraints。
- [ ] **Step 3:** 5 個 SKILL.md 各在流程第一步前插入 `preflight_line("<skill>")`。
- [ ] **Step 4:** 實測 B2-03：`env PATH=/usr/bin:/bin python3 plugins/<p>/scripts/ensure-deps.py <skill>` 跑 5 個，每個 exit 12 且輸出含「.NET 專案才需要」；再用完整 PATH 跑 build-publish，本機有 dotnet 時預期 exit 0。efcpt 另測 PATH 判定：在暫存目錄放一支可執行的假 `efcpt`（`#!/bin/sh` `exit 1`），PATH 含 dotnet 與該目錄時 orm-sync 預期 exit 0；拿掉該目錄（模擬已登記但不在 PATH）預期 exit 12。存 `live-b2-03.log`。
- [ ] **Step 5:** validate.py exit 0；bump 四個 plugin minor；commit `feat: .NET 類 5 個 skill 接上 deps preflight（dotnet、dotnet-ef、efcpt）`。

### Task 3: lifecycle release、cleanup-audit 接上 gh、glab

**Files:**
- Create: `plugins/lifecycle/skills/release/deps.json`、`plugins/lifecycle/skills/cleanup-audit/deps.json`（帶 include）
- Modify: 兩個 SKILL.md、lifecycle 版號（minor）

- [ ] **Step 1:** release 宣告 gh 與 glab，cleanup-audit 宣告 gh；gh 的 check／install 照 ticket-ops；glab：`check: "glab --version"`，install darwin `brew install glab`、win32 `winget install --id GLab.GLab`、linux `https://gitlab.com/gitlab-org/cli#installation`。fallback：
  - release 的 gh：「只有 remote 在 GitHub、要用 PR merge 時才需要；R0 判定本機模式時直接繼續。」後接 Global Constraints 的互動／無人值守句。glab 同理，換成 GitLab、MR merge。
  - cleanup-audit 的 gh：「只有沒裝 tickets、又要比對或建 GitHub issue 時才需要。互動時用 AskUserQuestion 問要不要照 install 安裝；無人值守或使用者不裝時，照 SKILL.md 既有退路跳過比對、報告頭註明『未比對既有票』。」（設計文件明列的例外，維持現行行為。）
- [ ] **Step 2:** 兩個 SKILL.md 各插入 `preflight_line(...)`。
- [ ] **Step 3:** 實測 B2-04：先確認 lifecycle 的 PyYAML 已就緒（`python3 plugins/lifecycle/scripts/ensure-deps.py release` 在完整 PATH 下 exit 0 或 12），再以 `env PATH=/usr/bin:/bin` 跑兩個，各 exit 12；release 輸出含 gh 與 glab 兩條 fallback，且含「本機模式時直接繼續」。存 `live-b2-04.log`。
- [ ] **Step 4:** validate.py exit 0；bump lifecycle minor；commit `feat(lifecycle): release、cleanup-audit 接上 deps preflight（gh、glab）`。

### Task 4: ui-ux-pro-max 刪掉不存在的 CLI 引用

**Files:**
- Modify: `plugins/ui-ux/skills/ui-ux-pro-max/SKILL.md`（刪「## CLI 工作流程（選配）」整節，與第 90 行「透過下方 CLI 工具搜尋特定 domain。」）、`plugins/ui-ux/README.md`（刪第 29 行那段說明）
- Delete: `plugins/ui-ux/skills/ui-ux-pro-max/references/cli-workflow.md`
- Modify: ui-ux 版號（patch）

- [ ] **Step 1:** 刪除上述內容；刪節後前後的 `---` 分隔線不重複。
- [ ] **Step 2:** B2-06：`git grep -n "search.py\|cli-workflow" -- plugins/ui-ux ':!plugins/ui-ux/CHANGELOG.md'` 預期 exit 1 且無輸出（exit 128 或其他值代表指令錯，不算通過）；`test ! -e plugins/ui-ux/skills/ui-ux-pro-max/references/cli-workflow.md`。
- [ ] **Step 3:** validate.py exit 0；bump ui-ux patch（CHANGELOG 起因：「SKILL.md 引用的 `scripts/search.py` 與 `data/` 從未進 repo，使用者裁決刪除（2026-12-04）」）；commit `docs(ui-ux): 刪除未收錄的 CLI 工作流程引用`。

### Task 5: 端對端與後段

W 代表本批 worktree 的絕對路徑；證據都存在 `W/.tmp/implement/skill-deps-batch2/`。

- [ ] **Step 1:** B2-07：在一個空暫存目錄跑 `claude -p --plugin-dir W/plugins/desktop --output-format stream-json --verbose "/desktop:build-publish 建置這個專案"`，存 `live-e2e-b2.jsonl`；預期第一個 tool_use 是單獨的 `ensure-deps.py build-publish`，結果回來後才有下一個呼叫。
- [ ] **Step 2:** 行為驗證，兩個情境：
  - Review Focus 1：在只有 `package.json`（`"scripts":{"test":"echo ok"}`）的暫存目錄，以去掉 dotnet 所在目錄的 PATH 跑 `claude -p --plugin-dir W/plugins/workspace … "/workspace:quality-check"`，存 `live-e2e-qc.jsonl`；預期 preflight 回 12 後，agent 接著跑 `npm test`（或同義 gate），沒有停下來問要不要裝 dotnet。
  - Review Focus 4：在沒有 remote、有一個 commit 的暫存 git repo，以去掉 gh、glab 所在目錄的 PATH 跑 `claude -p --plugin-dir W/plugins/lifecycle … "/lifecycle:release 只做到 R0 判定就停，回報選了哪種模式，不要建分支或 tag"`，存 `live-e2e-release.jsonl`；預期 preflight 回 12 後跑了 `git remote`、判定本機模式，沒有 AskUserQuestion 問安裝 gh／glab。結束後確認暫存 repo 沒有新分支與 tag。
- [ ] **Step 3:** 本機測試子集：所有 `plugins/**/test_*.py`（排除條件同第 1 批：`plugins/toolkit/hooks/tests/*`、`plugins/toolkit/skills/transcribe/tests/*`）、`scripts/ci/test_validate.py`、validate.py，存 `tests.log`。完整的 Node、pytest、shell、setup 測試交給 CI（B2-01）。
- [ ] **Step 4:** B2-08：逐一核對本批改到的 plugin 三處版號一致、CHANGELOG 最上方含「起因」。
- [ ] **Step 5:** 照 `plugins/lifecycle/skills/implement/references/after.md` 的回填，但在 push 前做完並 commit：
  - `spec_to_cases.py` 產出後只保留 `## B2-` 開頭的案例（第 1 批 AC 不在本次範圍），寫 `cases.md` 與 `acceptance-trace.md`（不進 git）。
  - `docs/feature.md`：勾 #84 並跑 `feature_checklist.py --write`；把延後項目補進 #85（whisper 模型、`make-docx-reference.py` 的 pandoc、pdf-converter 整體改走 ensure-deps），把守衛新誤報補進 #86（winreg、msvcrt、ps、taskkill、cygpath）。
- [ ] **Step 6:** 用 AskUserQuestion 取得 push 同意；push、開 draft PR，等最後一個 commit 的 CI 全綠才算 B2-01 通過，並把 run 編號補進 `acceptance-trace.md`。CI 失敗則修正、重新 push，回到本步。不自動 merge。
