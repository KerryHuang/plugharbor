# agent-ops 在 Orca 與 Herdr.app 的測試矩陣

測試日期 2026-12-15～12-17，Windows 11、Orca 1.4.310、Claude Code 2.1.347。實機欄證據版本多為 agent-ops `0.58.1`～`0.61.4`（目前最新版 `0.66.2`；各列標明最後實測版本或日期，未重測路徑不代表現版已完整覆蓋，後續僅針對受改動影響的路徑補測）。

標記：✅ 實機通過、🧪 只有單元／腳本測試、⏳ 未測、➖ 不適用。

| 元件 | Orca | 證據（Orca） | Herdr.app | 證據（Herdr.app） |
|---|---|---|---|---|
| SessionStart hooks：記 session id | ✅ | `~/.local/state/plugharbor/orca-sessions/<handle>` 每個測試分頁各一筆 | ✅ | `hc-sessions/<id>` 有本次 session（0.59.1） |
| SessionStart hooks：tower、team 開場 | ✅ | 自動駕駛 session 開場有塔台航班；喚醒的分頁認領工作卡成功 | ✅ | 自動駕駛 session 開場有塔台航班 |
| agent-dispatch 短問答 | ✅ | `ask.mjs` 跨家族審查回傳結果（0.58.1） | ✅ | `ask.mjs --to claude --model haiku`，exit 0，輸出 `ok`（2026-12-17） |
| agent-dispatch 背景 worker（`bg.mjs`） | ✅ | claude haiku，`state=done`、`code=0`，worktree 有 commit（0.59.2） | ✅ | `state=done`、`code=0`，worktree 有 commit，結果檔在（2026-12-17） |
| agent-dispatch 長任務（啟動／送出／讀取／關閉） | ✅ | `orchestration worker-start` → `worker_done`，結果檔存在（claude haiku 不帶 `--effort`，2026-12-15） | ✅ | `mux.py spawn`→`send`→`read`→`close`（claude sonnet，從 Orca 終端以 `MUX_BACKEND=hc` 驅動，2026-12-15） |
| agent-dispatch 長任務（阻塞等待） | ➖ | 不適用（改用 `worker_done` 叫醒，不用輪詢或阻塞等待） | ⏳ | 未測（上述 Herdr.app 實測未跑 `send --wait`） |
| handoff self-rotate | ✅ | 沒有 state 檔的 session：`/reload-plugins` → `/clear`，exit 0（0.58.1）；自動駕駛段尾換新後接續（0.59.1） | ✅ | 段尾 `/clear`、`/reload-plugins`、接回訊息，log 結尾 `完成`（0.59.1） |
| unattended 全程 | ✅ | 兩段 roadmap：s1 → 換新 → 只做 s2 → 累積報告後停；`check.sh` exit 0、單元 worktree 已清（0.59.1） | ✅ | 兩段 roadmap 同 Orca 欄；auto mode 下沒卡權限（0.59.1→0.59.3） |
| unattended 看門狗喚醒 | 🧪 | `hooks/tests/autopilot.sh` Orca 案；實機那輪沒閒置，沒觸發 | ✅ | 實機閒置 3 分鐘後喚醒一次；當時帳本已收尾，0.59.4 改為收尾後不喚醒 |
| area queue 與 test lock | 🧪 | 與終端後端無關，走既有單元測試 | 🧪 | 同左 |
| team claim／release | ✅ | 喚醒的 pr-bot 卡認領、完成、release | ✅ | `card new` 認領 → `release` 為 vacant |
| team deliver／wake（空缺卡） | ✅ | 實際跨專案事項：開分頁、認領、改碼推送、再交辦下一張卡（0.59.0） | ✅ | 在 Herdr 內 `deliver` 回 `action: wake`、pane `t9f`、帳本 `mux: hc`；worker commit `hc.txt`、卡 done、pane 關閉（2026-12-17）。第一次被 pane 上限（3）擋下排隊，關掉已收尾的 pane 後通過 |
| team wake 停在啟動對話框 | 🧪 | 回 `prompt_sent: false` 與 `hint`（0.59.2）；起因是實機遇到 | ➖ | hc 後端的 `send` 自己先查狀態，停在對話框回 `blocked`（實機：信任對話框） |
| 通知持有者：對話框開著不送字 | 🧪 | `test_team.py`、`self-rotate.sh`、`autopilot.sh`；`terminal wait` 回 `timeout` 是實機量到的（0.59.1） | ➖ | 後端自己拒絕（實機：`mux.py send` 回 `blocked`） |
| 從非 Orca 終端喚醒（PR 盯場服務） | ✅ | 服務跑在沒有 Orca／Herdr 身分的終端，CI 失敗後開 Orca 分頁，session 認領、讀到通知、結案（0.61.4，2026-12-17；PR 為假 Gitea 模擬） | ✅ | 服務跑在 `hc` 終端，CI 失敗後開 pane，session 認領、讀到通知、結案（0.61.2，2026-12-17；PR 為假 Gitea 模擬） |
| tower | ✅ | 自動駕駛兩班航班起飛、`land-check` 0、release | ✅ | 兩班航班起飛與 release |
| agent-mesh-check | ✅ | exit 0，claude／codex／agy／pi 全過（claude-api 沒設 key 略過；0.58.1） | ✅ | `mesh.mjs --from claude` exit 0，claude／codex／agy／pi 安裝、自己回話、與 claude 互叫全過（2026-12-17） |

## 這輪找到並修掉的問題

| 版本 | 問題 |
|---|---|
| 0.58.1 | 舊 session 沒有 state 檔時 self-rotate 直接失敗 |
| 0.59.0 | Orca 裡 `team deliver`／`wake` 回 `no_mux`，只寫收件匣 |
| 0.59.1 | 對話框開著時 `terminal wait` 回 `timeout`，送出的 Enter 會替使用者選預設項 |
| 0.59.2 | 喚醒的分頁停在啟動對話框仍回報已接手 |
| 0.59.3 | Orca 開 claude haiku 帶 `--effort` 被拒 |
| 0.59.4 | 自動駕駛模式結束後看門狗仍喚醒一次 |
| 0.61.4 | 不在 Orca／Herdr 終端裡呼叫 `team deliver` 直接 exit 2，事項沒寫進收件匣，盯場服務只能發 toast |

## 其他

- pi-claude-bridge 0.13.3 裝好後與 pi-code 1.10.2 並存，`claude-bridge/*` 模型可用，mesh 的 pi 項目全過（2026-12-17）。
- Herdr 的 `deliver` 回傳沒有 `close` 欄（只有 Orca 附），收尾照 `mux.py close <pane>`。
- 「PR 盯場服務」兩格的做法：`pr-watch.cs`、`team.py`、喚醒的 session 都是實物，Gitea 換成本機假 API（建測試 repo 要 token，無人值守不碰秘密）。真 Gitea 的通知喚醒只在 2026-12-11 以 Herdr 冒煙測過。

## 已知限制

- Orca 喚醒的分頁是 bypass permissions；`orca agent launch` 不能帶權限參數或環境變數。
- session-style 的提問阻擋 hook 不套用在喚醒的分頁。
- 自動駕駛的閒置檢查看不到 Orca orchestration worker。
- Orca 重啟後分頁與自動登錄的 repo 會消失；repo 下次喚醒時自動補登。
