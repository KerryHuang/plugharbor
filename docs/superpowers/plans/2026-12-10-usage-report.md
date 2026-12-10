# usage-report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 agent-ops 新增 `usage-report` skill：解析本機 claude／codex／agy／pi 紀錄，產出 1d／7d／30d 用量 JSON＋HTML 報表，agent 再寫文字解讀。

**Architecture:** 四個來源 parser 把紀錄正規化成同一種 record → aggregate 依區間切窗、分桶、排名、與前期比較 → render 產自足 HTML（內嵌 SVG）→ CLI 串起來並開瀏覽器。純 Node、零依賴。

**Tech Stack:** Node ≥ 22.13（`node:sqlite` 免旗標）、`node:test`、內嵌 SVG。

**Spec:** `docs/superpowers/specs/2026-12-10-usage-report-design.md`

## Global Constraints

- 所有檔案在 `plugins/agent-ops/skills/usage-report/`；腳本放 `scripts/`，測試 `usage-report.test.mjs` 與 `fixtures/` 放 skill 根目錄（照 agent-mesh-check）。
- 零外部依賴；不得發出任何網路請求；不寫進 repo（預設輸出 `os.tmpdir()/usage-report-<YYYY-MM-DD>/`）。
- 區間只接受 `1d`／`7d`／`30d`，預設 `7d`；以本機時區切日。
- 來源缺席 → `status: 'missing'`；解析失敗 → `status: 'error'`＋`reason`；**不得**以 0 代替。四家全非 `ok` 時 exit 1。
- 不同單位（tokens vs steps）不得加總或放進同一張佔比圖。
- fixture 一律假資料，不含真實對話內容、個人路徑（外洩規則）。
- SKILL.md ≤ 300 行；description 與既有 skill 同等長度級距。

## 共用型別（所有 task 依此）

```js
// Record：parser 的輸出單位
{ cli: 'claude'|'codex'|'agy'|'pi', ts: Date, unit: 'tokens'|'steps',
  amount: number,                 // tokens 或 steps
  breakdown?: { input, output, cacheWrite, cacheRead },  // 只有 claude／pi
  model: string,                  // 不明時 'unknown'
  project: string }               // cwd／workspace 的 basename，不明時 'unknown'

// SourceResult：parser 回傳
{ cli, status: 'ok'|'missing'|'error', unit, reason?: string,
  records: Record[], skippedLines: number }
```

## Review Focus

1. 執行中 session 的 JSONL 最後一行寫到一半 → 跳過該行、`skippedLines` 加一，整家仍 `ok`。（Task 1、2）
2. 區間內完全沒有紀錄 → 該家 `ok` 但量為 0，報表顯示「本期無使用」，不出現 `NaN`。（Task 4、5）
3. 前期為 0 → 增減顯示 `null`（HTML 顯示「—」），不出現 `Infinity`。（Task 4）
4. 本機時區日界：當地 23:59 與次日 00:01 的紀錄落在不同天。（Task 4）
5. 專案名含 `<script>` 等字元 → HTML 必須跳脫。（Task 5）

另：舊檔效能——mtime 早於前期起點的檔案不開啟（Task 1、2）。

---

### Task 1: claude 與 pi parser

**Files:**
- Create: `plugins/agent-ops/skills/usage-report/scripts/sources.mjs`
- Create: `plugins/agent-ops/skills/usage-report/fixtures/claude/proj-a/s1.jsonl`、`fixtures/pi/sess-a/s1.jsonl`
- Test: `plugins/agent-ops/skills/usage-report/usage-report.test.mjs`

**Interfaces:**
- Produces: `parseClaude(root: string, since: Date): SourceResult`、`parsePi(root: string, since: Date): SourceResult`、`readJsonl(file): {rows: object[], skipped: number}`、`walk(root, ext, since): string[]`（遞迴列檔，略過 mtime < since）

