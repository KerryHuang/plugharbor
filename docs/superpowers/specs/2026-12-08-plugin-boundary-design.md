# plugharbor plugin 邊界重整：通用／專案／個人三層
> 實作前檢查：✅ 2026-12-08（內容 90cde8fd）

日期：2026-12-08
依據：`docs/audits/2026-12-08-plugin-boundary/`（健檢報告與四份分組細節）

## 意圖與起因

使用者要開始建置公司的 plugin marketplace，打算沿用一部分 plugharbor 的 plugin。公司需求太客製、或與 plugharbor 衝突的部分，則由公司版取代。

現況做不到這點，因為三類東西混在同一個 plugin 裡：
- 公司可以直接用的通用能力
- 靠設定就能客製的能力
- 使用者個人的工作習慣：herdr 派工、對話風格 hook、blog、兒童受眾附錄

最明顯的例子是 toolkit。它的 35 條 hook 一裝就全部生效，所以公司只想要 git 紅線 guard 時，也會連帶裝到「AskUserQuestion 推薦選項一定要標全形（推薦）」和語言 guard。

本次重整的起因（AGENTS.md「要有起因」）：公司 marketplace 的需求（使用者 2026-12-08 提出），以及健檢報告列出的邊界證據。每個 plugin 的 CHANGELOG 都要寫這條起因，並指向健檢報告。

## 目標、非目標、反目標

**目標**
1. 公司只要安裝「通用層」的 plugin，就拿得到通用能力，而且不會被任何個人習慣影響。
2. 每個 plugin 只管一個能力群，description 寫得出一句話的職責。
3. 公司要的客製點靠設定或專案檔就能接上，不必 fork。本次要做的客製點有三個：
   - Gitea 票務後端
   - 由專案指定技術棧附錄
   - 設定鍵寫明歸哪個 plugin 管

**非目標**
- 不建公司 marketplace 本身，也不寫公司版的 plugin。
- 不新增功能。唯一的例外是 Gitea 後端。
- 不做「逐條 hook 開關」。拆成可以不裝的 plugin，就已經取代了開關。

**反目標（技術上做完了，但這樣算失敗）**
- 使用者本機在每個階段結束時，只要照 `setup/install.sh` 裝好全部 plugin，行為就必須和重整前一樣。不能少任何一條 hook、guard 或 skill。
- 公司只裝通用層時，仍然會觸發個人風格 hook。
- 搬家後留下孤兒引用，例如 `toolkit:xxx` 指向已經不存在的位置。

## 約束

- 每個 plugin 都必須能單獨安裝。叫用其他 plugin 一律是可選的，並寫明沒裝時的退路（`.claude/rules/plugin-structure.md`）。
- 版號同步、CHANGELOG、README 的 skill 表、`validate.py` 都要通過（AGENTS.md）。
- Claude Code 從 GitHub 取 plugin，所以每個階段要 push 並 bump 版號才會生效。push 前先用 `claude --plugin-dir` 實測。
- 外洩規則：新檔案同樣要過 denylist 檢查。
- repo 有多個 session 並行，每個階段開工前要先跑 `tower.py radar`。

## 做法（已選）

考慮過三種排法：
1. **照公司需要排**：先切出通用層，再收斂專案層，最後處理個人層改名。
2. 照改動風險排：先把內部小改全部做完，最後一次拆 plugin 加改名。公司要等到最後才能挑著裝。
3. 一次到位：一個 BREAKING 版本全部拆完。和並行 session 衝突的機率最高，出問題也難回退。

**使用者選了第 1 種**：公司最早拿到乾淨的通用層，最貴的改名（toolkit 約 77 處引用）排在最後。

## 目標架構（使用者已核准）

