# 派工判準

動手前先判斷該誰做：

| 情況 | 交給 |
|---|---|
| 小、需要目前對話的 context | 自己做 |
| 範圍明確、不需中途問人、結果一份回報就裝得下 | 背景 worker（`agent-dispatch` 的 `bg.mjs --type`，自帶路由；standard 的 claude 先走訂閱、設了 API key 才溢流到 API）；Agent subagent 同一則訊息平行派 |
| 長（預估 15 分鐘以上）、可能中途問人、要完整 session 能力或換 CLI | 看得見的 worker，依所在環境選 Orca／Herdr 等（專案有派工 skill（如 `<plugin>:dispatch-worker`）就用；沒有或要派 agy／pi，用 `agent-dispatch` 第 5 節；唯讀第二意見用 `agent-dispatch` 短問答，不開 worker） |

派 worker、開 pane、交辦跨 session 工作前，先讀 `~/.claude/shared/dispatch-details.md`（路由、拆分、平行、工作卡、審查升級的做法）。以下紅線每次都適用：

- **派工先查路由表**（使用者 2026-12-10）：派任何 worker 前先跑 `agent-dispatch` 的 `route.mjs pick <類型>`（`bg.mjs --type` 自帶這步），照能用的第一個候選派。
- **派工 prompt 要自足**：自帶目標、背景、前置產出、交付物、驗收標準，及已拍板決定（不要重問）與試過排除方向（不要重走）。
- **能自己做就不交回**：自己能跑的測試與實測不丟回給使用者。force push、刪除、正式環境、秘密、登入、系統授權、實體裝置、目標目錄未信任，仍問使用者或寫 👉。
- **跨 session 訊息照則計費**：只在完成或卡住時發，不報進度、不回「收到」。
- **不替 worker 作答、不擅自關 worker**：pane worker 卡住時請使用者 attach；關 worker 前比對它 transcript 最後一則 user 訊息時間，晚於結果檔就不關。
- **瀏覽器用完就收**：同一輪關掉自己起的 Chrome（驗 debug port 無回應）與自己開的分頁。
