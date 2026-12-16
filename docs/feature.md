# 功能清單

總計：完成 53／共 71（另有 3 項決定不做）；進行中 1、已規劃 5、構想 12；待確認 0 項。更新於 2026-12-10。

## workspace：unattended（自動駕駛） #8

完成 6／共 9。

- [x] 空檔判準：長工作丟背景時依序挑計畫文件、無共用檔的另一個 worktree、同批檔案照順序，帳本記「空檔：」；實作只跑相關測試，完整套件只在閘門跑一次（workspace 1.11.0；只做過 `claude -p` 情境測試，未在真實自動駕駛驗證） #9
- [x] 自動排線：lifecycle `--open` 的可開工分「主線」（第一個未完成段）與「可平行」（往後幾段內有 spec、沒被 ⛔ 擋的段），並抓出列序與 ⛔ 矛盾；roadmap 列序只是偏好、硬依賴寫 ⛔；autopilot 每段收尾與丟長工作時重排「主線＋最多 1 條平行線」（平行線過共用檔判準），把排線表寫進累積報告並推播後直接開工（起因：產品化 session 使用者問了 13 次「還有什麼可以先做」，工具只給第一段；使用者 2026-11-14 裁決三題；lifecycle 2.5.0、workspace 1.13.0） #10
- [x] 功能清單改名 `docs/feature.md`：lifecycle 腳本預設讀新名、找不到退回舊名；plugharbor、Formwright、xiaoxiao 一起改名（使用者 2026-11-14 要求；lifecycle 2.7.0） #11
- [x] 三條線與測試鎖：排線改成主線＋最多 2 條平行線，共用檔（含同檔不同段落）照順序；重測試一律經 `test-lock.sh` 排隊；已各自審查的段可共用一次閘門（起因：產品化 session (c) 回報同時跑 3 條線、重測試撞期多跑一倍；使用者 2026-11-14 裁決兩題；workspace 1.16.0） #12
- [x] 合批：相鄰、同一份 spec、改同批檔案的段合成一批，一個 worktree、每段各自 commit，閘門、審查、合併只走一次；roadmap 同一列多個段號＝使用者指定一起做，autopilot 也可自己合並寫進排線表；上限 3 段或約 800 行先到先停；一段卡住就 revert 該段 commit、其餘重跑閘門後合併，卡住的段放回排程並寫待決（起因：產品化 session 每段固定花 50 分鐘～2 小時跑閘門；a2d4、a2d5 已同 commit 上線；使用者 2026-11-14 裁決三題；lifecycle 2.6.0、workspace 1.14.0） #13
- [x] 速度規則：設計夠細就不另寫計畫、整段一次審查一次 CI、審查不跑測試、修正交回原實作者；空檔來源擴大到待辦檔與 roadmap 近期段的前置；兩條交付線加工具線；即時修正（插單）規則取代「刻意沒做」；授權 repo 清單取代「其他 repo 一律不動」，工具 repo 發版與採用分開；CI 證據沿用條件；試行三段量測（起因：某專案一段約 2200 行後端工作在自動駕駛下花約 5 小時；workspace 1.19.0、lifecycle 4.2.1） #58
- [ ] 💡 已合併的主控裁決事後被使用者推翻時的重做方式（當插入單元馬上做，或寫回 roadmap 排隊）；等事故再補 #14
- [ ] 💡 暫停後逐題問完待決，是否自動恢復自動駕駛（目前只認「繼續自動駕駛」）；等事故再補 #15
- [ ] 💡 context 門檻在段中途觸發、卻換不了 session（hc 後端沒裝 toolkit）時不停下等人，照 `backend: none` 繼續並在帳本記「略過」；目前無事故 #77

## toolkit：agent-dispatch #16

完成 8／共 8。

