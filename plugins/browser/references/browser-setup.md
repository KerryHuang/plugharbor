# 瀏覽器 MCP 標準註冊（每台機器）

哪個情境用哪個瀏覽器工具，見 [browser-tooling.md](browser-tooling.md) 的分工表；本檔只寫怎麼註冊。
`chrome-devtools` 與 `playwright` 兩個 MCP 的註冊一律 **`--isolated`**。以 `chrome-devtools` 為例：
每個 session 開自己的拋棄式 Chrome（暫存 profile、獨立 cookie jar，headless 不跳視窗），
session 結束自動消失。跨 session 的 profile lock／登入互踢／分頁互見／resize 互擾
在結構上不存在，不需要任何 daemon 或協調。理由見 `browser-tooling.md`。

## Claude Code — `~/.claude.json` → `mcpServers.chrome-devtools`

macOS／Linux：
```json
{"command": "npx", "args": ["-y", "chrome-devtools-mcp@latest", "--isolated", "--headless", "--redact-network-headers", "--viewport", "1680x1000"]}
```

Windows：
```json
{"command": "cmd", "args": ["/c", "npx", "-y", "chrome-devtools-mcp@latest", "--isolated", "--headless", "--redact-network-headers", "--viewport", "1680x1000"]}
```

## Codex — `~/.codex/config.toml`

```bash
codex mcp remove chrome-devtools
codex mcp add chrome-devtools -- npx -y chrome-devtools-mcp@latest --isolated --headless --redact-network-headers --viewport 1680x1000
```

Windows Git Bash 前面加 `MSYS_NO_PATHCONV=1`（否則 `/c` 會被轉成 `C:/`），且 command 用 `cmd /c npx …`。
Codex `exec` 非互動模式的 approval policy 是 `never`：在 `-s workspace-write`、`-s read-only` 下，`new_page` 這類操作會失敗，回報 `MCP tool call requires approval, but approval policy is never`（`list_pages` 可用；`danger-full-access` 不受影響）。
要讓背景的 Codex 操作瀏覽器，在 `~/.codex/config.toml` 的 `[mcp_servers.chrome-devtools]` 加一行（`codex mcp add` 沒有對應參數，重新註冊後要補回）：

```toml
default_tools_approval_mode = "approve"
```

加了之後，點擊、填表、送出都不再詢問，所以只用在 `--isolated` 的拋棄式瀏覽器，不要設在能寫入資料或帶登入狀態的 MCP。

## 偶爾要看畫面（Claude Code）

平常一律 `--headless`，視窗不會搶焦點，也不會和使用者自己的 Chrome 混在一起。要親眼看 agent 操作或在頁面上親手登入時，另存一份設定檔（例 `~/.claude/mcp-headed.json`），名稱同樣用 `chrome-devtools`、拿掉 `--headless`：

```json
{"mcpServers": {"chrome-devtools": {"command": "npx", "args": ["-y", "chrome-devtools-mcp@latest", "--isolated", "--redact-network-headers", "--viewport", "1680x1000", "--executablePath", "<Chrome for Testing 執行檔絕對路徑>"]}}}
```

用 `claude --mcp-config ~/.claude/mcp-headed.json` 開 session：同名會蓋掉 user 層那組，只啟動一份，agent 不用改。

- `--executablePath` 指向 Chrome for Testing，是為了和平常的 Chrome 分成兩個 app；拿掉就開 Google Chrome。官方只支援這兩種。
- Playwright 快取裡的 Chrome for Testing 路徑帶版號，升級後會失效，開不起來先查路徑。

## `--redact-network-headers`

`get_network_request` 預設把 request／response headers 原樣輸出，Authorization 的 Bearer token 會進 agent 回報與 transcript（2026-11-04 曾實際發生）。這個旗標用白名單：不在白名單的 header 一律顯示 `<redacted>`（連 `sec-fetch-*`、`content-length` 也遮）；**回應內文不遮**，登入 API 回傳的 JWT 照樣外露，不要落檔或貼出登入回應內文。真要查 header 時，暫時拿掉旗標並重啟 session，查完改回來。doctor 缺旗標只警告、不判 FAIL。