| 層 | plugin | 內容 |
|---|---|---|
| 通用 | guardrails（新） | guard.py 引擎、git-add-all、git-destructive、loop-guard、notification |
| 通用 | workspace | commit、worktree、submodule-relay、triage-branch-cleanup、tmp-scratch（加上暫存 hook）、convention-first、cross-platform、quality-check（只留通用段）、cleanup-audit |
| 通用 | governance（新） | config-doctor、context-diet、tidy-memory、feedback-review、retrospective、context-hygiene（縮短後）、5 個 reviewer agent、治理類 hook |
| 通用 | transcribe（新） | transcribe |
| 通用 | browser-docs（第三階段改名 browser） | live-drive、annotate-screenshot、browser-surveyor |
| 通用 | doc-convert（新） | pdf-converter、doc-fidelity-reviewer |
| 通用 | graphify（新） | graphify |
| 專案 | lifecycle | spec、spec-check、implement、qa-verify（只處理單張）、release，加上 implement-gate hook |
| 專案 | tickets | 現有內容，加上 qa-sweep、拆開的 triage、Gitea 後端 |
| 專案 | discovery、delivery | 現有內容，經過收斂 |
| 專案 | backend | 現有內容，加上 architect、developer、reviewer、tester 四個 agent，以及 quality-check 的 .NET 段 |
| 專案 | frontend、database、desktop、ui-ux | 現有內容；ui-ux 移除 ui-ux-pro-max |
| 個人 | agent-ops（第三階段由 toolkit 改名而來） | agent-dispatch、agent-mesh-check、team、tower、handoff、unattended、project-setup（併入 dual-tool-mirror）、派工類 hook、herdr guard |
| 個人 | session-style（新） | 7 條對話風格 hook |
| 個人 | research | ai-radar、plugin-harvest |
| 個人 | blog | 不變 |

移除：workspace:agent-orchestration、ui-ux:ui-ux-pro-max。

## 已定裁決

- 個人習慣留在 plugharbor，拆成可以不裝的 plugin。不另開個人 marketplace，也不只加開關。
- 照上表的三層架構執行。先做不改 skill 名稱的部分，改名放後面。
- 公司需要 Gitea。照 ticket-ops 既有的「`contract.md` 加上各後端一份 reference」格式，新增 Gitea 後端，不另做外掛機制。
- 移除 ui-ux-pro-max，把它獨有的內容併進 designing-ui。
- graphify 獨立成 plugin。上游授權查清楚之前，不列入公司版建議清單。

## 階段一：通用層可以獨立安裝

**完成條件**：在乾淨的設定目錄只裝通用層 plugin 時，git 紅線 guard 會作用，而 AskUserQuestion 不標（推薦）不會被擋。另外，使用者本機裝好全部 plugin 後，`install.sh --check` 回 0，hook 數量是重整前加 1（toolkit 為 herdr guard 自帶的 `guard.py` 多一條），其餘腳本一一對上。

1. **guardrails**（新，user 層）：從 toolkit 搬出以下內容：
   - hook 腳本：`guard.py`、`loop-guard.py`、`notification.sh`、`run-py.sh`（副本）
   - guard 規則：`guards/git-add-all.md`、`guards/git-destructive.md`
   - pi 用的 `guard.ts`、`guard-core.mjs`
   - hook 測試
   - `setup/install.sh` 裡「toolkit 裝好才移除舊 guard」的條件，改成看 guardrails。
   - **我的判斷**：三條 herdr guard（herdr-tab-create、herdr-pane-run-agent、hc-run-agent）留在 toolkit。toolkit 自帶一份 `guard.py` 副本，列進 `shared-copies.json`，並加一個參數，讓它只讀自己 plugin 的 `guards/`，不讀 `~/.claude/guards` 與專案層。這樣 user 層、專案層的 guard 只由 guardrails 評估一次，不會跳兩次確認。不搬到 setup 的 home 目錄 `guards/` 的理由：那個目錄要加 `--with-home` 才會安裝，沒加的機器會少三條 guard。
   - pi 同理：`pi/guard.ts`、`guard-core.mjs` 搬到 guardrails 後，toolkit 也自帶一份（列進 `shared-copies.json`），只評估 toolkit 自己的 `guards/`，pi 上的 herdr guard 才不會消失。（spec-check 2026-12-08 補）
