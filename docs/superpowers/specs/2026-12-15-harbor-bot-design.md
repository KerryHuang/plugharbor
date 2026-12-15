# plugharbor 專屬維護 bot（harbor-bot）

日期：2026-12-15
狀態：已核准（使用者 2026-12-15）

## 意圖與起因

使用者要在 Orca 建一個專門照顧 plugharbor 的 bot（使用者 2026-12-15），負責三件事：

1. 日常維護 plugharbor。
2. 定期上網找最近、最多人用的 plugin，借用值得借的做法。
3. 定期健檢，過時的移除或修正。

plugharbor 是 Claude Code、Codex、agy、pi 共用的唯一來源，也跑在 herdr、Orca 上。所以 bot 不能只綁一個工具或一個 AI，這條有兩層意思：

- **執行層**：bot 本身可以由不同 CLI 執行，額度用盡時自動換人。
- **相容層**：健檢要實測 plugin 在各 CLI 都載得起來、用得了。

現況：所需的引擎大多已經有了，缺的是排程、串接，以及跨 CLI 的實測。

| 已有的 | 位置 | 缺口 |
|---|---|---|
| 外部 plugin 搜尋與深讀、鎖定檔 | `plugins/research/skills/plugin-harvest` | research plugin 停用中；只能手動觸發 |
| AI 週報 | `plugins/research/skills/ai-radar` | 每日版綁 macOS launchd |
| Claude 規範比對 | `.claude/skills/plugin-healthcheck` | 只比 Claude 規範，不看其他 CLI |
| skill 品質盤點 | `.claude/skills/audit-skills` | 手動 |
| 機械檢查 | `scripts/ci/validate.py` | — |
| 各 CLI 安裝／登入／互叫 | `plugins/agent-ops/skills/agent-mesh-check` | 不驗 plugin 載入 |
| 派工路由 | `plugins/agent-ops/skills/agent-dispatch/scripts/route.mjs` | — |
| 各 CLI 對照表 | `docs/agent-parity.md` | 大量「未驗證」；沒有 herdr、Orca 欄 |
| Orca bot 與排程 | `orca bot create`、`orca automations create --bot … --trigger … --precheck …` | — |

## 已拍板的決定（使用者 2026-12-15）

| 題目 | 決定 |
|---|---|
| 動手程度 | 小修自動 commit＋push 進 main；大改發 PR，由使用者核准後才合 |
| 多 AI 範圍 | 執行層、相容層兩層都要 |
| research plugin | 只讓 bot 用；使用者平常的 session 維持停用 |
| 回報管道 | 摘要貼在 Orca bot 聊天室；待核准的改動走 GitHub PR |
| 做法 | 中立 runbook＋確定性前置檢查腳本（見「做法比較」的 B） |
| 外部掃描頻率 | 每週由腳本免費抓排行、與上週快照比對；有新進榜或已採納上游更新才叫醒 AI 深讀 |

## 目標、非目標、反目標

**目標**
- 每週、每月自動跑，沒問題時不花 AI 額度。
- 小修（定義見白名單）不必人工介入；大改一律成為可審的 PR。
- 每次月健檢後，`docs/agent-parity.md` 的「未驗證」格子要變少，並補上 herdr、Orca 兩欄。
- 流程寫在 repo 裡、有版控，任何 CLI 讀 runbook 都做得下去。

**非目標**
- 不新增對外發佈的 plugin 或 skill。bot 只維護 plugharbor 本身，屬於 repo 專屬內容（AGENTS.md「只寫通用內容」）。
- 不取代 CI；CI 照舊跑 `validate.yml`。
- 不自動合併 PR。

**反目標**（技術上能動，但等於失敗）
- bot 把含外洩樣式、或沒過 `validate.py` 的內容推上公開 repo。
- 沒有事故或統計佐證，就新增或改寫 skill（違反「要有起因」）。
- 每週都叫醒 agent 卻回報「沒事」，白白燒額度。
- PR 堆著沒人看，因為一次開太多、或沒有排序。
- 只用 Claude 跑、只在 Claude 驗，就宣稱「各 CLI 都相容」。

## 做法比較

| 做法 | 內容 | 取捨 | 結論 |
|---|---|---|---|
| A. 只寫中立 runbook | `docs/bot/runbook.md`，automation prompt 只寫「照 runbook 做」 | 最簡單；但每次都叫醒 agent，小修靠 AI 臨場判斷 | 不選 |
| **B. runbook＋前置檢查腳本** | 腳本先跑確定性檢查，輸出問題清單；清單空的就不叫醒 agent；小修白名單寫死在腳本 | 最省額度、判定穩定；要多維護一支腳本 | **選用** |
| C. 只寫在 Orca bot 人設 | 流程放在 bot 的 purpose／does 文字 | 最快；不進版控、其他 CLI 讀不到，與不綁工具的目標衝突 | 排除 |

