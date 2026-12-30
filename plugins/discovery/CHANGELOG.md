# Changelog

格式：每次改動 `skills/`、`agents/`、`references/`、`templates/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [2.4.6] - 2026-12-30

- fix：同步 `scripts/mux.py`、`scripts/app_layout.py`（agent-ops 0.78.1）：從沒開 Herdr 視窗的機器派工時，worker 會擺進遠端視窗的主 tab，查詢失敗會說明原因。

## [2.4.5] - 2026-12-22

- docs：同步 `references/config.md`，`ticket.project` 新增 Gitea 多看板的 `boards`（tickets 1.15.0）。

## [2.4.4] - 2026-12-22

- 起因是共用流程仍指示自動加裝票務套件。改用專案命令或交付草稿，不推測已同步。

## [2.4.3] - 2026-12-21

- 起因為健檢發現線上會議錄音與逐字稿入口重疊。以整理會議摘要、決議和待辦為 meeting-minutes 的觸發條件。

## [2.4.2] - 2026-12-21

- chore：同步 agent-ops 0.68.0 的 `mux.py`／`app_layout.py`／`herdr_layout.py` 共用副本（Herdr.app spawn／close 後自動重排版面、pane 命名）。

## [2.4.1] - 2026-12-21

- docs：起因是 2026-12-21 三方一致性盤點發現 `dispatch-conventions.md`「執行一律派 agent」與 user 層 `dispatch.md`「小且需要目前 context 的任務自己做」衝突。調整為大量讀寫與多步驟執行派 agent，並標明不覆蓋 user 層判準（四份副本同步）。

## [2.4.0] - 2026-12-16

起因：借鏡外部「多 Agent 協作模式」圖表的第五種（競合與決策），使用者 2026-12-16 裁決不等事故直接做；設計見 `docs/superpowers/specs/2026-12-16-ensemble-design.md`。
- feat：顧問台編制新增「競合（多家各出方案）」，照 agent-ops 的競合模式跑；沒裝 agent-ops 或可用家族不足時退回雙顧問。

## [2.3.0] - 2026-12-15

起因：Orca 裡 `mux.py env` 回 `none`，雙顧問退成 subagent，看不到討論也不能插話（使用者裁決要有 Orca 路徑）。
- feat：`advisor-discussion.md` 新增「Orca 的指令對照」，用看得見的分頁開顧問。

## [2.2.3] - 2026-12-11

起因：tickets 的 Gitea 版規劃操作（使用者 2026-12-11）。
- docs：`references/config.md` 的 `ticket.project`、`ticket.planning` 補 Gitea（共用副本同步）。

## [2.2.2] - 2026-12-10

起因：formwright 的 feature.md／roadmap.md／票三邊同步成本太高（使用者 2026-12-10）。
- docs：`config.md` 加 `ticket.planning`（四份副本同步）。

## [2.2.1] - 2026-12-09

起因：plugin 邊界重整階段三（spec 2026-12-08-plugin-boundary-design）；邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- refactor：`toolkit` 改名 `agent-ops`，本 plugin 的引用一起改（行為不變）。
- refactor：`browser-docs` 改名 `browser`，本 plugin 的引用一起改（行為不變）。
- refactor：`unattended` 搬到 `agent-ops`，本 plugin 的引用一起改。

## [2.2.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [2.1.0] - 2026-12-08

起因：skill 相依檢查第 3 批（spec 2026-12-04-skill-deps-preflight-design）
- feat：`meeting-minutes` 錄音流程改照 transcribe 的相依檢查：Python 套件自動裝，系統工具、驅動與大檔照舊問過才裝；會議已開始時 Python 套件仍直接裝，只先告知安裝耗時、這段不會錄到。

## [2.0.0] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- BREAKING：移除 `discovery-domain-advisor`、`discovery-silent-failure-hunter` 副本；改可選叫用 `lifecycle:domain-advisor`、`tickets:silent-failure-hunter`，沒裝時走 skill 寫明的退路。
- refactor：`meeting-minutes` 的錄音段移到 `references/recording-flow.md`；分流引用改指 `tickets:feedback-triage`。
- refactor：`references/config.md` 鍵表加「擁有者 plugin」「讀取者」兩欄。
- fix：顧問桌所有分支（單點、分流、單顧問、雙顧問）沒裝 lifecycle 時改派 general-purpose＋角色說明（`consultant-desk.md`「角色與退路」），不再跳過。

## [1.4.3] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- fix(meeting-minutes)：transcribe skill 搬到獨立 plugin，對 toolkit 的 transcribe 引用全改為 transcribe plugin 的 `transcribe:transcribe`，「沒裝 toolkit plugin」改「沒裝 transcribe plugin」；退路不變（改請使用者貼文字走 §2B）。description 的「（需 toolkit plugin）」改「（需 transcribe）」，字數反而少 4 字。
- docs：README「可選依賴」的 `toolkit`（錄音轉逐字稿）改為 `transcribe`。
- fix：`references/shared-preludes.md`、`shared-preludes-details.md` 的 PDF 轉檔叫用改為 `doc-convert:pdf-converter`（沒裝時請使用者裝 doc-convert）；`references/graphify-integration.md` 註明 graphify skill 來自 graphify plugin；`references/harness-terms.md` 的 `disabled-skills.py` 改指 governance（各副本同步）。
- docs：`references/config.md` 的跨 plugin 叫用說明改為 PDF 轉檔歸 doc-convert（四份副本同步）。
- docs：`references/config.md` 加 `ticket.gitea.url` 與 Gitea 範例（四份副本同步，隨 tickets 1.7.0）。

## [1.4.2] - 2026-12-08

起因：Windows 繁中環境下 cmd.exe 以 cp950 輸出，Python 3.15 的 UTF-8 mode 解成亂碼，看不出安裝為何失敗（2026-12-08 實測）。
- fix：`scripts/ensure-deps.py` 安裝或檢查失敗的訊息在 Windows 是亂碼：子程序輸出改讀 bytes 後逐行解碼，先試 UTF-8、不是才用 OEM code page（`errors="replace"`），安裝行為不變。

## [1.4.1] - 2026-12-08

起因：第 2 批總審：cli check 寫死 python3 在 Windows 誤判缺件（2026-12-04）。
- fix：`scripts/ensure-deps.py` 的 cli check 以 `python3`／`python` 開頭時改用目前的直譯器（第 2 批總審）。

## [1.4.0] - 2026-12-05

起因：2026-12-05 使用者追問顧問分流的判斷依據，發現顧問只讀 repo，法規、其他系統做法、雲端限制等外部事實出自模型記憶、沒查證，卻能直接定案而不問使用者；formwright 已出現同一系統做法前後互相矛盾的兩次說法。以派工 prompt 補要求後效果良好，改寫進規則。
- feat：`references/consultant-desk.md`（共用副本）：依據標 `repo`／`外部未查證`（最高 Likely）／`外部已查證`；分流新增「查證外部事實」：主線何時查、派誰、屬實／不符／查無各怎麼處理。
- feat：`discovery-domain-advisor` 同步 lifecycle `domain-advisor` 的來源標註與待查證清單。
- 查證路徑：顧問維持唯讀 repo，查證由主線派有網路工具的 agent。理由：顧問讀得到專案內部內容，給網路工具會讓內部內容可能被帶進查詢；整批查一次較省，也抓得到跨題矛盾；代價是主線多一步，且漏做時只剩 ⚠️ 標記提醒。

## [1.3.0] - 2026-12-04

起因：使用者 2026-12-04 回報沒裝 pandoc 時 agent 沒安裝也沒問人、自行改走別的做法；盤點另找到 17 筆「沒檢查或只有文件寫要裝」（C／D）缺陷。設計見 `docs/superpowers/specs/2026-12-04-skill-deps-preflight-design.md`。
- feat：`meeting-minutes` 接上 deps preflight：第一步跑 `scripts/ensure-deps.py`，缺 PyYAML 自動裝進 plugin venv；處置表與禁止自行繞路的規則在 `references/deps-preflight.md`。
- feat：`scripts/config.py` 缺 PyYAML 時，若 plugin venv 存在就用它重跑自己（`scripts/deps_bootstrap.py`）；沒有 venv 照舊退出碼 6。
- fix（發布前總審）：plugin venv 安裝加跨程序鎖、node `auto` 限裝進工作目錄；preflight 須單獨執行並等結果，無人值守的 fallback 不提問。

## [1.2.6] - 2026-12-03

起因：plugharbor #78，Windows 沒裝 PyYAML 時 `config.py` 一載入就丟 ImportError traceback（退出碼 1），呼叫端分不出是什麼問題。
- fix：`scripts/config.py` 缺 PyYAML 不再於載入時崩潰；讀設定時 stderr 印一行安裝指令（用目前的直譯器 `-m pip install pyyaml`），退出碼 6。不用 2：2 會讓呼叫端去問使用者改設定，方向錯。`references/config.md` 補退出碼 6 的處理。

## [1.2.5] - 2026-11-29

起因：同 toolkit 0.43.9。
- fix：app_layout.py 副本同步 toolkit 0.43.9：worker 依建立順序選格、主 pane 最小 1/4。

## [1.2.4] - 2026-11-29

起因：同 toolkit 0.43.7（Herdr.app worker 版面不均）。
- fix：app_layout.py 副本同步 toolkit 0.43.7：worker 改廣度優先對半切，大小平均。

## [1.2.3] - 2026-11-24

起因：同 toolkit 0.38.0（claude-api 派工路由）。
- fix：mux.py 副本同步 toolkit 0.38.0：claude-api pane 以 claude 開並清 key。

## [1.2.2] - 2026-11-23

起因：retrospective 20261123-feedback-plugin-handoff R2。
- fix：同步 toolkit 0.37.0 的 `mux.py` 副本（spawn 自動帶 cwd 的 `.mcp.json` 引用的環境變數給 worker）。

## [1.2.1] - 2026-11-23

起因：plugharbor#70。
- fix：同步 toolkit 0.35.0 的 `mux.py`、`app_layout.py` 副本（本機沒開 Herdr.app 時改擺進遠端機器的視窗；pi turn 0 誤報 blocked；Git Bash 的 `/` 開頭訊息被改寫成路徑）。

## [1.2.0] - 2026-11-19

起因：使用者 2026-11-19 回報 superpowers 腦力激盪、寫計畫時向使用者丟一長串設計題，全都不經 domain 顧問；顧問桌只在 `spec` 蒐證後開，介入太晚，使用者要求設計題先過顧問，顧問決定不了的才問。
- feat：同步 lifecycle 4.3.0 的副本：`agents/discovery-domain-advisor.md`（新增 `mode: triage`）、`references/consultant-desk.md`、`shared-preludes.md`、`config.md`，內容是顧問的設計提問分流（`mode: triage`）與新設定鍵 `advisor.escalate`。

## [1.1.1] - 2026-11-18

起因：Windows 桌機的 Herdr.app 終端跑 `mux.py env` 直接丟 `AttributeError: module 'socket' has no attribute 'AF_UNIX'`（`core_running()`，2026-11-18 重現），Windows 上所有經 mux.py 的派工都不能用。另外 `spawn` 用 `env -u …` 當 argv 前綴（Windows 沒有 `env`），`app_layout.py` import `fcntl`（Windows 沒有）。
- fix：`scripts/mux.py`、`scripts/app_layout.py` 同步 toolkit 0.28.2 的 Windows 支援（副本）。

## [1.1.0] - 2026-11-17

起因：使用者 2026-11-17 轉用 Herdr.app，派工流程在 app 內無法開 worker。

- 同上：`references/advisor-discussion.md`、`consultant-desk.md`、`shared-preludes.md`、`scripts/advisor_last_reply.py` 從 lifecycle 4.2.0 的同名檔依對照表同步（只差 agent 名稱）；新增 `scripts/mux.py`、`scripts/app_layout.py`、`scripts/herdr_layout.py`（版面腳本，與 toolkit `agent-dispatch` 正本位元組相同；顧問 pane 排進主 session 旁；版面不依賴 toolkit，hc 下讀顧問 transcript 需 toolkit 的 SessionStart hook，沒有就改走 subagent 模式）。
- 同上（最終審查）：同步 lifecycle 4.2.0 的 `advisor-discussion.md` 修正（`session` 為 null 最多重試 3 次，缺 hook 改走 subagent 模式）與 `mux.py`、`app_layout.py` 副本更新。
- fix（實機驗收）：`app_layout.py` 副本同步（見 toolkit 0.25.0：spawn 後立刻放置會回 `no running terminal`，改為重試）。
- fix（實機驗收）：`mux.py` 副本同步（見 toolkit 0.25.0：hc send exit 9 改回 blocked）。

## [1.0.1] - 2026-11-16

起因：lifecycle 4.1.0 把設計文件改成新章節格式（設計見 `docs/superpowers/specs/2026-11-15-lifecycle-split-design.md`，第三批），本 plugin 的共用 references 副本跟著改讀新章節。

**改動**

- `references/` 共用副本（config、shared-preludes、shared-preludes-details、analysis-rigor、consultant-desk、legacy-parity）改讀新章節，舊章節以「（舊範本 §n）」括號別名保留。

## [1.0.0] - 2026-11-15

起因：lifecycle 22 個 skill 兩週內實際只用到 7 個；只想要會議記錄的人得裝整包。設計見 `docs/superpowers/specs/2026-11-15-lifecycle-split-design.md`，第二批「拆 plugin」，discovery 是第二個拆出來的（第一個是 tickets）。

- 自 lifecycle 3.0.0 搬入：skills `meeting-minutes`、`interview-prep`、`survey-existing-system`、`prototype-html`；`templates/` 三檔（`interview-outline.md`、`meeting-minutes.md`、`requirement-synthesis.md`）。叫用名由 `lifecycle:<名稱>` 改為 `discovery:<名稱>`。
- 能單獨安裝，所以帶一份共用 references／scripts 副本（`harness-terms`、`config`、`shared-preludes*`、`consultant-desk` 等核心包）；canonical 在 lifecycle，漂移由 validate 的共用副本檢查擋。`meeting-minutes` 的 `second-opinion.md` 以 discovery 為 canonical，tickets 的 `triage` 帶副本。
- 四個 agent 以副本帶入並改名（`<plugin>-<原名>` 規則）：`discovery-scout`（`scout`）、`discovery-domain-advisor`（`domain-advisor`）、`discovery-report-writer`（tickets 的 `report-writer`）、`discovery-silent-failure-hunter`（tickets 的 `silent-failure-hunter`）；skill 內的派發名跟著改。
- 新增 `scripts/test_skill_contracts.py`（自 lifecycle 搬來 `prototype-html`、`interview-prep` 相關的契約）。
