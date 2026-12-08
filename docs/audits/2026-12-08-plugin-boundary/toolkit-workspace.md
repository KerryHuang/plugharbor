# toolkit／workspace 健檢報告

範圍：`plugins/toolkit`（11 skill、5 agent、35 條 hook 指令、5 條 guard）與 `plugins/workspace`（13 skill、5 條 hook）。
方法：逐一讀 SKILL.md 與主要 references、每支 hook 腳本檔頭與常數、`hooks.json`、`scripts/ci/shared-copies.json`、`setup/` 的引用點。
標 ⚠️ 的是沒驗證到的。證據格式 `路徑:行號`，路徑相對 ``。

分級：A 通用（公司可直接用）／B 可設定（有設定檔或常數，公司改值即可）／C 寫死個人偏好或個人工具，公司應自做。

---

## 0. 結論

1. **toolkit 實際是 6 個不相干的能力塞在一起**，且 plugin 層級沒有任何 hook 開關。公司版「只要 git 紅線 guard」目前做不到，只能整包裝或整包不裝（見 §4）。
2. 公司真正能直接沿用的 toolkit 內容很少：`guard.py` + 2 條 git guard、`loop-guard`、`notification.sh`、agent-system 治理那一群（config-doctor、context-diet、tidy-memory、feedback-review、retrospective）。其餘都綁 herdr、個人對話風格或個人 workflow。
3. 最該先處理的是「個人對話風格 hook」：`ask-question-guard`、`text-question-guard`、`reply-language-guard`（兩處）、`auto-session-title`、`compact-context`、`context-size-reminder`。它們裝了就對所有人生效，且字串與判準寫死繁中與「（推薦）」格式。
4. workspace 的 13 個 skill 有 8 個是 A（git 與工程基礎），其餘 5 個（unattended、agent-orchestration、context-hygiene、project-setup、dual-tool-mirror）不屬於「任何專案都用得到」。
5. **三組重複**：(a) `agent-orchestration` §0 派工表 ≈ setup 的 home 目錄 `rules/dispatch.md` ≈ `agent-dispatch` §2；(b) `context-hygiene` ≈ `toolkit:handoff` ≈ `context-size-reminder` hook，兩份「/clear 後的 brief 範本」各寫一套；(c) `project-setup/scripts/mirror.py` 與 `dual-tool-mirror/scripts/sync-codex-mirror.mjs` 兩套實作同一件事、語意相反（symlink 不覆寫 vs 複製進版控）。
6. **未受同步檢查的複製品**：`self-rotate.sh`（94 行）與 `worker_ctx.py`（43 行）在 `toolkit` 與 `workspace/skills/unattended/scripts/` 逐位元組相同（md5 一致），但不在 `scripts/ci/shared-copies.json`，只有 `mux.py` 在。改一邊另一邊不會被 CI 抓到。
7. **規則自相矛盾**：`context-hygiene` 寫「禁止在 hook 或自動化機制注入 /clear」（`workspace/skills/context-hygiene/SKILL.md:40,163-164`），但 `toolkit:handoff` 的 `self-rotate.sh` 與 workspace 的 autopilot hook 正是自動送 `/clear`（`toolkit/skills/handoff/SKILL.md:47-53`）。
8. 小瑕疵：`workspace/README.md` 標題寫「Skills（14）」，實際 13 個；plugin.json description 沒涵蓋 unattended、dual-tool-mirror、project-setup、cross-platform 與 autopilot hook。

---

## 1. toolkit

### 1.1 skill（11）

