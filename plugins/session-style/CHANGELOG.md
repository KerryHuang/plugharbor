# Changelog

格式：每次改動 `hooks/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin。自 toolkit 搬入 `reply-language-guard`、`ask-question-guard`、`context-size-reminder`、`text-question-guard`、`auto-session-title`、`compact-context` 與對應測試，複製 `hooks/run-py.sh`、`hooks/tests/test_hooks_windows.py`（副本由共用副本檢查守同步）。
- feat：`hooks/hooks.json` 7 條，皆有 `commandWindows`。
- fix：`compact-context` 新增 `find_handoff`，依 repo／`--plugin-dir` 並排版面與 plugin 快取版面（取最高版本）找 toolkit 的 handoff SKILL.md；找不到就不提 handoff、不建議 `/handoff`，session-style 單獨安裝也不會指向不存在的檔。版本落後提醒改查自己（鍵名取自 `plugin.json` 的 `name`），輸出前綴改 `[session-style]`。
- fix：`context-size-reminder` 同樣用 `find_handoff` 判斷：找不到 toolkit 的 handoff skill 時，提醒改成「先把進度與待辦寫進檔案再 /clear」，不再指向不存在的 `/handoff`。新增兩個測試案例（有／沒有 handoff）。
