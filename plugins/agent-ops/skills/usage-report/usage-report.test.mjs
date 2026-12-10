import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, writeFileSync, rmSync, utimesSync, cpSync, readFileSync, existsSync, symlinkSync } from 'node:fs'
import { DatabaseSync } from 'node:sqlite'
import { spawnSync } from 'node:child_process'
import { rangeWindow, aggregate } from './scripts/aggregate.mjs'
import { renderHtml } from './scripts/render.mjs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { fileURLToPath } from 'node:url'
import { parseClaude, parsePi, parseCodex, parseAgy, walk, readJsonl } from './scripts/sources.mjs'

const FX = name => fileURLToPath(new URL(`./fixtures/${name}`, import.meta.url))
const EPOCH = new Date(0)

test('parseClaude 去重、加總、跳過壞行、含 subagents', () => {
  const r = parseClaude(FX('claude'), EPOCH)
  assert.equal(r.status, 'ok')
  assert.equal(r.unit, 'tokens')
  assert.equal(r.skippedLines, 1)
  const byModel = Object.groupBy(r.records, x => x.model)
  assert.equal(byModel['claude-test'].length, 2)
  assert.equal(byModel['claude-sub'].length, 1)
  const m1 = r.records.find(x => x.amount === 60)
  assert.ok(m1, 'msg_1 只算一次；量 = input + output + cache 寫入，不含 cache 讀取')
  assert.deepEqual(m1.breakdown, { input: 10, output: 20, cacheWrite: 30, cacheRead: 40 })
  assert.equal(m1.project, 'proj-a')
  assert.equal(m1.cli, 'claude')
  assert.ok(m1.ts instanceof Date)
})

test('parseClaude 目錄不存在回 missing', () => {
  const r = parseClaude('/nonexistent-usage-report', EPOCH)
  assert.equal(r.status, 'missing')
  assert.deepEqual(r.records, [])
})

test('walk 略過 mtime 早於 since 的檔', () => {
  const dir = mkdtempSync(join(tmpdir(), 'usage-walk-'))
  try {
    writeFileSync(join(dir, 'old.jsonl'), '')
    writeFileSync(join(dir, 'new.jsonl'), '')
    writeFileSync(join(dir, 'x.txt'), '')
    utimesSync(join(dir, 'old.jsonl'), new Date('2020-01-01'), new Date('2020-01-01'))
    const files = walk(dir, '.jsonl', new Date('2025-01-01')).map(f => f.split(/[\\/]/).pop())
    assert.deepEqual(files, ['new.jsonl'])
  } finally { rmSync(dir, { recursive: true, force: true }) }
})

test('parsePi 取 totalTokens 與 session cwd', () => {
  const r = parsePi(FX('pi'), EPOCH)
  assert.equal(r.status, 'ok')
  assert.equal(r.records.length, 1)
  const [x] = r.records
  assert.equal(x.amount, 13, 'input + output + cacheWrite，不含 cacheRead')
  assert.equal(x.project, 'proj-pi')
  assert.equal(x.model, 'pi-model')
  assert.deepEqual(x.breakdown, { input: 3, output: 4, cacheWrite: 6, cacheRead: 5 })
})

test('parseCodex 以累計差值產生增量', () => {
  const r = parseCodex(FX('codex'), EPOCH)
  assert.equal(r.status, 'ok')
  assert.deepEqual(r.records.map(x => x.amount), [100, 150])
  assert.equal(r.records[0].model, 'gpt-test')
  assert.equal(r.records[0].project, 'proj-codex')
  assert.equal(r.records[1].ts.toISOString(), '2026-12-01T05:00:00.000Z')
})

test('parseCodex 目錄不存在回 missing', () =>
  assert.equal(parseCodex('/nonexistent-usage-report', EPOCH).status, 'missing'))

