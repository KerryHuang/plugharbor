# 各家紀錄來源

2026-12-10 在 macOS 實查。CLI 升級可能改格式；解析失敗時該家會標 `error`，不會回 0。

## claude（單位：tokens）

- 路徑：`~/.claude/projects/**/*.jsonl`（含 `subagents/`）。
- 取 `type` 為 `assistant` 的行的 `message.usage`；量 = `input_tokens`＋`output_tokens`＋`cache_creation_input_tokens`；`cache_read_input_tokens`（cache 讀取）另列、不計入主要量（使用者 2026-12-10 裁決：實測 claude 九成七以上是 cache 讀取，計入會讓佔比失真）。
- 串流時同一則訊息會寫多行，以 `message.id` 去重。
- 模型：`message.model`；專案：`cwd` 的最後一層。
- Claude Code 預設只保留 30 天紀錄（`cleanupPeriodDays`），30d 的前期通常不完整，報表會標「前期資料不完整」、不給增減。
- 設了 `CLAUDE_CONFIG_DIR` 時紀錄不在 `~/.claude`，會顯示無資料。

## pi（單位：tokens）

- 路徑：`~/.pi/agent/sessions/*/*.jsonl`。
- 取 `message.usage`；量 = `input`＋`output`＋`cacheWrite`，`cacheRead` 另列。
- 模型：`message.model`；專案：檔案首行 `type: session` 的 `cwd`。
- pi 透過 claude-bridge 跑 Claude 模型時，這些 token 實際上算在 Claude 訂閱額度裡。

## codex（單位：tokens）

- 路徑：`~/.codex/sessions/YYYY/MM/DD/*.jsonl`。
- `event_msg` 中 `payload.type` 為 `token_count` 的 `info.total_token_usage.total_tokens` 是該 session 的累計值；每筆取與前一筆的差，所以跨區間的 session 只算區間內的增量。
- input／output 拆分實測都是 0，報表只有總量（含 cache，無法扣除 cache 讀取，和 claude／pi 的口徑不完全相同）。
- 模型：檔內第一個 `provenance.model`（session 中途換模型時整檔算給第一個）；專案：`session_meta.payload.cwd`。
- 不讀 `~/.codex/archived_sessions/` 與 `CODEX_HOME`。

## agy（單位：steps）

- 路徑：`~/.gemini/antigravity-cli/conversation_summaries.db`（SQLite，用唯讀模式開）。
- 每段對話一筆：量 = `step_count`，時間 = `last_modified_time`，專案 = `workspace_uris` 第一項。
- 整段對話的 step 都算在最後修改的那一天，長對話跨日時會集中在一天。
- 沒有 token 數：2026-12-10 試解各對話 `conversations/<id>.db` 的 `gen_metadata`（protobuf），內容是生成設定（模型名、功能旗標，`enable-cost-accumulator` 為關），沒有用量欄位。模型名在其頂層欄位 3 的子欄位 28，目前未取用。
- 需要 Node 22.13 以上（`node:sqlite`）；版本太舊時 agy 標 `error`。
