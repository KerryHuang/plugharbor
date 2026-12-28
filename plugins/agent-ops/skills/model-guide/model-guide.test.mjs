import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, mkdirSync, rmSync, existsSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { check, allowed } from './scripts/check.mjs'
import { renderHtml, diffReports } from './scripts/render.mjs'
import { verify, callCli, applyText, applyFresh } from './scripts/routing.mjs'
import { parseCodex, parseAgy, parsePi, collect } from './scripts/inventory.mjs'

const FX = name => fileURLToPath(new URL(`./fixtures/${name}`, import.meta.url))
const good = () => JSON.parse(readFileSync(FX('report.json'), 'utf8'))
const routing = JSON.parse(readFileSync(FX('routing.json'), 'utf8'))

// ── 本機清單 ──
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
  for (const f of [parseCodex, parseAgy, parsePi]) for (const t of ['', 'oops', '{}']) assert.throws(() => f(t))
})

test('collect：一家失敗標 error，其他照常；claude 列派工表別名', async () => {
  const routing = { tiers: { top: [{ cli: 'claude', model: 'opus', effort: 'high' }], cheap: [{ cli: 'claude-api', model: 'opus', effort: 'low' }] } }
  const inv = await collect({ routing, exec: async cli => { if (cli === 'agy') return 'gemini-x-low\tX\n'; throw new Error('逾時') } })
  assert.equal(inv.codex.status, 'error')
  assert.match(inv.codex.reason, /逾時/)
  assert.deepEqual(inv.codex.models, [])
  assert.equal(inv.agy.status, 'ok')
  assert.deepEqual(inv.claude.models, [{ id: 'opus', canonical: 'opus', efforts: null, hidden: false, alias: true }])
})

// ── 資料驗證 ──
// 改壞一處後，至少一則錯誤同時指出對象（模型 ID 或等級／CLI）與欄位，並符合 re
function bad(mutate, where, re) {
  const r = good()
  mutate(r)
  const errors = check(r, routing)
  assert.ok(errors.some(e => e.startsWith(where) && re.test(e)), `${where} ${re}\n${errors.join('\n')}`)
}

test('fixture 通過驗證', () => assert.deepEqual(check(good(), routing), []))

test('模型欄位：缺來源、null 沒原因、價格是字串、網址不是 https', () => {
  bad(r => { delete r.models[0].sources.price }, 'gpt-a.sources.price：', /來源/)
  bad(r => { r.models[0].context = null }, 'gpt-a.context：', /missing/)
  bad(r => { delete r.models[0].efforts }, 'gpt-a.efforts：', /missing/)
  bad(r => { r.models[0].priceIn = '$1.50' }, 'gpt-a.priceIn：', /數字/)
  bad(r => { r.models[0].sources.spec = 'javascript:alert(1)' }, 'gpt-a.sources.spec：', /https/)
  bad(r => { r.models[0].benchmarks[0].source = 'http://x' }, 'gpt-a.benchmarks[0].source：', /https/)
  bad(r => { delete r.models[0].benchmarks[0].by }, 'gpt-a.benchmarks[0].by：', /誰測的/)
  bad(r => { r.models[0].checkedAt = '昨天' }, 'gpt-a.checkedAt：', /日期/)
  bad(r => { r.models[0].status = 'legacy' }, 'gpt-a.status：', /active/)
  bad(r => { r.models[0].goodFor = [] }, 'gpt-a.goodFor：', /至少一項/)
  bad(r => { r.models.push(r.models[0]) }, 'gpt-a.id：', /重複/)
})

test('null 有寫原因就通過', () => {
  const r = good()
  r.models[0].priceIn = null
  r.models[0].missing.priceIn = '官方未公布'
  assert.deepEqual(check(r, routing), [])
})

test('本機清單的模型漏列要擋', () => {
  bad(r => { r.inventory.codex.models.push({ id: 'gpt-new', canonical: 'gpt-new', efforts: [], hidden: false }) }, 'gpt-new.id：', /沒有列入/)
})

test('hidden 模型與查詢失敗的 CLI 不要求列入', () => {
  const r = good()
  r.inventory.codex.models.push({ id: 'h', canonical: 'h', efforts: [], hidden: true })
  r.inventory.pi = { status: 'error', reason: '未安裝', models: [] }
  assert.deepEqual(check(r, routing), [])
})

