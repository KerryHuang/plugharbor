// SourceResult[] → Summary：依區間切窗、本機時區分桶、排名、與前一個同長區間比較。
const DAYS = { '1d': 1, '7d': 7, '30d': 30 }
const TOP_N = 5
const pad = n => String(n).padStart(2, '0')

export function rangeWindow(range, now) {
  const days = DAYS[range]
  if (!days) throw new Error(`區間只接受 ${Object.keys(DAYS).join('、')}：${range}`)
  const len = days * 864e5
  const end = new Date(now)
  const start = new Date(end - len)
  return { start, end, prevStart: new Date(start - len), prevEnd: start, bucket: days === 1 ? 'hour' : 'day' }
}

// 本機時間的桶鍵
function bucketKey(d, bucket) {
  const day = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  return bucket === 'hour' ? `${day} ${pad(d.getHours())}` : day
}

function allKeys(w) {
  const keys = []
  const d = new Date(w.start)
  if (w.bucket === 'hour') d.setMinutes(0, 0, 0)
  else d.setHours(0, 0, 0, 0)
  while (d < w.end) {
    keys.push(bucketKey(d, w.bucket))
    if (w.bucket === 'hour') d.setHours(d.getHours() + 1)
    else d.setDate(d.getDate() + 1)
  }
  return keys
}

function top(records, field) {
  const m = new Map()
  for (const r of records) m.set(r[field], (m.get(r[field]) ?? 0) + r.amount)
  return [...m].filter(([, amount]) => amount > 0).map(([name, amount]) => ({ name, amount }))
    .sort((a, b) => b.amount - a.amount || a.name.localeCompare(b.name)).slice(0, TOP_N)
}

const round1 = x => Math.round(x * 10) / 10

export function aggregate(results, range, now) {
  const w = rangeWindow(range, now)
  const keys = allKeys(w)
  const clis = results.map(r => {
    const cur = r.records.filter(x => x.ts >= w.start && x.ts < w.end)
    const prev = r.records.filter(x => x.ts >= w.prevStart && x.ts < w.prevEnd)
    const total = cur.reduce((a, x) => a + x.amount, 0)
    const prevTotal = prev.reduce((a, x) => a + x.amount, 0)
    // 前期有量、但讀到的最舊紀錄明顯晚於前期起點＝前期只剩一部分（如 Claude Code 預設只留 30 天），不給增減
    const oldest = r.records.reduce((m, x) => Math.min(m, x.ts.getTime()), Infinity)
    const prevIncomplete = prevTotal > 0 && oldest > w.prevStart.getTime() + Math.max(864e5, (w.end - w.start) * 0.1)
    const byKey = new Map(keys.map(k => [k, 0]))
    for (const x of cur) {
      const k = bucketKey(x.ts, w.bucket)
      byKey.set(k, (byKey.get(k) ?? 0) + x.amount)
    }
    let breakdown
    if (cur.some(x => x.breakdown)) {
      breakdown = { input: 0, output: 0, cacheWrite: 0, cacheRead: 0 }
      for (const x of cur) for (const k in breakdown) breakdown[k] += x.breakdown?.[k] ?? 0
    }
    return {
      cli: r.cli, status: r.status, ...(r.reason ? { reason: r.reason } : {}), unit: r.unit,
      total, count: cur.length, prevTotal, prevIncomplete,
      changePct: prevTotal === 0 || prevIncomplete ? null : round1((total - prevTotal) / prevTotal * 100),
      ...(breakdown ? { breakdown } : {}), skippedLines: r.skippedLines,
      series: [...byKey].map(([key, amount]) => ({ key, amount })),
      topProjects: top(cur, 'project'), topModels: top(cur, 'model'),
    }
  })
  const tok = clis.filter(c => c.status === 'ok' && c.unit === 'tokens' && c.total > 0)
  const sum = tok.reduce((a, c) => a + c.total, 0)
  return {
    range, generatedAt: new Date(now).toISOString(),
    window: Object.fromEntries(['start', 'end', 'prevStart', 'prevEnd'].map(k => [k, w[k].toISOString()])),
    bucket: w.bucket, clis,
    tokenShare: tok.map(c => ({ cli: c.cli, pct: round1(c.total / sum * 100) })),
  }
}
