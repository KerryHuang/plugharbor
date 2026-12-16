import { test } from 'node:test'
import assert from 'node:assert/strict'
import { loadRouting } from './scripts/route.mjs'
import { pickProposers, pickJudge, anonymize, buildProposerPrompt, buildJudgePrompt } from './scripts/ensemble.mjs'

const routing = loadRouting()
const none = { blocks: {} }
const ctx = { routing, state: none, available: null, now: 0 }

// ── 純函式 ──

test('pickProposers：每家族一個，pi 與 claude 同家只取先出現者', () => {
  const p = pickProposers({ n: 3, ...ctx })
  assert.deepEqual(p.map(c => c.cli), ['codex', 'claude', 'agy'])
})

test('pickProposers：codex 封鎖時不補同家，只剩兩家', () => {
  const s = { blocks: { codex: { until: 9e15 } } }
  assert.deepEqual(pickProposers({ ...ctx, n: 3, state: s }).map(c => c.cli), ['claude', 'agy'])
})

test('pickJudge：n=2 時挑沒出題的家族', () => {
  const proposers = pickProposers({ n: 2, ...ctx })
  const j = pickJudge({ proposers, ...ctx })
  assert.equal(j.cli, 'agy'); assert.equal(j.sameFamilyAs, null)
})

test('pickJudge：三家都出題 → 第一個可用者並標同家族', () => {
  const proposers = pickProposers({ n: 3, ...ctx })
  const j = pickJudge({ proposers, ...ctx })
  assert.equal(j.cli, 'codex'); assert.equal(j.sameFamilyAs, 'codex')
})

test('pickJudge：沒有可用候選回 null', () => {
  const s = { blocks: Object.fromEntries(['codex', 'claude', 'agy', 'pi', 'claude-api'].map(c => [c, { until: 9e15 }])) }
  assert.equal(pickJudge({ proposers: [], ...ctx, state: s }), null)
})

test('anonymize：清自我指涉與模型 ID，正文提到 Claude Code 保留，key 對得回去', () => {
  const r = anonymize([
    { cli: 'codex', model: 'gpt-6.1-sol', text: 'As Codex, I suggest X. 本 repo 是 Claude Code marketplace。' },
    { cli: 'claude', model: 'opus', text: '我是 Claude，建議 Y（gpt-6.1-sol 不適用）。' }
  ], () => 0.9)
  const all = r.labeled.map(x => x.text).join('\n')
  assert.doesNotMatch(all, /As Codex|我是 Claude|gpt-6\.1-sol/)
  assert.match(all, /Claude Code marketplace/)
  assert.deepEqual(r.labeled.map(x => x.label), ['A', 'B'])
  assert.deepEqual(Object.values(r.key).map(k => k.cli).sort(), ['claude', 'codex'])
})

test('anonymize：rng 決定順序，key 跟著 label', () => {
  const props = [{ cli: 'codex', model: 'm1', text: 'one' }, { cli: 'agy', model: 'm2', text: 'two' }]
  const r = anonymize(props, () => 0)
  for (const { label, text } of r.labeled) {
    assert.equal(props.find(p => p.cli === r.key[label].cli).text, text)
  }
})

test('buildJudgePrompt：不含 cli 名與 key', () => {
  const r = anonymize([{ cli: 'agy', model: 'gemini-4-hydrogen-high', text: 'Z' }, { cli: 'codex', model: 'm', text: 'W' }])
  const p = buildJudgePrompt('成本、風險', r.labeled)
  assert.doesNotMatch(p, /agy|codex|gemini-4-hydrogen-high/)
  assert.match(p, /方案 A/); assert.match(p, /成本、風險/)
})

test('buildProposerPrompt：附評分標準並要求參考檔案', () => {
  const p = buildProposerPrompt('選 DB', '成本')
  assert.match(p, /選 DB/); assert.match(p, /成本/); assert.match(p, /參考檔案/)
})

