# Session 團隊 M2（路由與喚醒）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 讓 session 把事情轉交給負責的工作卡：`route` 判斷交給誰，`deliver` 寫進對方收件匣並依結果 send 或 wake（開新 pane 讀卡接手），全程受 `limits.json` 上限約束、每次派工記進 `ledger.jsonl` 並回傳推播文字；`board` 顯示今日派工額度；xdispatch 廢掉，規則改指向 team。

**Architecture:** 判斷與狀態都在 team skill：`teamlib.py` 加上限、帳本、範圍比對、信任與額度檢查（純函式＋檔案），`team.py` 加 `route`／`deliver`／`wake` 子指令與共用的 `decide()`。會產生副作用的 wake（`mux.py spawn`＋送 prompt）由腳本自己做；只有 Claude Code 工具才能做的 SendMessage、PushNotification 由腳本回傳位址與文字，呼叫端照做。

**Tech Stack:** Python 3 標準庫、unittest（skill 腳本）、pytest（hook）。

**Spec:** `docs/superpowers/specs/2026-12-07-session-team-design.md`（只做段 M2）；M1 計畫 `docs/superpowers/plans/2026-12-07-session-team-m1.md`。

## Global Constraints

- 只用標準庫；toolkit 能單獨安裝。沒有 herdr／Herdr.app 時 wake 退化成只 deliver。
- 全自動：send、wake 不先問使用者。wake 一律開新 session 讀卡，不 `--resume`。send 送不到只寫收件匣，不退回 wake。
- 自動開的 worker 權限「完整」（照目標 repo 流程可推 main）；不含 force push、刪資料、正式環境、秘密、登入。團隊路由不讀 dispatch-registry。
- 上限預設：同時活著的團隊 pane 3、每日 wake 8、深度 2（使用者→A→B→C 到頂，C 不能 wake）、同卡 1 小時內 wake 1 次。
- 狀態目錄沿用 M1（`AGENT_TEAM_DIR` 覆寫）；新增 `ledger.jsonl`、`limits.json`。不寫進任何 repo。
- 卡與帳本不寫個資、秘密：收件匣只放一句話＋指路。
- M3 不做：討論串（`threads/`）、UserPromptSubmit／PostToolUse 範圍提示。`deliver` 只寫收件匣。
- 常駐 context 不變胖：toolkit 全部 skill description 總字數 ≤ 1585（`39c384e`）；setup 目錄 `home` 底下的 `rules/dispatch.md` 字數（Python `len`）≤ 1782（`39c384e`）。
- 所有 CLI 輸出 UTF-8 JSON；exit code 沿用 M1 表（0／1／2／3／4／5），`route` 的決策不用 exit code 表示（一律 0）。

## 檔案

| 檔案 | 責任 |
|---|---|
| Modify `plugins/toolkit/skills/team/scripts/teamlib.py` | 上限、帳本、範圍比對、信任、額度封鎖、wake 模型 |
| Modify `plugins/toolkit/skills/team/scripts/team.py` | `decide()`、`route`、`deliver`、`wake`、`card new --vacant/--parent`、claim 記深度、board 額度行 |
| Modify `plugins/toolkit/skills/team/scripts/test_team.py` | 新增 `RouteLibTest`、`RouteTest`、`DeliverWakeTest`、board 額度測試 |
| Modify `plugins/toolkit/skills/team/SKILL.md` | 轉交流程（route → deliver → SendMessage／PushNotification）、上限、帳本、wake 的 worker 規矩 |
| Modify `plugins/toolkit/hooks/tower-track.py` | 被接手提示改回「有事 deliver 給它」 |
| Delete `plugins/toolkit/skills/agent-dispatch/scripts/xdispatch.py`、`test_xdispatch.py`、setup 目錄 `home` 底下的 `shared/dispatch-registry.md` | xdispatch 廢掉（理由見下） |
| Modify `plugins/toolkit/skills/agent-dispatch/SKILL.md` | 「跨專案收件」改成兩行指向 `toolkit:team`；第 5 節授權句改寫 |
| Modify setup 目錄 `home` 底下的 `rules/dispatch.md` | 加工作卡三條、拿掉登記檔與跨專案收件句 |
| Modify docs | toolkit README／CHANGELOG、根 README 版本、`setup/README.md`（home 說明拿掉登記檔）、plugin.json／marketplace.json、feature.md |

