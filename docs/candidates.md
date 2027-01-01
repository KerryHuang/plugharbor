# 候補改動

評估過、但依「改動要有起因」先延後的規則或機制。出現觸發條件寫的事故時，再照「做法」提案；CHANGELOG 的起因寫那次事故。

## C1 收工驗收提醒（close guard）

- **來源**：wayne930242/anchorloop 3.0.0 的 `pi/close-guard.ts`（2026-11-24 版），3.0 把 loop book、階段機制全拆掉，只留這一支，理由是每輪的額外成本（turn tax）。
- **做什麼**：一輪結束時讀對話紀錄；最後一次 `write`／`edit` 之後，宣告的驗收指令沒有一次通過的執行，就補一行提醒。不擋、不另起一輪、不寫檔，同一次改動只提醒一次。
- **觸發條件**：出現一次 agent 改完檔、沒跑宣告的驗收就回報完成的事故（回饋佇列或使用者當場糾正）。
- **做法**：
  - 規則：setup 的 home 目錄下 `shared/engineering.md`「目標驅動」的驗收方式改成可偵測的固定行（如 ``驗收：`<指令>` ``），要拿同等字數交換。
  - pi：agent-ops 加 extension，掛 `agent_before_settle`（同 `plugins/agent-ops/pi/guard.ts` 的形式）。
  - Claude Code：不用 Stop hook 擋（會逼多跑一輪）；改在 UserPromptSubmit 注入提醒，或 Stop 時只用 `systemMessage` 顯示給使用者。
- **評估日**：2026-11-25；當時佇列＋歸檔 91 筆，相關僅 1 筆（2026-11-11 本地 e2e，已另行處理）。

## C2 放寬檢查不算修好

- **來源**：anchorloop coding skill（2026-11-04 後版本；3.0 併入 loop card 第 1 條）。
- **內容**：提高門檻、加 allowlist／ignore、skip 或 xfail 測試、把檢查改成不擋，都是改關卡不是修好；回報要逐項點名理由，等使用者接受。
- **觸發條件**：出現 agent 靠放寬檢查過關的事故。
- **做法**：加進 setup 的 home 目錄下 `shared/engineering.md`「目標驅動」，字數拿同等內容交換。
- **評估日**：2026-11-09。

## C3 HTML 回覆的 explorer 模板與步驟／狀態元件

- **來源**：qingyuna/answer-me-with-html 0.6.4（commit `954545c`，MIT；已借用的是 0.5.11 版）。
- **內容**：新增 explorer 模板、steps／state／api 元件，以及 `--voice` 指令；可補進已借用它的 `delivery:demo-video`、`discovery:prototype-html`、`tickets:ticket-report`。上游沒有破壞性變更，也沒有安全修正。
- **觸發條件**：上述三個 skill 出現產出版面不夠用的回饋（例如要逐步說明流程、呈現 API 或狀態轉換卻只能塞成長段文字）。
- **做法**：重新深讀上游 0.6.x 的 explorer 模板與元件（bundle 須逐行審，不只看 diff），用自己的話改寫進對應 skill 的 `templates/`，並照「版號同步」更新；套用後更新 `harvest-lock.json` 該條目的 commit 與版本。
- **評估日**：2026-12-15（harbor-bot 週檢）。

## C4 邊界值驗收規範

- **來源**：2026-12-21 三方（Gemini／Claude／Codex）對照影片《多 AI Agent 開發的五種協作模式》審查發現。
- **內容**：`plugins/lifecycle/skills/spec/references/lean-template.md` 只要求每條關鍵規則「至少一個正例與一個反例」，而審查者照規定不跑測試；遇到門檻／上下限類規則（如上限 100），容易出現正例 50、反例 101 通過但「恰好等於 100」被誤拒的漏網。
- **觸發條件**：出現一次門檻或上下限邊界值誤判漏到審查之後才被發現的事故。
- **做法**：在 `lean-template.md` 補一句「有門檻或上下限的規則，正例須包含恰好等於門檻，反例取門檻外最近一格」，並於 `spec-check` 加上對應檢查項；不讓審查者預設跑測試。
- **評估日**：2026-12-21（三方審查）。

## C5 唯讀隔離能力分級與競合跨目錄保護

- **來源**：2026-12-21 三方審查（Codex 提出，已核實 `clis.mjs:59-64`、`ensemble.mjs:177-180`）。
- **內容**：`ask.mjs` 對 Claude 限讀檔工具、對 Codex 設 `read-only` sandbox，但 `agy` 無參數層唯讀（`--sandbox` 不限寫檔工具）；自動改派時隔離強度會隨 CLI 改變。`ensemble.mjs` 拒絕將輸出放在 `--cwd` 內僅為程序保護，不構成讀取權限邊界。
- **觸發條件**：出現唯讀短問答／審查發生非預期寫檔，或競合提案間互相讀取答案的事故（另於 `agy` 新版補齊參數層唯讀時複查）。
- **做法**：為硬性唯讀工作按 CLI 實際隔離能力篩選候選（不單靠模型等級路由）；競合若需強隔離，補充讀取範圍限制或驗證。
- **評估日**：2026-12-21（三方審查）。

## C6 並行合併後 CI 豁免改機械判定

- **來源**：2026-12-21 三方審查（Claude 提出，已核實 `plugins/agent-ops/skills/unattended/references/speed-rules.md:71`）。
- **內容**：`speed-rules.md` 允許 rebase 帶入他人改動時，若「與本分支改動的檔案無交集（含本分支測試與建置會引用的檔）」即沿用舊 CI 結果不重跑。但「會引用的檔」具遞移性，目前靠 LLM 判斷，可能漏掉語意衝突。
- **觸發條件**：發生一次 rebase 後沿用舊 CI 結果、合併後主線壞掉的事故。
- **做法**：以相依／影響範圍腳本或嚴格路徑白名單做機械判定；否則取消豁免一律重跑。
- **評估日**：2026-12-21（三方審查）。

## C7 審查退件格式補「預期／實際」

- **來源**：2026-12-21 三方審查（Claude 提出，對照 `plugins/agent-ops/skills/agent-dispatch/references/review-prompt.md:26`）。
- **內容**：現行審查範本要求「問題、具體反例（情境＋段落或檔案:行號）、建議修法」；影片建議補齊測試資料、預期結果、實際結果，讓修正者更易重現。
- **觸發條件**：出現修正者看不懂審查發現、導致修錯方向的返工事故。
- **做法**：於 `review-prompt.md` 第 2 節「必修／建議」格式補上可選的「預期／實際」欄（同步檢視是否影響回覆長度）。
- **評估日**：2026-12-21（三方審查）。

## C8 新舊比對基準的雜訊分類

- **來源**：harbor-bot 月檢 2027-01-01 評估 erkamyaman/rust-anything v6.5.0（commit `5c93a377`，MIT）的 `skills/rust-anything/whole-app.md`，只借做法、不裝。
- **內容**：`plugins/lifecycle/references/legacy-parity.md` 沒講比對基準怎麼處理不穩定輸出。上游做法：舊系統同一案例跑兩次，把差異分成值、順序、行數三種雜訊；順序與行數雜訊逐條問使用者、不默默放寬；正規化寫在案例，不寫在新程式；不得改已錄案例讓比對通過。
- **觸發條件**：出現一次新舊比對把雜訊當成相同、或改了基準讓比對通過，因而漏掉行為差異的事故。
- **做法**：在 `legacy-parity.md` 加「比對基準」小節，用自己的話寫上述四點。
- **評估日**：2027-01-01（harbor-bot 月檢）。
