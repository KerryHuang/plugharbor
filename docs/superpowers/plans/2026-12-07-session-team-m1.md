# Session 團隊 M1（名冊與工作卡）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 toolkit 加上跨 repo 的工作卡與名冊：建卡、認領（租約＋存活判斷）、更新、釋放、續約、看板（含 14 天封存）、SessionStart 一行摘要與 `/clear` 接續、被接手提示，塔台航班加 `card` 欄位，`toolkit:team` skill 雛形。

**Architecture:** 核心是 `skills/team/scripts/teamlib.py`（狀態目錄、跨平台檔案鎖、卡的讀寫、名冊快取、租約與存活判斷、持有索引），CLI 是同目錄的 `team.py`。hook 只讀檔、不開子程序：SessionStart 用新的 `team-context.py`；每次工具呼叫與 Stop 的續約、被接手提示併進既有的 `tower-track.py`（不多開一支逐工具的 python hook，避免 Codex 並行 hook 超時，plugharbor#74）。存活查詢（`mux.py alive`）只在 CLI 的 claim／board／roster 用。

**Tech Stack:** Python 3 標準庫（`msvcrt`／`fcntl`）、unittest（skill 腳本測試）、pytest（hook 測試）。

**Spec:** `docs/superpowers/specs/2026-12-07-session-team-design.md`（只做段 M1）

## Global Constraints

- 只用標準庫；toolkit 必須能單獨安裝。沒有 herdr／Herdr.app 時一切照常運作（存活查不到就退回 4 小時規則）。
- 狀態目錄：Windows `%LOCALAPPDATA%\agent-team\`；其他 `$XDG_STATE_HOME/agent-team/`，再退回 `~/.local/state/agent-team/`。測試用環境變數 `AGENT_TEAM_DIR` 覆寫。不進任何 repo。
- 卡 id：`<repo 短名>--<範圍 slug>`，全小寫 ASCII，正規式 `^[a-z0-9][a-z0-9-]*--[a-z0-9][a-z0-9-]*$`。
- 租約 30 分鐘；有 pane id 用 `mux.py alive` 確認不在；沒 pane id（或查不到）的過期門檻是「最後心跳後 4 小時」。
- 卡空缺超過 14 天且收件匣沒有未勾項目，`board` 封存到 `archive/`。
- SessionStart 輸出只有一行（≤120 字），沒有任何卡時不輸出。
- hook 一律 fail-open：任何例外 exit 0 無輸出。
- 所有 CLI 輸出 UTF-8（Windows 預設 cp950）。
- 常駐 context 不變胖：toolkit 全部 skill description 總字數不高於 `39c384e`（1585 字）。新增 team description 的字數從 tower、context-diet 的 description 扣回，觸發詞不刪。
- 不做 M2／M3：route、deliver、send、wake、limits、ledger、threads、範圍提示都不做。

## 檔案

| 檔案 | 責任 |
|---|---|
| Create `plugins/toolkit/skills/team/scripts/teamlib.py` | 狀態目錄、`Lock`、卡解析／序列化、名冊快取、`effective_state`、持有索引、`beat`、`resume_by_pane` |
| Create `plugins/toolkit/skills/team/scripts/team.py` | argparse CLI：`card new/claim/update/release`、`beat`、`roster`、`board`；呼叫塔台與 mux |
| Create `plugins/toolkit/skills/team/scripts/test_team.py` | unittest（CI「Plugin 腳本測試」會跑） |
| Create `plugins/toolkit/skills/team/SKILL.md` | 操作流程（第 1、2、6 節的 M1 部分） |
| Create `plugins/toolkit/hooks/team-context.py` | SessionStart：`/clear` 接續＋一行摘要 |
| Create `plugins/toolkit/hooks/tests/test_team_hooks.py` | hook 測試（pytest） |
| Modify `plugins/toolkit/hooks/tower-track.py` | 加 team 續約與被接手提示；不在 repo、沒有航班時 team 部分照跑 |
| Modify `plugins/toolkit/hooks/hooks.json` | 註冊 `team-context.py`（SessionStart）、`tower-track.py`（Stop） |
| Modify `plugins/toolkit/skills/tower/scripts/tower.py`、`test_tower.py` | `takeoff`／`amend` 加 `--card`；overlaps 與 collisions 帶對方 `card` |
| Modify `plugins/toolkit/hooks/tower-landing.py`、`tower-track.py` 撞檔訊息 | 對方有卡就帶出卡 id |
| Modify docs | tower SKILL.md、toolkit README／CHANGELOG、根 README、版號三處、feature.md |

## 資料格式（各 Task 共用）

**卡檔** `cards/<id>.md`：frontmatter 每行 `鍵: <JSON 值>`（JSON 是 YAML 的子集，人可讀、標準庫可解析），鍵固定：
`id, repo, title, scope{paths,features,tickets,keywords}, status, holder, lease_until, previous, blocked_reason, parent, depth, updated`。
`holder` 為 `null` 或 `{"sid","name","pane","mux","cli","since"}`；`status` ∈ `active|vacant|blocked|done`。
本文固定六節，順序：`## 職責`、`## 已拍板的決定`、`## 排除過的方向`、`## 進度（最後更新 <ISO>）`、`## 下一步`、`## 收件匣`。收件匣未處理數＝該節 `- [ ]` 行數。