欄位對應（2026-12-10 實查）：
- claude：每行 `type==='assistant'` 取 `message.usage`；`input_tokens`／`output_tokens`／`cache_creation_input_tokens`／`cache_read_input_tokens`；`message.model`；`cwd`；`timestamp`。**以 `message.id` 去重，同 id 保留最後一行**。遞迴含 `subagents/`。`amount` = 四項總和。
- pi：每行 `message.usage`（`input`／`output`／`cacheWrite`／`cacheRead`／`totalTokens`）、`message.model`、行的 `timestamp`；`cwd` 取檔案首行 `type==='session'` 的 `cwd`。`amount` = `totalTokens`。

- [ ] **Step 1: 寫 fixture 與失敗測試**

fixture claude：同一 `message.id` 出現兩行（usage 相同）、另一 id 一行、最後一行是截斷的 JSON。

```js
test('parseClaude 去重、加總、跳過壞行', () => {
  const r = parseClaude(FX('claude'), new Date(0))
  assert.equal(r.status, 'ok'); assert.equal(r.unit, 'tokens')
  assert.equal(r.records.length, 2)
  assert.equal(r.skippedLines, 1)
  assert.equal(r.records[0].project, 'proj-a')   // cwd basename
  assert.equal(r.records[0].amount, 10 + 20 + 30 + 40)
})
test('parseClaude 目錄不存在回 missing', () =>
  assert.equal(parseClaude('/nonexistent', new Date(0)).status, 'missing'))
test('walk 略過 mtime 早於 since 的檔', () => { /* utimesSync 設舊時間後 assert 不在清單 */ })
test('parsePi 取 totalTokens 與 session cwd', () => { /* amount===totalTokens、project 來自首行 cwd */ })
```

- [ ] **Step 2: `node --test plugins/agent-ops/skills/usage-report/` → FAIL（模組不存在）**
- [ ] **Step 3: 實作上述四個函式**
- [ ] **Step 4: 測試 PASS**
- [ ] **Step 5: Commit** `feat(agent-ops): usage-report 解析 claude 與 pi 紀錄`

### Task 2: codex parser

**Files:** Modify `scripts/sources.mjs`；Create `fixtures/codex/2026/12/01/rollout-x.jsonl`；Test 同上

**Interfaces:**
- Consumes: `readJsonl`、`walk`
- Produces: `parseCodex(root: string, since: Date): SourceResult`

規則：`type==='event_msg' && payload.type==='token_count'` 的 `payload.info.total_token_usage.total_tokens` 是 session **累計值** → 每筆 record 的 `amount` = 本筆 − 同檔前一筆（首筆即本身），`ts` = 該行 `timestamp`；`info` 為 null 的略過。如此跨區間邊界自然只算區間內增量。`model`：檔內第一個 `provenance.model`（任意深度的 `"provenance":{"type":"model","model":X}`），無則 `'unknown'`。`project`：`session_meta.payload.cwd` 的 basename。

- [ ] **Step 1: 失敗測試**

```js
test('parseCodex 以累計差值產生增量', () => {
  const r = parseCodex(FX('codex'), new Date(0))   // fixture 累計值 100, 250, 250(info:null 另一行)
  assert.deepEqual(r.records.map(x => x.amount), [100, 150])
  assert.equal(r.records[0].model, 'gpt-test')
})
```

- [ ] **Step 2: FAIL → Step 3: 實作 → Step 4: PASS**
- [ ] **Step 5: Commit** `feat(agent-ops): usage-report 解析 codex 紀錄`

### Task 3: agy parser（含限時 token 解碼 spike）

**Files:** Modify `scripts/sources.mjs`；Test 同上（fixture 由測試在 tmpdir 以 `node:sqlite` 建）

**Interfaces:**
- Produces: `parseAgy(root: string, since: Date): SourceResult`

規則：讀 `<root>/conversation_summaries.db` 的 `conversation_summaries`：每列一筆 record，`unit:'steps'`、`amount=step_count`、`ts=last_modified_time`、`project`=`workspace_uris` JSON 陣列首項去掉 `file://` 後的 basename、`model:'unknown'`。以唯讀開啟（`new DatabaseSync(path, { readOnly: true })`）。`node:sqlite` 動態 import 失敗 → `status:'error'`、`reason` 寫 Node 版本需求。