test('parseAgy 讀對話摘要：steps、專案、時間', () => {
  const dir = mkdtempSync(join(tmpdir(), 'usage-agy-'))
  try {
    const db = new DatabaseSync(join(dir, 'conversation_summaries.db'))
    db.exec(`CREATE TABLE conversation_summaries (conversation_id text, step_count integer,
      last_modified_time datetime, workspace_uris text)`)
    const ins = db.prepare('INSERT INTO conversation_summaries VALUES (?, ?, ?, ?)')
    ins.run('c1', 7, '2026-12-09 02:18:03.203739+00:00', '["file:///work/proj-agy"]')
    ins.run('c2', 3, '2026-12-09 05:00:00+00:00', '[]')
    ins.run('c3', 9, '2020-01-01 00:00:00+00:00', '["file:///work/old"]')
    db.close()
    const r = parseAgy(dir, new Date('2026-01-01'))
    assert.equal(r.status, 'ok')
    assert.equal(r.unit, 'steps')
    assert.deepEqual(r.records.map(x => [x.amount, x.project]), [[7, 'proj-agy'], [3, 'unknown']])
    assert.equal(r.records[0].ts.toISOString(), '2026-12-09T02:18:03.203Z')
    assert.equal(r.records[0].model, 'unknown')
  } finally { rmSync(dir, { recursive: true, force: true }) }
})

test('parseAgy 沒有資料庫回 missing', () => {
  const dir = mkdtempSync(join(tmpdir(), 'usage-agy-'))
  try { assert.equal(parseAgy(dir, EPOCH).status, 'missing') }
  finally { rmSync(dir, { recursive: true, force: true }) }
})

const DAY = 864e5
const rec = (cli, ts, amount, extra = {}) =>
  ({ cli, ts: new Date(ts), unit: 'tokens', amount, model: 'm', project: 'p', ...extra })
const src = (cli, records, extra = {}) =>
  ({ cli, status: 'ok', unit: 'tokens', records, skippedLines: 0, ...extra })

test('rangeWindow 7d 與前期相鄰', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const w = rangeWindow('7d', now)
  assert.equal(w.end.getTime(), now.getTime())
  assert.equal(w.end - w.start, 7 * DAY)
  assert.equal(w.prevEnd.getTime(), w.start.getTime())
  assert.equal(w.start - w.prevStart, 7 * DAY)
  assert.equal(w.bucket, 'day')
  assert.equal(rangeWindow('1d', now).bucket, 'hour')
  assert.throws(() => rangeWindow('2d', now))
})

test('本機日界分桶（Asia/Taipei）', () => {
  const code = `
    import { aggregate } from ${JSON.stringify(new URL('./scripts/aggregate.mjs', import.meta.url).href)}
    const r = (ts) => ({ cli: 'claude', ts: new Date(ts), unit: 'tokens', amount: 1, model: 'm', project: 'p' })
    const s = aggregate([{ cli: 'claude', status: 'ok', unit: 'tokens', skippedLines: 0,
      records: [r('2026-12-08T15:59:00Z'), r('2026-12-08T16:01:00Z')] }], '7d', new Date('2026-12-10T00:00:00Z'))
    console.log(JSON.stringify(s.clis[0].series.filter(x => x.amount)))`
  const out = spawnSync(process.execPath, ['--input-type=module', '-e', code],
    { env: { ...process.env, TZ: 'Asia/Taipei' }, encoding: 'utf8' })
  assert.equal(out.status, 0, out.stderr)
  assert.deepEqual(JSON.parse(out.stdout), [{ key: '2026-12-08', amount: 1 }, { key: '2026-12-09', amount: 1 }])
})

test('series 涵蓋整個區間、空桶補 0、區間外不計', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const s = aggregate([src('claude', [rec('claude', now - DAY, 5), rec('claude', now - 20 * DAY, 99)])], '7d', now)
  const c = s.clis[0]
  assert.ok(c.series.length >= 7 && c.series.length <= 8)
  assert.equal(c.series.reduce((a, x) => a + x.amount, 0), 5)
  assert.equal(c.total, 5)
  assert.equal(c.prevTotal, 0)
})

