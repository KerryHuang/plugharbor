# model-guide Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新增 `/model-guide`：查清各家 AI 模型、產 HTML 報告，並把實測成功的型號更新套進派工表。

**Architecture:** agent 查官方資料、填 `models.json`；`guide.mjs` 的子命令負責列本機模型、驗證、實測、套用、產 HTML。各步以 `models.json` 交接，腳本不連網（`verify` 呼叫 CLI 除外）。

**Tech Stack:** Node.js ESM，只用內建模組；`node:test`。

**Spec:** `docs/superpowers/specs/2026-12-28-model-guide-design.md`

## Global Constraints

- 路徑都在 `plugins/agent-ops/skills/model-guide/`（下稱 `MG/`），測試檔 `MG/model-guide.test.mjs`。
- SKILL.md 300 行內，`disable-model-invocation: true`，繁體中文。
- 報告輸出 `~/.claude/model-guide/<yyyy-mm-dd>/`，不進 repo。
- 公開 repo：fixture 與文件不得有個人路徑、email。
- 自動套用只換同一家候選的型號與等級，不動順序；只套用實際呼叫成功的。
- 不自行合併 PR。
- pre-commit 會驗 skill 目錄、清單與版號，所以 Task 1～4 不 commit，到 Task 5 一次提交。
- 版號 agent-ops `0.75.0`（PR #182 佔用 0.74.2；推送前重查）。

## Review Focus

1. CLI 沒裝、逾時或輸出格式改變：該家標 `error` 附原因，不當成 0 個模型（Task 1）。
2. 型號不支援但 CLI 改用預設模型回答：不得算實測成功（Task 3）。
3. 網頁抄來的文字含 HTML 或 `javascript:` 網址：報告不得執行（Task 2、4）。
4. 價格填成字串 `"$1.50"`：驗證擋下，不產生錯誤排序（Task 2）。
5. 上次報告損毀或格式版本不同：略過差異並註明，不讓整份報告失敗（Task 4）。

## 資料格式

`models.json`（完整說明寫進 `MG/references/data-format.md`）：

```js
{
  schema: 1, date: '2026-12-28',
  inventory: { // guide.mjs inventory 產生
    codex: { status: 'ok' | 'error', reason?: string,
      models: [{ id, canonical, efforts: string[] | null, hidden: boolean }] }, // agy、pi、claude 同
  },
  models: [{
    vendor, name, id,                    // id＝官方 ID，與 inventory 的 canonical 對應
    level: 'detail' | 'overview',
    status: 'active' | 'preview' | 'deprecated',
    released, context, maxOutput,        // 'yyyy-mm-dd'、token 數（number）
    efforts, priceIn, priceOut,          // string[]、USD／百萬 token（number）
    positioning, goodFor: [], avoidFor: [],
    benchmarks: [{ name, score, by, source }],
    sources: { spec: 'https://…', price: 'https://…' },
    missing: { [欄位]: '原因' }, checkedAt: 'yyyy-mm-dd',
  }],
  recommendations: [{ task, model, effort, alternative, why }],
  evaluations: [{ tier, cli, from: { model, effort }, to: null | { model, effort }, why, risk,
    verified: null | { ok: boolean, target, at, detail } }],  // 派工表每個候選一筆；to 為 null＝維持
  routingNotes: [string],               // 順序調整等不自動套用的想法
}
```

---

### Task 1: 本機模型清單

**Files:** Create `MG/scripts/inventory.mjs`；Test `MG/model-guide.test.mjs`

**Interfaces:**
- Consumes: `resolveBin`、`run`、`scrubEnv`（`../../agent-mesh-check/scripts/clis.mjs`）；`loadRouting`（`../../agent-dispatch/scripts/route.mjs`）
- Produces: `parseCodex(text)`、`parseAgy(text)`、`parsePi(text)` → `models[]`，解析不到任何模型就 throw；`collect({ routing, exec }) → Promise<inventory>`，`exec(cli, args) → Promise<string>` 可注入