| skill | 核心職責 | 行數 | 過寬？ | 公司版 | 建議 |
|---|---|---|---|---|---|
| agent-dispatch | 把任務路由到某個 agent CLI／模型並收結果 | 180＋5 refs＋5 支 script（`mux.py` 678 行） | **是**：一個 skill 含 4 件事——查表路由與額度（§1、§7）、短問答（§3）、跨家族審查挑人（§4）、herdr pane 長任務（§5-6，約 55 行，`references/herdr-long-task.md` 124 行又寫一遍）；另有 §8 換模交棒、跨專案收件。全目錄出現 herdr／Herdr 254 次 | **C**（herdr、hc、四 CLI 並用、claude-api 計費路徑）；路由表 B- | 拆：路由＋短問答＋審查留 `agent-dispatch`；herdr pane 步驟（§6）整節搬進既有 `references/herdr-long-task.md`，SKILL 內留 3 行指路；§8 移到 `references/handoff-protocol.md`（已 21 行）。公司若只用 Claude Code，整個不裝 |
| agent-mesh-check | 驗證本機各 agent CLI 裝好、登入、可互叫 | 42 | 否 | C（四 CLI 假設）；agent-dispatch 的 `route.mjs:9,111` 以相對路徑 import 它的 `clis.mjs`／`mesh.mjs` | 保留，與 agent-dispatch 同進退 |
| team | 跨 repo 工作卡：認領、轉交、自動喚醒 | 144＋`team.py` 743＋`teamlib.py` 697 | 偏寬：卡片租約、名冊看板、route/deliver 轉交、wake 開 pane、上限帳本五件事 | C（個人多 session 協作；wake 靠 herdr pane，`team.py:34-35` 相對路徑指到 agent-dispatch 的 `mux.py`、`routing.json`，`teamlib.py:657-663` 讀 agent-dispatch 的額度狀態檔） | 保留但標「實驗」；與 tower 同組（`team.py:39` import tower） |
| tower | 同 repo 多 session 登記改動範圍、落地前核對撞檔 | 121＋`tower.py` 639 | 否 | B：與 herdr 無關，純 git；但 `tower.py:24,265,398` 寫死個人 `docs/feature.md` 🚧／`[x]` 慣例（對應使用者 `superpowers.md` 規則），共用檔清單可由 `.plugharbor/tower.yml` 設定 | 保留；feature.md 檢查抽成設定開關。公司若一人一機、不開多 worktree，價值低 |
| handoff | 任務未完時寫交接檔，在 herdr 內自動 /clear 接回 | 65 | 否，但兩件事：寫交接檔（A）、herdr 自動換 session（C） | 寫交接檔 A；自動換新 C。**本機已 `off`**，`setup/config/claude-settings.template.json:68` 範本也預設 off | 交接檔部分併入 `context-hygiene`（見 §3.1）；self-rotate 留在派工群。範本預設 off 卻被 `compact-context.py:27` 指名要 agent 去讀它，邏輯不一致 |
| config-doctor | 健檢 user 層與專案層 Claude Code 設定，分級報告、拍板、修復、重掃 | 104＋`health_scan.py` 250＋`hardcode_scan.py` 72 | 否（單一流程，五個 Phase） | A/B：多 CLI 部分（Codex、agy、pi）是可選；本身無 herdr 依賴 | 保留。與內建 `/doctor` 的分工已寫明（SKILL.md:12-16） |
| context-diet | 量測並壓縮每個 session 無條件載入的設定 | 80＋`measure.py` | 否 | A | 保留；與 config-doctor 同屬治理群。`context-hygiene/references/config-layering.md`（36 行，講設定分層）與它同題，應搬進來 |
| feedback-review | 處理 hook 收集的使用者糾正佇列，分群、人審、記帳 | 120＋3 refs | 否 | B：依賴 `feedback-capture` hook，偵測規則寫死繁中（`feedback-capture.py:19-27`） | 保留，與兩支 hook 一起搬 |
| retrospective | 檢討 agent 工作流程／plugin，驗上一輪指標、記帳 | 193＋3 refs | 偏寬（193 行，Step 0-N 多階段） | B：設定在 `.plugharbor/toolkit.yml` 的 `retrospective.path`（這個檔目前只有這一個鍵）。與 feedback-review 共用 `references/improvement-loop.md` | 保留，治理群 |
| tidy-memory | 整理 auto-memory：結構、體積、過時與重複 | **276**（接近 300 上限） | **是**：Task 1~6 六個子任務 + `--sessions`／`--session` 模式 | A | 抽離 `--session` 的能與不能（SKILL.md:15-35，約 20 行屬 FAQ）進 references |
| transcribe | 本機錄音、轉逐字稿；線上會議顧問「小小」 | 84＋`transcribe.py` 1030＋`advisor.py` 629 | **是**：轉錄／麥克風錄音／系統音錄製／會議顧問四件事 | 轉錄 A；錄音 B；`advisor.py`（BlackHole、`say`、「嘿，小小」）C | 獨立成 plugin（見 §2）；與其他 skill 零依賴，`validate.yml:31,58` 已把它的測試單獨處理 |

### 1.2 agent（5）

| agent | 職責 | 判斷 |
|---|---|---|
| claudemd-reviewer、rule-reviewer、skill-reviewer、subagent-reviewer、hook-reviewer | 審 CLAUDE.md／rule／skill／subagent／hook 的品質 | 只有 `config-doctor` Phase 3 派它們（`config-doctor/SKILL.md:68`、`references/review-checklist.md:3`），卻因放在 toolkit 讓 5 個英文 description 進**每個 session** 的 agent 清單。來源是 rcc plugin（`agents/NOTICE.txt`，MIT）。建議跟 config-doctor 一起進治理群 plugin，且改成不常駐（現況 `setup/adapters/sync-user.mjs:153,161` 還把它們同步到 Codex，搬家要改這兩處） |

### 1.3 hook（35 條指令，26 支腳本）

`hooks/hooks.json` 共 35 條，同一腳本掛多個事件（`tower-track` 4 條、`scratch-ledger` 3 條、`disabled-skills`／`loop-guard`／`reply-language-guard`／`notification.sh` 各 2 條）。群組代號：G=通用護欄、S=個人對話風格、D=派工與多 session、M=agent-system 治理、T=暫存生命週期、L=lifecycle。

