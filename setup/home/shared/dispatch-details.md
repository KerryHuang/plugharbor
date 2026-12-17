# 派工細節

`~/.claude/rules/dispatch.md` 的按需補充：紅線在規則檔，這裡是做法。派 worker、開 pane、交辦跨 session 工作前讀。

## 路由

- 判準表定怎麼派，路由表定派給誰。照該派法能用的第一個候選派（pane 沒有 claude-api）、帶回傳的 `model`、`effort`；claude 以外（含 claude-api）走 `agent-dispatch`。
- Agent subagent 只派 claude，限要 MCP／Web、未提交改動、目前對話 context 三種；首選不是 claude 時回報寫偏離理由。
- 一般審查跑 `reviewer <作者 CLI>`，最終與高風險審查照 agent-dispatch 第 4 節；逐件（task）審查例外，只派同家族一位，`crossReview` 的路徑與行數門檻改由推送前那次整條分支的跨家族審查涵蓋（使用者 2026-12-17）。退件兩次才升一級，寫「升級理由：…」。

## 拆分與平行

- 平行與否看**共用資源**（同一 worktree、檔案、build／測試產物、瀏覽器、DB 寫入、吃 CPU 的測試）。長工作丟背景前先做或派不衝突的待辦，沒有才等、不輪詢。
- **該不該拆**：能力、工具、context、驗證迴圈都相同就不拆；「實作＋測試」是一件事，失敗後的診斷才另派。
- 派工 prompt 自足的反例：worker 得讀完整對話才做得下去＝沒切乾淨。
- **長駐 worker 最貴**：完整 session，context 每輪重讀；判準表落在自己做或 subagent 時才省 worker，不拿此句推翻長任務列；預估 15 分鐘以上卻改派 subagent 時，回報寫偏離理由。
- 「能自己做就不交回」的做法：照判準表自己跑或派 session，不等、不問、不叫使用者貼 prompt（選不到可用的層就同 session 做）。

## 工作卡與跨 session

- **工作卡**（`agent-ops:team`）：跨 session 的工作開工先認領或建卡；碰到不屬於自己卡的事（含別的專案）先 `route` 照結果交辦，不叫使用者轉貼；收工前更新卡。
- 跨 session 訊息每則讓收方整段 context 重送，所以只在完成或卡住時發。
- pane worker 卡住時不替它回答，請使用者 attach（授權代答見 agent-dispatch 第 6 節）；Orca worker 的提問由主控分流後回覆。
- 關 worker 前：結果檔存在、狀態 idle、輸入框空白都不算「使用者不在跟它談」的證據；比對它 transcript 最後一則 user 訊息時間，晚於結果檔就不關，回報後等使用者說收工。

## 其他

- **驗 agent 遵從率要開新 session**：同 session 派出的 subagent 用 process 啟動時的定義快照，`/clear` 不重載 plugin。同 session 只能驗機制。
- **瀏覽器**：claude-in-chrome 連了多台瀏覽器時，開分頁前先 `list_connected_browsers` 選使用者面前那台；用完沒關會佔住 port／profile。
- **主 session 做機械性工作**（批次改格式、搬檔、逐筆重跑）前，先提醒使用者切小模型。