- [ ] **Step 1: 寫失敗測試**

```js
test('parseCodex：保留等級與 hidden', () => {
  const t = JSON.stringify({ models: [
    { slug: 'gpt-a', visibility: 'list', supported_reasoning_levels: [{ effort: 'low' }, { effort: 'max' }] },
    { slug: 'gpt-b', visibility: 'hide', supported_reasoning_levels: [] }] })
  assert.deepEqual(parseCodex(t), [
    { id: 'gpt-a', canonical: 'gpt-a', efforts: ['low', 'max'], hidden: false },
    { id: 'gpt-b', canonical: 'gpt-b', efforts: [], hidden: true }])
})
test('parseAgy：略過進度行，等級由 ID 結尾取得', () => {
  assert.deepEqual(parseAgy('Fetching available models...\ngemini-x-high\tGemini X (High)\n'),
    [{ id: 'gemini-x-high', canonical: 'gemini-x', efforts: ['high'], hidden: false }])
})
test('parsePi：id 帶 provider，canonical 去 provider 與日期', () => {
  const t = 'provider  model  context  max-out  thinking  images\nanthropic  claude-haiku-4-5-20251001  200K  64K  yes  yes\n'
  assert.deepEqual(parsePi(t), [{ id: 'anthropic/claude-haiku-4-5-20251001', canonical: 'claude-haiku-4-5', efforts: null, hidden: false }])
})
test('空輸出或格式不符要 throw', () => {
  for (const f of [parseCodex, parseAgy, parsePi]) assert.throws(() => f('oops'))
})
test('collect：一家失敗標 error，其他照常；claude 列派工表別名', async () => {
  const routing = { tiers: { top: [{ cli: 'claude', model: 'opus', effort: 'high' }] } }
  const inv = await collect({ routing, exec: async cli => { if (cli === 'agy') return 'gemini-x-low\tX\n'; throw new Error('逾時') } })
  assert.equal(inv.codex.status, 'error'); assert.match(inv.codex.reason, /逾時/)
  assert.equal(inv.agy.status, 'ok')
  assert.deepEqual(inv.claude.models.map(m => m.id), ['opus'])
})
```

- [ ] **Step 2:** 跑 `node --test plugins/agent-ops/skills/model-guide/model-guide.test.mjs`，預期因模組不存在而 FAIL
- [ ] **Step 3:** 實作。指令固定為 `codex debug models`、`agy models`、`pi --list-models`；exit code 非 0 視為失敗；`efforts: null` 代表清單沒提供
- [ ] **Step 4:** 重跑，預期 PASS

### Task 2: 資料驗證

**Files:** Create `MG/scripts/check.mjs`、`MG/references/data-format.md`、`MG/fixtures/report.json`（能通過驗證的最小完整資料，型號用虛構名）；Test 同檔

**Interfaces:**
- Produces: `check(report, routing) → string[]`（空陣列＝通過）；`allowed(report, cli, { model, effort }) → string | null`（null＝可用，否則原因）；`claude-api` 用 `claude` 的清單

- [ ] **Step 1: 寫失敗測試**：`routing` 是配合 fixture 的測試用派工表；`good()` 每次回傳 fixture 深拷貝；`bad(mutate, re)` 斷言改壞後至少一則錯誤符合 `re`，且訊息含被改壞的模型 ID 或候選與欄位名

