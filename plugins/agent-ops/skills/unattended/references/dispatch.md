# 派工：開 pane、走背景，還是留在訂閱

SKILL.md 第 2～4 步與第 6 節的細則。worker 開在哪一層，只以 `agent-ops:agent-dispatch` 第 5 節為準：看得見的 pane 優先，開不了才用背景 worker（`bg.mjs`）；本檔只補無人值守的差別。

## 派給誰、開在哪

| 工作 | 派法 |
|---|---|
| 實作（`implement`）、QA／走查（`qa`）、文件（`docs`）、機械類（`mechanical`） | 照下面選層；兩層都依路由表挑 CLI 與模型 |
| 規劃、架構、設計、最終審查、`lifecycle:domain-advisor` 分流 | 維持訂閱：主控自己做或 Agent subagent；審查照 SKILL.md 第 3 步 |

**派第一個 worker 前先選層**：照 agent-dispatch 第 5 節由上往下，取第一個可用的。開場有「本 session 在 herdr 內」提示就是可以開 pane，沒有才實際跑 `mux.py env`。不從 `ensure-deps.py` 的缺件推論：缺 `herdr` 指令不代表開不了 pane，Herdr.app 用的是 `hc`。帳本記一行 `派工層：pane（<backend>）` 或 `派工層：背景，原因：<原因>`。

只有這三種情況用背景 worker，而且當下就告訴使用者原因，並寫進回來報告：

- 第 5 節排在背景前面的各層實際都開不了。環境故障造成的，下一個單元重新選層。
- 可用的候選只剩 `claude-api`（pane 只走訂閱）。
- 專案的 `.plugharbor/unattended.md`「單元流程」指定用背景。

等待、續派、接回照選到的那一層做：Herdr 照下節，Orca worker 照 agent-dispatch 目錄下的 orca-long-task 文件（`worker_done` 會叫醒主控），Ghostty 分割與背景 worker 照同目錄的 background-worker 文件。

並行上限（預設 4，遇到額度錯誤或逾時就降）各層合計，腳本只數得到 `bg/` 底下的：派新的之前，自己數帳本裡還在工作的 worker；閒置等修正的不算。

起因：原本寫「實作一律派背景」，與 agent-dispatch 第 5 節及使用者的派工規則矛盾，主控照本檔派，使用者看不到 worker（2026-12-29）。

## 開 Herdr pane

照 agent-dispatch 第 6 節，無人值守另外注意：

- 挑對象：跑 `route.mjs pick <類型>`，依序試，跳過 `claude-api`（pane 只走訂閱）；`spawn` 回 `cli_not_found` 就試下一個。只剩 `claude-api` 就改用背景 worker；全部試完都沒有，照「什麼時候改用 Agent subagent」。
- 開之前先建好結果資料夾 `<帳本資料夾>/pane/<段>/`。`spawn` 的 `--cwd` 是單元 worktree，帶 `AGENT_DISPATCH_RESULT=<結果資料夾>/result.md`、`AGENT_DISPATCH_INTERACTIVE=1`、`AGENT_DISPATCH_UNATTENDED=1`；結果資料夾在 worktree 外，claude 與 codex 的參數最後加 `--add-dir <結果資料夾>`，否則會卡在寫檔授權；agy、pi 沒有這個參數，送出後先看畫面，卡在授權就照第 6 節的 `blocked` 處置。一次 Bash 呼叫只 `spawn` 一個，hook 才記得到。
- `spawn` 回 `visible:false` 不是退回背景的理由：worker 照跑。多半是 Herdr.app 視窗沒開，告訴使用者開視窗後可以叫出來。
- pane 沒有背景 worker 的推送防線（不移除 token、不關 git 遠端）。prompt 一定要寫「不 push、不合併」，交回後核對遠端分支沒被動過。
- `send --wait` 用背景執行、`--timeout 3600`；回 `timeout` 或 `working` 就用 `wait` 重掛，不重送。
- 修正輪：先把上一輪的 `result.md` 改名成 `result-r<輪次>.md`，再對同一個 worker `send`，結果仍寫 `result.md`。不換檔名：Stop hook 只認 `spawn` 時給的路徑，舊檔還在就不會提醒 worker 交件。worker 已關就重新 `spawn`，claude 加 `--resume <session>`；沒有 session 或接不上時，prompt 要自足（同背景 worker 第 4 步）。背景 worker 的修正輪也可以改到 pane，session 取 `status.json` 的 `sessionId`。
- 額度用完不會自動改派：用 `route.mjs block <cli> <到期時間>` 封鎖那一家，先 `mux.py close` 原 worker、確認 `alive` 是 false（不得兩個 worker 同時寫一個 worktree），再於同一個 worktree 照「挑對象」改派，prompt 註明可能有半成品。
- 帳本每個 worker 記 backend、id、session、結果檔絕對路徑、單元 worktree、輪次。壓縮或換 session 接回時，先看本輪的 `result.md`：在就判讀；不在就跑 `mux.py wait <id> --timeout 5`，還在工作才重掛，其他照第 6 節第 4 步處置。`alive` 只表示終端還在，不代表在工作。

