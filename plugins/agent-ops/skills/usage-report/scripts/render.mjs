// Summary → 自足 HTML（內嵌 SVG、無外部資源）。配色照 dataviz 預設色盤，每家固定一個色槽。
const NAMES = { claude: 'Claude Code', codex: 'Codex', pi: 'pi', agy: 'Antigravity (agy)' }
const SLOT = { claude: 1, codex: 2, pi: 3, agy: 4 }
const RANGE_LABEL = { '1d': '近 1 天', '7d': '近 7 天', '30d': '近 30 天' }
const LIMITS = {
  claude: 'tokens = input + output + cache 寫入；cache 讀取對額度消耗低，另列不計入。',
  codex: '只有總 token（含 cache），沒有 input／output 拆分，無法扣除 cache 讀取。',
  pi: 'tokens = input + output + cache 寫入，cache 讀取另列；經 claude-bridge 跑 Claude 模型時算在 Claude 訂閱額度。',
  agy: '沒有 token 數，以對話 step 數計；整段對話算在最後修改那天。',
}

export const escapeHtml = s => String(s).replace(/[&<>"']/g,
  c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])

function fmt(n) {
  const a = Math.abs(n)
  if (a >= 1e9) return `${(n / 1e9).toFixed(1)}B`
  if (a >= 1e6) return `${(n / 1e6).toFixed(1)}M`
  if (a >= 1e3) return `${(n / 1e3).toFixed(1)}K`
  return String(Math.round(n))
}
const unitLabel = u => (u === 'steps' ? 'steps' : 'tokens')
const color = cli => `var(--series-${SLOT[cli] ?? 1})`
const change = c => (c.prevIncomplete ? '—（前期資料不完整）' : c.changePct === null ? '—（前期無使用）'
  : `${c.changePct > 0 ? '+' : ''}${c.changePct}%`)

function tile(c) {
  const body = c.status === 'ok'
    ? `<div class="big">${fmt(c.total)} <small>${unitLabel(c.unit)}</small></div>
       <div class="sub">與前期比：${change(c)}</div>${c.unit === 'steps' ? `<div class="sub">${c.count} 段對話</div>` : ''}${
         c.breakdown?.cacheRead ? `<div class="sub">另有 cache 讀取 ${fmt(c.breakdown.cacheRead)}</div>`
         : c.cli === 'codex' ? '<div class="sub">含 cache，無法拆分</div>' : ''}`
    : `<div class="big muted">${c.status === 'missing' ? '無資料' : '解析失敗'}</div>`
  return `<div class="tile"><div class="name"><i style="background:${color(c.cli)}"></i>${NAMES[c.cli] ?? escapeHtml(c.cli)}</div>${body}</div>`
}

function shareBar(share) {
  if (!share.length) return '<p class="muted">本期無使用</p>'
  const W = 720, H = 28, GAP = 2
  let x = 0
  const segs = share.map(s => {
    const w = Math.max(0, (W - GAP * (share.length - 1)) * s.pct / 100)
    const r = `<rect x="${x.toFixed(1)}" y="0" width="${w.toFixed(1)}" height="${H}" rx="4" fill="${color(s.cli)}"><title>${NAMES[s.cli]}：${s.pct}%</title></rect>`
    x += w + GAP
    return r
  }).join('')
  const legend = share.map(s =>
    `<span><i style="background:${color(s.cli)}"></i>${NAMES[s.cli]} ${s.pct}%</span>`).join('')
  return `<svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label="token 佔比">${segs}</svg><div class="legend">${legend}</div>`
}

function lineChart(clis, bucket) {
  const keys = clis[0]?.series.map(p => p.key) ?? []
  const max = Math.max(0, ...clis.flatMap(c => c.series.map(p => p.amount)))
  if (!keys.length || max === 0) return '<p class="muted">本期無使用</p>'
  const W = 720, H = 220, L = 56, R = 28, T = 12, B = 28
  const xs = i => L + (keys.length === 1 ? 0 : i * (W - L - R) / (keys.length - 1))
  const ys = v => T + (H - T - B) * (1 - v / max)
  const label = k => (bucket === 'hour' ? k.slice(11) + '時' : k.slice(5))
  const grid = [0, max / 2, max].map(v =>
    `<line x1="${L}" x2="${W - R}" y1="${ys(v)}" y2="${ys(v)}" class="grid"/><text x="${L - 6}" y="${ys(v) + 4}" text-anchor="end" class="axis">${fmt(v)}</text>`).join('')
  const xl = [...new Set([0, Math.floor((keys.length - 1) / 2), keys.length - 1])].map(i =>
    `<text x="${xs(i)}" y="${H - 8}" text-anchor="middle" class="axis">${label(keys[i])}</text>`).join('')
  const lines = clis.map(c => {
    const pts = c.series.map((p, i) => `${xs(i).toFixed(1)},${ys(p.amount).toFixed(1)}`).join(' ')
    const dots = c.series.map((p, i) =>
      `<circle cx="${xs(i).toFixed(1)}" cy="${ys(p.amount).toFixed(1)}" r="4" fill="${color(c.cli)}" stroke="var(--surface-1)" stroke-width="2"><title>${NAMES[c.cli]} ${escapeHtml(p.key)}：${fmt(p.amount)} ${unitLabel(c.unit)}</title></circle>`).join('')
    return `<polyline points="${pts}" fill="none" stroke="${color(c.cli)}" stroke-width="2"/>${dots}`
  }).join('')
  const legend = clis.length > 1 ? `<div class="legend">${clis.map(c =>
    `<span><i style="background:${color(c.cli)}"></i>${NAMES[c.cli]}</span>`).join('')}</div>` : ''
  return `<svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label="用量趨勢">${grid}${xl}${lines}</svg>${legend}`
}