## 設計

### 元件

```
docs/bot/runbook.md          ← 給 agent 讀的流程（CLI 中立，不用 Claude 專屬語法）
scripts/bot/precheck.py      ← 確定性檢查；輸出 findings JSON；exit code 決定叫不叫醒 agent
scripts/bot/autofix.py       ← 只處理白名單內的小修，每項可重跑（idempotent）
scripts/bot/tests/           ← 兩支腳本的測試，進 CI
docs/bot/state/              ← 外部排行快照（週比對用）
docs/bot/reports/            ← 每次執行的報告（月健檢的報告留存；週掃描只留最近幾份，數量由實作決定）
Orca：bot「harbor-bot」＋兩條 automation（週、月）
```

### 流程

```
Orca automation（cron）
  └─ --precheck: python scripts/bot/precheck.py --mode weekly|monthly --out <findings.json>
        exit 0 且沒有 findings → 本次不叫醒 agent，結束
        有 findings → 叫醒 agent，prompt：「讀 docs/bot/runbook.md，處理 <findings.json>」
              ├─ 執行者：先跑 route.mjs pick 選 CLI；額度用盡時換下一個候選
              ├─ 小修：autofix.py → validate.py → 外洩檢查 → commit＋push main
              ├─ 大改：在 ../plugharbor-bot-<日期> 開 worktree → 修改 → validate.py → 開 PR
              └─ 摘要：orca bot reply 貼回 bot 聊天室（附 PR 連結、自動修了哪些）
```

**precheck 的 exit code**（依 `orca automations create --help`）：exit 0 才執行 agent；非 0、出錯、逾時都跳過。所以：

- 有 findings：exit 0，叫醒 agent。
- 沒有 findings：exit 非 0，例如 `3`，代表「無事」。stdout 印出 `NO_FINDINGS`，在 `orca automations runs` 看得出是跳過，不是失敗。
- 腳本崩潰：攔下例外後寫成一筆 `precheck-error` finding，exit 0 叫醒 agent 回報。不能讓崩潰的非 0 被當成「跳過」吞掉（缺席不等於通過）。

上線前要實際觸發一次，確認這三種情況都照預期走。

### 每週（外部掃描＋輕量健檢）

precheck 確定性項目：
- `validate.py`
- `harvest.py lock check`：已採納的上游有沒有更新
- 各 CLI 版本與上週比對，有沒有升級（升級就排進下次月健檢的實測重點）
- 外部排行快照：免費抓 skills.sh API 與 GitHub 搜尋（近期星數或安裝數高的 plugin／skill），與上週快照比對；出現新進榜項目，才產生 `external-new` finding。快照存在 `docs/bot/state/`。

有 `external-new` 或 lock 有更新時，才叫醒 agent：
- 只對新進榜或上游有更新的項目跑 `plugin-harvest --lean`，產出評估卡，不改檔。
- 值得借的寫成 PR（修改 skill），或寫進 `docs/candidates.md`（沒有起因時延後）。
- 已知代價：排行沒反映出來的好做法會漏掉。這部分由月健檢的 ai-radar 補。

### 每月（完整健檢）

1. **規範漂移**：`plugin-healthcheck` 逐一比對各 plugin；另外比對 Codex、agy、pi 的官方 plugin／skill 規範有沒有改。
2. **跨 CLI 實測**：在 Claude、Codex、agy、pi 各自
   - 載入每個 plugin
   - 叫一次代表性 skill
   - 觸發一次 hook（含刻意壞掉的情境）

   herdr、Orca 驗的是「在裡面啟動各 CLI 時，plugin 和 hook 有沒有照常生效」。結果寫回 `docs/agent-parity.md`，把「未驗證」換成實測日期。

   本機（Windows）實況（2026-12-15 查證）：claude、codex、agy、pi、orca 都有裝，herdr 沒有裝。herdr 欄只在有裝的機器上實測，本機跑時標「本機無 herdr，沿用上次結果」，不寫成通過。
