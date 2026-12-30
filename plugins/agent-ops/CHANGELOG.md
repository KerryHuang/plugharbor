# Changelog

格式：每次改動 `hooks/`、`guards/`、`skills/`、`agents/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.78.1] - 2026-12-30

起因：2026-12-30 從 Windows 派出四個 worker，都在使用者的 Herdr 跳成獨立小視窗。Windows 沒開視窗，改到已連線的 Mac 找主 tab；但 Mac 的 core 執行指令時 PATH 沒有 `~/.local/bin`，找不到 `herdr-app`，`mux.py` 把它當成「沒有視窗」，也沒有提示。
- fix(agent-dispatch)：`mux.py`、`app_layout.py` 在遠端找不到 `herdr-app` 時，改用那台的 `~/.local/bin/herdr-app`。
- fix(agent-dispatch)：遠端視窗查詢失敗不再當成沒開視窗。`spawn` 回 `hint` 並在 stderr 警告，`env` 回 `window_error`。
- test：兩支腳本各補「PATH 找不到時改用完整路徑」與「其他失敗照實回報」，在 Windows 也會跑。

## [0.78.0] - 2026-12-29

- feat(unattended)：無人值守派實作改成能開 pane 就開 pane，開不了或專案指定才用背景 worker；選層只以 agent-dispatch 第 5 節為準。起因：本 skill 寫「實作一律派背景」，與 agent-dispatch 第 5 節及使用者的派工規則矛盾，自動駕駛派出的 worker 都看不見，使用者問「為什麼沒開 pane」才發現。
  - 派第一個 worker 前要先確認能不能開 pane（開場提示或實跑 `mux.py env`）並把結果記進帳本；退回背景時當下告訴使用者原因。
  - 代價：pane 額度用完不會自動改派，由主控封鎖後改派下一個候選；pane 也沒有背景 worker 的推送防線，prompt 要寫明不 push。
  - 專案要維持舊行為，在 `.plugharbor/unattended.md`「單元流程」寫「派工層：背景」。
- fix(hooks)：主 session 在 Orca 時，自動駕駛的不閒置檢查查得到開在 Herdr.app 的 worker；原本查詢沒指定後端，一律當成查不到而放行。起因：0.78.0 的跨家族審查。
- fix(unattended、agent-dispatch)：缺 `herdr` 指令時的提示不再引導到「不能開 pane」的做法；有 Herdr.app 時照常開，以 `mux.py env` 為準。

## [0.77.0] - 2026-12-28

- feat(hooks)：`herdr-tab-title.py` 寫分頁名稱時，前面加上 terminal 代號（例如「t14x 登入頁修正」）；舊名稱在該對話下一次回合結束時補上，手動命名的分頁不動。起因：工具與回報都用代號指稱對話（「t14x 沒記住」），但畫面上看不到代號，使用者找不到是哪個視窗。

## [0.76.0] - 2026-12-28

- feat(agent-dispatch)：主 session 在 Orca 時，本機長任務改為一律開在 Herdr.app；沒裝 Herdr、派到別台、或無人值守時 Herdr 沒開才用 Orca worker。起因：使用者 12-17 已定「長時間工作用 Herdr」，但選層規則看主 session 在哪，從 Orca 派出的長任務仍留在 Orca，任務散在兩個視窗。
  - `mux.py spawn` 從 Herdr 外面呼叫（`MUX_BACKEND=hc`、沒有 `HC_TERMINAL_ID`）時，worker 自己開一個新 tab 並還原焦點；原本會變成看不見的背景 worker。
  - `send --wait` 放背景執行，worker 一停就叫醒 Orca 的主 session。

## [0.75.2] - 2026-12-28

- fix(agent-dispatch)：pi 候選改用 Claude 5.6：top 級 `claude-opus-5-5` → `claude-opus-5-6`，standard 級 `claude-sonnet-5-5` → `claude-sonnet-5-6`（都走 claude-bridge，思考等級不變）。起因：重跑 `/model-guide` 發現 pi 停在 5.5 只因本機 pi 太舊；升級後清單已收錄 5.6，與 5.5 同價，也和 claude 候選的別名指向一致。
  - 需要 pi 1.11.0 以上（實測組合：pi 1.12.0＋pi-claude-bridge 0.13.4）；更舊的 pi 沒有這兩個型號，派到 pi 會失敗，先升級。

## [0.75.1] - 2026-12-28

- agent-dispatch：cheap 級的 Codex 候選由 `gpt-6.2-sol`／low 改為 `gpt-6-luna`／medium。起因：首次跑 `/model-guide` 逐一評估 14 個候選，發現 cheap 級用的是日常主力型號；Luna 的官方定位是專注、高量的任務，API 牌價為 Sol 的 1/20，思考等級提高一級以補能力差距。已實際呼叫成功。其餘 13 個候選維持。
- fix(model-guide)：報告在手機寬度下，表格裡的型號不再逐字斷行。
- fix(model-guide)：依跨家族總審補強。起因：審查指出手填的實測紀錄能跳過實際呼叫、CLI 改用別的模型回答仍可能算成功。
  - `apply` 當場再實測，不採信檔案裡的紀錄；改完整份比對，和預期不符就不寫入。同級的 `claude` 與 `claude-api` 要一起通過才套用。
  - 任何 CLI 回報的型號不符、答案只出現在診斷訊息，都算失敗。
  - 驗證補上：整家清單、模型、推薦缺失、結構損毀、重複評估、換 provider。

## [0.75.0] - 2026-12-28

- feat(model-guide)：新增 `/model-guide`，查清各家 AI 現役模型、產 HTML 報告並校正派工表。起因：派工表型號靠人工核對，agy 改名後舊 ID 直接失敗、12-22 又補換 Helium，每次都重查各家模型，查完也沒有可比較的紀錄。
  - 資料由 agent 查官方頁填寫，腳本擋下缺來源、漏列本機模型、漏評估派工候選、用了叫不動型號的資料。
  - 派工建議要實際呼叫成功才套用，只換同一家候選的型號與等級，不動各家順序；停在開好 PR，不自行合併。
  - 設 `disable-model-invocation`，不增加常駐 context。
- test(agent-dispatch)：agy 型號改由 `routing.json` 取得，換型號不必再改測試；等級仍要和 ID 結尾一致。

## [0.74.1] - 2026-12-28

- fix(hooks)：`autopilot.py` 不再把一般對話登記成自動駕駛。起因：2026-12-24 一個互動 session 接手 /clear 過的終端，前代自動駕駛的看門狗把喚醒訊息送進來，訊息含「自動駕駛」就把它登記了；之後 4 天反覆被要求換手、對別班的帳本。
  - /clear 後，使用者在同一終端送的第一則訊息不是接回短句，就撤掉前代的看門狗；沒有任何訊息（換新沒接上）照舊喚醒。
  - 只讀帳本的指令帶 `2>/dev/null`、或把結果寫到別處，不再算「寫入帳本」；改看轉向、`tee`、`sed -i` 的目標，路徑放在 shell 變數也認得。

## [0.74.0] - 2026-12-24

- feat(tower)：撞檔（land-check 11）改成「使用者確認後放行」。起因：#76 兩班互改同一檔、#63 無人值守航班撞檔，使用者確認後仍無法落地。0.41.0 已讓 `override --kind collision` 生效，但 agent 填個理由就能自己放行、一次放行之後所有撞檔、紀錄沒寫誰確認，擋下訊息也沒告訴使用者怎麼放行。
  - `override --kind collision` 必填 `--flight`（對方航班）與 `--confirmed-by`（確認的使用者），只放行指定航班；`AGENT_DISPATCH_UNATTENDED=1` 時拒絕。確認者、時間、航班寫進航班檔與 `log.jsonl`。
  - `tower-landing.py` 對放行指令回 ask（Bash 與 PowerShell）；撞檔一律先擋下並附放行指令，取代原本有人在場時直接詢問、按了不留紀錄的做法。
  - 舊格式的 collision override（沒有對象與確認者）不再有效，要重新確認。
  - unattended：同一主控、換過 session 的航班不再由 agent 自行放行，改記待決等使用者。
- fix(tower)：`override --kind` 只收 `scope`、`collision`；以前打錯字會被記下卻沒有作用。

## [0.73.0] - 2026-12-22

- feat(team)：使用者在場的主 session 發起的喚醒，不受每日上限與同卡冷卻限制、也不計次；worker、pr-bot 等服務、等待服務與無人值守航班照舊，`max_live_panes` 不豁免。起因：單日 8 次額度有 7 次被測試與開發卡用掉，使用者在場要派的工作只能排隊。
- fix(team)：`card new --vacant` 建出的卡可以用 `card update` 寫各節（沒人持有過才行）。起因：SKILL 要求寫好職責再 `deliver`，實際回 `not_holder`。
- fix(team)：存活查不到的 pane 仍算活著，但 `limit` 原因與看板標出幾個查不到。起因：一次 `deliver` 回報 6 個 pane 活著、看板同時顯示 0；現行版本重現不出來，先讓下次看得出來。
- docs(team、handoff)：同一件工作換 session 走 `handoff`，不走 `deliver`／`wake`。起因：自我續做被喚醒上限擋住，回頭叫使用者開 pane。
- fix(handoff)：`self-rotate.sh` 加 `--check`，啟動前確認找得到自己的終端；腳本開頭也查，找不到立刻失敗。起因：Codex session 沿用已關閉終端的代號，回報「已交接」後腳本才失敗，16 分鐘後使用者才發現。

## [0.71.0] - 2026-12-22

- 起因是project-setup 要求改用 Claude 且會連帶改其他工具。改成三端先唯讀盤點，只做指定的設定工作。

## [0.70.3] - 2026-12-22

- fix：agy 派工三個等級由 Gemini 4 Hydrogen 改為 Gemini Helium。起因：2026-12-22 核對各家新模型，`agy models` 已列出 Helium，路由表仍寫舊型號；claude 用別名、codex 已於 0.66.3 更新，不需改。`high` 已實測可呼叫；`medium`、`low` 因 agy 週額度用盡，尚未實測。

## [0.70.2] - 2026-12-22

- fix：unattended 的修正輪改成「修整類，不只修反例」：每條必修交回規則、整類測試、同類位置清單，核對與複審缺一樣即判「未關閉」。規則只寫在 SKILL.md 第 4 步，`speed-rules.md` 刪掉重複段落、`dispatch.md` 指過去。起因：Formwright 流程回顧（2026-12-22），第 2 輪以後 28 項審查必修中，12 項是上一輪修正引入的新缺陷、11 項是只修一半（只修審查舉的那一個反例）。

## [0.70.1] - 2026-12-22

- chore：塔台測試與文件裡的真實機器名換成假名 `office-pc`。起因：2026-12-22 塔台改版收尾時發現公開 repo 的測試、設計文件與本檔多處出現使用者的公司機器名；已加入本機外洩黑名單，之後 validate 會擋。

## [0.70.0] - 2026-12-22

- feat：塔台看板改版。起因：使用者回饋塔台分頁看不出重點、多數人只有一台機器。
  - 塔台分頁改為「要你處理」清單（撞檔→等你回覆→卡住→失聯）加運行／閒置／完成（24h）三欄，單機不顯示機器。
  - 看板內可回覆終端（讀畫面、送字、按鍵）與收掉失聯航班，防護為 token＋Origin＋Host 檢查＋固定動作白名單。
  - 新增 `tower.py release-lost`，只收掉確實失聯的航班；`tower.py landed` 記錄 `landed_at`。
  - `/api/state` 的 `kpi` 改為 `view`（`kpi` 移除）。
  - 修正輪：hc 回報 `blocked` 的終端判為等你回覆、巢狀子終端等你回覆也進要你處理；`/api/send` 以 `--` 隔開文字，開頭為 `-` 的回覆不再被當成選項；看板回覆與收掉失聯的邊角（確認進行中誤點、回應缺欄位、收合時背景輪詢、送出後清空輸入框）。
  - 修正輪：寫或刪航班檔的指令與心跳 hook 一律在跨程序鎖（`tower/flights/.lock`）內做「讀→判定→寫或刪」，`release-lost` 不會刪掉剛恢復心跳的航班、同一 worktree 不會重複起飛；航班檔缺欄位、型別錯或 `id` 與檔名不符一律拒絕（exit 3）。
  - 修正輪：`view` 的終端項目帶 `reply`（只有跑 AI app 的終端為真）、卡片帶 `worktree`；父終端等你回覆時，它的其他跑 AI app 的子終端提升為獨立卡進運行／閒置欄，不再從看板消失。一般 shell 子終端不提升，但一般 shell 底下跑 AI app 的子終端照樣列出；工作卡的持有者終端在塔台分頁上沒有列時，「跳到終端」改為「複製 attach」。
  - 修正輪：`/api/send`、`/api/keys` 只接受最近一次狀態裡跑 AI app 的終端（否則 409），`/api/release` 只接受快照中航班來源的（機器, repo）；狀態組裝失敗時清掉這份依據，動作端點回 409；`/api/screen` 需 token；回應禁止被嵌入（clickjacking）；重複的敏感 header、`Transfer-Encoding`、body 不足長度、超長 `Content-Length`、過深 JSON 一律 400；`/api/release` 的 repo 必須是絕對路徑。
  - 修正輪：看板只對可回覆的終端顯示回覆鈕；事件離開「等你回覆」後面板保留草稿但停用送出，撞檔彈窗裡的回覆面板也隨每輪狀態停用；非同步回覆完成不再搶焦點；回覆面板移除時一併清掉輪詢計時器；恢復點卡複製 attach 指令或 worktree 路徑。
  - 修正輪：`/api/state` 的組裝與快照發布共用同一把鎖，並行請求不會把舊的回覆授權寫回；`takeoff` 取得航班鎖後才蓋起飛與心跳時間。

## [0.69.7] - 2026-12-22

- fix：handoff 的 preflight 在 Windows、macOS 上必回「缺選用相依」（exit 12）。起因：2026-12-22 Windows 跑 handoff，preflight 報缺 Linux 專用的 `notify-send`，agent 每次都要自己判斷可忽略；macOS 同理缺 `powershell.exe`、`notify-send`。deps.json 沒有平台欄位，平台專屬工具在別的平台必然缺。改為不宣告這兩項（腳本本來就先 `command -v` 才用）：`powershell.exe` 列入 validate 的系統內建白名單，`move-session.sh` 的 `notify-send` 列入逐檔豁免。

## [0.69.6] - 2026-12-22

- fix：Windows 上背景程序一直彈主控台視窗（起因：跑 hooks 測試時視窗不斷一閃即關，單跑 `autopilot.sh` 量到 29 個）。
  - 自動駕駛看門狗改用 `CREATE_NO_WINDOW` 取代 `DETACHED_PROCESS`：沒有主控台的父行程，每開一個子程序 Windows 就配一個新視窗。
  - `clis.mjs` 取 API key 的 `execSync` 加 `windowsHide`（背景派工的監督程序沒有主控台）。

## [0.69.5] - 2026-12-22

- fix：自動駕駛換手失敗的兩個根因。起因：issue 143、144（formwright 回顧報告 20261216-autopilot-rotation）。
  - 143：沒設 API key 來源時，unattended 不再退到 Agent subagent，照樣派訂閱的背景 worker（狀態落檔、換新後可接回），免得「還有 subagent 在跑」擋住換新。`dispatch.md` 刪「沒設 API key 來源」退回項，SKILL.md 第 2 步同步。
  - 144：換新腳本改送「繼續自動駕駛 <帳本路徑>」；autopilot hook 認得帶路徑的接回句，有多份未結案帳本卻沒帶路徑（或路徑不是帳本）時擋下該則訊息（`UserPromptSubmit` exit 2）並發系統通知。`autopilot.md` 原本「有多份就問使用者」的文字規則改為由 hook 擋下。`hooks/tests/autopilot.sh` 加放行與擋下案例。

## [0.69.4] - 2026-12-21

- fix：handoff 的 self-rotate 誤報「失敗：/clear」（issue 145）。起因：formwright 12-10～12-11 連續 3 次 /clear 已生效仍通知失敗；SessionStart hook 記下新 session id 比 /clear 晚幾秒，腳本只等 D 秒就重送 /clear，打進新 session 後 3 次都沒看到 id 換掉而判失敗。改成每次重送前先多等 `ROTATE_SID_WAIT`（預設 15 秒）看 session id 換了沒；仍以 session id 判斷、不看畫面。新增 `slowid` 測試情境。

## [0.69.3] - 2026-12-21

- fix：tower `test_board` 的 `test_bad_entry_records_error_and_others_still_fetched` 偶發「等不到」。起因：2026-12-21 跑 `run-tests.sh` 失敗一次；home-pc 記下錯誤後，0.01 秒後的下一輪重抓成功就把 `error` 清掉，機器忙時測試來不及看到。改成讓這次重抓卡到測試結束；board.py 本身沒問題。

## [0.69.2] - 2026-12-21

- 修正等待登記逾時後仍可能釋放工作卡。起因是慢速喚醒讓同輪後續工作沿用舊時間，現在每件工作都重新取時，登記端也會鎖定確認或取消接管。
- 只依同一次等待與派工的紀錄判斷重試，明確啟動失敗才重試，缺少終端紀錄時仍暫停。派工期間心跳容許喚醒耗時，接管失敗的警示保留一天。

## [0.69.1] - 2026-12-21

- 修正一次性終端被列為常駐服務。塔台依 `--hc-services` 指定的啟動清單篩選，按機器與名稱比對。
- 修正已完成的終端占用卡名，導致補喚醒連續失敗。新終端名稱加入當次喚醒代號，原終端保留。

## [0.69.0] - 2026-12-21

- feat：塔台新增「等外部」、持久化接管、證據檢查、逾時派工、重啟補查及通知佇列。起因是後續驗證只記在空缺卡的文字，關掉原對話後看不出誰負責、何時再查。

## [0.68.3] - 2026-12-21

- 修正 Codex 恢復 session 後沿用失效的終端 ID，導致 Herdr.app 只在背景啟動 worker。找不到原主 pane 時，改用 Codex thread ID 比對本機視窗，只有唯一符合時才放置或重排 pane。

## [0.68.2] - 2026-12-21

- fix：`handoff` 的 `move-session.sh` 在 macOS 會中止：`"$DST（…"` 在 bash 3.2（sh）下把全形括號的位元組當成變數名，`set -u` 報 unbound variable，複製完對話檔後就停，不送接回指令。改成 `${DST}`。起因：2026-12-21 本機跑測試時 4 個案例失敗；Linux CI 測不到。validate 另加檢查，擋下 shell 腳本中 `$VAR` 緊接非 ASCII 字元的寫法。

## [0.68.1] - 2026-12-21

- fix：`handoff` 拿掉 `disable-model-invocation`，agent 才能自己叫用來自我輪替。起因：2026-12-21 輪替提醒（session-style `rotation.py`，#151 起）要 agent「執行 agent-ops:handoff」，Skill 工具卻回「只能由使用者叫用、不得以其他方式模仿」，自我輪替整個失效。這個旗標是 2026-10-30 搬進 toolkit 時帶來的（當時 handoff 只印接續句），2026-11-14 加入 self-rotate 時沒拿掉；當時壓縮提醒給的是 SKILL.md 路徑、agent 讀檔照做，碰巧繞過，#151 改成用 skill 名稱叫用後才露出來。常駐 context：description 從此進 skill 清單（62 字），換法是把 description 從 66 字縮到 62 字；有事故佐證。
- docs：起因同 session-style 0.3.0（session 名稱狀態後綴）。`handoff` 手動接回路徑的回報第 1 行改成「已交接：<交接檔絕對路徑>」，讓 session 結束時名稱加「（已交接）」；自動路徑本來就回報這句。

## [0.68.0] - 2026-12-21

- feat：Herdr.app（hc 後端）spawn／close 後自動重排版面並命名 pane。起因是 2026-12-21 關掉 worker 後剩下的格子吃掉空位，主 pane 只剩 1/4；且 2026-11 搬到 Herdr.app 時漏了 TUI 的「★」主標題規範。
  - `app_layout.py` 新增 `relayout`（主 pane 不在 `ls` 第一格就 `pane.swap`；三格以上 close 後 `pane.resize` 拉寬 320px；兩格各半不 resize）與 `name`（主「★ <tab 名>」、worker「↳ <主名稱> › <worker 名>」）；swap 後 tab 名稱被換掉會 `tab.rename` 改回。
  - `mux.py` hc 後端 spawn 後 relayout（不拉寬）＋命名、close 後 relayout（等格子從 `ls` 消失，遠端視窗走 `HERDR_APP_ON`）；TUI 後端 close 後重跑 `herdr_layout.py`，worker 標題同格式（`herdr_layout.py` 重排時補上 ↳）。
  - 限制：app 讀不到 pane 標題與尺寸，命名每次覆寫成同一個值、拉寬採固定步距。

## [0.67.0] - 2026-12-21

- feat：新增派工者端 Stop hook `dispatcher-stop-guard.py`。起因是 2026-12-21 派工者開的 pane worker 做完後停下發問，派工者照「不擅自關 worker」沒關、只寫進交接檔，`/clear` 後無人追蹤。
  - `HC_TERMINAL_ID` 有設時，`hc ls --json` 列出 parent 是自己、live、status 為 done／idle 的 worker；最後一則回覆沒提到其 address 或 name 就擋一次，要求關掉或用 AskUserQuestion 交給使用者。
  - `stop_hook_active` 放行；`hc` 不存在、逾時、解析失敗一律放行。

## [0.66.3] - 2026-12-21

- agent-dispatch：盤點派工時發現 Codex 三級都指定上一代的 GPT-6.1 Sol。規劃、架構與關鍵審查（top）改用 GPT-6.3 Astra，standard 與 cheap 的 Codex 候選改用 GPT-6.2 Sol。候選順序與推理等級維持不變。

## [0.66.2] - 2026-12-21

- docs：起因是 2026-12-21 三方（Gemini／Claude／Codex）一致性盤點發現三處規則與範本落差。
  - `unattended` 停下條件補「或審查必修修兩次仍未關閉」，與 `autopilot.md` 對齊。
  - `handoff` 範本補「驗收狀態」一節並於「下一步」加註待使用者決定項，與 `handoff-protocol.md` 對齊。
  - `agent-dispatch` 明定 `ask.mjs --reviewer` exit 0 不代表「跨家族條件達成」或「內容可合併」，並將「結果檔存在」收斂為「交件訊號」（完成仍看內容與驗收證據）。

## [0.66.1] - 2026-12-18

- 起因：12/11 的 session 結束後沒釋放航班，同一個 worktree 的其他 session 每次工具呼叫都替它續心跳，殭屍航班在看板上 flying／lost 來回跳了 6 天。修正：塔台心跳與改動追蹤只認登記航班的 session（代管航班除外）；takeoff 遇到別的 session 的航班時提示 release 後重新登記。

## [0.66.0] - 2026-12-18

- 新增：`handoff` 附 `move-session.sh`，把目前對話搬到別的專案目錄全自動做完（等本回合結束 → `/exit` → 複製 jsonl 與 `<sid>/` → 同一個 pane `cd` 後 `claude --resume`）。只在 herdr／Herdr.app／Orca 內可用；驗證沒過不送 `/exit`，目標目錄未信任時不替使用者回答。
- 起因：2026-12-18 在 personal/products 開的 session clone 了 DatabaseDescriptionApp，要搬過去；照原流程要使用者自己 `/exit`、手動複製檔案再 `cd`＋`--resume`，使用者要求自動化。

## [0.65.0] - 2026-12-17

- 起因：office-pc 用 hc 終端常駐跑 PR 盯場（pr-watch），塔台看板的排程分頁看不到它是否還活著。
- 塔台看板排程分頁新增來源「hc 常駐服務」：本機 `hc ls --all` 列出所有機器有名字、非 agent 的終端，含 24 小時內結束的；同機器同名只留最新，被 kill 顯示「已停止」，非 0 結束算失敗並計入分頁徽章。
- 排程表格加「機器」欄。hc 在背景每 5 秒讀一次，離線的遠端不會拖慢看板。

## [0.64.0] - 2026-12-17

- 起因：Codex 輪替時不支援 Claude 的重載指令，且新對話選單會詢問 worktree。改用原目錄清空、畫面與 session ID 驗證，接續句只送一次。

## [0.63.0] - 2026-12-17

- 新增：塔台看板新增唯讀「排程」分頁，列本機 launchd（`com.plugharbor.*`）與 Orca automations 的規則、下次／上次執行與結果；失敗與逾期排前面並標在分頁鈕。Orca 背景每 30 秒抓一次，未連線時只在分頁內標示、不影響其他分頁。
- launchd 的上次執行只認有內容的 stdout log：實機發現工作沒輸出時 launchd 不更新 log 檔，用 stderr 的修改時間會誤判逾期。
- 起因：使用者 2026-12-17 要在看板看本機背景定期跑的排程（launchd、Orca）。

## [0.62.0] - 2026-12-17

- 新增：塔台看板新增唯讀「工作卡」分頁（Kanban 四欄、點卡看全文、跨機器、跳到終端、鍵盤可操作）。
- 起因：使用者 2026-12-17 要以工作為主軸鳥瞰並看卡的內文。

## [0.61.4] - 2026-12-17

- 修正：`team.py` 的 `route`、`deliver`、`wake` 在認不出 session 身分的終端也能用（例：PR 盯場服務跑在一般終端）。持卡類指令照舊要身分。
- 起因：2026-12-17 PR 盯場喚醒補驗，服務在非 Orca／Herdr 終端呼叫 `deliver` 回 exit 2，事項沒寫進收件匣、沒喚醒，只發了 toast。

## [0.61.3] - 2026-12-17

- 修正：塔台落地 hook 解析指令前先拿掉 shell 重導向（`2>&1`、`>檔`、`2>/dev/null`、`< 檔` 等），引號內的字串不動。原本重導向被當成 git 參數：預設分支上同步遠端預設分支被誤擋；反向的 `git push origin 2>&1`、`git checkout <分支> 2>&1 && git commit` 則漏核對。
- 起因：2026-12-17 主 checkout 上 `git rebase --autostash origin/main 2>&1 | tail -3` 被 deny，拒絕訊息叫人重跑同一個 rebase，照做仍一直被擋。

## [0.61.2] - 2026-12-17

- 修正：塔台看板抓遠端快照時，`python` 執行失敗就改用 `python3` 再試，macOS 當遠端機器也抓得到航班與卡。
- 起因：2026-12-17 在 Windows 開看板，Mac 那欄顯示「版本不符或未裝」，實查是 Mac 沒有 `python` 指令。

## [0.61.1] - 2026-12-17

- 修正：塔台看板的計畫進度只掛在有航班的列；沒航班的終端列與工作卡列不再顯示所在 worktree 的計畫進度。
- 起因：2026-12-17 實測遠端看板，同一個 main checkout 的九個主控 session 全都顯示同一份計畫的「0/113」，實際只有一個在跑。

## [0.61.0] - 2026-12-16

- 新增：塔台看板（`board.py`），本次先建立 Herdr 終端、session 對照、計畫進度與本機快照（航班、撞檔、工作卡）資料來源。
- 新增：塔台看板的合併規則與總覽（終端、航班、工作卡配對，專案排序與六格計數）。
- 新增：看板的本機唯讀 server（只聽 127.0.0.1）、`--snapshot` 快照指令與遠端機器背景輪詢。
- 新增：塔台看板網頁（`board.html`，server 的 `/`）：總覽六格、機器／專案／worktree 分區、三主題、點列複製指令。
- 文件：tower SKILL.md 新增「看板」小節與子指令速查，plugin README 補一句；遠端機器要裝同版才顯示航班與卡。
- 起因：使用者 2026-12-16 要離開後回來一眼看全局。

## [0.60.2] - 2026-12-16

- fix：起因是 Codex 將 SessionEnd 的 15 秒上限縮為 3 秒並警告，改為明訂 3 秒。補上派工必需的 Node 預檢與 Windows Python 選擇。

## [0.60.1] - 2026-12-16

- fix：起因是一份非 UTF-8 或正規表示式重複次數溢位的 guard 會中斷整批載入。只略過壞檔並記錄警告，回歸測試確認其餘 deny、ask 與放行結果。

## [0.60.0] - 2026-12-16

起因：借鏡外部「多 Agent 協作模式」圖表的第五種（競合與決策），使用者 2026-12-16 裁決不等事故直接做；設計見 `docs/superpowers/specs/2026-12-16-ensemble-design.md`。
- feat：agent-dispatch 新增「競合」模式與 `scripts/ensemble.mjs`：每個模型家族各派一家獨立出方案（失敗缺席不改派），機械匿名後交新的唯讀 session 照評分標準評比；評分標準先給使用者確認，無人值守照擬稿跑並列進待決。

## [0.59.4] - 2026-12-15

起因：實測自動駕駛做完整個 roadmap、帳本已記「模式結束」後，看門狗 3 分鐘後照樣喚醒，白跑一個回合。
- fix(unattended)：帳本最後一行寫了「模式結束」就不起看門狗。

## [0.59.3] - 2026-12-15

起因：實測路由表便宜級（`claude` `haiku`／`low`）用 `orca orchestration worker-start` 開 worker 直接回 `invalid_argument`。
- docs(agent-dispatch)：Orca 開 haiku 不帶 `--effort`；新增 `docs/orca-herdr-test-matrix.md`。

## [0.59.2] - 2026-12-15

起因：實測 Orca 喚醒的分頁停在「允許外部 CLAUDE.md import」對話框，`team deliver` 仍回報已接手，事項沒人做也沒人知道。
- fix(team)：Orca 喚醒後確認分頁走到輸入框，沒有就回 `prompt_sent: false` 與請使用者處理的 `hint`。

## [0.59.1] - 2026-12-15

起因：實測 Orca 1.4.310，分頁停在 AskUserQuestion 或啟動對話框時 `orca terminal wait` 回的是 `timeout` 而不是 blocked；`self-rotate.sh`（0.58.0 起）、看門狗與 team 通知把它當「回合還在跑」照送，送出的 Enter 會替使用者選掉預設選項。
- fix(handoff、team、hooks)：Orca 送字前除了查狀態，畫面上要有輸入框才送；讀不到畫面也不送。

## [0.59.0] - 2026-12-15

起因：改用 Orca 後 `team deliver`／`wake` 一律回 `no_mux`，只寫收件匣，PR 盯場「release 卡、等被叫醒」的無人值守流程中斷；持卡者沒有 pane，換新後不接續持卡；自動駕駛看門狗沒有 pane，Windows 上連通知都沒有。
- feat(team)：`mux.py` 認不出終端而 Orca 在跑時，wake 用 `orca agent launch` 開獨立分頁（未登錄的 repo 先 `orca repo add`）；持卡者身分、存活判定、送訊息、可關分頁都認得 Orca。
- feat(hooks)：喚醒分頁的深度與收尾訊號檔記在 `wake/by-pane/<handle>.json`，stop guard 與 `own_depth` 會讀；看門狗在 Orca 用 `orca terminal send` 叫醒本分頁，停在對話框不送。

## [0.58.1] - 2026-12-15

起因：2026-12-15 在 0.58.0 之前就開著的 Orca session 換新，沒有 session id 狀態檔，`self-rotate.sh` 直接放棄；手動補檔也沒用，因為 `/clear` 不重載 plugin，舊 hook 不會寫新 id，對話清掉了腳本卻判定失敗。
- fix(handoff)：Orca 後端沒有狀態檔時，先送 `/reload-plugins` 換上新 hook，再 `/clear`，以狀態檔出現認定成功。

## [0.58.0] - 2026-12-14

起因：主 session 改跑在 Orca 終端後，`mux.py env` 回 `none`，`handoff` 與 `unattended` 的自動換新一律退回「請使用者手動 `/clear`」，無人值守時沒有人能按。
- feat(handoff)：`self-rotate.sh` 加 Orca 後端，用 `orca terminal read／send／wait` 只操作自己的 pane；停在對話框、查不到終端狀態、讀不到畫面或記不到 session id 時不送字。
- feat(hooks)：SessionStart hook 在 Orca 終端把 session id 記到 `plugharbor/orca-sessions/<handle>`。
- docs(handoff、unattended)：換新條件加上 Orca。
- test(handoff)：`tests/self-rotate.sh` 加 Orca stub，Orca 案例在 Windows 也會跑。

## [0.57.2] - 2026-12-14

起因：2026-12-14 在 Orca 實測派 codex 與 pi。codex 啟動時停在 hook 審核、pi 停在信任對話框，Orca 沒送出任務；pi 通過信任對話框後，每個 Bash 呼叫都卡在 Orca 狀態 hook 逾時（pi-code 用 detached 起 hook，已重現：detached 12 秒逾時，非 detached 31 ms）；這台沒裝 `pi-claude-bridge`，pi 只剩按 token 另計費的 `anthropic/*`。
- fix(agent-dispatch)：`references/orca-long-task.md` 補上三件事：啟動卡在對話框時寫 👉 請使用者回答、不重開；Orca 叫醒主控的「You have N orchestration message」不是使用者輸入；pi 沒有 `claude-bridge/*` 時停下回報，不改用 `anthropic/*`，Windows 上在修好前不派 pi。

## [0.57.1] - 2026-12-14

起因：工作卡 `plugharbor--orca-orchestration` 的 spike（2026-12-14）顯示，Orca worker 不能用 AskUserQuestion，問題一律用 `orchestration ask` 送到主控信箱。0.57.0 寫的「請使用者到 Orca 視窗回答」會讓問題卡在主控那邊。使用者裁決改成由主控分流。
- fix(agent-dispatch)：`references/orca-long-task.md` 的 worker 提問改成主控分流：技術題主控自己答，使用者看得到或感覺得到的取捨先用 AskUserQuestion 問使用者，再 `orchestration reply`；無人值守時照「（推薦）」答。
- docs(setup)：user 層 `dispatch.md`「不替它回答」限定在 pane worker，並註明 Orca worker 的提問由主控分流；代答的操作細節搬到 SKILL.md 第 6 節。字數 1781 → 1777。

## [0.57.0] - 2026-12-14

起因：主 session 改跑在 Orca 的終端後，`mux.py env` 回 `none`，長任務一路退到看不見的背景 worker；機器上已配對的 Orca 與 hc 都沒被用到。user 層 `dispatch.md` 也把長任務寫死成「herdr pane worker」（2026-12-14）。
- feat(agent-dispatch)：長任務選層前加第 0 層 Orca（有 `ORCA_TERMINAL_HANDLE`、沒有 hc／herdr 終端身分時），用 `orca orchestration worker-start` 開 worker，可 `--on` 派到已配對機器；CLI 與模型 id 對照、回報與收工規則見新增的 `references/orca-long-task.md`。不改 `mux.py`。
- docs(setup)：user 層 `dispatch.md` 長任務列改成「依所在環境選 Orca／Herdr 等」並指向 agent-dispatch 第 5 節，同 session 退路改「選不到可用的層」，字數 1782 → 1780；`adapters/runtime.md` 同步。
- docs(agent-dispatch)：跨專案收件註明不在 Herdr 環境時卡空缺只寫收件匣。

## [0.56.0] - 2026-12-14

起因：2026-12-11 工作流健檢。近 14 天 15 個 worker session 在等背景 subagent 時被 Stop hook 當成忘了寫結果檔（單一 session 最多約 45 次）；12 張 done／blocked 卡帶著未勾收件匣，開場計數被灌水；團隊 pane 上限 3／3 被已收尾的 worker 佔住、帳本排隊 9 筆有 5 筆是 `panes`；結案卡的塔台航班仍 `flying`。
- fix(hooks)：`dispatch-stop-guard` 讀 Stop payload 的 `background_tasks`／`session_crons`，worker 在等背景工作叫醒時放行。`claude -p` 回覆完就砍背景 shell，所以非互動 worker 只剩背景 shell／monitor 時照擋。
- fix(team)：`card release --done` 把未勾的收件匣勾掉、註明「結案時未處理」並在 `unhandled` 列出；開場計數不算結案卡，結案卡滿 14 天一律封存。
- feat(team)：`board` 與 `limit: panes` 列出可關的 pane（收尾訊號檔已寫、沒握著卡、之後使用者沒在那裡打字）；只列指令，不自動關。
- fix(team)：`card release --done` 收掉掛該卡的塔台航班；持有者不在的 blocked 卡，`board` 仍顯示卡住原因。
- test：`test_tower_hooks` 指定暫存的 `AGENT_TEAM_DIR`，不再寫進真實的 `hook-errors.log`。

## [0.55.2] - 2026-12-14

起因：IDE 從 Herdr.app 換成 Orca.app 後，`pi → claude` 互叫在 mesh 測試中失敗了兩輪，錯誤是 `Hook timed out after 10000ms`。拿掉 `ORCA_*` 後就通過（2026-12-14）。
- fix(agent-mesh-check)：`scrubEnv` 清掉 `ORCA_*`。子 CLI 繼承 Orca pane 身分後，會把 hook 事件送回主 pane，同步 hook 因此逾時。ask、bg、mesh 共用這條清理。

## [0.55.1] - 2026-12-11

起因：0.50.5 的 Windows Codex 方案相容修正允許改用預設模型，重要審查也會走到同一條重試路徑。
- fix(agent-dispatch)：重要審查依實際作者家族挑選候選。指定模型不可用時換下一個候選，跨家族用盡才試同家，沒有合格結果回 exit 75。一般派工仍可用預設模型重試。

## [0.55.0] - 2026-12-10

起因：使用者要看訂閱額度花在哪，各 CLI 用量分散在不同格式的本機紀錄裡（2026-12-10）。
- feat：新增 `usage-report` skill：解析本機 claude、codex、agy、pi 紀錄，產出 1d／7d／30d 的 HTML 圖表報表與 `usage.json`，agent 再寫文字解讀。token 主要量不含 cache 讀取（另列）；agy 只有 step 數與對話數；前期紀錄被清除（Claude Code 預設留 30 天）時標「前期資料不完整」、不給增減；分塊讀檔，30d 記憶體約 450 MB。

## [0.54.0] - 2026-12-10

起因：formwright 的 feature.md／roadmap.md／票三邊同步成本太高（使用者 2026-12-10）。
- feat：`unattended` 自動駕駛在有 `ticket.planning` 的專案改從票務系統取段，不讀寫 roadmap 與功能清單。
- feat：`tower` 在有 `ticket.planning` 的專案不再提示 `docs/feature.md`。

## [0.53.1] - 2026-12-09

起因：12/09 自動駕駛中，opus 審查 subagent 長時間推理（數十分鐘沒有工具呼叫），看門狗在 10:19、13:03、13:36 誤判主控閒置而喚醒（`~/.claude/autopilot-state/log.txt`）。
- fix：`autopilot.py` 回合結束時還有 subagent／workflow／teammate 在跑，就不開看門狗；交回時的新回合結束後照常計時。只剩 shell 背景工作（等 CI、等 worker）仍照常喚醒。

## [0.53.0] - 2026-12-09

起因：plugin 邊界重整階段三（spec 2026-12-08-plugin-boundary-design）；邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- **BREAKING**：plugin `toolkit` 改名 `agent-ops`，skill 叫用前綴 `toolkit:` 改為 `agent-ops:`。升級要跑一次 `setup/install.sh`（四個 CLI 卸舊裝新）；`skillOverrides`、`enabledPlugins` 的舊鍵要自己改，步驟見 `setup/README.md`「從舊名升級」。Codex 要重新信任 hook。本檔以下的舊版條目是改名前（toolkit）的紀錄。
- feat：自 workspace 搬入 `unattended` skill 與 `autopilot.py` hook（5 條註冊、`autopilot.json`、測試）；叫用名改為 `agent-ops:unattended`。
- refactor：`mux.py`、`self-rotate.sh`、`worker_ctx.py` 原本在 unattended 的副本刪除，改用本 plugin 的 `agent-dispatch/scripts` 與 `handoff/scripts`；`worker-ctx.sh` 測試移到 `agent-dispatch/tests`。`unattended` 叫用 workspace 的 tmp-scratch、worktree 改為可選並寫明退路。
- **BREAKING**：`project-setup` 從 workspace 搬進來（改叫 `agent-ops:project-setup`），併入原 `dual-tool-mirror`：設定鏡像的說明在 `references/dual-tool.md`，鏡像實作只留 `mirror.py`（不覆寫不是自己寫的檔），新增 `--sync`（agents／rules 轉換、更新與清除自己的副本）與 `--hook`；`codex-rules.mjs` 原樣搬入。
- **BREAKING**：`sync-codex-mirror.mjs` 移除。已把它複製進 `.claude/scripts/` 的專案，副本不會自己更新：要改掛 `mirror.py --hook` 並刪掉舊腳本，否則舊腳本仍會覆寫與刪除副本。
- fix：`mirror.py` 比對內容時略過 `__pycache__`、`*.pyc`、`.DS_Store`，副本跑過腳本後仍會更新；副本位置解開 symlink 後就是來源時不認領、不寫標記與 manifest。`unattended` 註明擋提問的 hook 要有裝 session-style。（起因：本版合併前審查）

## [0.52.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- feat：`agent-dispatch` 接上相依檢查（`herdr`、`herdr-app`、`hc`，皆選配；不在該終端裡屬正常、不詢問安裝）。
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [0.51.2] - 2026-12-08

起因：plugin 邊界重整階段二（spec 2026-12-08-plugin-boundary-design）
- refactor：`agent-dispatch` 的 agent 引用改指 `backend`（原在 `lifecycle`）。

## [0.51.1] - 2026-12-08

起因：2026-12-08 合併 #85 後在 Windows 實測 pi 未擋下 `git add -A`（#86）。Windows 桌機實測 `python3` 解析到 Microsoft Store 別名，node spawn 時 exit 9009、stdout 空，舊程式把它當 guard 失敗直接 fail-open，沒有改試 `python`。
- fix(pi)：`pi/guard-core.mjs` 遇到 python 非零結束（guard.py 正常一律 exit 0）改試下一個候選，全部不能用才 fail-open；逾時仍直接放行不重試。與 guardrails 的副本一起改。新增測試：第一個候選不能用時要改用下一個並照常 deny。

## [0.51.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- **BREAKING**：git 紅線（`git-add-all`、`git-destructive`）、loop-guard、通知、語言／提問 guard、feedback 收集、memory 注入等 hook 與 skill 搬出 toolkit。升級後必須跑一次 `setup/install.sh` 裝 guardrails、session-style、governance（transcribe 一併），或手動 `claude plugin install guardrails@plugharbor` 等，否則這些 hook 會消失（沒有 guardrails 時 git 紅線完全不評估）。skill 叫用前綴 `toolkit:` 改為 `governance:`（config-doctor、context-diet、tidy-memory、feedback-review、retrospective）與 `transcribe:`。autoUpdate 或 pi 直接讀 clone 的機器，pull／更新後立刻跑 install.sh。
- feat(guard)：`hooks/guard.py` 的 `load_guards` 在 `<plugin_root>/guards/.plugin-only` 存在時只讀 plugin 自己的 guards，不讀 `~/.claude/guards` 與專案層，避免同一條 user／專案層 guard 被多個 plugin 的 guard.py 各評估一次。用標記檔而非參數，因 `run-py.sh` 不轉傳參數、pi 的 `guard-core.mjs` 也無傳參管道。
- fix(guard)：`.plugin-only` 與 plugin 層 guards 目錄只依 guard.py 自己的位置判斷，不再讀 `CLAUDE_PLUGIN_ROOT`（與 guardrails 的副本一起改，避免環境變數汙染時讀錯標記）。
- refactor：`loop-guard`、`notification.sh`、`git-add-all`、`git-destructive` 搬到新 plugin `guardrails`，toolkit 的 `hooks.json` 刪對應 4 條；`guards/.plugin-only` 建立，toolkit 的 guard.py 只讀自己的 herdr guards（`herdr-tab-create`、`herdr-pane-run-agent`、`hc-run-agent`）。同時裝兩個 plugin 時 git 紅線只由 guardrails 評估一次。
- refactor：`reply-language-guard`（2 條）、`ask-question-guard`、`context-size-reminder`、`text-question-guard`、`auto-session-title`、`compact-context` 搬到新 plugin `session-style`，toolkit 的 `hooks.json` 刪對應 7 條，相關測試一併搬走。
- refactor：`config-doctor`、`context-diet`、`tidy-memory`、`feedback-review`、`retrospective` 五個 skill、improvement-loop 參考檔、5 支 reviewer agents、`pi/memory.ts` 與 `feedback-capture`、`disabled-skills`、`memory-context`、`feedback-reminder`、`retro-due-reminder` 五支 hook（含測試）搬到新 plugin `governance`，toolkit 的 `hooks.json` 刪對應 6 條、`package.json` 的 `pi.extensions` 拿掉 `memory.ts`。這些 skill 與 agents 的叫用名前綴改為 governance；`.plugharbor/toolkit.yml` 檔名不變。
- refactor：`scratch-ledger`、`rm-scratch-allow`（含測試）搬到 `workspace`，`implement-gate`（含測試）搬到 `lifecycle`，`transcribe` skill（含腳本與測試）搬到新 plugin `transcribe`；toolkit 的 `hooks.json` 刪對應 5 條，`test_agent_model_guard.py` 的 python hook 數 18 → 13。toolkit 的非測試檔不再引用 lifecycle。
- refactor：plugin.json、marketplace.json、根 README 的 description 改成派工與多 session 協作，README 只列留下的 skill、hook 與 herdr guard，並寫明沒裝 guardrails 時 user 層與專案層 guard（含 git 紅線）不會被評估。同步副本清單新增 `self-rotate.sh`、`worker_ctx.py` 與 workspace `unattended` 的兩組副本（搬動前已 cmp 相同）。
- docs：README 的 Hooks 表補列 `tower-track.py`、`tower-landing.py`、`tower-context.py`、`send-retry-hint.py`，與 hooks.json 一致（審查指出漏列）。

## [0.50.5] - 2026-12-08

起因：formwright 自動駕駛的跨家族審查依路由表派 `--to codex --model gpt-6.1-sol`，Windows（codex 0.172.0、ChatGPT free 帳號）一律 exit 1：`model is not supported when using Codex with a ChatGPT account`。實測原因是模型清單依帳號方案而定（free 帳號只有 luna／terra 系），不是名稱打錯；macOS 曾以同名實測可用，所以路由表不改。
- fix(agent-dispatch)：`ask.mjs`、`bg.mjs` 遇到這個錯誤時拿掉 `-m`、用 codex 預設模型重試一次，不封鎖；`ask.mjs` 印在 stderr，`bg.mjs` 記在 `status.json` 的 `modelNote` 與 `line`。`--continue` 沿用降級後的預設模型與註記。預設模型的能力可能低於路由表指定的。開 pane 的長任務不在此列，`cli-notes.md` 寫明要自己拿掉 `-m`。

## [0.50.4] - 2026-12-08

起因：CI run 47965535291 第一次失敗（`start` 測試的 `wait` 回 `null`），重跑通過。實測 `writeFileSync` 覆寫時，另一個程序約四分之一的讀取讀到被截斷的檔。
- fix(agent-dispatch)：`bg.mjs` 的 `job.json`／`status.json` 改用 `route.mjs` 的 `writeState`（暫存檔＋rename）寫入；`readJson` 讀到不完整內容或檔案被占用時重試，不再當成沒有狀態讓 `wait` 提早回傳。

起因：Windows 繁中環境下 cmd.exe 以 cp950 輸出，Python 3.15 的 UTF-8 mode 解成亂碼，看不出安裝為何失敗（2026-12-08 實測）。
- fix：`scripts/ensure-deps.py` 安裝或檢查失敗的訊息在 Windows 是亂碼：子程序輸出改讀 bytes 後逐行解碼，先試 UTF-8、不是才用 OEM code page（`errors="replace"`），安裝行為不變。

## [0.50.3] - 2026-12-08

起因：第 2 批總審：cli check 寫死 python3 在 Windows 誤判缺件（2026-12-04）。
- fix：`scripts/ensure-deps.py` 的 cli check 以 `python3`／`python` 開頭時改用目前的直譯器（第 2 批總審）。

## [0.50.2] - 2026-12-08

起因：Session 團隊 M2（0.50.0）自審時延後的三個小問題。
- fix(team)：wake 出的 worker 把卡檔當 `AGENT_DISPATCH_RESULT`，卡檔一定存在，沒回報就停也不會被 Stop hook 攔。改指向 spawn 時還不存在的 `<狀態目錄>/wake/<wid>.done`，喚醒 prompt 要求停止前寫它（做完、blocked、認領失敗都算）。
- fix(team)：`deliver --no-wake` 對空缺卡仍回 `action: wake`、不記帳。改回 `action: limit`、`limit: no_wake`，並記 `queued`。
- fix(team)：`do_wake` 鎖內重判成 send 時缺 `message`／`notify`／`mux_send`、不記 `send`。改成和一般 send 共用同一段；`wake` 指令打到有持有者的卡也一樣。

## [0.50.1] - 2026-12-08

起因：Windows 本機 test_auto_install_success 失敗，CI 沒擋到。
- fix(test)：`test_ensure_deps.py` 用 `shlex.quote` 組 node 類的 `install`，但這條指令交給本機 shell，Windows 的 cmd.exe 不認 POSIX 單引號；Windows 改用 `subprocess.list2cmdline`，斷言不變。`ensure-deps.py` 沒改。CI 只跑 Ubuntu，所以沒擋到。

## [0.50.0] - 2026-12-07

起因：Session 團隊設計（`docs/superpowers/specs/2026-12-07-session-team-design.md`）的痛點一「使用者在當傳話筒」與痛點四「希望 session 自己分工、轉交」：M1 只有卡與名冊，轉交仍要手動寫對方收件匣、再告訴使用者；持有者離線時事情沒人接。本版是段 M2（路由與喚醒）。
- feat(team)：`route`：依票號 → 功能名 → 路徑 → 關鍵字找負責的卡，回 `self`／`send`／`wake`／`new`／`none`／`limit`／`untrusted`（唯讀）；命中多張時 `ambiguous`，`--card` 指定重跑。
- feat(team)：`deliver`：寫進對方收件匣（一句話一行），持有者在就回傳 SendMessage 位址與訊息（其他 CLI 給 `mux.py send` 指令，都沒有就只寫收件匣，不退回 wake），卡空缺就 wake；`wake`：鎖內重判並預約，`mux.py spawn` 開新 claude pane（cwd＝卡的 repo，模型照 `routing.json` implement 等級，帶 `AGENT_DISPATCH_UNATTENDED=1` 與 `AGENT_TEAM_DEPTH`）再送接手 prompt；不 `--resume`。
- feat(team)：防失控上限 `limits.json`（同時活著的團隊 pane 3、每日喚醒 8、深度 2、同卡 1 小時 1 次；拼錯鍵或值不對直接報 `corrupt`），claude 額度封鎖中與不在 herdr／Herdr.app 內也只寫收件匣；每次 send／wake／排隊記進 `ledger.jsonl`，輸出 `notify` 給呼叫端發 PushNotification。`board` 最後一行加今日派工額度。`card new --vacant --parent` 建給別人接手的卡；`card new／claim` 記下持有者的派工深度。
- feat(hooks)：`tower-track.py` 的被接手提示改回「有事用 team deliver 交給它」。
- fix(team)：持有者整節改寫收件匣（打勾）時，在鎖內補回讀卡之後別人 deliver 進來的未勾事項；`card new／claim` 不再把卡 id 掛到同一個 worktree 裡別的 session 的塔台航班（wake 開的 worker 與派工方常在同一個 worktree）；`route --paths` 以目前目錄解析、只比同 repo 的卡，worktree 的檔對回主 checkout。
- BREAKING（agent-dispatch）：移除 `xdispatch.py`（跨專案收件）與 setup 的 `home/shared/dispatch-registry.md` 範本：層級欄位已決定不用於團隊路由，並行上限與鏈深由 `limits.json` 取代，信任對話框檢查搬進 team；agent-dispatch SKILL.md「跨專案收件」改指向 `toolkit:team`。
- docs：setup `home/rules/dispatch.md` 加「工作卡」一條（開工認領或建卡、不屬於自己卡的事先 route、收工更新卡），拿掉登記檔與跨專案收件句（1782 → 1780 字）；team description 加觸發詞「交給負責的」（61 → 64 字），用 0.49.0 縮短 tower、context-diet description 省下的 3 字換，toolkit skill description 總字數 1582 → 1585（不超過基準 1585）。

## [0.49.0] - 2026-12-07

起因：使用者同時開很多 session、散在七個以上的 repo（2026-12-07 `ListAgents` 列出 39 個，37 個離線），四個痛點：一、使用者在當傳話筒，A 的結論要手動貼給 B，哪件事在哪個 session 做要自己記；二、重工或撞檔，塔台只看得到同一 repo、一句話的目標；三、派出去就追不到，看不到 worker 做到哪、卡在哪；四、希望 session 使用者不在時能自己分工、轉交。設計見 `docs/superpowers/specs/2026-12-07-session-team-design.md`，本版是段 M1（名冊與工作卡），路由與喚醒在 M2。
- feat(team)：新 skill `toolkit:team` 與 `skills/team/scripts/team.py`：工作卡 `card new／claim／update／release`、`beat`、`roster`、`board`。卡與名冊放機器本機狀態目錄（`agent-team/`），不進 repo。租約 30 分鐘；過期後持有者有 pane 用 `mux.py alive` 確認不在、沒有 pane 等最後心跳滿 4 小時才算空缺；認領用新寫的跨平台檔案鎖（Windows `msvcrt`、POSIX `fcntl`）互斥，被拒時回報持有者。`board` 依 repo 分組，空缺或結案滿 14 天、收件匣無未勾項目的卡封存到 `archive/`。
- feat(hooks)：新增 `team-context.py`（SessionStart）：`/clear` 後同一個 pane 的新 session 接續持有原本的卡（只認 source=clear，pane 內另跑的子 claude 不接走）；本 repo 有卡時印一行摘要。`tower-track.py` 另負責 team 續約（5 分鐘節流）與「卡已由 Y 接手／已被釋放」提示，並加掛 Stop（Stop 只續約，提示留給下一個事件）；沒有另開逐工具的 hook。team 部分出錯仍放行，例外記到狀態目錄的 `hook-errors.log`。
- feat(tower)：航班新增可選欄位 `card`（`takeoff`／`amend --card`）；撞檔提醒與 land-check 的 `collisions` 帶出對方的卡 id。
- docs：tower 與 context-diet 的 description 縮短（觸發詞不變），抵銷新 skill 的 description，toolkit skill description 總字數 1585 → 1582。

## [0.48.2] - 2026-12-06

起因：formwright 自動駕駛用 `bg.mjs start --type docs` 派工，路由表選到 agy 的 `gemini-3.8-flash-low`，3 秒就報 `--effort is not supported for model`，`status.json` 的 `attempts` 為空、沒有改派，主控只好手動改派。實測 agy 1.5.25 已把 `gemini-3.8-flash-*` 改名為 `gemini-4-hydrogen-*`（舊 ID 報 `not recognized as a known model`），所以只拿掉 `--effort` 也救不了。
- fix(agent-dispatch)：`routing.json` 的 agy 三項改為 `gemini-4-hydrogen-high／medium／low`（三組以真的 agy 實測回 OK）。
- fix(agent-mesh-check)：`buildArgs` 的 agy 在模型 ID 已含等級（結尾 low／medium／high／xhigh）時不帶 `--effort`。
- fix(agent-dispatch)：啟動參數錯誤（`invalid model selection`、`not recognized as a known model`、unknown option 等，且輸出短於 2000 字元）視同可改派：`bg.mjs` 與 `ask.mjs` 封鎖該 CLI 1 小時（`launch`）並改派下一個候選；`--to` 指定時不改派、回 `failed`／原 exit code。只認行首的 CLI 錯誤字樣、輸出短於 2000 字元；做了一大段才失敗、回顯 prompt 提到同樣字樣、`ask` 已有答案的都不算；封鎖不會縮短既有更長的封鎖（`blockCli` 新增 `keepLonger`）。改派時不再對下一位提示「前一位留有未完成改動」（沒開工）。
- docs：`background-worker.md`、`SKILL.md`、`cli-notes.md` 補 `launch` 與 agy `--effort` 規則。

## [0.48.1] - 2026-12-06

起因：在安裝快取（只有 plugin 目錄）跑測試必定失敗，別台機器驗版本會看到假失敗（plugharbor#83）。
- fix(tests)：讀 plugin 目錄以外 repo 檔的測試，不在 plugharbor repo 內時 skip 並寫明原因（`test_hooks_windows`、`test_xdispatch`、`diff-size.test.mjs`）；在 repo 內缺檔照樣失敗。
- fix(tests)：`handoff` 的 `self-rotate.sh` 副本比對同樣在 repo 外印 SKIP 原因、repo 內缺副本會失敗。

## [0.48.0] - 2026-12-05

起因：2026-12-05 一批派工裡，worker 只能從派工 prompt 判斷跨 repo 授權，prompt 前後不一致就停下來問使用者；使用者要求本機專案之間直接派工、不等不問。同日 Windows 驗證發現 `python3` 是 Microsoft Store 空殼。
- feat(agent-dispatch)：新增 `xdispatch.py`（跨專案收件，0.50.0 移除）：讀 `~/.claude/shared/dispatch-registry.md` 的授權層級，找目標專案活著的 session 供併入，否則給 spawn 指令；擋並行上限與鏈深。SKILL.md 新增「跨專案收件」節。
- fix：SKILL.md／references 要 agent 執行的指令、hook 印出的指令與 shell 測試不再寫死 `python3`。

## [0.47.1] - 2026-12-05

起因：Windows 上 `feedback_queue.py` 的 stderr 是 cp950，agent 讀到的拒收理由是亂碼；測試只看 exit code 沒發現。
- fix(feedback-review)：stderr 固定輸出 UTF-8，測試斷言拒收訊息內容。

## [0.47.0] - 2026-12-05

起因：一次回顧把「審查必修自查表」轉交回饋佇列，feedback-review 以「已由 retrospective 接手」封存，兩邊都以為對方會做，自查表從沒建；佇列裡 3 筆已被 commit 修掉的項目仍標待處理。
- feat(feedback-review)!：`archive` 的 `--disposition` 改為必填；轉交類處置沒附票號、commit 或產物路徑就拒收。
- docs(feedback-review)：寫明派 worker 修的項目由派工方收到 commit 當下關閉。
- docs(retrospective)：報告「轉交」段的狀態欄必須是產物編號。

## [0.46.0] - 2026-12-05

起因：一次自動駕駛的最終審查把整份 `git diff BASE..HEAD` 交給 codex，其中語系檔是單行 JSON，改 1 個鍵就帶進整份（約 500 KB×4），兩份審查各跑約 3 小時；排除後附鍵差異表，核心 diff 由 2 MB 降到 85 KB。
- feat(agent-dispatch)：新增 `scripts/diff-size.mjs` 檢查 diff 大檔（單檔超過 100 KB 或任一行超過 5,000 bytes）；`ask.mjs`、`bg.mjs start` 看到 prompt 或它引用的 `.diff`／`.patch` 超標時在 stderr 提醒（不擋）。
- fix(agent-dispatch)：審查範本新增「大檔先排除」節與「排除」行；定點核對改給 diff 檔路徑、SKILL.md 改成「diff 先落檔、prompt 給路徑」，與範本規則一致。

## [0.45.1] - 2026-12-05

起因：2026-12-04 一次自動駕駛整晚停擺 9 小時：換新 session 時有背景 `caffeinate` 在跑，後端一直回 `working`，`self-rotate.sh` 等 30 分鐘後只寫 log 就結束。重現確認：Claude Code 2.1.337 有背景 shell 時，回合結束後仍可能回報 `working`（`1 shell still running`）。同日背景 worker 跑滿 4 小時逾時：前景指令逾時被自動轉背景、背景約 10 分鐘被停掉，反覆空等。
- fix(handoff)：閒置判斷加備援，後端回 `working` 但畫面停在輸入框（底列沒有 `esc to interrupt`、連讀三次不變）也算閒置；對話框不算。
- fix(handoff)：換新失敗跳系統通知（macOS／Linux；Windows 只靠終端訊息），並往本終端送 `[self-rotate …]` 訊息叫醒 session；不在 herdr 內、core 沒跑也會通知。
- fix(agent-dispatch)：claude 系背景 worker 停用背景工作（`CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1`），前景 Bash 逾時放寬到整輪上限；各家 prompt 尾段寫明測試與建置前景跑。

## [0.45.0] - 2026-12-04

起因：使用者 2026-12-04 回報沒裝 pandoc 時 agent 沒安裝也沒問人、自行改走別的做法；盤點另找到 17 筆「沒檢查或只有文件寫要裝」（C／D）缺陷。設計見 `docs/superpowers/specs/2026-12-04-skill-deps-preflight-design.md`。
- feat：新增 skill 相依檢查共用元件 `scripts/ensure-deps.py`（依 `deps.json` 檢查，`auto` 類裝進 plugin venv）、`scripts/deps_bootstrap.py`、`references/deps-preflight.md`（canonical）。
- fix（發布前總審）：node `auto` 的安裝指令必須用 `--prefix` 指向工作目錄內的相對路徑且不得串接；plugin venv 建立與安裝加跨程序鎖；網址型 `install` 標「安裝說明：」；preflight 須單獨執行、無人值守的 fallback 不提問。

## [0.44.6] - 2026-12-03

起因：Windows 11（Git Bash、沒開開發人員模式）照 CI 跑完整測試有多支失敗；其中 dispatch.test.mjs、hooks 與版型的假 CLI 在 Windows 隔離失效，會叫到本機真的 agy、hc、herdr。
- fix(clis)：`taskkill` 啟動失敗（PATH 找不到）時改用 `child.kill`，不再以未處理的 error 讓程序崩潰。
- test：假 CLI 的 PATH 在 Windows 只補 System32；shebang 假 CLI 與 AF_UNIX 的測試在 Windows 跳過；不能建 symlink 時只跳過用到的 case；修正反斜線路徑、`USERPROFILE`、`file://` import、MSYS 路徑轉換等測試寫法。POSIX 上照跑。

## [0.44.5] - 2026-12-03

起因：rm-scratch-allow 在 Windows 找不到 scratchpad 根目錄（實測 `scratch_roots()` 回空清單）：Windows 的配置是 `%TEMP%\claude\<hash>\<session>\scratchpad`，hook 只找 `claude-<uid>`。另外 Git Bash 的 `/tmp` 掛在 `%TEMP%`，原生 Python 卻解成 `C:\tmp`。結果 Windows 上刪 scratchpad 每次都跳權限提示。
- fix(rm-scratch-allow)：Windows 上也把 `%TEMP%\claude` 當暫存根；`/tmp/...` 轉成 `%TEMP%/...`。
- test：補 Windows 配置與 `/tmp` 寫法的測試；刪上層 `<hash>` 目錄仍不表態。

## [0.44.4] - 2026-12-03

起因：在 Windows 跑完整測試時發現，塔台落地守衛遇到 Git Bash 寫法的路徑（`cd /c/.../repo && git commit`、`git -C /c/.../repo commit`）會放行：`os.path.join` 把 `/c/x` 解成 `C:\c\x`，找不到航班就 fail-open，超出申報範圍的改動照樣落到預設分支。已實際重現。
- fix(tower-landing)：在 Windows 上解析 `cd`、`git -C` 的目錄前，先把 `/x/...` 轉成 `X:/...`。
- fix(rm-scratch-allow)：同樣的轉換。原本 `/c/...` 寫法的暫存區刪除不會自動核准，只是多跳一次權限提示。
- test：補兩支 hook 的 `/c/` 路徑重現測試（只在 Windows 跑）。

## [0.44.3] - 2026-12-03

起因：0.44.2 的修正在另一台 Windows 仍失敗：該機的 python3／python 都是 Python Install Manager 放在 WindowsApps 的別名（真 python），`command -v` 只回這一個，全被跳過，停在「找不到可用的 python」。
- fix(self-rotate)：照 `hooks/run-py.sh` 的慣例，不在 WindowsApps 的挑不到時，再試跑 WindowsApps 底下的；兩份副本同步。

## [0.44.2] - 2026-12-03

起因：Windows 上 self-rotate（換新 session）從沒驗過；腳本寫死 `python3`，Git Bash 的 python3 是 Microsoft Store 假執行檔，第一步就判成「不在 herdr 或 Herdr.app 的終端內」退出（本機跑行為測試 16 項失敗）。
- fix(self-rotate)：改為跳過 WindowsApps 底下的假執行檔、挑第一個跑得起來的 python3／python；兩份副本同步。Windows 的 Herdr.app 實機換 session 驗過：/clear、/reload-plugins、接回訊息都完成，session id 有換。
- 已知：`tests/self-rotate.sh` 以 bash stub 模擬 hc、AF_UNIX 模擬 core，只能在 macOS／Linux 跑。

## [0.44.1] - 2026-12-02

起因：Windows 上照 scratch-ledger 開場提示跑全區暫存掃描，`python3` 是 Microsoft Store 假執行檔（exit 49）；改用 `python` 後輸出含 ⚠️ 又在 cp950 console 丟 UnicodeEncodeError。
- fix(scratch-ledger)：注入提示裡的指令改用實際跑 hook 的直譯器（`sys.executable`），不寫死 `python3`。
- fix(scratch-ledger)：CLI 子命令的 stdout／stderr 固定 UTF-8。
- test(scratch-ledger)：補兩項重現測試；CLI helper 以 UTF-8 解碼；`unit_of`／`bash_units` 的期望路徑改用 `os.path.abspath`，Windows 上不再誤報。

## [0.44.0] - 2026-12-02

起因：使用者 CLAUDE.md 要求工具呼叫說明也用繁中，`reply-language-guard` 只看回覆文字。掃近期 transcript，163 筆帶 description 的工具呼叫中有 10 筆是整句英文（同一 session 的 PowerShell 與 Bash），都沒被擋。
- feat(reply-language-guard)：加掛 PreToolUse `Bash|PowerShell`。使用者最後一則提問以 CJK 為主、description 卻是英文段（同 Stop 的判斷）就 deny，要求用使用者的語言改寫再送。每次工具呼叫都會跑，只讀 transcript 尾段 1MB、只解析 user 列，找不到提問就放行。
- fix(reply-language-guard)：stdin 改以 UTF-8 解碼。Windows 預設編碼下 payload 含中文時原本解碼失敗、整支靜默放行。

## [0.43.9] - 2026-11-29

起因：0.43.7 實機開 2～6 個 worker 驗收，4 個起切錯格；使用者另要求主 pane 也可縮，最小 1/4。
- fix：app 的 ls 依畫面位置列 terminal、不是建立順序，worker 改照 hc 位址流水號排序；stub 的 ls 也改按位置列以重現。
- fix：版型改為主 pane 最小 1/4：1～2 個主 pane 1/2，3 個 2×2，4～6 個把 W1～W3 依序往右對半切；6 個時 worker 各 1/8（舊版 1/16）。

## [0.43.8] - 2026-11-29

起因：本機（macOS）跑 hook 測試時 `test_memory_context.py` 3 項一直失敗，CI（Linux）是綠的。查出 macOS 暫存目錄 `/var/folders/...` 是 symlink，hook 用未解析的 cwd 算 slug，Claude 的 slug 卻是真實路徑（`/private/var/...`），所以找不到索引、靜默不注入。
- fix：`hooks/memory-context.py` 與 `pi/memory.ts` 找 auto-memory 索引前先解析 symlink（realpath），codex／agy／pi 從 symlink 路徑開 session 也讀得到索引；pi 版路徑不存在時退回 `resolve`。

## [0.43.7] - 2026-11-29

起因：formwright 主 session 派出 5 個 pane worker 後，使用者截圖指出 tab 內 pane 大小嚴重不均（最右下兩格只剩幾個字寬）。
- fix：Herdr.app 的 worker 版面改廣度優先對半切（2 個上下、4 個 2×2），6 個 worker 時最大格 ≤ 最小格 2 倍；舊版只切最新那格（螺旋），第 6 個只剩右半邊的 1/32。tests/app_layout.sh 補 2～6 個 worker 的平均度檢查。

## [0.43.6] - 2026-11-29

起因：2026-11-29 formwright 自動駕駛用 `bg.mjs start` 派實作 worker 後就結束回合，worker 01:36 交回，09:00 使用者問進度才發現。文件寫「macOS 等通知」，但桌面通知只給人看，叫不醒主控。
- fix(agent-dispatch)：背景 worker 不分平台，agent 呼叫者 `start` 後立刻背景掛 `wait --timeout <timeout＋300>`；exit 124 的處理一併寫明。
- fix(bg.mjs)：`start` 成功時最後一行印出帶好 `--ws` 與 `--timeout` 的下一步 `wait` 指令（附測試）。

## [0.43.5] - 2026-11-28

起因：retrospective 驗收 M-20261113-01 判定未生效（`docs/retrospective/20261128-language-guard-blind-spots/report.md`）。2026-11-26 formwright 自動駕駛 session 在 context 壓縮後整段英文回報送達使用者，使用者回「說中文」；佇列沒收到這筆。
- fix(reply-language-guard)：背景任務完成通知（`<task-notification>`）不再當成使用者提問；尾段 4MB 找不到提問時改掃全檔的 user 列（長 session 的最後一則提問常在尾段之外，原本整回合放行）。以事故 transcript 重播：修正前放行、修正後攔下。
- fix(feedback-capture)：糾正樣式加「說中文｜講中文」。
- test：補通知列與超過 4MB 的重現案例、「說中文」入佇列。

## [0.43.4] - 2026-11-28

起因：查 pi 怎麼決定模型時，發現 `agent-mesh-check/references/cli-notes.md` 把 `--thinking` 寫成「沒給模型時」才用，但 pi 1.6.1 官方 `docs/cli.md` 是「`--thinking` 蓋過 `--model` 的尾綴」；也沒寫沒給模型時的預設來源與 `claude-bridge` 的計費。
- docs(agent-mesh-check)：`cli-notes.md` 的 pi 列改寫 thinking 規則與 `claude-bridge`／`anthropic/` 的差別，補「沒給 `--model` 時」一條（settings 預設、`--provider` 用法、環境的 `ANTHROPIC_API_KEY` 會讓 bridge 改用 key 計費）；標明 2026-11-28 以 1.6.1 複核。

## [0.43.3] - 2026-11-28

起因：0.43.2 改成訂閱優先後，使用者問「訂閱用完是不是就不能自動用 API」；這條溢流路徑原本沒有測試。
- test(agent-dispatch)：新增「`--type implement` 訂閱 claude 額度用盡 → 封鎖 claude、同一 worktree 溢流到 claude-api 做完」，驗 `status.cli`、`attempts`、`line` 與封鎖狀態。行為不變。

## [0.43.2] - 2026-11-28

起因：API 帳單 11/25～11/27 用掉 $200（11/26 約 $170，其中 Opus 約 $135）。依 session transcript 回推：全是 formwright 自動駕駛的背景 worker 經 `claude-api` 跑，11/26 的 Opus 集中在 4 個 implement session（每個 300～535 次呼叫，cache read 約佔一半）；11/27～28 改走訂閱 `claude` 後 API 趨近 0。Opus 升級實作者已在 0.42.1 修掉，但 standard 仍是 API 優先、top 仍有 `claude-api`。
- fix(agent-dispatch)：standard 改為訂閱優先，`claude-api` 移到 `claude` 之後，只在訂閱額度用完時溢流；top 移除 `claude-api`（Opus 不走 API 計費）；cheap（Haiku）維持 API 在 `claude` 前。SKILL.md 同步。
- test(agent-dispatch)：路由測試跟著改；「第一名」測試帶 `env: {}`，不再因本機設了 `AGENT_DISPATCH_CLAUDE_API_KEY_CMD` 而失敗（先前本機 10 項失敗）；改派測試改用 cheap 類型並以 mesh 標 agy 不可用，避免叫到本機真的 agy。

## [0.43.1] - 2026-11-26

起因：自動駕駛回報（回饋佇列 20261126200452-8480e0）。上一輪以 `--type implement --model opus --effort high` 派出，`bg.mjs start --continue` 續派時模型與等級重新走路由變成 sonnet／medium，卻 resume 同一個 session；主控得自己察覺、kill 再重派。usage 與 unattended「續派沿用 context」都讓人以為會沿用。
- fix(agent-dispatch)：`--continue` 沒覆寫 `--to`／`--type` 時，沿用上一輪實際跑的模型與等級（`status.json` 的 `model`／`effort`，只套在同一家候選）；`--model`／`--effort` 逐項覆寫，換 `--type` 不沿用。usage 與 `agent-dispatch/references/background-worker.md` 寫明。測試補一項。

## [0.43.0] - 2026-11-26

起因：同 0.42.1 的用量分析。Opus 審查 subagent 一週 87 次約 $286；codex 因 workspace 額度用完（「out of credits」）、agy 額度封鎖，`reviewer` 一律退回同家 opus／high，連修正輪複審也是。
- feat(agent-dispatch)：`route.mjs reviewer` 退回同家時預設回 standard 等級（sonnet）、effort 拉到 high；加 `--final` 才維持 top 等級（opus）。跨家族結果不變。SKILL.md 第 4 節寫明何時加 `--final`（整支分支最終審查、碰 `crossReview` 路徑、超過 `maxLines`）。測試補一項。
- user 層 `dispatch.md` 等級表「關鍵審查」拆成「最終審查 opus-high」「逐件審查 sonnet-high」；同行精簡措辭，字數與改前相同。

## [0.42.1] - 2026-11-26

起因：用量分析（11/19～11/26 transcript 換算 API 牌價）。主控以 Opus 派出的「實作／修正」subagent 73 次共約 $570；11/26 formwright 自動駕駛有 8 次 `--type implement` 被升成 opus/high，占當天 API worker 費用大半。升級理由幾乎都是「DB 結構／公開 API／>300 行」——產品型專案每張票都符合，升級變常態；同樣條件第 4 節已要求跨家族審查，等於同一份風險付兩次。
- fix(agent-dispatch)：高風險改動不再升級實作者，照查表派、由跨家族審查把關；同一件被審查退回兩次以上才升一級。user 層 `dispatch.md` 同步改（字數未增加）。

## [0.42.0] - 2026-11-26

起因：佇列 20261126121405-475036（agent friction），另有回饋歸檔中同類「怎麼沒改名」4 筆。被問到 session 標題時，agent 拿 `~/.claude/sessions` 的 derived 名稱當證據，誤判改名沒生效，實際上內建 ai-title 與 Herdr 分頁都已正確。user 層已有「環境現況先查本機」條文卻沒被遵守，所以升級成機制。回顧見 `docs/retrospective/20261126-session-title-context/`。
- feat(auto-session-title)：使用者訊息提到「標題／改名／rename」時，以 additionalContext 注入目前標題與各來源：內建 ai-title、custom-title、本次正在套用的建議標題、sessions 檔 name（標明 derived 名稱不是標題）；在 Herdr 內加上 `hc get` 的 terminal title 與分頁名。transcript 沒有紀錄時照實寫「沒有紀錄」。
- fix(auto-session-title)：assistant 還在跑時送出的 prompt 會排隊，Claude Code 在送出當下就跑 hook，讀不到之後才寫出的建議行；下一輪的掃描又停在那則 prompt，建議永遠不會套用（本機 transcript 中 4 個清楚的排隊案例全部漏套用）。改為 `sentAtMs` 早於建議行的 prompt 不算回合邊界、下一次送出時補套用；`promptSource: system` 的通知與 peer 訊息也不算邊界。以本機 2381 個 prompt 時點重播，新舊版只差 11 處，都是應套用而舊版漏掉的，沒有誤套舊建議。測試補第 8～13 項。

## [0.41.0] - 2026-11-26

起因：使用 plugharbor 的專案在自動駕駛時回報三筆摩擦（回饋佇列 20261126140542-b2f7fc、-cff048、-a341c0）：同一主控的兩條平行線改到共用檔，land-check 互回 11、無人值守規定排隊，互等成死結；`bg.mjs --type reviewer` 報「未知的任務類型」；背景 worker 用 `lifecycle:reviewer` 審查時沒有 Bash 跑不了 `git diff`、也讀不到 worktree 外的材料。
- feat(tower)：land-check 遇到同一 session 登記的航班互撞，改列 `warnings`、不回 11；新增 `override --kind collision` 放行撞檔（原本只有 `scope` 有作用，SKILL.md「用 override 放行」的誤擋退路其實無效）。SKILL.md 寫明先落地者照走、後落地者 rebase 處理；`tower-landing.py` 無人值守拒絕訊息補同主控的放行方式。
- fix(tower)：takeoff 的 `session` 改讀 Claude Code 實際注入的 `CLAUDE_CODE_SESSION_ID`（原本讀不存在的 `CLAUDE_SESSION_ID`，欄位一直是空的）；tower 與 hook 測試不再繼承外層 session 變數。
- fix(agent-dispatch)：未知任務類型的錯誤訊息列出可用類型，並指向 `route.mjs reviewer <作者 CLI>` 加 `--to` 的審查派法。
- docs(agent-dispatch)：`skills/agent-dispatch/references/review-prompt.md` 規則加一條——diff 與審查材料先落檔到受審 worktree 內被 gitignore 的暫存目錄。

## [0.40.5] - 2026-11-26

起因：2026-11-26 prompt-audit 發現 `tidy-memory` 本文寫死 2026-08-13 那次實測的檔數與 bytes 數字，會隨各機器的記憶目錄過期，模型可能拿舊數字當判斷依據。
- docs(tidy-memory)：兩處實測數字改寫成通則，保留結論（`--session` 主要用來查詢；量字元數不量 bytes）。

## [0.40.4] - 2026-11-26

起因：2026-11-26 prompt-audit（目標 Opus 5.5）發現 `rule-reviewer` 要求「用 MUST、NEVER 的命令式」，與 11-20 改過的 `claudemd-reviewer`「強調詞要少、各附理由」相反，同一個 plugin 的兩個 reviewer 給出互相矛盾的審查標準。
- fix(rule-reviewer)：Content 檢查改成與 `claudemd-reviewer` 一致——命令式、強調詞少且附理由。

## [0.40.3] - 2026-11-26

起因：2026-11-25 夜 formwright 自動駕駛派的 3 則背景 worker prompt（`bg.mjs` 固定開頭「背景 worker 任務（規則見最後一段）」，內含「改用」「不要再」）被 `feedback-capture` 當成使用者糾正記進佇列；同類的「唯讀任務」前綴自 11-08 略過後已驗效。
- fix(feedback-capture)：略過前綴加 `背景 worker 任務`。
- test：`tests/feedback-hooks.sh` §12 補「開頭→不記」「不在開頭→仍記」。

## [0.40.2] - 2026-11-26

起因：近 30 天 1,044 個主 session 中有 97 個被自動壓縮、共 270 次（平均 2.8 次），觸發點 p50 367K；`context-size-reminder.py` 門檻 400K 高於壓縮點，0.9.3 起從未觸發。
- fix(context-size-reminder)：門檻 400K → 250K、級距 50K → 150K，自動壓縮前只提醒一次；壓縮後掉回門檻下重置。
- test：`tests/context-reminder.sh` 改為 250K 級距，新增「壓縮前不重複提醒」。

## [0.40.1] - 2026-11-25

起因：issue #75——blog 主控（hc 後端）spawn 的 worker 被放進使用者正在看的另一個 workspace。`app_layout.py` 的 `terminal.keep --place` 位置相對「目前 focus 的 pane」，但 `pane.focus` 之後沒核對 focus 真的到了。
- fix(agent-dispatch)：`app_layout.py` 在 `pane.focus` 後用 `herdr-app status` 的 `focused_pane` 核對；沒到就回 `layout_failed`、不呼叫 `terminal.keep`（不再切進別處）。根因為推論，未實機驗證 `pane.focus` 的跨 space 行為。
- chore：同步 lifecycle、tickets、discovery、delivery 的 app_layout.py 副本（validate 要求），這四個 plugin 本身不 bump。
- test：`tests/app_layout.sh` 的 stub 加 `status` 與 `STUB_FOCUS_STICKY`，新增「focus 沒切到主 pane」兩項。

## [0.40.0] - 2026-11-25

起因：0.39.0 讓自動駕駛的實作類工作走背景 worker，但 worker 套不到 Agent 定義（如 `lifecycle:developer` 的工具白名單），只能在 prompt 叫它「先讀定義檔照做」，約束靠 worker 自覺。使用者 2026-11-25 裁決現在就加 `--agent`。
- feat(agent-dispatch)：`bg.mjs start --agent <plugin>:<agent>` 對 claude／claude-api 透傳 `claude -p --agent`；`--continue` 沿用上一輪的 agent。實測 `-p` 下定義的指示與 `tools` 白名單生效，`--permission-mode acceptEdits`／`--allowedTools Bash` 照常疊加，`--model`／`--effort` 以命令列為準（蓋過定義的 `model`）。
- feat(agent-dispatch)：套不上時退路——codex／agy／pi 不支援、或 claude 回 `--agent … not found`（plugin 在該 worktree 沒啟用）：同一家去掉旗標、prompt 加一句叫它讀定義檔；`status.json` 記 `agent`、`agentApplied`、`agentNote`。
- feat(agent-mesh-check)：`buildArgs` 的 claude 系 worker 模式接受 `agent`（`--agent`，在 `--add-dir` 之前）。
- fix（codex 跨家族審查）：`--resume` 下 claude 不驗 `--agent` 名稱，接續 session 時不重帶旗標、`agentApplied` 承接上一輪，換 agent 就開新 session；找不到定義的退路只限觸發的那一家、只認輸出開頭的 `--agent '…' not found`；`--agent` 缺值或以 `-` 開頭報錯。
- test：`dispatch.test.mjs` 補 buildArgs、格式驗證、claude 透傳、codex 退路、找不到定義退路、`--continue` 沿用與覆寫；driver shim 加 codex。

## [0.39.0] - 2026-11-25

起因：2026-11-24 晚 Formwright 自動駕駛約 70 次派工全走 Agent tool，claude-api 零使用——0.38.0 的路由只在 agent-dispatch 腳本裡生效，`workspace:unattended` 的實作者到不了。要讓無人值守經背景 worker 派實作，bg.mjs 缺三件事：依路由挑對象並在額度用盡時改派、在既有的單元 worktree 跑、修正輪續派原實作者。
- feat(agent-dispatch)：`bg.mjs start --type <類型>` 查路由表（同 ask：濾掉沒裝、未通過 mesh、封鎖中的），額度用盡或 key 失效就封鎖那一家、在同一個 worktree 改派下一個候選；`--to` 照舊不改派。候選全被濾掉 exit 75。
- feat(agent-dispatch)：`start` 第一行印 `[bg] 交給 <cli>（<模型>／<等級>），理由：…`；`status.json` 記實際對象（`cli`／`model`／`effort`）、回報行 `line`（含改派自哪家）、`attempts`、`sessionId`。
- feat(agent-dispatch)：`--worktree <既有 worktree>` 在指定 worktree 跑、不開 `dispatch/*` 分支；`--continue <上一輪 ws>` 續派修正輪：沿用 worktree 與派工方式，claude 系以 `--resume` 接續上一輪 session（session 不見就同一家開新 session）。
- feat(agent-mesh-check)：`buildArgs` 的 claude 系接受 `sessionId`／`resume`（`--session-id`／`--resume`）。
- docs：背景 worker 條件「合併前由使用者審」放寬為「或專案設定已授權主控在審查與閘門通過後自行合併」（使用者 2026-11-25 裁決）；補「用不到 MCP」條件與新參數說明；cli-notes 記 `--resume` 實測。
- fix(agent-dispatch)：取 key 失敗時狀態檔寫不進去不再中止改派；`start` 拒絕已用過的工作目錄（避免把上一輪的 `result.md` 當成本輪完成）；`--continue` 相容只有 `cli` 的舊版 job.json（codex 跨家族審查必修 3 項）。
- test：`dispatch.test.mjs` 補改派、`--to` 不改派、NO_CANDIDATE、`--worktree`、`--continue` 接續與 session 不見、上一輪還在跑、工作目錄已用過、舊版 job.json、key 失敗＋狀態檔寫不進去。

## [0.38.0] - 2026-11-24

起因：訂閱方案（Ultra／Max）每月附一筆 Claude API 額度，月底作廢，只付用 API key 跑的 `claude -p`；2026-11-24 週用量快見底、API 額度沒動，但自動駕駛與無人值守派出去的工作仍全扣訂閱。目的是非互動派工先扣 API 額度，用完或過期自動退回訂閱。
- feat(agent-dispatch)：新派工對象 `claude-api`（同一支 `claude`、以 API key 計費）。key 來源由 `AGENT_DISPATCH_CLAUDE_API_KEY_CMD` 指定（shell 指令、stdout 印 key），只進子程序的 `ANTHROPIC_API_KEY`，不落檔、不進 argv。top 等級訂閱優先（claude-api 排 claude 後），standard／cheap API 優先（排 claude 前）；額度不足與認證失敗封鎖 24 小時並改派；pane 一律以 claude 開並清 key。沒設 key 來源時行為與以前相同。
- feat(agent-mesh-check)：第 2 層驗 claude-api（取 key 失敗記 fail）；第 1 層沒設 key 來源記略過；第 3 層互叫排除 claude-api。
- fix(agent-dispatch)：額度判定認得 claude 實際輸出的單行 `Credit balance is too low`；key 判定認得 `Your ANTHROPIC_API_KEY belongs to a disabled organization`；取 key 失敗（ask、bg）封鎖 claude-api 1 小時，pick 不再一直挑它；「有設 key 來源」統一由 `hasKeyCmd` 判斷（trim 後非空，與 mux.py 一致），純空白視為沒設。
- fix(agent-mesh-check)：第 3 層 driver 改用 `cliEnv`，key 指令與主 session 的 `ANTHROPIC_API_KEY` 不再傳給 driver。
- docs：SKILL.md 補「沒綁卡」；cli-notes 更正 hc 為 Herdr.app，補 macOS 鑰匙圈首次授權提示。
- test：`agent-mesh.test.mjs` 補 `findBins`；`dispatch.test.mjs` 補單行額度、disabled organization、取 key 失敗封鎖、空白 key 來源。

## [0.37.1] - 2026-11-24

起因：換 session 時 handoff 的 `self-rotate.sh` 把接回訊息連送三次，新 session 多收兩則同樣的指示。接回訊息開頭是「讀 <長路徑>」，路徑沒有空白、整段換到下一行，畫面上找不到連續的前 10 個字，腳本誤判沒送出而重送到上限，log 最後記「失敗」。
- fix(handoff)：`self-rotate.sh` 比對接回訊息時，畫面與訊息都先去掉空白與換行。
- test：`tests/self-rotate.sh` 補「第一個字後面就折行」情境（herdr、hc 兩種後端）。

## [0.37.0] - 2026-11-23

起因：回饋佇列 20261120090428-e08e5f（retrospective 20261123-feedback-plugin-handoff R2）——經 Herdr.app（hc）派的 claude worker 用的是 core 的環境，沒有 `~/.zshenv` 裡的變數；專案 `.mcp.json` 引用的 `${TOOL_MCP}` 變成空值，MCP 啟動 ENOENT，一張票的 db-check 靜默略過、另一張停下。
- feat(agent-dispatch)：`mux.py spawn` 讀 `--cwd` 的 `.mcp.json`，裡面引用的 `${VAR}`（含 `${VAR:-預設}`）若在呼叫者環境、又沒用 `--env` 指定，就自動帶給 worker；hc 與 herdr 後端都適用。
- test：`test_mux.py` 補 `test_spawn_carries_mcp_json_vars`。

## [0.36.2] - 2026-11-23

起因：plugharbor#74——Windows 上 Codex 跑 toolkit 的 plugin hook 一律「timed out after 5s」。Codex 以 `powershell -Command`（會載入使用者 profile）並行跑同一事件的所有 hook；實測載入 profile、並行 6 支 python hook 要 5.49 秒。
- fix(hooks)：`run-py.sh` 在 Windows（Git Bash／MSYS，看 `MSYSTEM`）直接 exec PATH 上第一個不在 WindowsApps 的 python，不先試跑；WindowsApps 下的（可能是 Store 假執行檔）與其他平台照舊先試跑。同條件並行 6 支降到 3.81 秒、單支 2.46 → 1.84 秒。
- fix(hooks)：`hooks.json` 的 timeout 5 → 15、10 → 20 秒（SessionEnd 的 3 秒不動，Codex 本身封頂 3 秒）。只在 hook 卡住時才會等到上限。
- test：`test_tower_hooks.py` 註冊斷言同步新 timeout。

## [0.36.1] - 2026-11-23

起因：跨 CLI 派工審查發現，舊主將若因額度無法回應，現有流程可能來不及留下交接紀錄。

- docs(agent-dispatch)：區分升級協作者與更換主將；長任務分階段保存交接紀錄，並在確認原主將停寫、接手方收到後才移交寫入權。

## [0.36.0] - 2026-11-23

起因：plugharbor#72——Codex／agy／pi 看不到 Claude Code 的 auto-memory，跨 CLI 接手時少了專案教訓。使用者 2026-11-23 裁決只做唯讀，寫入留給 Claude。
- feat(hooks)：新增 SessionStart `memory-context.py`：從 cwd 往上找 `~/.claude/projects/<slug>/memory/MEMORY.md`（slug＝路徑非英數字元換 `-`），取前 200 行唯讀注入，並註明不要新增、修改或刪除記憶檔；transcript 在 `~/.claude/` 下（Claude 自己）或找不到索引時不輸出。Codex、agy 經 plugin `hooks/hooks.json` 載入；agy 的 payload 沒有 cwd（用 `workspacePaths[0]`），輸出改用 agy 的 `injectSteps` 格式。實機（Windows）：agy、pi 通過；Codex 的 toolkit plugin hook 在 Windows 一律 5 秒逾時，未注入（既有問題，另案）。
- feat(pi)：新增 extension `pi/memory.ts`，以同規則在 `before_agent_start` 寫進 `claude-memory` prompt 區段。
- docs：README hook 表、`docs/agent-parity.md` 對照表補這一列。
- test：`hooks/tests/test_memory_context.py`。

## [0.35.0] - 2026-11-23

起因：plugharbor#70——Windows 的 session 由 Mac 的 Herdr.app 遠端顯示時，`mux.py` 只問本機 `herdr-app`（本機沒開 app）判成沒視窗，worker 不擺放、在 Mac 跳成獨立視窗。
- feat(agent-dispatch)：`mux.py` 本機沒視窗時，到 `hc machine ls` 已連線的機器跑 `hc exec --on <機器> -- herdr-app ls` 找主 session（位址如 `msi/t2h`），找到唯一一處就經 `app_layout.py`（新環境變數 `HERDR_APP_ON`）擺進那邊的主 tab；`env` 多回 `window_on:<機器>`。
- fix(agent-dispatch)：hc `send` 對 turn 0 的 worker 回 `started:false` 時，再看至多 15 秒，turn 前進或轉 working 就回 `working`（pi 實測送出後 5 秒以上才轉 working，原本誤報 blocked）。
- fix(agent-dispatch)：Git Bash 呼叫時 MSYS 把 `--text /clear` 改寫成 `C:/Program Files/Git/clear`，`mux.py send` 開頭是 MSYS 根目錄就還原成 `/`。
- test：`test_mux.py` 補遠端擺放、`window_on`、started:false 轉 working、MSYS 還原；`tests/app_layout.sh` 補 `HERDR_APP_ON`。

## [0.34.1] - 2026-11-23

起因：2026-11-23 Windows 實機驗證 agy guard 時發現 `git -C <路徑> add -A` 不會被擋——`git-add-all`、`git-destructive` 的 regex 要求 `git` 後面直接接子命令，四家 CLI 都可經前置參數繞過。
- fix(guards)：兩條 git guard 允許子命令前出現 git 全域參數：`-C <路徑>`、`-c <k=v>`、`--git-dir`、`--work-tree`、`--namespace`（值可加引號、可用 `=`），以及 `-P`、`--no-pager`、`--paginate`、`--bare`、`--no-replace-objects`、`--literal-pathspecs`。
- test：`hooks/tests/test_guard.py` 補 deny 7 個、ask 4 個、放行 3 個。

## [0.34.0] - 2026-11-23

起因：2026-11-23 在 Windows 的 Herdr.app 驗證 codex／agy／pi 與 Claude Code 對等，`git add -A` 只有 Claude 與 Codex 擋得下：agy 的 payload 是 `toolCall.name／args`、輸出要 `decision／reason`，guard.py 不認得；pi 沒有 hook，toolkit 只出 skills。
- feat(hooks)：`guard.py` 支援 agy（Antigravity CLI）。`run_command`→Bash（`CommandLine`）、`write_to_file`→Write（`CodeContent`）、`replace_file_content`→Edit（`ReplacementContent`）、`multi_replace_file_content`→MultiEdit；輸出改成 `{"decision","reason"}`；沒有 `CLAUDE_PLUGIN_ROOT` 時退回 guard.py 所在 plugin，專案目錄取 `cwd`／`workspacePaths[0]`。格式依 https://antigravity.google/docs/hooks.md，Windows 實機 agy 1.5.14 驗證擋下 `git add -A --dry-run`。
- feat(pi)：新增 pi extension `pi/guard.ts`（package.json `pi.extensions`）。`bash`／`powershell`／`write`／`edit` 經 `pi/guard-core.mjs` 換成 Claude 形狀交給同一份 guard.py；deny 擋，ask 有介面就確認、沒介面擋；找不到 python、逾時、輸出看不懂一律放行（與 hook 端 fail-open 一致）。
- test：`hooks/tests/test_guard.py` 補 agy 6 個；`pi/guard-core.test.mjs`（5 個）。

## [0.33.0] - 2026-11-23

起因：docs/retrospective/20261123-implement-bypass/report.md（R1）——lifecycle:implement 在 22 個照規格實作的 session 只被叫到 2 次，superpowers 的 writing-plans → executing-plans／subagent-driven-development 自動交接與派工 worker 都繞過入口；上一版改 description 與措辭已失敗。
- feat(hooks)：新增 `implement-gate.py`（PreToolUse，matcher `Skill`）。攔 `superpowers:writing-plans`、`executing-plans`、`subagent-driven-development`：cwd 所在 git root 有 `.plugharbor/lifecycle.yml`、本 session transcript 沒叫過 `lifecycle:implement`、也沒擋過時，第一次 deny 並提示先叫 lifecycle:implement；重叫同一個 skill 即放行（以 `~/.claude/implement-gate/<session_id>` 狀態檔記「已擋過」）。沒有 lifecycle.yml（沒裝 lifecycle）的 repo 不作用；transcript 讀不到或解析不了、session_id 缺漏、狀態檔寫不進去一律 fail-open。
- test：`hooks/tests/test_implement_gate.py`（10 個）；`test_agent_model_guard.py` 的 python hook 數量 28 → 29。

## [0.32.1] - 2026-11-20

起因：prompt-audit（目標 Opus 5.5）查出 `claudemd-reviewer` 的檢查清單要求每條指示用 MUST/NEVER，會鼓勵受審的 CLAUDE.md 疊加大寫加壓詞，新模型會過度套用；使用者 2026-11-20 裁決直接修。

- fix(agents)：`claudemd-reviewer` 改成要求加壓詞少用、旁邊附理由，指示用具體條件（IF…THEN）以一般語氣表達；刪掉沒有出處的「text alone is ~70% compliance」。

## [0.32.0] - 2026-11-19

起因：2026-11-19 某 workspace 盤點出 AI agent 留在各專案的暫存約 9.3 GB（規格鏈 worktree 1.9 GB、978 MB 測試 log、含 cookies 的拋棄式 Chrome profile、成品只在 `.tmp` 的工作區），沒有機制提醒，只能事後人工清。設計：`docs/superpowers/specs/2026-11-19-agent-scratch-lifecycle-design.md`（使用者 2026-11-19 裁決四段組合與五題參數）。
- feat(hooks)：新增 `scratch-ledger.py`，帳本在 `~/.claude/scratch-ledger/`，hook 與腳本本身不刪檔。PostToolUse（`Write|Edit|MultiEdit|NotebookEdit|Bash`）碰到新的 `.tmp/<單位>`、`.superpowers/<單位>` 就記到本 session，並提示 agent 用 `mark` 補用途與期限（`1d`／`7d`／`handoff`，預設 7 天、從最後使用起算）。SessionEnd 記大小（0.5 秒內量不完標 partial）。SessionStart `startup` 時把本專案已過期的列出來，叫 agent 處理完第一個請求後用一題複選問刪哪些（依大小取前 4 個；worktree 改用 `git worktree remove`；含 git repo、pptx／docx 等成品檔、或超過 2000 項沒看完的會標警示；指令裡的路徑一律 shlex 加引號）。沒勾的 `keep` 7 天，每專案每天最多問一次；還有 session 在用的、交接檔（`handoff`、以 `/clear` 結束、含 `handoff.md`）不列。距上次掃描滿 7 天或磁碟可用不到 20 GB 時，提議跑 `sweep`：列出沒標記且 14 天沒動的、session 沒正常結束的、14 天沒動的交接檔，只讀不刪。
- test：`hooks/tests/test_scratch_ledger.py`（43 個）；`test_agent_model_guard.py` 的 python hook 數量 25 → 28。

## [0.31.0] - 2026-11-19

起因：一場 4 小時 40 分的麥克風錄音，`record stop` 合併後 5 分鐘分段全數保留，素材夾 1.08 GB 有一半是重複；合併的 WAV 也比無損壓縮大一倍。
- feat(transcribe)：`record stop` 合併成 `recording.flac`（無損，原為 `recording.wav`），以 ffprobe 核對合併長度與分段合計（誤差 1 秒內）後刪除分段與 `segments.txt`；長度不符回 exit 3、分段保留。live 還在轉錄時分段先保留，`live finished` 後再跑一次 `stop` 清掉；已清過再跑回報「已合併過」。`start` 遇 `recording.flac` 或舊的 `recording.wav` 都拒絕。測試 `test_stop_keeps_segments_when_length_mismatch`、`test_stop_keeps_segments_while_live_running`、`test_stop_again_after_cleanup_is_noop`、`test_concat_encodes_flac`。
- 呼叫端注意：輸出檔名改為 `recording.flac`，引用 `recording.wav` 的副本與說明要跟著改。

## [0.30.0] - 2026-11-19

起因：Formwright 自動駕駛期間兩筆 skill 摩擦回饋（2026-11-19）。
- feat(tower)：`takeoff --proxy` 代管航班。主控替 Agent tool subagent 登記時，subagent 不送心跳，航班 30 分鐘後被判 lost，與真斷線分不出來；代管航班只在 worktree 不存在時才算 lost，radar 標 `flying*`。SKILL.md 寫明收尾用 `release --id`。測試 `test_proxy_flight_not_lost_by_stale_beat`。
- fix(agent-dispatch)：ask.mjs 對 codex 的最終答案另存 `.answer.md`，stdout 指向它；SKILL.md 寫明 `.out.md` 是整段執行紀錄（可達數百 KB）、重讀結論讀 `.answer.md`。原本只印答案、紀錄存 `.out.md`，但說明只寫「全文在 .out.md」，主控去讀 400KB 的紀錄。
- 刪減候選：兩處皆為增量一行，tower 已知限制與 agent-dispatch 判讀段逐條看過，沒有可合併的重複項。

## [0.29.1] - 2026-11-18

起因：無人值守中收到 subagent 交回，`disabled-skills.py` 的 UserPromptSubmit 因內文提到 migration 要求用 AskUserQuestion 問啟用 database:migration，但那不是使用者訊息、使用者已睡（2026-11-18）。
- fix(disabled-skills)：訊息以 `<task-notification` 開頭（subagent／背景工作交回）或 `AGENT_DISPATCH_UNATTENDED=1` 時，改提示「不要問、不要啟用，需要就記進回來報告待決」。
- test：`test_disabled_skills.py` 新增兩個測試；`run_raw` 清掉環境變數 `AGENT_DISPATCH_UNATTENDED`，避免在無人值守 session 跑測試時誤判。

## [0.29.0] - 2026-11-18

起因：user 層規則早寫「需要我決定的事一律用 AskUserQuestion」，跑 brainstorming 時 agent 仍照 skill 用一段文字一題一題問，使用者回「你怎麼沒用 AskUserQuestion 問我」（2026-11-12，feedback-review 回饋佇列）。同義條文已失效，改成機制。
- feat(hooks)：新增 Stop hook `text-question-guard.py`：去掉程式碼與 inline code 後，回覆最後一段（略過「建議 session 標題」行）有一行以「？」或「?」結尾、且這回合沒呼叫 AskUserQuestion，就擋下一次，要求改用 AskUserQuestion 或把結尾改成陳述句。無人值守 worker（`AGENT_DISPATCH_UNATTENDED=1`）不管；`stop_hook_active` 時放行。以近 30 天 1481 個主 session 回合重播，擋下 8 次，抽查全是真的用文字問使用者，未見誤擋。
- test：`hooks/tests/test_text_question_guard.py`（10 個）；`test_agent_model_guard.py` 的 python hook 數量 24 → 25。

## [0.28.2] - 2026-11-18

起因：Windows 桌機的 Herdr.app 終端跑 `mux.py env` 直接丟 `AttributeError: module 'socket' has no attribute 'AF_UNIX'`（`core_running()`，2026-11-18 重現），Windows 上所有經 mux.py 的派工都不能用。另外 `spawn` 用 `env -u …` 當 argv 前綴（Windows 沒有 `env`），`app_layout.py` import `fcntl`（Windows 沒有）。
- fix(mux.py)：Windows 判斷 core 改用 `hc server status --json`（hc 官方：Windows 上不會啟動 core；Unix 照舊 connect socket）；`spawn` 改用 Python 包一層取代 `env -u`（清掉污染變數、設 `--env`、忽略 Ctrl+C、轉傳 exit code；hc 仍認得底下 agent 的狀態）；沒有 `ps` 時祖先不明照預設；core 沒跑的提示在 Windows 改成開始選單。
- fix(app_layout.py)：Windows 沒有 `fcntl`，臨界區改用 `msvcrt.locking`。
- test：`test_mux.py` 新增以 `sys.platform`／假 socket 模擬 Windows 的 8 個測試；Windows 桌機在 Herdr 終端實跑 env／spawn／send／read／alive／session／wait／close 與 `--env` 傳遞全過，Mac 回歸也過。

## [0.28.1] - 2026-11-18

起因：Windows 桌機的 Codex 0.169.1 每次問答都出現 14 個 `Hook failed / hook exited with code 1`（2026-11-18 實測）。Windows 的 Codex 經 PowerShell 跑 hook，PATH 上沒有 `sh`（Git 的 sh.exe 沒加進 PATH）；`bash` 解析成 WSL，讀不到 `C:/` 路徑。另外 Windows clone 預設 `core.autocrlf=true`，`run-py.sh` 變 CRLF 後找不到腳本，就算找到 sh 也會靜默不跑。
- fix(hooks)：`hooks.json` 每條 hook 加 `commandWindows`（PowerShell 5.1 相容）：UTF-8 讀 stdin，依序找 Git for Windows 的 `sh.exe`（`notification.sh` 找 `bash.exe`），找不到一律 exit 0（fail-open，同 `run-py.sh`）。Codex 在 Windows 只跑這個欄位，Claude Code 不受影響。做法照 sdlc plugin 已在 Windows 驗證過的 `codex-hooks.json`。
- fix：repo 根新增 `.gitattributes`（`*.sh text eol=lf`）；`run-py.sh`、`notification.sh` 更新註解，讓既有 Windows clone pull 後以 LF 重新取出。
- test：`hooks/tests/test_hooks_windows.py`：每條 `commandWindows` 都等於樣板、bash 腳本用 Git Bash、`.sh` 無 CR；Windows 上另外實跑（python hook 有輸出、通知 exit 0、找不到 sh 時 fail-open）。
- test：`test_agent_model_guard.py` 的 python hook 數量 23 → 24（0.28.0 新增 `herdr-tab-title.py` 時漏改，HEAD 上就已失敗）。

## [0.28.0] - 2026-11-18

起因：改用 Herdr.app 後，分頁名稱固定是「Claude Code」或編號，不跟 Claude 的 session 標題（內建 ai-title、`auto-session-title` 套用的 /rename）走，看起來像沒在改名；標題其實有寫進 terminal title（`hc get` 查得到），只是 Herdr.app 分頁不顯示。
- feat(hooks)：新增 Stop hook `herdr-tab-title.py`：在 Herdr.app 內（有 `HC_TERMINAL_ID`）每回合結束把 terminal title 用 `herdr-app do tab.rename` 寫成分頁名稱；只改預設名稱（空、編號、「Claude Code」）或上次自己寫的，手動命名不覆寫；分頁有多個 terminal 時只認第一個，worker 不改主分頁。測試 `hooks/tests/herdr-tab-title.sh`。

## [0.27.0] - 2026-11-18

起因：用短問答（唯讀）派 codex 審查（medium、總時限 1500 秒），codex 說明計畫、讀了 3 個檔後 24 分鐘沒有任何輸出，直到總時限才被中斷、沒交出結論；同一天類似情況 3 次，主控只能等滿總時限才知道卡住。
- feat(agent-dispatch)：`ask.mjs` 新增 `--idle-timeout <秒>`（預設 480，0 關閉）：子程序連續這麼久沒有輸出就中斷、exit 124，訊息「連續 N 秒無輸出，判定卡住」，已收到的輸出照逾時路徑寫入 `.out.md`；卡住不觸發額度改派。`clis.mjs` 的 `run()` 加 `idleMs`／回傳 `idle`。SKILL.md 補說明；總時限 `--timeout` 不變。

## [0.26.3] - 2026-11-18

起因：用短問答（唯讀）派 codex 審查，範本要求「輸出寫到結果檔」，唯讀沙箱寫不了，每次都回報「唯讀與寫入衝突」；範本又沒有範圍與時限，codex 以 high 大範圍讀檔（輸出 8–13 萬字元），三次都逾時沒交出結論；改窄範圍＋限時＋medium 後一次就交付。
- review-prompt 範本：短問答改「結果在回覆中交付」，長任務才寫結果檔；加「範圍」欄與限時。
- SKILL.md 審查：要給範圍與時限，逾時先縮範圍或降 effort，仍逾時退回同家審查。
- ask.mjs：唯讀指示補「結果在回覆中交付」；逾時時一律把已收到的輸出寫入 `.out.md`。

## [0.26.2] - 2026-11-17

起因：自動駕駛一段約 2200 行後端工作花約 5 小時（設計已很細仍另寫計畫再審、每個子單元走全套審查與 CI）；跨家族審查指出 1.19.0 的免計畫與續派原實作者規則沒有接通其他流程。

- docs(agent-dispatch)：`skills/agent-dispatch/SKILL.md` 第 6 節收工步驟加例外：無人值守或自動駕駛的實作者要等審查與修正（續派原實作者），保留到該段修正完成才關，並在帳本記 worker id／session；與 `workspace` 1.19.1 的資源規則同步。frontmatter description 不變。

## [0.26.1] - 2026-11-17

- fix(tower)：`--paths` 改為 `action="extend"`，takeoff 與 amend 重複給旗標時合併（amend 仍是整份取代）；`match()` 對不含 `*` 的路徑視為目錄前綴（`a/b`、`a/b/` 涵蓋其下全部），`_in_scope`、重疊判斷與共用跑道比對一併生效。SKILL.md 補一句用法。測試 `test_tower.py` 新增 3 項。
- 起因：自動駕駛起飛時下 `--paths backend/src --paths backend/tests`，航班只留下後者；落地 land-check 回 10，把兩個目錄下所有檔都判成超出範圍，只好 override。

## [0.26.0] - 2026-11-17

- feat(hooks)：新增 PostToolUse hook `send-retry-hint.py`（matcher `SendMessage`，測試 `hooks/tests/test_send_retry_hint.py`）：回報「No agent named …」時注入提示，要發送方用 ListAgents 找同一個 ref 的目前名稱重送一次，仍失敗才照原指示寫 undelivered。送不到時觸發的是 PostToolUse（`tool_response.success=false`），不是 PostToolUseFailure（`claude -p` 實測）。`agent-dispatch` SKILL 步驟 1「送不到…不重試」改寫成同義的重送一次。
- 起因：送達比對的是名稱；收件方派工後改名就送不到。11-01～11-17 共 5 起（含 2026-11-17 self-rotate 接手回報失敗），10-21 派工批次 61 次；SKILL 既有的「先用 ListAgents 取位址」擋不住（`docs/retrospective/20261117-reply-address/`）。

## [0.25.0] - 2026-11-17

- feat(agent-dispatch)：新增 `skills/agent-dispatch/scripts/mux.py`（與 `test_mux.py`），把派工需要的動作（env、spawn、send、wait、read、alive、session、close、attach-hint）收斂成一支轉接腳本，後端為 Herdr.app（`hc`）或 herdr TUI；狀態統一映射成 `done|idle|working|blocked|error|timeout|gone`。核心行為：兩組環境變數同時存在時看誰的終端是最近祖先；core 沒跑（直接連 socket 判斷，不經 hc）時回 `core_not_running` 且不呼叫任何 hc；`hc send` 前移除 `HC_TERMINAL_ID` 以免訊息被包成 `<hc from>`；`hc run` 的 CLI 先解成絕對路徑（core 的 PATH 不同）、加 `--no-notify`、以 `env -u …` 前綴清掉繼承的污染變數；`done` 與 `idle` 都視為輪次結束。本版只含腳本與測試，skill 文件、hook、self-rotate 尚未改用它。
- feat(agent-dispatch)：新增 `skills/agent-dispatch/scripts/app_layout.py`（`place`，測試 `tests/app_layout.sh`），`mux.py spawn` 在 Herdr.app 視窗開著時把 hc worker 放進主 session 所在 tab：第 1 個從主 pane 往右切，之後只切最新的 worker pane（輪流 down／right），主 pane 不再被切、始終不小於任一格；第 7 個起 `terminal.keep --terminal <t>` 不帶 place（開新 tab，tab 內只有 worker），不重排；`place` 以 flock（`${XDG_STATE_HOME:-~/.local/state}/plugharbor/app-layout.lock`）序列化 ls→focus→keep→還原 focus，避免並行派工時 focus 互相覆蓋。app 沒有指定比例的指令，只能對半切，所以版型與 TUI 的 `PLANS` 不同。放完把 focus 還給主 pane。視窗沒開或主 pane 不在視窗內，worker 照跑、回 `visible:false`。`window` 判斷改為只有 `herdr-app status` exit 2 且訊息含 `no Herdr window` 才算沒開，其他失敗回 `{"error":"window_error"}`（`env` 與 `spawn` 皆然，`spawn` 在 `hc run` 之前判斷）。
- 起因：使用者 2026-11-17 轉用 Herdr.app，派工流程在 app 內無法開 worker。本分支的後續改動（文件、hook、self-rotate）併在同一版。
- feat(hooks)：`herdr-env-context.py` 在 `HC_TERMINAL_ID` 存在時，把 SessionStart 輸入的 `session_id` 寫到 `${XDG_STATE_HOME:-~/.local/state}/plugharbor/hc-sessions/<HC_TERMINAL_ID>`（`/clear` 會覆寫）；讀不到 stdin 或 JSON 壞掉時略過記錄，原輸出與 exit 0 不變。`mux.py session` 的 hc 分支改為 `hc get` 取 address 再讀此檔，沒有檔回 `null`。
- feat(hooks)：「在不在 herdr 內」改為 `HC_TERMINAL_ID` 非空，或 `HERDR_ENV=1` 且 `HERDR_PANE_ID` 非空（與 `mux.py detect_backend` 一致，`tests/test_mux_parity.py` 對照）：`herdr-env-context.py`（注入文字改為不綁變數名、長度不增）、`compact-context.py`（handoff 提示）、`notification.sh`（Herdr.app 內不發桌面通知，`tests/notification-herdr.sh`）、`bg.mjs detectEnv`。`clis.mjs scrubEnv` 另濾掉 `HC_TERMINAL_*`、`HC_SCOPE`、`HERDR_SOCKET_PATH`、`HERDR_TAB_ID`、`HERDR_WORKSPACE_ID`，拋棄式 CLI 不能冒用主 session 身分。
- feat(handoff)：`skills/handoff/scripts/self-rotate.sh` 改經 `mux.py`（找不到同目錄複本時用 `agent-dispatch/scripts/mux.py`），herdr TUI 與 Herdr.app（hc）都能換新；與 workspace unattended 的副本保持一致，`tests/self-rotate.sh` 兩種後端各跑一組情境（hc 版另驗 send 時環境沒有 `HC_TERMINAL_ID`、core 沒跑不呼叫 hc）。
- docs(agent-dispatch)：`SKILL.md` 第 5、6 節、`skills/agent-dispatch/references/herdr-long-task.md`、`skills/agent-dispatch/references/background-worker.md`、`handoff/SKILL.md` 改用 `mux.py` 動作（`env`／`spawn`／`send --file --wait`／`read`／`alive`／`session`／`close`／`attach-hint`）：判斷「在不在 herdr」改成 `mux.py env` 的 `backend` 不是 `none`，開 worker 不再手動切 pane 與跑 `herdr_layout.py`（`spawn` 處理版面），狀態判讀改看 `status`（`done|idle|working|blocked|error|timeout|gone`）；`herdr-long-task.md` 的安裝、升級、`protocol_mismatch`、server 重啟、獨立 tab、收工重排收進「TUI 專屬」小節，另加「Herdr.app（hc）」小節（四種 CLI 原生回報狀態、codex 需 `--no-daemon`、`hc update`、core 重啟只能請使用者做、core 沒跑請從 Dock 開 app）。frontmatter description 不變。
- feat(guards)：新增 `hc-run-agent`（deny）擋 `hc run … claude|codex|agy|pi`（`mux.py spawn` 是唯一啟動 agent 的入口，直接 `hc run` 會漏帶 model／effort 並繞過 PATH 解析、環境清理與版面），`tests/test_guard.py` 補正反案例；`herdr-pane-run-agent`、`herdr-tab-create` 的說明文字改指 `mux.py spawn`。`worker_ctx.py` 說明改指 `mux.py session`，README 同步。
- fix(agent-dispatch)（最終審查）：(1) `mux.py session` 在 hc 讀不到 session 檔時回 `{"session":null,"hint":…}`（hc 下需本 plugin 的 SessionStart hook）；(2) hc 的 `send` 在目標 `turn == 0` 時先 `hc wait --json --timeout <min(--timeout, 60)>`（spawn 剛回傳 status 仍是 null，約 1 秒後才 idle）再加 `--if idle`，status 仍不是 idle（多半停在啟動對話框，此時 status 是 null）就不送，回 `{"status":"blocked","hint":…}` 且不重試，SKILL.md 步驟 2 對應改寫；(3) TUI `spawn` 先用 `herdr pane layout` 數主 tab 的 worker，已滿 6 個就 `herdr tab create --cwd … --label <名稱> --no-focus` 開新 tab、在 `root_pane` 起 CLI，不再把主 session 切小；(4) `env` 的 `herdr-app status` 非「沒視窗」失敗改回 `window:false` 加 `window_error`（`spawn` 仍擋）；(5) hc 狀態映射：已結束且無狀態 → `gone`，`ended:false` 且 `reason` 為 `message` → `timeout` 並把 `reason` 放輸出上層；(6) 刪除 `app_layout.py` 沒有呼叫端的 `relayout`；(7) SKILL.md 補 hc 終端名稱限制（1-32 字、`a-z 0-9 - _`），`herdr-long-task.md` 輪詢改回 `read | tail -24`，guard 與 README 的第 7 個 worker 說法與實作一致。
- fix(handoff／hooks／guards)（最終審查）：`self-rotate.sh` 判斷 `/clear` 生效改為「session id 非空且與換之前不同」，讀不到不算成功；`herdr-env-context.py` 寫 hc-sessions 改為先寫暫存檔再 `os.replace`；`hc-run-agent` 允許 CLI 名稱前有路徑（`hc run --bg /x/bin/pi` 也擋，`--cwd /w/pi` 不誤擋），guard 說明改指 agent-dispatch skill 的 scripts 目錄下的 `mux.py`（不寫 `${CLAUDE_PLUGIN_ROOT}`），evidence 引用 herdr-pane-run-agent 的同類事故；`notification.sh` 註解改為 Herdr.app 比照 TUI 不發、app 是否自帶通知未驗證。
- fix(agent-dispatch)（實機驗收）：`app_layout.py` 的 `terminal.keep` 遇到 `no running terminal` 時重試（最多 10 次、間隔 0.3 秒）。實機上 `hc run --bg` 剛回傳、app 還沒看到新終端，第一次放置必定失敗，worker 變成 `visible:false` 不在畫面上。
- fix(agent-dispatch)（實機驗收）：`mux.py send` 遇到 hc 回 exit 9（agent 停在對話框或提示，打字會回答它）改回 `{"status":"blocked","hint":…}`，不再是 `backend_error`；實機上 agy 開頭的「Auto 模式已成預設」提示就會觸發。

## [0.24.1] - 2026-11-16

- fix(auto-session-title)：建議標題只認行首（可帶縮排、引言、清單或粗體符號）的「建議 session 標題…：/rename」行，句中引用這個句型不再套用；測試補第 7 項。起因：2026-11-16 一個 session 說明這支 hook 時寫了「…「建議 session 標題：/rename …」，要等你下一次送出訊息…」，下一次送出時整段被當成標題，session 改名成「…」，要等你**下一次送出訊息**才會套用…」。

## [0.24.0] - 2026-11-15

- feat(tower): 新增 `tower` skill 與 `skills/tower/scripts/tower.py`（航班登記表 takeoff／amend／beat／radar／override／landed／land-check／release），並新增三支 hook：`tower-context.py`（SessionStart 摘要在飛航班）、`tower-track.py`（PreToolUse／UserPromptSubmit 心跳、PostToolUse 記錄改動並提醒撞檔）、`tower-landing.py`（把東西落到預設分支前跑 land-check，超出範圍、撞檔、落後時擋下或詢問）。plugharbor 自用 `.plugharbor/tower.yml` 登記共用跑道；AGENTS.md「並行」條改成優先看 `tower.py radar`。起因：使用者實際遇過多 session 重工與衝突，未留文字紀錄（2026-11-15 裁決整套一次做完）。
- 實測 hook 延遲（macOS、Python 3.14，每次新開子程序）：beat ≈25.5 ms（100 次平均）、PostToolUse touch ≈25.1 ms（20 次）、beat 經 `run-py.sh` ≈50 ms、空 python 啟動 ≈10.5 ms。
- fix(tower)：整支分支審查修正（同屬 0.24.0）。`tower-landing`：merge／rebase 的目標分支或 push 的來源分支對到別班航班時（含已有自己航班、停在預設分支的 session，與沒有航班的主 checkout），改用那班航班做 land-check；預設分支上以本 worktree 航班 merge／rebase 視為同步，不套用超出範圍與落後；追蹤 `cd` 目標目錄（含 `git -C`、`~` 展開）。`tower-context`：摘要的在飛數排除失聯航班。`tower-track`：寫入前重讀，航班已 release／landed 就不寫，避免復活或改回 flying。`tower.py`：`land_check` 與重疊判斷排除 worktree 相同的他班（takeoff 無鎖造成的同 worktree 雙班）。起因：2026-11-15 整支分支審查（tower 實作完成後）。另含跨家族審查（agy）修正：`tower-landing` 模擬指令中的 `git checkout|switch <既有分支>`（`git checkout main && git merge feat/x` 算在 main 上落地）、預設分支上只有不指定 ref 或遠端預設分支才算同步（併入其他本地分支算落地，並比對其帶進來的檔）；`tower.py` 的 `beat --touched` 相對路徑以 cwd 為基準轉成 repo 相對路徑，`beat`／`amend`／`override` 寫入前重讀（已 release 或非 flying 不寫），`--paths` 反斜線轉正斜線；workspace `unattended` 的 takeoff 範例補必填的 `--goal`。
- 已知限制：`tower.yml` 只支援區塊式 `shared:` 清單；hook 指令解析是字串近似（引號內字樣會誤判，`env`／`sudo`／`bash -c`、`git pull`、`cherry-pick` 不涵蓋）；在預設分支上以本 worktree 航班 merge／rebase 只有不指定 ref 或目標為遠端預設分支才視為同步（不擋落後與超出範圍）；沒有 origin 的本地 repo 在預設分支上已 commit 的改動不計入核對；以他班分支為目標時該班未 commit 的檔也計入；`git push --all`／`--mirror` 與 upstream 為 main 的裸 `git push` 不核對；子 shell 內 `cd` 會外洩；beat／touch 寫入不加鎖；其他 CLI 沒有自動追蹤與硬擋（Codex 可能經 `hooks.json` 載入 hook，未驗證）。

## [0.23.4] - 2026-11-15

- fix(guards): 新增 `herdr-tab-create`（ask）與 `herdr-pane-run-agent`（deny）兩條 guard；`agent-dispatch` 補一行：替別的專案開不回報的長駐獨立 session 時也開新 tab，一樣用 `agent start` 帶模型參數。起因：2026-11-14～15 plugharbor 主 session 沒載入 agent-dispatch，兩次用 `herdr tab create`＋`herdr pane run <pane> claude` 開 session（重啟 Formwright 自動駕駛、lifecycle 3.0 試用），沒帶 model／effort、沒重排，也沒掛 worker 標記。

## [0.23.3] - 2026-11-15

- fix(retrospective): pi 的提問工具名改為 `ask_user_question`。起因：2026-11-15 lifecycle 3.0.0 在 Formwright 用 pi 試用，模型照 harness-terms 找 `ask_user` 找不到；已安裝的 `rpiv-ask-user-question` 擴充註冊的是 `ask_user_question`，參數與 `AskUserQuestion` 同格式，舊寫法的 `title`／`allowMultiple` 對照也不存在。

## [0.23.2] - 2026-11-14

- fix(agent-dispatch): `skills/agent-dispatch/scripts/ask.mjs` 問 codex 時改用 `-o` 把最後答案寫到獨立檔，只印答案；完整執行紀錄（stdout＋stderr，含 hook 訊息與 skill 原文）一律存到結果檔備查，並在答案後註明字元數與路徑。`skills/agent-mesh-check/scripts/clis.mjs` 的 `buildArgs` 加 `lastFile` 選項。起因：2026-11-14 產品化自動駕駛 session 回報 codex 審查的結果檔約 39 萬字元，答案還印兩次，主控只能 grep 最後一個「codex」行之後的段落。

## [0.23.1] - 2026-11-14

- fix(hooks): `reply-language-guard` 只掃最後一個回合起點之後的回覆。跨 session 訊息、subagent 交回、Stop hook 回饋都是 meta 的 user 列，也會開啟新回合；原本只從最後一則真正的提問算起，自動駕駛開場回合的一句英文在之後每個回合都被重擋。起因：2026-11-14 產品化自動駕駛 session 換新後，連續 5 個回合被同一句舊英文擋下（d 類回報）。

## [0.23.0] - 2026-11-14

- feat(handoff): 在 herdr 內（`HERDR_ENV=1`）寫完交接檔後自己換新：背景啟動 `skills/handoff/scripts/self-rotate.sh`，等 pane 閒置後送 `/clear`、`/reload-plugins` 與接續句，不必使用者手動清空。條件是使用者打了 `/handoff`、在 AskUserQuestion 同意，或無人值守；有還在跑的 subagent／背景工作／CI 等待就先等。不在 herdr 內照舊印接續句。腳本與 workspace plugin 的 unattended 換新腳本是同一份副本，測試會比對。
- feat(hooks): `compact-context` 壓縮後提示換新的時機：任務還沒做完、停在沒有背景工作的點才換，任務完成就不換；在 herdr 內指向 handoff 的 SKILL.md（使用者在場先問一次），否則建議使用者打 `/handoff`。版本落後提醒改成只陳述版本，做法統一看這句。
- fix(hooks): `compact-context` 的語言提醒明寫涵蓋工具呼叫的說明文字。
- 起因：2026-11-14 使用者指出換新 session 不只自動駕駛需要，要每個 session 自己判斷；使用者裁決在場先問一次、同意後自己跑完，只在任務中途的穩定點換。同日本 session 壓縮後 Bash 指令說明改用英文，原提醒只寫「回覆語言」。

## [0.22.0] - 2026-11-14

- feat(hooks): `compact-context` 壓縮後比對本 session 載入的 toolkit 版本與 `installed_plugins.json` 的已安裝版本，落後就提醒「告一段落時換新 session」；判斷不了就不提醒。
- feat(hooks): `ask-question-guard` 看到 `AGENT_DISPATCH_UNATTENDED=1` 就擋下 AskUserQuestion，叫 worker 照「（推薦）」做、把題目與選擇寫進結果檔的「主控裁決待確認」，不可逆操作寫進待決後停下。
- feat(agent-dispatch): 腳本一律用 skill 開頭的 Base directory，不 ls／glob 外掛快取；`reviewer` 正常回 JSON 且 `crossFamily: false` 才算湊不到別家，腳本報錯、印用法或輸出不是 JSON 算工具故障，重試一次仍失敗才同家審查並寫「工具故障，退回同家審查」；herdr pane 在無人值守時加 `--env AGENT_DISPATCH_UNATTENDED=1`。
- fix(agent-dispatch): `ask.mjs` 的封鎖到期時間改印本地時間並標時區（例：`2026-11-14 16:41（UTC+8）`）。
- 起因：2026-11-06～14 一個自動駕駛 session（壓縮 49 次）。壓縮後 Claude Code 已自動附上用過的 skill 與正確路徑，主控卻自己 glob 快取挑到舊版 0.9.3（沒有 `reviewer`），把報錯當成湊不到別家，之後十多段審查都悄悄降成同家；該 session 開了 9 天一直跑 0.13.0，漏了 8 版修正；11-08 worker 卡在選擇題，主控臨時寫自動按 Enter 的腳本；11-11 主控把 UTC 08:41 誤讀成本地時間、以為封鎖已過。

## [0.21.3] - 2026-11-13

- fix(hooks): `rm-scratch-allow.py` 先把同一條指令裡以純字面值賦值的變數代回（`S=/路徑; rm -rf $S/x`），重複賦值、在賦值前使用、前置環境變數寫法照舊不放行；多行指令換行後的 rm 原本被切成沒有目標的片段（只會多跳確認），一併修正。起因：使用者回報無人值守仍卡在 rm 確認（「A variable in this command can't be checked」）；重播 1270 條歷史 rm 指令，這兩項只多放行 2 條，其餘多是帶轉向、`$(…)`、迴圈變數的長指令，所以同時在 setup 範本拿掉 rm 的 ask 規則、交給 auto mode 判斷（deny 規則保留）。

## [0.21.2] - 2026-11-13

- transcribe、agent-dispatch、tidy-memory、retrospective、agent-mesh-check：description 壓到 160 字內（原 211～353 字），只留做什麼、何時用、觸發詞；細節在 SKILL.md 本文。起因：context-diet 量測五支合計每 session 約 1,070 tokens。
- user 層 rule `dispatch.md`（setup 範本）：模型等級枚舉縮成一句並指向 agent-dispatch 的 `routing.json`（權威本來就在那裡）。

## [0.21.1] - 2026-11-13

- fix(agent-dispatch): herdr 長任務的 cwd 信任檢查改為沿上層目錄找 `hasTrustDialogAccepted: true`，與 Claude Code 的信任繼承一致；原本只比對 cwd 本身是否出現在 `~/.claude.json`，沒開過的子目錄被誤判 missing，key 存在但未信任的反而判 ok。起因：開 worker 前誤判 yunguang-home 未信任（實際由上層 `/` 繼承），叫使用者先手動開一次 Claude Code，使用者已信任卻被多問一輪。

## [0.21.0] - 2026-11-13

- feat(hooks): 新增 `rm-scratch-allow.py`（PermissionRequest `Bash`）：`rm` 的每個目標解開 `..` 與上層 symlink 後都在暫存區（`<tmp>/claude-<數字>/<專案>/<session>/` 以下、路徑中的 `.tmp`／`.superpowers` 目錄以下），且整條指令只串 echo、cd、ls、grep、head、tail、cat、wc、不帶 `-i` 的 sed、`git status|log|diff|rev-parse|show|branch --show-current`，沒有 `$`、反引號、轉向、萬用字元時自動核准；其他不表態，照常跳確認。起因：自動駕駛與無人值守卡在 user 層 ask 規則（`rm -rf *` 等）的確認畫面，auto mode 也照跳；PreToolUse 回 allow 蓋不過 ask 規則（官方文件），PermissionRequest 回 allow 可放行（`claude -p` 對照實測）。以近一週實際 rm 指令重播，42 條中 17 條改為自動核准，其餘多是串了 heredoc、`git add`、`$(…)`（使用者回報）。

## [0.20.0] - 2026-11-12

- feat(hooks): 新增 `reply-language-guard.py`（Stop）：使用者最後一則提問以 CJK 為主，這回合卻有文字段在去掉程式碼、inline code、URL、路徑後含 3 個以上英文單字且沒有任何 CJK 字，就擋下一次，要求用使用者的語言重述結論。最後一則回覆在 Stop 觸發時常還沒寫進 transcript，所以另讀 payload 的 `last_assistant_message`。使用者在訊息裡明確指定要英文作答時也會擋一次（多一輪重述，第二次放行）。起因：0.19.0 的 `compact-context.py` 在壓縮後確實有注入，但 17:17 那次壓縮後仍連續 4 則英文回覆；以近兩天 transcript 重播，373 個中文回合中有 58 個含英文旁白（抽樣皆為真的英文，未見誤擋），漂移也不只在壓縮後（使用者回報＋feedback-review 回饋佇列 agent friction）。

## [0.19.0] - 2026-11-12

- feat(hooks): 新增 `compact-context.py`（SessionStart `compact`）：context 壓縮後注入一次「回覆語言、回合結尾格式、提問方式照使用者 CLAUDE.md 與 rules；摘要與續接提示的語言不代表要換語言」。起因：壓縮後接續無人值守，回報與 AskUserQuestion 連續多輪改用英文，直到使用者說「說中文」才發現；CLAUDE.md 早有「壓縮後也一樣」的文字，已證明擋不住，所以升級成 hook（feedback-review 回饋佇列 agent friction）。
- fix(hooks): `herdr-env-context.py` 注入句從「能用 subagent 就不開 pane」改為「長任務照判準表開 pane」，與 user 層 `dispatch.md` 同步。起因：這句被拿來推翻判準表的長任務列，一件數小時的實作被派成 subagent，跑 2h10m、context 31 萬，使用者無法 attach。注入字數比原本短。

## [0.18.2] - 2026-11-10

- tidy-memory Task 5 加「判定結果」：每組重複候選只判成合併／刪除其一／保留兩則，並註明換說法不算重複；Task 6 依此出題。
  起因：Windows 端 plugin-harvest（關鍵字 claude code memory management）評估後採納；判準概念借自 mem0 的記憶更新 prompt（Apache-2.0，只借概念，已記 `harvest-lock.json`）。
- tidy-memory「附帶事實」更正 claude-mem 描述：自動寫入 `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` 是 12.7.2 起的舊版行為，現行版（15.14.0）預設不動設定；「不要裝」的理由改為雙重注入 context 與改變 Read 行為。
  起因：同一次評估讀 claude-mem 原始碼，發現原描述過時。

## [0.18.1] - 2026-11-10

- fix(hooks): `dispatch-stop-guard.py` 的 block 輸出改用 `sys.stdout.buffer.write(... .encode("utf-8"))`，跟同目錄其他 hook 一致。起因：Windows 的 stdout 預設 cp950，Claude Code 以 UTF-8 讀，herdr worker 沒寫結果檔時看到的 Stop hook reason 整段亂碼，worker 讀不懂該做什麼；既有測試在 Windows 也因此 3 個 UnicodeDecodeError。

## [0.18.0] - 2026-11-09

- feat(hooks): `disabled-skills.py` 的 SessionStart 從完整清單改成一行名稱（`[toolkit] plugharbor 停用中：…`）；重開指令、SKILL.md 路徑、忽略指令改寫到 `~/.claude/disabled-skills/<專案雜湊>.md`，需要時才讀。用法也改了：agent 要先用 AskUserQuestion 問使用者（用它並重開／只這次用／不要），問過才用。新增 `disabled-skills.py ignore <項目> --cwd <專案>`：使用者回「不要」就寫進 `~/.claude/disabled-skills/ignore.json`，以停用的單位為準（整個 plugin 或單一 skill），而且只在當下專案生效；項目重新啟用時，自動從清單移除。起因：0.17.0 分不出「少用被 /doctor 關掉」和「刻意不要」（agent 會繞過使用者的決定去用），而且只要沒重開，就在每個 session、每個專案永遠注入，無法消掉。設計見 `docs/superpowers/specs/2026-11-09-disabled-skill-recovery-design.md`。
- feat(hooks): `disabled-skills.py` 加掛 UserPromptSubmit。使用者訊息命中停用 skill 的觸發詞才注入提示：觸發詞來自 SKILL.md 新的 frontmatter 欄位 `triggers`（單行 JSON 陣列，實測不會進 skill 清單），加上 description 裡「」括起的片語，長度不到 4 字的不算；英文字母不分大小寫，一則訊息最多 3 項。同一個 session 裡，同一項只提示一次；session 紀錄放在 `~/.claude/disabled-skills/sessions/`，7 天後清除。
- fix(hooks): 最終審查修正 5 項。
  - 忽略指令改用 `shlex.quote`：專案路徑含 `$(...)` 或 `"` 時，不會被 shell 執行，也不會把指令弄壞。
  - 設定檔存在但壞掉、或讀不到 marketplace 清單時，不清理忽略清單。之前遇到這種暫時性讀檔失敗，會清掉使用者回過的「不要」。
  - 英文片語兩端要求字邊界（`hangfire` 不會命中 `hangfires`）；description 裡不含空白的純英文單字（如 `commit`、`build`）不再當觸發詞。
  - 同 session 去重改以 `plugin:skill` 為單位，同一個停用 plugin 底下的多個 skill 都能被提示。
  - 專案根目錄優先用 `CLAUDE_PROJECT_DIR`，避免 session 內 `cd` 到子目錄後讀錯設定、對不上忽略清單。

## [0.17.0] - 2026-11-09

- feat(hooks): 新增 SessionStart hook `disabled-skills.py`。它依 user → project → local 設定，列出被明確停用的 plugharbor plugin（`enabledPlugins: false`）與被 `skillOverrides` 關掉的 skill，附重開指令（`claude plugin enable <p>@plugharbor --scope <層>`）和 marketplace clone 裡的 SKILL.md 路徑，agent 需要時當輪讀檔照做，再問要不要重開。沒有停用就不輸出。從沒啟用的專案層 plugin 不列，因為那是刻意不裝（例如專案自帶同類 plugin），列出來會誘導重複；只能手動叫用（`disable-model-invocation`）的 skill 也不列。user 層 rule（setup 的 home 目錄下 `shared/engineering.md`）「能力缺口」段同步改成依序找：先找 plugharbor（停用或沒裝的），再用 WebFetch 查 skills.sh 列候選，要安裝走 plugin-harvest，總長 384 → 377 字元。起因：在別的專案跑 /doctor 會把少用的 plugin 寫成 `false`，常寫在 user 層，所有專案一起失效；之後使用者或 agent 要用時，清單裡已經沒有它，也不知道它存在。

## [0.16.6] - 2026-11-09

- docs(agent-dispatch): §1 加「依風險升一級」：改動碰 `crossReview` 路徑樣式或超過 `maxLines` 行可用高一級，偏離查表結果時回報寫「升級理由：…」。§6 的 `herdr agent start` 範例固定帶 `-- <模型參數>`，並列出各家寫法。user 層 rule（setup 的 home 目錄下 `rules/dispatch.md`）同步加「派工帶模型」一行（派 Agent tool 時依等級表設 `model` 與 `effort`），新增 `setup/tests/dispatch-rule-sync.sh` 檢查它跟 `routing.json` 一致。起因是同家 subagent 從沒照等級表選模型、升級不記理由，還有 2 個 pane 啟動時沒帶模型參數。

## [0.16.5] - 2026-11-09

- docs(agent-dispatch): `skills/agent-dispatch/references/background-worker.md` 新增「macOS 防睡眠」：長任務期間不要蓋螢幕（Clamshell Sleep，caffeinate 擋不住）、要蓋就接電源加外接螢幕、`pmset disablesleep` 由使用者自己決定、怎麼查睡眠原因；`herdr-long-task.md` 加一行指路。起因是長任務跑到一半蓋螢幕又拔電源，Mac 睡了 2 小時、測試逾時。

## [0.16.4] - 2026-11-09

- docs(agent-dispatch): 派工 prompt 的共用規則加「授權範圍」：寫明可以改的 repo 與路徑，其他 repo 一律不動，沒寫明可以 push、發版就不做；herdr 收工步驟改成讀完結果檔就關 pane，不留著待命。起因是 worker 交回結果後 pane 沒收，worker 跑去另一個 repo 發版。

## [0.16.3] - 2026-11-09

- fix(agent-dispatch): 額度錯誤抓不到重置時間時，「out of credits」「insufficient credits」「refill」「billing」這類要人儲值的訊息改成封鎖 24 小時，其他維持 1 小時。之前一律 1 小時，codex workspace 沒額度時一小時後又被挑中，跑到一半才失敗。`quotaInfo` 在 `skills/agent-mesh-check/scripts/clis.mjs`，`dispatch.test.mjs` 補兩案例；SKILL.md 的手動延長規則改成只在封鎖到期後仍失敗時使用。

## [0.16.2] - 2026-11-09

- docs(agent-dispatch): 審查流程補三條規則：每次派審查前先跑 `route.mjs reviewer`，`crossFamily` 為 false 就直接走同家審查，不先送別家再等失敗；同家審查一律用新的 context；同一家同一天第二次遇到 workspace 沒額度時，手動延長封鎖到隔天（腳本預設只封鎖 1 小時）。新增 `skills/agent-dispatch/references/review-prompt.md` 審查 prompt 範本（第一輪整份審查、第三輪起定點核對）。起因是一夜的審查都寫死 `--to codex`，額度用盡後跑到一半才失敗。

## [0.16.1] - 2026-11-08

- fix(feedback-capture): 略過開頭是「唯讀任務」的訊息。agent-dispatch 派給 subagent 的唯讀問答 prompt 內文常含「漏掉」「不要再」「錯了」，被當成使用者糾正記進回饋佇列；`feedback-hooks.sh` 補「開頭命中不記、不在開頭仍記」兩案例。

## [0.16.0] - 2026-11-08

- feat(tidy-memory): 確認刪除的記憶檔不再直接刪，改搬到記憶目錄外的 `_gc_trash/<日期>/`，回報附搬回指令，使用者說「真刪」才清空；合併被併掉的檔也一樣。概念借自 affaan-m/ECC 的 config-gc（MIT）。

## [0.15.1] - 2026-11-06

- fix(retrospective): `--apply` 不再把當次情境寫進 skill。刪掉 P1 帶日期的標記、把 `apply-changes.md` 的事故段改寫成一句規則；`improvement-loop.md` 第 2 節新增「本文只寫通則，情境留在報告、帳本或 CHANGELOG」，`feedback-review` 一併適用。

## [0.15.0] - 2026-11-06

- feat(agent-dispatch): herdr pane worker 沒寫結果檔就結束時，Stop hook 也會攔一次。pane 開啟時帶 `AGENT_DISPATCH_RESULT` 與 `AGENT_DISPATCH_INTERACTIVE=1`；互動模式的提示是「做完就寫檔回報，還沒做完就不要寫、直接再結束一次」，避免等人回答時寫出「待決」的結果檔被當成完成。Ghostty 分割維持不設。
- fix: 修正 `dispatch-stop-guard.py` 註解誤寫 Ghostty 分割會設變數。

## [0.14.1] - 2026-11-06

- fix: `herdr-env-context.py` 與 `rules/dispatch.md` 的措辭會被讀成鼓勵開 pane，與「能用 subagent 就不開 pane」牴觸。改成只回答能不能開，該不該開仍照派工判準。

## [0.14.0] - 2026-11-06

- feat: 新增 SessionStart hook `herdr-env-context.py`。在 herdr 內時開場注入一行狀態，agent 不必為了確認能否開 pane 多跑一次檢查、再把它講給使用者聽；不在 herdr 內時不輸出。所有 source 都觸發（resume 可能換 pane，compact 會洗掉注入內容）。`rules/dispatch.md` 同步：有注明就直接開，沒注明才查，且檢查不單獨報告。

## [0.13.1] - 2026-11-06

- fix: Windows 的 Codex 上 11 支 python hook 全部沒跑。Codex 經 `powershell -Command` 執行 hook，`sh -c '…"…"…'` 內層的雙引號被 PowerShell 吃掉，sh 報語法錯誤。改成 `sh "${CLAUDE_PLUGIN_ROOT}/hooks/run-py.sh" <腳本>`，python3／python 的退路與 fail-open 移進新的 `hooks/run-py.sh`；測試鎖定指令只能有一層引號。

## [0.13.0] - 2026-11-05

- feat(agent-dispatch): `route.mjs pick <任務類型>` 只查不派，印出濾掉未登入與額度封鎖後的有序候選 JSON；`route.mjs reviewer <作者 CLI>` 照跨家族規則挑審查者。給要派同家 subagent、只需要知道模型的呼叫端（如 lifecycle:implement）用。

## [0.12.0] - 2026-11-05

- feat(retrospective): Step 3 歸屬表新增「重複出現的能力缺口」，列入轉交段並建議執行 `/research:plugin-harvest <領域關鍵字>`，不自動執行。

## [0.11.4] - 2026-11-04

- test: 並行上限測試在 CI（沒裝 claude）改放假 CLI 到 PATH；0.11.3 先檢查 CLI 是否存在，CI 上測不到上限。

## [0.11.3] - 2026-11-04

agent-dispatch 重新審查的 12 項修正：
- fix: 逾時殺整個程序樹（POSIX 程序群組、Windows `taskkill /T /F`），孫程序握著 stdout 時不再卡住、worker 不會一直停在 running。
- fix: prompt 以 `-` 開頭（如 YAML frontmatter）時，CLI 不再當成選項報錯；背景 worker 的 prompt 加固定前綴。
- fix: 背景 worker 預設不傳 GH_TOKEN／GITHUB_TOKEN／GITLAB_TOKEN 等推送用 token（`AGENT_DISPATCH_KEEP_ENV` 放行），並以 git 協定設定擋下 worker 的 push；文件寫明這是信任模型、不是沙箱。
- fix: Windows 上命令列超過上限時，直接回明確錯誤，不再出現誤導的 spawn 錯誤。
- fix: 並行上限加鎖；狀態檔寫入遇到 EPERM／EBUSY 會重試，寫不進去也不會把結果翻成 failed；pid 被重用時超時的 running 判成 failed。
- fix: 先驗參數與 prompt 檔再建 worktree，失敗不留孤兒分支；`--timeout` 必須是正數。
- fix: 跨家族審查的路徑判斷認得 Windows 反斜線；mesh 結果過時時，新裝的 CLI 不會被濾掉。
- fix: ask 模式的 claude／pi 給唯讀工具（Read、Grep、Glob／read、grep、find、ls），能自己讀檔回答。
- fix: 額度判定只看尾段且要有錯誤字樣，避免誤封鎖；`route.mjs block` 檢查 CLI 名稱。

## [0.11.2] - 2026-11-04

- fix: agent-dispatch 背景 worker（claude）寫不進結果檔。worker 的 cwd 是工作區的 `wt/`，結果檔在上一層，`acceptEdits` 只放行 cwd 底下；改為啟動時帶 `--add-dir <結果檔所在目錄>`。真 CLI 實測由 failed 轉 done。

## [0.11.1] - 2026-11-04

- fix: transcribe 小小 doctor 缺中文語音時的下載路徑改成新版 macOS 名稱（閱讀與朗讀 → 系統聲音 ⓘ → 聲音），舊名稱留在括號。

## [0.11.0] - 2026-11-04

- feat: transcribe 小小依首次真人試用調整。
  - 聲音依系統預設輸出分流：耳機時虛擬麥克風與耳機都播，使用者自己聽得到；喇叭時只從喇叭播、由麥克風收進會議，避免對方聽到兩份。認不出的裝置當耳機。
  - 叫小小「散會」時不送 claude，固定提醒要在 Claude 輸入（小小不能停錄音）。
  - 送 claude 時附完整逐字稿路徑，要它遇到不熟的名詞先查前文；原本只給最近 5 分鐘，前段談過的事會被說成沒提過。

## [0.10.1] - 2026-11-04

- test: advisor 測試的問題範例改用範例票號，不帶真實票號。

## [0.10.0] - 2026-11-04

- feat: transcribe 新增會議 AI 顧問「小小」（`skills/transcribe/scripts/advisor.py`，只支援 Mac）。
  - 線上會議錄音（`--source both`）中有人說「嘿，小小，……」時，以最近 5 分鐘逐字稿＋問題呼叫 `claude -p`，用 `say`（Meijia）經 BlackHole 2ch 與聚合裝置把兩三句口語回答送進會議。
  - 場合檔決定工具白名單、模型、人設與 MCP 設定；含寫入工具或不限指令的 `Bash` 拒絕啟動。範例 `advisor-mode.example.json`。
  - 白名單在 CLI 層鎖死：`--tools` 只開白名單內的內建工具、`--setting-sources user` 不吃專案／本機設定預先允許的工具、`--permission-mode dontAsk`、`--strict-mcp-config`（場合檔沒給 MCP 設定＝不載入任何 MCP）。實測從含 `Edit(/**)` 允許規則的專案目錄執行，仍無法寫檔。
  - 能量式 VAD 切句後才送 Whisper（避免靜音幻覺），轉錄提示不得含「小小」；「嘿」被轉成「黑」也算，單說「小小」不算。
  - 小小自己的聲音會被系統錄音錄到：播放前後 1.5 秒內的句子不比對、不進上下文。思考或播放中又被叫記為略過；只說「嘿，小小」就併下一句當問題（8 秒內沒下文就取消）。啟動時從最新分段的檔尾開始聽，開小小之前錄到的喚醒不補答。
  - 4 秒沒答先說「我查一下。」，30 秒逾時說「這題我會後補在會議記錄。」並記待補。發言寫進 `advisor.md`，與 `transcript.md` 分開。
  - `doctor` 開會前檢查聲音、claude、BlackHole、聚合裝置（缺時印建立步驟）、迴路與麥克風音量。
  - 合成語音驗收（Mac）：喚醒 10/10、非喚醒句誤觸 0/10、回答含「小小」不自我觸發、10 分鐘靜音 0 次發言、句尾到開口 6.4～7.3 秒。真人聲音經會議軟體的辨識率未驗證。

## [0.9.3] - 2026-11-04

- fix: `context-size-reminder.py` 門檻從 200K 拉到 400K，只當安全網；換題要不要 /clear 改由 agent 在主題轉換時建議（只看長度的提醒不知道有沒有換題，實際上沒人照做）。

## [0.9.2] - 2026-11-04

- fix: transcribe 線上會議錄音的審閱遺留問題。
  - worker 收尾時擷取端 `stop()` 拋例外，仍會關 ffmpeg 的 stdin，最後一段照常寫好。
  - 程序存活判斷改比對程式檔名（`python3.14`、`pythonw` 算 python），`notffmpeg`、`ffmpeg-helper` 這類名稱不再被當成錄音程序。
  - 錄音已停後再跑 `record stop`，不再對舊的 `ffmpeg_pid` 送訊號（PID 可能已被重用）。
  - worker 被硬殺、ffmpeg 還在寫最後一段時，`live` 仍視為錄音中，不會提早轉一段沒寫完的檔。
  - `live` 改用作業系統檔案鎖（macOS `flock`、Windows `msvcrt.locking`，程序結束即釋放），同一素材夾連續啟動兩次不會雙開；已完成後再 `live start` 只回報完成，不再多寫一行完成標記。
  - `live` 續做前先刪掉最後一個分段標記之後寫到一半的內容，被殺在寫入途中也不會重複追加。
  - 分段依數字排序，第 1000 段起不再排錯。
  - `live start` 新增 `--language`（預設 zh），並與 `transcribe` 一樣在術語提示超過上限時警告。

## [0.9.1] - 2026-11-04

- fix: agent-dispatch 測試在 Windows 上改用 npm 風格的 `.cmd`＋`.js` 假 CLI（沒有副檔名的 shebang 腳本在 Windows 不能直接執行，ask 與背景 worker 的測試原本全紅）。

## [0.9.0] - 2026-11-04

- feat: agent-dispatch 派工可指定模型與思考等級（`clis.mjs` 的 `buildArgs` 加 `model`／`effort`，四個 CLI 各用自己的參數），並能從錯誤訊息辨認額度用盡與重置時間（`quotaInfo`，抓不到時間就預設封鎖 1 小時）。
- feat: 派工路由（`agent-dispatch/references/routing.json`＋`scripts/route.mjs`）：任務類型 × 難度（top／standard／cheap）查表得出有序候選（CLI＋模型＋思考等級），濾掉 agent-mesh-check 最近一次沒通過的 CLI 與額度封鎖中的 CLI；改動碰到安全、資料、DB 結構、公開介面或超過 300 行時要跨家族審查，挑不同家族的審查者，湊不到才退回同家。`node route.mjs block <cli> <到期時間>` 手動標記某家先省著用。
- feat: `ask.mjs` 接上路由：`--type`／`--tier` 查表挑對象（`--to` 仍可直接指定），`--model`／`--effort` 可覆寫；額度用盡自動封鎖該家並改派下一個候選，全部不能用時 exit 75 並印最早解封時間；第一行固定印「交給誰、用哪級、理由」；輸出超過 16000 字元時全文寫進結果檔（預設 `<prompt 檔>.out.md`），只印前 4000 字元摘要。
- feat: 沒有 herdr 時的長任務（`agent-dispatch/scripts/bg.mjs`）。
  - **Ghostty 分割**：macOS 用 Ghostty 1.4 的 AppleScript 開看得見的分割，可帶工作目錄與環境變數，收工時用 id 關掉。spike 結論見 `skills/agent-dispatch/references/background-worker.md`。
  - **背景 worker**：每個 worker 開獨立 git worktree（分支 `dispatch/<名>`），由 detached 監督程序執行，結束後依結果檔寫入 `done`／`failed`／`quota` 狀態並發 macOS 通知。並行上限 4，遇到額度或逾時就降。Windows 尚未實機驗證。
- feat: 新增 Stop hook `dispatch-stop-guard.py`：被派出的 worker（環境變數 `AGENT_DISPATCH_RESULT` 有設）沒寫結果檔就想結束時擋下一次，要它先寫結果；一般 session 不受影響，壞輸入與 `stop_hook_active` 一律放行。
- docs: agent-dispatch SKILL 改寫。
  - 選對象：沒指定時依任務類型查表，回報照抄「交給誰、用哪級、理由」。
  - 新增「審查」「額度」「交棒」三節。交棒的做法放在新的 `skills/agent-dispatch/references/handoff-protocol.md`：交接上限 8000 字元，對方回覆「已接手」才算交出，否則所有權留在原 session。
  - 長任務改成三層偵測：herdr、Ghostty、背景；不再一律禁止背景 worker，改成條件成立才用。
  - 路由表的 12 組模型都實際 ping 過（2026-11-04），參數表補在 `skills/agent-mesh-check/references/cli-notes.md`。
- fix: Windows 上 npm 的 `.cmd` shim 改用 node 直接執行 JS 入口，不經 cmd.exe，多行 prompt 不再於第一個換行被截斷；解析不了的 `.cmd` 遇到多行參數直接報錯。
- fix: 額度判定只看輸出最後 2000 字元，「in N minutes/hours」優先於 ISO 時間，重置時間不在未來 7 天內就用預設 1 小時；背景 worker 有結果檔一律判 `done`。
- fix: 背景 worker 的並行上限調降 1 小時後自動恢復；`start` 立刻記監督程序 pid；監督程序出錯寫 `failed`，程序已不在時 `status` 顯示 `failed`；新增 `bg.mjs wait` 給沒有完工通知的平台阻塞等待。
- fix: 背景 worker 改用 `worker` 參數模式（claude 自動接受編輯、pi 開讀寫工具）；`scrubEnv` 清掉 `AGENT_DISPATCH_RESULT`，Ghostty 互動分割不再設它，避免 Stop hook 干擾巢狀派工與互動提問。

## [0.8.0] - 2026-11-03

- feat: `transcribe record start --source system|both`：錄線上會議時，連同系統播放的對方聲音一起錄。Mac 用 catap（Core Audio process tap，不必裝虛擬音訊驅動）擷取系統輸出，由 detach 的 Python worker 寫進 ffmpeg stdin，沿用 segment 分段；`both` 以 `amix=duration=first` 混入麥克風。Windows 的 WASAPI loopback 程式碼已寫，但尚未驗證，`doctor` 與 `start` 一律拒絕。
- feat: 沒有聲音時（WASAPI 不送資料）依牆鐘補零，時間軸不縮短。`record status` 顯示「對方聲音：尚未收到／最近一次時間」；沒有系統錄音授權時只會收到全零音訊，不會報錯，所以開錄時不對系統軌做靜音警告。
- feat: `transcribe live start`：背景逐段轉錄，模型只載入一次，等 `seg-(N+1)` 出現或錄音停止才轉 `seg-N`，以各段實際長度累加時間戳，追加到 `transcript.md`，每段寫 `<!-- seg-NNN done -->` 標記、全部完成寫 `<!-- live finished -->`；被殺重啟時以標記為準，不重複追加。`record status` 顯示逐字稿進度與落後提示。
- feat: `doctor --record --source system` 檢查 macOS 14.2+、Python 3.11+、catap，並印出系統錄音授權步驟。
- fix（最終審閱）：`live start` 確認程序真的起來（寫出 live.json），一啟動就死時 exit 3 並印 log 尾段；`record status` 在 live 程序已不在時顯示「已中止」；單段轉錄失敗寫 `<!-- seg-NNN failed -->` 後繼續下一段；`--source system|both` 開錄最多等 8 秒第一段（第一次跑要 import catap、建 tap）。
- 實測（Mac）：system 81.08 秒／牆鐘 1:21、7 句全轉出；`both` 33.23 秒／牆鐘 32.92；`live` 在下一段開始後 20 秒內轉好前一段，停止後約 4 秒收尾。測試 80 條。

## [0.7.0] - 2026-11-03

- feat: `transcribe` 新增 `record devices|start|status|stop`：用 ffmpeg 背景錄麥克風（Mac avfoundation 預設 `:default`，不用編號 0；Windows dshow 需指定裝置），每 N 秒（預設 300）寫一個 16 kHz 單聲道 wav 分段。狀態檔 `record.json` 在啟動後立刻寫入；錄音以 detach 方式與 session 脫鉤，任一 session 都能 `stop`。`stop` 會先 SIGINT（Windows 用 taskkill）再以 concat 合併成 `recording.wav`，程序已不在也照樣合併。開錄 3 秒後 max_volume 低於 -70 dB 就警告。
- fix: 實測 Mac 不加大輸入佇列時每 30 秒掉約 3.5 秒音訊，擷取改帶 `-thread_queue_size 4096` 與 `aresample=async=1000`。
- fix: Windows 實測，SSH 連線（及部分終端機）結束時會連同 job 內的子程序一起砍掉；啟動改帶 `CREATE_BREAKAWAY_FROM_JOB`，job 不允許時退回原旗標。
- fix: 硬殺 ffmpeg（Windows 一律 `taskkill /F`、Mac 的 SIGKILL 後備）會丟最後約 8 秒，因為 segment 內層 muxer 每 256 KiB 才寫盤，改帶 `-segment_format_options flush_packets=1`；合併清單每段加 `option ignore_length 1`（硬殺的 wav 檔頭長度沒收尾），並改用絕對路徑（相對 `--out` 會被解析成 `dir/dir/seg`）。
- fix: 目錄已有 `seg-*.wav` 或 `recording.wav` 時 `start` 拒絕（exit 2），避免 segment muxer 從 seg-000 覆蓋前一段錄音；沒裝 ffmpeg 時 `start` 回 exit 3，不再噴 traceback。
- fix: 程序存活判斷改成確認 PID 仍是 ffmpeg（Mac `ps -o comm=`、Windows `tasklist /FO CSV`），當機後 PID 被重用時不會誤殺別的程序；Windows `taskkill` 拿掉 `/T`；啟動檢查先 reap 已結束的子程序（zombie 仍查得到 PID）；`_kill` 遇程序中途自己結束不再丟例外。
- feat: `doctor --record` 一併檢查錄音需要的 ffmpeg（Windows 轉錄本身不需要）。測試 47 條。

## [0.6.2] - 2026-11-03

- fix: `transcribe` mlx 路徑遇靜音會幻覺出「訂閱、點贊」等文字並以 exit 0 結束：改開 `word_timestamps`＋`hallucination_silence_threshold=2.0`，並以 ffmpeg `silencedetect`（-45dB、1 秒）丟掉八成以上落在無聲區段的段落。實測 60 秒純靜音改回 exit 4，長靜音＋語音只留真正的話。
- fix: 術語提示超過約 200 字時印警告（Whisper 上限約 223 tokens，超過會截掉開頭）。
- fix: stderr 不是 TTY（背景執行）時不印逐段進度，免得輸出變成一條數十 KB 的長行。測試 21 條。

## [0.6.1] - 2026-11-03

- fix: `transcribe` Windows 實測修正。faster-whisper 以 PyAV 自帶解碼，ffmpeg 只在 mlx-whisper（Mac）路徑檢查與列入 `doctor`；faster-whisper 1.2.x 遇 PyAV 17+ 會因 `metadata_errors` 參數失敗，`doctor` 改為檢查 `av<17` 並給安裝指令。測試 16 條。

## [0.6.0] - 2026-11-03

- feat: 新增 skill `transcribe`：本機把錄音檔轉成帶時間戳的逐字稿 Markdown。Mac Apple Silicon 用 mlx-whisper（預設 `mlx-community/whisper-large-v3-turbo`），其他平台用 faster-whisper（CPU int8、有 CUDA 用 float16），輸出經 OpenCC `s2twp` 並把「臺」統一為「台」；可帶 `--prompt-file` 術語提示。`doctor` 子命令檢查 ffmpeg／轉錄套件／OpenCC 並印安裝指令，不自動裝。靜音音檔 exit 4 不產檔、輸出已存在不覆寫（`--force`）、缺 OpenCC 或 ffmpeg 在轉錄前就停。
- test: 新增 `plugins/toolkit/skills/transcribe/tests/test_transcribe.py`（13 條，假 backend，不需模型）；CI 的 pytest 步驟加跑並安裝 opencc。

## [0.5.0] - 2026-11-03

- feat: 新增 hook `plugins/toolkit/hooks/loop-guard.py`（失敗迴圈提醒）：同一輪內同一失敗指紋出現 3 次，注入「停下重估、換方向前落檔、必要時 friction」提示進 context，之後同指紋再犯只給使用者 systemMessage；不中止、不寫 friction 佇列。指紋＝工具名＋錯誤第一個有意義的行（跳過 `Exit code N`），去數字／十六進位位址／路徑（借自 microsoft/TokenEconomizer loopguard）。主 session 與 subagent 依 `agent_id` 各自計數。Claude Code 註冊 PostToolUseFailure 與 UserPromptSubmit（重置主 session）；狀態在 `~/.claude/loop-guard/`，7 天前的 session 狀態自動清掉。
- feat: 同一支腳本也吃 Codex 的 PostToolUse payload：Codex 沒有失敗事件，成敗查 `transcript_path` 同 `tool_use_id` 的 `item_completed`；輪界用 `turn_id`；狀態在 `~/.codex/loop-guard/`。adapter 新增 `setup/adapters/loop-guard.mjs`（stdin 轉給 repo 內的 `loop-guard.py`）並註冊進 `~/.codex/hooks.json` 的 PostToolUse，安裝後需在 Codex `/hooks` 信任。
- test: 新增 `plugins/toolkit/hooks/tests/test_loop_guard.py`（21 條）；`setup/adapters/tests/sync-user.test.mjs` 新增 wrapper 解析與轉送測試；`test_agent_model_guard.py` 的 python hook 數改為 10。
- docs: `docs/agent-parity.md`、toolkit README 補 loop-guard。

## [0.4.1] - 2026-11-03

- docs: `plugins/toolkit/skills/agent-dispatch/SKILL.md` 長任務模式拿掉「開 pane 前已有 3 個活著的 worker 先問使用者」的前置步驟；派工數量不再設門檻。

## [0.4.0] - 2026-11-02

- feat: 新增 SessionStart hook `plugins/toolkit/hooks/retro-due-reminder.py`：讀 `.plugharbor/toolkit.yml` 的 `retrospective.path`，帳本 `metrics.yml` 有 `status: open` 的指標到期（`date` 已到；`new_chains` 依 `units_glob` 以 git 首次 commit 日期計數達標）就提議跑 retrospective skill（現為 `governance:retrospective`）；`checks` 最後一筆不早於最新證據時視為已驗、不再提醒。regex 解析不依賴 PyYAML；沒設定、沒帳本、不是 git repo、解析失敗一律靜默放行。對應 sdlc 2.94.0／2.94.1。
- feat: `plugins/toolkit/skills/retrospective/SKILL.md` Step 3 改為「判歸屬，再分類」：被檢討的 plugin 照五類處理；專案層／使用者層根因以 `feedback_queue.py friction` 轉交 feedback-review 佇列；記憶類列報告。Step 1 收 feedback-review 轉入的糾正群；`--apply` 只改 plugin 歸屬項；收尾條件加「非 plugin 根因都有去向」。對應 sdlc 2.95.0。
- feat: `plugins/toolkit/skills/retrospective/references/report-template.md` 新增「轉交」段；`plugins/toolkit/skills/retrospective/references/metrics-ledger.md` 註明提醒以 checks 最後一筆為準。
- test: 新增 `plugins/toolkit/hooks/tests/test_retro_due_reminder.py`（15 條）；`plugins/toolkit/hooks/tests/test_agent_model_guard.py` 的 python hook 數改為 8。

## [0.3.3] - 2026-11-02

- test: `plugins/toolkit/skills/agent-dispatch/tests/herdr_layout.sh` 的非 UTF-8 案例改為把未指定 encoding 的 `subprocess.run` 換成 ascii 解碼來模擬，不再靠 `LC_ALL=C`（Linux C locale 下參數「★」本身就編碼不了，CI 誤判失敗）。

## [0.3.2] - 2026-11-02

- fix: `plugins/toolkit/skills/agent-dispatch/scripts/herdr_layout.py` 讀 herdr 輸出時指定 `encoding="utf-8"`；Windows 預設 cp950，pane 標題含中文或 emoji 時解碼失敗、重排崩潰（對應 sdlc 2.95.1）。
- test: `plugins/toolkit/skills/agent-dispatch/tests/herdr_layout.sh` 新增非 UTF-8 locale 下 herdr 輸出含中文／emoji 的案例。

## [0.3.1] - 2026-11-02

- fix: `plugins/toolkit/hooks/hooks.json` 七條 python hook 在 `exec` 前先檢查腳本存在（`[ -f "$S" ] || exit 0`），缺檔時 fail-open；先前缺 `guard.py` 會 exit 2，擋掉全部 Bash、Write、Edit。
- fix: `plugins/toolkit/package.json` 移除 `version`（版本只在 `plugins/toolkit/.claude-plugin/plugin.json` 同步，原本 0.1.0 已漂移），補 `private`、`description`、`keywords`。
- test: 新增 `plugins/toolkit/hooks/tests/test_agent_model_guard.py`（agent-model-guard 行為與 hooks.json 缺檔 fail-open）與 `plugins/toolkit/hooks/tests/test_manifest.py`（package.json 不得有 version）。
- fix: `plugins/toolkit/skills/retrospective/` 的 `plugins/toolkit/skills/retrospective/references/metrics-ledger.md` 範例與 `plugins/toolkit/skills/retrospective/SKILL.md` Step 0 改為依指標記的 `units_glob` 計數，避免口徑漂移；`plugins/toolkit/skills/retrospective/scripts/chain_cost.py` docstring 說明單位目錄只認其內的路徑、樣式尾端 `/` 會自動去掉。
- fix: `plugins/toolkit/skills/agent-dispatch/SKILL.md` 把「濾掉 `HERDR_*` 環境變數」從收工步驟移到步驟 0 前置。

## [0.3.0] - 2026-11-02

- feat: 新增 `retrospective` skill——檢討 agent 工作流程與 plugin 本身（含評估流程改版、回測某個方向）。Step 0 先讀指標帳本 `metrics.yml`（`due` 為 `new_chains` 或 `date`，未到期記 `not-due`），Step 5 追加新指標；帳本與報告放專案設定的版控目錄（`.plugharbor/toolkit.yml` 的 `retrospective.path`）。取自 sdlc 2.93.1，「規格鏈」泛化為「工作單位」，移除 lite／standard 分流。
- feat: `retrospective/scripts/chain_cost.py` 與 `test_chain_cost.py`——統計工作單位的 session、輪數、token；新增 `--units-glob`（預設 `docs/*/*`）與 `--projects-dir`；只支援 Claude Code。
- refactor: 新增共用 reference `plugins/toolkit/references/improvement-loop.md`（先驗上一輪、人審、記帳），`feedback-review` 的 SKILL.md 與 `principles.md` 改為引用，刪除重複段落。

## [0.2.0] - 2026-11-02

- feat: `agent-dispatch` 長任務模式併入 `dispatch-worker` 的做法——預設在同一個 tab `pane split`，再跑 `skills/agent-dispatch/scripts/herdr_layout.py` 重排（主 session 最大並掛「★」標籤，同 tab 最多 6 個 worker，第 7 個起開新 tab）；收工後同樣重排。
- feat: 新增 `--agent <plugin>:<agent>` 指定 agent 定義；兩個 Claude 專屬坑（不要在 Claude Code 內啟 herdr server、`claude -p` 啟動前濾掉 `HERDR_*`）；reference 新增 herdr 安裝與升級（`protocol_mismatch`）一節。
- refactor: 刪除「專案有 dispatch-worker 就讓位」條款與「未實測」引言。
- test: `skills/agent-dispatch/tests/herdr_layout.sh`（stub herdr，驗 1／6／7 個 worker 的版型與 ★ 標籤）。

## [0.1.0] - 2026-10-30

- feat: 初版 hooks——`guard.py`（PreToolUse，分層 guard）、`agent-model-guard.py`、`ask-question-guard.py`、`auto-session-title.py`、`feedback-capture.py`、`feedback-reminder.py`、`context-size-reminder.py`、`notification.sh`（macOS 播系統 Glass 音，不附音效檔）。
- feat: 分層 guard——讀取順序 `plugin/guards` → `~/.claude/guards` → `<專案>/.claude/guards`，同名檔由後讀的覆寫；規則檔 CRLF 也能解析。內建 `git-add-all`、`git-destructive` 兩條。
- feat: `hooks.json` 以 `${CLAUDE_PLUGIN_ROOT}` 註冊，保留「找得到能跑的 python 才執行，否則 exit 0」外殼。
- feat: 7 個 skill——`config-doctor`（設定健檢）、`context-diet`（context 瘦身）、`tidy-memory`（整理 auto-memory）、`feedback-review`（回顧糾正佇列，含 `friction` 子命令說明）、`handoff`（交接）、`agent-dispatch`（派工給其他 agent CLI）、`agent-mesh-check`（驗證 agent CLI 互叫）。
- feat: 5 支 reviewer agent——`claudemd-reviewer`、`hook-reviewer`、`rule-reviewer`、`skill-reviewer`、`subagent-reviewer`（取自 Reflexive-Claude-Code，MIT，見 `agents/NOTICE.txt`）。
- test: `feedback_queue.py` 單元測試（`test_feedback_queue.py`）、`agent-mesh.test.mjs`（node --test）。
- test: `hooks/tests/test_guard.py` 與四支 shell 測試（ask-question-guard、auto-session-title、context-reminder、feedback-hooks）。