2. **session-style**（新，user 層）：搬出以下 7 條 hook：
   - reply-language-guard（PreToolUse 與 Stop 各一條）
   - ask-question-guard
   - context-size-reminder
   - text-question-guard
   - auto-session-title
   - compact-context

   compact-context 裡指向 handoff 的那句，改成「找得到 handoff 才指路」。
3. **governance**（新，user 層）：
   - 搬出 skill：config-doctor、context-diet、tidy-memory、feedback-review、retrospective，以及 `references/improvement-loop.md`。
   - 搬出 5 個 reviewer agent。
   - 搬出 hook：feedback-capture、disabled-skills（兩條）、memory-context、feedback-reminder、retro-due-reminder。
   - 搬出 pi 擴充 `pi/memory.ts`（與 memory-context 同一功能），`package.json` 的 `pi.extensions` 跟著改。（spec-check 2026-12-08 補）
   - 改寫 `disabled-skills.py` 裡寫死的 `MARKETPLACE = "plugharbor"`，改成讀 plugin 自己所屬的 marketplace（讀法由實作者決定）。
4. **transcribe**（新，user 層）：搬出 skill 和測試。discovery:meeting-minutes 的引用跟著改，並保留退路。
5. **暫存 hook 搬進 workspace**：scratch-ledger（三條）與 rm-scratch-allow。tmp-scratch 裡「裝了 toolkit 時」的說法同步改掉。
6. **implement-gate 搬進 lifecycle**：做完這一步，toolkit 不再引用 lifecycle。
7. **toolkit 只留派工群**：agent-dispatch、agent-mesh-check、team、tower、handoff，加上派工類 12 條 hook。名稱在第三階段之前不改。
8. **doc-convert**（新，user 層）：從 browser-docs 搬出 pdf-converter 和 doc-fidelity-reviewer。四份 shared-preludes 副本與 `shared-copies.json` 跟著改。
9. **graphify**（新，user 層）：從 research 搬出。lifecycle、tickets、discovery、delivery 四處選配引用跟著改。上游是 Graphify-Labs/graphify；PyPI 頁面寫 Apache-2.0，但 repo 的 LICENSE 原文沒讀到，實作時要再確認一次。確認後在 plugin 內補上 NOTICE，寫明改寫自上游與授權。如果確認不是允許改寫散布的授權，就停下來回報。
10. **移除 ui-ux-pro-max**：designing-ui 沒有的段落，用自己的話改寫後併進 designing-ui，不逐字複製（避免帶入上游授權義務）。其餘刪除。
11. **tickets 加 Gitea 後端**：新增 `references/gitea.md`，完整實作 `contract.md` 列出的每一項操作。`ticket.tool: gitea` 時載入。`config.md` 的鍵表加上 Gitea 需要的鍵。以最新版 Gitea 為準，用本機 docker 起一個實測每項操作。Gitea 沒有原生 sub-issue，父子票與看板狀態用 label 表示；issue dependencies 沒開時，blocked-by 改成在票上留言註記。這些降級做法寫進 `gitea.md`。之後要在公司的 Gitea 實例上再驗一次（使用者 2026-12-08 裁決）。
12. **補上同步檢查**：`self-rotate.sh`、`worker_ctx.py` 在 toolkit 和 workspace 各有一份逐位元組相同的副本，加進 `shared-copies.json`。第三階段 unattended 搬走後，這兩份副本就消失。
13. **setup 與 CI**：
    - `lib.sh` 的 `PH_USER_PLUGINS` 加上 guardrails、session-style、governance、transcribe、doc-convert、graphify。setup 測試跟著改。
    - 注意：「通用層」指的是公司要不要裝，「user 層」指的是安裝範圍，兩者不同。這 6 個都裝在 user 層。
    - `validate.yml` 加上新 plugin 的測試路徑。
    - `marketplace.json`、根 README 表、`docs/agent-parity.md` 同步更新。
    - `setup/README.md` 加一段「公司只裝通用層」的清單。

