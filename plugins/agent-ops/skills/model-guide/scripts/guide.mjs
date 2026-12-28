#!/usr/bin/env node
// model-guide 的指令入口；資料都在 models.json，格式見 ../references/data-format.md
import { readFileSync, writeFileSync, mkdirSync, readdirSync, existsSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { dirname, join, resolve, basename } from 'node:path'
import { loadRouting } from '../../agent-dispatch/scripts/route.mjs'
import { collect } from './inventory.mjs'
import { check } from './check.mjs'
import { verify, applyFresh } from './routing.mjs'
import { renderHtml, diffReports } from './render.mjs'

const USAGE = `用法：
  node guide.mjs inventory --out <models.json>     列出本機各 CLI 的模型，建立資料檔
  node guide.mjs check <models.json>               驗證資料
  node guide.mjs verify <models.json>              實際呼叫每個派工建議，結果寫回資料檔
  node guide.mjs render <models.json> [--no-open]  產出同目錄的 report.html
  node guide.mjs apply <models.json> --repo <根>   再實測一次，把成功的建議寫進 plugharbor repo 的派工表
  前四個可加 --routing <routing.json>
exit：0 成功、1 驗證或執行失敗、2 參數錯誤、3 不是 plugharbor repo`

const pad = n => String(n).padStart(2, '0')
const today = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const read = f => JSON.parse(readFileSync(f, 'utf8'))
const write = (f, v) => writeFileSync(f, JSON.stringify(v, null, 2) + '\n')

function parse(argv) {
  const [cmd, ...rest] = argv, o = { cmd }
  const flags = { inventory: ['out', 'routing'], check: ['routing'], verify: ['routing'], render: ['routing', 'no-open'], apply: ['repo'] }[cmd]
  if (!flags) return null
  for (let i = 0; i < rest.length; i++) {
    const name = rest[i].startsWith('--') ? rest[i].slice(2) : null
    if (name === null) { if (o.file) return null; o.file = rest[i]; continue }
    if (!flags.includes(name)) return null
    if (name === 'no-open') { o.noOpen = true; continue }
    if (!rest[i + 1] || rest[i + 1].startsWith('--')) return null
    o[name] = rest[++i]
  }
  if (cmd === 'inventory' ? !o.out || o.file : !o.file) return null
  return cmd === 'apply' && !o.repo ? null : o
}

// 同層日期資料夾裡，比這次早的最近一份
function loadPrev(file, cur) {
  const root = dirname(dirname(resolve(file))), self = basename(dirname(resolve(file)))
  const dir = readdirSync(root).filter(d => /^\d{4}-\d{2}-\d{2}$/.test(d) && d < cur.date && d !== self && existsSync(join(root, d, 'models.json'))).sort().at(-1)
  if (!dir) return { state: 'first' }
  try {
    const report = read(join(root, dir, 'models.json'))
    if (report.schema !== 1) return { state: 'mismatch' }
    return { state: 'ok', diff: diffReports(report, cur) }
  } catch { return { state: 'unreadable' } }
}

function openFile(path) {
  const [cmd, args] = process.platform === 'darwin' ? ['open', [path]]
    : process.platform === 'win32' ? ['rundll32', ['url.dll,FileProtocolHandler', path]] : ['xdg-open', [path]]
  const child = spawn(cmd, args, { stdio: 'ignore', detached: true })
  child.on('error', e => console.error(`無法自動開啟（${e.message}），請手動開：${path}`))
  child.unref()
}

async function main(argv) {
  const o = parse(argv)
  if (!o) { console.error(USAGE); return 2 }
  if (o.cmd === 'apply') {
    let name
    try { name = read(join(o.repo, '.claude-plugin', 'marketplace.json')).name } catch { /* 不是 marketplace repo */ }
    if (name !== 'plugharbor') { console.error(`${o.repo} 不是 plugharbor repo，不改派工表`); return 3 }
    o.routing = join(o.repo, 'plugins', 'agent-ops', 'skills', 'agent-dispatch', 'references', 'routing.json')
  }
  const routing = loadRouting(o.routing)

  if (o.cmd === 'inventory') {
    if (existsSync(o.out)) { console.error(`${o.out} 已存在，不覆寫；要重查請先移走`); return 1 }
    const inventory = await collect({ routing })
    mkdirSync(dirname(resolve(o.out)), { recursive: true })
    write(o.out, { schema: 1, date: today(), inventory, models: [], recommendations: [], evaluations: [], routingNotes: [] })
    for (const [cli, i] of Object.entries(inventory)) console.log(`${cli}：${i.status === 'ok' ? `${i.models.length} 個` : `查詢失敗，${i.reason}`}`)
    return 0
  }

  const report = read(o.file)
  const errors = check(report, routing)
  if (errors.length) { console.error(`${errors.join('\n')}\n共 ${errors.length} 個問題`); return 1 }

  if (o.cmd === 'check') console.log(`✓ ${report.models.length} 個模型、${report.evaluations.length} 個派工評估通過驗證`)
  if (o.cmd === 'verify') {
    report.evaluations = await verify(report.evaluations)
    write(o.file, report)
    for (const e of report.evaluations.filter(e => e.to)) console.log(`${e.verified.ok ? '✓' : '✗'} ${e.tier}/${e.cli} ${e.to.model}／${e.to.effort}：${e.verified.detail}`)
  }
  if (o.cmd === 'render') {
    const prev = loadPrev(o.file, report), out = join(dirname(resolve(o.file)), 'report.html')
    writeFileSync(out, renderHtml(report, prev, routing))
    console.log(`報告：${out}`)
    if (!o.noOpen) openFile(out)
  }
  if (o.cmd === 'apply') {
    const { text, evaluations, applied: done } = await applyFresh(readFileSync(o.routing, 'utf8'), report.evaluations)
    write(o.file, { ...report, evaluations })
    if (done.length) writeFileSync(o.routing, text)
    for (const e of evaluations.filter(e => e.to && !e.verified?.ok)) console.log(`✗ ${e.tier}/${e.cli} 不套用：${e.verified.detail}`)
    for (const e of done) console.log(`${e.tier}/${e.cli}：${e.from.model}／${e.from.effort} → ${e.to.model}／${e.to.effort}`)
    console.log(done.length ? `已改 ${done.length} 項：${o.routing}` : '沒有要改的項目，派工表不變')
  }
  return 0
}

main(process.argv.slice(2)).then(c => { process.exitCode = c }, e => { console.error(e.message); process.exitCode = 1 })