**名冊快取** `roster.json`：`{"updated": ISO, "cards": [{id, repo, title, status, holder, lease_until, updated, inbox, blocked_reason}]}`，每次寫入卡後在鎖內由全部卡重建；讀不到就從卡重建（唯讀，不落檔）。卡為準。

**持有索引** `held/<sid>.json`：`{"cards": [id...]}`。續約、被接手提示只讀它，不掃全部卡。

**自己的身分**（`teamlib.me(env, payload=None)`）：`sid` 取 payload `session_id` → `--sid` → `CLAUDE_CODE_SESSION_ID` → `CLAUDE_SESSION_ID` → 有 pane 時 `pane:<mux>:<pane>`；都沒有就報錯要 `--sid`。`pane`／`mux`：`HC_TERMINAL_ID` 有值 → `("hc", 值)`；否則 `HERDR_ENV=1` 且 `HERDR_PANE_ID` → `("herdr", 值)`；否則空。

## Review Focus

1. **中文標題、Windows cp950**：`card new --title 假勤模組` 後 `roster`／`board` 印出正確中文 → Task 3 測試以 `PYTHONIOENCODING` 未設的 subprocess 斷言 stdout 解碼為 UTF-8。
2. **時間欄位壞掉或沒有時區**（手改卡檔）：`lease_until` 是 `""`、亂字或 naive ISO 時視為已過期、naive 當 UTC，不崩潰 → Task 1 測試。
3. **持有索引指到已封存或被刪的卡**：續約與 hook 靜默把它從索引移除、不報例外 → Task 1、Task 5 測試。
4. **狀態目錄不存在或沒權限**：hook fail-open 無輸出；CLI 第一次寫入自動建目錄 → Task 5 測試（目錄不存在時 SessionStart 無輸出）。
5. **同 repo 的不同 worktree**：在 worktree 裡跑 SessionStart，「本 repo」要算到主 checkout 建的卡（比 git common dir，不比路徑字串）→ Task 5 測試。

---

### Task 1: teamlib 核心（鎖、卡、租約、索引）

**Files:**
- Create: `plugins/toolkit/skills/team/scripts/teamlib.py`
- Test: `plugins/toolkit/skills/team/scripts/test_team.py`（`class LibTest`）

