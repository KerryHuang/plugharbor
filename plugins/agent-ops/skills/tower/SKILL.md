---
name: tower
description: 多 session 塔台：開工登記範圍、看誰在改什麼、落地前核對。Use when「塔台」「tower」「開工登記」「別的 session 在做什麼」，或同 repo 多 session／worktree 並行時開工、收工。
---

# tower：多 session 塔台

先跑 `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py" tower`，單獨一次呼叫：不串接其他指令、不與其他工具並行，看到 exit code 照 `${CLAUDE_PLUGIN_ROOT}/references/deps-preflight.md` 處置後才繼續。

同一 repo 的 session 與 worktree 互相看不到，容易重工、合併衝突。塔台提供一份共用登記表（航班）：動工前登記、看到重疊就提醒使用者、落地前核對實際改動、收工釋放。

登記表在 git common dir 的 `tower/`，同 repo 所有 worktree 共用，不進版控。以下 `tower.py` 一律指：

```
"$(command -v python || command -v python3)" ${CLAUDE_PLUGIN_ROOT}/skills/tower/scripts/tower.py
```

## 流程

### 1. 開工：takeoff

動工前先登記（SessionStart 的摘要寫「動工前先 takeoff 登記」就是這件事）：

```
tower.py takeoff --goal "<一句話目標>" --paths <預計會改的路徑或 glob>... \
  [--segment <段號>] [--feature <功能名>] [--ticket <票號>] [--mode unattended] [--cli claude] [--card <工作卡 id>]
```

- 有對應的段號、功能名、票號就一定帶；重疊判斷先比這三項，再比 `--paths`。
- `--paths` 寫預計範圍，寧可略寬；可重複給，目錄代表其下全部；範圍外的改動落地時會被 land-check 擋（退出碼 10）。
- 無人值守執行時加 `--mode unattended`。
- `--card`：這班屬於哪張工作卡（`agent-ops:team`）；`team.py card claim` 在 repo 裡會自動帶上。撞檔提醒與 land-check 的 `collisions` 會帶出對方的卡 id。
- 此 worktree 已有航班時退出碼 2，stdout 印既有航班 id；沿用它，不重複登記。stderr 寫「屬於 session …」時，那是別的 session 的航班，本 session 不會替它續心跳：確認沒人在做就照提示 release 再 takeoff。
- 主控替 Agent tool subagent 登記（subagent 不送心跳）：在該 worktree 內加 `--proxy`，航班不因沒心跳判 `lost`（radar 標 `flying*`，worktree 不在了才算 lost）；收尾由主控 `release --id <航班 id>`（id 看 takeoff 輸出或 radar），忘了釋放就會一直算活的。
- 輸出 JSON：`id`、`overlaps`（與他班的重疊）、`warnings`（如 feature.md 標 🚧 卻沒有活航班；`.plugharbor/lifecycle.yml` 有 `ticket.planning` 時不檢查 feature.md）。

### 2. 看到重疊：只提醒，由使用者選

`overlaps` 非空，或後續 hook／`beat` 回報撞檔時，把對方航班（id、目標、重疊的項目或檔案）告訴使用者，由使用者選：等對方、協作、照飛。不自己決定，也不自己去動對方的 worktree。

`tower.py radar`（加 `--json` 取完整欄位）列出全部航班與狀態：`flying`、`landed`、`lost`（30 分鐘沒心跳或 worktree 已不存在）。`lost` 的航班不算活的，不觸發撞檔提醒，但落地核對仍會列警告。

### 3. 範圍變了：amend

```
tower.py amend [--goal "<新目標>"] [--paths <新路徑>...] [--card <工作卡 id>]
```

`--paths` 是整份取代，不是追加。

### 4. 落地前：land-check

要 commit／merge／rebase 進預設分支、或 push 到預設分支之前：

```
tower.py land-check
```

輸出 JSON（`code`、`scope_extra`、`collisions`、`behind`、`warnings`），退出碼即 `code`：

