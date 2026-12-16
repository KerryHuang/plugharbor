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
  const bin = join(d, 'bin'), mark = join(d, 'mark'), work = join(d, 'work')  // work＝預設 --cwd，out 放在它外面
  for (const x of [bin, mark, work]) spawnSync(process.execPath, ['-e', `require('fs').mkdirSync(${JSON.stringify(x)})`])
  for (const name of ['codex', 'claude', 'agy', 'pi']) {
    writeShim(join(bin, name), `
const fs = require('fs'), path = require('path'), env = process.env
const p = process.argv.slice(2).join(' ')
const judge = p.includes('方案 A')
fs.writeFileSync(path.join(env.MARK, '${name}' + (judge ? '.judge' : '.prop')), p)
if ((env.FAIL || '').split(',').includes('${name}')) { console.log('boom'); process.exit(1) }  // 登入失效這類：出題、評審都失敗
if (judge) { if (fs.existsSync(env.JUDGE_FAIL)) process.exit(1); if (env.JUDGE_EMPTY) process.exit(0); console.log('建議採用：方案 A'); process.exit(0) }
console.log(env.LONG === '${name}' ? 'x'.repeat(20000) : 'As Codex, 方案內容 from ${name}')
`)
  }
  const q = join(d, 'q.md'), rubric = join(d, 'rubric.md')
  writeFileSync(q, '選哪種佇列'); writeFileSync(rubric, '成本、風險')
  const run = (args, extra = {}, state = { blocks: {} }) => {
    const st = join(d, 'state.json'); writeFileSync(st, JSON.stringify(state))
    return spawnSync(process.execPath, [ENSEMBLE, '--state', st, '--mesh', join(d, 'none.json'), '--timeout', '30', ...args], {
      encoding: 'utf8', cwd: work,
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
  assert.ok(!existsSync(join(s.mark, 'agy.judge')), '出題失敗的家族不得當評審')
  assert.ok(existsSync(join(s.out, 'summary.md')))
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
  assert.doesNotMatch(r.stdout, /summary：/)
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

test('流程：--judge-only 也排除出題失敗的家族（absent.json）', () => {
  const s = setup()
  writeFileSync(join(s.d, 'judge-fail'), '')
  assert.equal(s.run(['--rubric', s.rubric, '--out-dir', s.out, s.q], { FAIL: 'agy' }).status, 3)
  spawnSync(process.execPath, ['-e', `require('fs').rmSync(${JSON.stringify(join(s.d, 'judge-fail'))})`])
  const r = s.run(['--judge-only', s.out], { FAIL: 'agy' })
  assert.equal(r.status, 0, r.stderr)
})

// ── 總審修正 ──

test('anonymize：模型 ID 有字界且不分大小寫；正常英文不誤傷', () => {
  const r = anonymize([
    { cli: 'claude', model: 'opus', text: 'An octopus. Use this as Codex configuration.' },
    { cli: 'codex', model: 'gpt-6.1-sol', text: 'Tested on GPT-6.1-SOL. I am Codex, and I suggest Z.' }
  ], () => 0.9)
  const all = r.labeled.map(x => x.text).join('\n')
  assert.match(all, /An octopus/)
  assert.match(all, /Use this as Codex configuration/)
  assert.doesNotMatch(all, /GPT-6\.1-SOL|I am Codex/i)
})

test('buildJudgePrompt：附原題', () => {
  const p = buildJudgePrompt('成本', [{ label: 'A', text: 'x' }, { label: 'B', text: 'y' }], '選哪種佇列')
  assert.match(p, /選哪種佇列/)
})

test('流程：out-dir 在 --cwd 底下 → exit 2（出題者與評審讀得到 key）', () => {
  const s = setup()
  const r = s.run(['--rubric', s.rubric, '--cwd', s.d, '--out-dir', join(s.d, 'inside'), s.q])
  assert.equal(r.status, 2)
  assert.match(r.stderr, /--cwd/)
})

test('流程：評審空白輸出 → exit 3', () => {
  const s = setup()
  assert.equal(s.run(['--rubric', s.rubric, '--out-dir', s.out, s.q], { JUDGE_EMPTY: '1' }).status, 3)
})

test('流程：--judge-only 遇到有效方案不足 2 → exit 75，不派評審', () => {
  const s = setup()
  assert.equal(s.run(['--rubric', s.rubric, '--out-dir', s.out, s.q]).status, 0)
  spawnSync(process.execPath, ['-e', `const fs=require('fs');fs.rmSync(${JSON.stringify(join(s.out, 'proposals', 'B.md'))});fs.rmSync(${JSON.stringify(join(s.out, 'proposals', 'C.md'))});fs.rmSync(${JSON.stringify(s.mark)},{recursive:true});fs.mkdirSync(${JSON.stringify(s.mark)})`])
  const r = s.run(['--judge-only', s.out])
  assert.equal(r.status, 75)
  assert.deepEqual(readdirSync(s.mark), [])
})

test('流程：--judge-only 不採用上一輪殘留的輸出檔', () => {
  const s = setup()
  writeFileSync(join(s.d, 'judge-fail'), '')
  assert.equal(s.run(['--rubric', s.rubric, '--out-dir', s.out, s.q]).status, 3)
  spawnSync(process.execPath, ['-e', `const fs=require('fs');fs.rmSync(${JSON.stringify(join(s.d, 'judge-fail'))});fs.mkdirSync(${JSON.stringify(join(s.out, 'tmp'))},{recursive:true});fs.writeFileSync(${JSON.stringify(join(s.out, 'tmp', 'judge.out.md'))},'STALE')`])
  assert.equal(s.run(['--judge-only', s.out]).status, 0)
  assert.doesNotMatch(readFileSync(join(s.out, 'judge.md'), 'utf8'), /STALE/)
})

test('流程：相對 --cwd 不被套兩次', () => {
  const s = setup()
  spawnSync(process.execPath, ['-e', `require('fs').mkdirSync(${JSON.stringify(join(s.d, 'work', 'sub'))})`])
  const r = s.run(['--rubric', s.rubric, '--cwd', 'sub', '--out-dir', s.out, s.q])
  assert.equal(r.status, 0, r.stderr)
})

test('流程：--cwd 不存在 → exit 2，不崩潰', () => {
  const s = setup()
  const r = s.run(['--rubric', s.rubric, '--cwd', join(s.d, 'nope'), '--out-dir', s.out, s.q])
  assert.equal(r.status, 2)
})