test('派工評估：型號、等級、現值、完整性', () => {
  bad(r => { r.evaluations[0].to.model = 'gpt-none' }, 'cheap/codex.to：', /本機清單/)
  bad(r => { r.evaluations[0].to.effort = 'turbo' }, 'cheap/codex.to：', /思考等級/)
  bad(r => { r.evaluations[0].from.model = 'gpt-old' }, 'cheap/codex.from：', /派工表/)
  bad(r => { r.evaluations.pop() }, 'standard/pi.from：', /沒有評估/)
  bad(r => { delete r.evaluations[1].why }, 'cheap/agy.why：', /理由/)
})

test('套用後派工表已等於 to，仍算符合', () => {
  const r = good(), after = structuredClone(routing)
  r.evaluations[0].verified = { ok: true, target: 'cheap|codex|gpt-b|low', at: '2026-12-28', detail: '' }
  after.tiers.cheap[0].model = 'gpt-b'
  assert.deepEqual(check(r, after), [])
  r.evaluations[0].verified.ok = false
  assert.match(check(r, after).join(), /cheap\/codex\.from/)
})

test('清單沒提供等級時看官方資料，兩邊都沒有就不放行', () => {
  const rep = efforts => ({ inventory: { pi: { status: 'ok', models: [{ id: 'b/m', canonical: 'm', efforts: null, hidden: false }] } }, models: [{ id: 'm', efforts }] })
  assert.equal(allowed(rep(['low']), 'pi', { model: 'b/m', effort: 'low' }), null)
  assert.match(allowed(rep(['low']), 'pi', { model: 'b/m', effort: 'turbo' }), /思考等級/)
  assert.match(allowed(rep(null), 'pi', { model: 'b/m', effort: 'low' }), /思考等級未知/)
})

test('agy 等級要和 ID 結尾一致；claude-api 用 claude 的清單', () => {
  assert.equal(allowed(good(), 'agy', { model: 'gemini-x-low', effort: 'low' }), null)
  assert.match(allowed(good(), 'agy', { model: 'gemini-x-low', effort: 'high' }), /思考等級/)
  assert.equal(allowed(good(), 'claude-api', { model: 'opus', effort: 'max' }), null)
  assert.match(allowed(good(), 'claude-api', { model: 'opus', effort: 'turbo' }), /思考等級/)
})

// ── 實測與套用 ──
const ROUTING = fileURLToPath(new URL('../agent-dispatch/references/routing.json', import.meta.url))
const change = (cli, from, model, ok, target = `cheap|${cli}|${model}|low`) => ({
  tier: 'cheap', cli, from: { model: from.model, effort: from.effort }, to: { model, effort: 'low' }, verified: { ok, target } })
const cheap = (r, cli) => r.tiers.cheap.find(x => x.cli === cli)

test('verify：成功與失敗都留紀錄，維持的不呼叫', async () => {
  const e = model => ({ tier: 'cheap', cli: 'codex', from: {}, to: model && { model, effort: 'low' }, verified: null })
  const called = []
  const out = await verify([e('a'), e('b'), e(null)], async (_, m) => { called.push(m); return { ok: m === 'a', detail: m === 'a' ? 'OK' : '額度用盡' } })
  assert.deepEqual(called.sort(), ['a', 'b'])
  assert.equal(out[0].verified.ok, true)
  assert.equal(out[0].verified.target, 'cheap|codex|a|low')
  assert.equal(out[1].verified.ok, false)
  assert.match(out[1].verified.detail, /額度/)
  assert.equal(out[2].verified, null)
})

// 假 CLI：從 prompt 取兩個四位數相加；codex 另把答案寫進 -o 指定的檔
const solve = async (_, args) => {
  const [a, b] = args.join(' ').match(/\b\d{4}\b/g).map(Number)
  if (args.includes('-o')) writeFileSync(args[args.indexOf('-o') + 1], String(a + b))
  return { code: 0, out: `${a + b}\n`, timedOut: false }
}
const call = (cli, model, runner, bin = '/fake') => callCli(cli, model, 'low', { runner, resolve: () => bin })

test('callCli：答對才算成功', async () => {
  assert.equal((await call('agy', 'gemini-x-low', solve)).ok, true)
  assert.match((await call('agy', 'gemini-x-low', solve)).detail, /未回報實際型號/)
  const codex = async (...a) => { const r = await solve(...a); return { ...r, out: `model: gpt-z\n${r.out}` } }
  assert.equal((await call('codex', 'gpt-z', codex)).ok, true)
})