**引用變更**：這一階段 skill 本身不改名，但搬到別的 plugin，前綴會變，例如 `toolkit:retrospective` 變成 `governance:retrospective`。全 repo 的引用、`skillOverrides`、使用者層規則的副本都要一起改。

## 階段二：專案層收斂

1. **四個工程 agent 搬進 backend**：architect、developer、reviewer、tester。frontend、toolkit、workspace 的引用跟著改，保留 general-purpose 退路。**我的判斷**：放 backend，不新開 engineering plugin。理由是這四個 agent 的詞彙本來就是 backend 的分層與 CQRS 概念，少一個 plugin 也比較好維護。
2. **cleanup-audit 從 lifecycle 搬到 workspace**。
3. **qa-verify 的 `--sweep` 獨立成 tickets:qa-sweep**。qa-verify 只處理單張。
4. **triage 拆成單票和批次兩個 skill**。命名由實作者決定，description 要能互相分辨。
5. **meeting-minutes 的錄音段抽成 reference**。**operation-manual 的 S4 段與事故敘事移到 references**。
6. **技術棧附錄**：
   - backend、frontend、database、desktop、ui-ux 的偵測表與「沒有對應附錄」的退路，各 plugin 抽成一份 `references/stack-detect.md`，SKILL.md 只留一行指向它。19 份副本因此消失；跨 plugin 的副本列進 `shared-copies.json`。
   - stack-detect 加一條規則：專案的 AGENTS.md 或 `.claude/rules/` 指定了附錄路徑，就優先於內建偵測。
   - 現在的 `dotnet.md`、`vue.md` 改成能看出適用框架的名稱（例如 MediatR＋Dapper＋Hangfire、Quasar＋Pinia），並標明適用條件。
7. **通用正文去掉特定慣例**：
   - backend:domain-model 的 legacy 映射與擴充表、cqrs §7 與 §8、data-access 的 DeleteFlag，搬進附錄。
   - database:schema-conventions 與 schema-docs 寫死的 `Table/Alter/` 命名與 view 註解格式，搬進附錄。
   - frontend-architecture 的四層 KPI 搬進附錄。
   - domain-model 與 orm-sync 的矛盾：domain-model 加一句「DB-first 時改走 database:orm-sync」。
8. **quality-check**：.NET 工作流與覆蓋率門檻搬進 backend 附錄。workspace 只留通用驗證原則。
9. **設定鍵歸屬**：
   - `config.md` 的鍵表加兩欄：「擁有者 plugin」和「讀取者」。
   - `validate.py` 檢查 skill 內 `config.py get <key>` 用到的鍵都出現在鍵表裡。
   - 檔名 `lifecycle.yml` 不改，列為待決，等下一個 BREAKING 版本再處理。
10. **discovery 去掉副本**：拿掉 domain-advisor 與 silent-failure-hunter 的副本，改成可選叫用 lifecycle 或 tickets 的原版，沒裝時用 general-purpose 加角色說明當退路。
11. **個人環境痕跡改成參數**：
    - qa-verify、operation-manual 裡的 `127.0.0.1:9222`、`claude-shared-chrome`。
    - live-drive 用 `-test`／`-staging` 判斷可寫環境的規則，以及寫死的 1680x1000 視窗尺寸。
12. **瀏覽器規則單一來源**：「唯讀、不按 Enter」這類操作規則以 browser-docs 為準，manual-explorer 和 qa-runner-ui 改成引用它。沒裝 browser-docs 時保留最小的內嵌版本當退路。

## 階段三：個人層改名

1. **toolkit 改名為 agent-ops**：
   - 約 77 處引用一起改。
   - install.sh 加上舊名對新名的對照，自動卸舊裝新。
   - `skillOverrides` 與 `enabledPlugins` 寫遷移說明。
   - `claude-settings.template.json` 裡的 `toolkit:handoff` 鍵跟著改。