- [x] 腳本一律用 skill 的 Base directory：agent-dispatch 寫明不要 ls／glob 外掛快取（起因：2026-11-12～14 產品化 session 壓縮後自己 glob 到快取舊版 0.9.3，沒用 Claude Code 自動附上的 skill 路徑） #17
- [x] 每個 session 自己換新：壓縮後 hook 提示「任務未完、停在沒有背景工作的點才換，完成就不換」；在 herdr 內使用者在場先問一次，同意或無人值守就照 handoff 寫交接檔後自己 `/clear`、`/reload-plugins`、接回；不在 herdr 內建議打 `/handoff`（使用者 2026-11-14 裁決；toolkit 0.23.0） #18
- [x] 版本落後提醒：壓縮後 compact-context hook 比對本 session 載入的 toolkit 版本與已安裝版本，落後就提醒告一段落時換新 session（起因：產品化 session 開 9 天一直跑 toolkit 0.13.0，漏了 8 版修正；使用者 2026-11-14 裁決，取代原「壓縮後重新叫用 skill」——Claude Code 壓縮後已自動附上用過的 skill） #19
- [x] 自動駕駛每段收尾自動換新 session：在 herdr 內背景啟動 `self-rotate.sh`，等自己閒置後 `/clear`、`/reload-plugins`、送「繼續自動駕駛」照帳本接回；有 subagent／背景工作／平行線在跑就這次不換（使用者 2026-11-14 裁決自己換、每段都換；workspace 1.15.0） #20
- [x] 自動駕駛 context 超過 200K 也在下一個 commit 邊界換新 session，主控用 `worker_ctx.py` 自己讀 usage（使用者 2026-11-26 裁決 200K 起步、驗過再降；workspace 2.2.0） #91
- [x] 工具故障不靜默降級：`route.mjs reviewer` 回 `crossFamily: false` 才算湊不到別家；腳本報錯或輸出不是 JSON 算工具故障，用正確路徑重試一次，仍失敗就繼續跑、報告標紅並推播（使用者 2026-11-14 裁決；toolkit 0.22.0、workspace 1.12.0） #21
- [x] 無人值守 worker 不卡在提問：無人值守派出的 worker 帶「沒人在場」標記（環境變數，傳不進 herdr pane 就改標記檔），ask-question-guard 擋下 AskUserQuestion，叫它照「（推薦）」做並把題目與選擇寫進結果檔的「主控裁決待確認」；不可逆操作照舊停下（起因：2026-11-08 worker 卡在選擇題，主控臨時寫自動按 Enter 腳本；使用者 2026-11-14 裁決） #22
- [x] ask.mjs 封鎖到期時間改印本地時間並標時區（起因：UTC 無標記，主控誤判封鎖已過） #23

## toolkit：Session 塔台（2026-11-15 規劃） #24

完成 1／共 3。

同一專案多個 session 互相看不到，造成重工與合併衝突；起飛申報、飛行追蹤、進 main 前核對、下機釋放。設計見 `docs/superpowers/specs/2026-11-15-session-tower-design.md`。

- [x] 單機塔台（段 T1）：`tower.py` 登記表、起飛提醒、改動追蹤、進 main 前硬擋（只 Claude Code）、feature.md 核對、unattended 可選接入（使用者 2026-11-15 裁決 11 項） #25
- [ ] 💡 第二階段（段 T2）：跨機器跨人（票的 in-progress／git ref 同步）與 git pre-commit／pre-push 硬擋 #26
- [ ] 📋 塔台看板：本機網頁即時看各機器、各專案的 session／worker／航班／工作卡（純看、科技感、淺深自動主題、遠端經 Herdr 抓）。設計見 `docs/superpowers/specs/2026-12-16-tower-board-design.md`（使用者 2026-12-16 核准）

## toolkit：Session 團隊（2026-12-07 規劃） #92

完成 3／共 4。

跨 repo 的多個 session 互相不知道誰負責什麼，使用者要當傳話筒、追進度、防撞檔。做法是把擁有權綁在工作卡上，session 靠租約持有卡；有事要轉交時自動路由給持有者，持有者不在線就開 pane 接手（全自動、權限完整，使用者 2026-12-07 裁決）。設計見 `docs/superpowers/specs/2026-12-07-session-team-design.md`。

