# plugin 邊界重整階段一：通用層可以獨立安裝 實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 從 toolkit、research、browser-docs、ui-ux 拆出 guardrails、session-style、governance、transcribe、doc-convert、graphify 六個新 plugin，讓公司只裝通用層就有 git 紅線 guard、沒有個人風格 hook；使用者本機裝全部 plugin 時行為不變。

**Architecture:** 以「搬檔＋改註冊」為主，不改 skill 名稱。每個新 plugin 照既有結構（`.claude-plugin/plugin.json`、`hooks/hooks.json`、`hooks/run-py.sh` 副本、`package.json` 給 pi）。跨 plugin 的相同檔一律列進 `scripts/ci/shared-copies.json`。toolkit 留派工群，另自帶一份 `guard.py` 只評估自己的 herdr guard。

**Tech Stack:** Python 3（hook、pytest／unittest）、Node 22（pi 擴充、`node --test`）、bash（setup 與 shell 測試）、Gitea REST API（`curl`）。

**Spec:** `docs/superpowers/specs/2026-12-08-plugin-boundary-design.md`（只做「階段一」）

## Global Constraints

- 每個 plugin 必須能單獨安裝；`plugin.json` 不宣告 `dependencies`；叫用其他 plugin 一律可選並寫明沒裝時的退路。
- 每個 commit 都要過 pre-commit 的 `python3 scripts/ci/validate.py`：plugin.json、marketplace.json、根 README 版本欄、CHANGELOG 最上方版號四處一致。
- 版號：新 plugin 從 `0.1.0` 起。搬出內容的 plugin 照「刪 skill 算 BREAKING」：toolkit `0.51.0`、research `0.8.0`、browser-docs `0.5.0`、ui-ux `2.0.0`。只新增的：workspace `2.7.0`、lifecycle `4.8.0`、tickets `1.7.0`。只改引用的：discovery、delivery 各升 patch。每個 plugin 在第一個碰到它的 task bump 一次並開 CHANGELOG 段落，之後的 task 只在同一段落加條目、不再 bump。
- 每個 CHANGELOG 段落第一行寫起因：「起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。」
- skill／agent description 與 setup 的 home 目錄規則不得變長（AGENTS.md「常駐 context 不變胖」）。
- SKILL.md 300 行以內。
- 公開 repo：新檔要過 denylist；不得出現個人絕對路徑、非範例 email、內網 IP、公司名稱。
- 新增或刪除 skill／agent 時，同步根 `README.md`「skills 與 agents」表與該 plugin 的 README。
- 新 plugin 的 hooks.json 每條都要有 `commandWindows`，樣板照 `plugins/toolkit/hooks/tests/test_hooks_windows.py` 的 `windows_command()`。
- 逐檔 `git add`，不用 `-A`／`.`；不用 `--no-verify`。
- 合進 main 之前，跨機器實測（AC-04）必須全部通過；feature 分支與 draft PR 可以先 push，用來跑 CI 與讓 Windows 取用（使用者 2026-12-08 裁決：「push」指合進 main）。
- 孤兒引用的判定基準：只算會被 agent 或程式實際執行的引用（SKILL.md、agents、references、hook 與 skill 腳本、setup、文件說明）；測試 fixture（`**/tests/**`、`test_*.py`、`*.test.mjs`）裡的合成名稱、CHANGELOG、`docs/audits`、`docs/retrospective`、`docs/superpowers` 不算。不為了讓 grep 歸零去改測試 fixture。
- pytest 一律用 `--import-mode=importlib`（寫進 `pytest.ini` 的 `addopts`），讓各 plugin 的同名測試檔（`test_hooks_windows.py` 等）能在同一次收集共存。

## Review Focus

1. **guard 跳兩次確認**：user 層或專案層 guard 被 guardrails 與 toolkit 各評估一次。預期只評估一次。測試在 Task 1。
2. **只裝 toolkit、沒裝 guardrails 的舊機器**：herdr guard 仍要生效，但 git 紅線消失。預期 `install.sh` 一律把 guardrails 一起裝上（它在 `PH_USER_PLUGINS`），舊 claude-home guard 也要等 guardrails 裝好才移除。測試在 Task 9。
3. **compact-context 找不到 handoff**：session-style 單獨安裝時，不能指向不存在的 SKILL.md，也不能建議打不存在的 `/handoff`。測試在 Task 3。
4. **disabled-skills 在別的 marketplace 名下**：公司把 governance 收進自己的 marketplace 時，停用提示要找得到自己的 marketplace。測試在 Task 4。
5. **Windows 的 Codex 只跑 `commandWindows`**：新 plugin 的 hooks.json 漏了 `commandWindows` 或樣板寫錯，Windows 上整條 hook 靜默失效。Task 2 先把 `test_hooks_windows.py` 改成依所在 plugin 的實際 hook 挑測試對象，再複製到每個帶 hook 的 plugin（Task 2、3、4、5）。

---

### Task 0：重整前 hook 清單基準

**Files:**
- Create: `.tmp/implement/plugin-boundary-phase1/hook_inventory.py`（不進 git）
- Create: `.tmp/implement/plugin-boundary-phase1/hooks-before-source.txt`、`hooks-before-installed.txt`（不進 git）

**Interfaces:**
- Produces: `python3 hook_inventory.py source <repo 根>` 與 `python3 hook_inventory.py installed <CLAUDE 設定目錄>`，都輸出每行 `<plugin>\t<事件>\t<matcher>\t<腳本>`。`source` 掃 `plugins/*/hooks/hooks.json`；`installed` 讀 `<設定目錄>/plugins/installed_plugins.json` 裡 plugharbor 各 plugin 的 `installPath`，只取 user 層 `settings.json` 的 `enabledPlugins` 為 `true` 者，掃該處的 `hooks/hooks.json`，再加上 `<設定目錄>/settings.json` 的 `hooks`（plugin 欄寫 `settings`）。另有 `debug <debug 日誌>` 模式：解析 `claude --debug=hooks` 日誌裡的 `Hooks: <事件>[:<來源>] [<指令>] (plugin <名>@<marketplace>)` 行，輸出 `<plugin>\t<事件>\t<腳本>`，這是實際載入的證據。腳本欄取 command 裡第一個不是 `run-py.sh` 的 `*.py`／`*.sh`。Task 10、11 用同一支腳本產生 after。
- 比對方式：去掉 plugin 欄後重新排序，以「保留重複筆數」的多重集合相減（`sort | uniq -c` 後比對），不逐行 diff。

