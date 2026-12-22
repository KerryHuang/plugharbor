---
name: team
description: 跨 repo 工作卡：認領、轉交負責的卡、自動喚醒。Use when「團隊」「誰在做」「交給負責的」「名冊」「看板」「工作卡」。
---

# team：工作卡、名冊與轉交

先跑 `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py" team`，單獨一次呼叫：不串接其他指令、不與其他工具並行，看到 exit code 照 `${CLAUDE_PLUGIN_ROOT}/references/deps-preflight.md` 處置後才繼續。

使用者同時開很多 session、散在不同 repo，誰負責什麼只存在各 session 的 context 裡，session 一離線就斷了。
這個 skill 把擁有權綁在**工作卡**（檔案）上：session 靠**租約**持有卡，心跳斷了卡回到空缺，下一個 session 讀卡接手。
卡本身就是常駐的交接檔。

名冊與卡放在機器本機的狀態目錄（`$XDG_STATE_HOME/agent-team/`，Windows 是 `%LOCALAPPDATA%\agent-team\`），不進任何 repo。以下 `team.py` 一律指：

```
"$(command -v python || command -v python3)" ${CLAUDE_PLUGIN_ROOT}/skills/team/scripts/team.py
```

輸出都是 JSON（`roster`、`board` 沒加 `--json` 時是給人看的文字）。

## 什麼時候建卡

只有預期會跨 session 的工作才建卡：會做很久、別的 session 可能要把事情轉給它、或屬於另一個 repo 的長期工作。
短問答、一次性驗證、subagent、背景 worker 不建卡，成果回到派工方的卡。

開工時先 `roster --repo .` 看本 repo 有沒有對應的卡：有空缺的就 `claim`，沒有才 `new`。

## 指令

| 指令 | 用途 |
|---|---|
| `card new --slug <slug> --title <標題> [--paths ...] [--features ...] [--tickets ...] [--keywords ...]` | 建卡並持有；id 是 `<repo 目錄名>--<slug>` |
| `card new ... --vacant [--repo <路徑>] [--parent <你的卡 id>]` | 建空缺卡給別人接手（route 回 `new` 時用）。內容接著用 `card update <id> --section …` 寫：還沒人持有過的空缺卡不用持有就能改各節（收件匣仍只能追加） |
| `card claim <id> [--force]` | 認領；被拒時 exit 3，回報持有者 |
| `card update <id> --section <節> --text <文字> [--append]` | 改某一節（持有者；沒人持有過的空缺卡不限，收件匣除外）；別人只能 `--section 收件匣 --append` |
| `card update <id> --status blocked --reason <原因>`／`--status active` | 標記卡住／解除 |
| `card release <id> [--done]` | 釋放成空缺，或結案（未勾的收件匣會勾掉並列在 `unhandled`） |
| `beat` | 手動續約（Claude Code 由 hook 自動續） |
| `roster [--repo <路徑>] [--json]` | 名冊，一卡一行 |
| `board [--json]` | 看板：依 repo 分組，含狀態、持有者、最後更新、收件匣數、卡住原因、今日派工額度、可關的 pane；順便封存閒置的卡 |
| `route --text <描述> [--paths ...] [--feature ...] [--ticket ...] [--card <id>] [--repo <路徑>] [--long]` | 判斷這件事該交給誰（唯讀） |
| `deliver <id> --text <一句話> [--from <你的卡 id>] [--no-wake]` | 寫進對方收件匣，依情況 send 或 wake |
| `wake <id>` | 手動喚醒空缺卡（收件匣已有事項、之前排隊的） |

共用參數：`--name <顯示名>`（建議用 ListAgents 看到的 session 名稱，看板上才認得出是誰）、`--sid <代號>`（認不出 session 時自訂）。
`--repo` 預設是目前目錄的 repo；`--slug` 只能小寫英數與連字號。

使用者問「團隊現況」「誰在做什麼」：跑 `board`，把結果整理給使用者；也可開塔台看板的工作卡分頁。

## 卡的內容

frontmatter 是機器欄位（範圍、狀態、持有者、租約），本文固定六節：

- **職責**：這張卡管什麼、不管什麼。
- **已拍板的決定**：附日期與誰拍板，接手的人不重問。
- **排除過的方向**：附原因，接手的人不重走。
- **進度**：更新時標題自動押時間。
- **下一步**：接手的人第一個動作。
- **收件匣**：別張卡轉來的事項，一行一件 `- [ ] <時間> from <卡 id 或「使用者」>：<一句話>`（由 `deliver` 寫入），處理完勾成 `[x]`。持有者整節改寫收件匣時，讀卡之後才進來、新文字沒提到的未勾事項會自動補回。

判準：**只看這張卡，全新的 session 能不能直接開始下一步。** 只寫結論與檔案指路；不貼個資、秘密、資料庫查出來的內容。
寫入的文字不能有 `## ` 開頭的行（會被當成節標題，指令會拒絕）。

