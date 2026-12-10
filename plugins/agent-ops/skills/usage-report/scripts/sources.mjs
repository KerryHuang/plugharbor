// 四家 agent CLI 本機紀錄 → 統一的 Record。欄位對應見 ../references/sources.md。
import { closeSync, existsSync, openSync, readdirSync, readSync, statSync } from 'node:fs'
import { basename, join } from 'node:path'

const projectOf = p => (p ? basename(String(p).replace(/[\\/]+$/, '')) || 'unknown' : 'unknown')

export function walk(root, ext, since) {
  const out = []
  const visit = dir => {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      const p = join(dir, e.name)
      if (e.isDirectory()) visit(p)
      else if (e.name.endsWith(ext)) {
        // 檔案可能剛被清掉或是斷掉的 symlink：單檔略過，不拖垮整家
        let st
        try { st = statSync(p) } catch { continue }
        if (st.isFile() && st.mtime >= since) out.push(p)
      }
    }
  }
  visit(root)
  return out.sort()
}

// 分塊讀取，避免單檔數百 MB 時整檔進記憶體；只 parse 含 match 任一關鍵字的行
export function readJsonl(file, { match = [], chunkSize = 4 << 20 } = {}) {
  const rows = []
  let skipped = 0
  const take = line => {
    if (!line.trim() || (match.length && !match.some(m => line.includes(m)))) return
    try { rows.push(JSON.parse(line)) } catch { skipped++ }
  }
  let fd
  try { fd = openSync(file, 'r') } catch { return { rows, skipped } }
  try {
    const buf = Buffer.alloc(chunkSize)
    let rest = Buffer.alloc(0)
    for (let n; (n = readSync(fd, buf, 0, chunkSize, null)) > 0;) {
      let data = Buffer.concat([rest, buf.subarray(0, n)])
      let i
      while ((i = data.indexOf(10)) !== -1) { take(data.subarray(0, i).toString('utf8')); data = data.subarray(i + 1) }
      rest = Buffer.from(data)
    }
    take(rest.toString('utf8'))
  } finally { closeSync(fd) }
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
      const { rows, skipped } = readJsonl(f, { match: ['"usage"'] })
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
          amount: breakdown.input + breakdown.output + breakdown.cacheWrite,  // cache 讀取另列、不計入主要量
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
      const { rows, skipped } = readJsonl(f, { match: ['"usage"', '"type":"session"'] })
      skippedLines += skipped
      const project = projectOf(rows.find(r => r.type === 'session')?.cwd)
      for (const r of rows) {
        const u = r?.message?.usage
        if (!u) continue
        records.push({
          cli: 'pi', ts: new Date(r.timestamp ?? r.message.timestamp), unit: 'tokens',
          amount: (u.input ?? 0) + (u.output ?? 0) + (u.cacheWrite ?? 0),  // cache 讀取另列、不計入主要量
          breakdown: { input: u.input ?? 0, output: u.output ?? 0, cacheWrite: u.cacheWrite ?? 0, cacheRead: u.cacheRead ?? 0 },
          model: r.message.model ?? 'unknown', project,
        })
      }
    }
    return { records, skippedLines }
  })
}

function findModel(v) {
  if (!v || typeof v !== 'object') return null
  if (v.provenance?.type === 'model' && v.provenance.model) return v.provenance.model
  for (const x of Object.values(v)) { const m = findModel(x); if (m) return m }
  return null
}

export function parseCodex(root, since) {
  if (!existsSync(root)) return missing('codex', 'tokens', root)
  return result('codex', 'tokens', () => {
    const records = []
    let skippedLines = 0
    for (const f of walk(root, '.jsonl', since)) {
      const { rows, skipped } = readJsonl(f, { match: ['"token_count"', '"session_meta"', '"provenance"'] })
      skippedLines += skipped
      const project = projectOf(rows.find(r => r.type === 'session_meta')?.payload?.cwd)
      let model = null
      for (const r of rows) { model = findModel(r); if (model) break }
      // total_tokens 是 session 累計值：每筆取與前一筆的差，跨區間時只算區間內增量
      let prev = 0
      for (const r of rows) {
        const total = r.type === 'event_msg' && r.payload?.type === 'token_count'
          ? r.payload.info?.total_token_usage?.total_tokens : undefined
        if (typeof total !== 'number') continue
        records.push({ cli: 'codex', ts: new Date(r.timestamp), unit: 'tokens',
          amount: Math.max(0, total - prev), model: model ?? 'unknown', project })
        prev = total
      }
    }
    return { records, skippedLines }
  })
}

// agy 時間格式：'2026-12-09 02:18:03.203739+00:00'（微秒），轉成 Date 可解析的 ISO
const agyDate = s => new Date(String(s).replace(' ', 'T').replace(/(\.\d{3})\d+/, '$1'))

export function parseAgy(root, since) {
  const file = join(root, 'conversation_summaries.db')
  if (!existsSync(file)) return missing('agy', 'steps', file)
  return result('agy', 'steps', () => {
    const sqlite = process.getBuiltinModule?.('node:sqlite')
    if (!sqlite) throw new Error(`讀 agy 需要 Node 22.13 以上（node:sqlite），目前 ${process.version}`)
    const db = new sqlite.DatabaseSync(file, { readOnly: true })
    try {
      const rows = db.prepare(
        'SELECT step_count, last_modified_time, workspace_uris FROM conversation_summaries').all()
      const records = []
      for (const r of rows) {
        const ts = agyDate(r.last_modified_time)
        if (!(ts >= since)) continue
        let path
        try { path = decodeURIComponent(String(JSON.parse(r.workspace_uris)?.[0] ?? '').replace(/^file:\/\//, '')) }
        catch { path = undefined }
        records.push({ cli: 'agy', ts, unit: 'steps', amount: Number(r.step_count) || 0,
          model: 'unknown', project: projectOf(path) })
      }
      return { records, skippedLines: 0 }
    } finally { db.close() }
  })
}