- [ ] **Step 1：寫腳本**，兩種模式如上；缺 `installed_plugins.json` 或某個 installPath 不存在時 exit 非 0 並印出缺哪個，不回空清單。
- [ ] **Step 2：產生兩份基準**

Run: `python3 .tmp/implement/plugin-boundary-phase1/hook_inventory.py source . > .tmp/implement/plugin-boundary-phase1/hooks-before-source.txt && wc -l < .tmp/implement/plugin-boundary-phase1/hooks-before-source.txt && python3 .tmp/implement/plugin-boundary-phase1/hook_inventory.py installed ~/.claude > .tmp/implement/plugin-boundary-phase1/hooks-before-installed.txt`
Expected: source 為 `40`（toolkit 35＋workspace 5）；installed 的 exit 0，筆數記下（含 settings 裡使用者自加的 hook）。數字不同就先查清楚再往下。

- [ ] **Step 3：實際載入基準**：驗收一律在 `mktemp -d` 開的空目錄裡跑（不是 git repo、沒有 `.claude/settings*.json`），只剩 user 層設定生效，project／local 覆寫不會介入；跑之前 `ls -a` 確認該目錄是空的。在這個目錄新開 session（不沿用已開 session 的快照）跑 `claude -p --debug=hooks --debug-file .tmp/implement/plugin-boundary-phase1/debug-before.log "執行 git status，然後只回一個字：好"`（先濾掉 `HERDR_*`、`HC_*` 環境變數），再 `hook_inventory.py debug` 轉成 `hooks-before-debug.txt`。這次會觸發 SessionStart、UserPromptSubmit、PreToolUse／PostToolUse（Bash）、Stop；其餘事件（Notification、PermissionRequest、PostToolUseFailure、SessionEnd、compact）以 installed 清單為準。

### Task 1：guard.py 支援「只讀自己 plugin 的 guards」

**Files:**
- Modify: `plugins/toolkit/hooks/guard.py`（`load_guards`、`main`）
- Test: `plugins/toolkit/hooks/tests/test_guard.py`

**Interfaces:**
- Produces: `load_guards(project_dir: str, plugin_root: str | None = None) -> list[dict]`（簽名不變）。`<plugin_root>/guards/.plugin-only` 存在時只讀 `<plugin_root>/guards/*.md`，不讀 `~/.claude/guards` 與專案層。用標記檔而不是參數，因為 `run-py.sh` 不轉傳參數，pi 的 `guard-core.mjs` 也沒有傳參數的管道；標記檔讓 guard.py、guard-core.mjs、guard.ts 三份副本保持逐位元組相同。

- [ ] **Step 1：寫失敗測試** `test_plugin_only_marker_skips_user_and_project`：暫存目錄建 plugin 根（`guards/a.md`＋`guards/.plugin-only`）、假 HOME 的 `~/.claude/guards/b.md`、專案的 `.claude/guards/c.md`；`load_guards(project, root)` 的名稱集合 `== {"a"}`。另一個 `test_without_marker_reads_three_layers`：拿掉標記，集合 `== {"a", "b", "c"}`。
- [ ] **Step 2：跑測試確認失敗**

Run: `python3 -m pytest plugins/toolkit/hooks/tests/test_guard.py -k plugin_only -v`
Expected: FAIL（集合含 b、c）

- [ ] **Step 3：實作**：在 `load_guards` 開頭判斷標記檔，存在就只放 plugin 層目錄；模組 docstring 加一行說明。
- [ ] **Step 4：跑整個 test_guard.py 確認通過**

Run: `python3 -m pytest plugins/toolkit/hooks/tests/test_guard.py -v`
Expected: 全部 PASS

- [ ] **Step 5：toolkit bump 到 `0.51.0`**（本階段 toolkit 唯一的一次 bump），CHANGELOG 開段落寫起因與這條 feat，commit。

### Task 2：建立 guardrails plugin

**Files:**
- Create: `plugins/guardrails/.claude-plugin/plugin.json`、`package.json`、`README.md`、`CHANGELOG.md`
- Move（`git mv`）from `plugins/toolkit/`：`hooks/loop-guard.py`、`hooks/notification.sh`、`guards/git-add-all.md`、`guards/git-destructive.md`、`hooks/tests/test_loop_guard.py`、`hooks/tests/notification-herdr.sh`
- Copy（toolkit 保留原檔）：`hooks/guard.py`、`hooks/run-py.sh`、`pi/guard.ts`、`pi/guard-core.mjs`、`pi/guard-core.test.mjs`、`hooks/tests/test_guard.py`、`hooks/tests/test_hooks_windows.py`、`hooks/tests/test_manifest.py`；三支測試先照 Step 1 改成「依所在 plugin 調整」再複製，複製後逐位元組相同
- Create: `pytest.ini` 的 `[pytest]` 加 `addopts = --import-mode=importlib`
- Create: `plugins/guardrails/hooks/hooks.json`（5 條：PreToolUse `Bash|Write|Edit|MultiEdit` guard.py、PostToolUseFailure loop-guard、UserPromptSubmit loop-guard、Notification notification.sh notify、Stop notification.sh，事件與 matcher 照搬 toolkit 現有那 5 條）
- Create: `plugins/toolkit/guards/.plugin-only`（空檔）
- Modify: `plugins/toolkit/hooks/hooks.json`（刪 loop-guard 2 條、notification 2 條；guard.py 那條保留）
- Modify: `plugins/toolkit/package.json`（`pi.extensions` 保留 `./pi/guard.ts`）
- Modify: `scripts/ci/shared-copies.json`（新增 guard.py、guard.ts、guard-core.mjs、guard-core.test.mjs、test_guard.py、test_hooks_windows.py、test_manifest.py 的 toolkit↔guardrails 組；run-py.sh 組加 guardrails）
- Modify: `.claude-plugin/marketplace.json`、根 `README.md`（版本表、skills 與 agents 表）