test('callCli：回顯 prompt、逾時、非 0、未安裝都不算成功', async () => {
  assert.equal((await call('agy', 'm-low', async (_, args) => ({ code: 0, out: args.join(' '), timedOut: false }))).ok, false)
  assert.match((await call('agy', 'm-low', async () => ({ code: null, out: '', timedOut: true }))).detail, /逾時/)
  assert.equal((await call('agy', 'm-low', async (...a) => ({ ...await solve(...a), code: 1 }))).ok, false)
  assert.match((await call('agy', 'm-low', solve, null)).detail, /未安裝/)
})

test('callCli：型號不支援時只呼叫一次；CLI 改用別的模型回答不算成功', async () => {
  let n = 0
  assert.equal((await call('codex', 'gpt-z', async () => { n++; return { code: 1, out: 'model is not supported', timedOut: false } })).ok, false)
  assert.equal(n, 1)
  const swapped = async (...a) => { const r = await solve(...a); return { ...r, out: `Falling back to default model\n${r.out}` } }
  assert.match((await call('agy', 'm-low', swapped)).detail, /其他模型/)
  const other = async (...a) => { const r = await solve(...a); return { ...r, out: `model: gpt-default\n${r.out}` } }
  assert.match((await call('codex', 'gpt-z', other)).detail, /gpt-default/)
})

test('callCli：額度用盡寫明原因', async () => {
  const r = await call('codex', 'gpt-z', async () => ({ code: 1, out: 'Error: rate limit reached, try again in 5 minutes', timedOut: false }))
  assert.match(r.detail, /額度用盡/)
})

test('applyText：只套用實測成功的，其餘內容、順序、排版不變', () => {
  const src = readFileSync(ROUTING, 'utf8'), old = JSON.parse(src)
  assert.equal(applyText(src, [change('codex', cheap(old, 'codex'), 'gpt-z', false)]), src)
  const out = applyText(src, [change('codex', cheap(old, 'codex'), 'gpt-z', true), change('agy', cheap(old, 'agy'), 'gemini-z-low', false)])
  const want = structuredClone(old)
  Object.assign(cheap(want, 'codex'), { model: 'gpt-z', effort: 'low' })
  assert.deepEqual(JSON.parse(out), want)
  const lines = src.split('\n')
  assert.equal(out.split('\n').filter((l, i) => l !== lines[i]).length, 1)
})

test('applyText：實測對象與建議不符、找不到現值都要 throw', () => {
  const src = readFileSync(ROUTING, 'utf8'), c = cheap(JSON.parse(src), 'codex')
  assert.throws(() => applyText(src, [change('codex', c, 'gpt-z', true, 'cheap|codex|gpt-y|low')]), /實測對象/)
  assert.throws(() => applyText(src, [change('codex', { model: 'none', effort: 'low' }, 'gpt-z', true)]), /找不到/)
})

// ── 報告 ──
const html = (r = good(), prev = { state: 'first' }) => renderHtml(r, prev, routing)