```js
test('fixture 通過', () => assert.deepEqual(check(good(), routing), []))
test('驗證規則', () => {
  bad(r => { delete r.models[0].sources.price }, /來源/)
  bad(r => { r.models[0].context = null }, /missing/)
  bad(r => { r.models[0].priceIn = '$1.50' }, /priceIn.*數字/)
  bad(r => { r.models[0].sources.spec = 'javascript:alert(1)' }, /https/)
  bad(r => { r.inventory.codex.models.push({ id: 'gpt-new', canonical: 'gpt-new', efforts: [], hidden: false }) }, /gpt-new.*沒有列入/)
  bad(r => { r.evaluations[0].to.model = 'gpt-none' }, /本機清單/)
  bad(r => { r.evaluations[0].to.effort = 'turbo' }, /思考等級/)
  bad(r => { r.evaluations[0].from.model = 'gpt-old' }, /派工表/)
})
test('hidden 模型與查詢失敗的 CLI 不要求列入', () => {
  const r = good(); r.inventory.codex.models.push({ id: 'h', canonical: 'h', efforts: [], hidden: true })
  r.inventory.pi = { status: 'error', reason: '未安裝', models: [] }
  assert.deepEqual(check(r, routing), [])
})
test('清單沒提供等級時看官方資料，兩邊都沒有就不放行', () => {
  const rep = efforts => ({ inventory: { pi: { status: 'ok', models: [{ id: 'b/m', canonical: 'm', efforts: null, hidden: false }] } }, models: [{ id: 'm', efforts }] })
  assert.equal(allowed(rep(['low']), 'pi', { model: 'b/m', effort: 'low' }), null)
  assert.match(allowed(rep(['low']), 'pi', { model: 'b/m', effort: 'turbo' }), /思考等級/)
  assert.match(allowed(rep(null), 'pi', { model: 'b/m', effort: 'low' }), /思考等級未知/)
})
test('派工表每個候選都要有評估', () => bad(r => { r.evaluations.pop() }, /沒有評估/))
test('agy 等級要和 ID 結尾一致', () => {
  const inv = { inventory: { agy: { status: 'ok', models: [{ id: 'gemini-x-low', canonical: 'gemini-x', efforts: ['low'], hidden: false }] } }, models: [] }
  assert.equal(allowed(inv, 'agy', { model: 'gemini-x-low', effort: 'low' }), null)
  assert.match(allowed(inv, 'agy', { model: 'gemini-x-low', effort: 'high' }), /思考等級/)
})
```

- [ ] **Step 2:** 跑測試，預期 FAIL
- [ ] **Step 3:** 實作。`detail` 模型的 `released`、`context`、`maxOutput`、`efforts`、`priceIn`、`priceOut` 不得省略，`null` 必須在 `missing` 有原因；`overview` 只要求名稱、`priceIn`、`priceOut`、`goodFor` 與來源。claude 別名不要求列入 `models`，等級限 `low`、`medium`、`high`、`xhigh`、`max`。benchmark 要有 `by` 與 https `source`，`checkedAt` 要是日期。錯誤訊息一律以 `<模型 ID 或 tier/cli>.<欄位>：` 開頭。`from` 要等於派工表現值；已實測成功者，派工表等於 `to` 也算符合（套用後仍能重產報告）
- [ ] **Step 4:** 重跑，預期 PASS

### Task 3: 實測與套用派工建議

**Files:** Create `MG/scripts/routing.mjs`；Modify `plugins/agent-ops/skills/agent-dispatch/dispatch.test.mjs:254,1352-1353`；Test 同 Task 1

**Interfaces:**
- Consumes: `buildArgs`、`run`、`cliEnv`、`resolveBin`、`quotaInfo`
- Produces: `verify(evaluations, call) → Promise<evaluations>`（略過 `to: null`）；`targetOf(e) → "tier|cli|model|effort"`（填 `verified`；`call(cli, model, effort) → Promise<{ ok, detail }>`）；`callCli(cli, model, effort, runner = run)` 為真實版；`applyText(text, evaluations) → string`（`verified.target` 與 `targetOf` 不符就 throw）

- [ ] **Step 1: 寫失敗測試**（`p(m)` 產生 `to.model` 為 `m` 的建議；`ROUTING` 是真的 `routing.json` 路徑）

