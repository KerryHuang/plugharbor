# Changelog

格式：每次改動 `skills/`、`agents/`、`references/`、`templates/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [1.16.1] - 2026-12-30

- fix：同步 `scripts/mux.py`、`scripts/app_layout.py`（agent-ops 0.78.1）：從沒開 Herdr 視窗的機器派工時，worker 會擺進遠端視窗的主 tab，查詢失敗會說明原因。

## [1.16.0] - 2026-12-28

- feat：Gitea 的 `board-sync` 不再需要 `--approval`，參數一併移除。起因是每次改階段、關票後，使用者都要自己跑一行指令移卡片；它只讓卡片跟上票已改好的階段與領域，移錯可以重跑。`rank-move` 與 GitHub 寫入照舊要核准。

## [1.15.1] - 2026-12-28

- fix：`test_handoff.py` 補設 `USERPROFILE`。起因是 Windows 的 Python 不看 `HOME`，測試找不到家目錄而失敗；執行行為不變。

## [1.15.0] - 2026-12-22

- feat：Gitea 的 `ticket.project` 可用 `boards` 依領域分成多個看板。起因是單一看板混放多個系統的票，看不出各自的進度。
- `board-sync` 依 `area:` label 選看板，改領域後把卡片搬過去；`rank-move` 限同一個看板的同一欄；`next` 先比階段、再比看板順序；`reconcile.py --board-only` 檢查放錯、漏掛與重複。
- 只設 `number` 的專案行為不變；`boards` 不支援 GitHub。

## [1.14.0] - 2026-12-22

- 起因是隔離演練發現重複票、隱藏票、缺頁仍可能列出可開工項目，離線快照缺一半會改查線上，排序可以未經核准發出請求，跨 CLI 中斷後也缺少寫入紀錄。
- GitHub 建票、留言與關票改用 `github-write`。先核對核准範圍與現況，再送出並查回。回應遺失時沿用原核准目錄查回，不盲目重送。
- 行為變更。GitHub 與 Gitea 的 `rank-move`、Gitea 的 `board-sync` 寫入需要 `--approval`。無人值守未獲核准只保留草稿。單包不自動安裝 PyYAML，存取 GitHub 時才檢查 gh。
- 增加三個程序的獨立套件測試，涵蓋看板缺頁、授權、寫入後斷線與換序重試。

## [1.13.6] - 2026-12-22

- fix：起因是 issue 87——`gitea.md` 的 curl 範例把 token 放在命令列參數，共用機器上其他使用者可從 process list 看到。改寫進權限 600 的暫存檔、以 `-H "@<檔>"` 讀取，用完即刪。

## [1.13.5] - 2026-12-21

- 起因為健檢發現建票入口與工具層同時宣告「開票」，可能略過草稿確認。模型實測另發現草稿查重會直接呼叫票務工具。統一由 ticket-create 接手，查重經 ticket-ops，只擬稿時禁止寫入。同步 QA 安全登入與待人工判定。

## [1.13.4] - 2026-12-21

- chore：同步 agent-ops 0.68.0 的 `mux.py`／`app_layout.py`／`herdr_layout.py` 共用副本（Herdr.app spawn／close 後自動重排版面、pane 命名）。

## [1.13.3] - 2026-12-21

- docs：起因是 2026-12-21 三方一致性盤點發現 `dispatch-conventions.md`「執行一律派 agent」與 user 層 `dispatch.md`「小且需要目前 context 的任務自己做」衝突。調整為大量讀寫與多步驟執行派 agent，並標明不覆蓋 user 層判準（四份副本同步）。

## [1.13.2] - 2026-12-18

- fix：起因是 Formwright 12/18 的排程日報沒產出：ticket-report 用 Skill 工具叫用 ticket-ops，查完票就當成整件結束、沒寫報表。明訂「經 ticket-ops」是讀它的說明照做，不用 Skill 工具叫用。

## [1.13.1] - 2026-12-16

- fix：起因是批次 QA 工作區命名含糊，且缺少 spec-check 時仍提示執行。明訂檔名去除副檔名，缺少驗證工具時標記待驗證。

## [1.13.0] - 2026-12-16

起因：借鏡外部「多 Agent 協作模式」圖表的第五種（競合與決策），使用者 2026-12-16 裁決不等事故直接做；設計見 `docs/superpowers/specs/2026-12-16-ensemble-design.md`。
- feat：顧問台編制新增「競合（多家各出方案）」，照 agent-ops 的競合模式跑；沒裝 agent-ops 或可用家族不足時退回雙顧問。

## [1.12.0] - 2026-12-15

起因：Orca 裡 `mux.py env` 回 `none`，雙顧問退成 subagent，看不到討論也不能插話（使用者裁決要有 Orca 路徑）。
- feat：`advisor-discussion.md` 新增「Orca 的指令對照」，用看得見的分頁開顧問。

## [1.11.1] - 2026-12-11

起因：照「issue、repository 讀寫」發的 Gitea token 沒有 `read:user`，開工檢查回 403 就停下（使用者 2026-12-11 啟用時遇到）。
- fix：`gitea.md` 的開工檢查改查目標 repo，不查 `/api/v1/user`；寫明 token 需要的 scope。

## [1.11.0] - 2026-12-11

起因：用 Gitea 的專案決定以 issue＋專案看板當功能進度的正本，但 `ticket.planning` 只實作 GitHub（使用者 2026-12-11）。
- feat：`ticket.planning` 支援 `tool: gitea`——`kind`、`area`、`next`、`planning-read`、`rank-move`、`reconcile.py --board-only`；順序用看板欄內順序。
- feat：`ticket_backend.py board-sync <票號>`，Gitea 建票與改階段後把卡片移到對應欄；`ticket.project` 支援 Gitea（`number`、`options`）。

## [1.10.0] - 2026-12-10

起因：formwright 的 feature.md／roadmap.md／票三邊同步成本太高（使用者 2026-12-10）。
- feat：`ticket.planning` 設定與規劃操作（GitHub）——`kind`、`area`、`next`、`planning-read`、`rank-move`；段的順序用 GitHub Projects 的項目順序，網頁拖拉即可改。
- feat：`reconcile.py --board-only`，不讀任何 md，只核對票與看板。
- docs：契約加規劃操作與四平台能力表（GitHub 以外未實作）；`ticket-ops` description 縮短。

## [1.9.1] - 2026-12-09

起因：plugin 邊界重整階段三（spec 2026-12-08-plugin-boundary-design）；邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- refactor：`toolkit` 改名 `agent-ops`，本 plugin 的引用一起改（行為不變）。
- refactor：`browser-docs` 改名 `browser`，本 plugin 的引用一起改（行為不變）。
- refactor：`unattended` 搬到 `agent-ops`，本 plugin 的引用一起改。

## [1.9.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [1.8.0] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- feat：新增 `qa-sweep`（自 `lifecycle:qa-verify --sweep` 獨立）。
- feat：新增 `feedback-triage` 處理批次回饋分流；`triage` 只處理單票。共用原則與分類放 `references/`。
- refactor：`references/config.md` 鍵表加「擁有者 plugin」「讀取者」兩欄。
- fix：顧問桌所有分支（單點、分流、單顧問、雙顧問）沒裝 lifecycle 時改派 general-purpose＋角色說明（`consultant-desk.md`「角色與退路」），不再跳過。

## [1.7.2] - 2026-12-08

起因：建票後加看板偶發「Content already exists in this project」（xiaoxiao #19、plugharbor #109 各一次，疑為看板內建 auto-add 先加入），照字面當失敗會讓看板 Status 留空（plugharbor #117）。
- fix：`ticket-ops/references/github.md` 看板第 3 步：遇到這個錯誤改從 `item-list` 以 issue URL 找 item id，照常設 Status。

## [1.7.1] - 2026-12-08

起因：formwright 回饋，功能清單寫 `（段 pb2、pb3）`、`（段 kr1–kr3）` 時，`--check` 把整串當一個段號，誤報 roadmap 沒有段。
- fix：`scripts/feature_checklist.py` 段號支援「、」「,」「，」分隔與同前綴範圍（`-`、`–`、`～`）；找不到時只列缺的段，全部段做完才算段完成，`--open` 排在第一個還沒做完的段。`references/feature-checklist.md` 補寫法。

## [1.7.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- fix：`references/shared-preludes.md`、`shared-preludes-details.md` 的 PDF 轉檔叫用改為 `doc-convert:pdf-converter`（沒裝時請使用者裝 doc-convert）；`references/graphify-integration.md` 註明 graphify skill 來自 graphify plugin；`references/harness-terms.md` 的 `disabled-skills.py` 改指 governance（各副本同步）。
- docs：`references/config.md` 的跨 plugin 叫用說明改為 PDF 轉檔歸 doc-convert（四份副本同步）。
- feat：`ticket-ops` 加 Gitea 後端（`references/gitea.md`，以 `curl` 呼叫 REST API，Windows 免裝 `tea`）；`stage_to_native` 支援 `tool: gitea`（無關閉理由，canceled 以 label 表示）；父子票降級為 label `parent:#<n>`，dependencies 沒開（404）降級為留言；`config.md` 加 `ticket.gitea.url` 與範例（四份副本同步）。起因：公司使用自架 Gitea。
- fix：`gitea.md` 補 query 的 label 不存在防護與 `filter.stage` 對映、link_blocked_by 降級前先確認兩票存在、curl 看狀態碼、Git Bash 說明；contract.md 能力表補 403；SKILL.md description 納入 Gitea 且字數不增。

