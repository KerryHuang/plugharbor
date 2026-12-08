# plugharbor plugin／skill 邊界健檢（2026-12-08）

🔑 結論：14 個 plugin 中，按「一個 plugin 只管一個能力群」的標準，邊界需要調整的有 6 個：toolkit、workspace、browser-docs、research、ui-ux、lifecycle。公司 marketplace 要能「沿用一部分、取代一部分」，還缺三個擴充點，目前做不到：
1. hook 無法單獨關閉
2. 技術棧附錄無法由專案指定
3. 票務後端無法外掛

這三點是結構問題，比個別 skill 太大更優先處理。

範圍：72 skill、31 agent、40 條 hook 指令。由四組審查 agent 深讀，主控抽查關鍵說法。
- 細節見同目錄的 `toolkit-workspace.md`、`mainline.md`、`stack.md`、`browser-research-blog.md`。
- 盤點清單：`inventory.md`。
- 用量統計：`usage-60d.txt`，只含本機 Claude Code，不含 Windows 與公司機器，也不含 subagent 內部叫用。

## 一、公司版分級（A 通用／B 可設定／C 寫死個人偏好）

| plugin | 立場 | 說明 |
|---|---|---|
| workspace（git 與工程基礎 8 個 skill） | A | commit、worktree、branch cleanup、submodule、tmp-scratch、convention-first、cross-platform、quality-check 前半 |
| desktop、database 的 migration／orm-sync、ui-ux 的 designing／auditing、browser 的 live-drive／annotate、pdf-converter、graphify、transcribe | A | ⚠️ graphify 未附上游授權 |
| tickets、discovery、delivery、lifecycle 的 spec／spec-check／implement／qa-verify | B | 靠 `.plugharbor/*.yml`；規格範本與票務後端不能換 |
| backend、frontend | 正文 A／B，附錄 C | 附錄綁 MediatR、Dapper、Hangfire、自製 BaseRepository、Quasar |
| lifecycle:release | C | 整個綁 Git Flow＋Semantic Release，只能取代 |
| toolkit | 混合 | 護欄 A；派工與多 session C（綁 herdr）；對話風格 hook C；治理 B |
| unattended、project-setup、ai-radar 每日版、blog-capture、兒童附錄、schema-conventions／schema-docs | C | 個人環境或個人專案慣例 |
| ui-ux-pro-max | ⚠️ 不建議沿用 | 疑似搬自外部專案，repo 內沒有出處與授權標示；描述的資料與腳本並不存在 |

## 二、邊界問題（依嚴重度）

1. **toolkit 混了 6 個能力群**：通用護欄、個人對話風格（7 條 hook）、派工與多 session（12 條）、agent-system 治理、暫存生命週期、lifecycle 閘門。各群之間沒有共用程式，只有派工群內部互相 import。hooks.json 全部無條件註冊，裝了就全部生效。
2. **workspace 混入非 git／工程的東西**：
   - unattended：綁 herdr 和 toolkit
   - project-setup：綁 plugharbor 本身
   - dual-tool-mirror：與 project-setup 的 mirror.py 是兩套鏡像實作
   - agent-orchestration：與 dispatch.md 重複，本機已停用
   - quality-check 後半是 .NET 內容
3. **lifecycle 的 4 個工程 agent 歸屬錯誤**：architect、developer、reviewer、tester 不被 lifecycle 自己的 skill 派發，只被 backend、frontend、toolkit、workspace 使用（主控複核屬實）。cleanup-audit 也不屬開發主線。
4. **browser-docs 名實不符**：PDF 轉檔和瀏覽器無關。瀏覽器操作在 browser-surveyor、delivery:manual-explorer、lifecycle:qa-runner-ui 三處分叉，「唯讀、不按 Enter」的規則各寫一份。
5. **research 三件事不同群**：
   - graphify 被 4 個 plugin 當作選配依賴
   - ai-radar 一個 skill 做四件事，每日版只能在 plugharbor 跑
6. **技術棧附錄**：偵測表與退路在 19 個 SKILL.md 各寫一份，沒有同步檢查，措辭已經漂移。正文混入 legacy 映射、軟刪除、`Table/Alter/` 命名。database:orm-sync 和 backend:domain-model 對 entity 手寫與否的說法互相矛盾。
7. **過大的 skill**：
   - qa-verify：`--sweep` 依賴 tickets 慣例，應搬到 tickets
   - triage：單票與批次應拆開
   - meeting-minutes：錄音段應抽成 reference
   - operation-manual：292 行，接近上限
   - ai-radar
   - ui-ux-pro-max：描述 702 字、約 70 個觸發詞