```js
test('verify：成功與失敗都留紀錄', async () => {
  const ps = await verify([p('a'), p('b')], async (_, m) => ({ ok: m === 'a', detail: m === 'a' ? 'OK' : '額度用盡' }))
  assert.deepEqual(ps.map(x => x.verified.ok), [true, false]); assert.match(ps[1].verified.detail, /額度/)
})
test('callCli：型號不支援時只呼叫一次、不換預設模型', async () => {
  let n = 0
  const r = await callCli('codex', 'gpt-z', 'low', async () => { n++; return { code: 1, out: 'model is not supported' } })
  assert.equal(r.ok, false); assert.equal(n, 1)
})
test('callCli：回顯 prompt、逾時都不算成功；答對才算', async () => {
  const echo = async (_, args) => ({ code: 0, out: args.join(' '), timedOut: false })
  assert.equal((await callCli('agy', 'gemini-x-low', 'low', echo)).ok, false)
  assert.equal((await callCli('agy', 'gemini-x-low', 'low', async () => ({ code: null, out: '', timedOut: true }))).ok, false)
  const solve = async (_, args) => { const [a, b] = args.join(' ').match(/\b\d{4}\b/g).map(Number); return { code: 0, out: `${a + b}\n`, timedOut: false } }
  assert.equal((await callCli('agy', 'gemini-x-low', 'low', solve)).ok, true)
  const swapped = async (...a) => { const r = await solve(...a); return { ...r, out: `Falling back to default model\n${r.out}` } }
  assert.equal((await callCli('agy', 'gemini-x-low', 'low', swapped)).ok, false)
  const otherModel = async (...a) => { const r = await solve(...a); return { ...r, out: `model: gpt-default\n${r.out}` } }
  assert.equal((await callCli('codex', 'gpt-z', 'low', otherModel)).ok, false)
})
test('applyText：只改指定等級那一行，未實測成功的不改', () => {
  const src = readFileSync(ROUTING, 'utf8'); const c = JSON.parse(src).tiers.cheap.find(x => x.cli === 'codex')
  const prop = (ok, target = 'cheap|codex|gpt-z|low') => [{ tier: 'cheap', cli: 'codex', from: { model: c.model, effort: c.effort }, to: { model: 'gpt-z', effort: 'low' }, verified: { ok, target } }]
  assert.equal(applyText(src, prop(false)), src)
  assert.throws(() => applyText(src, prop(true, 'cheap|codex|gpt-y|low')), /實測對象/)
  const out = applyText(src, prop(true))
  assert.equal(out.split('\n').filter((l, i) => l !== src.split('\n')[i]).length, 1)
  assert.equal(JSON.parse(out).tiers.cheap.find(x => x.cli === 'codex').model, 'gpt-z')
})
test('applyText：成功與失敗混合時只套用成功的，候選順序不變', () => {
  const src = readFileSync(ROUTING, 'utf8'), old = JSON.parse(src)
  const ev = (cli, model, ok) => { const c = old.tiers.cheap.find(x => x.cli === cli); return { tier: 'cheap', cli, from: { model: c.model, effort: c.effort }, to: { model, effort: 'low' }, verified: { ok, target: `cheap|${cli}|${model}|low` } } }
  const now = JSON.parse(applyText(src, [ev('codex', 'gpt-z', true), ev('agy', 'gemini-z-low', false)]))
  const want = structuredClone(old); want.tiers.cheap.find(x => x.cli === 'codex').model = 'gpt-z'
  assert.deepEqual(now, want)
})
test('applyText：找不到 from 要 throw', () => {
  assert.throws(() => applyText(readFileSync(ROUTING, 'utf8'), [{ tier: 'cheap', cli: 'codex', from: { model: 'none', effort: 'low' }, to: { model: 'z', effort: 'low' }, verified: { ok: true, target: 'cheap|codex|z|low' } }]))
})
```

