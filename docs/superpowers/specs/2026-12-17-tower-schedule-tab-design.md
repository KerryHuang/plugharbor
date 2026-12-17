# 排程分頁：塔台看板看本機背景排程

日期：2026-12-17。狀態：使用者已核准（2026-12-17，短設計）。

## 目的

本機 agent 開發環境有工作在背景定期跑（launchd 的 D1 對帳、formwright 票務報告；Orca 的 automations），目前要逐個 `launchctl print`、開 Orca 才知道有沒有跑、跑成功沒。
起因：使用者 2026-12-17 提出，要在塔台看板看到「本機 ADE 在背景定期跑的」排程。

## 使用者裁決（2026-12-17）

- 只看不寫（沿用塔台看板第一版原則）。
- 來源：Orca 排程、本機 launchd 的 agent 排程；Herdr 的排程也要——實查 Herdr（`herdr-app commands`、`hc --help`、mods）沒有排程器，Herdr 環境的定期工作都由 launchd 跑，故由 launchd 來源涵蓋。
- 放在新的「排程」分頁。

## 不做

- 建立、修改、立即執行、取消排程。
- 遠端機器（Windows 工作排程器）、Claude 雲端 `/schedule`、session 內 `/loop`／cron（不落檔，看板讀不到）。
- launchd 中非 agent 的項目（Google、Edge 更新程式等）。

## 反目標

- Orca 沒開或 CLI 逾時拖慢、弄空塔台與工作卡分頁。
- 看板呼叫任何會改變排程狀態的指令（只准 `launchctl print`、`orca automations list|runs --json`）。
- 公開 repo 出現個人路徑、label 以外的本機資訊（測試 fixture 用假資料）。

## 做法比較

| 做法 | 取捨 | 結果 |
|---|---|---|
| 新增「排程」分頁 | 沿用工作卡分頁寫法；一列一排程，失敗數標在分頁鈕 | **使用者 2026-12-17 選定** |
| 掛在專案卡底下 | 與終端同處；沒有 repo 的排程無處放、卡變擠 | 不採 |
| 總覽加「排程失敗」格 | 最小；平常看不到下次何時跑 | 不採 |

## 設計

- **落點**：`plugins/agent-ops/skills/tower/scripts/board_schedules.py`（讀取＋判定），`board.py` 的 `/api/state` 加 `schedules` 鍵，`board.html` 加分頁 `#schedules`。tower SKILL.md 看板小節補一句。（我的決定）
- **launchd 來源**（僅 macOS）：`~/Library/LaunchAgents/com.plugharbor.*.plist` 用 `plistlib` 解析 `StartCalendarInterval`（dict 或 list）／`StartInterval`，算規則白話與下次執行時間；`launchctl print gui/<uid>/<label>` 取 `last exit code`、`runs`、`state`（未載入＝「未載入」）；上次執行時間取 `StandardOutPath`／`StandardErrorPath` 較新的 mtime，都沒有就留空。每次 `/api/state` 即時讀。
- **Orca 來源**：`orca automations list --json` 與 `orca automations runs --limit 50 --json`，背景執行緒每 30 秒抓一次，畫面標資料時間；`runtime_unavailable`、指令不存在或逾時 → 該來源顯示「Orca 未連線／未安裝」，不進 `errors[]` 洗版（未裝 Orca 是常態）。
- **欄位**：來源、名稱、規則（白話，如「平日 08:30」「每天 21:00」「每 1 小時」）、下次執行、上次執行（相對時間）、結果、所屬 repo（launchd 取 `WorkingDirectory` 或 log 路徑所屬 git repo；Orca 取 automation 的 repo）。
- **狀態**：失敗＝上次結束碼非 0 或 Orca 最近一次 run 失敗；逾期＝依規則應在上次執行時間之後已跑過一次、且超過寬限 15 分鐘仍無新紀錄（Mac 睡眠錯過）；執行中；正常；未載入。排序：失敗、逾期在前，其餘依下次執行時間。分頁鈕數字＝失敗＋逾期，0 不顯示。
- **點一列**：複製 log 路徑（launchd）或 `orca automations show <id>`（Orca），仍唯讀。（我的決定）

## 驗收

- `test_board.py` 加 fixture：calendar dict／list、interval、未載入、結束碼非 0、逾期與未逾期邊界、Orca 未連線、Orca run 失敗、非 macOS。
- 手動：本機看板排程分頁列出 `d1-reconcile` 與 `formwright-ticket-report`，下次執行時間與 `launchctl print` 一致；Orca 關閉時顯示「未連線」、其他分頁正常；開 Orca 後 30 秒內出現其排程。
- `python3 scripts/ci/validate.py` 通過；agent-ops bump minor，CHANGELOG 寫起因。

## 留給實作者

- ⚠️ 未驗證：`orca automations list|runs --json` 成功時的欄位名（本機 Orca runtime 當時沒開，只看過錯誤格式）；實作前開 Orca 實查，對不上就以實查為準。
- 規則白話化的細節、`launchctl print` 解析的容錯。