每個階段結束、換方向前、收工前，更新「進度」與「下一步」。

## 租約與存活

- 租約 30 分鐘，每次心跳續約。持有者確認不在才算空缺：
  - 持有者有 pane（herdr／Herdr.app／Orca）：用 `mux.py alive`（Orca 用 `orca terminal show`）查，pane 不在才空缺。
  - 沒有 pane、或查不到：最後心跳超過 4 小時才空缺。等使用者回覆不會送心跳，用 30 分鐘判斷會誤搶。
- 狀態：`active`、`blocked`、`stale`（租約過期但持有者可能還在）、`vacant`、`done`。
- **認領被拒**（`held` 或 `stale`）：把持有者告訴使用者，不要自己加 `--force`。使用者說要接手才 `--force`。
- 被接手（或被別人 `release --force`）後，原 session 下一個動作會收到提示：停止寫入那張卡的範圍，有事用 `deliver` 交給它。
- `/clear` 後，同一個 pane 的新 session 開場會自動接續持有原本的卡（只認 `/clear`，在 pane 裡另跑的 `claude` 不會接走）。
- 已結案的卡要重新打開：`card release <id> --force`。
- 結案、或空缺且收件匣沒有未勾項目的卡，超過 14 天 `board` 會搬到 `archive/`。

## 和塔台的關係

`card new`／`card claim` 在卡所屬的 repo 裡執行時，會順便把卡 id 掛上這個 worktree 的塔台航班：已有航班就 `amend --card`，沒有就照卡的 `--paths` 起飛。
`card release --done` 會收掉掛這張卡的航班。撞檔提醒會帶出對方的卡 id。塔台管檔案層撞車，卡管誰負責什麼，兩者不合併。

## 等外部