| # | 事件／matcher | 腳本 | 做什麼 | 群 | 寫死的個人環境 | 級 |
|---|---|---|---|---|---|---|
| 1 | PreToolUse `Agent` | agent-model-guard.py | 通用 subagent 沒填 model 就補 `sonnet` | D | 個人額度政策：`agent-model-guard.py:12-13` | C |
| 2 | PreToolUse `Skill` | implement-gate.py | 有 `.plugharbor/lifecycle.yml` 的 repo，首次呼叫 superpowers 規劃／執行 skill 先擋，叫去 `lifecycle:implement` | L | 寫死 `superpowers:*` 與 `lifecycle:implement`：`implement-gate.py:19-24`；狀態寫 `~/.claude/implement-gate/`。無設定檔的 repo 不作用 | B（應屬 lifecycle） |
| 3 | PreToolUse `Bash\|Write\|Edit\|MultiEdit` | guard.py | 讀 `guards/*.md` 三層（plugin／`~/.claude/guards`／`<專案>/.claude/guards`）攔截 | G | 無（引擎）；同名檔後讀者覆寫；action 只有 deny／ask（`guard.py:52`），無法「關閉」，只能用永不命中的同名檔蓋掉 | A |
| 4 | PreToolUse `Bash\|PowerShell` | reply-language-guard.py | 工具呼叫的 `description` 是英文就 deny 要求改寫 | S | 假設使用者要求 CJK 回覆；`reply-language-guard.py:18` | C |
| 5 | PreToolUse `AskUserQuestion` | ask-question-guard.py | question <40 字、選項 description <15 字、沒標「（推薦）」就 deny | S | 使用者 `communication.md` 的格式：`ask-question-guard.py:13-16`；另夾帶無人值守分支 `:65-66`（讀 `AGENT_DISPATCH_UNATTENDED`） | C |
| 6 | PreToolUse `.*` | tower-track.py | 更新航班心跳；team 卡續約 | D | 每個工具呼叫都起一次 python | B |
| 7 | PreToolUse `Bash` | tower-landing.py | commit／merge／push 預設分支前跑 land-check，可 deny／ask | D | 無個人路徑；無航班時靜默 | B |
| 8 | PostToolUseFailure | loop-guard.py | 同一失敗指紋第 3 次注入「停下重估」 | G | 提示字串繁中 | A |
| 9 | Notification | notification.sh notify | 等你回應時桌面通知＋音效 | G | herdr 內直接退出：`notification.sh:9-10`（個人環境分支） | A |
| 10 | Stop | notification.sh | 完工桌面通知 | G | 同上 | A |
| 11 | Stop | context-size-reminder.py | context >250K 提醒換題 /clear，之後每 +150K 再提 | S | 門檻對應使用者 `autoCompactWindow`：`context-size-reminder.py:17-18` | C |
| 12 | Stop | reply-language-guard.py | 使用者 CJK 提問、回覆有整段英文就 block 一次 | S | 同 #4 | C |
| 13 | Stop | text-question-guard.py | 回合以「？／?」結尾又沒呼叫 AskUserQuestion 就 block | S | 使用者「一律用 AskUserQuestion」規則；**英文句子也會被擋** | C |
| 14 | Stop | dispatch-stop-guard.py | 被派出的 worker 沒寫結果檔就想結束時擋 | D | 只在 `AGENT_DISPATCH_RESULT` 設定時作用 | B |
| 15 | Stop | herdr-tab-title.py | Herdr.app 內把 session 標題同步成分頁名 | D | `hc`／Herdr.app：`herdr-tab-title.py:19,22,54` | C |
| 16 | Stop | tower-track.py | 同 #6 | D | | B |
| 17 | UserPromptSubmit | auto-session-title.py | 套用上一回合「建議 session 標題…：/rename」 | S | 吃使用者自訂的句型：`auto-session-title.py:25` | C |
| 18 | UserPromptSubmit | feedback-capture.py | 糾正語句寫入 `~/.claude/feedback-loop/queue.jsonl` | M | 繁中糾正詞表：`feedback-capture.py:19-27` | B |
| 19 | UserPromptSubmit | loop-guard.py | 換 user 訊息歸零計數 | G | | A |
| 20 | UserPromptSubmit | disabled-skills.py | 被 /doctor 停用的 plugharbor skill，命中觸發詞時提示 | M | `MARKETPLACE = "plugharbor"`：`disabled-skills.py:23`；公司 marketplace 改名就失效 | B |
| 21 | UserPromptSubmit | tower-track.py | 同 #6 | D | | B |
| 22 | SessionStart | herdr-env-context.py | herdr 內告知 agent「不必檢查能否開 pane」；Herdr.app 內記 session id | D | `HC_TERMINAL_ID`、`HERDR_*` | C |
| 23 | SessionStart | disabled-skills.py | 同 #20，開場一行名稱 | M | 同 #20 | B |
| 24 | SessionStart | tower-context.py | 有在飛航班就印一行摘要 | D | | B |
| 25 | SessionStart | team-context.py | `/clear` 後接續持有卡；有卡印一行 | D | | B |
| 26 | SessionStart | memory-context.py | Codex／agy 唯讀看 Claude auto-memory 索引 | M | 多 CLI 共用記憶（plugharbor#72）；Claude 下不輸出 | B |
| 27 | SessionStart `startup` | feedback-reminder.py | 佇列 ≥10 筆或 ≥7 天提醒跑 feedback-review | M | `feedback-reminder.py:16` 門檻 | B |
| 28 | SessionStart `startup` | retro-due-reminder.py | 指標到期提議 retrospective | M | 讀 `.plugharbor/toolkit.yml`；沒設定靜默 | B |
| 29 | SessionStart `startup` | scratch-ledger.py | 列出過期暫存、提議全區掃描 | T | `.tmp`／`.superpowers`：`scratch-ledger.py:28`（582 行） | C |
| 30 | SessionStart `compact` | compact-context.py | 壓縮後提醒沿用使用者語言與格式，並提示換 session | S | 繁中字串、指向 handoff skill：`compact-context.py:16,27` | C |
| 31 | PermissionRequest `Bash` | rm-scratch-allow.py | rm 目標全在暫存區就自動核准 | T | `.tmp`／`.superpowers`：`rm-scratch-allow.py:23`；與 workspace:tmp-scratch 成對 | C |
| 32 | PostToolUse `Edit\|Write\|MultiEdit` | tower-track.py | 記錄改動、撞檔提醒 | D | | B |
| 33 | PostToolUse `SendMessage` | send-retry-hint.py | 收件人找不到時提示用 ListAgents 重送 | D | 針對 agent-dispatch／team 的回報機制 | B |
| 34 | PostToolUse `Write\|Edit\|MultiEdit\|NotebookEdit\|Bash` | scratch-ledger.py | 新暫存資料夾標記並提示補用途 | T | 同 #29 | C |
| 35 | SessionEnd | scratch-ledger.py | 記錄暫存大小 | T | 同 #29 | C |