- [ ] **Step 1: 失敗測試**：tmpdir 建 db 兩列（一列 workspace 空陣列）→ 斷言 `amount`、`project`（空陣列為 `'unknown'`）；無 db 檔 → `missing`。
- [ ] **Step 2: FAIL → Step 3: 實作 → Step 4: PASS**
- [ ] **Step 5: Spike（限時 30 分鐘，不寫產品碼）**：用本機真實 `~/.gemini/antigravity-cli/conversations/<id>.db` 的 `gen_metadata.data` 嘗試 protobuf wire-format 手動解碼，找 token 數欄位。成功 → 在本計畫後追加 Task 3b（把 agy 改為 tokens 並加測試）並回報主控；失敗 → 在 `references/sources.md`（Task 7 建）記下「agy 無 token：已試 X」。結果都寫進 commit 訊息或回報。
- [ ] **Step 6: Commit** `feat(agent-ops): usage-report 解析 agy 對話摘要`

### Task 4: aggregate

**Files:** Create `scripts/aggregate.mjs`；Test 同上

**Interfaces:**
- Consumes: `SourceResult[]`
- Produces: `rangeWindow(range: '1d'|'7d'|'30d', now: Date): {start, end, prevStart, prevEnd, bucket: 'hour'|'day'}`（`end=now`、長度 N、前期緊鄰其前）；`aggregate(results: SourceResult[], range, now): Summary`

```js
// Summary
{ range, generatedAt, window: {start,end,prevStart,prevEnd},
  clis: [{ cli, status, reason?, unit, total, prevTotal, changePct /* null 當 prevTotal===0 */,
           breakdown?, skippedLines,
           series: [{ key /* 'YYYY-MM-DD' 或 'YYYY-MM-DD HH' 本機時間 */, amount }],  // 涵蓋整個區間，空桶補 0
           topProjects: [{ name, amount }], topModels: [{ name, amount }] }],   // 各前 5
  tokenShare: [{ cli, pct }] }   // 只含 status==='ok' 且 unit==='tokens' 且 total>0 的家
```

- [ ] **Step 1: 失敗測試**

```js
test('rangeWindow 7d 與前期相鄰', ...)          // end-start === 7*864e5 && prevEnd === start
test('本機日界分桶', ...)                         // 以 process.env.TZ='Asia/Taipei' 建兩筆 23:59/00:01 → 兩個 key
test('series 空桶補 0、長度=7', ...)
test('前期為 0 → changePct 為 null', ...)
test('非 ok 的家保留 status 不計入 tokenShare', ...)
test('tokenShare 只算 tokens 單位且加總 100', ...)
```

（TZ 測試：在測試檔頂端設 `process.env.TZ` 前不得先建立 Date；或以子行程跑。）

- [ ] **Step 2: FAIL → Step 3: 實作 → Step 4: PASS**
- [ ] **Step 5: Commit** `feat(agent-ops): usage-report 彙總區間與前期比較`

### Task 5: HTML render

**Files:** Create `scripts/render.mjs`；Test 同上

**Interfaces:**
- Consumes: `Summary`
- Produces: `renderHtml(summary: Summary): string`（完整 `<!DOCTYPE html>` 文件，無外部資源）

內容依 spec「報表內容」五區：總覽卡（量＋增減，null 顯示「—」）、token 佔比橫條（只 tokenShare）、每日／每小時趨勢折線（每家一條，steps 單位的家用獨立小圖）、前 5 專案／模型表、資料說明（每家單位、限制、`missing`／`error` 原因、skippedLines）。配色與可及性照 dataviz skill（實作者動手前先讀）。所有字串經 `escapeHtml`。

- [ ] **Step 1: 失敗測試**

```js
test('renderHtml 跳脫專案名', () => assert.ok(!renderHtml(sumWithProject('<script>x')).includes('<script>x')))
test('無外部資源', () => assert.doesNotMatch(html, /(src|href)="https?:/))
test('missing 的家在資料說明列出原因', ...)
test('changePct null 顯示 —、無 NaN／Infinity', () => assert.doesNotMatch(html, /NaN|Infinity/))
```