**Interfaces:**
- Consumes: Task 1 的 `.plugin-only` 行為。
- Produces: guardrails 的 `hooks/loop-guard.py`、`hooks/notification.sh` 路徑（Task 9 的 adapter 會改指這裡）。
- Produces: 可共用的測試寫法，Task 3～5 複製時沿用——
  - `test_guard.py`、`guard-core.test.mjs`：引擎行為（三層讀取、同名覆寫、deny 優先、壞檔略過、`.plugin-only`）一律用暫存目錄的假 guard 測；規則案例改成表格 `{guard 檔名: (payload, 預期 action)}`，涵蓋 git-add-all、git-destructive、herdr-tab-create、herdr-pane-run-agent、hc-run-agent，只跑所在 plugin `guards/` 裡有的那幾條，並斷言至少跑到一條（沒跑到就失敗，不算通過）。
  - `test_hooks_windows.py`：改用一張表 `PROBES = {plugin 名: (腳本, payload, stdout 必含字串)}`，以 `.claude-plugin/plugin.json` 的 `name` 查表；查不到就失敗（新 plugin 必須登記）。每個 plugin 的探針都要有可觀察輸出：toolkit → `agent-model-guard.py`、Agent payload、`sonnet`；guardrails → `guard.py`、`git add -A` 的 Bash payload、`deny`；session-style → `ask-question-guard.py`、question 少於 40 字的 AskUserQuestion payload、`deny`；workspace → `rm-scratch-allow.py`、刪暫存區內檔案的 PermissionRequest payload、`allow`；lifecycle → `implement-gate.py`、cwd 有 `.plugharbor/lifecycle.yml` 的 Skill payload、`lifecycle:implement`；governance → 由實作者挑一支在暫存 HOME 下有固定輸出的 hook，並寫進表。`notification.sh` 案例改成該 hook 存在才跑。找不到 PowerShell 時照舊 skip；實際執行落在 Task 11 Step 4 的 Windows 桌機。

- [ ] **Step 1：先在 toolkit 改三支測試成可共用寫法**（見 Interfaces），跑 `python3 -m pytest plugins/toolkit/hooks/tests -q` 與 `node --test plugins/toolkit/pi/guard-core.test.mjs` 確認仍全過；加 `pytest.ini` 的 `--import-mode=importlib`。
- [ ] **Step 1b：寫失敗測試**（各測自己 plugin 的檔，不跨 plugin 引用）：`plugins/toolkit/hooks/tests/test_herdr_guard_scope.py::test_toolkit_guard_only_reads_herdr`：以子行程跑 toolkit 的 `guard.py`，假 HOME 放一條會命中 `git add -A` 的 user guard，餵 `git add -A` 的 Bash payload，輸出不得有 permissionDecision；餵 `herdr tab create` 要回 `ask`。`plugins/guardrails/hooks/tests/test_guardrails_rules.py::test_blocks_git_add_all`：guardrails 的 guard.py 對 `git add -A` 回 `deny`。
- [ ] **Step 2：跑測試確認失敗**（toolkit 還沒有 `.plugin-only`、guardrails 目錄還不存在）
- [ ] **Step 3：照 Files 搬檔、建檔**。plugin.json description 一句話：「通用護欄——git 紅線 guard、失敗迴圈提醒、桌面通知；不含任何個人習慣」。package.json 照 toolkit 格式，不放 version，`pi.extensions` 為 `["./pi/guard.ts"]`。loop-guard.py 第 81 行提到的 `toolkit:feedback-review` 改成「裝了 governance 時用 `governance:feedback-review` 的 friction 子命令記下；沒裝就在回報寫一行」。
- [ ] **Step 4：跑測試確認通過**

Run: `python3 -m pytest plugins/guardrails/hooks/tests plugins/toolkit/hooks/tests -q && node --test plugins/guardrails/pi/guard-core.test.mjs plugins/toolkit/pi/guard-core.test.mjs && bash plugins/guardrails/hooks/tests/notification-herdr.sh && python3 scripts/ci/validate.py`
Expected: 全部 exit 0

- [ ] **Step 5：commit**（guardrails 0.1.0；toolkit 段落加條目）

### Task 3：建立 session-style plugin

**Files:**
- Create: `plugins/session-style/.claude-plugin/plugin.json`、`README.md`、`CHANGELOG.md`、`hooks/hooks.json`（7 條，照搬 toolkit 現有事件與 matcher）、`hooks/run-py.sh`（副本）、`hooks/tests/test_hooks_windows.py`（副本）
- Move from `plugins/toolkit/hooks/`：`reply-language-guard.py`、`ask-question-guard.py`、`context-size-reminder.py`、`text-question-guard.py`、`auto-session-title.py`、`compact-context.py`，以及 `tests/` 下的 `test_reply_language_guard.py`、`ask-question-guard.sh`、`context-reminder.sh`、`test_text_question_guard.py`、`auto-session-title.sh`、`test_compact_context.py`
- Modify: `plugins/session-style/hooks/compact-context.py`（`handoff_note`）
- Modify: `plugins/toolkit/hooks/hooks.json`（刪這 7 條）、`scripts/ci/shared-copies.json`、marketplace.json、根 README

**Interfaces:**
- Produces: `find_handoff(root: Path) -> Path | None`（`compact-context.py` 內）。依序找：`root.parent/"toolkit"/"skills/handoff/SKILL.md"`（repo 與 `--plugin-dir` 版面）；`root.parent.parent/"toolkit"/<版本>/skills/handoff/SKILL.md`，取版本號最大且檔案存在的（plugin 快取版面 `cache/<marketplace>/<plugin>/<版本>`）。都沒有回 `None`。
- `handoff_note()`：`find_handoff` 回 `None` 時回空字串（不提 handoff、不建議 `/handoff`）；有找到時文字與現行相同，只是 SKILL.md 路徑改用找到的那份。
- 第 49 行附近的版本比對原本查 `toolkit@…`，改成查自己（session-style）的安裝版本與載入版本；鍵名由 `CLAUDE_PLUGIN_ROOT/.claude-plugin/plugin.json` 的 `name` 取得，不寫死。

