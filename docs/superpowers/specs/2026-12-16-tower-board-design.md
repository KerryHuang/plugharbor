# 塔台看板：本機網頁即時看各 session 狀況

日期：2026-12-16。狀態：使用者已核准（2026-12-16）。外觀依據：同目錄 `2026-12-16-tower-board-mockup.html`（假資料樣稿）。

## 目的

使用者同時開很多 session／worker，散在不同 repo（含公司機）。離開一陣子回來，要一眼看出：誰還在跑、誰做完、誰卡住或撞檔。
現在只能逐個 `tower.py radar`、`team.py board`、切 Herdr 分頁，資訊分散。

起因：使用者 2026-12-16 提出，附參考截圖（深色卡片牆：專案 → 分頁 → agent，每列有角色、狀態、經過時間、子 agent 縮排）。

## 目標

- 一頁看完本機所有 repo 的：活著的終端（有 Herdr 時）、塔台航班、工作卡。
- 每幾秒自動更新，不用手動重新整理。
- 跟著 agent-ops plugin 發佈；任何人裝了在自己電腦啟動，看自己機器的資料。

## 不做（第一版）

- 任何寫入操作：開 pane、送訊息、release 航班、改卡（使用者 2026-12-16：純看）。
- 手機／iPad、經 Tailscale 對外（使用者 2026-12-16：只在這台 Mac）。
- Orca 終端來源。
- 新增 hook 記錄「最近用的工具」：會加重每次工具呼叫的 hook，等實際用過嫌不夠再做。

## 反目標

- 看板拖慢或改動既有 hook、`tower.py`／`team.py` 的行為。
- 網頁被同網段其他機器或其他網站讀到資料（只聽 127.0.0.1、無寫入端點）。
- 公開 repo 出現個人路徑、主機名稱（測試 fixture 用假資料）。

## 做法比較

| 做法 | 取捨 | 結果 |
|---|---|---|
| Python 內建模組本機 server＋單頁 HTML，網頁輪詢 JSON | 無相依、跨平台、與 tower.py／team.py 一致；外觀靠手寫 CSS | **使用者 2026-12-16 選定** |
| 定時重寫靜態 HTML（仿 usage-report） | 寫法少；整頁閃、不夠即時，還要常駐產生程式 | 不採 |
| React／Vite app | 互動最強；plugin 要帶 node 與 build 產物 | 不採 |

## 使用者裁決（2026-12-16）

- 情境：離開後回來看全局。
- 只在本機看；別人裝 plugin 看自己的。
- 第一版純看。
- 沒有 Herdr 也要能用（降級顯示）。
- 遠端機器（Herdr 連著的，如公司機）第一版就要看到塔台航班與工作卡，不只終端狀態。

## 設計

### 落點與啟動

- 放在既有 `plugins/agent-ops/skills/tower/`：`scripts/board.py`（server＋資料合併）、`scripts/board.html`（單頁）。不新增 skill，避免常駐 description 變胖；tower SKILL.md 的子指令速查加一列、正文加一小節「看板」。（我的決定）
- 啟動：`board.py [--port N] [--no-open]`；`board.py --snapshot` 印本機合併結果 JSON 後結束（給遠端呼叫用）。預設找一個空的 port、印出網址、開瀏覽器；Ctrl+C 結束。前景執行，agent 要開時用背景執行並回報網址。
- 只綁 `127.0.0.1`。只有兩個 GET：`/`（HTML）、`/api/state`（JSON）。

### 資料來源與合併

每次 `/api/state` 即時讀（不落地快取檔）：