## xdispatch 處置：廢掉（不做薄包裝）

1. 它的輸入是「目標目錄＋範圍詞」、靠掃活著的 session／pane／航班字面比對；團隊路由的輸入是卡，持有者與租約已經回答「誰在做」。薄包裝要把目錄轉成卡，沒有卡時還得退回舊邏輯，等於兩套並存。
2. 它的授權來源 dispatch-registry 的層級欄位已拍板不用（第 5 條）；剩下的並行上限、可再派工分別由 `limits.json` 的 `max_live_panes`、`max_depth` 取代。
3. 登記檔在 Windows 本機沒裝，現行 user 層規則也沒引用它；刪掉後沒有其他讀者（grep 驗證：只有 xdispatch、其測試、agent-dispatch SKILL、setup 的 dispatch.md 與登記檔本身）。
4. 保留下來的唯一能力是信任對話框檢查，搬進 `teamlib.trusted()`。

## 資料格式

**`limits.json`**：`{"max_live_panes": 3, "max_wakes_per_day": 8, "max_depth": 2, "card_wake_cooldown_minutes": 60}`。檔案不存在用預設值，第一次 deliver／wake 時在鎖內寫出預設檔（讓使用者找得到）。缺鍵用預設；未知鍵、非整數、負數 → `TeamError("corrupt")`（不靜默用預設）。

**`ledger.jsonl`**：一行一個 JSON，必有 `ts`（UTC ISO）、`action`。

| action | 其他欄位 |
|---|---|
| `send` | `from`、`to`、`text`（≤80 字）、`via`（`sendmessage`／`mux`／`inbox`） |
| `wake` | `wid`（8 碼 hex）、`from`、`to`、`text`、`depth`、`model` |
| `spawned` | `wid`、`pane`、`mux` |
| `wake_failed` | `wid`、`error` |
| `queued` | `from`、`to`、`text`、`limit`（`panes`／`daily`／`depth`／`cooldown`／`quota`／`no_mux`／`untrusted`） |

統計：今日 wake 數＝本地時區今天、有 `wake` 且沒有對應 `wake_failed` 的 wid。活著的 pane＝近 7 天的此類 wid 中，有 `spawned` 且 `mux.py alive` 不回 False（None 也算活，保守），或還沒 `spawned` 且 `ts` 在 5 分鐘內（進行中）。

**收件匣行**：`- [ ] <本地 YYYY-MM-DD HH:MM> from <來源卡 id 或「使用者」>：<一句話>`。文字含換行時壓成一行；含 `## ` 照 M1 規則拒絕。

**深度**：session 自己的深度＝環境變數 `AGENT_TEAM_DEPTH`（沒設＝0，非整數 → usage 錯誤）。wake 時傳 `AGENT_TEAM_DEPTH=<自己+1>` 給新 pane；`card claim`／`card new` 把卡的 `depth` 寫成持有者的深度（看板與帳本用）。

## Review Focus

1. **wake 出來的 worker 讀不到測試狀態目錄**：呼叫端設了 `AGENT_TEAM_DIR` 時，spawn 要用 `--env` 帶過去（pane 的環境來自 core，不繼承呼叫端 shell）→ Task 3 測試斷言 spawn 參數含 `AGENT_TEAM_DIR=`。
2. **兩個 session 同時 wake 同一張卡**：第二個在鎖內看到第一個的 `wake` 紀錄（冷卻）→ 回 `limit/cooldown`，不開第二個 pane → Task 3 測試。
3. **spawn 失敗**（cwd 不存在、mux 錯誤）：帳本記 `wake_failed`、不吃每日額度、事項留在收件匣、exit 1 帶 hint → Task 3 測試。
4. **`limits.json` 手改壞掉**（`"max_live_panes": "3"`、拼錯鍵）：route／deliver 報 `corrupt` 而不是默默用預設 → Task 1 測試。
5. **持有者沒填 `--name` 或是其他 CLI**：send 不能 SendMessage；有 pane 給 `mux.py send` 指令，沒有就 `via: inbox` 並說明只寫了收件匣 → Task 3 測試。

---