數量：G 5、S 7、D 12、M 6、T 4、L 1，合計 35。

**效能提示**（由 `hooks.json` matcher 推算，非實測）：一次 Bash 工具呼叫要起 6 個 python 程序（PreToolUse：guard、reply-language-guard、tower-track、tower-landing；PostToolUse：scratch-ledger、workspace 的 autopilot）。一次 Stop 起 8 個（toolkit 7＋autopilot）。`run-py.sh:6-8` 註解自己寫 Windows 上每支 hook 冷啟動約 0.45 秒。把不相干的 hook 拆成不同 plugin 讓公司可以不裝，是最直接的減量。

**跨群共用的環境變數契約**：`AGENT_DISPATCH_UNATTENDED` 被 5 支分屬不同群的 hook 讀取（ask-question-guard:65、text-question-guard:57、disabled-skills:285、scratch-ledger:406、tower-landing:230），另有 dispatch-stop-guard 讀 `AGENT_DISPATCH_RESULT`。拆 plugin 時這是介面而非相依：變數沒設就不作用，不需要對方 plugin 存在，但要寫進文件。

### 1.4 guard（5 條）

| guard | 動作 | 級 |
|---|---|---|
| git-add-all | deny `git add -A`／`.`／`--all` | A |
| git-destructive | ask force push、`reset --hard`、`clean -f` | A |
| herdr-tab-create | ask `herdr tab create` | C |
| herdr-pane-run-agent | deny `herdr pane run … claude\|codex\|agy\|pi` | C |
| hc-run-agent | deny `hc run … claude\|codex\|agy\|pi` | C |

`guard.py` 讀 plugin 內所有 `guards/*.md`（`guard.py:58-62`），沒有「只載入某幾條」的選項。公司版若只要前兩條，只能在 `~/.claude/guards/` 或專案 `.claude/guards/` 放 3 個同名但 pattern 永不命中的檔去蓋掉 herdr 類（笨辦法）。⚠️ 注意 guard 只讀「自己所在 plugin」的 `guards/`（`guard.py:126`），公司另做的 plugin 帶的 guard 不會被讀到，只能放 `~/.claude/guards` 或專案層。

---

## 2. toolkit 該不該拆：該，建議拆 5 份

判斷依據：(1) 6 個能力之間沒有共用程式（G、S、M、T 群皆不 import 其他群的 skill 腳本）；(2) 真正的緊耦合只在 D 群內部（hook 以 `parents[1]/"skills"/…` import `tower`、`team` 的腳本：`tower-context.py:8`、`team-context.py:13-15`、`tower-track.py:17`、`tower-landing.py:25`；`team.py:34-39`、`route.mjs:9,111`）；(3) 公司只想要 G。

| 新 plugin（暫名） | 含 skill | 含 hook（# 對照 §1.3） | 含 guard／agent | 公司版 |
|---|---|---|---|---|
| **guardrails**（通用護欄） | — | #3 guard.py、#8＋#19 loop-guard、#9＋#10 notification.sh | guard：git-add-all、git-destructive；`pi/guard.ts`、`pi/guard-core.mjs` | **直接用**。5 條 hook entry，無個人設定 |
| **agent-ops**（派工與多 session；也可沿用 `toolkit` 名） | agent-dispatch、agent-mesh-check、team、tower、handoff（＋由 workspace 搬來的 unattended） | #1、#6、#7、#14、#15、#16、#21、#22、#24、#25、#32、#33（共 12，另加 workspace autopilot 5 條） | guard：herdr-tab-create、herdr-pane-run-agent、hc-run-agent | 公司自做或不裝；若同樣用 herdr 才有意義 |
| **agent-governance**（agent-system 治理） | config-doctor、context-diet、tidy-memory、feedback-review、retrospective、（由 workspace 併入的）context-hygiene | #18、#20、#23、#26、#27、#28（共 6） | 5 支 reviewer agent；`references/improvement-loop.md` | 大部分 A/B。`disabled-skills` 的 `MARKETPLACE` 改成可設定；`feedback-capture` 詞表改成可設定 |
| **session-style**（個人對話風格） | — | #4、#5、#11、#12、#13、#17、#30（共 7） | — | **公司自做**：把「繁中、（推薦）、一律用 AskUserQuestion」換成公司版風格，或乾脆不裝 |
| **transcribe**（錄音轉錄） | transcribe | — | — | 轉錄 A；`advisor.py` 另當 C。可考慮併進 `discovery`（會議記錄，discovery 已引用 `toolkit:transcribe` 6 次） |
| 搬到 workspace | — | #29、#31、#34、#35 scratch-ledger／rm-scratch-allow（與 `tmp-scratch` skill 成對，`tmp-scratch/SKILL.md:50,57` 已寫「裝了 toolkit 時…」） | — | B |
| 搬到 lifecycle | — | #2 implement-gate | — | 它的作用條件就是「有 lifecycle.yml」，lifecycle 是專案層 plugin，裝的地方剛好就是需要它的地方；搬了之後 toolkit 不再有任何對 lifecycle 的引用 |

