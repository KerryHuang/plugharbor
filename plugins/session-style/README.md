# session-style

個人對話風格 hooks：回覆語言、AskUserQuestion 格式、文字問句、context 提醒、自動標題、compact 後指路 handoff。
需要統一對話習慣時才裝；只要通用護欄請裝 `guardrails`。安裝後自動註冊，不需改 `settings.json`。

## 安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install session-style@plugharbor
```

需要 `python3`（或 `python`）與 bash；找不到 python 時 hook 一律靜默 exit 0，不影響主流程。

## Hooks

| 事件 | Hook | 作用 |
|------|------|------|
| PreToolUse `AskUserQuestion` | `ask-question-guard.py` | 題目太短、選項沒說明、沒標（推薦）就退回 |
| Stop | `context-size-reminder.py` | context 越過級距時提醒 |
| Stop | `reply-language-guard.py` | 使用者用中日韓文提問、這回合卻有整段英文回覆時擋下一次，要求用使用者的語言重述 |
| PreToolUse `Bash\|PowerShell` | `reply-language-guard.py` | 同一套判斷套在工具呼叫的 description，英文就退回改寫 |
| Stop | `text-question-guard.py` | 回合以文字問句結尾、這回合又沒呼叫 AskUserQuestion 時擋下一次，要求改用 AskUserQuestion |
| UserPromptSubmit | `auto-session-title.py` | 套用上一回合建議的 session 標題，不覆寫手動命名；訊息提到標題時注入目前標題與各來源 |
| SessionStart `compact` | `compact-context.py` | context 壓縮後提醒沿用使用者指示的語言與格式；載入版落後已安裝版時提醒；有找到 agent-ops 的 handoff skill 才指路 |

狀態寫在 `~/.claude/`（如 `context-reminder/`），不寫進 plugin 目錄。

## 與 agent-ops 的關係

`compact-context` 會在並排或快取目錄找 `agent-ops` 的 `skills/handoff/SKILL.md`；沒裝 agent-ops 時不提 handoff，其餘照常運作。