test('renderHtml：區塊齊全、自足、跳脫', () => {
  const r = good()
  r.models[0].positioning = '<script>alert(1)</script>'
  r.models[0].sources.spec = 'javascript:alert(1)'
  const h = html(r)
  for (const id of ['summary', 'routing', 'models', 'inventory', 'overview', 'gaps']) assert.match(h, new RegExp(`id="${id}"`))
  assert.doesNotMatch(h, /id="diff"/)
  assert.doesNotMatch(h, /<script>alert|href="javascript/)
  assert.doesNotMatch(h, /<(link|img|script)[^>]+(src|href)=/)
  assert.match(h, /prefers-color-scheme/)
  assert.match(h, /name="viewport"/)
})

test('派工評估：已實測、未驗證、維持分別標示', () => {
  const r = good()
  r.evaluations[0].verified = { ok: true, target: 'cheap|codex|gpt-b|low', at: '2026-12-28', detail: '' }
  r.evaluations[1].to = { model: 'gemini-x-low', effort: 'low' }
  r.evaluations[1].verified = { ok: false, target: '', at: '2026-12-28', detail: '額度用盡' }
  const h = html(r)
  for (const re of [/已實測/, /未驗證/, /額度用盡/, /維持/]) assert.match(h, re)
})

test('本機清單：查詢失敗寫原因、隱藏與別名有標示、每個 ID 都在', () => {
  const r = good()
  r.inventory.pi = { status: 'error', reason: '未安裝', models: [] }
  r.inventory.codex.models.push({ id: 'gpt-secret', canonical: 'gpt-secret', efforts: [], hidden: true })
  const h = html(r)
  assert.match(h, /pi[\s\S]*未安裝/)
  assert.match(h, /gpt-secret[\s\S]{0,40}隱藏/)
  assert.match(h, /opus[\s\S]{0,40}別名/)
})

test('本機可用：claude 別名填了實際型號就對得上', () => {
  const r = good()
  assert.match(html(r), /data-id="gpt-a"[^>]*data-local="yes"/)
  r.inventory.pi.models = [{ id: 'bridge/gpt-a', canonical: 'gpt-a', efforts: null, hidden: false }]
  assert.match(html(r), /data-id="claude-m"[^>]*data-local="no"/)
  r.inventory.claude.models[0].canonical = 'claude-m'
  assert.match(html(r), /data-id="claude-m"[^>]*data-local="yes"/)
  r.inventory.claude.models[0].canonical = 'claude-none'
  assert.match(check(r, routing).join(), /claude-none\.id/)
})

test('diffReports：新增、移除、欄位改變', () => {
  const a = good(), b = good()
  b.models[0].priceIn += 1
  b.models[4].id = 'other-2'
  const d = diffReports(a, b)
  assert.deepEqual(d.changed, [{ id: 'gpt-a', field: 'priceIn', from: 1.5, to: 2.5 }])
  assert.deepEqual(d.added, ['other-2'])
  assert.deepEqual(d.removed, ['other-1'])
})

// ── 指令入口 ──
const GUIDE = fileURLToPath(new URL('./scripts/guide.mjs', import.meta.url))
const guide = (...args) => spawnSync(process.execPath, [GUIDE, ...args], { encoding: 'utf8' })
function workspace(report = good(), prev) {
  const root = mkdtempSync(join(tmpdir(), 'mg-test-'))
  for (const [date, text] of [['2026-12-28', JSON.stringify(report)], ['2026-12-01', prev]]) {
    if (text === undefined) continue
    mkdirSync(join(root, date))
    writeFileSync(join(root, date, 'models.json'), text)
  }
  return { root, file: join(root, '2026-12-28', 'models.json'), html: join(root, '2026-12-28', 'report.html') }
}
const RT = ['--routing', FX('routing.json')]

test('CLI check：各種壞資料 exit 1 並指出對象與欄位', () => {
  const cases = [
    [r => { delete r.models[0].sources.price }, 'gpt-a.sources.price'],
    [r => { r.models[0].context = null }, 'gpt-a.context'],
    [r => { r.models.splice(1, 1) }, 'gpt-b.id'],
    [r => { r.evaluations[0].to.model = 'gpt-none' }, 'cheap/codex.to'],
    [r => { r.evaluations[0].to.effort = 'turbo' }, 'cheap/codex.to'],
  ]
  for (const [mutate, where] of cases) {
    const r = good()
    mutate(r)
    const w = workspace(r), out = guide('check', w.file, ...RT)
    assert.equal(out.status, 1, where)
    assert.ok(out.stderr.includes(where), out.stderr)
    assert.equal(guide('render', w.file, '--no-open', ...RT).status, 1)
    assert.equal(existsSync(w.html), false)
    rmSync(w.root, { recursive: true })
  }
})

test('CLI render：首次、上次損毀、上次格式版本不同', () => {
  const older = good()
  older.models[0].priceIn = 9
  for (const [prev, want] of [[undefined, null], ['{', '上次資料無法讀取'], ['{"schema":0}', '上次資料格式版本不同'], [JSON.stringify(older), 'id="diff"']]) {
    const w = workspace(good(), prev), out = guide('render', w.file, '--no-open', ...RT)
    assert.equal(out.status, 0, out.stderr)
    const h = readFileSync(w.html, 'utf8')
    if (want) assert.ok(h.includes(want), want)
    else assert.doesNotMatch(h, /上次資料/)
    rmSync(w.root, { recursive: true })
  }
})

test('CLI apply：不是 plugharbor repo 就 exit 3', () => {
  const w = workspace()
  assert.equal(guide('apply', w.file, '--repo', w.root).status, 3)
  rmSync(w.root, { recursive: true })
})

test('CLI：參數錯誤 exit 2', () => {
  for (const a of [[], ['nope'], ['check'], ['check', 'x', '--bad'], ['apply', 'x'], ['inventory']]) assert.equal(guide(...a).status, 2, a.join(' '))
})

// ── 總審反例 ──
const yes = async () => ({ ok: true, detail: 'OK' }), no = async () => ({ ok: false, detail: '額度用盡' })
const oneLine = r => `{"types":${JSON.stringify(r.types)},"tiers":{\n${Object.entries(r.tiers).map(([t, l]) =>
  `"${t}": [\n${l.map(c => JSON.stringify(c)).join(',\n')}\n]`).join(',\n')}\n}}`

test('applyFresh：不採信檔案裡的成功紀錄，當場實測', async () => {
  const r = good()
  r.evaluations[0].verified = { ok: true, target: 'cheap|codex|gpt-b|low' }
  const failed = await applyFresh(oneLine(routing), r.evaluations, no)
  assert.equal(failed.text, oneLine(routing))
  assert.deepEqual(failed.applied, [])
  assert.match(failed.evaluations[0].verified.detail, /額度用盡/)
  const done = await applyFresh(oneLine(routing), r.evaluations, yes)
  assert.equal(JSON.parse(done.text).tiers.cheap[0].model, 'gpt-b')
  assert.equal(done.applied.length, 1)
  // 已套用過再跑一次：不呼叫、不報錯、不重複計數
  const again = await applyFresh(done.text, r.evaluations, async () => { throw new Error('不該呼叫') })
  assert.deepEqual([again.text, again.applied], [done.text, []])
})

test('applyFresh：claude 與 claude-api 要一起通過才套用', async () => {
  const rt = { types: {}, tiers: { standard: [{ cli: 'claude', model: 'sonnet', effort: 'medium' }, { cli: 'claude-api', model: 'sonnet', effort: 'medium' }] } }
  const ev = cli => ({ tier: 'standard', cli, from: { model: 'sonnet', effort: 'medium' }, to: { model: 'opus', effort: 'medium' } })
  const evs = [ev('claude'), ev('claude-api')]
  const half = await applyFresh(oneLine(rt), evs, async cli => ({ ok: cli === 'claude', detail: cli === 'claude' ? 'OK' : '額度用盡' }))
  assert.equal(half.text, oneLine(rt))
  assert.match(half.evaluations[0].verified.detail, /claude-api/)
  assert.equal((await applyFresh(oneLine(rt), evs, yes)).applied.length, 2)
  const single = await applyFresh(oneLine(rt), [evs[0]], yes)
  assert.equal(single.text, oneLine(rt))
})

test('applyText：欄位間沒有空格、型號與 CLI 同名，都要改對欄位', () => {
  const src = '{"tiers":{\n"cheap": [\n{ "cli": "codex", "model": "codex", "effort":"low" }\n]\n}}'
  const out = JSON.parse(applyText(src, [{ tier: 'cheap', cli: 'codex', from: { model: 'codex', effort: 'low' }, to: { model: 'gpt-b', effort: 'medium' }, verified: { ok: true, target: 'cheap|codex|gpt-b|medium' } }]))
  assert.deepEqual(out.tiers.cheap, [{ cli: 'codex', model: 'gpt-b', effort: 'medium' }])
})

test('callCli：任何 CLI 回報別的型號、或答案只出現在診斷訊息，都不算成功', async () => {
  const wrap = f => async (...a) => { const r = await solve(...a); return { ...r, out: f(r.out.trim()) } }
  assert.equal((await call('agy', 'm-low', wrap(n => `Using gemini-default instead of m-low\n${n}`))).ok, false)
  assert.equal((await call('pi', 'b/m', wrap(n => `model: another-model\n${n}`))).ok, false)
  assert.equal((await call('agy', 'm-low', wrap(n => `request id 17-${n}-3 failed`))).ok, false)
  assert.equal((await call('agy', 'm-low', wrap(n => `**${n}**`))).ok, true)
})

test('清單格式改變：缺 ID、表頭、欄數不對都要 throw 或略過，不可混入假模型', () => {
  assert.throws(() => parseCodex('{"models":[{"id":"gpt-new"}]}'))
  assert.deepEqual(parseAgy('ID\tName\ngemini-x-low\tX\n').map(m => m.id), ['gemini-x-low'])
  const head = 'provider  model  context  max-out  thinking  images\n', row = 'a  m1  1M  64K  yes  yes\n'
  assert.throws(() => parsePi(`${head}${row}a  m2  1M  64K  yes\n`), /欄/)
  assert.deepEqual(parsePi(`${head}${row}\nWarning: a new version of pi is available now\n`).map(m => m.id), ['a/m1'])
})

test('check：整家清單、模型、推薦缺失都要擋', () => {
  bad(r => { delete r.inventory.pi }, 'inventory.pi：', /缺少/)
  bad(r => { r.inventory.pi.models = [] }, 'inventory.pi：', /空/)
  bad(r => { r.inventory.pi = { status: 'error', models: [] } }, 'inventory.pi：', /原因/)
  bad(r => { r.models = [] }, 'report.models：', /空/)
  bad(r => { delete r.recommendations }, 'report.recommendations：', /陣列/)
  bad(r => { r.recommendations[0].model = 'nope' }, 'recommendations[0].model：', /nope/)
  bad(r => { r.recommendations[0].alternative = 'nope' }, 'recommendations[0].alternative：', /nope/)
  bad(r => { r.recommendations[0].effort = 'turbo' }, 'recommendations[0].effort：', /turbo/)
  bad(r => { r.models[0].level = 'overview' }, 'gpt-a.level：', /detail/)
})

test('check：壞結構要指出位置，不可丟 JavaScript 例外', () => {
  bad(r => { r.models[1] = null }, 'models[1]：', /物件/)
  bad(r => { r.models[0].benchmarks = {} }, 'gpt-a.benchmarks：', /陣列/)
  bad(r => { r.inventory.pi.models = null }, 'inventory.pi：', /陣列/)
  bad(r => { r.models[0].level = 'constructor' }, 'gpt-a.level：', /detail/)
  bad(r => { r.models[0].goodFor = '一般實作' }, 'gpt-a.goodFor：', /陣列/)
  bad(r => { r.models[0].avoidFor = 'x' }, 'gpt-a.avoidFor：', /陣列/)
  bad(r => { r.models[0].efforts = [null] }, 'gpt-a.efforts：', /字串/)
  bad(r => { r.evaluations[0] = null }, 'evaluations[0]：', /物件/)
  bad(r => { r.routingNotes = 'x' }, 'report.routingNotes：', /陣列/)
})

test('check：重複評估、換成同值、換 provider、agy 沒有等級尾綴都要擋', () => {
  bad(r => { r.evaluations.push(r.evaluations[0]) }, 'cheap/codex.from：', /重複/)
  bad(r => { r.evaluations[0].to = { ...r.evaluations[0].from } }, 'cheap/codex.to：', /相同/)
  bad(r => {
    r.inventory.pi.models.push({ id: 'openai/gpt-b', canonical: 'gpt-b', efforts: null, hidden: false })
    r.evaluations[2 + 1].to = { model: 'openai/gpt-b', effort: 'low' }
  }, 'standard/pi.to：', /provider/)
  bad(r => {
    r.inventory.agy.models.push({ id: 'gemini-x', canonical: 'gemini-x', efforts: null, hidden: false })
    r.evaluations[1].to = { model: 'gemini-x', effort: 'medium' }
  }, 'cheap/agy.to：', /結尾/)
})

test('上次報告同版本但結構損毀：略過比較', () => {
  for (const prev of ['{"schema":1,"models":null}', '{"schema":1,"models":[null]}', 'null']) {
    const w = workspace(good(), prev), out = guide('render', w.file, '--no-open', ...RT)
    assert.equal(out.status, 0, out.stderr)
    assert.match(readFileSync(w.html, 'utf8'), /上次資料無法讀取/)
    rmSync(w.root, { recursive: true })
  }
})

test('本機可用：清單查詢失敗是「未知」，隱藏模型不算可用', () => {
  const r = good()
  r.inventory.codex = { status: 'error', reason: '逾時', models: [] }
  assert.match(html(r), /data-id="gpt-a"[^>]*data-local="unknown"/)
  assert.match(html(r), /data-id="gemini-x"[^>]*data-local="yes"/)
  const h = good()
  h.inventory.codex.models[0].hidden = true
  assert.match(html(h), /data-id="gpt-a"[^>]*data-local="no"/)
})
