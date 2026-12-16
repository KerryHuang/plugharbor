# Changelog

格式：每次改動 `hooks/`、`guards/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.1.3] - 2026-12-16

- fix：起因是一份非 UTF-8 或正規表示式重複次數溢位的 guard 會中斷整批載入。只略過壞檔並記錄警告，回歸測試確認其餘 deny、ask 與放行結果。

## [0.1.2] - 2026-12-15

起因：Orca 內建「完成」「需要輸入」通知，guardrails 的 toast 與音效和它重複（使用者裁決 Orca 內關掉）。
- fix：有 `ORCA_TERMINAL_HANDLE` 時不發通知，比照 Herdr。

## [0.1.1] - 2026-12-08

起因：2026-12-08 合併 #85 後在 Windows 實測 pi 未擋下 `git add -A`（#86）。Windows 桌機實測 `python3` 解析到 Microsoft Store 別名，node spawn 時 exit 9009、stdout 空，舊程式把它當 guard 失敗直接 fail-open，沒有改試 `python`。
- fix(pi)：`pi/guard-core.mjs` 遇到 python 非零結束（guard.py 正常一律 exit 0）改試下一個候選，全部不能用才 fail-open；逾時仍直接放行不重試。與 toolkit 的副本一起改。新增測試：第一個候選不能用時要改用下一個並照常 deny。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin。自 toolkit 搬入 `hooks/loop-guard.py`、`hooks/notification.sh`、`guards/git-add-all.md`、`guards/git-destructive.md`，並複製 `hooks/guard.py`、`hooks/run-py.sh`、pi 的 `guard.ts`／`guard-core.mjs`（toolkit 保留原檔，副本由共用副本檢查守同步）。
- feat：`hooks/hooks.json` 5 條（PreToolUse guard、PostToolUseFailure 與 UserPromptSubmit 的 loop-guard、Notification 與 Stop 的 notification），皆有 `commandWindows`。
- fix：loop-guard 提示不再指向 toolkit 的 feedback-review；改為裝了 governance 時用 `governance:feedback-review` 的 friction 子命令，沒裝就在回報寫一行。
- test：新增對照測試，確認 guardrails 沒有 `guards/.plugin-only`、user 層 guard 會被評估。
- fix(guard)：`.plugin-only` 與 plugin 層 guards 目錄只依 guard.py 自己的位置判斷，不再讀 `CLAUDE_PLUGIN_ROOT`（環境變數可能從父程序繼承別的 plugin 的值，讀到 toolkit 的標記會讓 git 紅線靜默失效；審查實跑重現）。新增測試帶 toolkit 路徑的環境變數跑 `git add -A` 必須 deny。
