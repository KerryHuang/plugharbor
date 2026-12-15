# harbor-bot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 Orca 建一個 plugharbor 專屬維護 bot。確定性的 precheck 決定要不要叫醒 AI；白名單內的小修自動推上 main，大改走 PR；bot 不綁單一 CLI。

**Architecture:**
- `scripts/bot/precheck.py`：跑不需要 AI 的檢查，輸出 findings JSON。用 exit code 告訴 Orca 要不要叫醒 agent。
- `scripts/bot/autofix.py`：只修白名單內的項目。push 前要過關卡，過不了就降級為 PR。
- `docs/bot/runbook.md`：給任何 CLI 照做的流程。
- Orca bot 加上兩條 automation，負責排程。

**Tech Stack:** Python 3.12＋標準函式庫（CI 用 3.12），unittest；`gh`、`git`、`orca` CLI；`node`（route.mjs）。

**Spec:** `docs/superpowers/specs/2026-12-15-harbor-bot-design.md`

## Global Constraints

- precheck 的 exit code：
  - 有 findings → `0`，Orca 叫醒 agent。
  - 沒有 findings → `3`，stdout 印 `NO_FINDINGS`，Orca 跳過。
  - 腳本崩潰 → 寫成 `precheck-error` finding，exit `0`，叫醒 agent 回報。
- 只用標準函式庫；網路呼叫都要可以注入（測試不連網）。
- 檔案讀寫一律 `encoding="utf-8"`；腳本開頭 `sys.stdout.reconfigure(encoding="utf-8")`（Windows 的 cp950 坑）。
- 小修直接 push main 前的三道硬關卡，任何一關沒過就降級為 PR：
  - `python scripts/ci/validate.py` exit 0（含外洩樣式檢查）
  - `git diff --cached --name-only` 只含白名單路徑
  - 不碰 `skills/`、`agents/`、`hooks/` 的內容
- 一次最多開 3 個 PR；同主題已有開著的 bot PR，就留言更新，不另開。PR 一律加 label `harbor-bot`。
- 過時判定門檻：90 天沒被叫用（只列候選，刪除走 PR）。
- bot 工作目錄是 `../plugharbor-bot`（主 repo 同層的 worktree），大改另開 `../plugharbor-bot-<YYYYMMDD>`。
- research 的 skill 只能讀 `plugins/research/skills/<skill>/SKILL.md` 照做，不啟用 plugin。
- herdr 沒裝的機器，對照表標「本機無 herdr，沿用上次結果」，不寫成通過。
- 公開 repo：報告與 state 檔不得含個人絕對路徑或 email（validate.py 的黑名單會擋）。

## Review Focus

1. 網路斷線，或 skills.sh／GitHub 回錯誤：外部排行檢查要產生 `precheck-error` finding，不能當成「沒有新進榜」。
2. 第一次執行，還沒有 state 快照：只寫入基準快照，不把整份排行都當成新進榜。
3. `harvest-lock.json` 不存在或是空的：視為沒有已採納項目，不報錯。harvest.py 回傳 exit 3（連不到上游）時，要分辨是「有變動」還是「連不到」。
4. 版號不一致，但 CHANGELOG 沒有該版號：不算小修，要降級為 finding 交給 agent。
5. bot worktree 有未提交的殘留（上一輪中斷）：autofix 拒絕動手，產生 finding，不要 stash 或覆蓋。

---

### Task 1: precheck 骨架與 exit code 契約

**Files:**
- Create: `scripts/bot/precheck.py`
- Create: `scripts/bot/test_precheck.py`
- Modify: `.github/workflows/validate.yml`（「Plugin 腳本測試」步驟的 `git ls-files` 加上 `'scripts/bot/test_*.py'`）