## [1.6.3] - 2026-12-08

起因：Windows 繁中環境下 cmd.exe 以 cp950 輸出，Python 3.15 的 UTF-8 mode 解成亂碼，看不出安裝為何失敗（2026-12-08 實測）。
- fix：`scripts/ensure-deps.py` 安裝或檢查失敗的訊息在 Windows 是亂碼：子程序輸出改讀 bytes 後逐行解碼，先試 UTF-8、不是才用 OEM code page（`errors="replace"`），安裝行為不變。

## [1.6.2] - 2026-12-08

起因：第 2 批總審：cli check 寫死 python3 在 Windows 誤判缺件（2026-12-04）。
- fix：`scripts/ensure-deps.py` 的 cli check 以 `python3`／`python` 開頭時改用目前的直譯器（第 2 批總審）。

## [1.6.1] - 2026-12-06

起因：同 plugharbor#83，`test_parser_matches_validate` 以目標檔不存在判斷 skip，repo 內誤刪也會跳過。
- fix(tests)：改看 repo 根的 marketplace.json；在 repo 內缺檔會失敗。

## [1.6.0] - 2026-12-05

起因：2026-12-05 使用者追問顧問分流的判斷依據，發現顧問只讀 repo，法規、其他系統做法、雲端限制等外部事實出自模型記憶、沒查證，卻能直接定案而不問使用者；formwright 已出現同一系統做法前後互相矛盾的兩次說法。以派工 prompt 補要求後效果良好，改寫進規則。
- feat：`references/consultant-desk.md`（共用副本）：依據標 `repo`／`外部未查證`（最高 Likely）／`外部已查證`；分流新增「查證外部事實」：主線何時查、派誰、屬實／不符／查無各怎麼處理。
- 查證路徑：顧問維持唯讀 repo，查證由主線派有網路工具的 agent。理由：顧問讀得到專案內部內容，給網路工具會讓內部內容可能被帶進查詢；整批查一次較省，也抓得到跨題矛盾；代價是主線多一步，且漏做時只剩 ⚠️ 標記提醒。