test('前期為 0 → changePct 為 null；有前期 → 百分比', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const s = aggregate([
    src('claude', [rec('claude', now - DAY, 5)]),
    src('pi', [rec('pi', now - DAY, 30), rec('pi', now - 13.5 * DAY, 20)]),
  ], '7d', now)
  assert.equal(s.clis[0].changePct, null)
  assert.equal(s.clis[1].changePct, 50)
})

test('非 ok 的家保留 status、不計入 tokenShare', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const s = aggregate([
    src('claude', [rec('claude', now - DAY, 30)]),
    src('codex', [rec('codex', now - DAY, 10)]),
    { cli: 'pi', status: 'missing', unit: 'tokens', reason: '找不到', records: [], skippedLines: 0 },
    src('agy', [rec('agy', now - DAY, 9, { unit: 'steps' })], { unit: 'steps' }),
  ], '7d', now)
  assert.equal(s.clis.find(c => c.cli === 'pi').status, 'missing')
  assert.equal(s.clis.find(c => c.cli === 'pi').reason, '找不到')
  assert.deepEqual(s.tokenShare, [{ cli: 'claude', pct: 75 }, { cli: 'codex', pct: 25 }])
})

test('topProjects／topModels 前 5 名、由大到小', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const rs = [1, 2, 3, 4, 5, 6].map(i => rec('claude', now - DAY, i, { project: `p${i}`, model: i % 2 ? 'a' : 'b' }))
  const c = aggregate([src('claude', rs)], '7d', now).clis[0]
  assert.deepEqual(c.topProjects.map(x => x.name), ['p6', 'p5', 'p4', 'p3', 'p2'])
  assert.deepEqual(c.topModels, [{ name: 'b', amount: 12 }, { name: 'a', amount: 9 }])
})

test('breakdown 依區間加總（只有 claude／pi）', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const b = { input: 1, output: 2, cacheWrite: 3, cacheRead: 4 }
  const c = aggregate([src('claude', [rec('claude', now - DAY, 10, { breakdown: b }), rec('claude', now - DAY, 10, { breakdown: b })])], '7d', now).clis[0]
  assert.deepEqual(c.breakdown, { input: 2, output: 4, cacheWrite: 6, cacheRead: 8 })
  const d = aggregate([src('codex', [rec('codex', now - DAY, 1)])], '7d', now).clis[0]
  assert.equal(d.breakdown, undefined)
})

function sampleSummary({ project = 'proj', withPrev = false } = {}) {
  const now = new Date('2026-12-10T12:00:00Z')
  return aggregate([
    src('claude', [rec('claude', now - DAY, 30, { project }), ...(withPrev ? [rec('claude', now - 8 * DAY, 10)] : [])]),
    src('codex', [rec('codex', now - 2 * DAY, 10)]),
    { cli: 'pi', status: 'missing', unit: 'tokens', reason: '找不到 /x/.pi', records: [], skippedLines: 0 },
    src('agy', [rec('agy', now - DAY, 9, { unit: 'steps' })], { unit: 'steps', skippedLines: 2 }),
  ], '7d', now)
}