- [x] M1 名冊與工作卡：卡、roster、claim 與租約、board、SessionStart 一行摘要、塔台加 `card` 欄位、skill 雛形（toolkit 0.49.0） #93
- [x] M2 路由與喚醒：route、deliver、send／wake、防失控上限、帳本、推播；xdispatch 廢掉改走 team；規則同步（toolkit 0.50.0） #94
- [ ] 📋 M3 討論串與範圍提示（段 M3）：threads、UserPromptSubmit 與 PostToolUse 提示（使用者 2026-12-07 決定先用 M1、M2 一陣子，依帳本與回饋再定） #95
- [x] M2 延後的小問題：wake 的結果檔改成收尾訊號檔讓 stop-guard 生效；`deliver --no-wake` 對空缺卡記 `queued`；`do_wake` 鎖內重判成 send 補齊 message／notify 與帳本（toolkit 0.50.2；真 hook 實測 2026-12-07 已過：續約、stale 拒搶、被接手提示、`/clear` 接續、開場摘要） #96

## lifecycle：ticket skill 雙軌示範（2026-11-14 規劃） #27

完成 5／共 7。

ticket skill 的 GitHub 後端從沒實測過；拿專案雙軌並行驗證：repo 的 roadmap／feature／todo 為準，GitHub Issues＋Projects 跟著同步，對不上就是 skill 的 bug。段→父票、feature 項目→子票（清單行附 `#n`）、todo→`todo` label 票；外部回饋先開 issue 走 triage。設計見 `docs/superpowers/specs/2026-11-14-ticket-dual-track-design.md`。

- [x] ticket-ops 送出前外洩檢查（lifecycle 2.8.0，標題一併檢查 2.12.1）：建票、留言、改描述前用 `.leak-denylist` 掃內文，命中就停（兩個示範 repo 都公開） #28
- [x] ticket-ops 同步 GitHub Projects：建票自動加進看板，改階段同時改「狀態」欄位（使用者 2026-11-14 裁決；lifecycle 2.12.0，私有看板 #1 實測） #29
- [x] lifecycle 改清單同步票（lifecycle 2.9.0；對帳腳本 reconcile.py 2.10.0）：任何流程改 feature.md／todo.md（新增、改標記、換節、刪除）都同步建票或改階段，行尾附 `#n` #30
- [x] 查 GitHub 原生 sub-issue 與 blocked-by 能否取代內文慣例：都能用，已改為原生、內文慣例降為退路（lifecycle 2.11.0） #31
- [ ] 🚧 第一階段（段 D1）：plugharbor、xiaoxiao 現有項目全部補開（完成的關閉）、跑兩週；過關條件：7 個操作加看板同步各實跑且讀回一致、各階段數量最後連續 5 天差異 0、外洩掃描 0、第二份週報對得上、發現的 bug 都處理（使用者 2026-11-14 裁決）。11/30 未判定；12/08 判不過關：plugharbor 11/19 起新項目沒開票、自編票號與回饋票／PR 撞號，差異最高 41；當天補開 #91～#116 歸零，再觀察 5 天（使用者 2026-12-08 裁決） #32
- [ ] 📋 第二階段（段 D2）：條件達成後擴到 Formwright，補驗 `tickets:qa-sweep` 與大量票的報表 ⛔ 等：D1 #33
- [x] ticket-ops 建票後加看板偶發「Content already exists in this project」，改查既有 item 再設 Status，不當失敗（tickets 1.7.2；11/16 xiaoxiao #19、12/08 plugharbor #109 各一次，疑為看板內建 auto-add 先加入） #117

## lifecycle：簡化與拆分（2026-11-15 規劃） #34

完成 3／共 3。

單人專案實際順手的流程靠 superpowers＋workspace＋toolkit，lifecycle 只用到清單腳本；改成 superpowers 當工程核心、lifecycle 只管做之前與做之後，拿掉四份文件規格鏈，拆出 tickets／discovery／delivery。團隊有裝、沒裝 superpowers 產物同格式。設計見 `docs/superpowers/specs/2026-11-15-lifecycle-split-design.md`。

