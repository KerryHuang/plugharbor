# 技術棧偵測（frontend）

先讀同目錄 `appendix-rules.md`（專案指定的附錄優先、回報格式、沒有附錄的退路）。新附錄位置：`references/stacks/<stack>.md`。

先看專案的 `package.json` dependencies（`vue`、`react`、`svelte`、`@angular/core` 等）與目錄結構。

| 偵測到 | 附錄 |
|---|---|
| dependencies 有 `vue` | `references/stacks/vue-quasar-pinia.md`（相對於本 plugin 根目錄） |
| `react`、`svelte`、`@angular/core` | 目前沒有附錄，走退路 |

附錄開頭寫了適用條件；專案沒用到的框架，那幾段不套用，照既有程式。
