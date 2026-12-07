---
name: team
description: 跨 repo 工作卡與名冊：建卡、認領與釋放、看誰負責什麼。Use when「團隊」「誰在做」「名冊」「看板」「工作卡」。
---

# team：工作卡與名冊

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
| `card claim <id> [--force]` | 認領；被拒時 exit 3，回報持有者 |
| `card update <id> --section <節> --text <文字> [--append]` | 改某一節（持有者）；別人只能 `--section 收件匣 --append` |
| `card update <id> --status blocked --reason <原因>`／`--status active` | 標記卡住／解除 |
| `card release <id> [--done]` | 釋放成空缺，或結案 |
| `beat` | 手動續約（Claude Code 由 hook 自動續） |
| `roster [--repo <路徑>] [--json]` | 名冊，一卡一行 |
| `board [--json]` | 看板：依 repo 分組，含狀態、持有者、最後更新、收件匣數、卡住原因；順便封存閒置的卡 |

共用參數：`--name <顯示名>`（建議用 ListAgents 看到的 session 名稱，看板上才認得出是誰）、`--sid <代號>`（認不出 session 時自訂）。
`--repo` 預設是目前目錄的 repo；`--slug` 只能小寫英數與連字號。

使用者問「團隊現況」「誰在做什麼」：跑 `board`，把結果整理給使用者。

## 卡的內容

frontmatter 是機器欄位（範圍、狀態、持有者、租約），本文固定六節：

- **職責**：這張卡管什麼、不管什麼。
- **已拍板的決定**：附日期與誰拍板，接手的人不重問。
- **排除過的方向**：附原因，接手的人不重走。
- **進度**：更新時標題自動押時間。
- **下一步**：接手的人第一個動作。
- **收件匣**：別張卡轉來的事項，一行一件 `- [ ] <時間> from <卡 id>：<一句話>`，處理完勾成 `[x]`。

判準：**只看這張卡，全新的 session 能不能直接開始下一步。** 只寫結論與檔案指路；不貼個資、秘密、資料庫查出來的內容。
寫入的文字不能有 `## ` 開頭的行（會被當成節標題，指令會拒絕）。

每個階段結束、換方向前、收工前，更新「進度」與「下一步」。

## 租約與存活

- 租約 30 分鐘，每次心跳續約。持有者確認不在才算空缺：
  - 持有者有 pane（herdr／Herdr.app）：用 `mux.py alive` 查，pane 不在才空缺。
  - 沒有 pane、或查不到：最後心跳超過 4 小時才空缺。等使用者回覆不會送心跳，用 30 分鐘判斷會誤搶。
- 狀態：`active`、`blocked`、`stale`（租約過期但持有者可能還在）、`vacant`、`done`。
- **認領被拒**（`held` 或 `stale`）：把持有者告訴使用者，不要自己加 `--force`。使用者說要接手才 `--force`。
- 被接手（或被別人 `release --force`）後，原 session 下一個動作會收到提示：停止寫入那張卡的範圍，有事寫進它的收件匣。
- `/clear` 後，同一個 pane 的新 session 開場會自動接續持有原本的卡（只認 `/clear`，在 pane 裡另跑的 `claude` 不會接走）。
- 已結案的卡要重新打開：`card release <id> --force`。
- 卡空缺或結案超過 14 天、收件匣也沒有未勾項目，`board` 會把它搬到 `archive/`。

## 和塔台的關係

`card new`／`card claim` 在卡所屬的 repo 裡執行時，會順便把卡 id 掛上這個 worktree 的塔台航班：已有航班就 `amend --card`，沒有就照卡的 `--paths` 起飛。
撞檔提醒會帶出對方的卡 id。塔台管檔案層撞車，卡管誰負責什麼，兩者不合併。

## 收工

1. 更新「進度」「下一步」。
2. 還有後續、會有別人接：`card release <id>`；整件事做完：`card release <id> --done`。

## 轉交給別張卡（目前做法）

自動路由與喚醒（route、deliver、wake）還沒做。現在要把事情交給別張卡：

1. `card update <對方 id> --section 收件匣 --append --text "- [ ] <時間> from <你的卡 id>：<一句話>"`。
2. 告訴使用者交給了哪張卡、持有者是誰。

## Claude Code 的 hook

- `team-context.py`（SessionStart）：`/clear` 後同 pane 接續持有；本 repo 有卡時印一行摘要（卡數、可認領空缺、收件匣件數）。摘要不查 pane 存活，空缺數可能比 `board` 少。
- `tower-track.py`（PreToolUse、UserPromptSubmit、PostToolUse、Stop）：續約這個 session 持有的卡，5 分鐘內續過就不寫；發現卡被接手時提示一行（Stop 不能輸出，留到下一個事件）。
- hook 出錯一律放行，例外記在狀態目錄的 `hook-errors.log`。

## 其他 CLI（Codex、agy、pi）

沒有 hook：開工自己 `card claim`，工作中定期 `beat`，收工 `card update`／`release`。轉來的事靠開工時讀收件匣。
回報寫明「此 CLI 沒有自動續約，租約靠手動 beat」。沒有 session id 時每個指令都帶同一個 `--sid`。