## 什麼時候改用 Agent subagent

pane 與背景都派不了時才改用，帳本與回報寫 `退回訂閱：<原因>`：

- 沒裝 `agent-ops`（叫用不到 `agent-ops:agent-dispatch`）→「沒裝 agent-ops」。
- `pick` 回 `[]`、所有候選都 `cli_not_found`，或 `start` exit 75 →「候選全被濾掉」。
- 選到背景層，而工作要用 MCP（瀏覽器、DB）、要再開 subagent、要中途問人或 `git fetch` →「需要 <哪一項>」。背景 worker 只放行 Bash 與編輯，git 遠端傳輸被關掉；pane 沒有這個限制。

沒設 `AGENT_DISPATCH_CLAUDE_API_KEY_CMD` **不是**退回的理由：路由表只是不列 `claude-api`，照樣派 `claude` 訂閱。起因：退到 Agent subagent 會讓「還有 subagent 在跑」擋住換新（issue 143）。

`start` 報「並行已達上限」不是退回的理由：去做空檔工作，等一個 worker 結束再派。`start` 其他報錯（用法、找不到腳本、worktree 問題）是**工具故障**：退回 Agent subagent，回來報告最前面標 🔴 附錯誤訊息。

## 背景 worker 怎麼派

額度用完或 key 失效時，腳本封鎖那一家、在同一個 worktree 改派下一個候選，主控不用自己重派。

先叫用 `agent-ops:agent-dispatch` 拿它的 Base directory，`BG=<該目錄>/scripts/bg.mjs` 記進帳本（context 壓縮後照用，不 glob 外掛快取）。工作目錄一律放帳本資料夾的 `bg/` 底下：同一層算並行上限。

1. 第一輪：在第 1 步開好的單元 worktree 跑，不另開分支：

   ```bash
   node "$BG" start --worktree <單元 worktree> --name <段>-r1 --type implement --timeout <秒> --ws <帳本資料夾>/bg/<段>-r1 <prompt 檔>
   ```

   - 原本派 Agent 定義的純 Bash／編輯類（如 `backend:developer`；沒裝 backend 就不帶 `--agent`，用 general-purpose＋角色說明）加 `--agent <plugin>:<agent>`；要 MCP 的定義（如 `lifecycle:qa-runner-ui`）不走背景 worker。`--model`／`--effort` 以 `start` 帶的為準（`--type` 一律是路由表等級）。機制與狀態欄位見 agent-dispatch 的背景 worker 文件（該 skill 目錄下的 background-worker）。
   - 套不上時（非 claude 系、plugin 在 worktree 沒啟用）腳本退成 prompt 叫 worker 讀定義檔，`status.json` 記 `agentApplied: false`。所以 prompt 一律寫明「先讀 <定義檔絕對路徑> 照它做」。
   - prompt 照第 2 步：自足、含第 0 節授權範圍、重測試用 `test-lock.sh` 包。結果檔路徑、「寫完就停」與「測試前景跑」腳本會自己加（claude worker 沒有背景工作可用），prompt 不要叫它丟背景。
   - `--timeout` 預設 3600 秒；整段實作估得比這長就加大。
   - worker 跑的期間主控不改這個 worktree。