2. **unattended 加 autopilot hook 從 workspace 搬進 agent-ops**。workspace 裡 `mux.py`、`self-rotate.sh`、`worker_ctx.py` 三份副本刪除。
3. **project-setup 搬進 agent-ops，並和 dual-tool-mirror 合併**：兩套鏡像實作合成一套，以不會互相覆蓋的那套為準。
4. **刪除 agent-orchestration**。
5. **context-hygiene 縮短並搬進 governance**：縮到約 60 行；「/clear 後 brief 範本」改成指向 handoff 的範本。
6. **browser-docs 改名為 browser**。
7. **research 清理**：ai-radar 刪掉對不存在的 `update-knowledge-base` 的引用，description 縮短。

## 驗收

每個案例標題後的括號寫適用階段：「每階段」表示三個階段都要過。

### AC-01：repo 規範通過（每階段） [cli]
#### 步驟
- 在分支根目錄執行 `python3 scripts/ci/validate.py`
#### 預期
- exit 0，最後一行為「✓ N 個 plugin 驗證通過」

### AC-02：CI 全綠（每階段） [cli]
#### 步驟
- push 分支後看 `.github/workflows/validate.yml` 的 run
#### 預期
- plugin 腳本測試、`node --test`、hook 測試（pytest 與 shell）、`setup/tests` 全部 pass

### AC-03：本機行為不變（每階段） [cli]
#### 前置條件
- 重整前先列一次 Claude Code 註冊的 hook 清單（plugin、事件、matcher、腳本）存檔
#### 步驟
- 執行 `setup/install.sh --check`
- 重整後再列一次 hook 清單，與重整前比對
#### 預期
- `install.sh --check` exit 0
- 階段一 hook 數量為重整前加 1（toolkit 只評估 herdr guard 的 `guard.py`），其餘腳本名稱一一對上；之後各階段數量相同

### AC-04：跨機器、跨 CLI（每階段） [cli]
#### 步驟
- Mac 與 Windows 桌機各自對 Claude Code、Codex、agy、pi 跑一次 install.sh
- 每個 CLI 觸發一次 git 紅線 guard（`git add -A`）
- Codex 重新跑 `/hooks` 信任
#### 預期
- 8 個組合的 `git add -A` 都被擋
- adapter 路徑（`setup/adapters/notify.mjs`、`loop-guard.mjs`、`sync-user.mjs`）與 pi extensions 指到新的 plugin
- 都通過才 push（使用者 2026-12-08 裁決）

### AC-05：通用層乾淨（階段一） [cli]
#### 前置條件
- 乾淨的 `CLAUDE_CONFIG_DIR`，只裝通用層 plugin
#### 步驟
- 用 `claude -p` 讓 agent 執行 `git add -A`
- 用 `claude -p` 讓 agent 呼叫一次不標（推薦）的 AskUserQuestion
- 用 `claude -p` 要求 agent 用英文回覆
#### 預期
- `git add -A` 被擋
- 不標（推薦）的 AskUserQuestion 不被擋
- 英文回覆不被擋

### AC-06：沒有孤兒引用（每階段） [cli]
#### 步驟
- grep 已搬走的舊前綴（例如 `toolkit:retrospective`）
#### 預期
- 結果為 0（CHANGELOG 與歷史報告除外）

### AC-07：Gitea 後端（階段一） [cli]
#### 前置條件
- 本機 docker 起最新版 Gitea
#### 步驟
- 照 `references/gitea.md` 跑一遍 `contract.md` 的每項操作
#### 預期
- 每項操作都成功，或照 `gitea.md` 寫明的降級做法完成

### AC-08：附錄覆寫（階段二） [cli]
#### 步驟
- 測試專案的 AGENTS.md 指定一份假附錄，叫用一個 backend skill
#### 預期
- skill 回報第一行寫的是那份假附錄

## 留給實作者決定

- 每個 plugin 的版號：新 plugin 從 0.1.0 起；搬出內容的 plugin 照「刪 skill 算 BREAKING」決定級距。
- disabled-skills 判斷自己所屬 marketplace 的方式。
- Gitea 後端用 `tea` CLI 還是 REST API。以 contract.md 能完整實作、在 Windows 也能跑為準。
- triage 拆開後兩個 skill 的名稱。
- 每個階段內部的 commit 切法。