**Interfaces:**
- Produces:
  - `LEASE = timedelta(minutes=30)`、`NO_PANE_GRACE = timedelta(hours=4)`、`ARCHIVE_AFTER = timedelta(days=14)`、`SECTIONS = ("職責","已拍板的決定","排除過的方向","進度","下一步","收件匣")`、`ID_RE`
  - `class TeamError(Exception)`：屬性 `kind`（`"held"|"stale"|"done"|"not_holder"|"not_found"|"exists"|"lock_timeout"|"usage"|"corrupt"`）、`data: dict`
  - `state_dir(env=os.environ) -> Path`
  - `class Lock(state: Path, timeout: float)`：context manager，鎖 `state/.lock`；Windows `msvcrt.locking(LK_NBLCK)`、POSIX `fcntl.flock(LOCK_EX|LOCK_NB)`，每 50ms 重試，逾時 `TeamError("lock_timeout")`。逾時秒數預設 10，環境變數 `TEAM_LOCK_TIMEOUT` 覆寫。
  - `parse_card(text) -> dict`（`meta` 欄位攤平＋`body: str`）、`dump_card(card) -> str`、`load_card(state, id) -> dict`、`save_card(state, card)`（atomic replace）、`load_all(state) -> list[dict]`（壞檔略過並寫 stderr）
  - `section_get(body, name) -> str`、`section_set(body, name, text, append=False, now=None) -> str`（寫「進度」時標題換成 `## 進度（最後更新 <now>）`）、`inbox_count(body) -> int`
  - `rebuild_roster(state)`、`read_roster(state) -> dict`
  - `me(env, payload=None) -> dict`（`sid,pane,mux,cli,name`）
  - `effective_state(card, now, alive=None) -> str`，回 `"done"|"vacant"|"active"|"blocked"|"stale"`；`alive(holder) -> bool|None`
  - `held_get(state, sid) -> list[str]`、`held_add(state, sid, id)`、`held_remove(state, sid, id)`
  - `beat(state, who, now, throttle=True) -> {"renewed": [id], "lost": [{"id","by"}]}`
  - `resume_by_pane(state, who, now) -> list[id]`

- [ ] **Step 1: 寫失敗測試**（`LibTest`，每個測試用 tmp `AGENT_TEAM_DIR`）
  - `test_roundtrip`：`dump_card` → `parse_card` 欄位相同；本文含六節；中文 title 不轉義（檔內看得到「假勤模組」）。
  - `test_section_set_replace_append`：替換「下一步」不動其他節；`append=True` 加一行；寫「進度」後標題含傳入的時間。
  - `test_effective_state`（表格式 subTest）：
    - lease 未過期、status active → `active`；blocked → `blocked`；done → `done`；holder null → `vacant`
    - 過期 10 分鐘、無 pane → `stale`；最後心跳（lease_until − 30 分）已過 4 小時 → `vacant`
    - 過期、有 pane、`alive` 回 True → `stale`；False → `vacant`；None → 套 4 小時規則
    - `lease_until` 為 `""`、`"xx"` → 視為過期；naive ISO 當 UTC
  - `test_lock_excludes`：主程序持有 `Lock`，子程序（`TEAM_LOCK_TIMEOUT=0.3`）取鎖得 `lock_timeout`；釋放後子程序成功。
  - `test_beat_renew_throttle_lost`：持有中的卡上次續約 2 分鐘前 → throttle 不寫（`updated` 不變）；10 分鐘前 → 續到 now+30 分；卡持有者換成別的 sid → 回 `lost=[{"id","by"}]` 並從索引移除；索引裡的卡檔不存在 → 靜默移除。
  - `test_resume_by_pane`：卡 holder 的 `pane="t1",mux="hc"`、sid 為舊值；新 sid 同 pane 呼叫 → 卡 holder.sid 換成新 sid、加入新 sid 的索引、lease 續約；pane 不同 → 不動。
  - `test_load_all_skips_corrupt`：一張壞檔＋一張好檔 → 回一張，stderr 有檔名。

- [ ] **Step 2: 跑測試確認失敗**
  Run: `python plugins/toolkit/skills/team/scripts/test_team.py LibTest -v`
  Expected: FAIL（`ModuleNotFoundError: teamlib`）

- [ ] **Step 3: 實作 `teamlib.py`**
  - `beat` 與 `resume_by_pane` 在 `Lock` 內做、寫完 `rebuild_roster`。throttle：`lease_until - now > LEASE - 5 分鐘` 就不寫。
  - `effective_state`：最後心跳＝`lease_until − LEASE`。

- [ ] **Step 4: 跑測試確認通過**（同上指令，Expected: OK）

- [ ] **Step 5: Commit**（`feat(team): teamlib 核心` —— 逐檔 add）

### Task 2: 塔台 `card` 欄位