test('renderHtml 是完整文件且無外部資源', () => {
  const html = renderHtml(sampleSummary())
  assert.match(html, /^<!DOCTYPE html>/)
  assert.doesNotMatch(html, /(src|href)=["']?https?:/)
  assert.match(html, /<svg/)
})

test('renderHtml 跳脫專案名', () => {
  const html = renderHtml(sampleSummary({ project: '<script>x</script>' }))
  assert.ok(!html.includes('<script>x'))
  assert.ok(html.includes('&lt;script&gt;x'))
})

test('missing 的家在資料說明列出原因、skippedLines 有提', () => {
  const html = renderHtml(sampleSummary())
  assert.ok(html.includes('找不到 /x/.pi'))
  assert.match(html, /略過 2 行/)
})

test('前期為 0 顯示 —、無 NaN／Infinity', () => {
  const html = renderHtml(sampleSummary())
  assert.doesNotMatch(html, /NaN|Infinity|undefined/)
  assert.ok(html.includes('—'))
})

test('全部無資料時顯示本期無使用', () => {
  const s = aggregate([src('claude', [])], '7d', new Date('2026-12-10T12:00:00Z'))
  const html = renderHtml(s)
  assert.ok(html.includes('本期無使用'))
  assert.doesNotMatch(html, /NaN|Infinity/)
})

const USAGE = fileURLToPath(new URL('./scripts/usage.mjs', import.meta.url))
function runCli(home, args) {
  return spawnSync(process.execPath, [USAGE, '--no-open', '--now', '2026-12-05T00:00:00Z', ...args],
    { env: { ...process.env, HOME: home, USERPROFILE: home }, encoding: 'utf8' })
}

test('usage.mjs 只有 claude 時 exit 0、產出兩檔、其他家 missing', () => {
  const home = mkdtempSync(join(tmpdir(), 'usage-home-'))
  const out = mkdtempSync(join(tmpdir(), 'usage-out-'))
  try {
    cpSync(FX('claude'), join(home, '.claude', 'projects'), { recursive: true })
    const r = runCli(home, ['--range', '7d', '--out', out])
    assert.equal(r.status, 0, r.stderr)
    const lines = r.stdout.trim().split('\n')
    assert.equal(lines[0], `報表：${join(out, 'report.html')}`)
    assert.equal(lines.at(-1), `資料：${join(out, 'usage.json')}`)
    assert.ok(existsSync(join(out, 'report.html')))
    const s = JSON.parse(readFileSync(join(out, 'usage.json'), 'utf8'))
    assert.equal(s.clis.find(c => c.cli === 'claude').total, 73)
    assert.equal(s.clis.find(c => c.cli === 'codex').status, 'missing')
  } finally { rmSync(home, { recursive: true, force: true }); rmSync(out, { recursive: true, force: true }) }
})

test('usage.mjs --json 印 Summary', () => {
  const home = mkdtempSync(join(tmpdir(), 'usage-home-'))
  const out = mkdtempSync(join(tmpdir(), 'usage-out-'))
  try {
    cpSync(FX('pi'), join(home, '.pi', 'agent', 'sessions'), { recursive: true })
    const r = runCli(home, ['--json', '--out', out])
    assert.equal(r.status, 0, r.stderr)
    const s = JSON.parse(r.stdout)
    assert.equal(s.range, '7d')
    assert.equal(s.clis.find(c => c.cli === 'pi').total, 13)
  } finally { rmSync(home, { recursive: true, force: true }); rmSync(out, { recursive: true, force: true }) }
})

test('usage.mjs 非法區間 exit 2', () => {
  const r = runCli(tmpdir(), ['--range', '2d'])
  assert.equal(r.status, 2)
})

test('usage.mjs 四家都沒資料 exit 1', () => {
  const home = mkdtempSync(join(tmpdir(), 'usage-home-'))
  const out = mkdtempSync(join(tmpdir(), 'usage-out-'))
  try { assert.equal(runCli(home, ['--out', out]).status, 1) }
  finally { rmSync(home, { recursive: true, force: true }); rmSync(out, { recursive: true, force: true }) }
})

test('有 cache 讀取的家在卡片另列、codex 標含 cache', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const b = { input: 1, output: 2, cacheWrite: 3, cacheRead: 4000 }
  const html = renderHtml(aggregate([
    src('claude', [rec('claude', now - DAY, 6, { breakdown: b })]),
    src('codex', [rec('codex', now - DAY, 10)]),
  ], '7d', now))
  assert.match(html, /另有 cache 讀取 4\.0K/)
  assert.match(html, /含 cache/)
})

test('排名略過量為 0 的項目', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const c = aggregate([src('claude', [rec('claude', now - DAY, 5, { model: 'a' }), rec('claude', now - DAY, 0, { model: '<synthetic>' })])], '7d', now).clis[0]
  assert.deepEqual(c.topModels.map(x => x.name), ['a'])
})