## [1.5.0] - 2026-12-04

起因：外洩黑名單 `.leak-denylist` 只能放 repo 根目錄；換機器或重新 clone 時漏放，該機的外洩掃描靜默失效（曾發生在一台機器上）。
- feat(ticket-ops)：`ticket_backend.py leak` 的黑名單查找順序改為 `$LEAK_DENYLIST`、家目錄 `~/.config/plugharbor/leak-denylist`、repo 根目錄 `.leak-denylist`、主 checkout 根目錄（linked worktree 時），取第一個存在的檔；建議放家目錄。都找不到仍退出碼 5，stderr 列出上述位置。附測試；SKILL.md 退出碼 5 的說明同步。

## [1.4.0] - 2026-12-04

起因：使用者 2026-12-04 回報沒裝 pandoc 時 agent 沒安裝也沒問人、自行改走別的做法；盤點另找到 17 筆「沒檢查或只有文件寫要裝」（C／D）缺陷。設計見 `docs/superpowers/specs/2026-12-04-skill-deps-preflight-design.md`。
- feat：`ticket-create`、`ticket-ops`、`ticket-reply`、`ticket-report`、`triage` 接上 deps preflight：第一步跑 `scripts/ensure-deps.py`，缺 PyYAML 自動裝進 plugin venv；處置表與禁止自行繞路的規則在 `references/deps-preflight.md`。
- feat：`scripts/config.py` 缺 PyYAML 時，若 plugin venv 存在就用它重跑自己（`scripts/deps_bootstrap.py`）；沒有 venv 照舊退出碼 6。
- feat：`ticket-ops` 宣告 `gh` 為選配：只有 GitHub 後端需要，缺了才問要不要裝；Linear、Jira 後端不受影響。
- fix（發布前總審）：`ticket-ops` 缺 `gh` 時無人值守改為停下寫進結果檔；網址型安裝欄位標「安裝說明：」；preflight 須單獨執行；venv 安裝加跨程序鎖。