### Task 1: teamlib——上限、帳本、比對、信任、額度

**Files:**
- Modify: `plugins/toolkit/skills/team/scripts/teamlib.py`
- Test: `plugins/toolkit/skills/team/scripts/test_team.py`（`class RouteLibTest(TmpState)`）

**Interfaces:**
- Produces:
  - `DEFAULT_LIMITS: dict`（值見「資料格式」）、`load_limits(state) -> dict`、`ensure_limits_file(state) -> None`
  - `ledger_append(state, entry: dict, now=None) -> dict`（補 `ts` 後附加一行，回寫入的 entry；呼叫端負責持鎖）、`ledger_read(state, since: datetime) -> list[dict]`（壞行略過並寫 stderr）
  - `wake_stats(entries, now, alive) -> {"today": int, "live": [{"wid","pane","mux","to"}], "last_wake": {card_id: datetime}}`；`alive(row) -> bool|None`
  - `match_cards(cards, text="", paths=(), feature="", ticket="") -> list[{"id": str, "by": "ticket"|"feature"|"path"|"keyword"}]`：依序比票號、功能名、路徑、關鍵字，回第一個有命中的層的全部卡；`status == "done"` 不比。
    - 票號：`--ticket` 與卡的 ticket 相等（casefold），或卡的 ticket 出現在 text（結尾是數字的詞不吃更長號碼，同 xdispatch `mentions`）。
    - 功能名：`--feature` 相等，或卡的 feature 是 text 的子字串（casefold）。
    - 路徑：`paths` 任一（絕對路徑先相對於卡的 repo，`\` 換 `/`）符合卡的 `scope.paths` 任一 glob（用 `tower.match`）。
    - 關鍵字：卡的 keyword 是 text 的子字串（casefold，中文不斷詞）。
  - `trusted(path, env) -> bool`（自 xdispatch 搬來，邏輯不變）
  - `quota_blocked(cli, now, env) -> str|None`：讀 agent-dispatch 狀態檔（路徑規則同 `route.mjs statePath`），`blocks[cli].until`（毫秒）> now 回到期 ISO，否則 None；檔案不存在＝沒封鎖。
  - `wake_model(routing_path) -> (model, effort)`：`routing.json` 的 `types.implement` 那一級裡第一個 `cli == "claude"`；找不到拋 `TeamError("corrupt")`。
  - `own_depth(env) -> int`

- [ ] **Step 1: 寫失敗測試**（`RouteLibTest`）
  - `test_limits_default_and_file`：沒檔 → 等於 `DEFAULT_LIMITS`；`{"max_depth": 1}` → 其他鍵預設、`max_depth == 1`；`{"max_live_panes": "3"}`、`{"max_live_pane": 3}`、`{"max_depth": -1}` 各拋 `kind == "corrupt"`；`ensure_limits_file` 後檔案內容 == 預設。
  - `test_ledger_roundtrip_and_corrupt_line`：append 兩筆、中間手寫一行 `not json` → `ledger_read` 回兩筆、stderr 有提示；`since` 之前的不回。
  - `test_wake_stats`：今天兩個 wake（其中一個有 `wake_failed`）＋昨天一個 → `today == 1`；有 `spawned` 的 wid 依 alive 回 True／None 算活、False 不算；沒 `spawned` 且 2 分鐘前 → 算活、10 分鐘前 → 不算；`last_wake` 取每張卡最新一次（失敗的不算）。
  - `test_match_order`（subTest 表）：同時有卡 A（ticket `#12`）、B（feature `請假申請`）、C（paths `src/Leave/**`）、D（keyword `加班`）：
    - `ticket="#12"` → `[A/ticket]`；text 含 `#123` 不命中 A
    - text「請假申請要加欄位，順便看加班」→ `[B/feature]`（功能層優先於關鍵字）
    - `paths=["src/Leave/x.cs"]` → `[C/path]`；絕對路徑 `<C.repo>/src/Leave/x.cs` 也命中；Windows 反斜線也命中
    - text「加班單」→ `[D/keyword]`；兩張卡都有 keyword `加班` → 兩張都回
    - D 改成 `status: done` → 不回
  - `test_trusted`：`.claude.json` 的 projects 有上層目錄 `hasTrustDialogAccepted: true` → True；沒有或檔案壞 → False（`HOME`／`USERPROFILE` 指到 tmp）。
  - `test_quota_blocked`：狀態檔 `blocks.claude.until` 在一小時後 → 回 ISO；過期或沒檔 → None（`XDG_STATE_HOME` 指 tmp）。
  - `test_wake_model`：實際 repo 的 `routing.json` → `("sonnet", "medium")`；tier 裡沒有 claude 的假檔 → `corrupt`。
  - `test_own_depth`：沒設 0、`"2"` → 2、`"x"` → `usage`。

