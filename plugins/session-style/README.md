# session-style

對話風格 hooks：回覆語言、AskUserQuestion 格式、文字問句、context 提醒、自動標題、compact 後指路 handoff。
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
| PreToolUse `AskUserQuestion` | `ask-question-guard.py` | 題目太短、選項沒說明、沒標（推薦）、沒有「要你決定：」或「只有你知道：」標記就退回（非決策題自己決定），缺標記另寫 `ask-denied` 事件 |
| Stop | `context-size-reminder.py` | Claude Code 250K，Codex 取視窗 80% 與 250K 較低者，無視窗資訊時用 250K |
| UserPromptSubmit、PostToolUse（等待結束） | `rotation.py` | 有交接技能時按 session 記住用量或壓縮提醒，待背景工作結束重新確認。完成或拒絕時依提醒清除待辦 |
| Stop | `reply-language-guard.py` | 使用者用中日韓文提問、這回合卻有整段英文回覆時擋下一次，要求用使用者的語言重述 |
| PreToolUse `Bash\|PowerShell` | `reply-language-guard.py` | 同一套判斷套在工具呼叫的 description，英文就退回改寫 |
| Stop | `text-question-guard.py` | 回合以文字問句結尾、這回合又沒呼叫 AskUserQuestion 時擋下一次，要求改用 AskUserQuestion |
| Stop | `stop-ledger.py` | 本回合最後一次測試或 build 指令失敗就收手時擋一次，要求修到綠燈或寫明失敗原因；每次 Stop 另寫一筆 `turn` 量測事件到 `feedback-loop/stops.jsonl`（超過 5 MB 輪替一代） |
| UserPromptSubmit | `auto-session-title.py` | 套用上一回合建議的 session 標題，不覆寫手動命名；訊息提到標題時注入目前標題與各來源 |
| SessionEnd | `session-end-title.py` | 結束時依最後一則回覆在名稱加「（已完成）」（宣告「可以收工」）或「（已交接）」（行首「已交接：」），都沒有就拿掉本 hook 加的後綴 |
| SessionStart `compact` | `compact-context.py` | context 壓縮後提醒沿用使用者指示的語言與格式；載入版落後已安裝版時提醒；有找到 agent-ops 的 handoff skill 才指路 |

狀態寫在 `~/.claude/`（如 `context-reminder/`），不寫進 plugin 目錄。

## 與 agent-ops 的關係

`compact-context` 會在並排或快取目錄找 `agent-ops` 的 `skills/handoff/SKILL.md`；沒裝 agent-ops 時不提 handoff，其餘照常運作。