**Interfaces:**
- Produces:
  - `Finding = dict`，鍵：`id: str`、`kind: str`、`severity: "high"|"medium"|"low"`、`detail: str`、`autofix: bool`
  - `run_checks(mode: str, checks: list[Callable[[], list[Finding]]]) -> list[Finding]`：每個 check 各自 try；有例外就轉成 `{"kind": "precheck-error", "severity": "high", "autofix": False, "detail": "<check 名>: <例外>"}`
  - `main(argv: list[str]) -> int`：參數 `--mode weekly|monthly`、`--out <path>`、`--repo <path>`（預設 cwd）
    - 寫出 `{"mode", "generated": ISO 時間, "findings": [...]}`
    - findings 非空時回傳 `0`，否則印 `NO_FINDINGS` 並回傳 `3`
  - `check_validate(repo: Path, run=subprocess.run) -> list[Finding]`：`validate.py` exit 非 0 時，產生 `kind="validate-fail"`、`severity="high"`、`autofix=True`，detail 取 stdout 末 20 行
  - `check_ci(run=subprocess.run) -> list[Finding]`：`gh run list --branch main --workflow validate.yml --limit 1 --json conclusion`；結論是 `failure` 時產生 `kind="ci-red"`、`severity="high"`、`autofix=False`
  - `check_monthly_due(mode: str) -> list[Finding]`：`mode == "monthly"` 時固定回傳一筆 `kind="monthly-healthcheck"`、`severity="medium"`

- [ ] **Step 1：寫失敗測試**（unittest；subprocess 用 fake `run` 注入）
  - `test_empty_findings_exit_3_and_prints_marker`：所有 check 都回 `[]` → `main` 回傳 `3`，stdout 含 `NO_FINDINGS`，out 檔的 `findings == []`
  - `test_findings_exit_0`：一個 check 回一筆 → 回傳 `0`
  - `test_crashing_check_becomes_precheck_error`：check 丟 `RuntimeError("boom")` → 回傳 `0`，findings 有一筆 `kind == "precheck-error"`，detail 含 `boom`
  - `test_validate_fail_is_autofix`：fake run 回 returncode 1 → 一筆 `validate-fail`，`autofix is True`
  - `test_ci_red`：fake run stdout `[{"conclusion":"failure"}]` → 一筆 `ci-red`；`success` → `[]`
  - `test_monthly_always_has_finding`：`check_monthly_due("monthly")` 長度 1；`weekly` 長度 0
- [ ] **Step 2：** 跑 `python scripts/bot/test_precheck.py`，預期 FAIL（模組不存在）
- [ ] **Step 3：** 實作上述介面；`main` 依 mode 組 check 清單，週與月都跑 validate、ci、monthly_due，Task 2 的 check 之後加進來
- [ ] **Step 4：** 跑 `python scripts/bot/test_precheck.py`，預期全部 PASS；再跑 `python scripts/ci/validate.py`，預期 exit 0
- [ ] **Step 5：** 逐檔 `git add` 三個檔案，commit `feat(bot): precheck 骨架與 exit code 契約`

### Task 2: 週檢查——鎖定檔、CLI 版本、外部排行

**Files:**
- Modify: `scripts/bot/precheck.py`
- Modify: `scripts/bot/test_precheck.py`
- Create: `docs/bot/state/.gitkeep`
- Modify: `.gitignore`（加上 `docs/bot/state/findings.json`；那是每次執行的中間產物，不進版控）

**Interfaces:**
- Consumes：Task 1 的 `Finding`、`run_checks`
- Produces：
  - `check_lock(repo: Path, run=subprocess.run) -> list[Finding]`
    - `harvest-lock.json` 不存在，或內容是 `[]`／`{}` → `[]`
    - 否則跑 `python plugins/research/skills/plugin-harvest/scripts/harvest.py lock check harvest-lock.json`：
      - exit 0 → `[]`
      - exit 3 且 stdout 有非 `SAME` 行 → 每行一筆 `kind="lock-changed"`、`severity="medium"`
      - exit 3 但沒有可辨識的變動行（連不到）→ 一筆 `precheck-error`
  - `check_cli_versions(state: Path, probe: Callable[[str], str|None]) -> list[Finding]`
    - 依序探測 `claude codex agy pi herdr orca` 的 `--version`，`None` 代表沒裝
    - 與 `state/cli-versions.json` 比對：有升級的每個 CLI 一筆 `kind="cli-upgraded"`、`severity="low"`
    - 之後寫回新快照；第一次執行（沒有快照）只寫入，不產生 finding
  - `check_external(state: Path, fetch: Callable[[], list[dict]]) -> list[Finding]`
    - `fetch` 回傳 `[{"key": "<owner/repo 或 skill id>", "source": "skills.sh"|"github", "score": int}]`
    - 與 `state/external-rank.json` 的 key 集合比對：新 key 每個一筆 `kind="external-new"`、`severity="low"`，detail 寫 key 與 source
    - 寫回新快照；第一次執行只寫入
    - `fetch` 丟例外時交給 `run_checks` 轉成 `precheck-error`，不可吞掉
  - `default_fetch() -> list[dict]`
    - 合併兩個來源，各取前 30 名：
      - `https://skills.sh/api/search?q=claude%20code%20plugin`（urllib，逾時 20 秒）
      - `gh search repos "claude code plugin" --sort stars --limit 30 --json fullName,stargazersCount`
    - 兩邊都失敗才丟例外；只有一邊失敗時，就回傳另一邊的結果，並在 key 清單外附上 `{"key": "__partial__", ...}`，由 check 轉成一筆 `precheck-error`（severity `low`）

