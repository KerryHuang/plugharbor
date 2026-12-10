# usage-report：各 agent CLI 用量統計報表

日期：2026-12-10　狀態：已核准、已實作（agent-ops 0.55.0）

## 意圖

使用者同時用 claude、codex、agy、pi 四個 CLI（訂閱制為主）。想知道**訂閱額度花在哪**：哪一家用得兇、哪個專案／模型吃最多、趨勢是升是降，據此決定派工往哪家偏（agent-dispatch 的路由）。
隨時可查，區間：一天、七天、一個月。圖表＋文字說明。

## 目標／非目標／反目標

- 目標：一次指令產出四家合併報表；區間 `1d`／`7d`／`30d`（預設 7d）；圖表＋agent 寫的文字解讀（佔比、最大宗、異常日、與前一區間比較）。
- 非目標：換算美元金額；預測額度何時用完；排程自動產生；跨機器合併（只看本機）。
- 反目標：
  - 把不同單位硬加總（codex 只有總 token、agy 可能只有 step 數）而不標註——讀者會誤判哪家用得多。
  - 資料離開本機（不上傳 artifact、不呼叫外部服務）。
  - 某家紀錄目錄不存在或格式變了卻靜默顯示 0——要明示「無資料／解析失敗」。

## 資料來源（2026-12-10 本機實查）

| CLI | 路徑 | 可取得 | 時間戳 |
|---|---|---|---|
| claude | `~/.claude/projects/**/*.jsonl` | 每則 assistant 訊息 `message.usage`（input／output／cache_creation／cache_read；主要量不含 cache_read）、`message.model`、cwd→專案 | 每行 `timestamp` |
| pi | `~/.pi/agent/sessions/*/*.jsonl` | 每則回應 `usage`（input／output／cacheRead／cacheWrite／totalTokens）、模型 | 每行 |
| codex | `~/.codex/sessions/YYYY/MM/DD/*.jsonl` | `event_msg` 型 `token_count` 的 `total_token_usage.total_tokens`（累計值，取 session 內最後一筆；input/output 拆分實測皆 0）、`model` | 每行 `timestamp` |
| agy | `~/.gemini/antigravity-cli/conversation_summaries.db`（SQLite） | 對話數、`step_count`、`last_user_input_time`、`workspace_uris`→專案；token 數：實作時試解各對話 `gen_metadata`，是生成設定、無用量欄位，確定沒有 | `last_modified_time` 等 |

注意：
- **主要量不含 cache 讀取**（使用者 2026-12-10 裁決）：實測 claude 近 7 天 97.6% 是 cache 讀取，計入會讓佔比與趨勢失真；claude／pi 的 cache 讀取另列在卡片上，codex 無法拆分、照總數並標「含 cache」。
- claude 同一則訊息可能因串流寫多行，需以 message id 去重（實作時驗證）。
- codex 的 `total_tokens` 是 session 累計；跨區間邊界的 session 以「最後一筆落在區間內的增量」計（實作者裁決，記在程式註解）。
- agy 的 token 解碼已試做，無資料：只報對話數與 step 數，報表上標「agy 無 token 資料」。
- **前期資料不完整**：前期有量、但讀到的最舊紀錄晚於前期起點超過 max(1 天, 區間 10%) 時，`prevIncomplete` 為 true、不給增減（起因：Claude Code 預設只保留 30 天，30d 實測會報出 +3153%）。

## 做法比較（已選 1）

1. **本機 HTML 報表（選定）**：腳本解析→JSON（給 agent 寫解讀）＋自足 HTML（內嵌 SVG），用瀏覽器開。資料不出本機、跨平台。代價：自寫解析與圖表約 300–400 行。
2. 只在終端機輸出：最輕，但趨勢圖陽春，月報難讀。
3. 借 ccusage＋claude.ai artifact：圖表漂亮，但 ccusage 不涵蓋 agy／pi、依賴外部套件、資料上雲。

## 已定的做法

- **落點**：`plugins/agent-ops/skills/usage-report/`（agent-ops 已管多 CLI；之後可接 agent-dispatch 的額度封鎖紀錄）。
- **語言**：Node `.mjs`，零外部依賴（agy 用內建 `node:sqlite`），測試 `node --test`——照 agent-ops 既有慣例（agent-mesh-check）。
- **介面**：`node scripts/usage.mjs --range 1d|7d|30d [--out <dir>] [--json]`
  - 輸出 `usage.json`（彙總）與 `report.html`；stdout 印路徑與一段精簡摘要。
  - 某家來源缺席／解析失敗：該家狀態標 `missing`／`error`＋原因，不回 0；全部失敗時 exit 非 0。
- **報表內容**：
  1. 總覽卡：各家本區間主要量（token 或 step）＋與前一個同長區間的增減 %。
  2. 各家佔比：只在同單位（token）的家之間比；非 token 家另列。
  3. 每日趨勢：每家一條線（1d 區間改為每小時）。
  4. 依專案、依模型的前 N 名。
  5. 資料說明：每家單位與限制（例：codex 無 input/output 拆分）。
- **skill 流程**：跑腳本→讀 JSON→在對話寫 3–5 點解讀（最大宗、異常日、與前期比較、對派工的意涵）→開啟 HTML（macOS `open`、Windows `start`、Linux `xdg-open`）。
- **輸出位置**：預設系統暫存目錄下的 `usage-report-<日期>/`，可用 `--out` 指定；不寫進 repo。
- **時區**：以本機時區切日。

## 留給實作者

- 圖表樣式（遵循 dataviz skill 的配色與可及性原則）、HTML 版面細節。
- claude 去重鍵、codex 跨邊界增量算法的具體實作。
- agy protobuf 解碼方式（spike 限時，失敗即降級）。
- 測試用最小 fixture（四家各一份假紀錄，不含真實內容）。
- （設計者裁決）`node:sqlite` 不可用的舊版 Node：agy 標 `error` 附原因，其餘三家照常產報表。

## 驗收

- `node --test` 通過：四家 fixture 解析正確、來源缺席時標 `missing` 不報 0、區間切分正確。
- 本機對真實資料跑 `--range 7d`：HTML 能開、四家都有列（agy 至少有對話數）、claude token 總數與抽查一個 session 手算相符。
- `python3 scripts/ci/validate.py` 通過；版號、CHANGELOG、README 表格同步。
- 用 `claude --plugin-dir plugins/agent-ops` 實際觸發一次 skill。