1. **Herdr**（可選）：`herdr-app ls`（輸出即 JSON，頂層 `spaces[]`、`recent[]`）取 space → tab → terminal。terminal 欄位：`terminal`（遠端帶機器前綴，如 `<machine>/t8z`）、`pane`、`status`（working／idle／done）、`app`（claude-code／codex…）、`sub_agents[]`；space 的 `machine` 為 null＝本機，否則是機器名，與 `hc exec --on <machine>` 用的名稱相同。`hc get <terminal>`（本機與遠端終端都可）回 JSON，取 `cwd`、`title`、`status_ms`；`cwd` 以 terminal id 記在記憶體，新終端才呼叫。指令不存在或失敗 → `herdr: unavailable`，其餘照常。
2. **repo 清單**：本機 Herdr 終端的 `cwd` 所屬 git repo ∪ 狀態不是 done 的工作卡的 `repo`（絕對路徑）∪ 啟動時的目前 repo。以 git common dir 去重。沒有 Herdr 時只剩後兩者，看不到其他 repo 的航班是預期的降級（畫面橫幅寫明）。
3. **塔台**：每個 repo 讀 `<common dir>/tower/flights/*.json`，狀態判定（flying／landed／lost）沿用 `tower.py` 既有函式（同 skill 內 import），不另寫一份。
4. **工作卡**：沿用 `teamlib.py` 的讀取與 `effective_state`（同 plugin 內 import，路徑以 `__file__` 推）。import 失敗或狀態目錄不存在 → 視為沒有卡，import 失敗另寫進 `errors[]`。
5. **遠端**：Herdr 回報的每台遠端 machine：
   - 先用 `hc get` 取該機各終端的 `cwd`（遠端路徑），當成遠端的 repo 清單。
   - 再 `hc exec --on <machine> -- python <home>/.claude/plugins/marketplaces/plugharbor/plugins/agent-ops/skills/tower/scripts/board.py --snapshot --repos <cwd>...`。遠端 `hc exec` 的工作目錄是該機 home，所以路徑用相對 home 的 `.claude/plugins/marketplaces/plugharbor/...`；python 指令用 `python`（已實測兩台 Windows 遠端都有 `python`、且該目錄存在）。
   - `--snapshot` 輸出本機合併結果（航班＋卡＋該機 hc-sessions 對照，不含 Herdr），JSON 帶 `schema: 1`；本機看到版本不符或 `board.py` 不存在（遠端 plugin 還沒更新）→ `errors[]` 寫「<machine> 的 agent-ops 版本不符／未裝」，該機只顯示終端。
   - 每 30 秒取一次、背景執行緒更新，不阻塞 `/api/state`；畫面標該機資料的時間。
   - 遠端資料只與同機的 Herdr 終端合併，整機自成一欄，不與本機路徑比對。

合併規則（同一台機器內）：

- **終端 ↔ 航班**：以 session 對：`<XDG_STATE_HOME>/plugharbor/hc-sessions/<terminal>` 記著該終端的 session id（SessionStart hook 寫的），對航班的 `session` 欄位。對不上時退回 `cwd` 與航班 `worktree` 相同；同 worktree 多個候選時不硬配，各自成列。
- **卡 ↔ 終端**：卡的 `holder.pane` 對終端的 `pane`；對不上就用航班的 `card` 欄位掛到該航班；再不行掛在卡 `repo` 的 repo 卡片底下。
- 對不上的各自獨立成列，不丟。

### 畫面

深色卡片牆，版面參考使用者截圖（不照抄其品牌圖示）。最外層依機器分組（使用者 2026-12-16 看樣稿後選定）：

```
┌ 💻 本機 ─────────── 撞檔 2 ┐ ┌ 🖥 work-pc · 28s 前 ─ 卡住 1 ┐ ┌ 🖥 home-pc · 版本不符 ┐
│ ┌ harbor-api ── 2 跑中 ──┐ │ │ ┌ orchard-data ───────────┐ │ │ ┌ quarry-tools ─────┐ │
│ │ WORKTREE MAIN          │ │ │ │ ● claude ETL 交接 2m    │ │ │ │ ● claude done 1m  │ │
│ │ ● claude 修帳務 40s    │ │ │ │   航班 1300 改 5 檔     │ │ │ └───────────────────┘ │
│ │   航班 0124 · 卡 收件1 │ │ │ │ ○ codex 佇列檢查 10m    │ │ └───────────────────────┘
│ │   └ subagent working   │ │ │ │   卡 卡住：等 DB 權限   │ │
│ │ WORKTREE ../feat ⚠撞2檔│ │ │ └─────────────────────────┘ │
│ │ 沒有終端的航班：lost…  │ │ └─────────────────────────────┘
│ └────────────────────────┘ │
│ ┌ lighthouse-web ─ 閒置 ─┐ │
└────────────────────────────┘
頂部：更新於 3s 前 · Herdr：已連線／未偵測到 · 錯誤列
```