- [ ] **Step 1：寫失敗測試**（用 `tempfile` 做 repo／state；fake run／probe／fetch）
  - `test_lock_missing_is_empty`
  - `test_lock_changed_lines`：fake stdout `"SAME a\nCHANGED b\n"`、exit 3 → 只有一筆 `lock-changed`，detail 含 `b`
  - `test_lock_unreachable_is_error`：exit 3、stdout 空 → 一筆 `precheck-error`
  - `test_cli_first_run_writes_baseline_only`：沒有快照 → `[]`，快照檔存在
  - `test_cli_upgrade_detected`：快照 `{"codex": "0.177.4"}`，probe 回 `"0.178.0"` → 一筆 `cli-upgraded`
  - `test_cli_missing_tool_not_upgrade`：probe 對 herdr 回 `None`，快照也是 `None` → `[]`
  - `test_external_first_run_baseline`、`test_external_new_key`、`test_external_fetch_raises_propagates`（直接呼叫 check 會丟例外；經 `run_checks` 會變成 `precheck-error`）
  - `test_external_partial_marks_error`：fetch 回傳含 `__partial__` → 有一筆 `precheck-error`，severity `low`，`__partial__` 不寫進快照
- [ ] **Step 2：** 跑 `python scripts/bot/test_precheck.py`，預期新測試 FAIL
- [ ] **Step 3：** 實作上述介面，掛進 weekly 與 monthly 兩個 mode 的 check 清單；state 目錄預設 `docs/bot/state/`
- [ ] **Step 4：** 跑測試全部 PASS；在本機實跑 `python scripts/bot/precheck.py --mode weekly --out <scratchpad>/f.json`，第一次預期 exit 3（只寫基準）或 exit 0（有既有問題），並人工檢查 JSON 合理
- [ ] **Step 5：** 確認第一次實跑寫出的快照檔不含個人路徑（`python scripts/ci/validate.py` exit 0）；commit `feat(bot): precheck 週檢查（鎖定檔、CLI 版本、外部排行）`，快照基準一起 commit

### Task 3: autofix 白名單與 push 關卡

**Files:**
- Create: `scripts/bot/autofix.py`
- Create: `scripts/bot/test_autofix.py`

