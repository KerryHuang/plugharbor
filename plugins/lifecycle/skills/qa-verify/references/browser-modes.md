# 瀏覽器模式

qa-verify 的三個 agent（`qa-planner`／`qa-fixture`／`qa-runner-ui`）同時掛 `mcp__playwright__*` 與 `mcp__chrome-devtools__*` 工具；一次驗收只走一條路徑，派工欄位 `browser` 三個 agent 給同一值。哪個情境用哪個工具見 `browser` plugin 的 browser-tooling 參考檔。

## 選擇規則（SKILL.md Step 0 決定）

| 偵測結果 | `browser` | 產 spec |
|---|---|---|
| 有 `mcp__playwright__browser_navigate` | `playwright` | 是 |
| 沒有，但有 `mcp__chrome-devtools__navigate_page` | `chrome-devtools`（退路） | 否 |
| 都沒有 | 停 | — |

註冊做法見 `browser` plugin 的 browser-setup 參考檔；連不上可跑該 plugin 的 browser-doctor 腳本（`--need any`，逐項列兩個 MCP 的狀態）。

## Playwright MCP

- **隔離**：`browser_tabs(action: new, isolatedContext: <名>)` 開出的分頁有獨立的 cookie／localStorage，登入限已登入狀態或本機秘密代號（見 environments.md），無安全通道即停。
- **沒有分頁 id**：其他工具一律作用在「目前分頁」。所以同一 session 的 Playwright agent **依序派、不並行**。
- viewport 由註冊的 `--viewport-size` 決定；agent 回報實讀值。
- 沒有 header 遮罩旗標：網路請求只記方法、URL、狀態碼。

## chrome-devtools MCP（退路）

`--isolated` 標準註冊：每個 session 一個拋棄式 Chrome。agent 照自己定義裡的退路四條（`isolatedContext`、`pageId`、`emulate`）操作。退路沒有 codegen，**不產 spec**，報告註明。
