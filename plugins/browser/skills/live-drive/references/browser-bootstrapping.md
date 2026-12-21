# 瀏覽器連線、登入、截圖落地（live-drive）

## 連線

MCP 註冊（`chrome-devtools`、e2e 用的 `playwright`）一律帶 `--isolated`——標準與 Codex 寫法見
`${CLAUDE_PLUGIN_ROOT}/references/browser-setup.md`；隔離模型與同 session 四條規則見
`${CLAUDE_PLUGIN_ROOT}/references/browser-tooling.md`。

起手 `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/browser-doctor.py --host <claude|codex> --need <playwright|chrome-devtools>`
（e2e 用 `playwright`，其他模式 `chrome-devtools`）。最後一行非 `OK` 就停（e2e 的退路見 SKILL.md Step 1）：
它會印標準註冊寫法，請使用者改完重啟 session。不要自己開 Chrome、不要開 9222、不要協調 lock。

工具回 `Could not connect to Chrome` 而 doctor 是 `OK`：重試一次；仍失敗回報原始錯誤訊息。

## 登入

每個 isolatedContext 有獨立 cookie jar。登入只用本次 context 已有的登入態，或依 `${CLAUDE_PLUGIN_ROOT}/references/browser-setup.md` 設定的 Playwright MCP 秘密代號。chrome-devtools 遇登入頁即停。禁止讀取、詢問或轉交原值。

## 截圖落地

`take_screenshot` 的 `filePath` 只准 workspace roots 內：一律先落 `<ws>/.tmp/live-drive/<session>/`，
交付 repo 可能在 workspace 外，由主 session 於 Step 3 複製。

## 收尾

agent 只關自己的分頁。主 session 若手動起過 Chrome，回報完成的同一輪關掉並驗證。