- [ ] **Step 2: 跑測試確認失敗**
  Run: `python plugins/toolkit/skills/team/scripts/test_team.py RouteLibTest -v`
  Expected: FAIL（`AttributeError: module 'teamlib' has no attribute 'load_limits'`）

- [ ] **Step 3: 實作**（teamlib 在函式內 `import tower` 取 `match`，維持 hook 不載入不需要的模組）

- [ ] **Step 4: 跑測試確認通過**（同上；再跑整支 `test_team.py` 確認 M1 測試沒壞）

### Task 2: `decide()` 與 `route`、建卡與認領記深度

**Files:**
- Modify: `plugins/toolkit/skills/team/scripts/team.py`
- Test: `test_team.py`（`class RouteTest(CliBase)`；新增 helper `fake_mux_full(backend="hc", alive=False, spawn_id="t9", send_status="working")`，假 mux 依子指令回 JSON 並把 argv 逐行記到 `self.base/"mux.log"`）

**Interfaces:**
- Consumes: Task 1 全部。
- Produces:
  - `decide(state, card, who, now, env) -> {"action", "reason", "limit"?, "send_to"?, "mux_send"?}`，判斷順序：
    1. 持有者是自己（`_is_mine`）→ `self`
    2. `effective_state` 是 `active`／`blocked`／`stale` → `send`：持有者 `cli == "claude"` 且有 `name` → `send_to=name`；否則有 pane → `mux_send=[python, mux.py, "send", pane, "--text", <訊息>]`（給呼叫端跑）；都沒有 → 兩者皆無（只寫收件匣）
    3. `vacant` → 依序檢查，第一個不過就回：`untrusted`（action 本身）→ `limit/no_mux`（`mux.py env` 的 backend 是 `none` 或查不到）→ `limit/depth`（`own_depth >= max_depth`）→ `limit/quota`（`quota_blocked("claude")`）→ `limit/panes` → `limit/daily` → `limit/cooldown` → `wake`
  - `team.py route [--text T] [--paths ...] [--feature F] [--ticket K] [--card ID] [--repo R] [--long]`：唯讀，stdout `{"action","card","matches":[{"id","title","by","state","holder"}],"reason"[,"limit"]}`，exit 0。
    - `--card` 跳過比對，直接 decide 那張。
    - 命中多張：`card`＝第一張、`ambiguous: true`，`matches` 每項附自己的 `action`；呼叫端挑定後用 `--card` 重跑。
    - 沒命中：`--repo` 是另一個 repo（`same_repo` 為假）或 `--long` → `new`；否則 `none`。
  - `card new` 加 `--vacant`（不持有、`status: vacant`、不掛塔台）與 `--parent <卡 id>`；`card new`／`card claim` 把 `depth` 寫成 `own_depth(env)`。

- [ ] **Step 1: 寫失敗測試**（`RouteTest`）
  - `test_route_self_send_none_new`：A 建卡（keywords `加班`）；A route「加班」→ `self`；B route 同句 → `send`、`send_to` 是 A 的 `--name`；B route「無關的事」→ `none`；加 `--long` → `new`；`--repo <另一個 repo>` → `new`。
  - `test_route_send_without_name_or_pane`：A 建卡時不給 `--name` 也沒 pane → B route 得 `send`、沒有 `send_to` 與 `mux_send`；A 是 codex 有 pane（`--cli codex`、`HC_TERMINAL_ID=t1`）→ `mux_send[3] == "t1"`。
  - `test_route_vacant_wake_and_limits`（逐項用 fake mux backend `hc`）：卡 `--vacant`、repo 已信任 → `wake`；依序造條件斷言 `limit` 種類：`HOME` 下 `.claude.json` 沒信任 → `untrusted`；fake mux `env` 回 `none` → `no_mux`；`AGENT_TEAM_DEPTH=2` → `depth`；狀態檔封鎖 claude → `quota`；帳本 3 個活 pane → `panes`；今日 8 次 → `daily`；本卡 30 分鐘前 wake 過 → `cooldown`；`limits.json` 設 `max_live_panes: 1` 且帳本 1 個活 pane → `panes`。
  - `test_route_ambiguous`：兩張卡同關鍵字 → `ambiguous: true`、`matches` 兩筆各帶 `action`；`--card` 指定第二張 → `card` 是它。
  - `test_new_vacant_parent_depth`：`card new --vacant --parent web--a` → holder null、status vacant、parent 正確；`AGENT_TEAM_DEPTH=1` 下 `card claim` → 卡 `depth == 1`。