- [x] 第一批「先刪」（段 L1）：拿掉規格鏈與連帶 skill（spec-chain、explore、consolidate-docs、write-doc、dev-feedback）、agent、範本與 `scale`；install-project 不再停用 superpowers；qa-verify 改讀規格 §2.3 驗收案例；ticket-create 拿掉角色子票；勘察檔每個功能一份（使用者 2026-11-15 裁決；lifecycle 3.0.0） #35
- [x] 第二批「再拆」（段 L2）：tickets、discovery、delivery 三個新 plugin，只搬不改行為；共用 agent 副本改名＋同步測試；有票務設定的專案安裝時自動補裝 tickets（lifecycle major） #7
- [x] 第三批「最後接」（段 L3）：專案層 AGENTS.md 標準段落（`--shared` 寫入、含計畫審查與精簡驗收格式）、implement 薄入口＋同格式退路、spec-check 縮成實作前檢查、after.md 只留驗收對照與回填、user 層 superpowers.md 改寫 #36

## 借鏡 agentrun（Parcha-ai/agentrun，2026-11-13 評估） #37

完成 0／共 4。

- [ ] 💡 auto-memory 寫入前程式檢查：秘密樣式、隱藏字元、與既有記憶本文完全重複、索引行數上限、從網頁／貼上內容學來的規則不收；等事故再做 #38
- [ ] 💡 常改的 skill（unattended、agent-dispatch）附 eval 案例，改動後跑一次量效果（可接 `claude plugin eval`；範本參考 dotnet/skills 的 `tests/<plugin>/<skill>/eval.yaml`＋評分腳本、有無 skill 對照、觸發率）；等事故再做 #39
- [ ] 💡 agent-dispatch `bg.mjs wait` 為「待決」回專用 exit code（agentrun 用 8），呼叫端不必讀結果檔第一行；現行 herdr 事故已修，等事故再做 #40
- [ ] 💡 agent-mesh-check 比對各家模型清單（`agy models`、`pi --list-models`）與 `routing.json`，有新型號或已下架就提醒；codex、agy、pi 的模型 ID 寫死不會跟新版，claude 用別名不受影響；等第一次派到過時模型再做 #64

## 借鏡 dotnet/skills（2026-11-13 評估）

完成 0／共 1。

- [-] .NET 工具鏈（MSBuild、測試、診斷、升級、EF 查詢最佳化）不在 plugharbor 自寫——理由：需要時在專案層裝 dotnet/skills 對應 plugin，backend／database 只管架構與慣例（使用者 2026-11-15 確認） #41

## workspace：project-setup（專案 AI 設定補裝） #42

完成 1／共 1。

- [x] 只從 Claude Code 叫用，替四個 CLI 在專案層補裝：plugharbor → 網路純 skill → 自寫 AGENTS.md＋缺口 skill；設計見 `docs/superpowers/specs/2026-11-13-project-setup-design.md`（workspace 1.10.0；agy 載入未驗證） #43

## delivery：demo-video 優化（2026-11-16 規劃） #46

完成 4／共 6。

第一次實戰（dynamic-fields-design 兩支影片）的摩擦集中在起站／重置、選擇器試錯、操作超時。設計見 `docs/superpowers/specs/2026-11-16-demo-video-optimization-design.md`。

- [x] 錄影環境配方 `video/env.mjs`：引擎自動 reset、自選空埠、驗 PID 才算就緒、只關自己的程序；`env-check` 指令；預設目錄改 `video/` 進版控 #47
- [x] `dry-run`（不配音不錄影、失敗印可互動元素）與配音快取；不做 `--from segN`（理由見設計 §2） #48
- [x] 操作員 `a.upload`、`a.select`、`a.as`（換人）；每段 `expect`；contact sheet 改抓操作完成那一刻 #49
- [x] 審稿附語音估計與操作秒數表；回報分開寫成片長度與製作時間；配音授權寫進 MP4 metadata、專案層 `tts.licensed` 只問一次 #50
- [ ] 📋 實機回歸：在 formwright 用新版重做 design-by-tasks（規格 §5.2，待使用者跑與試聽） #51
- [ ] 💡 1.1.x 小修：killSync 結束後從 activeKills 移除；build 的鎖延到 verify 後才放；授權文案與「配方宣告 custom 但腳本沒自帶 tts」的標記對齊；frameErr／SIGHUP 補測試；缺 `ps` 時給明確訊息 #52