**Interfaces:**
- Consumes：findings JSON（Task 1 格式），只處理 `autofix: true` 的項目
- Produces：
  - `fix_versions(repo: Path) -> list[str]`
    - 以 `plugins/<p>/.claude-plugin/plugin.json` 的版號為準
    - 只有在該 plugin 的 `CHANGELOG.md` 已經有 `## [<版號>]` 時，才同步 `.claude-plugin/marketplace.json` 與根 `README.md` 的版本欄
    - 回傳改過的檔案路徑；CHANGELOG 沒有該版號的跳過
  - `fix_readme_lists(repo: Path) -> list[str]`：只處理根 README「skills 與 agents」表**漏列**的情況；多列或描述不同都不改
  - `fix_broken_refs(repo: Path) -> list[str]`：只有在 `git log --diff-filter=R` 能唯一對應出改名後的路徑時，才改寫引用
  - `gate(repo: Path, changed: list[str], run=subprocess.run) -> tuple[bool, str]`
    - `changed` 每項都要落在白名單：`.claude-plugin/marketplace.json`、`README.md`、`plugins/*/README.md`、`plugins/*/.claude-plugin/plugin.json`、`docs/agent-parity.md`、`docs/bot/**`
    - 任何路徑含 `/skills/`、`/agents/`、`/hooks/` → `False`
    - `validate.py` 要 exit 0
    - 回傳 `(通過與否, 理由)`
  - `main(argv) -> int`：參數 `--findings <json> --repo <path> [--push]`
    - 開工前 `git status --porcelain` 非空 → 印理由並回傳 `4`，不動手
    - 依序跑三個 fix，再跑 gate
    - gate 通過且有 `--push` → 逐檔 `git add`，commit `fix(bot): <摘要>`（含 attribution 行），再 `git push`，回傳 `0`
    - gate 不通過 → `git restore` 還原，印理由，回傳 `5`（runbook 據此改開 PR）

- [ ] **Step 1：寫失敗測試**（`tempfile` 建 git repo 夾具，裡面放兩個 plugin 的最小結構）
  - `test_version_sync_when_changelog_has_it`
  - `test_version_skip_when_changelog_missing`：marketplace.json 維持原樣
  - `test_readme_adds_missing_row_only`
  - `test_gate_rejects_skills_path`：`changed = ["plugins/x/skills/y/SKILL.md"]` → `False`
  - `test_gate_rejects_non_whitelist`：`["scripts/ci/validate.py"]` → `False`
  - `test_gate_requires_validate_pass`：fake run 回 1 → `False`
  - `test_dirty_worktree_returns_4`：夾具留一個未提交檔 → `main` 回 `4`，檔案內容不變
  - `test_gate_fail_restores_and_returns_5`
- [ ] **Step 2：** 跑 `python scripts/bot/test_autofix.py`，預期 FAIL
- [ ] **Step 3：** 實作上述介面
- [ ] **Step 4：** 跑 `python scripts/bot/test_autofix.py`、`python scripts/bot/test_precheck.py`，預期全 PASS；跑 `python scripts/ci/validate.py`，預期 exit 0
- [ ] **Step 5：** commit `feat(bot): autofix 白名單與 push 關卡`

### Task 4: runbook

**Files:**
- Create: `docs/bot/runbook.md`
- Modify: `AGENTS.md`（「內容」那行加 `docs/bot/`；限一行，不讓常駐 context 變胖）

runbook 是給任何 CLI 照做的流程，只用讀檔、shell、git、gh、orca。不寫 Claude 專屬工具名稱，Agent、AskUserQuestion 都不寫進必要步驟。章節依序如下：

1. **開場**：
   - `git -C ../plugharbor-bot pull --rebase`
   - 跑塔台的 `radar`，有人在改同一塊就只回報不動手
   - 讀 findings JSON
2. **選執行者**：
   - `node plugins/agent-ops/skills/agent-dispatch/scripts/route.mjs pick mechanical`（月健檢用 `research`）
   - 第一順位不是自己 → 照 `plugins/agent-ops/skills/agent-dispatch/SKILL.md` 交辦，自己只收結果
   - 額度用盡就換下一個候選
3. **小修**：`python scripts/bot/autofix.py --findings <f> --repo . --push`；回 `5` 就把該項轉成 PR，回 `4` 就回報殘留、停手
4. **依 kind 處理**：
   - `validate-fail`、`ci-red`：診斷後開 PR
   - `lock-changed`、`external-new`：讀 `plugins/research/skills/plugin-harvest/SKILL.md`，對這些 key 跑 `--lean` 產評估卡；值得借的開 PR，沒有起因的寫進 `docs/candidates.md`
   - `cli-upgraded`：記進報告，下次月健檢優先實測
   - `precheck-error`：只回報
5. **月健檢**（`monthly-healthcheck`）：
   - 依序做 spec「每月」的 1–5 項；跨 CLI 實測用 `claude -p`、`codex exec`、`agy`、`pi` 的非互動模式
   - 讀 `plugins/research/skills/ai-radar/SKILL.md` 跑一次月版掃描（回溯 30 天），補週檢只看排行而漏掉的做法
   - 結果寫回 `docs/agent-parity.md`，補 herdr、Orca 欄；本機沒有 herdr 照 Global Constraints 標註
   - 過時候選一律開 PR，不直接刪
