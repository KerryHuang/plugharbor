# plugharbor 提交補充清單

`workspace:commit` 會讀這份清單，附加在它的通用檢查之後；與 skill 衝突時照本清單。

## 分支與批准（覆寫 skill）

- 本 repo 直接在 `main` 上 commit 並 `git push origin HEAD:main`，不開工作分支、不開 PR；只能 fast-forward，被拒先 `pull --rebase`，不 force push。
- 計畫或派工 prompt 已經過使用者核准時，commit 前不再逐則請使用者核准訊息；沒有核准過的計畫，照 skill 先出示訊息。

## 訊息語言

照 `git log` 近期慣例：類型與範圍用英文小寫，冒號後與內文用繁體中文；版號變動寫在標題括號，例如 `feat(agent-ops): …（agent-ops 0.53.0）`。

## 文件更新（附加列）

| 這次的改動 | 要看的文件 |
|---|---|
| `skills/`、`agents/`、`references/`、`templates/` | 該 plugin 的 `CHANGELOG.md`（寫起因）、三處版號、根 `README.md` |
| 新增、改名、刪除 skill 或 agent | 根 `README.md` 的「skills 與 agents」表、該 plugin 的 README |
| 功能規劃與進度 | GitHub issue 與看板（`ticket.planning`），不寫清單檔 |

## 測試

- `python3 scripts/ci/validate.py`（pre-commit 也會跑），看 exit code。
- 改到腳本就跑該 plugin 的 `test_*.py` 與 `plugins/*/hooks/tests`；push 後 `gh run watch --exit-status` 確認 CI。
