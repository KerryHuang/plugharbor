#!/usr/bin/env node
// 競合：同一題派給不同模型家族各自出方案（互不可見），匿名後交新的 agent 照評分標準評比，結果交使用者拍板。
// 全程唯讀：出題與評審都經 ask.mjs（它會加唯讀指示）；本腳本只寫 --out-dir。
import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { isAbsolute, join, relative, resolve } from 'node:path'
import { randomUUID } from 'node:crypto'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { statePath as meshStatePath } from '../../agent-mesh-check/scripts/mesh.mjs'
import { candidates, loadRouting, readMesh, readState, statePath } from './route.mjs'

const NAMES = 'claude|codex|gemini|gpt|chatgpt|pi|antigravity|agy'
// 只清自我指涉句與實際模型 ID：題目常正常提到 Claude Code、codex 等名稱，清裸名會弄壞正文
const SELF_REFS = [
  new RegExp(`\\b(?:i am|i'm)\\s+(?:an?\\s+)?(?:${NAMES})\\b`, 'gi'),
  new RegExp(`\\bas\\s+(?:an?\\s+)?(?:${NAMES})\\b(?=\\s*[,，])`, 'gi'),  // 只認「As Codex, …」；「as Codex configuration」是正文
  new RegExp(`我是\\s*(?:${NAMES})[A-Za-z0-9._-]*`, 'gi')
]
const escapeRegExp = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

export function pickProposers({ n = 3, routing, ...ctx }) {
  const seen = new Set(), out = []
  for (const c of candidates({ tier: 'top', routing, ...ctx })) {
    const fam = routing.family[c.cli]
    if (seen.has(fam)) continue
    seen.add(fam); out.push(c)
    if (out.length >= n) break
  }
  return out
}

export function pickJudge({ proposers, routing, ...ctx }) {
  const pool = candidates({ tier: 'top', routing, ...ctx })
  const famOf = cli => routing.family[cli]
  const used = new Set(proposers.map(p => famOf(p.cli)))
  const j = pool.find(c => !used.has(famOf(c.cli))) ?? pool[0]
  if (!j) return null
  const same = proposers.find(p => famOf(p.cli) === famOf(j.cli))
  return { ...j, sameFamilyAs: same?.cli ?? null }
}

export function anonymize(proposals, rng = Math.random) {
  const order = [...proposals]
  for (let i = order.length - 1; i > 0; i--) {
    const k = Math.floor(rng() * (i + 1));
    [order[i], order[k]] = [order[k], order[i]]
  }
  const models = proposals.map(p => p.model).filter(Boolean).map(escapeRegExp)
  const patterns = [...SELF_REFS, ...(models.length ? [new RegExp(`(?<![\\w.-])(?:${models.join('|')})(?![\\w-]|\\.\\w)`, 'gi')] : [])]  // 字界：opus 不吃 octopus
  const key = {}
  const labeled = order.map((p, i) => {
    const label = String.fromCharCode(65 + i)
    key[label] = { cli: p.cli, model: p.model ?? null }
    const text = patterns.reduce((t, re) => t.replace(re, '[已匿名]'), p.text)
    return { label, text }
  })
  return { labeled, key }
}

export function buildProposerPrompt(question, rubric) {
  return `# 題目

${question}

# 評分標準（你的方案會照這些標準和其他方案比較）

${rubric}

# 交付

寫出一份完整、可獨立執行的方案：做法、理由、取捨、風險與回退方式。
不要提及你是哪個模型或工具。
方案最後加「## 參考檔案」一節，列出你讀過並據以判斷的檔案路徑；沒讀檔就寫「無」。`
}