## toolkit：派工層支援 Herdr.app（2026-11-17 規劃） #56

完成 1／共 1。

- [x] 共用轉接腳本 `mux.py` 同時支援 Herdr.app（hc）與 herdr TUI：worker 切在主 session 旁、四種 CLI 缺狀態回報就補、setup 與 user 層規則一併改（使用者 2026-11-17 裁決；設計 `docs/superpowers/specs/2026-11-17-herdr-core-mux-design.md`、計畫 `docs/superpowers/plans/2026-11-17-herdr-core-mux.md`）（2026-11-17 Herdr.app 五情境與 TUI 回歸實機驗收通過） #57

## 借鏡 wugelis UML 建模 skill（2026-11-18 評估） #53

完成 0／共 1。

來源：wugelis/Custom_Agent_Lab6 的 SKILLS_發展說明.md（Use Case → Sequence → Class 三步建模鏈）。

- [ ] 💡 spec 範本（lean-template）加選填的「互動流程」節：Mermaid Sequence 圖，participant 只能用需求裡出現的名詞、不憑空新增；等有專案真的要建模再做 #54
- [-] 不收三個 UML 建模 skill 與「Actor 對 Use Case 對 Aggregate Root」對應——理由：skill 只寫了排版、方法論沒寫進去；SRP 的角色不等於 UML Actor；聚合由一致性邊界決定；可取的部分 cqrs 與 consultant-desk 已涵蓋（使用者 2026-11-18 確認） #55

## toolkit：agent 暫存生命週期（2026-11-19 規劃） #97

完成 2／共 2。

起因：某 workspace 盤點出 agent 暫存約 9.3 GB 無聲累積。設計見 `docs/superpowers/specs/2026-11-19-agent-scratch-lifecycle-design.md`。

- [x] `scratch-ledger.py`：建立時標記（hook 記 session、agent 補用途與期限）、結束時記帳、開場用一題複選提議刪過期的、每週或磁碟吃緊時提議全區掃描；本身不刪檔（使用者 2026-11-19 裁決四段組合與五題參數；toolkit 0.32.0） #98
- [x] `workspace:tmp-scratch` 寫明 workspace 的 hook 會依 scratch-ledger 提示補用途與期限，與帳本規則對齊（暫存 hook 於邊界重整階段一搬進 workspace） #99

## 借鏡 Vercel web-design-guidelines skill（2026-11-23 評估） #65

完成 0／共 1。

來源：vercel-labs/agent-skills 的 web-design-guidelines（規則本體 vercel-labs/web-interface-guidelines，16 類約 90 條、每條一行、鎖 commit＋SHA-256）。不裝原版：當時與 `ui-ux:auditing-ui` 及已移除的舊 UI 知識庫 skill 觸發重疊。

- [ ] 💡 `ui-ux:auditing-ui` 的 checklist.md 補「web 程式碼層」段：挑約 10 條可 grep 的（icon button `aria-label`、`:focus-visible`、`prefers-reduced-motion`、不用 `transition: all`、`color-scheme`、不禁 zoom／paste、不用 `<div onClick>`）；英文排版與 React 專用條不收；等第一次審查漏掉這類問題再做 #66

## toolkit：Herdr.app 多 CLI 對等驗證（2026-11-23） #69

完成 5／共 5。

起因：Windows 的 Herdr.app 開 pane 驗 codex／agy／pi 與 Claude Code 對等。已修：agy hook 改用 Git bin/sh.exe（setup）、guard 支援 agy 與 pi（toolkit 0.34.0）、git guard 擋下 `-C`／`-c` 繞過（0.34.1）。

