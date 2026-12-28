# Changelog

格式：每次改動 `skills/`、`agents/`、`references/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [3.0.5] - 2026-12-28

- fix：`check-cleanup.sh` 在 Windows 把 `/c/…` 轉成 `C:/…` 再與 git 的清單比對。起因是兩種寫法永遠對不上，目錄已刪但 worktree 登記還在時誤報「已移除」。
- 測試改用 Git for Windows 的 bash，不再叫到 WSL。

## [3.0.4] - 2026-12-22

- 起因是品質檢查要查別包的安裝紀錄才能取得 .NET 附錄。改由本包提供，並驗證來源一致。

## [3.0.3] - 2026-12-16

- fix：起因是 convention-first 使用非標準欄位，移除重複的觸發說明，並補足 cleanup-audit 在 Windows 的 Python 選擇。

## [3.0.2] - 2026-12-16

- fix：起因是相對路徑讓仍在清單的 worktree 被誤報已移除，且無 develop 的專案無法盤點。改從主目錄精確驗證路徑與本機 ref，整合分支依專案選取。

## [3.0.1] - 2026-12-10

起因：formwright 的 feature.md／roadmap.md／票三邊同步成本太高（使用者 2026-12-10）。
- docs：`commit` 的提交前檢查在有 `ticket.planning` 的專案不要求更新功能清單。

## [3.0.0] - 2026-12-09

起因：plugin 邊界重整階段三（spec 2026-12-08-plugin-boundary-design）；邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- refactor：`toolkit` 改名 `agent-ops`，本 plugin 的引用一起改（行為不變）。
- **BREAKING**：`unattended` skill 與 `autopilot.py` hook 搬到 `agent-ops`（原 `toolkit`）。自動駕駛進行中的 session 先收尾再升級；專案的 `.plugharbor/unattended.md`、`autopilot.json` 照舊讀取。
- **BREAKING**：`project-setup`、`dual-tool-mirror` 搬到 agent-ops（合併為 `agent-ops:project-setup`）。
- **BREAKING**：移除 `agent-orchestration`（派工判準已在 user 層規則與 `agent-ops:agent-dispatch`）。
- **BREAKING**：`context-hygiene` 搬到 governance（`governance:context-hygiene`）。

## [2.9.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- feat：`unattended` 接上相依檢查（`herdr`、`herdr-app`、`hc`、`gh`，皆選配；缺了不詢問安裝）。
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [2.8.0] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- feat：接收 `cleanup-audit`（自 `lifecycle`）。
- refactor：`quality-check` 只留通用驗證原則；.NET 指令與覆蓋率門檻移到 `backend`（有裝才載入），拿掉 dotnet 相依 preflight。
- refactor：`unattended` 的 agent 引用改指 `backend`。
- fix：`quality-check` 覆蓋率門檻改為專案設定 → 附錄門檻 → 只回報數字，.NET 附錄的預設門檻恢復生效。
- fix：`quality-check` 找 backend 附錄時認 Pi 的無前綴 skill 名；位置改依安裝紀錄，不取快取最高版號。

## [2.7.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- refactor：暫存區 hook 自 toolkit 搬入（`hooks/scratch-ledger.py`、`hooks/rm-scratch-allow.py` 與對應測試），`hooks/hooks.json` 加 4 條（SessionStart `startup`、PostToolUse、SessionEnd 三條 scratch-ledger，PermissionRequest `Bash` rm-scratch-allow），並複製 `hooks/tests/test_hooks_windows.py`（由共用副本檢查守同步）。它們本來就服務 `tmp-scratch` skill。
- docs(project-setup)：flow.md 說 user 層只有 4 個 plugin 的清單過時，改指向 `setup/lib.sh` 的 `PH_USER_PLUGINS`。
- docs(tmp-scratch)：「裝了 toolkit 時」改成「workspace 的 hook」（2 處，行數不變）。
- fix：scratch-ledger 輸出前綴 `[toolkit]` 改 `[workspace]`（起因：hook 已搬出 toolkit）。

## [2.6.1] - 2026-12-08

起因：Windows 繁中環境下 cmd.exe 以 cp950 輸出，Python 3.15 的 UTF-8 mode 解成亂碼，看不出安裝為何失敗（2026-12-08 實測）。
- fix：`scripts/ensure-deps.py` 安裝或檢查失敗的訊息在 Windows 是亂碼：子程序輸出改讀 bytes 後逐行解碼，先試 UTF-8、不是才用 OEM code page（`errors="replace"`），安裝行為不變。

## [2.6.0] - 2026-12-08

起因：缺 pandoc 時 agent 自行繞路（2026-12-04），盤點出的第 2 批相依。
- feat(quality-check)：接上相依 preflight（dotnet；`deps.json`、`scripts/ensure-deps.py`、`scripts/deps_bootstrap.py`、`references/deps-preflight.md`）。皆為選配、經同意才安裝；非 .NET 專案照常繼續。
- fix(quality-check)：註明落檔＋echo 範本只用於專案 gate，相依 preflight 不串接（第 2 批總審）。
- fix：`scripts/ensure-deps.py` 的 cli check 以 `python3`／`python` 開頭時改用目前的直譯器（第 2 批總審）。

## [2.5.3] - 2026-12-06

起因：Windows 上 `hooks/tests/autopilot.sh` 失敗（plugharbor#82）。前一案的看門狗到喚醒上限後本來就會發最後一則通知；Windows 起程序慢，那則在測試清空紀錄後才寫入。hook 本身沒有漏收看門狗。
- fix(tests)：清通知紀錄前先等前一案的看門狗發完並結束。hook 未改。
- fix(tests)：取消／換新類案例的 idle 放寬到 3 秒（Windows 起程序慢）；`worker-ctx.sh` 的副本比對在 repo 外印 SKIP 原因、repo 內缺副本會失敗。

## [2.5.2] - 2026-12-05

起因：2026-12-05 同批（domain-advisor 依據查證）發現 `unattended` 沒寫決定題先交顧問分流，只有使用者層規則有寫。
- docs：`unattended` 第 0 步補一句：有裝 lifecycle 時決定題先交 `lifecycle:domain-advisor` 分流，沒裝照舊。

## [2.5.1] - 2026-12-05

起因：Windows 11（Git Bash）驗 2.5.0 時 `python3` 是 Microsoft Store 空殼，autopilot.sh 55 項只過 50、area-queue.sh 大半失敗。
- fix：SKILL.md／references 要主控執行的指令改用 `"$(command -v python || command -v python3)"`；shell 測試改成實跑挑出能用的直譯器。
- fix(autopilot)：「阻塞」「問使用者」行只認本回合寫的，舊行留在最後不再放行（起因：2.5.0 審後分流確認的漏洞）。
- fix(autopilot)：空檔紀錄格式認不得改為擋一次並附正確格式。
- fix(autopilot)：背景回報與跨 session 訊息只算新回合，不再把看門狗喚醒次數歸零。
- docs(autopilot)：寫明喚醒訊息可能混進使用者正在打的輸入框。

## [2.5.0] - 2026-12-05

起因：11-21～12-05 的自動駕駛裡，主控丟背景工作後直接結束回合等通知 256 次、約 107 小時（空檔挑選規則只有文字）；插單、審查建議、票各自走一套流程，gate CI 416 次對 177 張票（每張 2.35 次），同一批 7 張票開了 7 個工作目錄。
- feat(unattended)：`hooks/autopilot.py` 加不閒置檢查：有背景 worker、pane worker 或 Agent subagent 在跑，帳本最後一行不是合格空檔紀錄就擋下結束回合（Stop exit 2）；空檔紀錄格式改為固定三種。
- feat(unattended)：新項目標 `area:<範圍>` 依 area 歸併併批，只有安全、資料破壞、卡住交付單獨走流程；新增 `skills/unattended/scripts/area_queue.py` 與專案設定「影響範圍標籤」。
- feat(unattended)：空檔來源加「派設計 worker」（占工具線）。
- fix(tests)：`hooks/tests/autopilot.sh` 在 Git Bash 改用 Windows 路徑（a08be67 在 Windows 有 7 項失敗）。

## [2.4.0] - 2026-12-05

起因：2026-11-26～12-05 的自動駕駛裡，超過 200K 的 77 個 session 只有 9 個照規則跑過門檻檢查（平均 217K、單一 session 最多自動壓縮 8 次）；漏接 worker 完成或換新失敗停擺 3 次、約 18.5 小時。檢查點靠 agent 自己記得做。
- feat(unattended)：新增 hook `hooks/autopilot.py`：自動駕駛中，commit／merge／push 或 subagent 交回後超過 context 門檻（或發生過自動壓縮）就注入換手提醒；回合結束後閒置超過 `idle_minutes` 喚醒本 pane 並發系統通知。設定 `hooks/autopilot.json`，專案可覆寫。
- docs(autopilot)：拿掉「每次 commit 後自己跑 worker_ctx.py」，改指向 hook。

## [2.3.2] - 2026-12-05

起因：一次自動駕駛的最終審查把整份 `git diff BASE..HEAD` 交給 codex，其中語系檔是單行 JSON，改 1 個鍵就帶進整份（約 500 KB×4），兩份審查各跑約 3 小時；排除後附鍵差異表，核心 diff 由 2 MB 降到 85 KB。
- fix(unattended)：審查材料落檔後先排除機器產生或單行的大檔（pathspec `':(top,exclude)…'`），改附指令產生的摘要。

## [2.3.1] - 2026-12-05

起因：2026-12-04 一次自動駕駛整晚停擺 9 小時：主控用 `run_in_background` 開 `caffeinate` 防睡眠，換新 session 時終端一直被回報 `working`，`self-rotate.sh` 30 分鐘後只寫 log 就結束。
- fix(unattended)：`self-rotate.sh` 在後端回 `working` 但畫面停在輸入框時照樣換新；失敗跳系統通知並送訊息叫醒本終端（與 toolkit 副本一致）。
- fix(unattended)：`caffeinate` 改用前景呼叫裡的 `nohup … &` 開，不佔 Claude 背景工作。
- docs(autopilot)：「失敗時」改成收到腳本訊息後的處理步驟（推播、context 已低於門檻就不換、最多重試一次、同 session 接著做）；派工說明註明背景 worker 內測試前景跑。

## [2.3.0] - 2026-12-04

起因：一個專案另寫了同名的專案層 `commit` skill（先同步、更新文件、檢查 diff 安全性），與本 skill 同名並存，使用者要求整合回來。該專案的基準測試中，agent 沒有這套流程時能抓到安全問題，但完全沒更新進度清單、計畫勾選框與環境設定文件，同步時機也不一致（有的 commit 後才同步，有的判斷不必同步）。
- feat(commit)：流程改為先同步基底分支（沒推過 rebase、推過 merge，避免 force push；工作區有別人改動時不原地同步），再逐列檢查文件更新、逐項檢查 diff 安全性；對照表放 `skills/commit/references/pre-commit-checks.md`。
- feat(commit)：專案可放 `.claude/commit-checklist.md` 補充文件對照、安全項目、測試指令與訊息語言。
- fix(commit)：訊息語言改照專案規定或 `git log` 近期語言，不再一律英文；type、scope 維持英文小寫。

## [2.2.8] - 2026-12-03

起因：Windows 開了開發人員模式（能建 symlink）後重跑完整測試，原本因不能建 symlink 而跳過的 case 照跑，冒出被 skip 蓋住的失敗。
- test(project-setup)：`test_symlink_elsewhere_skipped` 改比對解析後的實際路徑；Windows 的 `os.readlink` 對絕對路徑連結會帶 `\\?\` 前綴。產品只拿相對路徑的連結做比對，實測跑兩次都能認出自己建的連結，不受影響。
- test(setup)：`setup/tests/install-project.sh` 全域 export `MSYS=winsymlinks:nativestrict`，讓測試自己建夾具時也建真 symlink（Git Bash 預設的 `ln -s` 遇到目標不存在會直接失敗）。

## [2.2.7] - 2026-12-03

起因：Windows 11（Git Bash、沒開開發人員模式）照 CI 跑完整測試有多支失敗。根因：不能建 symlink、NTFS 沒有可執行位元、git 回正斜線路徑、沒有 AF_UNIX。
- test：project-setup 不能建 symlink／可執行位元時跳過對應 case（可退回複製的改驗 copied）、路徑比對前正規化；unattended 的 self-rotate 測試在 Windows 跳過。產品行為不變。

## [2.2.6] - 2026-12-03

起因：2.2.5 的修正在另一台 Windows 仍失敗：該機的 python3／python 都是 Python Install Manager 放在 WindowsApps 的別名（真 python），`command -v` 只回這一個，全被跳過，停在「找不到可用的 python」。
- fix(self-rotate)：照 toolkit `hooks/run-py.sh` 的慣例，不在 WindowsApps 的挑不到時，再試跑 WindowsApps 底下的；兩份副本同步。

## [2.2.5] - 2026-12-03

起因：Windows 上 self-rotate（換新 session）從沒驗過；腳本寫死 `python3`，Git Bash 的 python3 是 Microsoft Store 假執行檔，第一步就判成「不在 herdr 或 Herdr.app 的終端內」退出（本機跑行為測試 16 項失敗）。
- fix(self-rotate)：改為跳過 WindowsApps 底下的假執行檔、挑第一個跑得起來的 python3／python；兩份副本同步。Windows 的 Herdr.app 實機換 session 驗過：/clear、/reload-plugins、接回訊息都完成，session id 有換。
- 已知：`tests/self-rotate.sh` 以 bash stub 模擬 hc、AF_UNIX 模擬 core，只能在 macOS／Linux 跑。

## [2.2.4] - 2026-11-29

起因：同 toolkit 0.43.6——自動駕駛派背景 worker 後沒掛 `wait`，空轉約 7.5 小時；接手的 session 沒讀 dispatch.md。
- fix(unattended)：派實作步驟寫明派背景 worker 前必讀 dispatch.md、`start` 後立刻背景掛 `wait`；接回時對未收尾的 worker 重掛；dispatch.md 補修正輪掛 `wait` 與 `wait` 逾時的判讀。

## [2.2.3] - 2026-11-28

起因：同 toolkit 0.43.2（API 帳單三天用掉 $200，背景 worker 的 standard 路由是 API 優先）。
- docs(unattended)：背景 worker 改寫為「訂閱優先，額度用完自動改派、可溢流到 API」，跟 toolkit 路由表一致。

## [2.2.2] - 2026-11-26

起因：同 toolkit 0.43.0——同家 opus 審查一週約 $286，自動駕駛連修正輪複審也走 opus。
- docs(unattended)：第 2 節第 3 步寫明整段審查加 `--final`（最終審查），修正輪只看修正 diff 的複審不加；unattended 的派工對照表「關鍵審查」改為「最終審查」。

## [2.2.1] - 2026-11-26

起因：同 toolkit 0.41.0——使用 plugharbor 的專案自動駕駛回報 `bg.mjs --type reviewer` 不存在、審查者拿不到 diff、同主控兩條平行線 land-check 互等死結。
- docs(unattended)：第 2 節第 3 步寫明 `reviewer` 是 `route.mjs` 子命令，拿回傳的 `cli`／`model`／`effort` 用 `--to` 派；diff 與材料先寫進單元 worktree 內被 gitignore 的暫存目錄再派審查。第 7 步 11 的處理分開：自己帳本裡的航班 `override --kind collision`，他人的才排隊。

## [2.2.0] - 2026-11-26

起因：Formwright 近 7 天自動駕駛回顧，主控只在段收尾換新 session，context 一路到 340K–368K 撞自動 compact；5,759 次 API 呼叫平均 203K，額度用盡停工約 58 小時。
- feat(unattended)：`skills/unattended/references/autopilot.md`「換新 session」加第二個時機——context 超過 200K 就在下一個 commit 邊界換，段沒做完也換，帳本記段名、worktree／分支、已完成的 Task／commit；不用 `/compact` 代替。使用者 2026-11-26 裁決 200K 起步、驗過再降。
- feat(unattended)：新增 `skills/unattended/scripts/worker_ctx.py`（toolkit `agent-dispatch` 同名腳本的副本，測試檢查一致），主控用它讀自己最新的 context 大小。

## [2.1.1] - 2026-11-25

起因：toolkit 0.40.0 的 `bg.mjs --agent`，unattended 派實作者不必再靠 prompt 叫 worker 讀定義檔。
- docs(unattended)：`skills/unattended/references/dispatch.md` 實作者派 `--agent lifecycle:developer`、QA 走查照對應定義；`--model`／`--effort` 優先於定義的 model；「先讀定義檔」退路改成只限套不上時（非 claude 系、plugin 未啟用）。

## [2.1.0] - 2026-11-25

起因：2026-11-24 晚 Formwright 自動駕駛（7 個 session 接力）約 70 次派工全用 Agent tool，100% 扣 claude.ai 訂閱、claude-api 零使用。unattended 第 2 步寫「派實作（subagent 或 pane worker）」，兩條路都到不了 API；第 3 步「先試跨家族」被各 session 從舊帳本抄成「退回同家」，沒實際跑 `route.mjs reviewer`。
- feat(unattended)：實作、QA／走查、文件、機械類經 `toolkit:agent-dispatch` 背景 worker 依路由派（`--type`，API 優先、額度用完自動改派），修正輪用 `--continue`；規劃、架構、關鍵審查、domain-advisor 分流維持訂閱。沒裝 toolkit、沒設 key 來源、候選全被濾掉、要用 MCP 等情況退回 Agent subagent，記 `退回訂閱：<原因>`。細則新增 `skills/unattended/references/dispatch.md`。
- feat(unattended)：派工回報照抄腳本第一行；回來報告加「本輪派工：API／訂閱／其他家」計數行。
- fix(unattended)：第 3 步明寫每段審查前都實際跑 `route.mjs reviewer <作者 CLI>`，不得沿用帳本或上一段的結論（對齊 agent-dispatch 第 4 節）。
- 需要 toolkit 0.39.0（`bg.mjs` 的 `--type`／`--worktree`／`--continue`）；沒裝 toolkit 照舊用 Agent subagent。

## [2.0.5] - 2026-11-24

起因：同 toolkit 0.38.0（claude-api 派工路由）。
- fix：mux.py 副本同步 toolkit 0.38.0：claude-api pane 以 claude 開並清 key。

## [2.0.4] - 2026-11-24

起因：同 toolkit 0.37.1——`self-rotate.sh` 在接回訊息第一個字後就折行時，誤判沒送出、連送三次。
- fix(unattended)：同步 toolkit 0.37.1 的 `self-rotate.sh` 副本（畫面與訊息去掉空白、換行再比對）；`tests/self-rotate.sh` 補對應情境。

## [2.0.3] - 2026-11-23

起因：回饋佇列 20261119063549-c5e92a（retrospective 20261123-feedback-plugin-handoff R1）——unattended 第 7 步同時寫「落後就先 rebase」與「不 force push」，沒寫 rebase 後推到哪；已推過的功能分支落後時，主控用了 `--force-with-lease`。
- fix(unattended)：第 7 步改寫為在本地 rebase、只 fast-forward 推預設分支，rebase 過的功能分支不推回同名遠端分支（改寫既有句，未新增條文）。
- fix：同步 toolkit 0.37.0 的 `mux.py` 副本（spawn 自動帶 cwd 的 `.mcp.json` 引用的環境變數給 worker）。

## [2.0.2] - 2026-11-23

起因：plugharbor#70。
- fix：同步 toolkit 0.35.0 的 `mux.py` 副本（本機沒開 Herdr.app 時改擺進遠端機器的視窗；pi turn 0 誤報 blocked；Git Bash 的 `/` 開頭訊息被改寫成路徑）。

## [2.0.1] - 2026-11-23

起因：issue #67——CI 的 `test-lock.sh` 測試「兩支不重疊」間歇失敗。在 runner（kernel 7.0.0-azure）上實測：兩個程序同時呼叫 `mkdir` 指令建同一路徑，600 次有 31 次都回傳成功（Python `os.mkdir`、noclobber、`ln`、`flock` 皆 0／600），所以以 `mkdir` 為鎖會讓兩支同時跑。
- fix(unattended)：`skills/unattended/scripts/test-lock.sh` 改用 noclobber（open O_EXCL）建立鎖檔、內容仍是持有者 pid，殘留鎖接手邏輯不變；預設鎖路徑改為 `unattended-test.pid`，避免舊版殘留的鎖目錄讓新版永遠等待。
- test：`skills/unattended/tests/test-lock.sh` 的殘留鎖案例改用檔案鎖。

## [2.0.0] - 2026-11-23

起因：docs/retrospective/20261123-implement-bypass/report.md（R3）——M-20261109-03 判定 fail：workspace 三個 skill 4 週叫用 1 次、改版後 0 次，已被 superpowers 取代，description 卻每個 session 常駐。
- BREAKING：移除 `debugging`、`review` 兩個 skill（含 references）。替代：TDD 循環 → `superpowers:test-driven-development`、除錯 → `superpowers:systematic-debugging`、審查 → `superpowers:requesting-code-review`。`agent-orchestration` 不動。
- docs：`quality-check` 銜接段、README、plugin.json 與 marketplace 描述同步移除；根 README 的 workspace 列同步。

## [1.20.5] - 2026-11-21

起因：Formwright 使用者 2026-11-21 裁決 roadmap 段表已完成的段狀態改以「✅ 」開頭（formwright bf13dd13），`feature_checklist.py --check` 因此把 5 個已上線段判成與清單不同步。
- docs(unattended)：`autopilot.md` 自讀段表的完成規則註明開頭可有 ✅，與 lifecycle 4.3.1 一致。

## [1.20.4] - 2026-11-19

起因：toolkit 0.32.0 新增 scratch-ledger（暫存建立時標記、過期開場提議），tmp-scratch 的清理說法要對齊。
- docs(tmp-scratch)：「兩週沒動就列出來問」改寫為：裝了 toolkit 時依提示補用途與期限、過期由開場提議清；沒裝才沿用原做法。

## [1.20.3] - 2026-11-18

起因：Formwright 自動駕駛期間記下的 6 筆 unattended 摩擦回饋（2026-11-18）。
- docs(unattended)：SKILL.md 空檔表註明空檔項目動手前也要 takeoff（land-check 回「沒有航班」等於沒檢查）；第 10 步清 worktree 只含本地 worktree 與分支，遠端分支照專案設定「合併」、沒寫就保留列報告，不自行 `push --delete`；`project-config.md` 的「合併」節補「合併後遠端分支刪不刪」。
- docs(autopilot)：排線的 tower 條目補「radar 只看得到有登記的 session，開工與合併前 `git fetch` 看預設分支有無帳本外的 commit」；佔位段新增「查證後發現功能早已實作」的處置（有證據才標完成，記待確認）；換新記帳的下一步不得與本檔規則衝突；換新啟動那一回合結尾附建議 session 標題。
- docs(speed-rules)：CI 證據補 rebase／merge 帶入他人改動的沿用判準（檔案無交集、兩邊各自在同一基準通過）；專案設定更嚴時以專案為準。刪除與 SKILL.md 第 5 步重複的「首個失敗就通知診斷」一條作抵。

## [1.20.2] - 2026-11-18

起因：Windows 桌機的 Herdr.app 終端跑 `mux.py env` 直接丟 `AttributeError: module 'socket' has no attribute 'AF_UNIX'`（`core_running()`，2026-11-18 重現），Windows 上所有經 mux.py 的派工都不能用。另外 `spawn` 用 `env -u …` 當 argv 前綴（Windows 沒有 `env`），`app_layout.py` import `fcntl`（Windows 沒有）。
- fix(unattended)：`skills/unattended/scripts/mux.py` 同步 toolkit 0.28.2 的 Windows 支援（副本）。

## [1.20.1] - 2026-11-18

- docs(project-setup)：`skills/project-setup/references/flow.md` 的 user 層清單拿掉 blog（見 blog 0.2.1）。

## [1.20.0] - 2026-11-18

- feat(unattended)：`skills/unattended/SKILL.md` 第 6 節「待決」：使用者答待決時明說以後都這樣的，寫一行進專案 `AGENTS.md` 相關段落（附日期），改口時改原條、不另加相反的；只對這次有效的只記帳本。放 AGENTS.md 而不另開 `docs/decisions.md`，是為了跟 lifecycle spec「不另開 decisions.md」一致，也讓四種 CLI 的每個 session 都讀得到（使用者 2026-11-18 裁決）。frontmatter description 不變。起因：重評 agent-autoloop v1.9.1（上游 `skills/agent-autoloop/SKILL.md:48`、commit 66a1d27，MIT，只借概念），使用者 2026-11-18 選擇現在採納；沒有事故佐證，屬借鏡。

## [1.19.2] - 2026-11-18

- docs(project-setup)：`skills/project-setup/references/flow.md` 的 user 層清單加上 blog（見 blog 0.2.0）。

## [1.19.1] - 2026-11-17

起因：自動駕駛一段約 2200 行後端工作花約 5 小時（設計已很細仍另寫計畫再審、每個子單元走全套審查與 CI）；跨家族審查指出 1.19.0 的免計畫與續派原實作者規則沒有接通其他流程。

- fix(unattended)：`skills/unattended/SKILL.md` 資源規則改為實作者交回後不立刻關：Agent subagent 記 agent id、用 SendMessage 續派，pane worker 保留到該段審查與修正完成才關並在帳本記 worker id／session，審查者交回就關（原「讀完結果檔就關」與「修正續派原實作者」互相衝突）。`skills/unattended/references/speed-rules.md` 加「插單預算」（預設 45 分鐘，計入測試、審查、CI、整合；超過後除權限洩漏、資料破壞、交付阻塞外停在可恢復點、轉入有 owner 與啟動條件的佇列），並把插單分類的章節引用改成 SKILL.md 第 2 節步驟 0、補第 4 節停下條件；`skills/unattended/references/project-config.md` 加「插單預算」欄範本。frontmatter description 不變。

## [1.19.0] - 2026-11-17

- feat(unattended)：自動駕駛與無人值守改成「省計畫、整段一次審查、審查不跑測試、修正回原實作者」。`skills/unattended/SKILL.md` 第 2 節單元流程：設計夠細（介面、權限、錯誤行為、驗收案例）就不另寫實作計畫、不審計畫，整段交一個實作者；審查、閘門、合併以一次交付為單位；實作者本機只跑新增／修改與直接受影響的測試加 typecheck／build，安全網交 CI；審查者從 diff 出發、不跑測試；修正續派原實作者，同一問題反覆誤解才換人；一次審查一輪修正是目標、不是上限，安全類 🔴 修完再審。授權範圍改為「授權 repo 清單」取代「其他 repo 一律不動」；回來報告「刻意沒做」改為「處置結果」。新增 `skills/unattended/references/speed-rules.md`：空檔來源擴大（待辦檔近期可開工區、roadmap 近期段的前置、審查缺陷、flaky／CI 紀錄、文件落差；依賴分階段、事件觸發重排、帳本固定格式、何時寧可等）、兩條交付線＋工具線、即時修正（插單）規則、工具 repo 的發版與採用分開（單元邊界切版、核對實際載入版本、`/reload-plugins` 不當證據、交接記錄版本）、CI 證據沿用條件、試行三段的量測項目。`skills/unattended/references/autopilot.md` 排線改為兩條交付線＋工具線，交接記帳加 plugin 版本；`skills/unattended/references/project-config.md` 加「授權 repo」「待辦檔」「單元流程」範本。frontmatter description 不變。起因：某專案一段約 2200 行的後端工作在自動駕駛下花了約 5 小時：一段切 3 個子單元，每個都走計畫、計畫審查、實作、審查、修正、CI 全套（審查 3 次、CI 5 次）；設計已很細仍另寫約 780 行計畫再審；實作者本機反覆跑安全網測試（一輪卡 28 分鐘）；審查者自己跑測試（一次 33 分鐘）；等待期間多次記「空檔：無」，因為候選只認 roadmap 段、下一段依賴這段就判定無事可做；同一 worktree 不並行；工作中發現的範圍外缺陷（權限洩漏）只寫進報告「刻意沒做」；「其他 repo 一律不動」讓工具本身的問題無法當場修。使用者已逐項裁決。

## [1.18.0] - 2026-11-17

- feat(unattended): `skills/unattended/scripts/self-rotate.sh` 改經 `mux.py`（新增同目錄複本，與 toolkit `agent-dispatch` 的正本位元組相同）取自己的終端、等閒置、送 `/clear`／`/reload-plugins`／接回訊息、驗 session id 與畫面，herdr TUI 與 Herdr.app（hc）都能換新；不在兩者終端內就退出，hc 的 core 沒跑時不呼叫 hc。重試、逾時、log 格式不變；腳本與 toolkit handoff 的副本保持一致，`tests/self-rotate.sh` 兩種後端各跑一組情境。起因：使用者 2026-11-17 轉用 Herdr.app，派工流程在 app 內無法開 worker。
- docs(unattended)：`skills/unattended/SKILL.md`、`skills/unattended/references/autopilot.md`、`skills/agent-orchestration/SKILL.md` 改指 `mux.py`：換新 session 的判斷由「`HERDR_ENV=1`」改成 `skills/unattended/scripts/mux.py env` 的 `backend` 不是 `none`，開 worker 用 `toolkit:agent-dispatch` 的 `mux.py spawn`（`--env AGENT_DISPATCH_UNATTENDED=1`）。frontmatter description 不變。
- fix(unattended)（最終審查）：`self-rotate.sh` 判斷 `/clear` 生效改為「session id 非空且與換之前不同」，讀不到（空字串）不算成功；`mux.py` 副本同步更新；`skills/unattended/references/autopilot.md` 註明 hc 下換新需 toolkit 的 SessionStart hook 記錄 session id，沒裝就不換、照 handoff 的手動路徑。
- fix（實機驗收）：`mux.py` 副本同步（見 toolkit 0.25.0：hc send exit 9 改回 blocked）。

## [1.17.0] - 2026-11-15

- feat(unattended): 可選接入 `toolkit:tower`（session 塔台），有裝才適用、沒裝照舊。`skills/unattended/SKILL.md` 單元流程加開工 `takeoff --mode unattended --goal "<單元目標>" --segment <段號>`、合併前 `land-check`（10 → override 補理由、11 → 帳本記「空檔：等航班 <id> 落地」、12 → rebase 重跑閘門）、清 worktree 前 `release`（只在確定單元已完成、要清 worktree 時才 release，保留 worktree 的未完成單元不 release）；回來報告加「塔台紀錄」節（來源 `log.jsonl` 帳本期間事件）。`skills/unattended/references/autopilot.md` 排線用 `radar --json` 排除他班持有或檔案交集的段、換新 session 沿用原航班不重新 takeoff。起因：使用者實際遇過多 session 重工與衝突，未留文字紀錄（2026-11-15 裁決整套一次做完）。

## [1.16.0] - 2026-11-14

- feat(unattended): 排線放寬為「主線＋最多 2 條平行線」（同時最多三條），平行線的共用檔要和其他每條線都沒有交集，同檔不同段落也算共用。新增 `skills/unattended/scripts/test-lock.sh`：重測試一律經它排隊，同一台機器一次只跑一支，殘留鎖（持有者已不在）自動接手；SKILL.md 空檔表與資源規則改成用它，不再靠 prompt 約定錯開。`skills/unattended/references/autopilot.md` 合批節加「共用閘門」：已各自審查過、疊在同一條分支上的段可以共用一次閘門與合併，不受 800 行上限。起因：2026-11-14 產品化自動駕駛 session 回報 (c)，實際同時跑了 3 條線（超過原上限 2 條），fg1a、fg1b 以「改不同段落」放行共用檔；重測試只靠 prompt 約定錯開，a3g 的後端測試因撞期多跑約一倍；fg1b＋fg1c 約 2.6k 行各自審查後共用一次 CI，省下一次閘門。使用者裁決兩題：放寬到 3 條、共用檔仍照順序、重測試真的排隊；共用閘門允許。

## [1.15.2] - 2026-11-14

- fix(unattended): `skills/unattended/references/autopilot.md` 開場檢查加「專案層 plugin 沒載入（不擋開跑）」：改用 `installed_plugins.json` 記的版本路徑、不翻快取挑版本，並提醒使用者改用 project 範圍裝、從專案 repo 開 session。`skills/unattended/references/project-config.md` 外洩掃描要寫明清單檔絕對路徑。起因：2026-11-14 產品化 session 換新後回報——session 從上層目錄開、lifecycle 只用 local 範圍裝在兩個 worktree，載入不到；專案設定沒寫外洩清單路徑，新 session 要自己找。

## [1.15.1] - 2026-11-14

- fix(unattended): `skills/unattended/scripts/self-rotate.sh` 確認接回訊息時只比對前 10 個字，長句在畫面折行也不會重送；腳本與 toolkit handoff 的副本保持一致。`skills/unattended/references/autopilot.md` 換新前的記帳加「試過但排除的方向」「下一步的第一個動作」，並寫明帳本就是交接檔、不另跑 `/handoff`。起因：2026-11-14 討論換新前要不要先 `/handoff`，發現帳本規則少這兩項；toolkit handoff 共用腳本時接續句含絕對路徑會折行。

## [1.15.0] - 2026-11-14

- feat(unattended): 自動駕駛每段收尾自動換新 session。`skills/unattended/references/autopilot.md` 新增「換新 session」：在 herdr 內、沒有還在跑的 subagent／背景工作／pane worker 時，先記帳，再背景啟動 `skills/unattended/scripts/self-rotate.sh` 並結束回合；腳本等 pane 閒置後送 `/clear`、`/reload-plugins`、「繼續自動駕駛」，每步確認生效（`/clear` 看 session id 換了沒，因為畫面重繪時緊接的指令會被吞掉），最多試 3 次。平行線還在做就這次不換。不在 herdr 內照舊。起因：產品化 session 開了 9 天，一直跑 toolkit 0.13.0，拿不到 8 版修正；換新只能等使用者手動開。2026-11-14 在 herdr 實測自我觸發可行，使用者裁決由 session 自己換、每段收尾都換。

## [1.14.0] - 2026-11-14

- feat(unattended): `skills/unattended/references/autopilot.md` 新增「合批：一條線一次做幾段」。roadmap 同列多段號與 `--open` 的可合批（平行線同條件）在確認改同批檔案後合成一批：一個 worktree、每段各自 commit，閘門、審查、合併只走一次；上限 3 段或約 800 行；一段卡住就 revert 該段 commit、其餘重跑閘門後合併，卡住的段放回排程並推播。起因同 lifecycle 2.6.0。

## [1.13.0] - 2026-11-14

- feat(unattended): `skills/unattended/references/autopilot.md` 新增「排線：主線＋最多 1 條平行線」。每段收尾與丟長工作時重排：主線取 `--open` 的可開工，平行線從「可平行」挑第一個和主線不共用檔的段、開在另一個 worktree，重測試錯開；有列序矛盾就不繞過、寫待決並推播；排線表寫進累積報告並推播後直接開工，使用者回訊息改排線當插手。沒裝 lifecycle 時自己照同樣規則挑。起因同 lifecycle 2.5.0。

## [1.12.0] - 2026-11-14

- feat(unattended): 派審查的工具故障而退回同家時照常往下做，但在回來報告最前面標 🔴、附錯誤訊息並推播，不能寫成湊不到別家；開 herdr pane worker 時帶 `--env AGENT_DISPATCH_UNATTENDED=1`（toolkit 0.22.0 起 worker 的提問會被擋下、改照推薦做），worker 代做的決定收進「主控裁決待確認」。起因：同 toolkit 0.22.0——自動駕駛 session 的跨家族審查因工具故障悄悄降級十多段，以及 11-08 worker 卡在選擇題。

## [1.11.0] - 2026-11-14

- feat(unattended): 長工作丟背景時改成照「空檔判準」挑工作：計畫、文件、報告永遠可做；另一個 worktree 的實作要和進行中的單元沒有共用檔、且重測試錯開；改到同一批檔案的照順序。每次在帳本記一行 `空檔：…`。實作與修正只跑相關測試加 typecheck、build，完整套件只在閘門跑一次（本機或 CI 照專案設定）。資源規則改為只共用 CPU 的可並行實作、重測試不同時跑。`skills/unattended/references/project-config.md` 範本加「完整套件在哪跑」與共用檔清單。起因：2026-11-14 一個專案的自動駕駛 session，主控多半在等 20–30 分鐘的本機完整測試，實作 subagent 和 CI 各跑一次佔掉本機兩次；同晚測試並行佔滿 xUnit 工作執行緒，一個有牆鐘上限的測試讓 CI 失敗兩次。原規則只寫「先做不衝突的待辦」，沒有判準，主控照樣閒著等。

## [1.10.1] - 2026-11-13

- fix(project-setup): `detect.py`、`vendor.py`、`mirror.py` 的 stdout 改用 `errors="surrogateescape"`，ASCII locale 下含中文的路徑被解成 surrogate 時照原位元組輸出 UTF-8，不再 `UnicodeEncodeError`。起因：merge 後 Linux CI（`LC_ALL=C`、`PYTHONUTF8=0`）的中文路徑測試失敗，macOS 檔案系統編碼固定 UTF-8 所以本機沒重現。

## [1.10.0] - 2026-11-13

- feat(project-setup): 新增 `skills/project-setup`，只從 Claude Code 叫用，在新目錄或接手的 repo 一次補裝專案層設定：盤點現況（`detect.py`）→ 依需求裝 plugharbor 專案層 plugin → 網路純 skill（`vendor.py`，帶 hook／MCP／腳本或授權不寬鬆的只列「待你決定」）→ 自寫 `AGENTS.md`、`CLAUDE.md`（單行 `@AGENTS.md`）與缺口 skill → 鏡像到 `.agents/skills/` 並處理 `.git/info/exclude`（`mirror.py`）→ 交清單。只補缺、不覆寫既有檔案。腳本：`detect.py`、`vendor.py`、`mirror.py` 與各自的 `test_*.py`；references：`flow.md`、`external-search.md`、`report.md`。
- `setup/install-project.sh` 新增 `--no-claude`（略過 Claude Code，只裝 pi／Codex／agy，不可與 `--shared` 併用），供 shared 模式補裝另外三個 CLI。
- 常駐 context：新增 skill 的 description 77 字元；本版相對上一個發行版淨增 77 字元，新 skill 無替換項（先前的佔位只存在於本分支內）。
- pi 查證結論（2026-11-13 實測）：pi 讀專案根的 `.agents/skills/` 與 `.pi/skills/`，也跟隨 symlink，專案要信任（非互動加 `--approve`）才載入；因此 `mirror.py` 不另建 `.pi/skills`，`flow.md`、`report.md` 改寫實際結論，`docs/agent-parity.md` 加 pi／agy 結論與 project-setup 一列。agy 無列 skill 的方式且實測遇額度用盡，標未驗證。
- `mirror.py` 的 `exclude` 把既有的無錨定同路徑行（如 `install-project.sh` 寫的 `.pi/settings.json`）視為已存在，不再重複寫錨定版；`flow.md` 的 `--check` 說明補「shared、init 要各跑 `--shared`、`--no-claude` 一次」。
- 腳本涵蓋：既有 repo 子目錄不 `git init` 且 exclude 錨定頂層、symlink 目的地不得指到專案外、二進位與更多執行檔副檔名列待確認。
- 起因：使用者提出的需求。在新目錄或接手的 repo 開工時沒有任何專案層設定，事後要手動補裝；希望叫用一次就依需求與目錄現況裝好，並交一份可核對的清單。

## [1.9.1] - 2026-11-13

- fix(tmp-scratch): 清理段加「刪除用單獨一條 `rm -rf <絕對路徑>`，最多接唯讀指令」。起因：自動駕駛與無人值守卡在 rm 確認；toolkit 0.21.0 的 `rm-scratch-allow.py` 只核准這種寫法，近一週沒被核准的 rm 多半串了 heredoc、`git add`、`$(…)`（使用者回報）。

## [1.9.0] - 2026-11-12

- feat(debugging): 新增 `debugging/references/legacy-refactor.md`，處理「要重構但沒有測試」的舊程式碼：先用特徵測試或黃金樣本鎖住現有行為（疑似 bug 照錄、另案修，故意改壞驗證測試會抓），大型改動用 Mikado 排前置順序、整模組替換走絞殺榕，小步執行時改名與移動優先用 IDE／LSP 自動重構，刪「沒有呼叫端」的程式碼前查反射、DI、序列化與公開 API，複雜度與 linter 警告數只用來找下手處、不當目標。SKILL.md 與 `tdd-cycle.md` 的 Refactor 階段各加一行指過去。description 加「重構沒測試的舊碼」，同時把「並把規格書轉成測試案例」縮成「規格轉測試」、拿掉「的除錯與 TDD」「要精簡」，長度從 105 字元減為 104；`triggers` 加兩個詞。
- 起因：沒有事故。使用者看了一份流傳的「用 AI 重構程式碼 100 招」速查圖後，比對發現既有的 Red-Green-Refactor 都假設已有測試，沒有涵蓋無測試舊碼；使用者裁決不等事故、先補上。速查圖裡丟給 AI 會出事的指令（一次修全部 linter 警告、依複雜度數字硬拆、靜態搜尋找不到呼叫端就刪），反過來寫成本檔的禁止事項。

## [1.8.0] - 2026-11-12

- feat(context-hygiene): 操作手冊新增第 6 節「把對話搬到另一個專案目錄」，細節在新檔 `skills/context-hygiene/references/move-session.md`。先分兩種需求：只想從新目錄接著談，`claude --resume <sid>` 就夠了；要出現在新目錄的 `/resume` 清單，就 `/exit` 後原樣複製 `<sid>.jsonl` 和附屬資料夾到新目錄的專案資料夾，不改檔案內容。記憶逐條判斷：只屬於新專案的搬過去，通用的兩邊各留一份。另外列出已知限制：開場設定留在歷史裡，搬家前派出的 worker 可能找不到這段對話。description 加觸發詞「對話要搬到別的專案目錄」，同時刪掉與既有詞重複的「context 變長」「感覺 Claude 變笨」，長度從 177 字元減為 163。
- 起因：某 session 開在 workspace 目錄，做的卻一直是另一個專案，使用者想把整段對話歸過去。當時的手動腳本保守地改寫了每行的 `cwd`（約 7,000 行）。實測（Claude Code 2.1.322）三點：`--resume <sid>` 在任何目錄都接得回；原樣複製的互動對話會出現在新目錄的 `/resume` 清單，`cwd` 仍指向舊目錄也沒關係；改寫對話紀錄會被 auto mode 當成竄改擋下。只發生過一次，所以先寫成既有 skill 的一節，不另開 skill。本地 e2e 第一輪：description 沒有觸發詞時，agent 讀了 skill 卻沒找到這一節，又提議改 `cwd`，因此補上觸發詞。

## [1.7.0] - 2026-11-12

- feat(unattended): 新增「自動駕駛」模式，細節在新檔 `skills/unattended/references/autopilot.md`。路線改成每段開工前重讀專案的 `docs/roadmap.md`，取第一個未完成段。使用者在不在場都照跑，只有說「暫停」「停止自動駕駛」才停，一般訊息當插手、處理完就繼續。開場必須有合併授權（`.plugharbor/unattended.md` 的「合併」一節），否則不開。遇到只有佔位的段或被 ⛔ 擋住的段，就記進待決並推播，往後找有設計、又不依賴它的段。每段做完，用同一個 commit 改 roadmap 段狀態和清單勾選。回來報告改成每段累積更新。暫停時做完手上的工作單元才停，說「繼續自動駕駛」照帳本接回。單元流程、帳本、停下條件都沿用無人值守。
- description 加「自動駕駛」「照 roadmap 跑」兩個觸發詞，刪掉「夜間模式」「依你的建議做」「不限晚上」「多個」，長度從 113 字元減為 112。
- 起因：使用者要求自動駕駛照 roadmap 走。lifecycle 2.4.0 讓 roadmap 段表成為可以機械讀取的開發順序，「下一步做什麼」不必再由人講。設計見 `docs/superpowers/specs/2026-11-12-autopilot-design.md`。

## [1.6.0] - 2026-11-11

- feat(dual-tool-mirror): 原本的「兩份平行檔：CLAUDE.md 與 AGENTS.md」改寫成「專案指示：內容只寫在 AGENTS.md」。新做法：內容只放 `AGENTS.md`，兩個工具不同的地方並列寫；`CLAUDE.md` 只留一行 `@AGENTS.md`，不放副本。另外補上切換步驟：先 grep 讀取端，看有沒有寫死去讀 `CLAUDE.md` 內文的地方；合併兩份；一起改寫寫著「兩份同步」的 rule 與 README；最後在真實專案驗收。description 同步改寫，比原本短。
- 起因：plugharbor 本身改成只用 `AGENTS.md` 時實測（Claude Code 2.1.322）發現，Claude Code 只在整條路徑上都沒有 `CLAUDE.md`、`CLAUDE.local.md` 時才自動載入 `AGENTS.md`。兩份並存時它只讀 `CLAUDE.md`，有 `CLAUDE.local.md` 時 `AGENTS.md` 會靜默不載入；`@AGENTS.md` import 則兩種情況都讀得到。改版先給線上 session 唯讀試用，回報了三件事：某 workspace 有 `CLAUDE.local.md`；某公司 plugin 約 34 個檔用 grep 讀專案 `CLAUDE.md` 的設定鍵，腳本不會展開 import；寫著「人工同步兩份」的 rule 與 README 要連帶改寫。本地 e2e 用含 local 檔與寫死讀取端的測試 repo 驗過。

## [1.5.1] - 2026-11-10

- docs: 4 個 skill 的 frontmatter 加 `triggers` 欄位（單行 JSON 陣列，不進 skill 清單、description 不變）。這個 plugin 被明確停用時，toolkit 的 `disabled-skills.py` 會拿它比對使用者訊息，提示這個 skill 存在。起因同 toolkit 0.18.0：別的專案跑 /doctor 關掉少用的 plugin 後，之後要用時找不到。

## [1.5.0] - 2026-11-09

- feat: 新增 `unattended`（無人值守模式）。使用者叫用或說要離開時，主控照路線連續推進工作單元，直到使用者回來（送出新訊息）為止：開場讀專案的 `.plugharbor/unattended.md`（範本 `skills/unattended/references/project-config.md`，沒有就趁使用者還在先問），裁決帳本分開記使用者與主控的決定，設計單元的使用者行為類決定標待確認，只在停下條件停，回來時交 `return-report.md`。跨家族審查有 `toolkit:agent-dispatch` 才用，沒有就退回同家新 context。起因是一個專案的專案層夜間 skill 實跑一次判斷點皆正確，通用流程與專案細節已分開，其他專案也需要；s2e 設計因方向在審查中翻盤多審 3 輪，促成「行為類先標待確認」。常駐 context 多一行 description，換掉該專案層 skill 的 description（隨後拆除）。

## [1.4.1] - 2026-11-09

- fix: agent-orchestration 的共用資源清單補上「同時跑會互搶 CPU 的測試」，與 user 層 `dispatch.md` 同步；`dispatch.md` 同時加上「長工作丟背景前先做或派不衝突的待辦，沒有才等、不輪詢」，並精簡其他措辭使總長不增。起因是一個專案的主控 session 把全套測試（約 10 分鐘）、部署（約 5 分鐘）、跨家族審查（20～40 分鐘）丟到背景後就停下來等，路線圖上可平行的工作沒做；兩支吃 CPU 的測試同時跑也曾讓測試逾時。

## [1.4.0] - 2026-11-09

- refactor: 方法類交給 superpowers，debugging 與 agent-orchestration 瘦身。debugging 開頭寫明裝了 superpowers 照 `systematic-debugging`／`test-driven-development`，本 skill 只留專案指令、症狀對照根因、改在正確的層、規格轉測試案例與輸出格式，一般方法敘述縮成幾行退路迴圈；`tdd-cycle.md` 的 Green／Refactor 說明精簡。agent-orchestration §6 由「專案資源優先」改成新分工（方法類 superpowers 優先，自家管 chain、output file 交棒、清理，herdr 與跨 CLI 用 `toolkit:agent-dispatch`），§0 保留。debugging、agent-orchestration、review 的 description 收掉與 superpowers 撞名的觸發詞（「systematic debugging」「TDD」「debug」「code review」「派 subagent」「orchestration」等），都比原本短。worktree、quality-check 檢查後不動。起因是近 14 天 workspace 的 debugging、agent-orchestration 叫用 0 次，方法類被 superpowers 接走，description 撞名讓兩邊搶觸發。

## [1.3.2] - 2026-11-09

- fix: commit、quality-check、tmp-scratch 的 description 加上主控自己動手時的觸發（自己要下 git commit、合併或 commit 前要跑 gate、要寫一次性腳本或開 `.tmp`），並刪掉重複的中英觸發詞，三個都比原本短。起因是一個 session 叫了 122 次 Skill，這三個一次都沒觸發：主控自己下了 76 次 commit、重複手寫 gate 指令 21 次，因為原本只寫使用者會講的話。

## [1.3.1] - 2026-11-09

- docs(agent-orchestration): 平行判準的共用資源補上「同一個 worktree」與「build／測試產物」。起因是同一個 worktree 裡跑 gate 測試與做修正的 subagent 同時在跑，互相干擾。

## [1.3.0] - 2026-11-05

- feat: `review` 新增「專案規範合規」審查面向：只比對路徑涵蓋變更檔的 `CLAUDE.md`／`AGENTS.md`，違規須引用規則原文（`review/references/evidence.md` 第 7 節）。
- feat: `review` 審遠端 PR／MR 前先看留言，已有先前審查就問要不要重審；使用者要求留言但無發現時也留摘要（`review/references/review-remote.md`）。
- 做法借鑒自 anthropics/claude-plugins-official 的 `plugins/code-review`（Apache-2.0），內容重新撰寫。

## [1.2.0] - 2026-11-04

- feat: `review` 新增 `review/references/evidence.md`——預設只報告、變更檔歸屬表、「查無」前先證明查得到、被削弱的測試／拉長的 timeout／新 suppression 要列出、新套件查 registry；只排除改動前就存在的 suppression。
- fix: `quality-check` 的可選銜接改指 `lifecycle:implement`。

## [1.1.2] - 2026-11-04

- fix: 可選叫用與退路改指向 `lifecycle`（sa-flow／delivery-flow／dev-flow 已合併為 lifecycle）。

## [1.1.1] - 2026-11-03

- fix: `debugging` 的 tdd-cycle 角色分工補沒裝 dev-flow 時的退路，並要求把職責 plugin 的附錄路徑帶進派工 prompt。

## [1.1.0] - 2026-11-03

- feat: 新 skill `cross-platform`（跨平台路徑、換行、大小寫、shell 差異），改寫自 desktop-avalonia 的同名 skill，不再綁 Avalonia。
- feat: `debugging` 吸收 backend-dotnet 的 `tdd-cycle`（Red-Green-Refactor 通用做法放 `debugging/references/tdd-cycle.md`，.NET 指令移到 backend 的附錄）。
- feat: `review` 吸收 frontend-vue 的 `review-remote`（審查遠端 PR／MR，`review/references/review-remote.md`）。

## [1.0.1] - 2026-11-03

- fix: `dual-tool-mirror` 同步時略過含 `.plugharbor-root` 的目錄（plugharbor install-project 複製模式的 skill 複本），不再把它們當成多餘副本刪掉；加 node 測試。

## [1.0.0] - 2026-11-03

- feat: 新 plugin，自 dev-flow 0.3.0 拆出 12 個與規格流程無關、任何專案都用得到的 skill：`commit`、`worktree`、`triage-branch-cleanup`、`submodule-relay`、`tmp-scratch`、`context-hygiene`、`agent-orchestration`、`dual-tool-mirror`、`convention-first`、`debugging`、`review`、`quality-check`。內容不變；叫用 dev-flow 的地方（`quality-check` 銜接 `work-on`、`submodule-relay` 銜接 `release`）改寫成 `dev-flow:` 並標可選。
- feat: 加 `package.json`（`pi.skills`），pi 也載入得到。