### 拆分成本

| 項目 | 內容 | 輕重 |
|---|---|---|
| plugin 命名與引用 | 其他 plugin 引用 `toolkit:*` 共 77 次：`agent-dispatch` 41、`handoff` 9、`tower` 8、`team` 7、`transcribe` 6、`retrospective` 4、`feedback-review` 1、`claudemd-reviewer` 1。若 D 群沿用 `toolkit` 名，只需改 transcribe／retrospective／feedback-review／reviewer 共約 12 處；若全部改新名約 77 處加 `claude-settings.template.json:68` 的 `toolkit:handoff` 鍵 | 輕（沿用 toolkit 名）／中（全改名） |
| 相對路徑 import | D 群內部的 team→agent-dispatch、agent-dispatch→agent-mesh-check、hook→tower／team 都在同一 plugin 內，**不需動**。要動的只有兩處跨群：`compact-context.py:27`（S 群指到 handoff 的 SKILL.md，需改成「找得到才指路」）、reviewer agent 與 `sync-user.mjs:153,161` 的路徑 | 輕 |
| hook 測試 | `hooks/tests/` 27 個檔集中一處；`validate.yml:31,57-58` 寫死 `plugins/toolkit/hooks/tests` 與 transcribe 測試。拆後要逐 plugin 加 CI 行。`test_mux_parity.py` 把 `herdr-env-context.py`、`mux.py`、`bg.mjs` 綁在一起，三者都在 D 群，不受影響 | 中 |
| `run-py.sh` 複製 | 已有 toolkit↔workspace 共用組（`shared-copies.json`），新增 3 個帶 hook 的 plugin 就要加 3 份 | 輕 |
| `mux.py` 複製 | 已複製到 6 個 plugin（toolkit、workspace、lifecycle、tickets、discovery、delivery），有同步檢查。unattended 搬進 agent-ops 後 workspace 這份可刪，少 1 份 | 輕（還變少） |
| 版號與 README | 每個新 plugin 要 plugin.json、marketplace.json、根 README 表、CHANGELOG；validate.py 全會檢查 | 中（機械） |
| `setup/` | `lib.sh:35` `PH_USER_PLUGINS`；`install.sh:202,390,396` 把「toolkit 裝好才移除舊 guard」寫死成 toolkit（應改指 guardrails）；`setup/tests/install.sh` 7 處 toolkit 斷言；`docs/agent-parity.md` 的 toolkit hook 對照表 | 中 |
| pi 打包 | `toolkit/package.json` 的 `pi.skills`／`pi.extensions` 要跟著 guard.ts、memory.ts 分到對應 plugin | 輕 |
| 狀態資料 | `~/.claude/feedback-loop/`、`scratch-ledger/`、`context-reminder/`、`agent-team/`、`agent-dispatch/` 都不含 plugin 名，**拆分不影響既有資料** | 無 |
| 既有安裝 | 使用者的 `enabledPlugins`、`skillOverrides`（本機有 `toolkit:handoff`、`workspace:agent-orchestration` 兩個 `off`）鍵含 plugin 名；改名要寫遷移說明 | 中 |

建議順序：先拆**不改名**的三刀（transcribe 獨立、scratch hook 搬 workspace、implement-gate 搬 lifecycle），這三刀不碰 `toolkit:*` 引用；再做 guardrails／agent-governance／session-style 三個新 plugin（從 toolkit 抽出，toolkit 留下 D 群）；最後才決定 toolkit 要不要改名為 agent-ops。

---

## 3. workspace

### 3.1 skill（13）

