# 派工依主 session 所在環境選層：加入 Orca

日期：2026-12-14　狀態：已核准（2026-12-14）　規模：小改動
> 實作前檢查：✅ 2026-12-14（內容 a00c8d03）

## 起因

使用者的 Claude Code 跑在 Orca 的終端裡（環境有 `ORCA_TERMINAL_HANDLE`、沒有 `HC_TERMINAL_ID`）。`agent-dispatch` 只認 herdr TUI 與 Herdr.app（hc），`mux.py env` 回 `backend: none`，長任務一路退到 Ghostty 分割或看不見的背景 worker。使用者機器上的 Orca（已配對兩台遠端機器）與 hc 都沒被用到。user 層 `dispatch.md` 也把長任務寫死成「herdr pane worker」。

## 目的

派工時依**主 session 實際所在的環境**選 worker 的開法，不預設 Herdr。

- 目標：主 session 在 Orca 終端時，長任務用 Orca 開看得見的 worker，可跨機器（Orca 已配對的機器）。
- 目標：`dispatch.md` 長任務列改成依環境選層，並寫進 Orca。
- 非目標：替 `mux.py` 加 Orca 後端；讓 unattended、`worker_ctx.py` 等直接呼叫 `mux.py` 的流程在 Orca 內改用 Orca（之後另案）；`handoff`、`team` skill 與 `communication.md` 的 herdr 字樣（不在本次範圍）。
- 反目標：違反 Orca 官方用法（用 `terminal send` 對 agent 傳訊、輪詢 worker）；`dispatch.md` 變長。

## 做法（已選）

考慮過三種：

| 做法 | 取捨 |
|---|---|
| **A. Orca 層交給 Orca 的 `orchestration`**（已選） | 改動小、走官方路徑、Orca 改版不用跟著修；直接呼叫 `mux.py` 的流程暫時用不到 Orca |
| B. `mux.py` 加 Orca 後端 | 所有呼叫者受惠，但 Orca 是「做完叫醒派工者」，`mux.py` 是阻塞等待，硬接要大量轉接 |
| C. 用 Orca 終端指令（split／send／wait）開 pane | 最像現在的 hc 後端，但 Orca 指南明文禁止用 `terminal send` 對 agent 傳訊 |

使用者選 A。

## 設計

### 選層順序（`SKILL.md` 第 5 節）

第 1 層之前加一層，依序取第一個成立的：

0. **Orca**：環境有 `ORCA_TERMINAL_HANDLE` 且沒有 `HC_TERMINAL_ID`／`HERDR_PANE_ID`（主 session 在 Orca 終端，而不是在 Orca 裡又開的 Herdr）。
1. herdr／Herdr.app（現行，`mux.py env` 不是 `none`）。
2. Ghostty 分割（現行）。
3. 背景 worker（現行）。

### Orca 層步驟（`SKILL.md` 新增一小節，細節放 `references/orca-long-task.md`）

- 機制交給 Orca 隨版本附的指南：先跑 `orca skills get orchestration` 照它做（不把 Orca 指令細節抄進 plugharbor，Orca 改版時不用跟著修）。
- 開 worker：`orca orchestration worker-start --environment local --spec-file <prompt 檔> --worktree current --agent <id> [--model <m>] [--effort <e>]`；跨機器把 `--environment local` 換成 `--on <已配對機器>`。
- CLI 對照：claude→`claude`、codex→`codex`、agy→`antigravity`、pi→`pi`；模型、思考等級照 `routing.json` 明確帶。開工前用 `orca agent installed [--environment <機器>]` 確認該機器有這個 CLI。
- 模型 id 對照：`routing.json` 的 model 要在 `orca agent models --agent <id>` 清單裡。2026-12-14 查證：claude 的 `opus`／`sonnet`／`haiku`、codex 的 `gpt-*`、pi 的 `claude-bridge/*` 都在；agy 的 `gemini-4-hydrogen-<等級>` 不在，Orca 只有 `gemini-4-hydrogen`，等級改用 `--effort <等級>` 帶。其他不在清單的就停下回報，不自己換模型。
- 回報：開完就結束這一輪，由 Orca 叫醒（worker 回 `worker_done`）；不輪詢、不讀或寫 worker 的終端。要追加指示用 `orchestration send --to dispatch:<id>`，看進度用 `worker-read`。
- 第 5 節的共用規則照用：prompt 寫結果檔絕對路徑、已定案的決定、授權範圍；**完成的唯一證據仍是結果檔**，`worker_done` 只是通知。
- worker 卡住要問人：~~請使用者到 Orca 視窗回答~~ 已由下方「補充：worker 提問分流」取代。