**Files:**
- Modify: `plugins/toolkit/skills/tower/scripts/tower.py`（`cmd_takeoff`、`cmd_amend`、`overlaps`、`land_check`、`build_parser`）
- Modify: `plugins/toolkit/hooks/tower-track.py`（`touch` 的訊息）、`plugins/toolkit/hooks/tower-landing.py:227`（collision 訊息）
- Test: `plugins/toolkit/skills/tower/scripts/test_tower.py`、`plugins/toolkit/hooks/tests/test_tower_hooks.py`

**Interfaces:**
- Produces: `tower.py takeoff ... [--card <id>]`、`tower.py amend [--card <id>]`；航班 JSON 新欄位 `card`（沒給就不寫入，舊航班相容）；`overlaps()` 與 `land_check()["collisions"]` 項目在對方有卡時多 `"card": <id>`。

- [ ] **Step 1: 寫失敗測試**
  - `test_takeoff_card_field`：`takeoff --card webapp--leave` 後航班檔 `card == "webapp--leave"`；不帶時沒有 `card` 鍵。
  - `test_amend_card`：`amend --card x--y` 改到。
  - `test_overlap_and_collision_carry_card`：他班帶 card、撞同檔 → `overlaps[0]["card"]`、`collisions[0]["card"]` 是對方卡 id。
  - hook：PostToolUse 撞檔提醒字串含「卡 <id>」；tower-landing 11 的 reason 含「卡 <id>」。

- [ ] **Step 2: 跑測試確認失敗**
  Run: `python plugins/toolkit/skills/tower/scripts/test_tower.py -v` 與 `python -m pytest plugins/toolkit/hooks/tests/test_tower_hooks.py -q`

- [ ] **Step 3: 實作**：訊息格式 `航班 <id>（<goal>；卡 <card>）`，沒卡時與原本一字不差。

- [ ] **Step 4: 跑兩組測試確認通過**

- [ ] **Step 5: Commit**（`feat(tower): 航班加可選 card 欄位`）

### Task 3: `team.py` CLI（card new／claim／update／release、beat、roster）

**Files:**
- Create: `plugins/toolkit/skills/team/scripts/team.py`
- Test: `test_team.py`（`class CliTest`，以 subprocess 跑 CLI）

**Interfaces:**
- Consumes: Task 1 全部；Task 2 的 `tower.py takeoff/amend --card`。
- Produces（stdout 一律 JSON，`roster` 無 `--json` 時例外）：
  - `card new --slug <slug> --title <t> [--repo <路徑>] [--paths ...] [--features ...] [--tickets ...] [--keywords ...] [--parent <id>] [--name <顯示名>] [--sid <sid>]` → `{"id","path","tower"}`；id＝`<repo 目錄名小寫>--<slug>`；repo 預設 cwd 的 git toplevel；已存在 → exit 4 `exists`；slug 不合法 → exit 2。
  - `card claim <id> [--force] [--name] [--sid]` → `{"id","previous","tower"}`。可認領：`effective_state` 為 `vacant`、或 holder.sid 是自己、或 holder pane＋mux 與自己相同（`/clear` 後）。否則 exit 3，`{"error":"held"|"stale","holder":…,"lease_until":…,"hint":…}`；`--force` 一律接手並在 `previous` 記前任。`done` → exit 3 `done`。
  - `card update <id> (--section <節> --text <文字> [--append] | --status active|blocked [--reason <r>]) [--force]` → `{"id"}`；非持有者 exit 3 `not_holder`，唯一例外是 `--section 收件匣 --append`（M2 的 deliver 之前，轉交事項靠它；不續約）；持有者更新時同時續約。
  - `card release <id> [--done] [--force]` → status `vacant`／`done`、holder null、lease 清空、從自己索引移除。
  - `beat [--sid]` → `teamlib.beat(..., throttle=False)` 的結果。
  - `roster [--repo <路徑>] [--json]` → 一卡一行：`<id>  <effective_state>  <holder name 或 sid 前 8 碼 或 ->  <title>`。
  - 存活查詢：`alive(holder)` 以 `subprocess` 跑 `mux.py alive <pane>`（環境 `MUX_BACKEND=<holder.mux>`，逾時 10 秒），回 `{"alive": bool}` 以外一律 None。mux 路徑預設 `../../agent-dispatch/scripts/mux.py`，測試用 `TEAM_MUX` 換成假腳本。
  - 塔台整合：claim／new 成功後，若 cwd 與卡的 repo 是同一 git common dir（`tower.locate`）：此 worktree 有航班 → `tower.py amend --card <id>`；沒有且 `scope.paths` 非空 → `tower.py takeoff --goal <title> --paths ... --card <id>`；其他情況 `"tower": null`。塔台失敗只寫進 `tower` 欄位，不讓 claim 失敗。
  - exit code：0 成功、1 其他錯誤（含 `lock_timeout`）、2 用法、3 被拒、4 已存在、5 找不到卡。