| skill | 核心職責 | 行數 | 過寬？ | 公司版 | 建議 |
|---|---|---|---|---|---|
| commit | 同步基底、查文件與安全、Conventional Commits 提交 | 117＋1 ref | 否 | B：`.claude/commit-checklist.md` 是客製點（SKILL.md:9）。寫死：Git Flow 與「`-n` 跳過 tag、交給 Semantic Release」（`:96-107,112`）、scope 範例 domain／application／persistence（`:88-89`） | 保留；Git Flow 與 scope 範例移進 references。步驟 8「提交前出示訊息供確認」與「自動流程中也用」（description）矛盾，需指明無人值守時跳過 |
| worktree | git worktree 建立／切換／移除 | 153 | 否 | A（命名表標明範例）。與 superpowers:using-git-worktrees、內建 `EnterWorktree` 重疊 | 保留；`SKILL.md:25` 已寫「有內建工具就優先」，可再縮 |
| submodule-relay | submodule 容器的 commit→push→bump pointer | 125 | 否 | A | 保留 |
| triage-branch-cleanup | 跨 branch／worktree／PR／ticket 盤點可清理者 | 153 | 否 | A（缺 `gh`／`glab`／`jq` 時有降級說明） | 保留 |
| tmp-scratch | 暫存檔放哪、怎麼命名、何時清 | 58 | 否 | B：`.tmp/<YYYYMMDD>-<slug>/` 是個人約定，但可當團隊約定；`:50,57` 引用 toolkit 的兩支 hook | 保留，併入 scratch hook 後成一個完整能力 |
| convention-first | 新增元件前先 grep 既有樣板，禁止單方引入新模式 | 84 | 否 | A | 保留（與 superpowers 無重疊） |
| cross-platform | 跨平台路徑、換行、大小寫、shell 差異 | 92＋`dotnet.md` | 否（`SKILL.md:17` 依偵測載入附錄） | A | 保留 |
| quality-check | 建置、測試、覆蓋率、問題排序 | 143 | **是**：前 40 行是通用「commit 前驗證原則」（A），後 100 行是 .NET 專用工作流（`dotnet restore/build/test`、`:44-47,51-64,121-130`）、Domain 90%／Application 85%／Infrastructure 75% 覆蓋門檻（`:76-79`）、固定報告模板（`:99-117`） | 前段 A；後段 **C（技術棧）** | 拆：前段（原則 1-7＋念頭對照表）留作通用 `quality-check`；後段搬進 `backend` plugin 的 .NET 附錄（`backend/references/stacks/dotnet.md` 已存在，`backend/skills/unit-testing/references/dotnet.md` 也有覆蓋率內容）。`:92` 的「品質分析型 subagent」repo 內沒有對應 agent |
| agent-orchestration | 多階段 agent chain 的交棒、輸出檔約定、清理、工作流展示 | 168 | **是**：派工判準＋output file 交棒＋階段性清理＋工作流展示＋subagent context 隔離＋心跳，六件事 | **C**；本機已 `off`（`workspace:agent-orchestration`）。§1 的路徑約定 `architecture/`、`domain-review/`、`code-review/round-{n}.md`（`:36-43`）在整個 repo 只有這個檔出現（grep 驗證），產生它們的 agent 已不存在 | **移除**。§0 已有 user 層 `dispatch.md`；§5 與 context-hygiene §4 逐字同一個「心理測試」；§7 心跳併入 unattended |
| context-hygiene | 長對話何時 compact／rewind／clear／派 subagent 的決策樹與提醒 | 173＋2 refs | **是**：六動作決策樹、官方指令教學（/compact 寫法、Rewind 選單、/btw，`:55-123`，內容是官方文件改寫）、搬 session（`references/move-session.md`）、設定分層（`references/config-layering.md`）、agent chain 交接衛生（`:129-136`） | A（內容通用）；但大半是 Claude 本來就知道的官方文件 | 縮到約 60 行：保留決策樹與提醒觸發表；刪官方教學；`move-session.md` 搬 agent-governance；`config-layering.md` 搬 context-diet；§3「/clear 後 brief 範本」改指向 handoff 的五節範本（兩份範本現在不一致） |
| unattended | 使用者離開時連續推進工作單元、記帳、交回來報告；含「自動駕駛」 | 95＋4 refs＋5 script＋`autopilot.py` 595 | **是**：無人值守流程、自動駕駛（照 roadmap）、派工路由（走 API 或訂閱）、速度規則、換 session，且 SKILL.md 單行長達數百字（如 `:45`） | **C**：訂閱／API 計費（`references/dispatch.md:3`）、macOS `caffeinate`／`pmset`（`SKILL.md:23,82`）、herdr 換手（`references/autopilot.md:75`）、依賴 tower／agent-dispatch／`lifecycle:domain-advisor`。專案客製點 `.plugharbor/unattended.md` 是 B（`references/project-config.md`） | 搬進 agent-ops（它幾乎每步都叫 `toolkit:*`）；搬後可刪 workspace 內 `mux.py`、`self-rotate.sh`、`worker_ctx.py` 三份複製 |
| project-setup | 在新目錄或接手 repo 補裝專案層設定 | 35＋3 refs＋`detect.py`、`mirror.py`、`vendor.py` | 否（職責清楚） | **C**：需求→plugin 對照表是 plugharbor 的 plugin 名（`references/flow.md:3` 表）、`detect.py` 的 `SIGNAL_PLUGINS`、呼叫 plugharbor clone 的 `setup/install-project.sh`（`flow.md:5`）。沒有 plugharbor 就跑不起來 | 與 plugharbor 的 `setup/` 同一個擁有者；公司版要自寫對照表。搬出 workspace |
| dual-tool-mirror | 讓 Claude Code 與 Codex 共用 `.claude/` 設定的鏡像腳本 | 81＋3 腳本 | 否 | B（腳本通用，只在雙工具時有用） | 搬出 workspace 與 project-setup 同處；**與 `project-setup/scripts/mirror.py` 合併成一套**（現況：mirror.py 建 symlink 不覆寫並可寫 `.git/info/exclude`；sync-codex-mirror.mjs 複製並要求 commit，兩者都寫 `.agents/skills`，同一個專案兩者並用會互相覆蓋或略過） |

### 3.2 hook（5 條，全是 `autopilot.py`）

| 事件 | 做什麼 | 級 |
|---|---|---|
| UserPromptSubmit | 偵測「繼續自動駕駛」等短句啟用狀態檔 | C |
| PostToolUse `Bash\|Write\|Edit\|MultiEdit\|Agent` | commit 邊界超過 ctx 門檻時提醒換手 | C |
| PreCompact `auto` | 同上 | C |
| Stop | 有 worker 在跑而帳本沒有合格空檔紀錄時 exit 2 擋；啟動閒置看門狗 | C |
| SessionEnd | 清狀態 | C |

