# 派工依主 session 所在環境選層：加入 Orca

日期：2026-12-14　狀態：待核准　規模：小改動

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
- 回報：開完就結束這一輪，由 Orca 叫醒（worker 回 `worker_done`）；不輪詢、不讀或寫 worker 的終端。要追加指示用 `orchestration send --to dispatch:<id>`，看進度用 `worker-read`。
- 第 5 節的共用規則照用：prompt 寫結果檔絕對路徑、已定案的決定、授權範圍；**完成的唯一證據仍是結果檔**，`worker_done` 只是通知。
- worker 卡住要問人：不替它回答，告訴使用者 worker 名稱與它在問什麼，請使用者到 Orca 視窗回答。

### `dispatch.md`（user 層，setup 的 home 目錄 `rules/dispatch.md`）

字數不增加，改法：

- 長任務列「交給」欄：「herdr（TUI 或 Herdr.app）pane worker」改為「看得見的 worker，依主 session 所在環境：Orca → Orca worker、Herdr.app → hc pane」；括號內的「不開 pane」改「不開 worker」。
- 「herdr worker 最貴」改「長駐 worker 最貴」，句中「pane」改「worker」。
- 「派工帶模型」的「pane 與其他 CLI」改「worker 與其他 CLI」。
- 「能自己做就不交回」的「（不在 herdr 就同 session 做）」改「（沒有 Orca／Herdr.app 就同 session 做）」。
- 改完量字數（`wc -m`），不得超過現行 3615 bytes 對應的字數。

### 其他同步

- `SKILL.md` frontmatter description 的「長任務開 pane 或背景 worktree」改「長任務開 Orca／Herdr worker 或背景 worktree」，不得變長（不行就維持原字）。
- `agent-ops` CHANGELOG（起因如上）、版號 minor bump；`fix/agent-ops-closeout` 分支已占 0.56.0，合併時以當下 main 的下一個 minor 為準。

## 驗收

1. 在本 session（Orca 終端）照新 `SKILL.md` 派一個無害的 claude worker（本機），確認：worker 在 Orca 視窗看得見、寫出結果檔、Orca 叫醒主 session。
2. 同上，加 `--on msi` 派到 msi，確認結果回得來。
3. `python3 scripts/ci/validate.py` 通過；`dispatch.md` 字數不超過原本；`install.sh --check` 顯示本機 `~/.claude/rules/dispatch.md` 與 repo 差異（同步後歸零）。

## 留給實作者

- `references/orca-long-task.md` 的確切文字。
- Orca 層偵測條件寫在 SKILL.md 文字裡即可，不改 `mux.py`。