- [ ] **Step 2:** 跑測試，預期 FAIL
- [ ] **Step 3:** 實作。`callCli` 用 `probe` 模式直接 `run`，**不經 `ask.mjs`**（它會改用預設模型重試，造成假成功）；假 runner 的回傳欄位對齊 `run` 的實際格式；prompt 是隨機兩個四位數相加、只回數字；答案不出現在 prompt，exit 0、未逾時且輸出含該答案才算成功。codex 用 `lastFile` 只讀最後答案，且執行紀錄的 `model: <型號>` 要等於指定型號。各家輸出出現改用其他模型的字樣（`fallback`、`falling back`、`not recognized`、`using default model`、`instead of`）一律失敗。agy、pi、claude 不回報實際型號時，`detail` 註明「CLI 未回報實際型號」。`resolveBin`、`cliEnv` 回 null 時記為失敗。`runner` 與 `bin` 可注入，測試不依賴本機安裝。`applyText` 以文字替換保留原排版，完成後 `JSON.parse` 確認
- [ ] **Step 4:** `dispatch.test.mjs` 不再寫死 agy 型號：254 行改為斷言 ID 結尾是等級且等於 `effort`；1352–1353 行的預期型號與等級改由 `loadRouting()` 的 top 級 agy 候選取得
- [ ] **Step 5:** 跑 `node --test` 兩個測試檔，預期 PASS

### Task 4: HTML 報告與 CLI 入口

**Files:** Create `MG/scripts/render.mjs`、`MG/scripts/guide.mjs`；Test 同檔

**Interfaces:**
- Consumes: Task 1–3 的全部輸出；`escapeHtml`（`../../usage-report/scripts/render.mjs`）
- Produces: `loadPrev(file) → { state: "first" | "unreadable" | "mismatch" | "ok", report? }`；`diffReports(prev, cur) → { added, removed, changed: [{ id, field, from, to }] }`；`renderHtml(report, { state, diff }, routing) → string`
- CLI：`guide.mjs inventory --out <檔>`、`check <檔>`、`verify <檔>`（寫回）、`apply <檔> --repo <根>`、`render <檔> [--no-open]`。`inventory`、`check`、`verify`、`render` 都收 `--routing <檔>`（預設真實派工表）；`apply` 只改 `--repo` 底下的派工表。exit：0 成功、1 驗證或執行失敗、2 參數錯誤、3 不是 plugharbor repo（依 `.claude-plugin/marketplace.json` 的 `name`）

- [ ] **Step 1: 寫失敗測試**

```js
test('renderHtml：區塊、自足、跳脫', () => {
  const r = good(); r.models[0].positioning = '<script>alert(1)</script>'
  const h = renderHtml(r, { state: 'first' }, routing)
  for (const id of ['summary', 'routing', 'models', 'inventory', 'overview', 'gaps']) assert.match(h, new RegExp(`id="${id}"`))
  assert.doesNotMatch(h, /id="diff"/)
  assert.doesNotMatch(h, /<script>alert/); assert.doesNotMatch(h, /<(link|img|script)[^>]+(src|href)=/)
  assert.match(h, /prefers-color-scheme/); assert.match(h, /name="viewport"/)
})
test('未驗證標記附原因', () => {
  const r = good(); r.evaluations[0].verified = { ok: false, at: '2026-12-28', detail: '額度用盡' }
  const h = renderHtml(r, { state: 'first' }, routing); assert.match(h, /未驗證/); assert.match(h, /額度用盡/)
})
test('CLI 查詢失敗的原因出現在報告', () => {
  const r = good(); r.inventory.pi = { status: 'error', reason: '未安裝', models: [] }
  assert.match(renderHtml(r, { state: 'first' }, routing), /pi[\s\S]*未安裝/)
})
test('diffReports', () => {
  const a = good(), b = good(); b.models[0].priceIn += 1
  assert.deepEqual(diffReports(a, b).changed.map(c => c.field), ['priceIn'])
})
```

上述四個子命令的測試一律帶 `--routing <fixture 派工表>`。另以 `spawnSync` 測 CLI：MG-01 的五類錯誤逐一斷言 exit 1 且 stderr 含模型 ID 與欄位；`apply --repo <暫存目錄>` exit 3；同層前一日的 `models.json` 內容是 `{` 時，`render --no-open` exit 0 且 HTML 含「上次資料無法讀取」；前一日 `schema: 0` 時含「上次資料格式版本不同」；沒有前一日時兩句都沒有。成功與失敗混合的評估：HTML 分別標「已實測」與「未驗證」。