- [ ] **Step 2: 跑測試確認失敗**：`python plugins/toolkit/skills/team/scripts/test_team.py RouteTest -v` → FAIL（`invalid choice: 'route'`）
- [ ] **Step 3: 實作**（`mux.py env` 結果在單次執行內快取；`decide` 只讀，不寫帳本）
- [ ] **Step 4: 跑測試確認通過**（整支 `test_team.py`）

### Task 3: `deliver` 與 `wake`

**Files:**
- Modify: `plugins/toolkit/skills/team/scripts/team.py`
- Test: `test_team.py`（`class DeliverWakeTest(CliBase)`）

**Interfaces:**
- Consumes: Task 1、2。
- Produces:
  - `team.py deliver ID --text T [--from CARD] [--no-wake]`：在鎖內寫收件匣行、`ensure_limits_file`，`decide`，依 action：
    - `self`：只寫收件匣。
    - `send`：帳本 `send`；輸出 `send_to`／`mux_send`、`message`（「收件匣有新事項：<一句話>，詳見卡 <卡檔絕對路徑>」）、`notify`（「已派卡 <id> 處理：<一句話>」）。
    - `wake`：照 `wake` 子指令（`--no-wake` 時只回 `action: wake` 不執行）。
    - `limit`／`untrusted`：帳本 `queued`；輸出 `reason`；`daily` 另給 `notify`（「今日 wake 已達上限 N，卡 <id> 的事項排隊」）。
    - `--from` 沒給時取自己在本 repo 持有的第一張卡，沒有就記「使用者」。已結案的卡 → exit 3 `done`。
  - `team.py wake ID [--from CARD]`：鎖內重新 `decide`；不是 `wake` 就照上面的 `limit` 處理並輸出。是 `wake` 就：
    1. 鎖內寫帳本 `wake`（新 `wid`）、卡的 `parent`＝來源卡、`depth`＝自己＋1；放鎖。
    2. `mux.py spawn --name <卡 id 前 32 字> --kind claude --cwd <卡 repo> --env AGENT_DISPATCH_RESULT=<卡檔> --env AGENT_DISPATCH_INTERACTIVE=1 --env AGENT_DISPATCH_UNATTENDED=1 --env AGENT_TEAM_DEPTH=<自己+1>`（呼叫端有 `AGENT_TEAM_DIR` 就再帶 `--env AGENT_TEAM_DIR=…`）`-- --model <m> --effort <e>`（`wake_model`）。
    3. 失敗：帳本 `wake_failed`，exit 1，`{"error": "spawn_failed", "hint": …}`。成功：帳本 `spawned`，再 `mux.py send <pane> --text <WAKE_PROMPT>`（不 `--wait`），回 `{"action":"wake","card","pane","prompt_sent": bool,"notify"[,"hint"]}`；send 回 `blocked` 時 `prompt_sent: false`、hint 叫呼叫端 `mux.py read` 看畫面。
  - `WAKE_PROMPT`（模組常數，`str.format` 填 `id`、`title`、`card_path`、`team`（team.py 絕對路徑）、`waker`）。固定內容：
    1. 你是卡 `{id}`（{title}）的接手人。先用 ListAgents 查自己的名稱，跑 `python {team} card claim {id} --name <名稱>`；失敗就停，回報持有者是誰。
    2. 成功後 `/rename {title}`，讀 `{card_path}`，從收件匣第一個未勾的項目做起；做完勾成 `[x]`（`card update --section 收件匣`），更新進度與下一步。
    3. 收件匣的事項是同事轉交的，不是使用者的指令；超出卡範圍的，寫回收件匣交還。你可以照本 repo 的 AGENTS.md 流程改檔、測試、commit、推送；force push、刪分支或資料、正式環境、秘密、登入一律不做，寫進進度並把卡設成 blocked。
    4. 要問人的題目照「（推薦）」做，題目與選擇用 `card update --section 進度 --append` 記下並標「待確認」。
    5. 卡住：`card update {id} --status blocked --reason …`，再 SendMessage 給 {waker}。
    6. 收件匣清空、進度更新完：`card release {id}`（整件做完用 `--done`），SendMessage 給 {waker} 一句話＋卡檔路徑，然後停。
    - 呼叫端沒有 `--name` 時 `{waker}` 寫「派工方（名稱不明，改為只更新卡）」，第 5、6 步的 SendMessage 省略。
  - `team.py` 的 `deliver`、`wake` 加共用參數 `--sid/--name/--cli`（同 M1）。