- [x] `mux.py`：本機沒開 Herdr.app、由另一台的視窗遠端顯示（Mac 看 Windows）時，經 `hc exec --on` 擺進那邊的主 tab，不再跳窗；pi turn 0 的 `send` 誤報 blocked、Git Bash 把 `/clear` 改寫成路徑一併修（toolkit 0.35.0；2026-11-23 Windows＋Mac 視窗實機驗收） #70
- [x] pi 載入 superpowers skills：`setup/install.sh` 把 superpowers 的 git 來源（obra/superpowers，tag v7.0.2）加進 pi packages（2026-11-23 pi pane 實機驗收） #71
- [x] codex／agy／pi 讀得到 Claude 的 auto-memory 索引（只讀注入）：toolkit `memory-context.py` SessionStart hook＋`pi/memory.ts`；寫入不做（使用者 2026-11-23 裁決；toolkit 0.36.0；Windows 實機 agy、pi 通過；Codex 於 0.36.2 修好逾時後通過） #72
- [x] Windows 上 Codex 跑 toolkit plugin hook 一律 5 秒逾時：Codex 以會載入 profile 的 `powershell -Command` 並行跑 hook。`run-py.sh` 在 Windows 省掉 python 試跑、timeout 5→15／10→20（toolkit 0.36.2；並行 6 支 5.49→3.81 秒，2026-11-23 Codex 實機注入記憶、toolkit hook 不再逾時） #74
- [x] `install.sh --check-projects` 在 Windows 報「找不到 plugin」：python 輸出 CRLF，最後一個 plugin 名帶 CR 字元，改為剝掉；測試假清單改用原生路徑（2026-11-23 `setup/tests/install.sh` 全過） #73

## 借鏡 Harness Engineering 圖卡（2026-12-03 評估） #100

完成 2／共 4。

- [x] `validate.py` 錯誤訊息附修法：22 條只說哪裡不一致的訊息補上括號修法（commit dfa21f7） #101
- [x] lifecycle `cleanup-audit`：清理盤點五類＋每類守衛建議，只盤點不改碼（起因：formwright 試跑 16 項、試修 3 項都一次過；lifecycle 4.4.0） #102
- [ ] 📋 `cleanup-audit`「找得準」檢討：formwright 其餘 12 張清理票（#214～#226）處理完後算有效率，未達 80% 就修 skill #103
- [ ] 📋 通用守衛做法抽進 `cleanup-audit` 的 references：formwright #226 實作驗證後再抽 #104
- [-] 功能清單改 JSON — 不做：清單是給人讀的，`[x]` 已要求合併且驗收，沒有被 agent 改壞的事故 #105

## skill 相依檢查與自動安裝（2026-12-04 規劃） #106

完成 4／共 4。設計：`docs/superpowers/specs/2026-12-04-skill-deps-preflight-design.md`；盤點：同目錄 `-inventory.md`。起因：缺 pandoc 時 agent 自行繞路（2026-12-04），盤點 17 筆沒檢查或只寫在文件。

- [x] 第 1 批：`deps.json`＋共用 `ensure-deps.py`＋validate.py 守衛，先接 PyYAML（4 份 config.py、10 個 skill；ticket-ops 選配 gh） #107
- [x] 第 2 批：補 17 筆沒檢查／只寫在文件的相依（numpy、gh／glab、dotnet、Pillow；ui-ux 舊知識庫 skill 缺腳本改為刪除引用；pandoc、whisper 模型延到第 3 批） #108
- [x] 第 3 批（段 P3）：收編 delivery `ensure-tools.sh`（delivery `operation-manual` 一併接上）、transcribe `doctor`、pdf-converter 安裝與 graphify，改 transcribe／meeting-minutes「問過才裝」；第 2 批延後：whisper 模型、`make-docx-reference.py` 的 pandoc、pdf-converter 整體改走 ensure-deps #109（PR #120）
- [x] 第 4 批（段 P4）：漏宣告守衛對全部 skill 開啟；開啟前先修守衛誤報（註解與 URL 被當 import、Node 內建無 `node:` 前綴、Python 3.9／3.12 標準庫差異、rglob 掃進 node_modules、winreg／msvcrt／ps／taskkill／cygpath 誤報） #110（PR #121）

