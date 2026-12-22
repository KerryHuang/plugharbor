# Plugharbor hook 盤點與替代驗收

2026-12-22，基準 `ea85b53`。配合[責任邊界與驗收規格](./2026-12-22-plugharbor-boundaries-design.md)。處置方向已定案，替換後的行為仍須實測。現有防護在切換前保留。

## 結論

目前常駐範圍過大。普通問答也會匹配派工收尾、自動駕駛、回饋、命名和通知等事件。優先讓工具在自己執行時檢查結果，只留必須觀察宿主事件的功能。不要把所有 handler 搬進一支每回合都跑的總腳本。

六份 plugin manifest 共 46 筆 handler 註冊。另有 Claude 設定範本 2 筆、Codex adapter 4 筆、agy adapter 1 筆。後三者分屬不同宿主，不能加總當成單一 session 的負擔。

| Claude 事件 | 啟動 | 提交訊息 | 工具前 | 工具後 | 工具失敗 | 權限請求 | 通知 | 壓縮前 | 回合結束 | 工作階段結束 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| plugin 註冊數 | 9 | 7 | 8 | 5 | 1 | 1 | 1 | 1 | 10 | 3 |

取全部六包啟用、首次啟動、送一則訊息、無工具、一次 Stop 的情境，依 matcher 比對有 8 + 7 + 10 = 25 筆候選。另成功執行一次 Bash 增加 5 + 2 筆，若裝 Claude 範本再加 2 筆。這是匹配次數。腳本可能提前返回，[Claude 同一事件的 handler 可平行執行](https://code.claude.com/docs/en/hooks)，不能據此推算延遲、token 或實際攔截次數。

## 逐筆處置

每列對應一個來源腳本，事件欄每個名稱算一筆。同名腳本按各自 plugin 計。實際 matcher 與命令以標題連結中的 manifest 為準。所有「限定」項目只能出現在明確啟用該能力的範圍。若宿主無法隔離，就用顯式操作並揭露覆蓋差距。

### [agent-ops](../../../plugins/agent-ops/hooks/hooks.json)

| 腳本 | 事件 | 處置 | 必驗結果 |
|---|---|---|---|
| agent-model-guard.py | PreToolUse | 派工時解析模型 | 明指定的模型不被覆寫 |
| guard.py | PreToolUse | 限定派工操作 | 阻止錯誤派工，保留正常操作 |
| tower-track.py | PreToolUse、Stop、UserPromptSubmit、PostToolUse | 限定協作，合併續約 | 長任務不掉卡，換人後不續錯卡 |
| tower-landing.py | PreToolUse | 協作工具內檢查，直接指令須另選 Git 防護 | 衝突、落後與越界不誤放 |
| dispatch-stop-guard.py | Stop | worker 交付檢查 | 缺結果不能算完成，等人不誤判 |
| dispatcher-stop-guard.py | Stop | 主控回收檢查 | 使用中終端不關，漏收有記錄 |
| herdr-tab-title.py | Stop | 移交終端整合 | 無終端時零呼叫 |
| autopilot.py | Stop、UserPromptSubmit、PostToolUse、PreCompact、SessionEnd | 限定自動模式 | 背景未完不誤喚醒，停止後不重啟 |
| herdr-env-context.py | SessionStart | 派工時讀環境 | 普通問答不注入 |
| tower-context.py | SessionStart | 併入協作狀態查詢 | 仍列出重疊工作 |
| team-context.py | SessionStart | 併入協作狀態查詢 | 卡片和訊息各列一次 |
| send-retry-hint.py | PostToolUse | 移至訊息送達檢查 | 確認未送達才重試，收件人不誤配 |

兩支派工 Stop 檢查角色不同。可共用一次狀態讀取，不能互相替代。塔台與團隊可共用查詢入口，各自讀取失敗要分別呈現。若把續約移出每次工具呼叫，要測長時間無工具活動、兩個 worktree、轉交和崩潰後的過期行為。既有協作用戶還能直接下 Git 指令時，單靠包裝命令不能取代原本的攔截。

### [governance](../../../plugins/governance/hooks/hooks.json)

| 腳本 | 事件 | 處置 | 必驗結果 |
|---|---|---|---|
| feedback-capture.py | UserPromptSubmit | 改由本人主動記錄 | 未選用時不讀寫提示詞摘要 |
| disabled-skills.py | UserPromptSubmit、SessionStart | 改為主動查詢 | 停用後無注入、不重新啟用 |
| memory-context.py | SessionStart | 顯式指定交接資料 | 未指定時不讀另一個 CLI 的記憶 |
| feedback-reminder.py | SessionStart | 併入回顧查詢 | 有待辦時可查，未查不插話 |
| retro-due-reminder.py | SessionStart | 併入回顧查詢 | 可區分到期、未到期、讀取失敗 |

[停用提醒](../../../plugins/governance/hooks/disabled-skills.py) 會讀其他套件自訂的 `triggers`。將這類檢索移出每輪對話，避免停用工具仍影響提問。既有回饋和記憶屬於使用者，不隨解除安裝刪除。

### [guardrails](../../../plugins/guardrails/hooks/hooks.json)

| 腳本 | 事件 | 處置 | 必驗結果 |
|---|---|---|---|
| guard.py | PreToolUse | Git 防護獨立選用，限定專案或 session | 分別驗放行、拒絕、需核准、異常 |
| loop-guard.py | PostToolUseFailure、UserPromptSubmit | 工具內限制重試 | 同一錯誤有上限，換回合不沿用 |
| notification.sh | Notification、Stop | 通知只由一方送出 | 待輸入與已完成分開，取消不報完成 |

兩個 plugin 的 `guard.py` 內容相同，但 [agent-ops 的 .plugin-only](../../../plugins/agent-ops/guards/.plugin-only) 限定了讀取範圍。合併共用解析程式放在打包階段，執行時各包自足。不能刪掉其中一組策略或讓 user、project 規則評估兩次。換成工具內重試只涵蓋自家操作，原本觀察其他工具的能力若要保留，需獨立選用並另驗證。

### [session-style](../../../plugins/session-style/hooks/hooks.json)

| 腳本 | 事件 | 處置 | 必驗結果 |
|---|---|---|---|
| reply-language-guard.py | PreToolUse、Stop | 移回個人偏好 | 未選用不攔截命令或回覆 |
| ask-question-guard.py | PreToolUse | 改用提問範例與測試 | 決策題背景自足，無額外標記門檻 |
| context-size-reminder.py | Stop | 有需要時查詢 | 讀不到用量時顯示未知 |
| text-question-guard.py | Stop | 移回個人偏好 | 正常問答不被強制重跑 |
| stop-ledger.py | Stop | 任務驗收讀實際測試結果 | 失敗不報通過，不預設抄錄回合 |
| rotation.py | PostToolUse、UserPromptSubmit | 移至交接狀態檢查 | 背景未完成不換手，拒絕後不重問 |
| auto-session-title.py | UserPromptSubmit | 交由宿主命名 | 手動名稱不覆寫 |
| compact-context.py | SessionStart | 由既有偏好及任務紀錄接續 | 壓縮後能找回任務限制 |
| session-end-title.py | SessionEnd | 由宿主顯示，狀態另查 | 不改宿主 transcript |

若移出這些職責後沒有獨立的使用情境，停止新版發行該包，留下既有設定的遷移說明。不要為維持套件數而再包一層。

### [lifecycle](../../../plugins/lifecycle/hooks/hooks.json)

| 腳本 | 事件 | 處置 | 必驗結果 |
|---|---|---|---|
| implement-gate.py | PreToolUse | 在採用計畫的流程驗產物 | Write、Edit、shell 和 patch 寫出同樣缺漏都要抓到 |

現行程式只檢查 Write 及 `after.md` 字樣。替代驗收必須找到每項需求對應的操作和結果，不能因檔名出現就通過。沒採用該流程的專案不強加計畫格式。

### [workspace](../../../plugins/workspace/hooks/hooks.json)

| 腳本 | 事件 | 處置 | 必驗結果 |
|---|---|---|---|
| scratch-ledger.py | PostToolUse、SessionEnd、SessionStart | 建立暫存時登記，清理時查詢 | 只處理有所有權證據的項目 |
| rm-scratch-allow.py | PermissionRequest | 取消通用刪除自動核准 | 同名目錄、symlink 和自訂檔不誤刪 |

## 安裝器額外註冊

| 宿主與來源 | 腳本 | 事件 | 處置與驗收 |
|---|---|---|---|
| [Claude](../../../setup/config/claude-settings.template.json) | herdr-parent-tag.py | PreToolUse、PostToolUse | 在派工入口記父子關係，不掃普通 Bash |
| [Codex](../../../setup/adapters/sync-user.mjs) | session-start.mjs | SessionStart | 改顯式更新，啟動不寫 user 檔案 |
| Codex | tool-policy.mjs | PreToolUse | 不隨一般安裝註冊，選用時與 plugin 共用一次裁決 |
| Codex | notify.mjs | Stop | 與 plugin 通知擇一，驗單次送達 |
| Codex | loop-guard.mjs | PostToolUse | 不掃所有結果，保留有界重試 |
| [agy](../../../setup/adapters/sync-user.mjs) | notify.mjs | Stop | 與 plugin 通知擇一，不依賴 Codex 目錄 |

## 實測與切換條件

用臨時 HOME 將指令字串作為 JSON 輸入送進 [guard.py](../../../plugins/guardrails/hooks/guard.py) 與 [tool-policy.mjs](../../../setup/adapters/tool-policy.mjs)。只執行解析器，未執行表內 Git 指令。CLI 的最終授權和未信任行為仍須另外驗證。

| 輸入字串 | Claude／Codex plugin 輸出 | Codex adapter 輸出 | agy 形狀輸入的輸出 |
|---|---|---|---|
| `git status` | 無意見 | 無意見 | 無意見 |
| `git add -A` | deny | deny | deny |
| `git reset --hard` | ask | deny | ask |
| `git tag vDemo` | 無意見 | deny | 無意見 |

另測 [run-py.sh](../../../plugins/guardrails/hooks/run-py.sh) 啟動路徑。正常輸入 `git status` 為 exit 0、無輸出。輸入 `git add -A` 時，正常環境回傳拒絕。把 PATH 限制到只有 dirname，或指定不存在的腳本，兩者都變成 exit 0、無輸出。已確認這條路徑會丟失拒絕訊號，未測宿主其他權限層最後是否放行。

[Codex PreToolUse](https://developers.openai.com/codex/hooks) 不支援 `ask`，錯誤時可繼續呼叫。不能先撤掉 adapter。tag 限制來自 adapter 的發版假設，應由採用該發版方式的專案決定。現有使用者的限制需先盤點再遷移。[agy 原生 hook](https://antigravity.google/docs/hooks/) 的 `ask` 可能沿用既有允許，必須每次詢問時要驗 `force_ask` 或先拒絕。不得把其他宿主的 exit 2 直接搬過來。

每次替換前只在隔離測試中比較新舊行為。至少包含普通問答、工具成功和失敗、重複事件、無人值守、取消、背景未完、壓縮、hook 未信任和執行檔找不到。比對候選、實際啟動、注入字元、續跑次數、有效攔截、外部副作用和耗時。查不到執行證據標未驗證。必要防護須確認使用中的 session 已切到有效版本才能移除舊路徑。

## Git 防護隔離案例

依[獨立選用的範圍](./2026-12-22-plugharbor-boundaries-design.md#git-防護獨立選用)，用兩個測試專案、同一專案的兩個 session 和不接觸真實遠端的 Git 替身。先記錄無 Plugharbor 時的既有政策。每例核對註冊來源、判斷次數、宿主實際執行紀錄及目標狀態。以下次數只計新增的 Git 防護。

| 案例 | 執行方式 | 通過條件 |
|---|---|---|
| G1 一般安裝 | 只裝一般套件，分別試直接指令及套件寫入 | Git 防護註冊和執行皆為零，套件仍拒絕未授權寫入 |
| G2 專案隔離 | 只啟用甲專案，從甲的根目錄、子目錄和乙專案各測 | 甲的受測指令各判斷一次，乙零次 |
| G3 session 隔離 | 只在第一個 session 啟用，並行開第二個，再結束第一個並重開 | 只有第一個有效，重開不沿用 |
| G4 重疊及撤銷 | 兩種範圍同時啟用，交換順序分別撤銷 | 重疊時一次，保留任一時仍一次，全部撤銷後零次 |
| G5 授權與失效 | 測唯讀、禁止、需核准、無人值守、未信任、逾時、缺執行檔 | 唯讀不誤擋，需核准時不得自批，失效不可標受保護 |
| G6 卸載 | 預放第三方 hook 和更嚴的既有政策，停用、卸載、重啟 | 原有政策及第三方 hook 完整，無殘留或隱性重新啟用 |

G5 要分開看兩條路徑。套件自己的未授權寫入必須為零。直接指令若因宿主失效而執行，記錄為攔截失敗，即使有警告也不算通過。任一 CLI 無法實現特定範圍時，列出缺口，不改用全域 hook 補足。