- [ ] **Step 1: 寫失敗測試**（`CliTest`；tmp `AGENT_TEAM_DIR`、tmp git repo、`CLAUDE_CODE_SESSION_ID` 用 A／B 兩個值，`HC_TERMINAL_ID`／`HERDR_*` 一律清掉）
  - `test_new_and_roster_chinese`：A 在 repo 內 `card new --slug leave --title 假勤模組 --paths src/**`；`roster` stdout 以 UTF-8 解碼含「假勤模組」與 `active`；`roster.json` 有這張卡；塔台航班 `card` 欄位是這張卡的 id。
  - `test_bad_slug`：`--slug Leave_X` → exit 2。
  - `test_claim_refused_while_leased`：B claim → exit 3，JSON `error=="held"`、`holder.sid==A`。
  - `test_claim_stale_and_force`：把 lease 改成 1 小時前 → B claim exit 3 `stale`；改成 5 小時前 → 成功，`previous.sid==A`；另一張 stale 卡 `--force` 成功。
  - `test_claim_pane_alive`：卡 holder 有 pane，lease 過期 1 小時；`TEAM_MUX` 假腳本回 `{"alive": true}` → exit 3 `stale`；回 `{"alive": false}` → 成功；假腳本 exit 4 → 套 4 小時規則（拒）。
  - `test_claim_race`：卡設 vacant，8 個 subprocess（各自不同 sid）同時 claim → 恰一個 exit 0，其餘 exit 3。
  - `test_update_and_release`：A `update --section 下一步 --text x` 成功；B 同指令 exit 3；B `--section 收件匣 --text "- [ ] y" --append` 成功且收件匣數 1；A `--status blocked --reason 等 API 規格` 後 roster 顯示 `blocked`；A `release --done` 後 claim 回 exit 3 `done`。
  - `test_beat_cli`：`beat` 後 lease_until 晚於原值。
  - `test_missing_card`：`claim nope--x` → exit 5。

- [ ] **Step 2: 跑測試確認失敗**（`python .../test_team.py CliTest -v`）

- [ ] **Step 3: 實作 `team.py`**：開頭 `sys.stdout.reconfigure(encoding="utf-8")`；所有寫入在 `Lock` 內「讀卡→判斷→寫卡→重建名冊→改索引」。

- [ ] **Step 4: 跑全部 `test_team.py` 確認通過**

- [ ] **Step 5: Commit**（`feat(team): team.py card／beat／roster`）

### Task 4: `board` 與 14 天封存

**Files:**
- Modify: `team.py`（新增 `board` 子指令）
- Test: `test_team.py`（`class BoardTest`）

**Interfaces:**
- Produces: `board [--json]`。先在鎖內封存：`effective_state` 為 `vacant` 或 `done`、收件匣未勾數 0、`now − max(updated, lease_until) > 14 天` → 搬到 `archive/<id>.md`（同名已存在就加 `-<yyyymmdd>`），重建名冊。輸出依 repo 分組（組頭是 repo 目錄名與路徑），一卡一行：`id  標題  狀態  持有者  最後更新(YYYY-MM-DD HH:MM 本地時間)  收件匣 N  卡住原因`；有封存時最後一行 `已封存 N 張：<id>...`。不印「今日派工額度」（M2 才有帳本）。

