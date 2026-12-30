# Changelog

格式：每次改動 `skills/`、`agents/`、`references/`、`templates/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [1.10.7] - 2026-12-30

- fix：同步 `scripts/mux.py`、`scripts/app_layout.py`（agent-ops 0.78.1）：從沒開 Herdr 視窗的機器派工時，worker 會擺進遠端視窗的主 tab，查詢失敗會說明原因。

## [1.10.6] - 2026-12-28

起因：使用者 2026-12-28 反映除錯用的 Chrome 視窗會打斷工作，也和自己的 Chrome 分不清。
- docs：`operation-manual` 的 chrome-devtools 註冊提示加上 `--headless`，與 browser 0.11.0 的標準一致。

## [1.10.5] - 2026-12-22

- docs：同步 `references/config.md`，`ticket.project` 新增 Gitea 多看板的 `boards`（tickets 1.15.0）。

## [1.10.4] - 2026-12-22

- 起因是單包做手冊仍會查 browser 的安裝紀錄。改用本包安全規則，票務改為明確選用。

## [1.10.3] - 2026-12-21

- chore：同步 agent-ops 0.68.0 的 `mux.py`／`app_layout.py`／`herdr_layout.py` 共用副本（Herdr.app spawn／close 後自動重排版面、pane 命名）。

## [1.10.2] - 2026-12-21

- docs：起因是 2026-12-21 三方一致性盤點發現 `dispatch-conventions.md`「執行一律派 agent」與 user 層 `dispatch.md`「小且需要目前 context 的任務自己做」衝突。調整為大量讀寫與多步驟執行派 agent，並標明不覆蓋 user 層判準（四份副本同步）。

## [1.10.1] - 2026-12-16

- fix：起因是手冊輸出權限說明矛盾及 PDF 建置出現未關檔警告。限寫指定路徑，改用 pathlib 自動關檔。

## [1.10.0] - 2026-12-16

起因：借鏡外部「多 Agent 協作模式」圖表的第五種（競合與決策），使用者 2026-12-16 裁決不等事故直接做；設計見 `docs/superpowers/specs/2026-12-16-ensemble-design.md`。
- feat：顧問台編制新增「競合（多家各出方案）」，照 agent-ops 的競合模式跑；沒裝 agent-ops 或可用家族不足時退回雙顧問。

## [1.9.0] - 2026-12-15

起因：Orca 裡 `mux.py env` 回 `none`，雙顧問退成 subagent，看不到討論也不能插話（使用者裁決要有 Orca 路徑）。
- feat：`advisor-discussion.md` 新增「Orca 的指令對照」，用看得見的分頁開顧問。

## [1.8.3] - 2026-12-11

起因：tickets 的 Gitea 版規劃操作（使用者 2026-12-11）。
- docs：`references/config.md` 的 `ticket.project`、`ticket.planning` 補 Gitea（共用副本同步）。

## [1.8.2] - 2026-12-10

起因：formwright 的 feature.md／roadmap.md／票三邊同步成本太高（使用者 2026-12-10）。
- docs：`config.md` 加 `ticket.planning`（四份副本同步）。

## [1.8.1] - 2026-12-09

起因：plugin 邊界重整階段三（spec 2026-12-08-plugin-boundary-design）；邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- refactor：`toolkit` 改名 `agent-ops`，本 plugin 的引用一起改（行為不變）。
- refactor：`browser-docs` 改名 `browser`，本 plugin 的引用一起改（行為不變）。
- refactor：`unattended` 搬到 `agent-ops`，本 plugin 的引用一起改。
- fix：`operation-manual` 找 browser 安裝路徑時優先比對 `browser@plugharbor`（與 lifecycle 的 `qa-verify` 同一段）。

## [1.8.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [1.7.0] - 2026-12-08

起因：skill 相依檢查第 3 批（spec 2026-12-04-skill-deps-preflight-design）
- feat：`operation-manual`、`demo-video` 接上相依檢查（`deps.json`、`scripts/ensure-deps.py`）。Python 套件自動裝進 plugin venv，不再裝進系統或使用者的 Python；Chrome、node、pandoc、ffmpeg、uv 一律問過才裝（舊腳本會直接 `brew install`）。
- feat：移除兩支 `ensure-tools.sh`；demo-video 的工作目錄套件與 gitignore 提示改為 `prepare-workdir.sh`。
- fix：`build-manual-pdf.py`、`check-deck-overflow.py` 缺套件時改用 plugin venv 重跑，缺件提示不再建議 `pip install`。

## [1.6.6] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- refactor：`operation-manual` 的 S4 做法與事故敘事移到 `references/`。
- refactor：`manual-explorer` 的唯讀與按鍵規則以 `browser-docs` 的 `safety.md` 為準，保留最小內嵌版本；瀏覽器收尾的 debug port 與 profile 名改成啟動時用的值。
- fix：`manual-explorer` 改指 `safety.md` §5 例外 3，拿掉「兩邊不同時照本檔」。
- refactor：`references/config.md` 鍵表加「擁有者 plugin」「讀取者」兩欄。
- fix：顧問桌所有分支（單點、分流、單顧問、雙顧問）沒裝 lifecycle 時改派 general-purpose＋角色說明（`consultant-desk.md`「角色與退路」），不再跳過。
- fix：`operation-manual` 找 `safety.md` 改讀安裝紀錄的 `installPath`，不取快取最高版號。

## [1.6.5] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- fix：`references/shared-preludes.md`、`shared-preludes-details.md` 的 PDF 轉檔叫用改為 `doc-convert:pdf-converter`（沒裝時請使用者裝 doc-convert）；`references/graphify-integration.md` 註明 graphify skill 來自 graphify plugin；`references/harness-terms.md` 的 `disabled-skills.py` 改指 governance（各副本同步）。
- docs：`references/config.md` 的跨 plugin 叫用說明改為 PDF 轉檔歸 doc-convert（四份副本同步）。
- docs：`references/config.md` 加 `ticket.gitea.url` 與 Gitea 範例（四份副本同步，隨 tickets 1.7.0）。

## [1.6.4] - 2026-12-08

起因：缺 pandoc 時 agent 自行繞路（2026-12-04），盤點出的第 2 批相依。
- chore：`scripts/annotate.py` 同步 browser-docs：缺 Pillow 時若 delivery 的 plugin venv 有就用它重跑；沒有 venv 照舊報缺 PIL。

## [1.6.3] - 2026-12-06

起因：1.6.2 的 manual_brand 讀 config.py 的 stderr，Windows 上子程序以 cp950 輸出、父程序以 UTF-8 解碼失敗（stderr 為 None），沒設品牌時整個手冊產線改成報錯（msi 實測抓到）。
- fix(manual_brand)：子程序指定 `PYTHONIOENCODING=utf-8`，解碼加 `errors="replace"`。

## [1.6.2] - 2026-12-06

起因：plugharbor#84，msi（Windows）上 `test_brand_read_from_config` 失敗，追出沒裝 PyYAML 時手冊品牌被靜默丟掉。
- fix(manual_brand)：`config.py` 退出碼 6（沒裝 PyYAML）、3（舊檔名）等不再當成「沒設定品牌」；只有退出碼 2 且非格式錯誤（缺檔、缺鍵）才回空字串，其餘一行說明後中止，避免寫出沒有品牌的手冊。
- fix(tests)：`bash -n` 在 Windows 改用 Git for Windows 的 bash.exe（裸 bash 會叫到 WSL；git 在 cmd 或 mingw64\bin 都找得到，找到 git 卻無 bash 直接失敗）；需要 PyYAML 的品牌讀設定測試在沒裝時 skip；`load_module` 補 sys.path，從 repo 根目錄跑也不會在裝了 markdown 時 import 失敗。
- test：新增退出碼 6 與格式錯誤要大聲失敗、缺設定仍回空字串三項。

## [1.6.1] - 2026-12-06

起因：同 plugharbor#83，審查發現 Windows 的 x bit 檢查讀 git index，安裝快取不是 git repo 會失敗。
- fix(tests)：拆成語法與可執行兩項；Windows 且不在 plugharbor repo 內時 skip 後者並寫明原因。

## [1.6.0] - 2026-12-05

起因：2026-12-05 使用者追問顧問分流的判斷依據，發現顧問只讀 repo，法規、其他系統做法、雲端限制等外部事實出自模型記憶、沒查證，卻能直接定案而不問使用者；formwright 已出現同一系統做法前後互相矛盾的兩次說法。以派工 prompt 補要求後效果良好，改寫進規則。
- feat：`references/consultant-desk.md`（共用副本）：依據標 `repo`／`外部未查證`（最高 Likely）／`外部已查證`；分流新增「查證外部事實」：主線何時查、派誰、屬實／不符／查無各怎麼處理。
- 查證路徑：顧問維持唯讀 repo，查證由主線派有網路工具的 agent。理由：顧問讀得到專案內部內容，給網路工具會讓內部內容可能被帶進查詢；整批查一次較省，也抓得到跨題矛盾；代價是主線多一步，且漏做時只剩 ⚠️ 標記提醒。

## [1.5.0] - 2026-12-04

起因：外洩黑名單 `.leak-denylist` 只能放 repo 根目錄；換機器或重新 clone 時漏放，該機的外洩掃描靜默失效（曾發生在一台機器上）。
- feat(operation-manual)：`test_manual_brand.py` 的品牌外洩測試改用同一個查找順序（`$LEAK_DENYLIST`、`~/.config/plugharbor/leak-denylist`、repo 根目錄、主 checkout 根目錄）；都找不到時照舊略過該項，略過訊息列出上述位置。產品行為不變。

## [1.4.0] - 2026-12-04

起因：使用者 2026-12-04 回報沒裝 pandoc 時 agent 沒安裝也沒問人、自行改走別的做法；盤點另找到 17 筆「沒檢查或只有文件寫要裝」（C／D）缺陷。設計見 `docs/superpowers/specs/2026-12-04-skill-deps-preflight-design.md`。
- feat：`scripts/config.py` 缺 PyYAML 時，若 plugin venv 存在就用它重跑自己（`scripts/deps_bootstrap.py`）；沒有 venv 照舊退出碼 6。

## [1.3.8] - 2026-12-03

起因：plugharbor #78，Windows 沒裝 PyYAML 時 `config.py` 一載入就丟 ImportError traceback（退出碼 1），呼叫端分不出是什麼問題。
- fix：`scripts/config.py` 缺 PyYAML 不再於載入時崩潰；讀設定時 stderr 印一行安裝指令（用目前的直譯器 `-m pip install pyyaml`），退出碼 6。不用 2：2 會讓呼叫端去問使用者改設定，方向錯。`references/config.md` 補退出碼 6 的處理。

## [1.3.7] - 2026-12-03

起因：Windows 11（Git Bash、沒開開發人員模式）照 CI 跑完整測試有多支失敗。根因：Windows 的 `kill('SIGINT')` 等於直接終止；NTFS 沒有可執行位元。
- test：demo-video 兩個 SIGINT case 在 Windows 跳過；test_manual_brand 在 Windows 看 git index 的 mode。產品行為不變。

## [1.3.6] - 2026-11-29

起因：同 toolkit 0.43.9。
- fix：app_layout.py 副本同步 toolkit 0.43.9：worker 依建立順序選格、主 pane 最小 1/4。

## [1.3.5] - 2026-11-29

起因：同 toolkit 0.43.7（Herdr.app worker 版面不均）。
- fix：app_layout.py 副本同步 toolkit 0.43.7：worker 改廣度優先對半切，大小平均。

## [1.3.4] - 2026-11-24

起因：同 toolkit 0.38.0（claude-api 派工路由）。
- fix：mux.py 副本同步 toolkit 0.38.0：claude-api pane 以 claude 開並清 key。

## [1.3.3] - 2026-11-23

起因：retrospective 20261123-feedback-plugin-handoff R2。
- fix：同步 toolkit 0.37.0 的 `mux.py` 副本（spawn 自動帶 cwd 的 `.mcp.json` 引用的環境變數給 worker）。

## [1.3.2] - 2026-11-23

起因：plugharbor#70。
- fix：同步 toolkit 0.35.0 的 `mux.py`、`app_layout.py` 副本（本機沒開 Herdr.app 時改擺進遠端機器的視窗；pi turn 0 誤報 blocked；Git Bash 的 `/` 開頭訊息被改寫成路徑）。

## [1.3.1] - 2026-11-23

起因：issue #67——CI 的 `skills/demo-video/scripts/env.test.mjs`「killSync：行程 exit 時同步收掉 server 並刪鎖檔（I1）」間歇失敗（`alive` 為 true）。CPU 滿載的 runner 上實測 150 次失敗 8 次：`killSync` 只同步送出 SIGTERM，行程何時消失由 OS 排程決定，測試卻在父行程結束後立刻檢查。
- test(demo-video)：`skills/demo-video/scripts/env.test.mjs` 該案例改為輪詢到 server 消失（上限 3 秒）才斷言；被測的 `lib/env.mjs` 行為不變。

## [1.3.0] - 2026-11-19

起因：使用者 2026-11-19 回報 superpowers 腦力激盪、寫計畫時向使用者丟一長串設計題，全都不經 domain 顧問；顧問桌只在 `spec` 蒐證後開，介入太晚，使用者要求設計題先過顧問，顧問決定不了的才問。
- feat：同步 lifecycle 4.3.0 的副本：`references/consultant-desk.md`、`shared-preludes.md`、`config.md`，內容是顧問的設計提問分流（`mode: triage`）與新設定鍵 `advisor.escalate`。

## [1.2.2] - 2026-11-18

- fix(skills): `operation-manual` 的 MCP 註冊提示改為 `--isolated --redact-network-headers`，和 browser-docs 0.3.6 的標準註冊一致。起因：2026-11-04 公司 workspace 跑 qa-sweep 時，`get_network_request` 把真的 `Authorization: Bearer` 原樣印進 agent 輸出；2026-11-18 用 chrome-devtools-mcp 1.13.0 實測，加這個旗標後 request／response headers 改由白名單遮罩，回應內文不遮。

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

起因：demo-video 第一次實戰（兩支影片）的摩擦集中在起站與重置、選擇器試錯、操作超時三處。設計見 `docs/superpowers/specs/2026-11-16-demo-video-optimization-design.md`。

- 錄影環境配方 `video/env.mjs`：引擎自動 build、reset、自選空埠、驗證聽埠的程序是自己起的才算就緒、只關自己的程序（POSIX 用 process group）；新增 `env-check` 指令；預設目錄由 `.tmp/demo-video/` 改為進版控的 `video/`；`ensure-tools.sh` 檢查 gitignore；有配方時先拿鎖再配音，同一支影片同時 build 第二個直接被拒；引擎崩潰或收到 SIGHUP 也會收掉 detached 的 server 與鎖檔。
- 新增 `dry-run`（不配音不錄影，印每段語音估計與操作秒數；失敗印可互動元素清單）與配音快取（`video/.tts-cache/`；`--base` 模式在 `video/<名稱>/.tts-cache/`）。
- 操作員新增 `a.upload`、`a.select`、`a.as`；每段可寫 `expect`；contact sheet 改抓操作完成那一刻；`base` 改為選填。
- 回報分開寫成片長度與製作時間；配音來源與授權寫進 MP4 metadata，未確認授權時提醒對外發布前要確認。
- 範例 `examples/leave-request` 的 `run.sh` 改為 `examples/env.mjs`＋`serve.mjs`；SKILL 與 references 同步更新。

## [1.0.1] - 2026-11-16

起因：lifecycle 4.1.0 把設計文件改成新章節格式（設計見 `docs/superpowers/specs/2026-11-15-lifecycle-split-design.md`，第三批），本 plugin 的共用 references 副本跟著改讀新章節。

**改動**

- `references/` 共用副本（config、shared-preludes、shared-preludes-details、analysis-rigor、consultant-desk、legacy-parity）改讀新章節，舊章節以「（舊範本 §n）」括號別名保留。

## [1.0.0] - 2026-11-15

起因：lifecycle 22 個 skill 兩週內實際只用到 7 個；只想要操作手冊或示範影片的人得裝整包。設計見 `docs/superpowers/specs/2026-11-15-lifecycle-split-design.md`，第二批「拆 plugin」，delivery 是第三個拆出來的（tickets、discovery 之後）。

- 自 lifecycle 3.0.0 搬入：skills `operation-manual`、`demo-video`；agents `manual-explorer`、`manual-reviewer`、`manual-writer`；references `annotate-spec.md`、`anonymize-before-capture.md`；scripts `annotate.py`、`anonymize-page.js`、`build-deck.sh`、`build-manual-docx.sh`、`build-manual-pdf.py`、`check-deck-overflow.py`、`check-inventory-rects.py`、`ensure-tools.sh`、`make-docx-reference.py`、`manual_brand.py`、`manual-print.css`、`manual-reference.docx`、`prep-docx-cover.py`、`text-image-ratio.py` 與 `test_manual_brand.py`、`test_check_inventory_rects.py`。叫用名由 `lifecycle:<名稱>` 改為 `delivery:<名稱>`。
- 能單獨安裝，所以帶一份共用 references／scripts 副本（`harness-terms`、`config`、`shared-preludes*`、`consultant-desk` 等核心包）；canonical 在 lifecycle，漂移由 validate 的共用副本檢查擋。
- `annotate-spec.md`、`anonymize-before-capture.md`、`annotate.py`、`anonymize-page.js` 的 canonical 改為 delivery，browser-docs 的副本照舊。