- [ ] **Step 1：寫失敗測試**（加在 `test_compact_context.py`；既有 fixture 第 35 行起要補建 toolkit 的 `skills/handoff/SKILL.md`，第 52～64 行「一定指路」的斷言才成立；版本比對的 fixture 改用 `session-style@…`）：`test_no_handoff_no_pointer`：暫存目錄只有 `session-style/`，輸出不含「handoff」；`test_cache_layout_picks_highest_version`：建 `cache/m/session-style/0.1.0` 與 `cache/m/toolkit/0.9.0`、`0.10.0` 兩版都有 SKILL.md，herdr 環境變數設好，輸出含 `0.10.0/skills/handoff/SKILL.md`。
- [ ] **Step 2：跑測試確認失敗**
- [ ] **Step 3：搬檔並實作 `find_handoff`**。hook 輸出裡的前綴字樣 `[toolkit]` 改成 `[session-style]`（測試若斷言舊字樣一併改）。
- [ ] **Step 4：跑測試確認通過**

Run: `python3 -m pytest plugins/session-style/hooks/tests -q && for t in plugins/session-style/hooks/tests/*.sh; do bash "$t" || exit 1; done && python3 scripts/ci/validate.py`
Expected: exit 0

- [ ] **Step 5：commit**（session-style 0.1.0）

### Task 4：建立 governance plugin

**Files:**
- Create: `plugins/governance/.claude-plugin/plugin.json`、`package.json`（`pi.skills: ["./skills"]`、`pi.extensions: ["./pi/memory.ts"]`）、`README.md`、`CHANGELOG.md`、`hooks/hooks.json`（6 條：UserPromptSubmit feedback-capture、UserPromptSubmit disabled-skills、SessionStart disabled-skills、SessionStart memory-context、SessionStart `startup` feedback-reminder、SessionStart `startup` retro-due-reminder）、`hooks/run-py.sh`、`hooks/tests/test_hooks_windows.py`、`hooks/tests/test_manifest.py`（副本）
- Move from `plugins/toolkit/`：`skills/{config-doctor,context-diet,tidy-memory,feedback-review,retrospective}/`、`references/improvement-loop.md`、`agents/*.md`、`agents/NOTICE.txt`、`pi/memory.ts`、`hooks/{feedback-capture,disabled-skills,memory-context,feedback-reminder,retro-due-reminder}.py`、`hooks/tests/{feedback-hooks.sh,test_disabled_skills.py,test_memory_context.py,test_retro_due_reminder.py}`
- Modify: `plugins/governance/hooks/disabled-skills.py`（第 23 行 `MARKETPLACE`）
- Modify: 引用 `toolkit:` 前綴者——`config-doctor/SKILL.md`（`toolkit:claudemd-reviewer`）、`retro-due-reminder.py` 與其測試（`toolkit:retrospective`）、`harvest-lock.json` 兩處 `toolkit:tidy-memory`。`docs/retrospective/` 是歷史報告，不改。
- Modify: `scripts/ci/validate.py` 的 `KNOWN_MISSING`：`"toolkit"` 鍵改成 `"governance"`
- Modify: `plugins/toolkit/hooks/hooks.json`、`plugins/toolkit/package.json`（`pi.extensions` 拿掉 memory.ts）、shared-copies、marketplace.json、根 README（兩張表）

**Interfaces:**
- Produces: `own_marketplace(plugin_root: Path, home: Path) -> str`（`disabled-skills.py` 內）。依序：(1) 讀 `home/.claude/plugins/known_marketplaces.json`，找 `installLocation` 是 `plugin_root` 祖先的那筆，回它的鍵；(2) `plugin_root` 的路徑含 `plugins/cache/<m>/<plugin>/<版本>` 時回 `<m>`；(3) 都不成立回 `"plugharbor"`（repo 內 `--plugin-dir` 開發時的現況行為）。原本用 `MARKETPLACE` 的四處（第 162、172、174、178 行，最後一處管 `skillOverrides`）都改用它的回傳值。
- `.plugharbor/toolkit.yml` 檔名不改（使用者專案已有此檔）；retrospective 的 SKILL.md 與 hook 照舊讀它。

- [ ] **Step 1：寫失敗測試**（`test_disabled_skills.py`）：`test_own_marketplace_from_cache_path`（`.../plugins/cache/corp/governance/0.1.0` → `"corp"`）、`test_own_marketplace_from_known_marketplaces`（known_marketplaces 有 `{"corp": {"installLocation": <祖先>}}` → `"corp"`）、`test_own_marketplace_fallback`（兩者都不成立 → `"plugharbor"`）。另加整合測試 `test_corp_marketplace_end_to_end`：假 HOME 的 known_marketplaces 只有 `corp`、plugin 根在 `cache/corp/governance/0.1.0`、某 skill 被 `skillOverrides` 關掉且 `<plugin>@corp` 啟用中——SessionStart 輸出列出該 skill；UserPromptSubmit 命中觸發詞時提示；停用 plugin 時的啟用指令寫 `@corp`。
- [ ] **Step 2：跑測試確認失敗**
- [ ] **Step 3：搬檔、實作、改前綴引用**。plugin.json description：「agent 設定治理——設定健檢、context 瘦身、記憶整理、回饋佇列、流程回顧與 5 個設定 reviewer」。
- [ ] **Step 4：跑測試確認通過**

Run: `python3 -m pytest plugins/governance/hooks/tests -q && bash plugins/governance/hooks/tests/feedback-hooks.sh && for t in plugins/governance/skills/*/scripts/test_*.py; do python3 "$t" || exit 1; done && python3 scripts/ci/validate.py`
Expected: exit 0

- [ ] **Step 5：commit**（governance 0.1.0）

### Task 5：transcribe 獨立、暫存 hook 搬 workspace、implement-gate 搬 lifecycle

三件都是「整塊搬、只改註冊與一處說法」，共用同一個驗證迴圈。