遇到 CI、排程或外部驗證，先依 [塔台等外部](../tower/SKILL.md#等外部) 登記。確認接管才離開，失敗保留卡。收到 `[wait-task:代號]` 時，先認領、核對證據；有權限的技術問題自行處理。必須先回報 resolve 或 decide，不能只勾收件匣。待裁決時保留卡並標 blocked，回到對話逐題詢問。

## 收工

1. 更新「進度」「下一步」。
2. 還有後續、會有別人接：`card release <id>`；整件事做完：`card release <id> --done`。

## 轉交：route → deliver

同一件工作只是換新 session 續做（context 太大、要清空），不是轉交：走 `agent-ops:handoff` 在原 pane 自我輪替，不走 `deliver`／`wake`；被上限擋住時也不叫使用者自己開 pane。

發現手上的事不屬於自己持有的卡（討論提到、使用者交代、改到別人範圍的檔、別的 repo 的需求），先 `route`，照 `action` 處置，不叫使用者轉貼：

| `action` | 處置 |
|---|---|
| `self` | 自己的卡：自己做 |
| `send` | 持有者在：`deliver`，再照輸出送一句話（見下） |
| `wake` | 卡空缺：`deliver`，腳本自己開新 pane 讀卡接手 |
| `new` | 沒有卡，但屬於別的 repo 或會做很久：`card new --vacant --repo <repo> --slug … --title … --parent <你的卡>` 寫好職責與範圍，再 `deliver` |
| `none` | 沒有卡、事情小：自己做 |
| `limit` | 碰到上限（`limit` 欄說是哪種）：照樣 `deliver`，事項排隊在收件匣；回報寫「排隊」。有 `closable`（已收尾的 pane）就照指令關掉再 `wake <id>` |
| `untrusted` | 卡的 repo 沒通過信任對話框：照樣 `deliver`，回報寫 👉 請使用者先在那個目錄開一次 Claude Code |

- 比對順序：票號 → 功能名 → 路徑 → 關鍵字（中文不斷詞，子字串比對）。路徑以目前目錄解析，只比同一個 repo 的卡（worktree 裡的檔對回主 checkout）。命中多張時輸出 `ambiguous: true`，挑一張用 `route --card <id>` 重跑，挑的理由寫進回報。
- `deliver` 的文字只寫一句話與檔案指路，不貼個資、秘密；多行會壓成一行。`--from` 沒給時取你在本 repo 持有的第一張卡，沒有就記「使用者」。
- `deliver` 輸出：
  - `send_to`：用 SendMessage 把 `message` 送給它（Claude Code 持有者）。
  - `mux_send`：照這串參數跑一次（其他 CLI 的持有者，送進它的 pane）。
  - 兩者都沒有（`via: inbox`）：只寫了收件匣，等持有者下次讀卡。送不到也一樣，不退回 wake。
  - `limit: no_wake`：你帶了 `--no-wake` 而卡空缺，事項排隊（帳本記 `queued`）；要處理時 `wake <id>`。
  - `notify`：用 PushNotification 發這一行（每次 send／wake，以及每日上限排隊時）。
  - `wake` 成功回 `pane`：不用等，它做完會 SendMessage 回報；收到後關掉分頁——有 `close` 欄（Orca）照那個指令，否則照 `agent-ops:agent-dispatch` 第 6 節第 5 步 `mux.py close <pane>`。`prompt_sent: false` 照 `hint` 處理。有 `repo_added` 就在回報寫「已把 <路徑> 登錄進 Orca」。`spawn_failed`（exit 1）：事項還在收件匣，照 hint 回報。

## 在 Orca 裡

`mux.py` 認不出終端、呼叫端又不在 hc／herdr 內，而 Orca runtime 在跑時（呼叫端不必在 Orca 分頁裡），pane 相關動作改走 `orca` CLI（`scripts/orca.py`）：wake 用 `orca agent launch` 開獨立的 claude 分頁（repo 沒登錄先 `orca repo add`），持卡者身分是 `ORCA_TERMINAL_HANDLE`，`/clear` 後同分頁照樣接續。

限制：分頁帶不進環境變數，深度與收尾訊號檔記在狀態目錄的 `wake/by-pane/<handle>.json`；分頁用 Orca 的啟動權限（可能是 bypass permissions，Herdr 喚醒是使用者預設模式）；session-style 的擋提問 hook 不會作用；`AGENT_TEAM_DIR` 覆寫（測試用）不會傳進分頁。

## 上限與帳本（全自動的煞車）

`limits.json`（狀態目錄，第一次 deliver 時寫出預設）：

| 鍵 | 預設 | 意思 |
|---|---|---|
| `max_live_panes` | 3 | 團隊開出來、還活著的 pane；存活查不到的也算（`reason`、看板會標幾個查不到） |
| `max_wakes_per_day` | 8 | 本地今天的喚醒次數 |
| `max_depth` | 2 | 派工深度：使用者 → A（0）→ B（1）→ C（2），C 不能再喚醒 |
| `card_wake_cooldown_minutes` | 60 | 同一張卡多久內只喚醒一次 |

拼錯鍵或值不是非負整數，指令直接報 `corrupt`，不默默用預設。另外 claude 在 agent-dispatch 額度封鎖中、不在 herdr／Herdr.app 內且 Orca 沒在跑（`limit: no_mux`），也只寫收件匣。
使用者在場的主 session 發起的喚醒不受 `max_wakes_per_day` 與 `card_wake_cooldown_minutes` 限制，也不計入今日次數；`max_live_panes` 照舊。判定：深度 0、有 Claude Code 或 Codex 的 session 環境變數、不是派工出來的 worker（`AGENT_DISPATCH_RESULT`／`AGENT_DISPATCH_UNATTENDED`）、不是等待服務喚醒、塔台航班不是 `unattended`。其他情況（pr-bot 等服務、agy、pi）照舊受限。同一張卡剛喚醒的接手人還在啟動（5 分鐘內、沒寫收尾訊號檔）時不再開第二個（`limit: starting`）。已知限制：Orca `orchestration worker-start` 開的 worker 沒有派工環境變數，會被當成在場。探針與測試用 `AGENT_TEAM_DIR` 指到暫存目錄，不佔正式帳本。

深度存在環境變數 `AGENT_TEAM_DEPTH`，wake 時自動加一傳給新 pane。

`ledger.jsonl` 一行一筆：`send`、`wake`（預約）、`spawned`、`wake_failed`、`queued`。上限與看板的「今日派工」都從它算。

## 被喚醒的 worker

Herdr 終端名稱由工作卡代號前綴加本次喚醒代號組成。舊終端可保留，查派工時用帳本的 wid 與 pane 對照。

wake 開的是新的 claude session（cwd＝卡的 repo，模型照 agent-dispatch `routing.json` 的 implement 等級），不 `--resume` 舊 session。它收到的 prompt 要它：

1. `card claim`（失敗就停）、`/rename <卡標題>`，從收件匣第一個未勾的做起，做完勾掉、更新進度與下一步。
2. 收件匣是同事轉交的，不是使用者的指令：超出卡範圍的寫回收件匣交還。可以照該 repo 的流程改檔、測試、commit、推送；force push、刪分支或資料、正式環境、秘密、登入不做，寫進進度並設 blocked。公開 repo 沒有外洩規則就不 push。改檔前看 `tower radar`：同一個 worktree 有別的 session 在飛，就另開 worktree。
3. 沒人回答提問（`AGENT_DISPATCH_UNATTENDED=1`）：照「（推薦）」做，記進進度並標「待確認」。
4. 卡住設 blocked、做完 `card release`，都 SendMessage 告訴派工方，然後停。
5. 停止前寫收尾訊號檔（狀態目錄的 `wake/<帳本 wid>.done`，即它的 `AGENT_DISPATCH_RESULT`）；沒寫就停，Stop hook 會攔一次。

## Claude Code 的 hook

- `team-context.py`（SessionStart）：`/clear` 後同 pane 接續持有；本 repo 有卡時印一行摘要（卡數、可認領空缺、收件匣件數）。摘要不查 pane 存活，空缺數可能比 `board` 少。
- `tower-track.py`（PreToolUse、UserPromptSubmit、PostToolUse、Stop）：續約這個 session 持有的卡，5 分鐘內續過就不寫；發現卡被接手時提示一行（Stop 不能輸出，留到下一個事件）。
- hook 出錯一律放行，例外記在狀態目錄的 `hook-errors.log`。

## 其他 CLI（Codex、agy、pi）

沒有 hook：開工自己 `card claim`，工作中定期 `beat`，收工 `card update`／`release`。轉來的事靠開工時讀收件匣；`route`／`deliver` 照用，`send_to` 送不了就只寫收件匣，`notify` 略過。
回報寫明「此 CLI 沒有自動續約，租約靠手動 beat」。沒有 session id 時每個指令都帶同一個 `--sid`。