- [ ] **Step 1: 寫失敗測試**
  - `test_board_groups_by_repo`：兩個 repo 各一張卡 → 輸出有兩個組頭，各卡在自己組下，持有者、狀態正確（驗收 1 的機械部分）。
  - `test_archive_rules`：vacant 15 天且收件匣空 → 搬到 `archive/`、`roster` 不再列；vacant 15 天但收件匣有 `- [ ] x` → 留著；vacant 13 天 → 留著；done 15 天 → 封存；active（租約有效）→ 留著。
  - `test_board_blocked_reason`：blocked 卡那行含原因字串。

- [ ] **Step 2: 確認失敗** → **Step 3: 實作** → **Step 4: 確認通過**（`python .../test_team.py -v`）

- [ ] **Step 5: Commit**（`feat(team): board 與 14 天封存`）

### Task 5: hooks（SessionStart 摘要與接續、續約、被接手提示）

**Files:**
- Create: `plugins/toolkit/hooks/team-context.py`
- Modify: `plugins/toolkit/hooks/tower-track.py`、`plugins/toolkit/hooks/hooks.json`
- Test: `plugins/toolkit/hooks/tests/test_team_hooks.py`

**Interfaces:**
- Consumes: `teamlib.me(env, payload)`、`resume_by_pane`、`beat`、`read_roster`、`effective_state(alive=None)`、`tower.locate`。
- Produces:
  - `team-context.py`（SessionStart）：source 是 `clear` 才 `resume_by_pane`（自審修正：pane 內另跑的子 claude 也帶同一個 pane id）；再讀名冊算數字；本 repo 沒卡且沒接續 → 無輸出。一行格式：
    `[已接續持有卡 <id>；]團隊：本 repo <n> 張卡（<k> 張空缺可認領）、收件匣 <m> 件；全部 <N> 張，team board 看全貌`；不在 repo 時省略「本 repo …；」段。超過 120 字截斷。「本 repo」比 git common dir。
  - `tower-track.py`：原本的塔台邏輯包成 `tower_part()`；新增 `team_part(payload)`：`teamlib.beat(throttle=True)`，有 `lost` 時回一行 `卡 <id> 已由 <by> 接手，停止寫入此卡的範圍，有事寫進它的收件匣`。PreToolUse／UserPromptSubmit／PostToolUse 把兩邊訊息用「；」合成一則 additionalContext；Stop 只續約不輸出。兩部分各自 try，互不影響。
  - `hooks.json`：SessionStart 加 `team-context.py`（timeout 15）；Stop 加 `tower-track.py`（timeout 15）；`commandWindows` 照 `test_hooks_windows.py` 的樣板產生。

- [ ] **Step 1: 寫失敗測試**（tmp HOME、`AGENT_TEAM_DIR`、tmp git repo；用 teamlib 直接建卡）
  - `test_session_start_silent_without_cards`：狀態目錄不存在 → 無輸出、exit 0。
  - `test_session_start_one_line`：本 repo 2 張（1 張 vacant）、別 repo 1 張、收件匣共 2 件 → additionalContext 單行、含「本 repo 2 張卡（1 張空缺可認領）」「收件匣 2 件」「全部 3 張」、長度 ≤120。
  - `test_session_start_in_worktree_counts_repo`：在 linked worktree 跑，同樣算到本 repo 2 張。
  - `test_session_start_resume_by_pane`：卡 holder pane＝`t9`（hc），`source=startup` 不接續；`source=clear`、新 session_id、`HC_TERMINAL_ID=t9` → 輸出以「已接續持有卡」開頭，卡 holder.sid 換成新的。
  - `test_pretooluse_takeover_notice`：sid A 的索引有卡 X，卡 holder 已是 B → PreToolUse 輸出含「卡 X 已由」；第二次呼叫不再輸出（已從索引移除）。
  - `test_team_beat_outside_repo`：cwd 不是 git repo、A 持有卡且 lease 剩 20 分 → UserPromptSubmit 後 lease 續到約 30 分。
  - `test_stop_renews_silently`：Stop 事件續約、stdout 空。
  - `test_tower_part_unchanged`：既有 `test_tower_hooks.py` 全過（不另寫）。

