# harbor-bot 建置與驗收

harbor-bot 是 Orca 上維護 plugharbor 的 bot：每週掃描外部 plugin 與上游更新，每月做完整健檢；白名單內的小修直接推 main，其他改動開 PR。流程寫在 [runbook.md](runbook.md)，設計見 `docs/superpowers/specs/2026-12-15-harbor-bot-design.md`。

## 元件

- `scripts/bot/precheck.py`：排程前置檢查。有 findings 回 0（叫醒 agent），沒有回 3（Orca 記為 `skipped_precheck`），崩潰轉成 `precheck-error` 仍回 0。
- `scripts/bot/autofix.py`：白名單小修與直推關卡（`validate.py`、外洩黑名單必須存在且非空、只含白名單路徑）。
- `docs/bot/state/`：外部排行、CLI 版本、`lock-seen.json`（上游更新只報一次）、`pending.json`（未處理項目）。
- `docs/bot/reports/`：每次執行的報告。

## 換機器重建

以下以 `<repo>` 代表 plugharbor 主 checkout，`<bot>` 代表 bot 專屬 worktree，`<python>` 代表 Python 3.12 以上的絕對路徑。

1. 確認本機外洩黑名單存在（`~/.config/plugharbor/leak-denylist`）；沒有它 autofix 會拒絕直推。
2. 建 worktree：`git -C <repo> worktree add --detach ../plugharbor-bot origin/main`。main 已被主 checkout 佔用，所以用 detached HEAD，推送用 `HEAD:main`。
3. 在 Orca 介面新增 bot：名稱 `harbor-bot`、agent claude、工作資料夾選 `<bot>`。`orca bot create` 只能在 bot 聊天室內下，終端機下會被拒。
4. 第一次執行時 bot 會先問能否推公開 repo；回覆長期授權（照 runbook 直推小修、週報告與 state，其餘開 `harbor-bot` label 的 PR，最多 3 個），它會記進自己的記憶。
5. 建兩條排程（週一 09:00、每月 1 日 09:00），`--precheck-timeout 300`，前置檢查先同步再跑：

```
orca automations create --name "harbor-bot 週檢" --bot harbor-bot --trigger weekly --day 1 --time 09:00 \
  --precheck "cmd /c \"git -C <bot> fetch -q origin & git -C <bot> merge -q --ff-only origin/main & <python> <bot>/scripts/bot/precheck.py --mode weekly --repo <bot> --out <bot>/docs/bot/state/findings.json\"" \
  --precheck-timeout 300 --results-to chat \
  --prompt "這是 harbor-bot 的週檢（mode=weekly）。工作目錄一律用 <bot>（先 cd 過去）。讀 docs/bot/runbook.md，照它處理 docs/bot/state/findings.json；摘要照 runbook 第 7 節回報。"
```

月健檢同上，名稱改「harbor-bot 月健檢」、`--trigger "0 9 1 * *"`、`--mode monthly`。`cmd /c` 與 `&` 是 Windows 寫法：同步失敗仍會跑 precheck；macOS／Linux 改成 `sh -c "...; ..."`。

## 驗收紀錄（2026-12-15～17，Windows）

| 項目 | 結果 |
|---|---|
| 無事不叫醒 | ✅ 排程觸發、precheck 回 3，run 記為 `skipped_precheck` |
| 端到端（claude） | ✅ 週檢 run 1：4 筆上游重評、開 PR #141、週報告推 main |
| 不綁 Claude | ✅ 週檢 run 2 由 codex 執行，照路由交給 agy 做完、週報告推 main |
| 上游更新只報一次 | ✅ run 2 跳過上週已評的 commit |
| 崩潰不被吞 | 單元測試涵蓋（precheck 崩潰轉 `precheck-error` 仍回 0）；未在排程實觸發 |
| 小修自動推 | 單元測試涵蓋（27 項，含真 git 夾具）；依使用者決定，等第一次自然出現時觀察 |

手動 `orca automations run` 會略過 precheck，驗「無事不叫醒」要用排程觸發。
