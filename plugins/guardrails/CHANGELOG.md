# Changelog

格式：每次改動 `hooks/`、`guards/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin。自 toolkit 搬入 `hooks/loop-guard.py`、`hooks/notification.sh`、`guards/git-add-all.md`、`guards/git-destructive.md`，並複製 `hooks/guard.py`、`hooks/run-py.sh`、pi 的 `guard.ts`／`guard-core.mjs`（toolkit 保留原檔，副本由共用副本檢查守同步）。
- feat：`hooks/hooks.json` 5 條（PreToolUse guard、PostToolUseFailure 與 UserPromptSubmit 的 loop-guard、Notification 與 Stop 的 notification），皆有 `commandWindows`。
- fix：loop-guard 提示不再指向 toolkit 的 feedback-review；改為裝了 governance 時用 `governance:feedback-review` 的 friction 子命令，沒裝就在回報寫一行。
- test：新增對照測試，確認 guardrails 沒有 `guards/.plugin-only`、user 層 guard 會被評估。