3. **過時判定**（命中任何一條就列為候選，刪除一律走 PR）：
   - 用量：`usage-report`／transcript 統計，N 天沒被叫用的 skill（N 由實作決定，建議 90 天）。資料只有這台機器的，別台機器常用的 skill 可能被誤判，所以這一條只列為候選，刪除走 PR。
   - 重疊：功能已被 superpowers 或官方 plugin 涵蓋。
   - 失效：引用的外部指令、API、檔案路徑已不存在。
   - 規範：用到 CLI 已棄用的 frontmatter 或 hook 事件。
4. `audit-skills`：重複與格式問題。
5. 到期的 retrospective 指標：只提醒使用者，不代跑。

### 小修白名單（autofix.py 機械判定）

只有下列情況可以直接 push main，其他一律走 PR：
- 三處版號不一致（plugin.json、marketplace.json、README），而且 CHANGELOG 已經有該版號。
- 根 README 或 plugin README 的 skill／agent 清單，與實際目錄不符。
- 交互引用的路徑斷掉，而且目標可以唯一對應到改名後的位置。
- `docs/agent-parity.md` 依實測結果更新格子。

push 前的硬性關卡：`validate.py` 通過、外洩黑名單掃描通過、`git diff --cached` 只含白名單的檔案。任何一關沒過，就降級為 PR。白名單的改動同樣照 AGENTS.md「版號同步」：碰到 `skills/` 等目錄時要 bump 版號並寫 CHANGELOG，起因寫「harbor-bot 月健檢 <日期>」。

### 多 AI 執行層

- automation 的 `--agent` 只決定第一棒由誰執行。runbook 第一步就跑 `route.mjs pick <類型>`；選中的不是自己時，改用 `agent-dispatch` 交辦。額度用盡則換下一個候選。
- runbook 只用各 CLI 都有的能力：讀檔、shell、git、gh。Claude 專屬工具（Agent、AskUserQuestion）不寫進必要步驟。
- research 的 skill 由 runbook 指示「直接讀 `plugins/research/skills/<skill>/SKILL.md` 照做」，不靠啟用 plugin，所以使用者的 session 不受影響。

### Orca 設定

- bot：`orca bot create --offer --name harbor-bot --purpose "維護 plugharbor：每週掃描外部 plugin、每月健檢，小修自動推、大改發 PR" --worktree <../plugharbor-bot>`（由使用者在卡片上按同意）。
- bot 的工作目錄是專屬 worktree `../plugharbor-bot`，不用使用者的主 checkout，避免碰到未提交的改動。
  - 小修：每次先 `git pull --rebase`、`tower.py radar`，在這個 worktree 修改後 push main。
  - 大改：從它另開 `../plugharbor-bot-<日期>` 分支 worktree。
- 權限（2026-12-15 查證）：`gh` 已登入，main 沒有 branch protection，也沒有 ruleset，所以可以直接 push；CI 在 push 之後才跑，CI 紅燈時由下一輪 precheck 抓到。
- automation 兩條：每週一次、每月一次（時段由使用者決定，預設週一 09:00、每月 1 日 09:00），`--bot harbor-bot --precheck "<python> scripts/bot/precheck.py …" --results-to chat`。
- 執行環境：使用者的這台 Windows 機器，Orca 有開著才會跑。

### 失敗處理

- precheck 腳本本身崩潰：不能當作「沒有問題」處理（缺席不等於通過）。要叫醒 agent 或直接回報錯誤。
- 一次最多開 K 個 PR（建議 3 個），依嚴重度排序，其餘寫在摘要裡等下次處理。
- 上一輪的 bot PR 還沒合，就不重複開同主題的 PR，改在原 PR 留言更新。

## 交給實作者決定的事

- `precheck.py` 的 findings JSON 格式與嚴重度分級。
- 週報告保留幾份、檔名格式。
- 過時判定的天數門檻（建議 90）與 PR 上限（建議 3）。
- 跨 CLI 實測要挑哪些代表性 skill 和 hook（每個 plugin 至少一個）。
- herdr、Orca 欄位在對照表的呈現方式。

## 驗收

- `scripts/bot/tests` 的測試涵蓋：
  - 白名單判定（含不該修的反例）
  - precheck 崩潰時不回報「沒問題」
  - findings 為空時的 exit code（非 0，且印出 `NO_FINDINGS`）
  - 排行快照比對：有新進榜才產生 finding
- 實際觸發一次週 automation：無問題時 agent 沒被叫醒（看 `orca automations runs`）。
- 刻意製造一個版號不一致，確認 bot 自動修好並 push，CI 綠燈。
- 刻意製造一個大改情境（例如假的過時 skill），確認 bot 開了 PR、沒有 push main。
- 把 automation 的 `--agent` 改成 codex 跑一次，確認流程能走完。
