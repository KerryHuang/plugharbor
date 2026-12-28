# browser

瀏覽器實機操作。提供 Chrome 實機驅動、畫面勘察與截圖標註。

## 安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install browser@plugharbor
```

## 環境需求

| 項目 | 用途 | 備註 |
|------|------|------|
| chrome-devtools MCP | 除錯、探索、截圖勘察 | 一律以 `--isolated --headless` 註冊，標準寫法見 `references/browser-setup.md` |
| Playwright MCP | `live-drive` 的 e2e（產 spec） | 選配；沒有時 e2e 退回 chrome-devtools、不產 spec |
| ego-lite | 需要使用者既有登入的後台 | 選配；沒裝時由主 session 用 Claude in Chrome，分工見 `references/browser-tooling.md` |
| Chrome | MCP 啟動的瀏覽器 | `scripts/find-chrome.sh` 協助找路徑 |
| Pillow | 截圖標註（`annotate-screenshot`） | 缺件時自動裝進 plugin venv |

註冊後重啟 session，再跑：

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/browser-doctor.py
```

輸出 `OK`（退出碼 0）才算就緒；否則它會印出標準註冊寫法。要連 Playwright MCP 一起查就加 `--need chrome-devtools|playwright|any`（逐項列狀態，最後一行依 `--need` 判定）。

## skills 與 agents

| 名稱 | 類型 | 說明 |
|------|------|------|
| `live-drive` | skill | 透過瀏覽器 MCP 操作執行中的系統：重現問題（investigate）、跑 e2e（Playwright，可收成 spec）、探索現況（explore）。正式環境一律唯讀。 |
| `annotate-screenshot` | skill | 在截圖上畫框、編號、圖例、遮罩，或合成調整後示意圖；輸出 `-annotated.png` 並保留 clean 原圖。截圖前的假資料替換見 `references/anonymize-before-capture.md`。可由其他 skill、agent 叫用。 |
| `browser-surveyor` | agent | 走到指定畫面，記錄欄位、預設值、驗證訊息、console、network，截圖落證據檔。只觀察不解讀；由 `live-drive` 派發。 |

## 登入設定

`live-drive` 讀 workspace 的 `.claude/live-drive.local.md`（或專案指定的私有檔）取得 `live-drive-url`、`live-drive-username`、`live-drive-password`（一行一鍵，`鍵: 值`，值不加引號）。此檔勿提交，只供本機腳本讀取。避免把帳密放在 [Claude Code 會自動載入的指示檔](https://code.claude.com/docs/en/memory)，包括 `CLAUDE.local.md`。自動登入需設定 [Playwright MCP 秘密代號](references/browser-setup.md#本機秘密代號)，無安全通道時遇登入頁即停。

## 其他 CLI

skill 以 Claude Code 用語撰寫；Pi 等其他 harness 先讀 `references/harness-terms.md`。Codex／Pi 只保證 skill 載入得到，跨 CLI 的叫用語法未實測。
