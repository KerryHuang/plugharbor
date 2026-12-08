# Changelog

格式：每次改動 `skills/`、`agents/`、`references/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [2.1.0] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- refactor：受眾偵測抽成 `references/stack-detect.md`，SKILL.md 只留一行指向。
- feat：專案的 `AGENTS.md` 或 `.claude/rules/` 指定的附錄路徑優先於內建偵測。

## [2.0.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- BREAKING：移除 `ui-ux-pro-max` skill（與 `designing-ui` 重疊）。叫用 `ui-ux:ui-ux-pro-max` 的地方改用 `ui-ux:designing-ui`。
- feat(designing-ui)：把 ui-ux-pro-max 有、designing-ui 沒有的內容以自己的話併入，新增「規則優先序」「細節規則」「圖示、游標與版面常見破綻」「交付前補充檢查」四節；開頭與「參考」節改指向這些新節；`triggers` 補「配色建議」「字體搭配」。description 不變。

## [1.0.3] - 2026-12-04

起因：SKILL.md 引用的 `scripts/search.py` 與 `data/` 從未進 repo，使用者裁決刪除（2026-12-04）。
- docs(ui-ux-pro-max)：刪除「CLI 工作流程（選配）」一節、只指向它的「如何使用」一節與它的參考檔 `cli-workflow.md`；README 的對應備註一併刪除。
- docs(ui-ux-pro-max)：description、本文與 README 拿掉「可搜尋的資料庫」與資料集數量宣稱，也拿掉本文沒有對應內容的 shadcn/ui MCP 整合宣稱；規則類別表刪掉只對應已刪 CLI `--domain` 的 Domain 欄（第 2 批總審）。

## [1.0.2] - 2026-11-10

- docs: 2 個 skill 的 frontmatter 加 `triggers` 欄位（單行 JSON 陣列，不進 skill 清單、description 不變）。這個 plugin 被明確停用時，toolkit 的 `disabled-skills.py` 會拿它比對使用者訊息，提示這個 skill 存在。起因同 toolkit 0.18.0：別的專案跑 /doctor 關掉少用的 plugin 後，之後要用時找不到。

## [1.0.1] - 2026-11-03

- fix: `designing-ui`／`auditing-ui` 讀專案設定時也找舊路徑 `.claude/skills/designing-kid-ui/this-app.md`。遷移：專案裡若有專案層的 `.claude/skills/designing-kid-ui/SKILL.md`，刪掉它（或整個目錄改名為 `designing-ui/` 並刪掉其中的 `SKILL.md`），免得與 plugin 的 `designing-ui` 重複觸發。

## [1.0.0] - 2026-11-03

- feat!: 吸收 kid-ui plugin。`designing-kid-ui` → `designing-ui`、`auditing-kid-ui` → `auditing-ui`（skill 改名，舊名不再存在）。
- feat: 兒童專屬規範（文字／念題、防誤觸、彈窗、版面尺寸表、要一致的元件、審查加項、常見坑）移至 plugin 根 `references/audience-kids.md`；skill 開頭改為「偵測受眾」，只有使用者明確說兒童或專案標明兒童受眾才載入，一般專案不套兒童規範。
- feat: `designing-ui`、`auditing-ui` 寫受眾無關的通用規範與清單（`auditing-ui/references/checklist.md`）。
- feat: 加 `package.json`（`pi.skills`）。
- `ui-ux-pro-max` 內容不變。

## [0.1.1] - 2026-10-01

- refactor: `ui-ux-pro-max` 的 CLI 工作流程（前置需求、使用流程、搜尋參考、範例、輸出格式、訣竅）移至 `ui-ux-pro-max` 的參考檔 `cli-workflow.md`（1.0.3 已刪除），SKILL.md 降至 300 行以內（內容不變）。

## [0.1.0] - 2026-10-01

- 首次建立 CHANGELOG；此前的變更未逐版記錄。
