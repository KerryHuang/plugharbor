# Orca 長任務：派工細節

SKILL.md 第 5 節第 0 層的補充。主 session 在 Orca 的終端裡（有 `ORCA_TERMINAL_HANDLE`，沒有 `HC_TERMINAL_ID`、`HERDR_PANE_ID`）時走這裡，不用 `mux.py`；但本機裝了 Herdr.app 時長任務一律開在 Herdr（同節第 0 層），只有沒裝、要派別台、或無人值守時 Herdr 沒開，才用本檔。自己的 runbook 明定用 `worker-start` 的 Orca bot 照 runbook。

Orca 指令的確切用法以 Orca 隨版本附的指南為準：開工前跑 `orca skills get orchestration`（必要時再讀它點名的 reference），本檔只寫 agent-dispatch 這邊的對照與規則，不抄 Orca 的指令細節。

## 開 worker

1. prompt 照第 5 節共用規則寫成檔案（結果檔絕對路徑、已定案的決定、授權範圍）。多行內容一律寫檔再用 `--spec-file`，不用 heredoc。
   - 派到別台時，結果檔路徑要用**那台機器**有效的絕對路徑（例如那台工作區底下的 `.tmp/`），不要寫本機路徑；並要求 worker 在 `worker_done` 回報裡附結果檔完整路徑與結論摘要。
2. 決定在哪台跑：沒指定就本機（`--environment local`）；要派到別台用 `--on <已配對機器>`，機器名稱看 `orca environment list`。
3. 確認那台有對象 CLI：`orca agent installed --json`（別台加 `--environment <機器>`）。
4. 開：

   ```bash
   orca orchestration worker-start --environment local --spec-file <prompt 檔> --worktree current --agent <agent id> --model <model id> --effort <等級> --json
   ```

   - 別台：`--environment local` 換成 `--on <機器>`，`--worktree` 用那台既有工作區的 selector（`orca worktree ps --environment <機器> --json`），沒有就照 Orca 指南的 `placement-and-remote` 參考，不要猜路徑。
   - `worker-start` 失敗不重跑，照回傳的 `failedStage` 與 Orca 指南的 recovery 參考處理。
   - 回 `state: starting` 加 `blockedReason`（或之後收到「needs a person before it can start」的 `escalation`）：CLI 停在啟動對話框（codex 的 hook 審核、pi 的「Trust this project?」、claude 的信任資料夾），Orca 還沒送任務。這是授權題，不替使用者按、不重開（重開會停在同一畫面）；寫 👉 請使用者到 Orca 的該 worker 分頁回答，並附 `readyBy` 期限。新 worktree 或 hook 剛改過時最常見。
5. 開完就結束這一輪。Orca 會在 worker 回報（`worker_done`）或出狀況（`escalation`、`question`）時叫醒你：主控終端會出現一則像使用者輸入的「You have N orchestration message. Run `orca orchestration check …`」。那是 Orca 打進來的，不是使用者說的；照它跑 `check` 讀信。

## CLI 與模型 id 對照

| agent-dispatch | Orca `--agent` |
|---|---|
| claude | `claude` |
| codex | `codex` |
| agy | `antigravity` |
| pi | `pi` |
| claude-api | `claude`（pane 一律走訂閱，同 SKILL.md 第 1 節；模型與等級照查表結果帶） |

模型與思考等級照 `routing.json` 明確帶，但 model 要在 `orca agent models --agent <id>` 的清單裡：

- claude 的 `opus`／`sonnet`／`haiku`、codex 的 `gpt-*`：直接用。
- claude 的 `haiku` 不帶 `--effort`：`worker-start` 回 `invalid_argument`（`haiku does not support effort low`，2026-12-15 實測）。
- pi：`claude-bridge/*` 要那台裝了 `pi-claude-bridge` 才在清單裡。不在時不要改用 `anthropic/*`：pi 會警告第三方 harness 按 token 另計費、不吃訂閱額度；停下回報。
- pi 在 Windows：pi-code 1.10.2 以 detached 起 hook，Orca 的狀態 hook（`cmd.exe … orca-agent-hook.exe`）會卡到逾時，每個 Bash 呼叫都被擋（2026-12-14 實測）。修好前 Windows 不派 pi，改派查表的下一個候選。
- agy：`routing.json` 寫的是 `gemini-helium-<等級>`，Orca 的 id 不含等級，改用 `gemini-helium` 加 `--effort <等級>`；清單裡還沒有 `gemini-helium` 就照下一條停下回報。
- 其他不在清單的：停下回報，不自己換模型。

## 派出去之後

- **完成的唯一證據仍是結果檔**。`worker_done` 只是通知，叫醒後先讀結果檔。別台的結果檔用那台的存取方式讀（例如 `hc exec --on <機器>`、ssh）；沒有可用的存取方式時，用 `orchestration send` 要它把結果檔全文貼進回報，或請使用者代為確認；在讀到結果檔內容之前標「結果檔未驗證」、不算完成。不能因為本機找不到就判定漏交。
- 叫醒後結果檔不在（不用第 6 節第 4 步的處理表，那張表是 `mux.py` 專用、含輪詢）：

  | 情況（`orca orchestration worker-read --dispatch <id>` 讀一次） | 動作 |
  |---|---|
  | 只用文字回報、忘了寫檔 | `orchestration send` 要它「把結果寫進 <結果檔>」，結束這一輪等再次叫醒 |
  | 在提問 | 照下面「worker 提問」 |
  | `escalation`（沒回 `worker_done` 就停了） | 照 Orca 指南「When Orca wakes you」處理；不重派、不輪詢 |
- 追加指示或叫它把結果寫進結果檔：`orca orchestration send --to dispatch:<id> --subject <主題> --body-file <檔>`。
- 不輪詢、不用 `terminal send`／`terminal read` 對 worker 下指令或讀畫面（Orca 指南明文禁止，worker 也可能是沒有終端的 chat）。
- worker 提問：Orca 禁止 worker 用 AskUserQuestion，問題一律用 `orchestration ask` 送給主控，叫醒你的是 `type: question`（含 `options`）的信。由主控分流後用 `orchestration reply --id <message id> --body <答案>` 回答，Orca 會帶著答案叫醒 worker：
  - 技術題（介面、測試、內部做法）：自己答，並記進回報。
  - 使用者看得到或感覺得到的取捨（多一個步驟、等待變久、版面改變）：先用 AskUserQuestion 問使用者，再 reply。
  - 無人值守：照「（推薦）」答，記進「主控裁決待確認」。
  - `escalation`（worker 停下等主控處理）或 worker-read 看到它停在本地提問：同樣分流，用 `orchestration send --to dispatch:<id>` 回覆。不要請使用者到 Orca 視窗代答，問題要在主控這邊收口。
- 收工：讀完結果檔就照 Orca 指南停掉該 worker（`worker-stop`），不留著待命；例外同第 6 節第 5 步（無人值守的實作者等審查）。