export function buildJudgePrompt(rubric, labeled, question = '') {
  const body = labeled.map(({ label, text }) => `## 方案 ${label}\n\n${text}`).join('\n\n')
  return `你是評審。以下幾份方案針對同一題各自獨立寫成，作者匿名。只照評分標準評比，不要猜作者。
${question ? `\n# 題目\n\n${question}\n` : ''}
# 評分標準

${rubric}

# 方案

${body}

# 輸出格式

1. **逐條評分**：每條標準一張表，逐案給分（1–5）與一句理由。
2. **排序**：由佳到差，各附一句總評。
3. **致命缺陷**：每案若有會讓它不可行的問題，列出；沒有寫「無」。
4. **可合併的優點**：別案值得借來的做法。

最後只能寫「建議採用：方案 X（理由）」，不要替使用者做決定；拍板由使用者做。`
}

// ── 流程 ──

const ASK = fileURLToPath(new URL('./ask.mjs', import.meta.url))
const usage = `用法：node ensemble.mjs --rubric <評分標準檔> [--n 3] [--timeout 900] [--cwd <目錄>] [--out-dir <目錄>] [--state <檔>] [--mesh <檔>] <題目檔>
      node ensemble.mjs --judge-only <out-dir> [--timeout 900] [--cwd <目錄>] [--state <檔>] [--mesh <檔>]
exit：0 完成；75 可用家族或有效方案不足 2；3 評審失敗（方案保留，可 --judge-only 重跑）；2 用法錯誤`

// 子程序跑 ask.mjs --to；內容優先讀 codex 的 .answer.md，其次 --out 全文（長輸出），最後 stdout 去掉第一行 [ask]
function askTo(c, promptFile, outFile, o) {
  const args = [ASK, '--to', c.cli, '--timeout', String(o.timeout), '--cwd', o.cwd, '--out', outFile, '--state', o.stateFile, '--mesh', o.meshFile]
  if (c.model) args.push('--model', c.model)
  if (c.effort) args.push('--effort', c.effort)
  args.push(promptFile)
  return new Promise(resolve => {
    const p = spawn(process.execPath, args, { cwd: o.cwd, stdio: ['ignore', 'pipe', 'pipe'] })
    p.on('error', e => resolve({ ok: false, code: -1, err: e.message }))
    let out = '', err = ''
    p.stdout.on('data', d => { out += d }); p.stderr.on('data', d => { err += d })
    p.on('close', code => {
      if (code !== 0) return resolve({ ok: false, code, err: (err || out).trim().slice(-500) })
      const ans = outFile.replace(/(\.out)?\.md$/, '') + '.answer.md'
      const text = existsSync(ans) ? readFileSync(ans, 'utf8')
        : existsSync(outFile) ? readFileSync(outFile, 'utf8')
        : out.replace(/^\[ask\][^\n]*\n/, '')
      resolve({ ok: true, text: text.trim() })
    })
  })
}

async function judge(dir, o, ctx, exclude = []) {
  const key = JSON.parse(readFileSync(join(dir, 'key.json'), 'utf8'))
  const rubric = readFileSync(join(dir, 'rubric.md'), 'utf8')
  const labeled = Object.keys(key).sort()
    .filter(label => existsSync(join(dir, 'proposals', `${label}.md`)))
    .map(label => ({ label, text: readFileSync(join(dir, 'proposals', `${label}.md`), 'utf8') }))
    .filter(x => x.text.trim())
  if (labeled.length < 2) { console.error(`[ensemble] 有效方案不足 2（${dir}/proposals），不派評審`); return 75 }
  const qf = join(dir, 'question.md'), question = existsSync(qf) ? readFileSync(qf, 'utf8') : ''
  // 出題時可能剛被封鎖（額度用盡）：重讀狀態再挑評審
  ctx = { ...ctx, state: readState(o.stateFile), available: readMesh(o.meshFile) }
  const absent = join(dir, 'absent.json')
  if (existsSync(absent)) exclude = [...exclude, ...JSON.parse(readFileSync(absent, 'utf8'))]
  const j = pickJudge({ proposers: Object.values(key), ...ctx, exclude })  // 出題失敗的（多半登入失效或沒額度）不當評審
  if (!j) { console.error('[ensemble] 沒有可用的評審候選；方案已保留，稍後用 --judge-only 重跑'); return 3 }
  const tmp = join(dir, 'tmp'); mkdirSync(tmp, { recursive: true })
  const pf = join(tmp, 'judge.prompt.md'); writeFileSync(pf, buildJudgePrompt(rubric, labeled, question))
  const r = await askTo(j, pf, join(tmp, `judge-${randomUUID()}.out.md`), o)  // 唯一檔名：不採用上一輪殘留
  if (!r.ok || !r.text) {
    console.error(`[ensemble] 評審 ${j.cli} 失敗（${r.ok ? '空白輸出' : `exit ${r.code}`}）：${r.err ?? ''}\n方案已保留，可用 --judge-only ${dir} 重跑`)
    return 3
  }
  writeFileSync(join(dir, 'judge.md'), r.text + '\n')
  const reveal = Object.entries(key).map(([l, k]) => `| 方案 ${l} | ${k.cli} | ${k.model ?? '預設'} |`).join('\n')
  const note = j.sameFamilyAs ? `\n⚠️ 評審 ${j.cli} 與出題者 ${j.sameFamilyAs} 同家族，評比可能偏向該方案。\n` : ''
  writeFileSync(join(dir, 'summary.md'),
    `# 競合結果\n\n${r.text}\n\n## 揭曉\n\n| 方案 | CLI | 模型 |\n|---|---|---|\n${reveal}\n\n評審：${j.cli}（${j.model ?? '預設'}）\n${note}`)
  rmSync(tmp, { recursive: true, force: true })
  return 0
}

