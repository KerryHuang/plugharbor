# 無人值守：本專案設定

## 閘門
- 本機：`python3 scripts/ci/validate.py`（exit 0、最後一行「✓ N 個 plugin 驗證通過」），加上這次改到的 plugin 的腳本測試與 hook 測試。
- 完整套件交 CI：push 功能分支、開 PR，`gh pr checks <PR> --watch --fail-fast` 用背景跑等通知；exit 0 才算過，失敗用 `gh run view <id> --log-failed` 看原因。
- plugin 改動另跑本地 e2e：在 scratchpad 建 fixture repo，`claude -p --plugin-dir plugins/<name>` 無頭跑改到的 skill／hook（含已知邊界情境）並檢查產出（使用者 2026-12-08 裁決：自動駕駛時以本地 e2e＋CI 取代 push 前的線上 session 試用，線上試用改合併後補，有問題發 patch 版）。
- 背景指令不要在結尾加 `echo "exit=$?"`，會讓背景工作永遠回 0。

## 外洩掃描
`validate.py` 已含外洩樣式檢查（讀本機 denylist，見 AGENTS.md「外洩規則」），exit 0 即 0 筆。

## 授權 repo
- 本 repo：改、push、發版（版號同步照 AGENTS.md「版號同步」）。
- 跨機驗收（plugin 邊界重整設計 AC-04）：可經 `hc run --on <Windows 桌機>` 在 Mac 與 Windows 桌機跑 `setup/install.sh`、觸發 guard，會改兩台的 user 層 plugin 安裝（使用者 2026-12-08 授權）。公司電腦不碰，合併後由它的 autoUpdate 升級，回來報告提醒。
- 其他 repo 不動，發現的問題只寫進回來報告。

## 待辦檔
沒有；空檔從 `docs/roadmap.md` 近期段的前置與審查留下的缺陷挑。

## 單元流程
預設：設計夠細不另寫計畫、整段一次審查一次 CI。改 skill／agent／references／templates 的段，同一個 PR 內完成 CHANGELOG 與三處版號同步（`release-plugin` skill）。

## 合併
可以不經人核准自己合併（使用者 2026-12-08 裁決）：功能分支 push、開 PR、CI 全綠後 `gh pr merge <PR> --squash`，再 `git pull --ff-only` 回 main。不 force push、不用 merge commit。合併後遠端分支不自己刪，回來報告列出刪除指令。

## 部署
沒有部署；各機器靠 install.sh 或 marketplace autoUpdate 取新版。

## 不並行的工作
- 共用檔：`.claude-plugin/marketplace.json`、根 `README.md`（版號欄與 skills 表）、`scripts/ci/validate.py`、`setup/install.sh`、`docs/feature.md`、`docs/roadmap.md`。兩條線碰到同一個就照順序。
- 改 plugin 名稱或搬 skill（邊界重整）時不開平行線。

## 電源與睡眠
開跑時 `caffeinate`；測試大量逾時先查 `pmset -g log | grep -E "Entering Sleep|DarkWake to FullWake"`。