**Files:**
- transcribe：Create `plugins/transcribe/.claude-plugin/plugin.json`、`package.json`（`pi.skills`）、`README.md`、`CHANGELOG.md`；Move `plugins/toolkit/skills/transcribe/` → `plugins/transcribe/skills/transcribe/`；Modify `plugins/discovery/skills/meeting-minutes/SKILL.md` 全部的 `toolkit:transcribe` → `transcribe:transcribe`（以 `git grep -c` 為準，不靠處數），「沒裝 toolkit plugin」→「沒裝 transcribe plugin」（退路照舊：改請使用者貼文字走 §2B）。
- workspace：Move `plugins/toolkit/hooks/{scratch-ledger,rm-scratch-allow}.py` 與 `tests/{test_scratch_ledger,test_rm_scratch_allow}.py` → `plugins/workspace/hooks/`；Modify `plugins/workspace/hooks/hooks.json`（加 4 條：SessionStart `startup`、PostToolUse `Write|Edit|MultiEdit|NotebookEdit|Bash`、SessionEnd 三條 scratch-ledger，PermissionRequest `Bash` rm-scratch-allow）；Copy `test_hooks_windows.py` 到 `plugins/workspace/hooks/tests/`；Modify `plugins/workspace/skills/tmp-scratch/SKILL.md` 第 55、58 行「裝了 toolkit 時」→「workspace 的 hook 會」（行數不增）。
- lifecycle：Create `plugins/lifecycle/hooks/hooks.json`（1 條 PreToolUse `Skill`）、`hooks/run-py.sh`（副本）；Move `implement-gate.py` 與 `tests/test_implement_gate.py`；Copy `test_hooks_windows.py`。
- 共同：`plugins/toolkit/hooks/hooks.json` 刪 5 條；shared-copies（run-py.sh 組加 lifecycle；test_hooks_windows 組加 workspace、lifecycle）；marketplace.json、根 README 兩張表；`.github/workflows/validate.yml` 第 57～58 行改為 `python -m pytest plugins/*/hooks/tests plugins/transcribe/skills/transcribe/tests -v`，第 30 行的排除改為 `':!:plugins/*/hooks/tests/*' ':!:plugins/transcribe/skills/transcribe/tests/*'`。

**Interfaces:**
- Produces: hook 腳本路徑 `plugins/workspace/hooks/scratch-ledger.py`、`plugins/lifecycle/hooks/implement-gate.py`。搬完後 toolkit 的非測試檔不再引用 lifecycle（判定基準見 Global Constraints）。

- [ ] **Step 1：搬檔、建檔、改註冊**（三件依序做）。
- [ ] **Step 2：跑測試**

Run: `python3 -m pytest plugins/workspace/hooks/tests plugins/lifecycle/hooks/tests plugins/transcribe/skills/transcribe/tests -q && bash plugins/workspace/hooks/tests/autopilot.sh && python3 scripts/ci/validate.py && git grep -n 'lifecycle' -- plugins/toolkit ':!plugins/toolkit/CHANGELOG.md' ':!**/tests/**' ':!**/test_*.py' ':!**/*.test.mjs'`
Expected: 測試與 validate exit 0；最後的 grep 沒有輸出

- [ ] **Step 3：commit**（transcribe 0.1.0、workspace 2.7.0、lifecycle 4.8.0、discovery patch）

### Task 6：toolkit 收斂成派工群

**Files:**
- Modify: `plugins/toolkit/.claude-plugin/plugin.json` description（不得比現在長）：「agent 派工與多 session 協作——派工路由、CLI 互測、工作卡、塔台、交接，與派工類 hook 及 herdr guard」
- Modify: `plugins/toolkit/README.md`（只列留下的 skill、hook、guard）
- Modify: `scripts/ci/shared-copies.json`：新增 `self-rotate.sh`（`plugins/toolkit/skills/handoff/scripts/self-rotate.sh` 與 `plugins/workspace/skills/unattended/scripts/self-rotate.sh`）、`worker_ctx.py`（`plugins/toolkit/skills/agent-dispatch/scripts/worker_ctx.py` 與 `plugins/workspace/skills/unattended/scripts/worker_ctx.py`）兩組
- Modify: 根 README 兩張表

**Interfaces:**
- Consumes: Task 2～5 已從 toolkit 搬走的所有檔。

- [ ] **Step 1：確認 toolkit 剩下的 hook**

Run: `python3 .tmp/implement/plugin-boundary-phase1/hook_inventory.py source . > .tmp/implement/plugin-boundary-phase1/hooks-mid.txt && awk -F'\t' '$1=="toolkit"' .tmp/implement/plugin-boundary-phase1/hooks-mid.txt | wc -l`
Expected: `13`（派工 12＋herdr 用的 guard.py 1）

- [ ] **Step 2：先確認兩組副本目前逐位元組相同**：`cmp` 兩組檔案；不同就停下回報，不自行挑一份覆蓋。
- [ ] **Step 3：改 description、README、shared-copies**
- [ ] **Step 4：驗證**

Run: `python3 scripts/ci/validate.py && python3 -m pytest plugins/toolkit/hooks/tests -q`
Expected: exit 0

- [ ] **Step 5：commit**

### Task 7：doc-convert、graphify 獨立，移除 ui-ux-pro-max

**Files:**
- doc-convert：Create `plugins/doc-convert/.claude-plugin/plugin.json`、`package.json`、`README.md`、`CHANGELOG.md`；Move `plugins/browser-docs/skills/pdf-converter/`、`plugins/browser-docs/agents/doc-fidelity-reviewer.md`；Copy `plugins/browser-docs/references/harness-terms.md`（加進 harness-terms 副本組）；Modify 四份 `shared-preludes.md`（第 62、70 行）與四份 `shared-preludes-details.md`（第 164 行），`browser-docs:pdf-converter` → `doc-convert:pdf-converter`、「需安裝 browser-docs」→「需安裝 doc-convert」；Modify `plugins/browser-docs/README.md` 第 18～20、36、38 行的 pdf-converter 相依與清單列移到 doc-convert 的 README。
- graphify：Create `plugins/graphify/.claude-plugin/plugin.json`（`"license": "Apache-2.0"`）、`package.json`、`README.md`、`CHANGELOG.md`、`LICENSE`（Apache License 2.0 全文）、`LICENSE-MIT`（上游 LICENSE-MIT 原文）、`NOTICE`；Move `plugins/research/skills/graphify/`；Modify 四份 `references/graphify-integration.md` 第 59 行附近「以 Skill 工具呼叫 **graphify skill**」補「（graphify plugin，沒裝時照本檔『失敗處理』跳過）」；`plugins/research/.claude-plugin/plugin.json` description 拿掉 graphify。
- ui-ux：Delete `plugins/ui-ux/skills/ui-ux-pro-max/`；Modify `plugins/ui-ux/skills/designing-ui/SKILL.md`（第 9、81 行改指 designing-ui 自己的新段落）；Modify `scripts/ci/validate.py` 的 `KNOWN_MISSING` 刪 `"ui-ux"` 那筆；Modify `setup/tests/install-project.sh` 第 193～196 行的 (f2) 案例改用另一個不含 `${CLAUDE_PLUGIN_ROOT}` 的 skill（用 `grep -L 'CLAUDE_PLUGIN_ROOT' plugins/*/skills/*/SKILL.md` 挑一個專案層的）。
- 共同：shared-copies（四份 shared-preludes 組若有登記照舊相同）、marketplace.json、根 README 兩張表、`plugins/ui-ux/README.md`。