export async function main(argv) {
  const o = { n: 3, timeout: 900, cwd: process.cwd() }
  let file = null
  const keys = { '--rubric': 'rubric', '--n': 'n', '--timeout': 'timeout', '--cwd': 'cwd', '--out-dir': 'outDir', '--state': 'state', '--mesh': 'mesh', '--judge-only': 'judgeOnly' }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--help' || a === '-h') { console.log(usage); return 0 }
    if (keys[a]) {
      if (!argv[i + 1] || argv[i + 1].startsWith('--')) { console.error(usage); return 2 }
      o[keys[a]] = argv[++i]
    } else if (!file) file = a
    else { console.error(usage); return 2 }
  }
  o.n = Number(o.n); o.timeout = Number(o.timeout)
  if (!(o.judgeOnly || (file && o.rubric)) || !(o.n >= 2) || !(o.timeout > 0)) { console.error(usage); return 2 }
  o.cwd = resolve(o.cwd)
  if (!existsSync(o.cwd)) { console.error(`--cwd 不存在：${o.cwd}`); return 2 }
  o.stateFile = resolve(o.state ?? statePath())
  o.meshFile = resolve(o.mesh ?? meshStatePath(process.env))
  // out-dir 在 --cwd 底下時，出題者與評審（可讀 --cwd）讀得到 key.json 與他人原稿
  const inCwd = d => { const r = relative(o.cwd, d); return !r || (!r.startsWith('..') && !isAbsolute(r)) }
  const outDir = resolve(o.judgeOnly ?? o.outDir ?? `${file}.ensemble`)
  if (inCwd(outDir)) { console.error(`輸出目錄 ${outDir} 在 --cwd（${o.cwd}）底下，出題者與評審讀得到答案對照；用 --out-dir 指到 --cwd 外面`); return 2 }
  const ctx = { routing: loadRouting(), state: readState(o.stateFile), available: readMesh(o.meshFile) }

  if (o.judgeOnly) return judge(outDir, o, ctx)

  let question, rubric
  try { question = readFileSync(file, 'utf8'); rubric = readFileSync(o.rubric, 'utf8') }
  catch (e) { console.error(`讀不到題目或評分標準：${e.message}`); return 2 }
  const proposers = pickProposers({ n: o.n, ...ctx })
  if (proposers.length < 2) {
    console.error(`[ensemble] 可用家族不足 2（目前可用：${proposers.map(p => `${ctx.routing.family[p.cli]}／${p.cli}`).join('、') || '無'}），競合不成立；改用雙顧問或單一短問答`)
    return 75
  }
  const dir = outDir
  const tmp = join(dir, 'tmp')
  mkdirSync(join(dir, 'proposals'), { recursive: true }); mkdirSync(tmp, { recursive: true })
  writeFileSync(join(dir, 'rubric.md'), rubric); writeFileSync(join(dir, 'question.md'), question)
  const pf = join(tmp, 'proposer.prompt.md'); writeFileSync(pf, buildProposerPrompt(question, rubric))
  // 一家失敗就缺席、不改派：改派會落到已出題的家族，打破獨立性
  const results = await Promise.all(proposers.map(c => askTo(c, pf, join(tmp, `${c.cli}-${randomUUID()}.out.md`), o)))
  rmSync(tmp, { recursive: true, force: true })  // 具名原稿讀完就刪，評審看不到
  const got = [], missing = [], failed = []
  results.forEach((r, i) => {
    if (r.ok && r.text) return got.push({ ...proposers[i], text: r.text })
    failed.push(proposers[i].cli); missing.push(`${proposers[i].cli}（${r.ok ? '空白輸出' : `exit ${r.code}`}）`)
  })
  const { labeled, key } = anonymize(got)
  for (const { label, text } of labeled) writeFileSync(join(dir, 'proposals', `${label}.md`), text + '\n')
  writeFileSync(join(dir, 'key.json'), JSON.stringify(key, null, 2))
  writeFileSync(join(dir, 'absent.json'), JSON.stringify(failed))  // --judge-only 重跑時也要排除
  if (got.length < 2) {
    console.error(`[ensemble] 有效方案不足 2（缺席：${missing.join('、')}），競合不成立；已收到的方案在 ${dir}/proposals`)
    return 75
  }
  const code = await judge(dir, o, ctx, failed)
  if (code === 0) console.log(`summary：${join(dir, 'summary.md')}`)
  console.log(`出題者：${got.map(g => g.cli).join('、')}`)
  console.log(`缺席：${missing.length ? missing.join('、') : '無'}`)
  return code
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).then(code => { process.exitCode = code })
}