8. **副本與同步**：
   - 開發主線 4 個 plugin 帶 85 份共用副本，約 700 KB，有 shared-copies.json 檢查。
   - `self-rotate.sh`、`worker_ctx.py` 在 toolkit 和 workspace 各有一份，內容逐位元組相同，但不在檢查清單內（主控複核屬實）。
   - discovery 為了一行選用引用，複製了 307 行的 domain-advisor。
9. **共用設定檔所有權不清**：只裝 tickets、discovery 或 delivery 的專案，也得建一個叫 `lifecycle.yml` 的檔。`config.md` 有四份副本，都沒標哪個鍵歸哪個 plugin 管。

## 三、公司 marketplace 需要的三個擴充點

| 擴充點 | 現況 | 缺了會怎樣 |
|---|---|---|
| hook 可選 | 全部無條件註冊；⚠️ Claude Code 有沒有「停用單一 plugin hook」的機制未查證 | 公司只要 git 紅線，就得連 AskUserQuestion 全形「（推薦）」強制、語言 guard 一起吃下 → 只能 fork |
| 技術棧附錄由專案指定 | `*.csproj` 一律對到 dotnet.md | 公司 .NET 若不用 MediatR／Dapper，只能 fork backend |
| 票務後端外掛 | 只實作 Linear／GitHub（Jira 只有未實測範例） | 接 Jira 或 Azure DevOps 得 fork tickets |

## 四、主控複核

- ✅ 確認屬實：
  - lifecycle 的工程 agent 只被外部 plugin 引用
  - self-rotate.sh、worker_ctx.py 是未受檢查的副本
  - ui-ux-pro-max 在 repo 內沒有出處，harvest-lock 也沒有條目
- ❌ 推翻：
  - 「delivery 有 10 份 references、4 支腳本沒被引用，可直接刪」不成立。從 skill 出發遞移追查，這些檔都連得到；腳本是被 import 使用的（已在 `mainline.md` 標註）。
- ⚠️ 未驗證：
  - hook 的實際耗時（一次 Bash 呼叫起 6 個 python 程序是推算的）
  - Claude Code 能不能單獨停用某條 hook
  - graphify、ui-ux-pro-max 的上游授權
  - 工程 agent 的實際派發頻率

## 五、近 60 天用量（僅本機 Claude Code）

- 高用量：unattended 66 個 session、agent-dispatch 55、tower 45、spec-check 35、implement 32、ticket-ops 26、ticket-create 22、spec 19、commit 17、feedback-review 16。
- 0 次叫用：backend、frontend、database 全部 skill，以及 research、ui-ux（designing-ui 除外）、delivery、多數 workspace 工具型 skill。
- ⚠️ 公司專案多在 Windows 和公司機器上跑，0 次不代表沒用，不能據此刪除。

## 六、討論裁決

- 2026-12-08：個人工作習慣留在 plugharbor，拆成可不裝的 plugin；不另開個人 marketplace，也不只加開關。
- 2026-12-08：目標架構採三層——通用層（guardrails、workspace、governance、transcribe、browser、doc-convert、graphify）、專案層（lifecycle、tickets、discovery、delivery、backend、frontend、database、desktop、ui-ux）、個人層（agent-ops、session-style、research、blog）；移除 agent-orchestration，dual-tool-mirror 併進 project-setup。先做不改名的部分，改名放後面。
- 2026-12-08：公司需要 Gitea 票務。tickets 新增 Gitea 後端，排進第一階段；照 ticket-ops 既有的 `contract.md` 加上各後端 reference 的格式加一份，不另做外掛機制（技術判斷：既有結構已經可以擴充）。
- 2026-12-08：移除 ui-ux-pro-max，其中獨有的內容併進 designing-ui。
- 2026-12-08：graphify 獨立成通用層的 plugin；SKILL.md 已經寫明是改寫版，但沒有授權資訊，要查清上游授權後補出處與 LICENSE 標示，沒查清前不放進公司版（技術判斷）。
