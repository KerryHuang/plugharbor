# Changelog

格式：每次改動 `skills/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin。自 research 搬入 `skills/graphify/`，內容不變；叫用名改為 `graphify:graphify`。
- chore：補齊授權檔——`LICENSE`（Apache License 2.0 全文）、`LICENSE-MIT`、`NOTICE`，皆取自上游 v8 分支；`plugin.json` 的 `license` 為 `Apache-2.0`。新增 `package.json`（`pi.skills`）。