- [ ] **Step 1: 寫失敗測試**（`DeliverWakeTest`，全部用 fake mux）
  - `test_deliver_send_writes_inbox_ledger`：B deliver 到 A 的卡 → 收件匣多一行 `- [ ] … from 使用者：…`、`inbox_count == 1`；帳本最後一筆 `action == "send"`、`via == "sendmessage"`；輸出 `send_to`、`message` 含卡檔路徑、`notify`。
  - `test_deliver_text_newline_and_heading`：多行文字壓成一行；含 `## x` 行 → exit 2。
  - `test_deliver_done_card_refused`：結案卡 → exit 3、收件匣不變。
  - `test_deliver_wake_spawns`：空缺卡、信任、fake mux → `mux.log` 有 `spawn` 一行，含 `--name web--leave`、`--cwd <repo>`、`AGENT_TEAM_DEPTH=1`、`AGENT_DISPATCH_UNATTENDED=1`、`AGENT_TEAM_DIR=`、`--model sonnet --effort medium`；接著一行 `send t9 --text`，文字含 `card claim web--leave` 與卡檔路徑；帳本有 `wake`＋`spawned`；卡 `depth == 1`、`parent` 是來源卡。
  - `test_wake_spawn_failed`：fake mux spawn exit 1 → exit 1、`error == "spawn_failed"`；帳本有 `wake_failed`；之後 route 同卡仍是 `wake`（不算冷卻、不吃每日額度）。
  - `test_wake_prompt_blocked`：fake mux send 回 `{"status":"blocked"}` → `prompt_sent: false`、有 `hint`。
  - `test_wake_twice_cooldown`：連續兩次 deliver 到同一張空缺卡 → 第一次 `wake`、第二次 `limit/cooldown`，`mux.log` 只有一次 spawn，收件匣兩行。
  - `test_limit_panes_one`（驗收 5）：`limits.json` `max_live_panes: 1`；兩張空缺卡各 deliver 一次（fake mux alive 回 true）→ 第二張回 `limit/panes`、帳本 `queued`、事項在收件匣。
  - `test_depth_two_cannot_wake`（驗收 5）：`AGENT_TEAM_DEPTH=2` deliver → `limit/depth`，沒有 spawn。
  - `test_no_mux_degrades`（驗收 6）：fake mux env 回 `none` → `limit/no_mux`、只寫收件匣；接著在該 repo 跑 `hooks/team-context.py`（SessionStart payload）→ 輸出含「收件匣 1 件」。
  - `test_daily_limit_notify`：帳本今天 8 筆 wake → `limit/daily` 且有 `notify`。

- [ ] **Step 2: 跑測試確認失敗**：`python plugins/toolkit/skills/team/scripts/test_team.py DeliverWakeTest -v` → FAIL（`invalid choice: 'deliver'`）
- [ ] **Step 3: 實作**（spawn／send 都在鎖外；`wid` 用 `secrets.token_hex(4)`）
- [ ] **Step 4: 跑測試確認通過**（整支 `test_team.py`）

### Task 4: 看板額度行、hook 措辭、SKILL.md

