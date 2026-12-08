# 流程回顧報告

上一版 2 條到期指標都生效；本次 1 個流程缺陷（轉交專案層）、P0 0 項、新增待驗指標 1 條。

**日期**：2026-12-08
**回顧範圍**：本 session（git pull 後同步本機設定），加上 11-17 以後本機全部 Claude Code transcript 與回饋佇列
**使用的 Skills**：toolkit:retrospective
**Plugin 版本**：toolkit 0.50.0

## 上一版驗證（Step 0）

| 上次的觀察指標 | 判定 | 本次證據 |
|---|---|---|
| M-20261117-01 改名導致回報送不到 | ✅ | 發版後帶 ref 的送不到有 2 起（11-18 `[006599]`、12-06 裸 ref `c66028`），都在下一次呼叫就用同 ref 的新名稱送達（2/2），transcript 也看得到 hook 提示。佇列沒有「位址錯了／改名」的糾正。樣本只有 2 起。 |
| M-20261117-02 拋棄式 CLI 繼承派工變數 | ✅ | 11-17 以後佇列與 archive 有 0 筆 dispatch-stop-guard 誤逼的紀錄 |

其餘 open 指標還沒到期（12-14 以後）。

## 根因歸併（Step 2）

| 根因 | 表徵 | 出現次數 |
|---|---|---|
| repo 的 `setup/home` 更新後（其他 session、其他機器、pull），沒有任何機制提醒本機跑 `install.sh`，所以 session 用的是舊版 user 層規則 | install.sh --check 報 rules／shared DIFF。12-08 的 `dispatch.md` 還指向已刪除的授權表 | 7 個 session（11-02～12-08，都不是 session 自己改出來的） |
| install.sh 只新增、覆蓋，不刪 repo 已刪除的 home 檔，會留下孤兒 | `~/.claude/shared/dispatch-registry.md` 殘留 | 1（偶發，觀察） |
| 宣稱「備份目錄裡有副本」，但其實沒查（install.sh 只備份被覆蓋的檔） | 本 session 刪檔的提問選項 | 1（既有「先查再寫」規則已涵蓋，屬執行疏漏，不改規則） |

## 改進摘要

| 類別 | P0 | P1 | P2 | P3 | 合計 |
|---|---|---|---|---|---|
| 流程（轉交專案層） | | 1 | 1 | | 2 |

## 詳細發現

### P1：pull 後沒人提醒同步本機設定（轉交）
- 問題：7 個 session 開工時，本機規則已經落後 repo。agent 照舊版規則做事，像本次的 dispatch.md 還引用已刪除的檔案。
- 證據：見 `evidence.md`「本機 user 層落後」。
- 歸屬：plugharbor repo 的 setup／git hooks（專案層），不是 toolkit plugin。可行方向之一：在 `scripts/hooks` 加 post-merge，跑 `install.sh --check`，有 DIFF 時印出提醒。由佇列接手的入口決定怎麼做。

### P2：install.sh 不清孤兒 home 檔（轉交，觀察）
- 只發生 1 次，列入觀察。Windows 機器同樣會殘留 `dispatch-registry.md`，目前沒有規則引用它，不影響運作。

## 轉交（非 plugin 歸屬）

| 根因 | 歸屬層 | 去向 | 狀態 |
|---|---|---|---|
| pull 後沒人提醒同步本機設定，另附孤兒檔問題 | 專案層（plugharbor setup） | feedback-review 佇列 | 佇列 20261208092549-e4fa5c，下次 feedback-review 處理 |

## 值得固化的好模式

- git pull 之後主動跑 `install.sh --check`，比對本機與 repo，抓到 6 項落後。
- 回顧時用 transcript 掃描腳本（`scan_send.py`、`drift.py`）重算判準，不靠回想。

## 本次的待驗指標

| 編號 | 指標 | 判準 | 到期條件 | 不如預期時 |
|---|---|---|---|---|
| M-20261208-01 | pull 後本機設定落後 | 12-09～2027-01-05，用 `drift.py` 重算：plugharbor session 開工時（非自改）install.sh --check 報 rules／shared DIFF 的 session 數 ≤ 1。到期時轉交項還沒修，就判 fail 並重新排程 | date: 2027-01-05 | 改成 toolkit SessionStart 在 plugharbor repo 內比對 setup/home 雜湊 |

## 版本建議

無 plugin 改動，不升版。無量化數據（沒有工作單位，chain_cost 不適用）。