## Playwright MCP

名稱固定 `playwright`（doctor 不認別名）。`--output-dir` 填絕對路徑的暫存目錄。

Claude Code — `~/.claude.json` → `mcpServers.playwright`，macOS／Linux：
```json
{"command": "npx", "args": ["-y", "@playwright/mcp@latest", "--isolated", "--headless", "--viewport-size", "1680x1000", "--output-dir", "/tmp/playwright-mcp"]}
```

Windows（註冊時把 `%TEMP%\playwright-mcp` 展開成實際絕對路徑；下例的 `username` 換成自己的帳號）：
```json
{"command": "cmd", "args": ["/c", "npx", "-y", "@playwright/mcp@latest", "--isolated", "--headless", "--viewport-size", "1680x1000", "--output-dir", "C:\\Users\\username\\AppData\\Local\\Temp\\playwright-mcp"]}
```

Codex：
```bash
codex mcp remove playwright
codex mcp add playwright -- npx -y @playwright/mcp@latest --isolated --headless --viewport-size 1680x1000 --output-dir <絕對暫存路徑>
```

Windows Git Bash 的注意事項同 chrome-devtools 的 Codex 段。

- 要 `--output-dir`：不給的話快照會寫進工作目錄的 `.playwright-mcp/`，污染專案。doctor 缺旗標只警告、不判 FAIL。
- 不要加 `--codegen none`：產 spec 靠工具回應裡的 Playwright 程式碼（預設就是 `typescript`），doctor 會判 FAIL。

### 本機秘密代號

需要自動登入時，使用者在該專案專用的 Playwright MCP 參數加 `"--secrets", "<私有檔絕對路徑>"`，重啟 MCP。只放該站測試帳密，不共用跨站設定。私有檔排除版控、限本人讀寫。MCP 0.0.88 支援 dotenv 的 `鍵: 值`（冒號後一個空格），每鍵一行，鍵名為 `live-drive-username`、`live-drive-password`，值與 live-drive 本機登入設定相同。專用帳密檔可直接沿用，禁止在自動載入的指示檔存放帳密。值含 dotenv 特殊字元時須依 dotenv 格式引用並核對解析結果。勿啟用錄製、trace 或登入畫面截圖。

`browser_type` 的 text 僅傳鍵名。回應需為 `fill(process.env['live-drive-password'])` 等環境變數引用。若是字串常值，代號未解析，停止且不送出。只對可信同源登入頁操作，網頁仍能看到實際輸入值。

## 改完之後

- **重啟 session**——MCP 設定在啟動時讀取。
- 跑 `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/browser-doctor.py --host both --need any`，最後一行是 `OK`；要用的工具那一行也要是 `OK`（`--need any` 任一可用就算過）。
- 每個 session 的 Chrome 都是全新的。無安全通道時遇登入頁即停，禁止直接填帳密。

## 四件不要做的事

- 不要用 `--browserUrl`／`--autoConnect` 附掛共用 Chrome——那是把 cookie jar 與分頁也共用起來，正是要根除的形狀。
- 不要依賴 `--viewport`：它只對第一個分頁做一次 OS 視窗 resize，`isolatedContext` 開的新視窗吃不到、headed 模式還會被螢幕高度夾住。尺寸由 agent 對自己的頁 `emulate(viewport: "1680x1000x2")`。
- 不要在 agent 用 `claude-in-chrome`——它需要 Claude Code `/login` 訂閱帳號，Codex 沒有這條路。它只給主 session，在沒裝 ego-lite 時用於需要使用者既有登入的後台。
- 不要用包裝腳本（如 `~/.claude/bin/chrome-devtools-mcp.sh`）代替直接註冊——doctor 看的是 args 裡有沒有 `chrome-devtools-mcp` 與 `--isolated`，包裝腳本會被判「未註冊」。