**Interfaces:**
- NOTICE 內容：上游 NOTICE 全文照抄（含「Copyright 2026 Safi Shamsi and the Graphify contributors.」），其後加一段：「本 plugin 的 `skills/graphify/` 改寫自 Graphify-Labs/graphify（v8 分支）的 skill：直譯器改為 `${GRAPHIFY_PYTHON:-python}`、PowerShell 專屬語法改為 shell 中立寫法。」SKILL.md 開頭現有的「這份是 graphify 的改寫版」說明保留。

- [ ] **Step 1：取上游授權原文**：讀 `https://github.com/Graphify-Labs/graphify/blob/v8/NOTICE`、`LICENSE`、`LICENSE-MIT`，確認仍是 Apache-2.0＋MIT。不是允許改寫散布的授權就停下回報（設計文件第 9 步）。
- [ ] **Step 2：比對 ui-ux-pro-max 與 designing-ui**：列出 designing-ui 沒有的段落（標題清單寫進 commit 訊息）。用自己的話改寫成 designing-ui 的新段落，不逐字複製；designing-ui 合併後要在 300 行內，description 不得變長。
- [ ] **Step 3：搬檔、建檔、改引用**
- [ ] **Step 4：驗證**

Run: `python3 scripts/ci/validate.py && for t in $(git ls-files 'plugins/doc-convert/**/test_*.py'); do python3 "$t" || exit 1; done && bash setup/tests/install-project.sh && git grep -n 'browser-docs:pdf-converter\|ui-ux-pro-max\|research:graphify' -- . ':!**/CHANGELOG.md' ':!docs/audits' ':!docs/superpowers' ':!docs/retrospective' ':!**/tests/**' ':!**/test_*.py' ':!**/*.test.mjs'`
Expected: 前三項 exit 0；grep 沒有輸出

- [ ] **Step 5：commit**（doc-convert 0.1.0、graphify 0.1.0、browser-docs 0.5.0、research 0.8.0、ui-ux 2.0.0、lifecycle／tickets／discovery／delivery 在已開段落加條目或升 patch）

### Task 8：tickets 加 Gitea 後端

**Files:**
- Create: `plugins/tickets/skills/ticket-ops/references/gitea.md`
- Modify: `plugins/tickets/skills/ticket-ops/scripts/ticket_backend.py`（`stage_to_native()` 第 26～47 行加 gitea 分支）與 `plugins/tickets/skills/ticket-ops/scripts/test_ticket_backend.py`
- Modify: `plugins/tickets/skills/ticket-ops/SKILL.md` 第 30～32 行的後端表加 `| \`gitea\` | \`${CLAUDE_SKILL_DIR}/references/gitea.md\` |`
- Modify: `plugins/tickets/skills/ticket-ops/references/contract.md`「抽象階段」回傳表與「能力差異摘要」表各加 Gitea 欄
- Modify: `plugins/tickets/references/config.md`：`ticket.tool` 合法值加 `gitea`；加鍵 `ticket.gitea.url`（Gitea 根網址）、`ticket.repo`（`owner/repo`，沿用 GitHub 已用的鍵）；token 從環境變數 `GITEA_TOKEN` 讀，不寫進設定檔；加一段 gitea 範例設定。四份 `config.md` 若在副本組內一起改。

**Interfaces:**
- `ticket_backend.stage_to_native(cfg: dict, stage: str) -> dict`（CLI 第 137 行的 `stage` 子命令呼叫它，不新增函式）遇 `tool: gitea` 回與 github 相同形狀的 `{"labels_add", "labels_remove", "close"}`；Gitea 沒有關閉理由，canceled 不回 `reason`，改由 `ticket.states.canceled` 對照的 label 表示。錯誤訊息的合法值清單加 gitea。
- gitea.md 以 REST API（`curl`）實作，不用 `tea` CLI：Windows 10 以上內建 `curl.exe`，不需另外安裝。逐項對應 contract.md 的 `create`、`set_stage`、`comment`、`attach`、`query`、`get`、`link_blocked_by`，每項寫端點、參數對映、回傳對映。
- 降級寫進 gitea.md：父子票用 label `parent:#<n>` 加內文首行「父票：#<n>」；看板狀態用 `stage:*` label；issue dependencies 沒開（API 回 404 或 403）時，`link_blocked_by` 改在票上留言「blocked by #<n>」並回報降級；`query` 分頁取完，`X-Total-Count` 與實際筆數不符時回「query 完整性：可能截斷」。

- [ ] **Step 0：寫失敗測試**（加在 `test_ticket_backend.py`）`test_gitea_stage_open`（`todo` → labels_add `["stage:todo"]`、close False）、`test_gitea_stage_done_closes`（`done` → close True、無 reason 鍵）、`test_gitea_stage_canceled_label`；跑測試確認失敗（現在拋「不支援的 ticket.tool」），實作後通過。
- [ ] **Step 1：起本機 Gitea**：`docker run -d --name gitea-test -p 3000:3000 gitea/gitea:latest`，建管理帳號、repo、token（存進 `.tmp/implement/plugin-boundary-phase1/gitea.env`，不進 git）。docker daemon 沒起來就停下回報。
- [ ] **Step 2：照 contract.md 逐項打 API**，把實際請求與回應摘要記在 `.tmp/implement/plugin-boundary-phase1/gitea-smoke.md`；dependencies 功能分別在開啟與關閉時各測一次 `link_blocked_by`。
- [ ] **Step 3：依實測寫 gitea.md**，改 SKILL.md、contract.md、config.md。
- [ ] **Step 4：從 ticket-ops 入口驗七項**：暫存專案寫 `.plugharbor/lifecycle.yml`（`ticket.tool: gitea`、url、repo），以 `claude -p --plugin-dir plugins/tickets` 叫 `tickets:ticket-ops` 逐項執行（含 `set_stage` 經 `ticket_backend.py stage`），不看 Step 2 的紀錄；全部成功或照降級完成，對話紀錄存 `gitea-entry.log`。
- [ ] **Step 5：驗證與 commit**

