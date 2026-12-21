# Changelog

格式：每次改動 `hooks/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.4.0] - 2026-12-21

起因：使用者 2026-12-21 指示非決策問題不該阻擋開發；四類卡點（問了不該問的事、被擋下就停住、測試或 CI 失敗不修、等人或等外部時空轉）都常碰到。設計見 `docs/superpowers/specs/2026-12-21-agent-self-unblock-design.md`。
- feat：`ask-question-guard` 要求每題帶「要你決定：」或「只有你知道：」標記，缺就退回並寫 `ask-denied` 事件；無人值守 worker 照舊整題擋下，不被要求補標記。
- feat：新增 Stop hook `stop-ledger.py`：最後一次測試或 build 指令失敗就收手時擋一次；每回合寫 `turn` 量測事件（第 2、4 類先只量測）。
- feat：新增 `ledger.py`（量測檔共用寫入與標記解析；超過 5 MB 輪替一代，檢查、輪替、追加在同一把鎖內，取鎖最多等 1 秒、取不到就不寫）。
- 標記後要有至少 4 字的理由，引號內的字面引用不算；`stop-ledger` 指令比對只對引號外的運算子切段、略過 heredoc 內容，`node --test` 只認 node 自己的選項位置（跨家族審查必修）。

## [0.3.1] - 2026-12-21

- fix：`test_compact_context` 的 subprocess 改傳 `stdin=DEVNULL`。起因：stdin 沒關時（例如在互動式終端用 unittest 直接跑）`compact-context.py` 會等 stdin 而卡到 10 秒逾時，3 個 case 失敗；`run-tests.sh` 以 `< /dev/null` 繞過，直接跑仍會誤報。

## [0.3.0] - 2026-12-21

- 起因：翻 `/resume` 清單分不出哪些 session 收掉了；收工改名靠「下次送出時套用」，時機錯（接著做事時才標上、`/clear` 或關掉就標不到）。設計見 `docs/superpowers/specs/2026-12-21-session-lifecycle-suffix-design.md`。
- feat：新 SessionEnd hook `session-end-title.py`：最後一則回覆宣告「可以收工」加「（已完成）」、行首「已交接：」加「（已交接）」，都沒有就拿掉本 hook 先前加的後綴（引用、否定、問句、程式碼區塊不算；使用者自取名稱的後綴字樣不動）；往 transcript 追加 custom-title（Stop hook 的 sessionTitle 經實測被忽略）。

## [0.2.0] - 2026-12-17

- 起因：Codex 用量紀錄未被讀取，壓縮後遇到背景工作也會漏掉交接。依單次用量提醒並保留待輪替狀態，等待後重新檢查。

## [0.1.2] - 2026-12-15

起因：Orca 裡壓縮後提示仍叫使用者手動打 /handoff，但 agent-ops 0.58 起 self-rotate 已能在 Orca 自己換。
- fix：有 `ORCA_TERMINAL_HANDLE` 時比照 herdr，指向 handoff skill。

## [0.1.1] - 2026-12-09

起因：plugin 邊界重整階段三（spec 2026-12-08-plugin-boundary-design）；邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- refactor：`toolkit` 改名 `agent-ops`，本 plugin 的引用一起改（行為不變）。
- fix：`compact-context`、`context-size-reminder` 找 handoff skill 時先找 `agent-ops`，找不到才回退舊目錄名 `toolkit`（只更新本 plugin、還沒換裝的機器仍指得到路）。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin。自 toolkit 搬入 `reply-language-guard`、`ask-question-guard`、`context-size-reminder`、`text-question-guard`、`auto-session-title`、`compact-context` 與對應測試，複製 `hooks/run-py.sh`、`hooks/tests/test_hooks_windows.py`（副本由共用副本檢查守同步）。
- feat：`hooks/hooks.json` 7 條，皆有 `commandWindows`。
- fix：`compact-context` 新增 `find_handoff`，依 repo／`--plugin-dir` 並排版面與 plugin 快取版面（取最高版本）找 toolkit 的 handoff SKILL.md；找不到就不提 handoff、不建議 `/handoff`，session-style 單獨安裝也不會指向不存在的檔。版本落後提醒改查自己（鍵名取自 `plugin.json` 的 `name`），輸出前綴改 `[session-style]`。
- fix：`context-size-reminder` 同樣用 `find_handoff` 判斷：找不到 toolkit 的 handoff skill 時，提醒改成「先把進度與待辦寫進檔案再 /clear」，不再指向不存在的 `/handoff`。新增兩個測試案例（有／沒有 handoff）。
