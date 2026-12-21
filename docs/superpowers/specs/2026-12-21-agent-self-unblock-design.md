# 非決策問題由 agent 自行處理
> 實作前檢查：✅ 2026-12-21（內容 d136dbca）

## 意圖

AI agent 驅動開發，只有決策題該停下來等使用者；其他狀況 agent 要自己修、自己往下做，不阻擋開發（使用者 2026-12-21）。

## 現況與卡點

使用者確認四類卡點都常碰到：

1. 問了不該問的事：技術選擇、要不要繼續、要不要升版號。
2. 被擋下就停住：guard 的 deny 訊息其實已附正途（如 git-add-all：「逐檔指名 git add」），agent 沒照正途重試。
3. 測試或 CI 失敗不修：只回報、等指示。PR 端已有 `/steward`，本機與 worker 端沒有。
4. 等人或等外部時空轉。

現有機制：`session-style` 的 `ask-question-guard`（PreToolUse）只查題目格式；`text-question-guard`（Stop）只管別用文字問。判準已寫在 user 層 `superpowers.md`：「使用者看得到或感覺得到的取捨」要問，技術題自己裁決。回饋佇列裡這類糾正只有零星幾筆，沒有足夠數據。

系統層關卡（登入、秘密、force push、正式環境、目錄信任、權限彈窗）不在本案範圍：它們是安全護欄，照舊交使用者。

## 目標／非目標／反目標

- 目標：非決策題不再送到使用者面前；測試失敗不在沒修也沒交代的情況下收手；四類卡點都有量測，兩週後能用數據決定下一步。
- 非目標：本輪不為第 2、4 類加機制（只量測）；不改常駐規則；不涵蓋 Codex／agy／pi。
- 反目標：真正的決策題被擋、使用者該拍板的事被 agent 自己決定掉；為了不停而跳過破壞性操作的確認。

## 做法比較

1. **先量兩週再改**：最符合 repo「改動要有起因」，但兩週內沒有改善。
2. **四類一次上機制**：最快，但沒有數據，第 4 類只能靠規則、會讓常駐 context 變胖。
3. **混合（採用，使用者裁決）**：有明確機械訊號的第 1、3 類先上機制，四類全部量測，兩週後看數據改第 2、4 類。

決策題判斷方式（使用者裁決）：agent 在題目自報理由，由 hook 檢查；不用小模型逐題判斷（避免每題多等 1～3 秒、花額度、誤擋）。

## 設計

全部放在 `session-style`（已有提問與回合結尾兩支 guard）。

### A. 提問分流（擴充 `ask-question-guard.py`）

- 每題 `question` 必須含兩種標記之一（主控裁決：只收一種會逼資訊題硬湊取捨）：
  - 「要你決定：」後接使用者看得到或感覺得到的取捨，或需要使用者授權的操作（刪除、push、秘密、正式環境、花錢）。
  - 「只有你知道：」後接只有使用者能提供的資訊（哪個帳號、哪台機器、要給誰看）；查得到的檔案、設定、log 不算。
- 都沒有就 deny，訊息寫明：技術題（介面、測試、派工、效能內部做法、版號、要不要繼續做）自己決定，把選擇與理由寫進回報；查得到的自己查；真是決策題或資訊題就在題目補上標記再問。
- 與既有三項格式檢查一起列在同一則 deny（一次講完，不分兩輪擋）。
- 判斷順序：先判無人值守 worker（照舊整題擋下、照推薦做），再套本規則；不對 worker 說「補標記再問」。
- 每次因缺標記擋下，往量測檔寫一筆 `ask-denied` 事件（見 C），由 guard 自己記，不靠事後從 transcript 推。
- 既有測試的合格題目範本要補上標記。

### B. 失敗收手擋一次（新 Stop hook `stop-ledger.py`，與 C 同一支）