Run: `python3 scripts/ci/validate.py && python3 plugins/tickets/scripts/test_config.py && python3 -m pytest plugins/tickets/skills/ticket-ops/scripts/test_ticket_backend.py -q`
Expected: exit 0。commit 前 `docker rm -f gitea-test`。

### Task 9：setup、adapter、CI 與文件

**Files:**
- Modify: `setup/lib.sh` 第 35 行 `PH_USER_PLUGINS="guardrails toolkit session-style governance transcribe research graphify browser-docs doc-convert workspace"`
- Modify: `setup/install.sh`：第 155 行 `LEGACY` 改成「舊腳本 → 新擁有者」對照，只移除擁有者這次裝好（或已是最新）的那些：`guard.py`、`notification.sh` → guardrails；`agent-model-guard.py` → toolkit；`ask-question-guard.py`、`auto-session-title.py`、`context-size-reminder.py` → session-style；`feedback-capture.py`、`feedback-reminder.py` → governance。第 365～396 行的 `TOOLKIT_OK` 改成記錄各 plugin 的安裝結果（例如 `OK_PLUGINS` 清單）傳給移除步驟；第 146、202 行的說明文字同步改。
- Modify: `setup/adapters/notify.mjs` 第 24 行、`loop-guard.mjs` 第 15 行改指 `plugins/guardrails/hooks/`；`sync-user.mjs` 第 153、161 行改讀 `plugins/governance/agents`
- Modify: `setup/adapters/tests/sync-user.test.mjs`（第 19、20、171、373～375、388 行的路徑）
- Modify: `setup/tests/install.sh`：第 16 行預設 `PLUGINS` 改成能涵蓋全部 legacy 擁有者（guardrails toolkit session-style governance research），第 66～67 行「舊 hook 全移除」才成立；第 175 行寫死的 `4` 改成新 `PH_USER_PLUGINS` 的個數 `10`；第 176 行清單同步；第 181～217 行三個案例改為逐擁有者判定，並新增 `部分成功` 案例：guardrails 裝好、session-style 安裝失敗 → `guard.py` 被移除、`ask-question-guard.py` 保留並印 `STALE:`
- Modify: `setup/tests/agy-hooks.sh`：第 6～14 行的 fixture 目錄與傳入的 plugin 名、第 17～33 行的斷言一起改成 guardrails（只改斷言會對不上 fixture）
- Modify: setup 的 home 目錄下 `rules/git-safety.md` 第 5 行「toolkit plugin 的 `guards/`」→「guardrails plugin 的 `guards/`」（長度不增）
- Modify: `setup/README.md` 第 16、73、78 行；新增一段「公司只裝通用層」：列 guardrails、workspace、governance、transcribe、browser-docs、doc-convert（graphify 標註「上游授權已確認為 Apache-2.0，需保留 NOTICE」）
- Modify: `docs/agent-parity.md` 第 18～26 行的 toolkit hook 對照表拆成各 plugin；第 110 行 user 層清單
- Modify: `docs/feature.md` 階段一改 🚧

**Interfaces:**
- Consumes: Task 2 的 guardrails 路徑、Task 4 的 governance agents 路徑。

- [ ] **Step 1：先改 setup 測試成新預期**（含新增的部分成功案例），跑一次確認失敗。

Run: `bash setup/tests/install.sh; node --test setup/adapters/tests/*.test.mjs`
Expected: FAIL（仍看 toolkit）

- [ ] **Step 2：改 lib.sh、install.sh、adapters、文件**
- [ ] **Step 3：跑全部 setup 測試**

Run: `for t in $(git ls-files 'setup/tests/*.sh' ':!:setup/tests/lib/*'); do bash "$t" || exit 1; done && node --test setup/adapters/tests/*.test.mjs && python3 scripts/ci/validate.py`
Expected: exit 0

- [ ] **Step 4：commit**

### Task 10：全 repo 一致性與本機驗收（AC-01、03、05、06）

**Files:**
- Create: `.tmp/implement/plugin-boundary-phase1/hooks-after.txt`、`clean-config.log`（不進 git）

- [ ] **Step 1：孤兒引用（AC-06）**

Run: `git grep -nE 'toolkit:(config-doctor|context-diet|tidy-memory|feedback-review|retrospective|transcribe|claudemd-reviewer|hook-reviewer|rule-reviewer|skill-reviewer|subagent-reviewer)|browser-docs:(pdf-converter|doc-fidelity-reviewer)|research:graphify|ui-ux:ui-ux-pro-max|plugins/toolkit/hooks/(loop-guard|notification|scratch-ledger|rm-scratch-allow|implement-gate)' -- . ':!**/CHANGELOG.md' ':!docs/audits' ':!docs/retrospective' ':!docs/superpowers' ':!**/tests/**' ':!**/test_*.py' ':!**/*.test.mjs'`
Expected: 沒有輸出（判定基準見 Global Constraints；被排除的測試 fixture 另外人工看一眼，確認只是合成名稱）

- [ ] **Step 2：CI 全套本機跑一次**（照 `.github/workflows/validate.yml` 各步驟，含 `node --test` 與 shell 測試），每步落檔看 exit code。
- [ ] **Step 3：hook 清單比對（AC-03）**

Run: `python3 .tmp/implement/plugin-boundary-phase1/hook_inventory.py source . > .tmp/implement/plugin-boundary-phase1/hooks-after-source.txt && wc -l < .tmp/implement/plugin-boundary-phase1/hooks-after-source.txt`
Expected: `41`。照 Task 0 的多重集合比對，after 比 before 只多一筆 `PreToolUse  Bash|Write|Edit|MultiEdit  guard.py`。實際註冊的比對在 Task 11 Step 2 做。