- `0` 通過：照常落地；`warnings`（如 feature.md 還沒勾 `[x]`、失聯航班也碰過同檔）逐條看過再走。
- `10` 改了申報範圍外的檔：範圍該擴大就 `amend --paths`；確定是刻意的就 `tower.py override --kind scope --reason "<理由>"` 後重試。
- `11` 與他班實際改動撞檔：使用者在場（航班是無人值守模式也一樣），告訴使用者撞了哪些檔、對方目標，照「撞檔放行」請使用者決定；不在場就不硬闖，進佇列，回報寫「排隊等航班 <id> 落地」，繼續做不衝突的工作。同一 session 登記的航班互撞只列進 `warnings`、不回 11。
- `12` 落後預設分支：先 rebase（或 merge）預設分支，解完衝突、重跑測試，再 land-check。

**撞檔放行**（兩班互撞時兩邊都是 11，只能由使用者選一班先走）：

1. 用提問工具請使用者決定哪一班先落地。沒有明確同意就排隊；agent 不可自行放行，對方是同一主控、換過 session 的航班也一樣。
2. 單獨執行 `tower.py override --kind collision --flight <對方航班 id>... --confirmed-by <使用者> --reason "<使用者的理由>"`。Claude Code 會再跳一次確認讓使用者按；`AGENT_DISPATCH_UNATTENDED=1` 時一律拒絕。
3. 重試落地。只放行寫明的航班，另外撞到別班仍回 11。先落地的跑 `landed`，另一班改回 12，rebase 時處理衝突。

確認者、時間、對方航班記在航班檔的 `overrides` 與 `tower/log.jsonl`。

同時命中多項時優先序 11 → 12 → 10。共用跑道（預設的 `docs/feature.md`、`docs/roadmap.md`、`docs/todo.md`、`**/CHANGELOG.md` 等，加上專案設定）不算撞檔。

專案要加共用檔：寫 `.plugharbor/tower.yml`，格式固定為區塊式清單：

```yaml
shared:
  - README.md
  - plugins/*/.claude-plugin/plugin.json
```

### 5. 收工

- 落地後：`tower.py landed`。
- 全部做完、不再使用此航班：`tower.py release`（刪除登記）。掛工作卡的航班在 `card release --done` 時自動收掉。
- 有票號且裝了 tickets plugin：經 `tickets:ticket-ops` 更新票（comment 與狀態），不直接呼叫票務 MCP 或 CLI；沒裝就在回報裡寫明票未更新。
- 有 `docs/feature.md` 的專案，把對應項目勾成 `[x]`（land-check 會提醒）。`.plugharbor/lifecycle.yml` 有 `ticket.planning` 時改成更新票的階段（沒裝 tickets 就在回報寫明票未更新），不動 feature.md。

## 看板

想一眼看全局（離開回來、多個 session 並行）時開本機網頁看板：各機器、各專案的終端、航班、工作卡與計畫進度，每 3 秒更新；「塔台」分頁上方是「要你處理」清單（撞檔→等你回覆→卡住→失聯），下方運行／閒置／完成（24h）三欄，單機不顯示機器；另有「工作卡」分頁（Kanban 四欄、點卡看全文、跨機器、跳到終端）與「排程」分頁（本機 launchd、Orca 的排程，已登記的 hc 常駐服務，標出失敗／逾期）。

```
"$(command -v python || command -v python3)" ${CLAUDE_PLUGIN_ROOT}/skills/tower/scripts/board.py [--port N] [--no-open]
```

- 印出 `http://127.0.0.1:<port>/` 並開瀏覽器，前景執行、Ctrl+C 結束。agent 代開時用背景執行，回報網址。
- 只聽 127.0.0.1。看板可直接回覆終端（讀畫面、送字、按鍵）與收掉失聯航班（頁內確認列）；防護為 token＋Origin＋Host 檢查＋固定動作白名單；送字、按鍵、收掉只接受畫面最近一次狀態裡有的目標（送字／按鍵限跑 AI app 的終端）。點一張卡可複製 `hc attach <終端>` 或 worktree 路徑；終端不再「等你回覆」時，回覆面板保留草稿但停用送出。
- 同樣的收尾可在命令列做：`tower.py release-lost`，只收掉確實失聯的航班。
- 沒有 Herdr 時降級：只有工作卡所在 repo 與啟動目錄的航班、工作卡，畫面頂部會標示。
- Herdr 連著的遠端機器也顯示航班與卡，該機的 agent-ops 要有 `board.py`（沒有就只顯示終端並列錯誤），且 `python` 或 `python3` 可執行。
- 進度只顯示在掛了航班的列，取該 worktree `docs/superpowers/plans/` 裡 12 小時內改過、最新一份計畫的勾選框。

