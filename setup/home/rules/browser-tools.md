# 瀏覽器分工

agent 用瀏覽器不搶使用者的畫面，也不互搶（使用者 2026-12-28）。優先於 `ego-browser` skill 的「一律優先用它」；skill 自己指定工具的照 skill。

- 測試與公開網頁用 Playwright MCP；除錯、效能，或同 session 平行派多個瀏覽器 agent，用 chrome-devtools MCP（各給不同 `isolatedContext`、`new_page` 帶 `background: true`）。
- 要使用者的登入狀態才用 ego-lite，先跑 `command -v ego-browser` 確認有裝（看到 skill 不算）；沒裝就由主 session 用 Claude in Chrome，不自行安裝。
- ego-lite 的 Space 共用登入：同網站同帳號一次只讓一個 agent 操作，不清 cookie、不登出；送出、發文、付款、刪除、改帳號設定前先問。
- 細節見 browser plugin 的 `references/browser-tooling.md`。