## [1.3.10] - 2026-12-03

起因：plugharbor #78，Windows 沒裝 PyYAML 時 `config.py` 一載入就丟 ImportError traceback（退出碼 1），呼叫端分不出是什麼問題。
- fix：`scripts/config.py` 缺 PyYAML 不再於載入時崩潰；讀設定時 stderr 印一行安裝指令（用目前的直譯器 `-m pip install pyyaml`），退出碼 6。不用 2：2 會讓呼叫端去問使用者改設定，方向錯。`references/config.md` 補退出碼 6 的處理。
- fix：ticket_backend.py 一載入就 import config，沒裝 PyYAML 時連 `leak` 也崩潰；現在 `stage`／`project-option` 給同樣的安裝指令並以退出碼 6 結束，`leak` 照常能跑。ticket-ops 讀設定段補退出碼 6 的處理。

## [1.3.9] - 2026-11-29

起因：同 toolkit 0.43.9。
- fix：app_layout.py 副本同步 toolkit 0.43.9：worker 依建立順序選格、主 pane 最小 1/4。

## [1.3.8] - 2026-11-29

起因：同 toolkit 0.43.7（Herdr.app worker 版面不均）。
- fix：app_layout.py 副本同步 toolkit 0.43.7：worker 改廣度優先對半切，大小平均。

## [1.3.7] - 2026-11-24

起因：同 toolkit 0.38.0（claude-api 派工路由）。
- fix：mux.py 副本同步 toolkit 0.38.0：claude-api pane 以 claude 開並清 key。

## [1.3.6] - 2026-11-23

起因：retrospective 20261123-feedback-plugin-handoff R2。
- fix：同步 toolkit 0.37.0 的 `mux.py` 副本（spawn 自動帶 cwd 的 `.mcp.json` 引用的環境變數給 worker）。

## [1.3.5] - 2026-11-23

起因：plugharbor#70。
- fix：同步 toolkit 0.35.0 的 `mux.py`、`app_layout.py` 副本（本機沒開 Herdr.app 時改擺進遠端機器的視窗；pi turn 0 誤報 blocked；Git Bash 的 `/` 開頭訊息被改寫成路徑）。