腳本 595 行，設定 `hooks/autopilot.json`（`ctx_limit`、`idle_minutes`、`max_wakes`）可被專案 `.plugharbor/autopilot.json` 覆寫（B）；但非自動駕駛的 session 每次也要起 python 判斷。plugin.json description（`plugins/workspace/.claude-plugin/plugin.json:4`）沒提這個 hook。

### 3.3 workspace 怎麼切

| 切法 | 內容 |
|---|---|
| **workspace**（留下，「通用工程基礎」） | commit、worktree、submodule-relay、triage-branch-cleanup、tmp-scratch（＋scratch-ledger、rm-scratch-allow 兩支 hook）、convention-first、cross-platform、quality-check（縮成通用前段）。8 個 skill，全 A/B |
| 搬 **agent-ops** | unattended＋autopilot hook（5 條）。移除 workspace 內 3 份複製（`mux.py` 678 行、`self-rotate.sh`、`worker_ctx.py`） |
| 搬 **agent-governance** | context-hygiene（縮短後）＋它的兩個 reference |
| 搬 **project-bootstrap**（新，plugharbor 專用） | project-setup、dual-tool-mirror（合併鏡像腳本） |
| 刪除 | agent-orchestration |
| 搬 **backend** | quality-check 的 .NET 工作流與覆蓋率門檻 |

跨 plugin 反向依賴：`backend`→workspace 8 次、`frontend`→workspace 5 次、`lifecycle`→workspace 13 次，被引用的多半是 `commit`、`worktree`、`quality-check`、`tmp-scratch`（lifecycle/release 以 `workspace:quality-check` 做 release gate，`lifecycle/skills/release/SKILL.md:73`），這些都留在 workspace，引用不變。

---

## 4. 公司版只裝一部分：現況做不到

查證：

- `toolkit/hooks/hooks.json` 35 條全部無條件註冊；`workspace/hooks/hooks.json` 5 條同。沒有 per-hook 的環境變數開關或設定檔。grep 全部 hook 的 `os.environ`，只看到測試用的路徑覆寫與 `AGENT_DISPATCH_*`／`HC_TERMINAL_ID`／`HERDR_*` 行為判斷，沒有 `DISABLE`／`SKIP` 類變數。
- `.plugharbor/toolkit.yml` 目前只有 `retrospective.path`／`units_glob` 兩個鍵（`retro-due-reminder.py:28`、`retrospective/SKILL.md:30-36`），與 hook 開關無關。
- 安裝層級的選擇只有「plugin 整包」：`setup/lib.sh:35` 的 `PH_USER_PLUGINS`、`PLUGHARBOR_PLUGINS` 環境變數（`README.md:32`）。
- ⚠️ 未驗證：Claude Code 本身是否支援在 settings 停用單一 plugin hook（我只確認 repo 與本機 `~/.claude/settings.json` 沒有這種設定，未查官方文件）。

目前**事實上自動失效**（裝了也不作用）的 hook，公司不用管：implement-gate（沒 `lifecycle.yml`）、tower／team 系（沒航班沒卡就靜默）、herdr 系（無 `HC_TERMINAL_ID`）、dispatch-stop-guard（無 `AGENT_DISPATCH_RESULT`）、retro-due-reminder（無 `toolkit.yml`）、disabled-skills（`MARKETPLACE` 對不上就空轉）。

裝了就**對所有人生效**的個人風格 hook：#4、#5、#11、#12、#13、#17、#30（S 群）、#1 agent-model-guard、#18 feedback-capture（會把使用者話語寫進 `~/.claude/feedback-loop/queue.jsonl`）、#29-#35 scratch 系、#26 memory-context。其中 #5 與 #13 最強勢：
- `ask-question-guard.py:13-16`：任何 AskUserQuestion 不含全形「（推薦）」或「（預設）」就 deny，包含 superpowers 的英文提問。
- `text-question-guard.py:20-25`：任何回合以 `?`／`？` 結尾而沒呼叫 AskUserQuestion 就 block，英文句子也算。

---

## 5. 重疊判斷

### 5.1 context-hygiene vs toolkit:handoff／context-diet

| 重疊點 | 證據 | 判斷 |
|---|---|---|
| 「/clear 後貼手寫 brief」兩套範本 | hygiene `:84-101` 三段式（任務背景／已知事實／當前狀態）vs handoff `:25-38` 五節（目標與驗收／已完成／已拍板／試過排除／下一步） | 同一件事兩份範本，handoff 的較完整。保留 handoff 範本，hygiene 只留一行指路 |
| 「何時該換新 session」三處提醒 | hygiene 提醒觸發表（`:140-148`）、`context-size-reminder.py` Stop hook（250K）、使用者全域規則（200K 建議換） | 三個門檻互不一致（「相當長」／250K／200K）。以 hook 為單一來源，skill 只講判斷方式 |
| 自動 /clear 的許可 | hygiene `:40,163-164` 禁止；handoff `:47-53`、autopilot 允許且實作 | 矛盾。規則要改成「使用者在場一律問；無人值守或使用者先同意才自動換」 |
| 設定層級 | hygiene `references/config-layering.md` vs context-diet 的整個題目 | 同題，搬進 context-diet |
| subagent 心理測試 | hygiene `:103-119` vs agent-orchestration `:125-153`（同一句官方原話與同一張表） | 刪 agent-orchestration 的 |
| `move-session.md` | 與 context 衛生無關（搬對話檔到別的專案目錄） | 搬走，歸 session 管理（agent-governance 或 handoff） |