2. 等結束：用 Bash 的背景執行跑 `node "$BG" wait --ws <ws> --timeout <同上加 300>`，結束時會收到通知；期間做空檔工作，不輪詢 `status`。
3. 判讀 `status.json`（`wait` 印出的 JSON）：
   - `done`：讀 `result.md`。寫的是「待決」或「未完成」（worker 遇到決策就停）時不送審：照 SKILL.md 第 4 節判斷是停下條件還是主控裁決（記成待確認），補上決定後用 `--continue` 續派。真的完成才進審查；worker 的 commit 已在單元分支上，沒有東西要另外合併回來。
   - `quota`：候選都用完了；照 `退回訂閱：額度用完` 改派 Agent subagent。worktree 可能有半成品，prompt 加一句「worktree 可能留有前一位沒做完的改動，先看 git status 與 git log」，並附上一輪 `result.md` 路徑與目前 SHA。
   - `failed`：看 `tail`；同一段失敗兩次就換人診斷。
   - `timeout`（exit 124，改派後總時間可能超過）：跑 `status`，`running` 就重掛 `wait`，其他照上面判讀。
4. 修正輪（第 4 步「交回原實作者」）：

   ```bash
   node "$BG" start --continue <帳本資料夾>/bg/<段>-r1 --name <段>-r2 --ws <帳本資料夾>/bg/<段>-r2 <修正 prompt 檔>
   ```

   `start` 後一樣照第 2 步掛 `wait`（秒數照 `start` 最後一行）；`--timeout` 不沿用上一輪，要長就重帶。上一輪是 claude 系就接續同一個 session（`status.json` 的 `resumed: true`）；改派到別家或 session 不見時是新 session，所以修正 prompt 要自足：SKILL.md 第 4 步列的內容，加審查發現與上一輪 `result.md` 路徑。

帳本每個背景 worker 記一行：ws 路徑、單元 worktree、輪次。context 壓縮或換 session 接回時，先對帳本裡還沒收尾的每個 ws 跑 `node "$BG" status --ws <ws>`：`running` 就重掛第 2 步的 `wait`、不重派、不動那個 worktree；其他照第 3 步判讀。還有 running 的背景 worker 時不 self-rotate（`references/autopilot.md`「換新」的前提）。

審查的作者 CLI 取實際寫檔的家族。背景 worker 看 `status.json` 的 `cli`，pane worker 看 `spawn` 的 `--kind`（pi 算 `claude`），Agent subagent 填 `claude`。多輪改派時也查 `attempts`，曾寫檔或無法排除有寫檔的家族都列入 `ask.mjs --reviewer`，以逗號分隔。手動用 Agy 的 Claude 時填 `claude`。`bg/`、`pane/` 底下的工作目錄收工時列進回來報告的暫存清單，不在無人值守中途刪。

## 回報與計數

- 每次派工，帳本那行照抄 `start` 的第一行 `[bg] 交給 <cli>（<模型>／<等級>），理由：<類型>`；結束時 `status.json` 的 `line` 不同（有改派）就改抄 `line`。pane worker 自己寫 `[pane] 交給 <cli>（<模型>／<等級>），理由：<類型>`。退回訂閱的寫 `退回訂閱：<原因>，交給 Agent subagent（<agent 類型>／<模型>）`。審查照抄 `ask.mjs` 的第一行。
- 計數看實際跑完的那一家：`claude-api` 算 API；`claude`、Agent subagent 算訂閱；codex、agy、pi 算其他家。審查也算，主控自己做的不算。每次 `start`（含 `--continue` 的修正輪）、每次對 pane worker 送出一輪工作、每次 subagent、每次審查各算一次。
- 回來報告「驗證結果」那節加一行：`本輪派工：API <n>／訂閱 <m>（其中退回訂閱 <k>：<原因與次數>）／其他家 <x>`；`k` 含在 `m` 裡。
