#!/usr/bin/env node
// 用法：node usage.mjs [--range 1d|7d|30d] [--out <dir>] [--json] [--no-open] [--now <ISO，測試用>]
// exit：0 至少一家有資料；1 四家都非 ok；2 參數錯誤
import { mkdirSync, writeFileSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { spawn } from 'node:child_process'
import { parseArgs } from 'node:util'
import { parseClaude, parseCodex, parseAgy, parsePi } from './sources.mjs'
import { aggregate, rangeWindow } from './aggregate.mjs'
import { renderHtml } from './render.mjs'

function fail(msg) { console.error(msg); process.exit(2) }

let args
try {
  ({ values: args } = parseArgs({ options: {
    range: { type: 'string', default: '7d' }, out: { type: 'string' }, json: { type: 'boolean' },
    'no-open': { type: 'boolean' }, now: { type: 'string' },
  } }))
} catch (e) { fail(e.message) }

const now = args.now ? new Date(args.now) : new Date()
if (Number.isNaN(now.getTime())) fail(`--now 不是合法時間：${args.now}`)
let w
try { w = rangeWindow(args.range, now) } catch (e) { fail(e.message) }

const home = homedir()
const results = [
  parseClaude(join(home, '.claude', 'projects'), w.prevStart),
  parseCodex(join(home, '.codex', 'sessions'), w.prevStart),
  parseAgy(join(home, '.gemini', 'antigravity-cli'), w.prevStart),
  parsePi(join(home, '.pi', 'agent', 'sessions'), w.prevStart),
]
const summary = aggregate(results, args.range, now)

const pad = n => String(n).padStart(2, '0')
const outDir = resolve(args.out ?? join(tmpdir(),
  `usage-report-${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`))
mkdirSync(outDir, { recursive: true })
const htmlPath = join(outDir, 'report.html')
const jsonPath = join(outDir, 'usage.json')
writeFileSync(htmlPath, renderHtml(summary))
writeFileSync(jsonPath, JSON.stringify(summary, null, 2))

if (args.json) console.log(JSON.stringify(summary, null, 2))
else {
  console.log(`報表：${htmlPath}`)
  for (const c of summary.clis) {
    const pct = c.prevIncomplete ? '前期資料不完整' : c.changePct === null ? '前期無使用'
      : `${c.changePct > 0 ? '+' : ''}${c.changePct}%`
    console.log(c.status === 'ok'
      ? `${c.cli}：${c.total} ${c.unit}（與前期比 ${pct}）`
      : `${c.cli}：${c.status}，${c.reason ?? ''}`)
  }
  console.log(`資料：${jsonPath}`)
}

if (!args['no-open']) {
  const [cmd, cmdArgs] = process.platform === 'darwin' ? ['open', [htmlPath]]
    : process.platform === 'win32' ? ['cmd', ['/c', 'start', '', htmlPath]] : ['xdg-open', [htmlPath]]
  const child = spawn(cmd, cmdArgs, { stdio: 'ignore', detached: true })
  child.on('error', e => console.error(`無法自動開啟報表（${e.message}），請手動開：${htmlPath}`))
  child.unref()
}

process.exitCode = summary.clis.some(c => c.status === 'ok') ? 0 : 1
