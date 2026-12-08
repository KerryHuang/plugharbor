# Changelog

格式：每次改動 `skills/`、`agents/`、`references/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin。自 browser-docs 搬入 `skills/pdf-converter/` 與 `agents/doc-fidelity-reviewer.md`，內容不變；叫用名改為 `doc-convert:pdf-converter`。
- chore：新增 `package.json`（`pi.skills`）；`references/harness-terms.md` 加入同步副本組。