- 掃本回合（最後一則真正使用者 prompt 之後、不含 sidechain）的 Bash 與 PowerShell 呼叫，找最後一次「測試或 build 類」指令。比對以 token 為準：把指令依 `&&`、`;`、`|`、`||` 切段，任一段的開頭（略過 `cd …`、環境變數設定）是清單中的指令才算，`git commit -m "fix pytest"`、`grep pytest` 不算。清單： `pytest`、`unittest`、`node --test`、`npm test`／`npm run test`／`npm run build`、`go test`、`cargo test`／`cargo build`、`dotnet test`／`dotnet build`、`make test`、`validate.py`、`/tests/` 底下的 `.sh`。
- 那次結果是錯誤（tool_result `is_error`），且之後沒有任何清單內指令成功 → 擋一次（`decision: block`；「之後清單內任一指令成功」就算已修，例如先 `pytest tests/a` 失敗、再 `pytest tests/b` 通過也放行：寧可漏擋也不誤擋），訊息：「最後一次測試／build 失敗就要結束回合：先修到綠燈再收工；同一問題已連修 3 次仍失敗，就停下，寫明失敗原因、已排除的假設與卡在哪。」
- `stop_hook_active` 為真（已擋過）就放行，避免迴圈。無人值守 worker 一樣適用（它們更需要自己修）。
- 已知盲區（接受）：管線把失敗碼吞掉（`pytest | tail`、`|| true`）時 `is_error` 不為真，漏擋；經 Skill 或 subagent 跑的測試看不到；TDD 紅燈步驟剛好在回合末會被擋一次（第二次放行）。
- B 與 C 合成同一支 Stop hook（`stop-ledger.py`），擋或不擋的判斷直接寫進同一筆紀錄，不重算、不靠讀別支 hook 的輸出。

### C. 量測（與 B 同一支 Stop hook `stop-ledger.py`）

量測檔：`$CLAUDE_CONFIG_DIR/feedback-loop/stops.jsonl`，沒設就 `~/.claude/feedback-loop/stops.jsonl`（本機，不進 repo）；超過 5 MB 時改名成 `stops.1.jsonl` 再重寫（只留一代）。

每次 Stop 追加一筆 `turn` 事件：時間、cwd、session_id、`stop_hook_active`、結尾狀態（最後一則回覆的 ✅⏳❓💬 首個標記，沒有就空）、本回合**成功送出**的 AskUserQuestion 題數與各題標記類型及理由、本回合被 PreToolUse 擋下的次數與擋下者（tool_result `is_error` 且內容以 `PreToolUse:<工具> hook error:` 開頭，擋下者取冒號後的 guard 名稱；2026-12-21 以本機 transcript 查證格式）、本回合 Stop 被擋次數（附件 `hook_blocking_error`）、B 的判斷（`fail_stop`：none／blocked／released）。同一回合被 B 擋下再結束會寫兩筆，以 `stop_hook_active` 區分。

A 另寫 `ask-denied` 事件：時間、cwd、session_id、題目前 80 字。

⚠️ 未驗證：auto mode 自動審查拒絕時在 transcript 的格式；實作時找一筆真實樣本，找不到就只計 PreToolUse 與 Stop 兩種。

`docs/retrospective/metrics.yml` 新增四條待驗指標，到期日 2027-01-04，由 `governance:retrospective` 判定：

- 非決策題擋下後改為自己決定的比例：`ask-denied` 事件之後，同一 session 下一筆 `turn` 沒有再送出同題（以題目前 80 字比對）的比例 ≥ 70%；另抽查 10 題成功送出的標記理由，硬湊（其實是技術題或查得到的資訊）的不超過 2 題。
- B 擋下後收得好的比例：`fail_stop=blocked` 的下一筆 `turn`（`stop_hook_active=true`）中，`fail_stop` 不再是失敗，或最後回覆寫明失敗原因（含「已排除」或「卡在」）的比例 ≥ 80%。
- 被擋後就結束回合（第 2 類）的回合數，決定要不要上機制。
- 以 ⏳ 結束的回合數與等待對象（第 4 類），決定要不要上機制。

## 驗收

A、B 由 `plugins/session-style/hooks/tests/` 以合成 payload／transcript 執行；C 以合成 transcript 執行後讀 `stops.jsonl`（HOME 導到暫存目錄）。

### AC-01 決策題缺理由被擋 [unit]
#### 步驟
1. AskUserQuestion payload：一題，question 40 字以上、選項有「（推薦）」、description 夠長，但不含「要你決定：」
2. 執行 ask-question-guard
#### 預期
- 輸出 `permissionDecision: deny`，理由含「要你決定：」與「技術題」