用 `--hc-services <services.json>` 或環境變數 `TOWER_HC_SERVICES` 指定 Herdr 啟動清單。hc 只列清單中啟用的服務，按機器和名稱比對，每輪重讀。清單為 JSON 陣列，每筆需有 `name` 與布林值 `enabled`，`machine` 省略時代表本機。缺清單或讀取失敗會顯示原因，未執行的已登記服務顯示已停止。

## 等外部

看板的「等你」仍代表終端在等人。「等外部」列出本機與遠端快照的等待件數、異常、接管者和檢查時間。通過或處理完的結果保留一天。看板不寫入等待登記，另在本機常駐終端執行 `python waits.py serve`（以下指本技能 scripts 目錄，與 team.py 使用相同狀態目錄）。每 15 秒檢查，重啟即補查，重複啟動會被鎖擋下。

1. 先確認 CI 或監看程式能寫下列證據。持卡者以與 claim 相同的 sid 登記，一張卡同時一件，代號永不重用。依預期工時、緩衝與後續期限決定 deadline，時間必須含時區。
2. 服務確認保存後會釋放卡。指令成功才可關原對話。45 秒未接管會保留卡，查 `python waits.py list`，修復後以新代號登記。
3. 監看程式須核對來源、排程批次與實際報告，把下列 UTF-8 JSON 送入 `python waits.py publish` 的 stdin。指令核對項目後原子寫入 team 狀態目錄的 `evidence/<代號>.json`。run 是非空字串，started 是預定時段內的實際開始時間。所有指定項目均為 true 才通過，任一 false 立即交辦，缺項或無效證據等到 deadline 再交辦。單純通過會記入彙整，不開新 Agent。
4. 失敗或逾時只留一則收件匣任務。服務透過 team wake 接手，保留信任、額度與冷卻限制。原終端仍在或不明時每兩分鐘複查。缺派工紀錄、卡仍有人持有或無法證明舊終端已退出時，不重派；由原持卡者核對並回報。
5. 持卡者修復並驗證後執行 `python waits.py resolve nightly-01 --result "處理證據"`，再勾收件匣、釋放卡。要人裁決則用 `decide` 取代 `resolve`，標 blocked、保留卡並逐題詢問。僅當必須由人介入且等到下次彙整會誤期或擴大損失，才加 `--urgent`。不可把逾時本身視為緊急。

```sh
python waits.py register nightly-01 --card demo--ci --start 2030-01-02T02:30:00+08:00 --deadline 2030-01-02T04:00:00+08:00 --checks full reports --action "核對報告並排查失敗原因"
```

```json
{"key":"nightly-01","run":"123","started":"2030-01-02T02:31:00+08:00","checks":{"full":true,"reports":true}}
```

台灣時間每天 09:00 有更新才寄信，急件另即時寄信及推播。僅在常駐服務的環境設定核准的管道，勿將秘密放進卡片或 repo。SMTP over TLS 用 `TOWER_SMTP_HOST`、`TOWER_SMTP_PORT`（預設 465）、`TOWER_MAIL_FROM`、`TOWER_MAIL_TO`，需登入時加 `TOWER_SMTP_USER`、`TOWER_SMTP_PASSWORD`。推播使用 `TOWER_PUSH_URL` 接收 HTTPS POST JSON（title、message），選填 `TOWER_PUSH_TOKEN` 作 Bearer 認證。缺設定或傳送失敗，保留在本機佇列並於五分鐘後重試。內容含工作卡代號與回報文字，勿寫入敏感資料。

## 子指令速查