## [1.3.4] - 2026-11-23

起因：docs/retrospective/20261123-implement-bypass/report.md（R2、R3）——feature.md 票號先寫後開撞號 4 次；`workspace 的 review` 移除。
- fix：同步 lifecycle 4.3.2 的 `references/feature-checklist.md` 副本（新增項目與節先 create，行尾只寫回傳號碼）。
- docs：`references/pipeline.md` 的 workspace 說明移除 review。

## [1.3.3] - 2026-11-21

起因：Formwright 使用者 2026-11-21 裁決 roadmap 段表已完成的段狀態改以「✅ 」開頭（formwright bf13dd13），`feature_checklist.py --check` 因此把 5 個已上線段判成與清單不同步。
- fix：同步 lifecycle 4.3.1 的 `feature_checklist.py`、測試與 `feature-checklist.md` 副本（狀態開頭可有 ✅）。

## [1.3.2] - 2026-11-20

起因：plugharbor#59——Formwright 一次搬 58 張待辦成票，ticket-create 每張兩次互動確認，無人值守時無法照流程，只能繞過它直接跑 gh。
- feat：`ticket-create` 新增「批次模式」：清單輸入、整批共用階段／類型／labels、一次總表確認；無人值守（使用者不在且呼叫端明示不問）取推薦值直接建，總表落檔（使用者 2026-11-20 裁決採用）。

起因：plugharbor#61——排程用 `claude -p` 跑 `ticket-report daily`，subagent 寫 `report-{日期}.md` 被 Claude Code 拒絕（2026-11-20 本機重現：同一 subagent、同一權限模式，`report-*.md` 被拒、`daily-*.md` 寫入成功），主報表沒產出卻以為完成。
- fix：主報表檔名 `report-{日期}.md` 改 `daily-{日期}.md`、`report-{週會日}.md` 改 `weekly-{週會日}.md`（檔名改動，下游若依檔名讀取要跟著改；使用者 2026-11-20 裁決採用）。
- docs：錯誤處理表加「寫檔被拒」一列，要求明講未產出，不當成功收尾。

## [1.3.1] - 2026-11-20

起因：plugharbor#60——Formwright 的外洩清單因專案公開而放在 repo 外，以環境變數 `LEAK_DENYLIST` 指過去；`ticket_backend.py leak` 不讀它，退出碼 5，SKILL 規則要求公開 repo 停下，等於開不了票。
- fix：`ticket-ops` 的 `load_denylist` 先讀 `LEAK_DENYLIST` 指的檔（不存在才退回 repo 根目錄與主 checkout），附 3 個測試；SKILL.md 退出碼 5 的說明同步。

## [1.3.0] - 2026-11-19

起因：使用者 2026-11-19 回報 superpowers 腦力激盪、寫計畫時向使用者丟一長串設計題，全都不經 domain 顧問；顧問桌只在 `spec` 蒐證後開，介入太晚，使用者要求設計題先過顧問，顧問決定不了的才問。
- feat：同步 lifecycle 4.3.0 的副本：`references/consultant-desk.md`、`shared-preludes.md`、`config.md`，內容是顧問的設計提問分流（`mode: triage`）與新設定鍵 `advisor.escalate`。

## [1.2.1] - 2026-11-18

起因：Windows 桌機的 Herdr.app 終端跑 `mux.py env` 直接丟 `AttributeError: module 'socket' has no attribute 'AF_UNIX'`（`core_running()`，2026-11-18 重現），Windows 上所有經 mux.py 的派工都不能用。另外 `spawn` 用 `env -u …` 當 argv 前綴（Windows 沒有 `env`），`app_layout.py` import `fcntl`（Windows 沒有）。
- fix：`scripts/mux.py`、`scripts/app_layout.py` 同步 toolkit 0.28.2 的 Windows 支援（副本）。

## [1.2.0] - 2026-11-17

起因：使用者 2026-11-17 轉用 Herdr.app，派工流程在 app 內無法開 worker。