6. **PR 規則**：
   - 在 `../plugharbor-bot-<YYYYMMDD>` 開分支
   - 照 AGENTS.md「版號同步」，CHANGELOG 起因寫 `harbor-bot <週|月>檢 <日期>`
   - label `harbor-bot`，上限 3 個
   - 開之前先 `gh pr list --label harbor-bot --state open` 查同主題，有就留言更新
7. **回報**：
   - 報告落檔 `docs/bot/reports/<YYYY-MM-DD>-<weekly|monthly>.md`
   - 週報告只保留最近 8 份，舊的刪掉一起 commit
   - 用 `orca bot reply` 貼摘要：自動修了什麼、開了哪些 PR、哪些項目等下次

- [ ] **Step 1：** 寫 runbook
- [ ] **Step 2：** 驗證：派一個非 Claude 的 CLI 唯讀讀 runbook（照 agent-dispatch 短問答），請它列出「拿到一筆 `external-new` finding 時你會依序跑哪些指令」。回答要與第 4 節一致，不能有需要猜的地方；有落差就修 runbook
- [ ] **Step 3：** 跑 `python scripts/ci/validate.py`，預期 exit 0；commit `docs(bot): harbor-bot runbook`

### Task 5: Orca 上線與實地驗收

**Files:**
- Create: `docs/bot/README.md`（建置指令與重建方式，讓換機器時可以照著重建）

- [ ] **Step 1：** 建 worktree：`git worktree add ../plugharbor-bot main`；確認 `git -C ../plugharbor-bot status -sb` 乾淨
- [ ] **Step 2：** 跑 `orca bot create --offer --name harbor-bot --purpose "維護 plugharbor：每週掃描外部 plugin、每月健檢，小修自動推、大改發 PR" --agent claude --worktree path:<../plugharbor-bot 的絕對路徑>`
  - 👉 使用者在 Orca 卡片上按同意
  - 確認 `orca bot list` 出現 harbor-bot
- [ ] **Step 3：** 建兩條 automation，`--precheck` 指令內的 python 寫絕對路徑：
  - 週：`--trigger weekly --day 1 --time 09:00`
  - 月：`--trigger "0 9 1 * *"`
  - 兩條都要：`--bot harbor-bot --results-to chat --precheck "<python> scripts/bot/precheck.py --mode <weekly|monthly> --out docs/bot/state/findings.json"`
  - prompt：`讀 docs/bot/runbook.md，處理 docs/bot/state/findings.json`
  - 確認 `orca automations list` 出現兩條
- [ ] **Step 4：驗收「無事不叫醒」**：findings 為空時 `orca automations run <週>`；用 `orca automations runs` 確認這次被跳過，沒有開 agent
- [ ] **Step 5：驗收「小修自動推」**：在 `../plugharbor-bot` 刻意製造 README 版本欄不一致（CHANGELOG 已有該版），commit＋push 後觸發週 automation。確認 bot 修好並 push，`gh run list` 的 CI 綠燈
- [ ] **Step 6：驗收「大改發 PR」**：用一筆人工 `external-new` finding 觸發。確認 bot 開了帶 `harbor-bot` label 的 PR，main 沒被 push；驗收後關掉該 PR、刪分支
- [ ] **Step 7：驗收「不綁 Claude」**：`orca automations edit <週> --agent codex` 後重跑 Step 4 的情境（要先製造一筆 finding）。確認 codex 能照 runbook 走完；驗完改回原設定
- [ ] **Step 8：驗收「崩潰不被吞」**：暫時把 `--precheck` 指向不存在的 `--repo` 路徑，觸發一次。確認 agent 被叫醒，並回報 `precheck-error`；驗完復原
- [ ] **Step 9：** 寫 `docs/bot/README.md`（上述指令、驗收結果與日期），`python scripts/ci/validate.py` 通過後 commit `docs(bot): Orca 建置與驗收紀錄`，再 push
