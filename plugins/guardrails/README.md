# guardrails

通用護欄：git 紅線 guard、失敗迴圈提醒、桌面通知。不含任何個人習慣，只裝這個也能用。
安裝後自動註冊，不需改 `settings.json`。

## 安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install guardrails@plugharbor
```

需要 `python3`（或 `python`）與 bash；找不到 python 時 hook 一律靜默 exit 0，不影響主流程。

## Hooks

| 事件 | Hook | 作用 |
|------|------|------|
| PreToolUse `Bash\|Write\|Edit\|MultiEdit` | `guard.py` | 依 guard 規則檔攔截（deny／ask） |
| PostToolUseFailure、UserPromptSubmit | `loop-guard.py` | 同一輪同一失敗第 3 次注入「停下重估」提示，之後再犯只提醒使用者；subagent 各自計數，換一則 user 訊息歸零 |
| Notification、Stop | `notification.sh` | 等你回應／完工時的桌面通知與音效（macOS、Linux、Windows Git Bash）；在 herdr 內讓位給 herdr 自己的通知 |

loop-guard 的狀態寫在 `~/.claude/loop-guard/`，通知音效快取在 `~/.claude/notification-sound.wav`，不寫進 plugin 目錄。

## 分層 guard

每個 `guards/*.md` 是一條規則，frontmatter 欄位 `tool`、`pattern`（regex）、`action`（`deny`／`ask`）、`evidence`（為什麼有這條，缺了不載入），內文是被攔時給 agent 看的修法。

讀取順序：`plugin/guards` → `~/.claude/guards` → `<專案>/.claude/guards`，同名檔由後讀的覆寫；
專案想放寬內建規則，放一個同名檔即可。命中多條時 deny 優先。內建規則：

- `git-add-all`（deny）：擋 `git add -A` / `.` / `--all`
- `git-destructive`（ask）：force push、`reset --hard`、`clean -f`

pi 以 `pi/guard.ts` 轉接同一份 `guard.py`。