function topTable(c) {
  if (c.status !== 'ok' || c.total === 0) return ''
  const rows = (list, head) => `<table><thead><tr><th>${head}</th><th>${unitLabel(c.unit)}</th></tr></thead><tbody>${
    list.map(x => `<tr><td>${escapeHtml(x.name)}</td><td class="num">${fmt(x.amount)}</td></tr>`).join('')}</tbody></table>`
  const models = c.topModels.some(m => m.name !== 'unknown') ? rows(c.topModels, '模型') : ''
  return `<div class="card"><h3>${NAMES[c.cli]}</h3><div class="tables">${rows(c.topProjects, '專案')}${models}</div></div>`
}

function notes(c) {
  const status = c.status === 'ok' ? '' : `<b>${c.status === 'missing' ? '無資料' : '解析失敗'}：</b>${escapeHtml(c.reason ?? '')} `
  const skipped = c.skippedLines ? ` 略過 ${c.skippedLines} 行無法解析的紀錄。` : ''
  return `<li><b>${NAMES[c.cli]}</b>（${unitLabel(c.unit)}）：${status}${LIMITS[c.cli] ?? ''}${skipped}</li>`
}

function seriesTable(clis) {
  const keys = clis[0]?.series.map(p => p.key) ?? []
  return `<details><summary>表格檢視</summary><table><thead><tr><th>時間</th>${clis.map(c => `<th>${NAMES[c.cli]}（${unitLabel(c.unit)}）</th>`).join('')}</tr></thead><tbody>${
    keys.map((k, i) => `<tr><td>${escapeHtml(k)}</td>${clis.map(c => `<td class="num">${fmt(c.series[i]?.amount ?? 0)}</td>`).join('')}</tr>`).join('')}</tbody></table></details>`
}

const CSS = `
.viz-root{color-scheme:light;--surface-1:#fff;--surface-2:#f6f6f6;--text-primary:#191919;--text-secondary:#666;--grid:#e5e5e5;
--series-1:#257de0;--series-2:#f47230;--series-3:#00b894;--series-4:#f2a600}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;--surface-2:#222;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333;
--series-1:#338ced;--series-2:#e76624;--series-3:#00a888;--series-4:#d28e05}}
body{margin:0}.viz-root{background:var(--surface-1);color:var(--text-primary);font:14px/1.5 system-ui,-apple-system,"PingFang TC","Microsoft JhengHei",sans-serif;min-height:100vh;padding:24px}
main{max-width:760px;margin:0 auto}h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 8px}h3{font-size:14px;margin:0 0 8px}
.muted,.sub,small,.axis{color:var(--text-secondary)}.axis{fill:var(--text-secondary);font-size:11px}.grid{stroke:var(--grid)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}.tile,.card{background:var(--surface-2);border-radius:8px;padding:12px}
.big{font-size:22px;font-weight:600}.name i,.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}
.legend{display:flex;gap:16px;flex-wrap:wrap;margin-top:6px;font-size:13px}.chart{width:100%;height:auto;display:block}
.tables{display:flex;gap:16px;flex-wrap:wrap}table{border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:2px 10px 2px 0}.num{text-align:right;font-variant-numeric:tabular-nums}
.cards{display:grid;gap:12px}details{margin-top:8px}ul{padding-left:20px}`

export function renderHtml(s) {
  const ok = s.clis.filter(c => c.status === 'ok')
  const tok = ok.filter(c => c.unit === 'tokens')
  const steps = ok.filter(c => c.unit === 'steps')
  const day = iso => new Date(iso).toLocaleString('zh-TW', { hour12: false })
  const title = `Agent CLI 用量（${RANGE_LABEL[s.range] ?? escapeHtml(s.range)}）`
  return `<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title}</title><style>${CSS}</style></head>
<body><div class="viz-root"><main>
<h1>${title}</h1>
<p class="muted">${day(s.window.start)} ～ ${day(s.window.end)}；前期 ${day(s.window.prevStart)} 起。產生於 ${day(s.generatedAt)}。</p>
<div class="tiles">${s.clis.map(tile).join('')}</div>
<h2>token 佔比（只比有 token 數的 CLI）</h2>${shareBar(s.tokenShare)}
<h2>每${s.bucket === 'hour' ? '小時' : '日'} token 用量</h2>${lineChart(tok, s.bucket)}${tok.length ? seriesTable(tok) : ''}
${steps.length ? `<h2>每${s.bucket === 'hour' ? '小時' : '日'} step 數（agy）</h2>${lineChart(steps, s.bucket)}` : ''}
<h2>專案與模型前 5 名</h2><div class="cards">${s.clis.map(topTable).join('') || '<p class="muted">本期無使用</p>'}</div>
<h2>資料說明</h2><ul>${s.clis.map(notes).join('')}</ul>
</main></div></body></html>`
}