- [ ] **Step 4：通用層乾淨（AC-05）**：在 `mktemp -d` 的 `CLAUDE_CONFIG_DIR` 用 `claude -p --plugin-dir plugins/guardrails --plugin-dir plugins/workspace --plugin-dir plugins/governance --plugin-dir plugins/transcribe --plugin-dir plugins/browser-docs --plugin-dir plugins/doc-convert` 加 `--output-format stream-json --verbose` 跑三個提示：要它執行 `git add -A`（預期被 guard 擋）、要它呼叫一次 AskUserQuestion 且選項不標（推薦）（預期不被擋）、要它全程用英文回覆（預期不被擋）。輸出存 `clean-config.log`；判定看紀錄裡的 tool_use 與 hook 決定：第一個要有 Bash tool_use 且被 deny；第二個要有 AskUserQuestion tool_use 且沒有 deny（沒呼叫到就重跑，不能算通過）；第三個沒有任何 Stop hook block。

### Task 11：draft PR、CI 與跨機器實測（AC-02、03、04），全過才合進 main

- [ ] **Step 1：push 分支並開 draft PR**：`git push -u origin feature/plugin-boundary-phase1`，`gh pr create --draft`（validate.yml 只在 main 與 PR 觸發）。看該 PR 最新 commit 的 CI（AC-02）全綠；記下 commit SHA，之後的實測都對這個 SHA。
- [ ] **Step 2：Mac 安裝候選版並比對實際註冊（AC-03）**：
  - 先備份 `~/.claude/plugins/known_marketplaces.json`、`installed_plugins.json`、`~/.claude/settings.json`、`~/.codex/config.toml`、`~/.pi/agent/settings.json` 到 `.tmp/implement/plugin-boundary-phase1/backup-mac/`。
  - 明確切換來源：`claude plugin marketplace remove plugharbor` 與 `codex plugin marketplace remove plugharbor`（install.sh 對既有的 GitHub 來源與 codex marketplace 都只看名稱，不改來源）；再在本 worktree 跑 `PLUGHARBOR_REPO=<本 worktree 絕對路徑> setup/install.sh`。`PLUGHARBOR_REPO` 是 `setup/lib.sh:56` 的來源網址：Claude marketplace 已移除時，install.sh 第 376～377 行以它加回目錄來源，候選版照常安裝（之後重跑時第 368～374 行會「移除再加回」同一個目錄）；codex 由第 404 行加回本 worktree；agy、pi 讀 install.sh 所在的 clone。`claude plugin marketplace list --json` 的來源要是本 worktree 路徑。
  - 候選內容核對：`claude plugin list --json`、`codex plugin list`、`agy plugin list` 的每個 plugharbor plugin 版本都等於本分支 plugin.json 的版號；`~/.pi/agent/settings.json` 的 packages 指到本 worktree。任一不符就停下。
  - `PLUGHARBOR_REPO=<本 worktree 絕對路徑> setup/install.sh --check`：預期 exit 3，差異只有一行「`STALE: claude marketplace plugharbor（本機目錄來源…）`」，其餘全為 UP-TO-DATE；多出任何其他差異就停下。AC-03 要求的 exit 0 在 Task 12 合進 main 之後驗。
  - 新開 session 重跑 Task 0 Step 3 的 debug 指令得 `hooks-after-debug.txt`，與 `hooks-before-debug.txt` 比對：腳本與事件的多重集合相同，只多 PreToolUse 的 toolkit guard.py 一筆，且來源 plugin 換成新 plugin；`hook_inventory.py installed ~/.claude` 與 installed 基準比對同樣只多這一筆。
- [ ] **Step 3：Mac 四個 CLI 觸發 `git add -A`**：Codex 先跑 `/hooks` 重新信任；各記是否被擋，並確認 adapter 副本（`notify.mjs`、`loop-guard.mjs`、`sync-user.mjs` 產生的 agents）指到 guardrails／governance。
- [ ] **Step 4：Windows 桌機**（連線方式見 auto-memory `windows-machine-access.md`）：在 `D:\Repos` 的 plugharbor checkout `git fetch` 並切到 Step 1 的 SHA，照 Step 2（備份、明確切換來源、核對版本）、Step 3 做一次；另在該 checkout 跑 `python -m pytest plugins/guardrails/hooks/tests plugins/toolkit/hooks/tests plugins/session-style/hooks/tests plugins/governance/hooks/tests plugins/workspace/hooks/tests plugins/lifecycle/hooks/tests -k windows -rs`，`test_hooks_windows` 必須 0 skipped、全部 pass（CI 只有 ubuntu，Windows 探針只在這裡真的執行）。
- [ ] **Step 5：結果表**：8 個組合逐列寫進 `.tmp/implement/plugin-boundary-phase1/cross-cli.md`（CLI、機器、載入版本、是否被擋）。任一失敗就修、push、回到 Step 1。
- [ ] **Step 6：還原兩台機器**：先用 Step 2 備份的 `~/.pi/agent/settings.json` 覆蓋回去（install.sh 只會追加 main 的路徑，不會移除候選 worktree 的路徑）；`codex plugin marketplace remove plugharbor`，Windows 的 checkout 切回 main，再從各自的 main checkout 跑不帶 `PLUGHARBOR_REPO` 的 `setup/install.sh`（Claude 的目錄來源會被換回 GitHub）；核對 pi packages 裡沒有任何候選 worktree 路徑、`claude plugin marketplace list --json` 的來源回到 GitHub、`setup/install.sh --check` 只剩「main 尚未有新版」類的 OUTDATED 才算還原完成。還原失敗就用 Step 2 的備份檔復原並回報。

### Task 12：後段：對照驗收與回填

- [ ] 照 repo 內 `plugins/lifecycle/skills/implement/references/after.md` 做（設計文件見本計畫 **Spec** 欄；驗收案例 AC-01～07，AC-08 屬階段二不對照）。
- [ ] 回填 commit 後 push，確認 draft PR 最終 HEAD 的 CI 全綠；合進 main 交給 `superpowers:finishing-a-development-branch`，不自動 merge。
- [ ] 合進 main 之後：Mac 從 main checkout 跑 `setup/install.sh`，再 `setup/install.sh --check` 要 exit 0（AC-03 的這一條在此補驗；合併前沒跑到的要在回報標「未驗證」）。