### `dispatch.md`（user 層，setup 的 home 目錄 `rules/dispatch.md`）

字數不增加，改法：

- 長任務列「交給」欄：「herdr（TUI 或 Herdr.app）pane worker」改為「所在環境的 worker（Orca／Herdr.app）」（環境與後端的對應只寫在 SKILL.md，規則不重複，字數才壓得住）；括號內的「不開 pane」改「不開 worker」。
- 「herdr worker 最貴」改「長駐 worker 最貴」，句中「pane」改「worker」。
- 「派工帶模型」的「pane 與其他 CLI」改「worker 與其他 CLI」。
- 「能自己做就不交回」的「（不在 herdr 就同 session 做）」改「（無 worker 環境就同 session 做）」。
- `setup/adapters/runtime.md` 同一句話的副本同步改。
- 改完量字數（`wc -m`），不得超過現行 3615 bytes 對應的字數。

### 其他同步

- `SKILL.md` frontmatter description 維持原字（改成「Orca／Herdr worker」會多 13 字，違反不變長）。
- `agent-ops` CHANGELOG（起因如上）、版號 minor bump；`fix/agent-ops-closeout` 分支已占 0.56.0，合併時以當下 main 的下一個 minor 為準。

## 驗收

### AC-01 Orca 終端內派本機 worker [api]
#### 步驟
1. 在 Orca 終端裡的 Claude Code session（有 `ORCA_TERMINAL_HANDLE`、沒有 `HC_TERMINAL_ID`）照新 `SKILL.md` 第 5 節選層
2. 用 `orca orchestration worker-start --environment local --spec-file <prompt 檔> --worktree current --agent claude --model sonnet --effort low` 派一個只做「把 `hostname` 輸出寫進 <結果檔>」的 worker，然後結束這一輪
#### 預期
- 選到的層是 Orca（不是背景 worker）
- worker-start 回 receipt，含 dispatch id
- Orca 叫醒主 session，收到 `worker_done`
- <結果檔> 存在，內容是本機的 hostname

### AC-02 Orca 跨機器派到 msi [api]
#### 步驟
1. 同 AC-01，但把 `--environment local` 換成 `--on msi`，`--worktree` 改成 msi 上既有的工作區（由 `orca worktree ps --environment msi` 取得）
#### 預期
- worker-start 回 receipt，含 dispatch id
- Orca 叫醒主 session，收到 `worker_done`
- worker 回報內容含 `MSI`

### AC-03 規則與驗證 [api]
#### 步驟
1. 在 worktree 根目錄跑 `python3 scripts/ci/validate.py`
2. 比對改動前後的 user 層 `dispatch.md`：`wc -m`
3. 比對改動前後 `agent-dispatch` 的 frontmatter description：`wc -m`
#### 預期
- validate.py 印出「plugin 驗證通過」且 exit 0
- `dispatch.md` 改後字數 ≤ 改前字數
- description 改後字數 ≤ 改前字數

## 留給實作者

- `references/orca-long-task.md` 的確切文字。
- Orca 層偵測條件寫在 SKILL.md 文字裡即可，不改 `mux.py`。

## 補充：worker 提問分流（2026-12-14，agent-ops 0.57.1）

工作卡 `plugharbor--orca-orchestration` 的 spike 結果：Orca 給 worker 的前言禁止它用 AskUserQuestion，問題一律用 `orchestration ask` 送給主控。主控用 `check` 收到 `type: question`（含 options），`reply --id` 之後 Orca 帶著答案叫醒 worker。這一輪實測走通。請使用者到 Orca 視窗回答，會讓問題卡在主控的信箱裡。

使用者裁決（2026-12-14）：由主控分流。技術題主控自己答，並記進回報；使用者看得到或感覺得到的取捨，先用 AskUserQuestion 問使用者，再 reply；無人值守時照「（推薦）」答，記進「主控裁決待確認」。

- `references/orca-long-task.md`：原本「卡在提問」那條改成上面的分流規則。
- `dispatch.md`：「不替它回答」限定在 pane worker，加上「Orca worker 的提問由主控分流後回覆」；同一行的代答操作細節搬到 SKILL.md 第 6 節第 4 步的 blocked 列。字數 1781 → 1777。