- [ ] **Step 2: FAIL → Step 3: 實作 → Step 4: PASS**
- [ ] **Step 5: Commit** `feat(agent-ops): usage-report 產生 HTML 報表`

### Task 6: CLI 入口

**Files:** Create `scripts/usage.mjs`；Test 同上（以子行程跑，`HOME` 指向 fixture 組成的假家目錄）

**Interfaces:**
- Consumes: 全部 parser、`aggregate`、`renderHtml`
- Produces: `node scripts/usage.mjs [--range 1d|7d|30d] [--out <dir>] [--json] [--no-open]`

行為：依 `os.homedir()` 組四家根目錄（claude `~/.claude/projects`、codex `~/.codex/sessions`、pi `~/.pi/agent/sessions`、agy `~/.gemini/antigravity-cli`）；parser 的 `since` = `prevStart`。寫 `usage.json`、`report.html` 到輸出目錄；stdout 第一行 `報表：<report.html 絕對路徑>`，之後每家一行摘要；`--json` 改印 Summary JSON。未帶 `--no-open` 時用 `open`（darwin）／`cmd /c start ""`（win32）／`xdg-open` 開 HTML，開啟失敗只警告。非法 `--range` → exit 2；四家全非 ok → exit 1。

- [ ] **Step 1: 失敗測試**：假 HOME 只放 claude fixture → exit 0、輸出兩檔、`usage.json` 中 codex 為 `missing`；`--range 2d` → exit 2；空 HOME → exit 1。皆帶 `--no-open`。
- [ ] **Step 2: FAIL → Step 3: 實作 → Step 4: PASS**
- [ ] **Step 5: Commit** `feat(agent-ops): usage-report CLI 入口`

### Task 7: SKILL.md、文件、版號、實測

**Files:**
- Create: `plugins/agent-ops/skills/usage-report/SKILL.md`、`references/sources.md`
- Modify: `plugins/agent-ops/README.md`（skill 數與清單、新段落、測試指令）、根 `README.md:89` 表格、`plugins/agent-ops/CHANGELOG.md`、`plugin.json`、`.claude-plugin/marketplace.json`（用 `release-plugin` skill，minor bump）

SKILL.md 要點：
- frontmatter `name: usage-report`；description 一句：「統計本機 agent CLI（claude、codex、agy、pi）用量：1d／7d／30d 的 HTML 圖表報表＋文字解讀，看訂閱額度花在哪。Use when「用量統計」「額度花在哪」「這週用了多少 token」，或輸入 /usage-report。」；`argument-hint: "[1d|7d|30d]"`。
- 流程：跑 `node "${CLAUDE_SKILL_DIR}/scripts/usage.mjs" --range <區間> --json` 讀 Summary（另一次不帶 `--json` 產檔並開啟，或同一次執行同時輸出——實作者擇一，SKILL.md 只寫一條指令）→ 在對話寫 3–5 點：最大宗、異常日、與前期比較、對派工的意涵；`missing`／`error` 的家要明說；不同單位不比大小。
- `references/sources.md`：四家路徑、欄位對應、限制（含 Task 3 spike 結果）。CHANGELOG 起因：使用者要求看訂閱額度分佈（2026-12-10）。

- [ ] **Step 1: 寫 SKILL.md、references、README、CHANGELOG；release-plugin bump minor**
- [ ] **Step 2: `python3 scripts/ci/validate.py` → exit 0**
- [ ] **Step 3: `node --test plugins/agent-ops/skills/usage-report/` → 全 PASS**
- [ ] **Step 4: 真資料實測** `node plugins/agent-ops/skills/usage-report/scripts/usage.mjs --range 7d`：HTML 開得起來、四家都有列；手算抽查一個 claude session 的 token（以 message.id 去重後加總）與報表該 session 所屬專案的貢獻一致。
- [ ] **Step 5: `claude -p --plugin-dir plugins/agent-ops "/usage-report 1d"` 觸發一次**，確認 agent 跑了腳本並寫出解讀。
- [ ] **Step 6: Commit** `feat(agent-ops): 新增 usage-report skill`（push 由主控依 trial-before-push 決定）
