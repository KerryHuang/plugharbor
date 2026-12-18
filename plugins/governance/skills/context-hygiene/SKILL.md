---
name: context-hygiene
description: Use when 對話很長 / context 快滿 / 連續修同一錯誤失敗 / 即將切換到無關任務 / 要讀大量檔案探索 / agent 交接（handoff）/ 對話要搬到別的專案目錄 / 使用者說「對話太長」「感覺變笨」「context 滿了」「要不要清一下」「clean context」時。
---

# Context 衛生

長對話品質下降多半是 context 填滿後注意力被稀釋。趁還沒滿時主動處理，不等 auto-compact（它在最滿的時候才觸發，摘要最差）。

## 決策樹

每次回應結束、收到下一則訊息時由上而下評估，命中即停：

1. 同任務、同一錯誤連續修失敗 2 次以上 → 建議 Rewind，帶著教訓重試。
2. 同任務、部分段落已冗餘 → 建議 `/rewind` 的 Summarize from here。
3. 同任務、對話已相當長 → 建議 `/compact focus on <本任務重點>`（寫明保留什麼、丟掉什麼）。
4. 跳到無關的新任務 → 建議 `/clear`，並先替使用者寫好 brief。
5. 接下來要讀 5 個以上檔案或跨模組探索，且之後只要結論 → 派 subagent。
6. 其他 → 繼續，不打擾。

## 六個動作

| 動作 | 指令 | 留下什麼 | 丟掉什麼 |
|---|---|---|---|
| Continue | （繼續打字） | 全部 | 無 |
| Rewind | `Esc Esc`／`/rewind` → Restore | 選定訊息之前 | 之後全部 |
| Summarize from here | `/rewind` → Summarize | 選定訊息之前 | 之後壓成摘要 |
| Compact | `/compact focus on …` | 摘要 | 原始細節 |
| Clear | `/clear` 加 brief | brief | 整段對話 |
| Subagent | Agent 工具 | 結論 | tool output |

## `/clear` 後的 brief

用 `agent-ops:handoff`「寫交接檔」那一步的五節範本（有裝 agent-ops 就讀它的 SKILL.md）；沒裝就照這五節寫：目標與驗收標準／已完成／已拍板的決定／試過但排除的方向／下一步。

## 提醒觸發

| 偵測訊號 | 提問 |
|---|---|
| 對話累積相當長 | 「要不要 `/compact focus on …`？有想保留的重點請告訴我」 |
| 同一問題連續 2 次修正失敗 | 「context 可能被失敗痕跡污染，要不要 rewind 回失敗前再試？」 |
| 話題跳到無關領域 | 「這像是新任務，要不要 `/clear`？我先整理 brief」 |
| 即將讀超過 5 個檔 | 「要不要我派 subagent 處理，只回報結論？」 |
| subagent 回報後只用到結論 | 「過程輸出還要用嗎？不用可以 compact 掉」 |

## 交接與搬家

- 多階段接力只交結論、佐證出處與已排除的假設，不交過程；進實作前先落 checkpoint，驗證完之前不壓掉實作中的線索。
- 對話開錯目錄、要歸到別的專案：照 [references/move-session.md](references/move-session.md)（有 agent-ops 先走自動化）。
- CLAUDE.md、rules 太肥或不知道該放哪層：照 [references/config-layering.md](references/config-layering.md)。

## 禁止

- 不擅自執行 `/clear`、`/compact`、`/rewind`，一律用問句提議。例外：使用者啟用的交接（`agent-ops:handoff`）與自動駕駛會自己換 session，照它們的規則。
- 同一提醒被拒一次，本對話不再提。
- 不在任務進行到一半時打斷，等段落結束再問。
