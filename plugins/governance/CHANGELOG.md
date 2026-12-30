# Changelog

格式：每次改動 `hooks/`、`skills/`、`agents/`、`references/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.4.3] - 2026-12-30

- fix：`feedback-capture` 先去掉「First user message of a new coding session:」開場白再判斷。起因：經 SDK 派工的唯讀任務多了這句開頭，躲過排除清單，回饋佇列 9 筆裡有 8 筆是這種誤記。

## [0.4.2] - 2026-12-22

- fix：`feedback-capture` 不收開頭是 `[Orca: ` 的轉送訊息。起因：其他 agent 轉來的訊息兩次被當成使用者的糾正收進回饋佇列。

## [0.4.1] - 2026-12-21

- 起因為健檢發現糾正語句中的假密碼同時進入回饋摘要與命中欄。敏感摘要整段遮罩，含自由文字的規則只留名稱。

## [0.4.0] - 2026-12-18

- feat：`context-hygiene` 的搬 session 流程改成有裝 agent-ops 就先走自動化（`handoff/scripts/move-session.sh`），沒裝或不在 herdr／Orca 內才退回手動三步。起因：2026-12-18 使用者要搬一個 session 到另一專案，手動複製檔案與 `cd`＋`--resume` 太繁。

## [0.3.0] - 2026-12-17

- feat：起因是使用者每次都要回答「要不要重開停用的 skill」，答案幾乎都是要。停用提示改成用得到就直接跑重開指令並照 SKILL.md 做，回報時告知，不再先問；subagent 交回與無人值守仍不啟用。

## [0.2.3] - 2026-12-16

- fix：起因是健檢誤報回收區、自訂 triggers 和 HOME 路徑。驗證 triggers 格式，統一命名、行數與 SessionEnd 審查標準，修正虛擬環境路徑造成的測試誤判。

## [0.2.2] - 2026-12-16

- fix：起因是 hook-reviewer 和共用規則把 exit 0 的 JSON deny 誤判為放行。依事件檢查決策，辨識 user、project、local 與 plugin 註冊。

## [0.2.1] - 2026-12-16

起因：`team wake` 自動開出的接手 prompt 3 次被收進回饋佇列；證據見 `docs/retrospective/20261216-wake-prompt-noise/report.md`。
- fix(feedback-capture)：排除以「你是工作卡 」開頭的 prompt；測試取 agent-ops 的 `WAKE_PROMPT` 首行比對。

## [0.2.0] - 2026-12-09

起因：plugin 邊界重整階段三（spec 2026-12-08-plugin-boundary-design）；邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：自 workspace 搬入 `context-hygiene` 並縮到約 60 行：刪掉官方指令教學；`/clear` 後的 brief 改用 `agent-ops:handoff` 的五節範本（沒裝時照同樣五節）；「不擅自 /clear」補上交接與自動駕駛的例外。原本把 `workspace:context-hygiene` 設進 `skillOverrides` 的要改鍵名。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin「agent 設定治理」。自 toolkit 搬入 5 個 skill（`config-doctor`、`context-diet`、`tidy-memory`、`feedback-review`、`retrospective`）、`references/improvement-loop.md`、5 支 reviewer agents（`claudemd-reviewer`、`hook-reviewer`、`rule-reviewer`、`skill-reviewer`、`subagent-reviewer`）、`pi/memory.ts`，以及 hook `feedback-capture`、`disabled-skills`、`memory-context`、`feedback-reminder`、`retro-due-reminder` 與其測試。
- feat：`hooks/hooks.json` 6 條（UserPromptSubmit 的 feedback-capture 與 disabled-skills；SessionStart 的 disabled-skills 與 memory-context；SessionStart `startup` 的 feedback-reminder 與 retro-due-reminder），皆有 `commandWindows`。
- feat(disabled-skills)：新增 `own_marketplace(plugin_root, home)`，依 `known_marketplaces.json` 的 `installLocation`、安裝快取路徑 `plugins/cache/<marketplace>/…`、預設 `plugharbor` 的順序決定本 plugin 所屬 marketplace，取代寫死的 `plugharbor`（`enabledPlugins`／啟用指令／`skillOverrides` 判斷都用它），公司 marketplace 收進 governance 後也能運作。
- refactor：叫用名前綴由 `toolkit:` 改為 `governance:`（`config-doctor` 派 reviewer、`retro-due-reminder` 提示、`harvest-lock.json` 的 tidy-memory 對照）。`.plugharbor/toolkit.yml` 檔名不改（使用者專案已有此檔）。
- fix：輸出前綴 `[toolkit]` 改 `[governance]`（disabled-skills、memory-context、retro-due-reminder、pi/memory.ts）；disabled-skills 提示文字的「plugharbor」改用 `own_marketplace()` 的值，公司 marketplace 下顯示自己的名稱。起因：Task 2～5 審查指出搬出 toolkit 後前綴與名稱仍指向舊 plugin。