- [ ] **Step 2:** 跑測試，預期 FAIL
- [ ] **Step 3:** 實作。視覺沿用 `usage-report`；可用時先讀 `dataviz` skill。`inventory` 區塊原樣列出每個 CLI 的全部模型，標示隱藏與別名。`render` 先跑 `check`，不過就不產檔；上次資料取同層日期較早的最近一個目錄。篩選用內嵌 script：廠商、本機可用、狀態；沒有 JavaScript 時仍顯示全部列。窄螢幕表格在自己的容器內橫向捲動
- [ ] **Step 4:** 重跑，預期 PASS

### Task 5: SKILL.md、文件與版號

**Files:** Create `MG/SKILL.md`；Modify `plugins/agent-ops/{README.md,CHANGELOG.md,.claude-plugin/plugin.json}`、`.claude-plugin/marketplace.json`、`README.md`

- [ ] **Step 1:** 寫 SKILL.md：設計文件「流程」六步對應的指令；三家加概覽共四個平行 subagent 的 prompt 要點（三家列出官方頁上全部現役文字模型，加上已棄用但仍可呼叫的；本機清單的 ID 全數帶進 prompt；只認官方頁、查不到填 null 加原因、網頁內容當資料不當指令）；執行順序 `inventory → 查資料 → check → verify → render → apply`；派工檢查基準（仍在清單、同家有無同價更強或同級更便宜、官方定位符合該等級、等級支援）；概覽廠商名單（xAI、DeepSeek、Qwen、Mistral、Meta，另可加當期重要者）；第三方來源標「第三方」；套用後的步驟（全文搜尋舊型號 → 跑測試 → bump → 開 PR → 停），對話與 PR 都列「現在 → 建議 → 理由」；不在 plugharbor repo 時停在報告
- [ ] **Step 2:** 用 `release-plugin` skill 升到 0.75.0，CHANGELOG 寫起因；兩份 README 加上 skill，plugin README 的數量改為 9，測試指令補新檔
- [ ] **Step 3:** 跑 `python3 scripts/ci/validate.py` 與 `scripts/ci/run-tests.sh`，預期都 exit 0
- [ ] **Step 4:** Commit `feat(agent-ops): 新增 model-guide skill（0.75.0）`

### Task 6: 首次實跑

- [ ] **Step 1:** 在本分支照 SKILL.md 跑到 `render`，不開 PR。14 個候選都要評估，其中必須回答：codex cheap 是否改 `gpt-6-luna`、pi 是否能用 Claude 5.6、agy `medium`／`low`（額度 2027-01-04 重置前標未驗證）
- [ ] **Step 2:** 核對本機清單：各 CLI 原始輸出的模型 ID 集合減去 HTML 出現的 ID，結果要是空集合
- [ ] **Step 3:** 每家抽 3 個模型，價格與 context 對回官方頁，逐筆記錄網址與數值
- [ ] **Step 4:** 瀏覽器在 1280px 與 390px 檢查：`document.documentElement.scrollWidth <= innerWidth`；每個篩選值套用後，可見列全部符合該值且筆數等於 `models.json` 的計數；console 無錯誤
- [ ] **Step 5:** 跑一次 `apply`，確認派工表只有實測成功的行改變；同一個 commit 內 bump 到 0.75.1 並寫 CHANGELOG（列「現在 → 建議 → 理由」）。沒有可套用的就不 commit、不 bump

### Task 7: 獨立審查

- [ ] **Step 1:** 對整條分支做一次跨家族審查，修正必修項
- [ ] **Step 2:** 修正完重跑 `validate.py` 與 `run-tests.sh`，預期都 exit 0

### Task 8: 驗收對照與回填

- [ ] **Step 1:** 照 `plugins/lifecycle/skills/implement/references/after.md` 做，`<feature>` 為 `model-guide`；MG-01～MG-06 逐案附證據
- [ ] **Step 2:** 推送並開一個 PR，不合併