- [ ] **Step 2: 確認失敗**（`python -m pytest plugins/toolkit/hooks/tests/test_team_hooks.py -q`）

- [ ] **Step 3: 實作**；hook 內 `sys.path` 加 `skills/team/scripts` 與 `skills/tower/scripts`，比照 `tower-context.py` 的 fail-open 寫法。

- [ ] **Step 4: 確認通過**：`python -m pytest plugins/toolkit/hooks/tests -q`（全部，含 Windows 樣板與塔台 hook）

- [ ] **Step 5: Commit**（`feat(team): SessionStart 摘要、續約與被接手提示`）

### Task 6: skill、文件、版號

**Files:**
- Create: `plugins/toolkit/skills/team/SKILL.md`
- Modify: `plugins/toolkit/skills/tower/SKILL.md`（`--card`、description 縮短）、`plugins/toolkit/skills/context-diet/SKILL.md`（只縮 description）、`plugins/toolkit/README.md`、`plugins/toolkit/CHANGELOG.md`、`plugins/toolkit/.claude-plugin/plugin.json`、`.claude-plugin/marketplace.json`、根 `README.md`（版本欄、skills 表加 `team`）、`docs/feature.md`

**Interfaces:**
- SKILL.md 內容：何時建卡（設計「誰要建卡」）、卡的六節與自足判準、`team.py` 指令速查（只列 M1 子指令）、認領被拒時怎麼辦（回報持有者給使用者，不 `--force`，除非使用者要求接手）、收工前更新「進度」「下一步」再 release、其他 CLI 手動 claim／beat／release、「M2 之前沒有 route／deliver：要交給別張卡就把事項 `--append` 進對方收件匣並告訴使用者」。不寫個資、秘密。≤300 行。
- description（≤80 字）：`跨 repo 工作卡與名冊：建卡、認領與釋放、看誰負責什麼。Use when「團隊」「誰在做」「名冊」「看板」「工作卡」，或輸入 /team。`
- 版號：toolkit `0.48.2` → `0.49.0`（feat；commit 前再看 origin 有沒有別人 bump）。CHANGELOG 起因寫設計的四個痛點。

- [ ] **Step 1**：寫 SKILL.md 與各文件；用 `release-plugin` skill 同步三處版號。
- [ ] **Step 2**：description 字數檢查（下面的指令）≤ 1585。
- [ ] **Step 3**：`python scripts/ci/validate.py > <scratch>/validate.log 2>&1; echo exit=$?`，exit 0。
- [ ] **Step 4: Commit**（`feat(toolkit): team skill 雛形（toolkit 0.49.0）`）

### Task 7: 全量驗證與實測

- [ ] `python scripts/ci/validate.py`、`python scripts/ci/test_validate.py`、全部 `plugins/**/test_*.py`（CI 同一迴圈）、`python -m pytest plugins/toolkit/hooks/tests`，各自落檔看 exit code。
- [ ] description 字數：
  ```
  git show 39c384e:<每個 toolkit SKILL.md> 與目前檔案各算 description 總字數＋setup 目錄 `home` 底下 `rules/dispatch.md` 的字數，前後比較
  ```
- [ ] 驗收 1（本機實測）：用真狀態目錄的副本（`AGENT_TEAM_DIR` 指 scratchpad）在兩個 repo 各建卡，第三個目錄跑 `board`。
- [ ] 驗收 2：`HC_TERMINAL_ID` 指一個不存在的 terminal id 建卡、把 lease 改成過期 → `board` 顯示 vacant、另一 sid claim 成功；租約有效時 claim 被拒並回報持有者。
- [ ] 驗收 7：SessionStart 輸出一行（hook 測試已涵蓋，另用真 hook 指令跑一次看輸出）；description 字數如上。
- [ ] 驗收 8：pane 存活（目前 session 的 `HC_TERMINAL_ID`）、lease 過期 → claim 被拒；`--force` 接手後，以原 sid 送一次 PreToolUse payload 給 `tower-track.py`，收到「已由 … 接手」。
- [ ] `/code-review` 自審、修正；commit、`git push origin HEAD:main`；feature.md M1 勾 `[x]`（附版號）；`tower landed`／`release`。