| 指令 | 用途 |
|---|---|
| `takeoff [--proxy]` | 登記；退出碼 2 = 已有航班；`--proxy` 代管（無心跳也不 lost） |
| `amend` | 改目標或範圍 |
| `beat [--touched <檔>...]` | 手動心跳與記錄改動，輸出目前的重疊 |
| `radar [--json]` | 全部航班 |
| `override --kind scope --reason` | 放行越界（10），並記理由 |
| `override --kind collision --flight <id>... --confirmed-by <使用者> --reason` | 使用者確認後放行與指定航班的撞檔（11）；退出碼 2 = 缺確認欄位、對方不在飛或無人值守 |
| `land-check` | 落地核對 |
| `board.py [--port N] [--no-open]` | 開看板網頁；`--snapshot [--repos 路徑…]` 印本機快照 JSON（遠端抓取用） |
| `landed` / `release` | 標記已落地 / 刪除登記 |
| `release-lost --repo <路徑> --id <航班 id>` | 只收掉確實失聯的航班（看板用）；退出碼 0 已收掉、1 repo 或航班不存在、2 id 格式不符、3 拒絕：不是失聯，或航班檔欄位缺漏／型別錯（stderr 寫原因） |

從別的 worktree 操作某航班時，除 `takeoff`、`radar` 外都可加 `--id <航班 id>`。

## Claude Code 的 hook

agent-ops 在 Claude Code 自動配合，不必手動：

- `tower-context.py`（SessionStart）：repo 有在飛航班就印一行摘要。
- `tower-track.py`：PreToolUse／UserPromptSubmit 更新心跳；PostToolUse（Edit、Write、MultiEdit）記錄改動，該檔首次與他班重疊時提醒。
- `tower-landing.py`（PreToolUse Bash）：預設分支上的 commit／merge／rebase，或 push 目標是預設分支前跑 land-check。10、11、12 直接 deny 並寫明解法；環境變數 `AGENT_DISPATCH_UNATTENDED=1` 時 11 只要求排隊。撞檔的放行指令（Bash、PowerShell）一律 ask，由使用者按下確認。

此 worktree 沒有 flying 航班、非 git repo、或任何例外，hook 一律靜默放行（fail-open）。

## 其他 CLI（Codex、agy、pi）

沒有這三支 hook：**不會自動追蹤改動、不會硬擋落地**。開工自己跑 `takeoff`，落地前自己跑 `land-check` 並照上表處理，回報寫明「此 CLI 沒有自動追蹤、沒有硬擋」。

## 已知限制

- `tower.yml` 只認頂層區塊式 `shared:` 清單；行內清單（`[a, b]`）與行尾註解不支援。
- `tower-landing.py` 的指令解析是字串近似：引號內的 `git commit` 字樣會誤判；`env`、`sudo`、`bash -c "..."`、`xargs` 包裝、`git pull`（會 merge）、`git cherry-pick` 不涵蓋。
- 在預設分支上以本 worktree 航班 merge／rebase 時，只有不指定 ref 或目標是 `origin/<預設>`、`<預設>`、`FETCH_HEAD`、`@{u}` 才視為同步（不擋「落後」「超出範圍」）；併入其他本地分支視為落地，連帶比對該分支帶進來的檔。
- 沒有 origin 的本地 repo 在預設分支上，已 commit 的改動不計入核對（只看工作區）。
- 以他班分支為目標落地時，該班 worktree 未 commit 的檔也計入，merge 實際帶不進來的檔可能造成誤擋，照「撞檔放行」處理。
- 撞檔放行的硬性確認只在 Claude Code 有，且認的是指令文字；其他 CLI 只檢查欄位，`--confirmed-by` 由 agent 填，無法驗證真假。
- 用 PowerShell 工具下的 git 指令不核對落地，只有放行指令會要求確認。
- 不核對：`git push --all`／`--mirror`、從 feature 分支裸 `git push`（upstream 設為 main）。
- 子 shell 內的 `cd` 會外洩到後續指令（不還原目錄），偏向多檢查。
- Codex 可能經 plugin 的 `hooks.json` 載入這些 hook，但未驗證。
- `beat`、改動追蹤的寫入沒有加鎖；同一航班被並行寫入時，後寫者可能蓋掉前者的 `touched`。
- 只管單機；跨機器、跨人的登記與 git 層硬擋不在範圍。
- 航班與 override 只記在本機登記表；land-check 內部出錯時只留警告、不擋落地。
