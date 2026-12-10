import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, writeFileSync, rmSync, utimesSync } from 'node:fs'
import { DatabaseSync } from 'node:sqlite'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { fileURLToPath } from 'node:url'
import { parseClaude, parsePi, parseCodex, parseAgy, walk } from './scripts/sources.mjs'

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
  const m1 = r.records.find(x => x.amount === 100)
  assert.ok(m1, 'msg_1 只算一次且四項加總 100')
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
  assert.equal(x.amount, 18)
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