- 機器欄：本機在最左；遠端依 Herdr 回報順序，標資料時間或錯誤。欄內依 repo 分專案卡；同一 repo 在不同機器上各自出現在各機的欄，不跨機合併。
- 只有一台機器（沒有 Herdr 遠端，多數安裝者的情況）：省掉機器那層，專案卡直接多欄排滿整個寬度（同參考截圖），頂部仍標「本機」。偵測到遠端才切成機器分欄。
- 專案卡內依 worktree 分區（對應截圖的 TAB）；每列一個終端或航班，附屬資訊縮排。
- 風格：科技感（格線底、等寬字體標籤、切角面板、狀態色條與發光、運行中掃描條）；淺色／深色／自動三種主題，右上切換、存 localStorage，自動跟隨系統 `prefers-color-scheme`（使用者 2026-12-16）。樣式以 CSS 變數分主題，淺色不發光。
- 頂部總覽（使用者 2026-12-16）：六格大數字——運行、等你、閒置、完成、撞檔、卡住；0 的格子轉灰。
- 角色徽章（使用者 2026-12-16 要求，判定由現有資料推導，不新增記錄）：Herdr 終端 `name` 為空＝主控（使用者開的 session）；有 `name`＝WORKER（派工開的）；`sub_agents`＝SUB；持有工作卡另標「卡主」；沒有終端的航班標「航班」。右下角小圓標 CLI：C＝claude、X＝codex、A＝agy、P＝pi。收件匣有未處理項目時左上角標數字。
- 進度（使用者 2026-12-16 要求；來源 2026-12-16 改定）：讀該 worktree 的 `docs/superpowers/plans/*.md` 中 mtime 最新、且 12 小時內有改動的一份，數 `- [x]`／`- [ ]` 勾選框，顯示「已勾 n／共 m」與第一個未勾步驟的文字；沒有符合的計畫檔就不顯示進度列。進度只掛在有航班的列（使用者 2026-12-17 裁決：同 checkout 多個 session 時，沒航班的列共用同一份計畫會誤顯示）。原訂讀 Claude Code 待辦清單工具，實查本機 session 記錄從未出現該工具，改用計畫檔（使用者裁決）。遠端的進度由 `--snapshot` 一併回傳。
- 「等你」狀態：Herdr 分頁標題含 `[ ! ]`（Action Required）時，該終端狀態顯示「等你回覆」，計入總覽。
- 狀態色：working 藍、idle 灰、done 綠、撞檔／lost／卡住 紅橘。排序（機器欄內）：有問題的專案在前，其次活著的，最後全部閒置。
- 經過時間：終端用 `status_ms`，航班用最後心跳，卡用 `updated`。
- landed 航班淡化顯示；released 不顯示。
- 點一列：複製對應指令（有 Herdr：`hc attach <t>`；否則該 worktree 的路徑）。（我的決定，仍是唯讀）
- 每 3 秒輪詢；連不上 server 時頂部顯示「已中斷」並持續重試。

### 錯誤處理

- 單一來源失敗只影響該區塊，回在 JSON 的 `errors[]`，畫面頂部列出；不讓整頁空白。
- 損毀的航班檔／卡沿用既有讀取函式的略過行為。

## 驗收

- 合併函式的單元測試：fixture 涵蓋「有 Herdr／無 Herdr」「遠端快照成功／失敗」「終端對到航班」「航班沒有終端」「遠端 machine」「同 repo 兩個 worktree」；跑 `node`／pytest 依專案慣例，加進 CI 既有的 plugin 腳本測試。
- 手動：在一台 Windows 遠端跑 `board.py --snapshot` 確認輸出；Mac 看板上該機顯示航班與卡；遠端未裝時顯示錯誤列而非整頁失敗。
- 手動：本機啟動，對照 `herdr-app ls`、`tower.py radar`、`team.py board` 三方輸出一致；把 PATH 拿掉 `herdr-app` 再啟動，確認降級橫幅與航班／卡仍顯示。
- `python3 scripts/ci/validate.py` 通過；agent-ops bump minor（feat），CHANGELOG 寫起因。

## 留給實作者

- port 選擇細節、HTML／CSS 具體樣式、圖示畫法。
- `hc get` 是否有批次取法可省呼叫次數。
- 每輪讀檔量：repo 數量預期在數十個以內，不另設上限；實測慢再加快取。

## 實作者檢查的處理（2026-12-16）

reviewer 以實作者角度提出 7 題，全數以實查回答或由我決定，沒有需要使用者裁決的：Herdr 輸出格式與機器名（實查 `herdr-app ls`、`hc get`）、終端／航班／卡的配對鍵（航班有 `session`、`card`，卡有 `holder.pane`）、遠端可達性與路徑（兩台 Windows 遠端實測 `hc exec` 可執行、python 與 plugin 目錄存在）、遠端 repo 清單來源（遠端終端的 `cwd`）、快照版本號、降級範圍、import 失敗退路。
- 測試框架沿用 tower 既有 `test_tower.py` 的寫法。