test('readJsonl 分塊讀取跨塊邊界、只 parse 含關鍵字的行', () => {
  const dir = mkdtempSync(join(tmpdir(), 'usage-jsonl-'))
  try {
    const f = join(dir, 'a.jsonl')
    writeFileSync(f, ['{"usage":1,"pad":"' + 'x'.repeat(30) + '"}', '{"other":2}', '{"usage":3}', '{"usage":', '{"skip":'].join('\n'))
    const r = readJsonl(f, { match: ['"usage"'], chunkSize: 7 })
    assert.deepEqual(r.rows.map(x => x.usage), [1, 3])
    assert.equal(r.skipped, 1, '只算含關鍵字的壞行')
  } finally { rmSync(dir, { recursive: true, force: true }) }
})

test('walk 遇到斷掉的 symlink 不丟例外', () => {
  const dir = mkdtempSync(join(tmpdir(), 'usage-walk-'))
  try {
    writeFileSync(join(dir, 'ok.jsonl'), '')
    symlinkSync(join(dir, 'gone.jsonl'), join(dir, 'dangling.jsonl'))
    const files = walk(dir, '.jsonl', EPOCH).map(f => f.split(/[\\/]/).pop())
    assert.deepEqual(files, ['ok.jsonl'])
  } finally { rmSync(dir, { recursive: true, force: true }) }
})

test('parseAgy 單筆 URI 編碼錯誤不拖垮整家', () => {
  const dir = mkdtempSync(join(tmpdir(), 'usage-agy-'))
  try {
    const db = new DatabaseSync(join(dir, 'conversation_summaries.db'))
    db.exec(`CREATE TABLE conversation_summaries (conversation_id text, step_count integer,
      last_modified_time datetime, workspace_uris text)`)
    db.prepare('INSERT INTO conversation_summaries VALUES (?, ?, ?, ?)')
      .run('c1', 4, '2026-12-09 02:18:03+00:00', '["file:///work/bad%zz"]')
    db.close()
    const r = parseAgy(dir, EPOCH)
    assert.equal(r.status, 'ok')
    assert.equal(r.records[0].amount, 4)
  } finally { rmSync(dir, { recursive: true, force: true }) }
})

test('前期紀錄起點晚於前期起點 → prevIncomplete、changePct null', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const c = aggregate([src('claude', [rec('claude', now - DAY, 30), rec('claude', now - 8 * DAY, 1)])], '7d', now).clis[0]
  assert.equal(c.prevIncomplete, true)
  assert.equal(c.changePct, null)
  const d = aggregate([src('claude', [rec('claude', now - DAY, 30), rec('claude', now - 13.5 * DAY, 10)])], '7d', now).clis[0]
  assert.equal(d.prevIncomplete, false)
  assert.equal(d.changePct, 200)
})

test('aggregate 記錄本期筆數（agy 即對話數）', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const c = aggregate([src('agy', [rec('agy', now - DAY, 3, { unit: 'steps' }), rec('agy', now - DAY, 4, { unit: 'steps' })], { unit: 'steps' })], '7d', now).clis[0]
  assert.equal(c.count, 2)
})

test('renderHtml 顯示前期不完整與 agy 對話數', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const html = renderHtml(aggregate([
    src('claude', [rec('claude', now - DAY, 30), rec('claude', now - 8 * DAY, 1)]),
    src('agy', [rec('agy', now - DAY, 3, { unit: 'steps' }), rec('agy', now - DAY, 4, { unit: 'steps' })], { unit: 'steps' }),
  ], '7d', now))
  assert.match(html, /前期資料不完整/)
  assert.match(html, /2 段對話/)
})

test('aggregate 能處理數十萬筆紀錄', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const rs = Array.from({ length: 300000 }, (_, i) => rec('claude', now - (i % 14) * DAY - 1, 1))
  const c = aggregate([src('claude', rs)], '7d', now).clis[0]
  assert.equal(c.prevIncomplete, false)
})

test('前期量為 0 時不判不完整，顯示前期無使用', () => {
  const now = new Date('2026-12-10T12:00:00Z')
  const c = aggregate([src('codex', [rec('codex', now - DAY, 5)])], '7d', now).clis[0]
  assert.equal(c.prevIncomplete, false)
  assert.equal(c.changePct, null)
})