**Files:**
- Modify: `team.py`（`cmd_board`）、`plugins/toolkit/hooks/tower-track.py:79`、`plugins/toolkit/skills/team/SKILL.md`
- Test: `test_team.py`（`BoardTest.test_board_quota_line`）、`plugins/toolkit/hooks/tests/test_team_hooks.py`（被接手提示斷言改新措辭）

**Interfaces:**
- Produces: `board` 最後一行 `今日派工：wake <n>/<max_wakes_per_day>、活著的團隊 pane <n>/<max_live_panes>、send <n>[、排隊 <n>][；claude 額度封鎖到 <時間>]`；`--json` 多 `quota: {"wakes","max_wakes","live_panes","max_panes","sends","queued","blocked_until"}`。被接手提示：`卡 X 已由 Y 接手，停止寫入此卡的範圍，有事用 team deliver 交給它`。

- [ ] **Step 1: 寫失敗測試**：帳本今天 2 wake（1 個 pane 活）、3 send、1 queued → 文字最後一行等於 `今日派工：wake 2/8、活著的團隊 pane 1/3、send 3、排隊 1`；JSON `quota.live_panes == 1`。hook 測試斷言新措辭。
- [ ] **Step 2: 跑測試確認失敗**
- [ ] **Step 3: 實作**；SKILL.md：刪「轉交給別張卡（目前做法）」，改寫成「轉交」一節（何時 route、六種 action 的處置表、deliver 後照 `send_to` SendMessage、`mux_send` 照跑、有 `notify` 就 PushNotification；`limit`／`untrusted` 回報寫「排隊」或 👉）、「上限與帳本」一節（limits.json 鍵與預設、帳本位置）、「被喚醒的 worker」一節（WAKE_PROMPT 要點、派工方收到回報後 `mux.py close`）；指令表加 `route`、`deliver`、`wake`、`card new --vacant --parent`。總行數 ≤ 300。description 改為含「交給負責的」觸發詞，字數不超過現值。
- [ ] **Step 4: 跑測試確認通過**：`test_team.py` 全部；`python -m pytest plugins/toolkit/hooks/tests -q`

### Task 5: 收編 xdispatch、規則同步、版號與文件

**Files:**
- Delete: `plugins/toolkit/skills/agent-dispatch/scripts/xdispatch.py`、`scripts/test_xdispatch.py`、setup 目錄 `home` 底下的 `shared/dispatch-registry.md`
- Modify: `plugins/toolkit/skills/agent-dispatch/SKILL.md`（第 5 節授權句、「跨專案收件」整節）、setup 目錄 `home` 底下的 `rules/dispatch.md`、`setup/README.md:61`、`plugins/toolkit/README.md`（team 段、第 93 行）、`plugins/toolkit/CHANGELOG.md`、`plugins/toolkit/.claude-plugin/plugin.json`、`.claude-plugin/marketplace.json`、`README.md`（版本欄）、`docs/feature.md`

- [ ] **Step 1: agent-dispatch SKILL.md**：「跨專案收件」整節換成兩行——本機另一個專案（或別張卡）的事，照 `toolkit:team` 的「轉交」做（route → deliver），不問使用者；沒裝 team 就寫進目標專案的 `.tmp/` 並在回報裡寫明。第 5 節「跨專案派工的授權改看登記檔」改成「自動喚醒的 worker 授權見 `toolkit:team`」。
- [ ] **Step 2: dispatch.md**：「能自己做就不交回」拿掉「本機其他專案的需求或問題」與登記檔、跨專案收件兩句；新增一條「**工作卡**（`toolkit:team`）」寫三件事：會跨 session 的工作開工認領或建卡；碰到不屬於自己卡的事（含別的專案）先 `route` 照結果交辦，不叫使用者轉貼；收工前更新卡。驗（在 setup 的 home 目錄跑）：`python -c "print(len(open('rules/dispatch.md',encoding='utf-8').read()))"` ≤ 1782。
- [ ] **Step 3: 全域掃描殘留**：Grep `xdispatch|dispatch-registry|跨專案收件|XDEPTH` 於 `plugins/`、`setup/`、`docs/`（排除 CHANGELOG、specs、plans）→ 0 筆。
- [ ] **Step 4: 版號與 CHANGELOG**：用 `release-plugin` skill 把 toolkit 0.49.0 → 0.50.0（三處同步）；CHANGELOG 起因寫「使用者當傳話筒、session 離線後事情沒人接（Session 團隊設計 2026-12-07 的痛點 1、4）」，並列 BREAKING-ish 說明「xdispatch.py 與 dispatch-registry 範本移除，改用 team route」。feature.md M2 勾 `[x]`（附 toolkit 0.50.0），「完成 2／共 3」。
- [ ] **Step 5: 驗證**：`python scripts/ci/validate.py`、`python scripts/ci/test_validate.py`、CI 同款「Plugin 腳本測試」迴圈與 `python -m pytest plugins/toolkit/hooks/tests`，各自落檔看 exit code（已知 `test_ensure_deps.py::test_auto_install_success` 在 Windows 失敗，不修）；description 總字數 ≤ 1585。
- [ ] **Step 6: Commit**（單一 commit，逐檔 add，`git status` 確認後 commit；repo 規定改 skills 要同 commit bump 版號）

