# 證據附檔（僅本機 Claude Code transcript）

## M-20261117-01：改名後重送

`scan_send.py` 掃 0.26.0 發版（2026-11-17 20:26 +08）後的 transcript，共 8 起 `No agent named`：

| 時間（UTC） | 專案 | 收件位址 | 後 2 次呼叫 | 同 ref 重送成功 |
|---|---|---|---|---|
| 11-18 03:17 | plugharbor | `herdr 移轉 Herdr.app（Windows） [006599]` | `Windows 跨 CLI 驗證… [006599]` ✓ | ✓ |
| 12-06 04:10 | plugharbor | `c66028`（裸 ref） | `自動駕駛 s2g5 批號與效期 [c66028]` ✓ | ✓ |
| 11-29 12:55 | formwright | `積木包邊界重劃` | `積木包重劃與未完成項目整合 [bee47f]` ✓ | 不在判準（原位址無 ref），但實際有救回 |
| 11-30 13:43 | formwright | `積木包重劃與未完成項目整合` | `積木包重劃 pb0–pb4 完工 [bee47f]` ✓ | 同上 |
| 11-25 07:19 | blog | `技術情報加 pi 動態` | `盤後晚間重抓與 ETF 淨值上線` ✓ | 同上 |
| 11-29 ×3 | formwright | `formwright-*` 衍生名 | 送往其他 `formwright-*` | 不在判準，沒有逐例判讀 |

兩起帶 ref 的事件，transcript 裡都看得到 `send-retry-hint.py` 注入的「收件方可能改名或重開了…」提示。
回饋佇列（queue＋archive）在發版後沒有「位址錯了／改名」的糾正；唯一一筆 74c3fb（11-17 16:19）在發版前。

## M-20261117-02：拋棄式 CLI 繼承派工變數

佇列與 archive 在 2026-11-17 之後，以 `dispatch-stop-guard|AGENT_DISPATCH|結果檔` 搜尋，沒有相關的 friction。
命中的 a341c0 講的是 reviewer 讀不到 worktree 外的結果檔，跟這條無關。

## 本機 user 層落後（`drift.py`）

plugharbor 的 session 裡，`install.sh --check` 報出 rules／shared／CLAUDE.md DIFF，而且同一個 session 沒有改過 `setup/home/`：

| 日期 | session | 前面有 git pull |
|---|---|---|
| 11-02 | bc41bac3 | - |
| 11-16 | 86da0e06 | - |
| 11-18 | 48c34b7b | - |
| 11-26 | 2f5301f4 | - |
| 12-04 | 8f94dcc9 | ✓ |
| 12-05 | a5235a3d | - |
| 12-08 | 0b0e2461（本次） | ✓ |

另有 3 個 session（11-09 ×2、11-25）的 DIFF 是 session 自己改了 setup/home 造成的，不算在內。
repo 刪掉 `setup/home` 檔案的情況，git 歷史只有 1 次（f35ae92 刪 dispatch-registry.md）。
