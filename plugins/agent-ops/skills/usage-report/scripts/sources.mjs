// 四家 agent CLI 本機紀錄 → 統一的 Record。欄位對應見 ../references/sources.md。
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { basename, join } from 'node:path'

const projectOf = p => (p ? basename(String(p).replace(/[\\/]+$/, '')) || 'unknown' : 'unknown')

export function walk(root, ext, since) {
  const out = []
  const visit = dir => {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      const p = join(dir, e.name)
      if (e.isDirectory()) visit(p)
      else if (e.name.endsWith(ext) && statSync(p).mtime >= since) out.push(p)
    }
  }
  visit(root)
  return out.sort()
}

export function readJsonl(file) {
  const rows = []
  let skipped = 0
  for (const line of readFileSync(file, 'utf8').split('\n')) {
    if (!line.trim()) continue
    try { rows.push(JSON.parse(line)) } catch { skipped++ }
  }
  return { rows, skipped }
}

function result(cli, unit, fn) {
  try { return { cli, status: 'ok', unit, ...fn() } }
  catch (e) { return { cli, status: 'error', unit, reason: e.message, records: [], skippedLines: 0 } }
}

const missing = (cli, unit, root) =>
  ({ cli, status: 'missing', unit, reason: `找不到 ${root}`, records: [], skippedLines: 0 })

export function parseClaude(root, since) {
  if (!existsSync(root)) return missing('claude', 'tokens', root)
  return result('claude', 'tokens', () => {
    const byId = new Map()
    let skippedLines = 0
    for (const f of walk(root, '.jsonl', since)) {
      const { rows, skipped } = readJsonl(f)
      skippedLines += skipped
      for (const r of rows) {
        const u = r?.message?.usage
        if (r.type !== 'assistant' || !u) continue
        const breakdown = {
          input: u.input_tokens ?? 0, output: u.output_tokens ?? 0,
          cacheWrite: u.cache_creation_input_tokens ?? 0, cacheRead: u.cache_read_input_tokens ?? 0,
        }
        // 串流時同一則訊息會寫多行，以 message.id 去重、保留最後一行
        byId.set(r.message.id ?? `${f}:${byId.size}`, {
          cli: 'claude', ts: new Date(r.timestamp), unit: 'tokens',
          amount: breakdown.input + breakdown.output + breakdown.cacheWrite + breakdown.cacheRead,
          breakdown, model: r.message.model ?? 'unknown', project: projectOf(r.cwd),
        })
      }
    }
    return { records: [...byId.values()], skippedLines }
  })
}

export function parsePi(root, since) {
  if (!existsSync(root)) return missing('pi', 'tokens', root)
  return result('pi', 'tokens', () => {
    const records = []
    let skippedLines = 0
    for (const f of walk(root, '.jsonl', since)) {
      const { rows, skipped } = readJsonl(f)
      skippedLines += skipped
      const project = projectOf(rows.find(r => r.type === 'session')?.cwd)
      for (const r of rows) {
        const u = r?.message?.usage
        if (!u) continue
        records.push({
          cli: 'pi', ts: new Date(r.timestamp ?? r.message.timestamp), unit: 'tokens',
          amount: u.totalTokens ?? 0,
          breakdown: { input: u.input ?? 0, output: u.output ?? 0, cacheWrite: u.cacheWrite ?? 0, cacheRead: u.cacheRead ?? 0 },
          model: r.message.model ?? 'unknown', project,
        })
      }
    }
    return { records, skippedLines }
  })
}