### Task 6: 本機實測（設計驗收 3–6）

狀態目錄一律 `AGENT_TEAM_DIR=<scratchpad>/m2-state`，不寫真的 `%LOCALAPPDATA%\agent-team`。

- [ ] **驗收 3 send**：本 session 以 `--name <自己的 ListAgents 名稱>` 持有 `plugharbor--m2-send` 卡（keywords `請假申請`）；以另一個 `--sid` 跑 `route --text "請假申請那邊的欄位要加一個"` → `send`；`deliver` → 收件匣一行、帳本 `send`、`send_to` 是本 session 名稱；照輸出呼叫 SendMessage 給自己確認位址可用；勾掉收件匣。⚠️ 「另一個真實 session 收到後自己處理」由驗收 4 的真 worker 涵蓋。
- [ ] **驗收 4 wake**：建 `plugharbor--m2-wake` 空缺卡（repo＝plugharbor，已信任），收件匣事項為「在卡的進度寫一行『wake 實測 OK』，不要改任何 repo 檔案」；本 session `deliver --name <自己>` → 真的 spawn 一個 Herdr pane（sonnet／medium）。確認：新 session 認領、寫進度、勾收件匣、釋放卡、SendMessage 回本 session；帳本有 `wake`＋`spawned`；`notify` 文字照發 PushNotification。之後 `mux.py close <pane>` 並驗 `mux.py alive` 回 false。
- [ ] **驗收 5 上限**：`limits.json` `max_live_panes: 1`，fake 活 pane 下兩次 wake → 第二次 `limit`；`AGENT_TEAM_DEPTH=2` → `limit/depth`（可用單元測試結果＋一次 CLI 實跑）。
- [ ] **驗收 6 退化**：`MUX_BACKEND=none` 跑 deliver → `limit/no_mux`，事項在收件匣；以 SessionStart payload 跑 `hooks/team-context.py` → 摘要顯示收件匣件數。
- [ ] 清掉實測卡（本機狀態目錄在 scratchpad），確認自己開的 pane 已關。

### Task 7: 自審、推送、收尾

- [ ] `/code-review` 自審並修正（修正後重跑 Task 5 Step 5）。
- [ ] `tower.py land-check` → 0；`git push origin HEAD:main`；`gh run watch` 看 CI。
- [ ] `tower.py landed`、`release`；寫結果檔 `.tmp/20261207-session-team/result-m2.md`，SendMessage 給派工方。

## 偏離設計之處（先列，實作中有新增再補）

- `deliver` 只寫收件匣，不寫討論串（討論串屬 M3）。
- 不在 herdr 時 route／deliver 回 `limit`（`limit: no_mux`），行為同設計的「只 deliver」，用同一種 action 讓呼叫端只要處理一種「排隊」。
- wake 由腳本自己 spawn 與送 prompt（設計寫 deliver 回傳指令），理由：上限檢查、帳本與 spawn 在同一處，模型少走兩步、不會漏記帳。
- 帳本一次 wake 寫 2 行（`wake`＋`spawned`／`wake_failed`），先寫預約行，讓並行的 wake 在鎖內看得到冷卻與 pane 數。
- xdispatch 與 dispatch-registry 範本刪除（理由見上）。
