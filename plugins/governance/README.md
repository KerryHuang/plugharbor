# governance

agent 設定治理：設定健檢、context 瘦身、長對話衛生、記憶整理、回饋佇列、流程回顧與 5 個設定 reviewer。安裝後自動註冊 hook，不需改 `settings.json`。

## 安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install governance@plugharbor
```

需要 `python3`（或 `python`）與 bash；找不到 python 時 hook 一律靜默 exit 0，不影響主流程。

## Skills

| skill | 作用 |
|-------|------|
| `config-doctor` | 設定健檢：CLAUDE.md、rules、skills、agents、hooks 的品質與寫死內容掃描，並行派 reviewer agents |
| `context-diet` | 量測並壓縮每個 session 無條件進 context 的設定，逐項列證據由使用者定奪 |
| `tidy-memory` | 整理 auto-memory 目錄：結構問題、索引體積、過時與重複記憶 |
| `feedback-review` | 處理 hook 收集的「使用者糾正 agent」佇列：分群、逐群提增量改動、人審後套用並記帳 |
| `retrospective` | 檢討 agent 工作流程或 plugin：先驗上一輪指標、歸併根因、記指標帳本 |
| `context-hygiene` | 長對話何時 compact／rewind／clear／派 subagent；含搬對話到別的專案、設定分層 |

與 `feedback-review` 並列的 `retrospective` 共用 `references/improvement-loop.md`「先驗上一輪、人審、記帳」原則。
帳本 `metrics.yml` 與報告放專案內的版控目錄，路徑設在專案的 `.plugharbor/toolkit.yml`（檔名沿用，不改）：

```yaml
retrospective:
  path: docs/retrospective
  units_glob: "docs/*/*"   # 選填：工作單位目錄樣式
```

附 `chain_cost.py`：統計某個工作單位花了幾個 session、幾輪、多少 token。只支援 Claude Code，只讀本機 `~/.claude/projects`。

## Agents

`claudemd-reviewer`、`hook-reviewer`、`rule-reviewer`、`skill-reviewer`、`subagent-reviewer`：改完 CLAUDE.md、rule、skill、subagent、hook 後的唯讀品質審查；叫用名為 `governance:<名稱>`，由 `config-doctor` 並行派發。

## Hooks

| 事件 | Hook | 作用 |
|------|------|------|
| UserPromptSubmit | `feedback-capture.py` | 收集使用者糾正，寫入 `~/.claude/feedback-loop/queue.jsonl` |
| SessionStart、UserPromptSubmit | `disabled-skills.py` | 被明確停用的本 marketplace plugin／skill（如 /doctor 關掉的）：開場一行列名稱；使用者訊息命中其觸發詞（`triggers` 欄位或 description 的「」片語）時提示，用得到就直接啟用並照做、回報時告知；跑忽略指令只在該專案忽略。marketplace 名稱不寫死，依 `known_marketplaces.json`、安裝快取路徑判斷，都不成立才用 `plugharbor` |
| SessionStart | `memory-context.py` | Codex／agy 開場唯讀注入 Claude Code 的 auto-memory 索引（`~/.claude/projects/<專案>/memory/MEMORY.md` 前 200 行）；Claude 下不輸出。pi 由 `pi/memory.ts` 以同規則寫進 system prompt 區段 |
| SessionStart `startup` | `feedback-reminder.py` | 佇列積壓或久未回顧時提醒 |
| SessionStart `startup` | `retro-due-reminder.py` | retrospective 待驗指標到期時提議回顧（驗過且無新證據不重提） |

狀態寫在 `~/.claude/`（`feedback-loop/`、`disabled-skills/`），不寫進 plugin 目錄。

## 測試

```bash
"$(command -v python || command -v python3)" -m pytest plugins/governance/hooks/tests -v
bash plugins/governance/hooks/tests/feedback-hooks.sh
for t in plugins/governance/skills/*/scripts/test_*.py; do "$(command -v python || command -v python3)" "$t" || exit 1; done
```