## setup/home 改為選配（2026-12-04） #111

完成 1／共 1。

- [x] `install.sh` 預設不裝作者個人規則（`setup/home`），`--with-home` 才裝並留標記；Codex／agy／pi 副本同；`CLAUDE.md` 與 repo 一致的舊機器自動補標記 #112

## plugin 邊界重整：通用／專案／個人三層（2026-12-08 規劃） #113

完成 3／共 3。

設計：`docs/superpowers/specs/2026-12-08-plugin-boundary-design.md`；健檢：`docs/audits/2026-12-08-plugin-boundary/`。起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08）。

- [x] 階段一：通用層可獨立安裝——拆出 guardrails、session-style、governance、transcribe、doc-convert、graphify；暫存 hook 搬 workspace、implement-gate 搬 lifecycle；移除 ui-ux 的舊知識庫 skill；tickets 加 Gitea 後端；Mac／Windows 四個 CLI 實測後 push — PR #85 合併；Mac、Windows 兩台的 Claude、agy、Codex、pi 實測模型觸發 `git add -A` 被擋（pi 在 Windows 經 #86／PR #90 修正）；AC-03 實際載入日誌未另驗 #114
- [x] 階段二（段 B2）：專案層收斂——工程 agent 搬 backend、cleanup-audit 搬 workspace、qa-sweep 搬 tickets、triage 拆分、技術棧附錄可由專案指定、設定鍵擁有者表與檢查 #115
- [x] 階段三（段 B3）：個人層改名——toolkit 改名 agent-ops、unattended／project-setup 搬入、刪 agent-orchestration、browser-docs 改名 browser #116（PR #122）

## 瀏覽器工具分工：先偵測再依情境選（2026-12-09 規劃）

完成 1／共 1。

設計：`docs/superpowers/specs/2026-12-09-browser-tool-selection-design.md`。起因：使用者要把 Playwright 納進來、依情境選 chrome-devtools／Playwright／Claude in Chrome（2026-12-09）。

- [x] 驗收／e2e 改用 Playwright MCP 並以 codegen 產 spec（qa-verify 三個 agent、live-drive e2e 模式）、browser-doctor 偵測兩個 MCP 與退路、runtime-debug 拿掉登入頁改用 Claude in Chrome；產 spec 加帳密與個資機械檢查、刪除類不收 spec — 本機 e2e（AC-3、AC-4、live-drive）通過；同名 spec 覆寫詢問未實機觸發

## tickets：跨平台的專案規劃操作（2026-12-10 規劃） #126

完成 2／共 3。

設計：`docs/superpowers/specs/2026-12-10-tickets-planning-ops-design.md`。起因：Formwright 的 feature.md／roadmap.md／票三邊同步成本太高，使用者決定票務系統當唯一來源，且 GitHub、GitLab、Gitea、Azure DevOps 行為一致（2026-12-10）。

- [x] 契約加 kind、area、rank、`set_area`、`rank_move`、`next`、`reconcile --board-only`，四平台對應與退回做法寫進 contract；只實作 GitHub（第一步排序 spike）（tickets 1.10.0） #127
- [x] 叫用端跟上：unattended 自動駕駛取段、tower 警告、feature-checklist、commit 檢查在有 `ticket.planning` 時改走票；`setup/home` 裡的 `rules/superpowers.md` 改成可選（agent-ops 0.54.0） #128
- [ ] 💡 GitLab、Gitea、Azure DevOps 實作新操作（有專案要用時） #129

## agent-ops：usage-report（用量統計） #130

設計：`docs/superpowers/specs/2026-12-10-usage-report-design.md`；計畫：`docs/superpowers/plans/2026-12-10-usage-report.md`。起因：使用者要看訂閱額度花在哪（2026-12-10）。

- [x] 本機解析 claude／codex／agy／pi 紀錄，產出 1d／7d／30d 的 HTML 報表＋文字解讀；token 主要量不含 cache 讀取（使用者裁決）；agy 解碼試過無 token，只計 step（agent-ops 0.55.0） #131
