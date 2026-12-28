# Changelog

格式：每次改動 `skills/`、`agents/`、`references/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [1.1.2] - 2026-12-28

起因：browser 0.10.0 把需要既有登入的後台改為 ego-lite 優先。
- docs：`runtime-debug` 的登入前置條件同步改為 ego-lite，沒裝時用 Claude in Chrome。

## [1.1.1] - 2026-12-09

起因：使用者 2026-12-09 要求把 Playwright 納入瀏覽器工具分工（設計見 `docs/superpowers/specs/2026-12-09-browser-tool-selection-design.md`）。
- docs：`runtime-debug` 需登入頁面的前置條件改為在 chrome-devtools 的 isolated 瀏覽器內自己登入；要沿用使用者既有登入的外部後台才用 Claude in Chrome。

## [1.1.0] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- refactor：各 skill 的技術棧偵測表與「沒有對應附錄」的退路抽成 `references/stack-detect.md`＋`references/appendix-rules.md`，SKILL.md 只留一行指向。
- feat：專案的 `AGENTS.md` 或 `.claude/rules/` 指定的附錄路徑優先於內建偵測。
- refactor：`vue.md` 改名 `vue-quasar-pinia.md` 並寫明適用條件。
- refactor：四層分層與指標移到 `references/four-layer.md`（專案沒有自訂時載入）；agent 引用改指 `backend`。

## [1.0.2] - 2026-11-04

- fix: 派工引用改為 `lifecycle:` 命名空間（sa-flow／delivery-flow／dev-flow 已合併為 lifecycle）。

## [1.0.1] - 2026-11-03

- fix: 派 `dev-flow:reviewer`／`dev-flow:tester`（或 general-purpose 退路）時，把 §0 載入的附錄絕對路徑寫進派工 prompt。

## [1.0.0] - 2026-11-03

- feat: 新 plugin，自 frontend-vue 0.x 改寫為「職責＋技術棧附錄」：`frontend-architecture`、`component-logic`（原 `vue-composables`）、`i18n`（原 `i18n-implementation`）、`runtime-debug`（原 `chrome-devtools-debug`）。各 skill 開頭偵測 `package.json` 載入附錄。
- feat: 新增附錄 `references/stacks/vue.md`，收 Vue 3＋TypeScript＋Quasar＋Pinia＋TanStack Query 的範例與 `## 常見坑`；`react`、`svelte`、`@angular/core` 暫無附錄，走退路。
- refactor: `release-workflow` 併入 `dev-flow:release`；`review-remote` 併入 `workspace 的 review`。
- BREAKING: 移除 `openspec-propose`、`openspec-apply-change`、`openspec-archive-change`、`openspec-explore`，不搬。
- BREAKING: `code-reviewer`、`test-engineer` 不搬，改由 `dev-flow:reviewer`／`dev-flow:tester`（可選）承接；沒裝就用 general-purpose subagent 附角色說明。