### AC-02 帶理由的決策題放行 [unit]
#### 步驟
1. 同 AC-01，question 末尾加「要你決定：多一個確認彈窗，每次送出多一步」
2. 執行 ask-question-guard
#### 預期
- 沒有輸出（放行）

### AC-03 格式問題與缺理由一次列出 [unit]
#### 步驟
1. 一題 question 只有 10 字、也沒有「要你決定：」
2. 執行 ask-question-guard
#### 預期
- 同一則 deny 理由同時含「question 只有」與「要你決定：」

### AC-04 最後一次測試失敗就收手被擋 [unit]
#### 步驟
1. transcript：使用者 prompt → Bash `python3 -m pytest -q`，tool_result `is_error: true` → assistant 文字「測試失敗，請你看一下。」
2. 以 Stop payload（`stop_hook_active: false`）執行 stop-ledger
#### 預期
- 輸出 `decision: block`，理由含「先修到綠燈」

### AC-05 失敗後修好再收工放行 [unit]
#### 步驟
1. 同 AC-04，但失敗之後又跑一次 `python3 -m pytest -q`，tool_result 不是錯誤，最後回覆收工
2. 執行 stop-ledger
#### 預期
- 沒有輸出

### AC-06 已擋過一次就放行 [unit]
#### 步驟
1. 同 AC-04 的 transcript，Stop payload `stop_hook_active: true`
2. 執行 stop-ledger
#### 預期
- 沒有輸出

### AC-07 非測試指令失敗不管 [unit]
#### 步驟
1. 本回合最後失敗的 Bash 是 `ls /nope`，沒有任何測試或 build 指令
2. 執行 stop-ledger
#### 預期
- 沒有輸出

### AC-08 量測紀錄 [unit]
#### 步驟
1. transcript：使用者 prompt → AskUserQuestion（question 含「要你決定：版面變小」，tool_result 正常）→ 一筆 `is_error` 且內容「PreToolUse:Bash hook error: git-add-all：…」的 tool_result → 最後回覆「⏳ 等外部：等 CI」
2. 以暫存 HOME、未設 CLAUDE_CONFIG_DIR 執行 stop-ledger
#### 預期
- `stops.jsonl` 多一筆 `turn`：結尾狀態「⏳」、提問 1 題、理由「版面變小」、PreToolUse 被擋 1 次、擋下者 git-add-all、`fail_stop` 為 none

### AC-10 資訊題標記放行 [unit]
#### 步驟
1. 格式合格的一題，question 含「只有你知道：這台 Windows 要用哪個帳號登入」
2. 執行 ask-question-guard
#### 預期
- 沒有輸出（放行）

### AC-11 缺標記擋下時記事件 [unit]
#### 步驟
1. 同 AC-01，以暫存 HOME 執行 ask-question-guard
#### 預期
- deny；`stops.jsonl` 多一筆 `ask-denied`，含題目前 80 字

### AC-12 無人值守 worker 不被要求補標記 [unit]
#### 步驟
1. 環境變數 `AGENT_DISPATCH_UNATTENDED=1`，題目缺標記
2. 執行 ask-question-guard
#### 預期
- deny 理由是既有的無人值守訊息，不含「補上標記」

### AC-13 指令比對不誤中 [unit]
#### 步驟
1. 本回合最後失敗的 Bash 是 `git commit -m "fix pytest"`，另一筆失敗的是 `grep pytest notes.md`
2. 執行 stop-ledger
#### 預期
- 沒有 block 輸出

### AC-14 量測檔超過 5 MB 輪替 [unit]
#### 步驟
1. 暫存 HOME 的 `stops.jsonl` 先寫到 5 MB 以上
2. 執行 stop-ledger
#### 預期
- 出現 `stops.1.jsonl`，新的 `stops.jsonl` 只有本次一筆

### AC-09 指標帳本解析通過 [unit]
#### 步驟
1. 跑 `python3 scripts/ci/validate.py`
#### 預期
- exit 0；`metrics.yml` 新增四條 id 可被 yaml 解析，due 為 2027-01-04

## 交給實作者決定

- 測試或 build 指令的比對寫成一個可擴充的清單；之後有漏的再補。
- 版號：session-style minor。CHANGELOG「起因」寫使用者 2026-12-21 指示與四類卡點。
- `docs/agent-parity.md` 為新 hook 各補一列（其他 CLI：無）。