- 同上：`references/advisor-discussion.md`、`consultant-desk.md`、`shared-preludes.md`、`scripts/advisor_last_reply.py` 從 lifecycle 4.2.0 的同名檔依對照表同步（只差 agent 名稱）；新增 `scripts/mux.py`、`scripts/app_layout.py`、`scripts/herdr_layout.py`（版面腳本，與 toolkit `agent-dispatch` 正本位元組相同；顧問 pane 排進主 session 旁；版面不依賴 toolkit，hc 下讀顧問 transcript 需 toolkit 的 SessionStart hook，沒有就改走 subagent 模式）。
- 同上（最終審查）：同步 lifecycle 4.2.0 的 `advisor-discussion.md` 修正（`session` 為 null 最多重試 3 次，缺 hook 改走 subagent 模式）與 `mux.py`、`app_layout.py` 副本更新。
- fix（實機驗收）：`app_layout.py` 副本同步（見 toolkit 0.25.0：spawn 後立刻放置會回 `no running terminal`，改為重試）。
- fix（實機驗收）：`mux.py` 副本同步（見 toolkit 0.25.0：hc send exit 9 改回 blocked）。

## [1.1.0] - 2026-11-16

起因：xiaoxiao 的 34 張票在 D1 補開時誤掛到 plugharbor 的看板 #1（違反票務雙軌設計「每個 repo 各建看板」），`reconcile.py` 只收本 repo 的票，兩邊對帳都是差異 0，沒人發現；之後用票號找看板項目時撞到同號的兩張票才暴露。

- `ticket-ops/scripts/reconcile.py`：看板上有別的 repo 的 Issue 時，在報告加一行 ⚠️ 列出各 repo 張數（不計入差異、不影響退出碼）；新增純函式 `other_repo_issues()` 與測試。

## [1.0.1] - 2026-11-16

起因：lifecycle 4.1.0 把設計文件改成新章節格式（設計見 `docs/superpowers/specs/2026-11-15-lifecycle-split-design.md`，第三批），本 plugin 的共用 references 副本跟著改讀新章節。

**改動**

- `references/` 共用副本（config、shared-preludes、shared-preludes-details、analysis-rigor、consultant-desk、legacy-parity）改讀新章節，舊章節以「（舊範本 §n）」括號別名保留。
- `references/pipeline.md`、`skills/ticket-reply/SKILL.md`：implement 步驟改稱實作前檢查；CR 流程與 TD 留置的章節對照改指新章節。

## [1.0.0] - 2026-11-15

起因：lifecycle 一個 plugin 管太多事（規格、票務、勘察、手冊、發版），要用票務的人得裝整包。設計見 `docs/superpowers/specs/2026-11-15-lifecycle-split-design.md`，第二批「拆 plugin」，tickets 是第一個拆出來的。

- 自 lifecycle 3.0.0 搬入：skills `ticket-ops`、`ticket-create`、`ticket-reply`、`ticket-report`、`triage`；agents `report-writer`、`silent-failure-hunter`；references `pipeline.md`、`report-calendar.md`。叫用名由 `lifecycle:<名稱>` 改為 `tickets:<名稱>`。
- 能單獨安裝，所以帶一份共用 references／scripts 副本（`harness-terms`、`config`、`shared-preludes*`、`consultant-desk` 等核心包，加 `feature-checklist.md`、`feature_checklist.py`）；canonical 在 lifecycle，漂移由 validate 的共用副本檢查擋。
- `scout` 的副本改名 `tickets-scout`（`<plugin>-<原名>` 規則），避免與 lifecycle 的 `lifecycle:scout` 同名混淆；`triage` 帶自己的 second-opinion 副本；`references/pipeline.md` 內的 `scout` 改為 `tickets-scout`。
- 新增 `scripts/test_skill_contracts.py`（自 lifecycle 搬來票務相關的接點契約，另驗 `reconcile.py` 找得到清單解析器）。
