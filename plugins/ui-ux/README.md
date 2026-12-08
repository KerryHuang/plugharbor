# ui-ux

UI/UX plugin — 「設計新畫面」與「審查畫面」的通用規範。受眾專屬規範放受眾附錄，一般專案不套用。

## 定位

`[frontend / design]` 跨技術棧、跨受眾的介面設計知識，不綁特定框架或專案。

## 受眾附錄

位置：`references/audience-<名稱>.md`（plugin 根共用）。`designing-ui`、`auditing-ui` 開頭會「偵測受眾」，只在需要時載入。

| 附錄 | 載入條件 |
|---|---|
| `audience-kids.md` | 使用者明確說兒童，或專案 README／設定標明兒童受眾 |

沒有對應附錄時照通用規範加專案既有畫面的寫法；之後可加其他受眾附錄。專案的 `AGENTS.md` 或 `.claude/rules/` 指定了附錄路徑時，以專案指定的為準（規則見 `references/stack-detect.md`）。

## Skills（2）

| Skill | 用途 |
|-------|------|
| `designing-ui` | 設計或修改畫面的通用規範與自查流程（一步一件事、回饋、狀態、對比、響應式、失敗處理），含規則優先序、細節規則與交付前檢查 |
| `auditing-ui` | 依通用清單（加受眾附錄加項）唯讀審查既有畫面，回報嚴重度與依據 |

## License

MIT