### 5.2 agent-orchestration vs agent-dispatch／team

| 重疊點 | 證據 |
|---|---|
| 派工判準表 | agent-orchestration `§0`（`:12-28`）、setup 的 home 目錄 `rules/dispatch.md`、agent-dispatch `§2`（`:34-37`）。三份寫的是同一個「小／subagent／獨立 worker」決策，用詞各異 |
| 「worker 卡住不替它回答」「暫存不自刪」 | agent-orchestration `:27-28`；agent-dispatch `:94`、`dispatch.md`；tmp-scratch 也寫 |
| 多階段交棒 | agent-orchestration `§1-2` 用 `<workdir>/…/round-{n}.md`；team 用工作卡收件匣；agent-dispatch 用結果檔。三種交棒機制，只有 agent-orchestration 的沒有任何程式或其他 skill 使用 |
| 完成後清理 | agent-orchestration `§3` 的「掃描階段性產物、問使用者刪」與 tmp-scratch、scratch-ledger 重疊 |
| 與 superpowers | `§6`（`:157`）自己寫「方法類以 superpowers 為準」；`dispatching-parallel-agents` 管平行判斷 |

判斷：agent-orchestration 沒有獨有內容（§4 工作流展示格式與 §7 心跳是僅存的），建議移除，§7 併入 unattended。

### 5.3 quality-check vs lifecycle:cleanup-audit vs superpowers:verification-before-completion

- **cleanup-audit** 已劃清界線：`lifecycle/skills/cleanup-audit/SKILL.md:3` 的 description 與 `:45` 明寫「建置失敗、測試失敗、型別錯誤交給 workspace:quality-check」。沒有實質重疊。
- **verification-before-completion** 與 quality-check 前段重疊：兩者都講「沒跑到就不能宣稱通過」。quality-check 的獨有價值是把它落成可操作規則：只跑專案自帶 script、子shell＋落檔、禁 `| grep`／`| tail` 吞 exit code、已知環境性失敗要有清單、hook 也是驗證的一部分（`quality-check/SKILL.md:14-30`）。這幾條同時也寫在使用者全域 `engineering.md` 的「驗證紀律」，等於三處。建議保留 quality-check 前段，明寫「在 superpowers:verification-before-completion 之上補專案 script 與 exit code 細則」，後段 .NET 內容搬走。
- **commit** 第 6 步依賴 quality-check（`commit/SKILL.md:18`），所以 quality-check 的前段必須保留在 workspace。

### 5.4 其他

- 「禁止 `git add -A`」寫在 6 處：`commit/SKILL.md:16,42,115`、`toolkit/guards/git-add-all.md`、使用者 `git-safety.md`、plugharbor `AGENTS.md`。guard 是強制，其餘是說明；AGENTS.md 要求「副本一起改」，目前沒有機械比對。
- 三種「handoff」概念並存：`toolkit:handoff`（清空接回）、`team` 工作卡（「卡本身就是常駐的交接檔」，`team/SKILL.md:10`）、`agent-dispatch/references/handoff-protocol.md`（換 CLI 或模型交棒）。名稱相同、機制不同，使用者易混。
- `tower` 與 `team` 的 hook 共用同一支 `tower-track.py`（`tower-track.py:1-14` 檔頭自述同時負責兩者），所以它們實際上不能拆開。

---

## 6. 建議彙整

| 對象 | 動作 | 理由 |
|---|---|---|
| toolkit | 拆成 guardrails／agent-ops（或沿用 toolkit）／agent-governance／session-style／transcribe，scratch hook 搬 workspace，implement-gate 搬 lifecycle | §2；公司只要 G 群時目前無法做到 |
| toolkit:agent-dispatch | 收斂：herdr 步驟搬 references，SKILL 留路由＋短問答＋審查 | 180 行含 4 件事 |
| toolkit:tidy-memory | 收斂：抽 `--session` 說明進 references | 276 行逼近上限 |
| 5 個 reviewer agent | 隨 config-doctor 搬走 | 只有一個 skill 用，卻常駐每個 session |
| workspace:agent-orchestration | 移除 | 無獨有內容、約定無人使用、本機已停用 |
| workspace:context-hygiene | 縮到 ~60 行，與 handoff 範本統一，修正「禁止 hook 注入 /clear」矛盾 | §5.1 |
| workspace:quality-check | 拆：通用前段留、.NET 後段進 backend | 143 行混 A 與 C |
| workspace:unattended＋autopilot | 搬 agent-ops，刪 workspace 內 3 份複製 | 幾乎每步都叫 `toolkit:*`；複製品無同步檢查 |
| workspace:project-setup、dual-tool-mirror | 搬 plugharbor 專用 plugin，鏡像腳本二合一 | C；兩套鏡像互相衝突 |
| `self-rotate.sh`、`worker_ctx.py` | 加進 `scripts/ci/shared-copies.json`（若暫不搬 unattended） | 已有兩份逐位元組相同的複製卻無檢查 |
| `workspace/README.md` | 「Skills（14）」改 13，plugin.json description 補漏 | 事實錯誤 |

⚠️ 未驗證項目：Claude Code 是否支援單一 plugin hook 停用；每次工具呼叫的 python 程序數是由 matcher 推算，未實測耗時；拆分成本中的引用次數是 grep 計數（`toolkit:<skill>` 字樣），未含只寫 skill 名而不帶前綴的引用。