// ── 流程（假 CLI）──
import { spawnSync } from 'node:child_process'
import { chmodSync, existsSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, delimiter, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ENSEMBLE = fileURLToPath(new URL('./scripts/ensemble.mjs', import.meta.url))
const withSystem = d => process.platform === 'win32' ? d + delimiter + join(process.env.SystemRoot ?? 'C:\\Windows', 'System32') : d

function writeShim(f, code) {
  if (process.platform === 'win32') {
    writeFileSync(`${f}.js`, code)
    writeFileSync(`${f}.cmd`, `@"%~dp0\\${basename(f)}.js" %*\r\n`)
    return
  }
  writeFileSync(f, `#!${process.execPath}\n${code}`)
  chmodSync(f, 0o755)
}

// 假 CLI：prompt 含「方案 A」視為評審；FAIL＝要失敗的出題者、JUDGE_FAIL 檔存在＝評審失敗、LONG＝輸出 20000 字元的出題者
function setup() {
  const d = mkdtempSync(join(tmpdir(), 'ens-'))
  const bin = join(d, 'bin'), mark = join(d, 'mark')
  for (const x of [bin, mark]) spawnSync(process.execPath, ['-e', `require('fs').mkdirSync(${JSON.stringify(x)})`])
  for (const name of ['codex', 'claude', 'agy', 'pi']) {
    writeShim(join(bin, name), `
const fs = require('fs'), path = require('path'), env = process.env
const p = process.argv.slice(2).join(' ')
const judge = p.includes('方案 A')
fs.writeFileSync(path.join(env.MARK, '${name}' + (judge ? '.judge' : '.prop')), p)
if (judge) { if (fs.existsSync(env.JUDGE_FAIL)) process.exit(1); console.log('建議採用：方案 A'); process.exit(0) }
if ((env.FAIL || '').split(',').includes('${name}')) { console.log('boom'); process.exit(1) }
console.log(env.LONG === '${name}' ? 'x'.repeat(20000) : 'As Codex, 方案內容 from ${name}')
`)
  }
  const q = join(d, 'q.md'), rubric = join(d, 'rubric.md')
  writeFileSync(q, '選哪種佇列'); writeFileSync(rubric, '成本、風險')
  const run = (args, extra = {}, state = { blocks: {} }) => {
    const st = join(d, 'state.json'); writeFileSync(st, JSON.stringify(state))
    return spawnSync(process.execPath, [ENSEMBLE, '--state', st, '--mesh', join(d, 'none.json'), '--timeout', '30', ...args], {
      encoding: 'utf8', cwd: d,
      env: { PATH: withSystem(bin), MARK: mark, JUDGE_FAIL: join(d, 'judge-fail'), ...extra }
    })
  }
  return { d, mark, q, rubric, out: join(d, 'out'), run }
}

test('流程：三家都成功 → 3 份方案、key 3 筆、judge 與 summary 存在、評審 prompt 不含 cli 名', () => {
  const s = setup()
  const r = s.run(['--rubric', s.rubric, '--out-dir', s.out, s.q])
  assert.equal(r.status, 0, r.stderr)
  assert.deepEqual(readdirSync(join(s.out, 'proposals')).sort(), ['A.md', 'B.md', 'C.md'])
  assert.equal(Object.keys(JSON.parse(readFileSync(join(s.out, 'key.json'), 'utf8'))).length, 3)
  assert.ok(existsSync(join(s.out, 'judge.md')))
  assert.match(readFileSync(join(s.out, 'summary.md'), 'utf8'), /揭曉/)
  const jp = readFileSync(join(s.mark, 'codex.judge'), 'utf8').split('你是評審')[1]
  assert.doesNotMatch(jp, /As Codex|gpt-6\.1-sol|gemini-4|opus/)
  assert.match(jp, /\[已匿名\]/)
  assert.match(r.stdout, /缺席：無/)
})

test('流程：一家失敗 → 該家缺席不改派、2 份方案照評', () => {
  const s = setup()
  const r = s.run(['--rubric', s.rubric, '--out-dir', s.out, s.q], { FAIL: 'agy' })
  assert.equal(r.status, 0, r.stderr)
  assert.equal(readdirSync(join(s.out, 'proposals')).length, 2)
  assert.match(r.stdout, /缺席：agy/)
  assert.ok(!existsSync(join(s.mark, 'pi.prop')), '不得改派同家族的 pi')
})

test('流程：只剩一家可用 → exit 75、列可用家族、沒派任何題', () => {
  const s = setup()
  const r = s.run(['--rubric', s.rubric, '--out-dir', s.out, s.q], {}, { blocks: { codex: { until: 9e15 }, agy: { until: 9e15 } } })
  assert.equal(r.status, 75)
  assert.match(r.stderr, /anthropic/)
  assert.deepEqual(readdirSync(s.mark), [])
})

test('流程：評審失敗 → exit 3、方案保留；--judge-only 重跑成功', () => {
  const s = setup()
  writeFileSync(join(s.d, 'judge-fail'), '')
  const r = s.run(['--rubric', s.rubric, '--out-dir', s.out, s.q])
  assert.equal(r.status, 3)
  assert.equal(readdirSync(join(s.out, 'proposals')).length, 3)
  assert.ok(existsSync(join(s.out, 'key.json')))
  spawnSync(process.execPath, ['-e', `require('fs').rmSync(${JSON.stringify(join(s.d, 'judge-fail'))})`])
  const r2 = s.run(['--judge-only', s.out])
  assert.equal(r2.status, 0, r2.stderr)
  assert.ok(existsSync(join(s.out, 'judge.md')))
})

test('流程：長方案全文進 proposals', () => {
  const s = setup()
  const r = s.run(['--rubric', s.rubric, '--out-dir', s.out, s.q], { LONG: 'claude' })
  assert.equal(r.status, 0, r.stderr)
  const lens = readdirSync(join(s.out, 'proposals')).map(f => readFileSync(join(s.out, 'proposals', f), 'utf8').length)
  assert.ok(Math.max(...lens) >= 20000)
})

test('流程：缺 --rubric → exit 2', () => {
  const s = setup()
  assert.equal(s.run([s.q]).status, 2)
})
