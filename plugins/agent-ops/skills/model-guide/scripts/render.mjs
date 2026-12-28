// models.json → 自足 HTML（無外部資源）。配色沿用 usage-report。
import { escapeHtml as esc } from '../../usage-report/scripts/render.mjs'
import { wasVerified } from './check.mjs'

const STATUS = { active: '現役', preview: '預覽', deprecated: '已棄用' }
const TIER = { top: 'top（規劃、架構、重要審查）', standard: 'standard（實作、研究、除錯）', cheap: 'cheap（文件、格式、機械性）' }
const DIFF_FIELDS = ['status', 'context', 'maxOutput', 'efforts', 'priceIn', 'priceOut']
const FIELD = { status: '狀態', context: 'context', maxOutput: '輸出上限', efforts: '思考等級', priceIn: '輸入價', priceOut: '輸出價', released: '發布日' }

const tokens = n => n == null ? '—' : n >= 1e6 ? `${+(n / 1e6).toFixed(2)}M` : `${Math.round(n / 1000)}K`
const usd = n => n == null ? '—' : `$${n < 1 ? n.toFixed(2) : +n.toFixed(2)}`
const link = (url, text) => /^https:\/\//.test(url ?? '') ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>` : esc(text)
const list = a => a?.length ? `<ul>${a.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '—'
const tag = (text, kind = '') => `<span class="tag ${kind}">${esc(text)}</span>`
const table = (head, rows) => `<div class="scroll"><table><thead><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`
const show = v => Array.isArray(v) ? v.join('、') || '無' : v ?? '—'

export function diffReports(prev, cur) {
  const before = new Map(prev.models.map(m => [m.id, m])), after = new Set(cur.models.map(m => m.id))
  return {
    added: cur.models.filter(m => !before.has(m.id)).map(m => m.id),
    removed: prev.models.filter(m => !after.has(m.id)).map(m => m.id),
    changed: cur.models.filter(m => before.has(m.id)).flatMap(m => DIFF_FIELDS
      .filter(f => JSON.stringify(before.get(m.id)[f] ?? null) !== JSON.stringify(m[f] ?? null))
      .map(field => ({ id: m.id, field, from: before.get(m.id)[field] ?? null, to: m[field] ?? null }))),
  }
}

function localClis(report, m) {
  return Object.entries(report.inventory).filter(([, inv]) => inv.status === 'ok' && inv.models.some(x => x.canonical === m.id && !x.hidden)).map(([cli]) => cli)
}
// 有 CLI 查詢失敗時，找不到不代表不能用
const localState = (report, clis) => clis.length ? 'yes' : Object.values(report.inventory).some(i => i.status !== 'ok') ? 'unknown' : 'no'

function modelRow(report, m) {
  const clis = localClis(report, m)
  const bench = m.benchmarks?.length ? `<details><summary>評測 ${m.benchmarks.length} 筆</summary><ul>${m.benchmarks.map(b =>
    `<li>${link(b.source, b.name)}：${esc(b.score)}<br><small>${esc(b.by)}</small></li>`).join('')}</ul></details>` : ''
  return `<tr data-id="${esc(m.id)}" data-vendor="${esc(m.vendor)}" data-status="${esc(m.status)}" data-local="${localState(report, clis)}">
<td class="model"><b>${esc(m.name)}</b><br><code>${esc(m.id)}</code><br><small>${esc(m.vendor)}・${esc(m.released ?? '發布日不明')}</small><br>${tag(STATUS[m.status] ?? m.status, m.status)}${clis.map(c => tag(c, 'local')).join('')}</td>
<td class="num">${usd(m.priceIn)}<br>${usd(m.priceOut)}</td><td class="num">${tokens(m.context)}<br>${tokens(m.maxOutput)}</td>
<td>${m.efforts ? esc(show(m.efforts)) : '—'}</td>
<td class="wide">${esc(m.positioning ?? '')}${bench}</td><td class="wide">${list(m.goodFor)}</td><td class="wide">${list(m.avoidFor)}</td>
<td>${link(m.sources?.spec, '規格')}<br>${link(m.sources?.price, '價格')}</td></tr>`
}
const MODEL_HEAD = ['模型', '輸入／輸出<br><small>USD／百萬 token</small>', 'context／<br>輸出上限', '思考等級', '定位', '適合', '不適合', '來源']

function routingSection(report, routing) {
  const row = e => {
    const state = !e.to ? tag('維持') : wasVerified(e) ? tag('已實測', 'ok') : tag('未驗證', 'warn')
    const why = e.to && !wasVerified(e) ? `<br><small>${esc(e.verified?.detail ?? '尚未實測')}，不套用</small>` : ''
    const name = x => `<code>${esc(x.model)}</code>／${esc(x.effort)}`
    return `<tr><td>${esc(e.cli)}</td><td>${name(e.from)}</td><td>${e.to ? name(e.to) : '—'}</td><td>${state}${why}</td><td class="wide">${esc(e.why)}</td><td class="wide">${esc(e.risk || '—')}</td></tr>`
  }
  const tiers = Object.keys(routing.tiers).map(t => `<h3>${esc(TIER[t] ?? t)}</h3>${
    table(['CLI', '現在', '建議', '狀態', '理由', '風險'], report.evaluations.filter(e => e.tier === t).map(row))}`).join('')
  return `<section id="routing"><h2>派工表：現在與建議</h2>${tiers}${report.routingNotes?.length ? `<h3>另外要注意</h3>${list(report.routingNotes)}` : ''}</section>`
}

function inventorySection(report) {
  const block = ([cli, inv]) => `<details${inv.status === 'ok' ? '' : ' open'}><summary><b>${esc(cli)}</b>：${
    inv.status === 'ok' ? `${inv.models.length} 個` : `查詢失敗（${esc(inv.reason)}）`}</summary><ul class="ids">${inv.models.map(m =>
    `<li><code>${esc(m.id)}</code>${m.hidden ? ' 隱藏' : ''}${m.alias ? ` 別名${m.canonical !== m.id ? `，指向 ${esc(m.canonical)}` : ''}` : ''}</li>`).join('')}</ul></details>`
  return `<section id="inventory"><h2>本機清單</h2><p class="muted">各 CLI 自己回報的模型，依帳號方案而定。claude 沒有列清單的指令，只列派工表用到的別名。</p>${Object.entries(report.inventory).map(block).join('')}</section>`
}

function diffSection({ state, diff }) {
  if (state === 'unreadable') return '<p class="muted">上次資料無法讀取，略過比較。</p>'
  if (state === 'mismatch') return '<p class="muted">上次資料格式版本不同，略過比較。</p>'
  if (state !== 'ok') return ''
  const rows = [...diff.added.map(id => [id, '新增', '', '']), ...diff.removed.map(id => [id, '移除', '', '']),
    ...diff.changed.map(c => [c.id, FIELD[c.field], show(c.from), show(c.to)])]
  return `<section id="diff"><h2>與上次的差異</h2>${rows.length ? table(['模型', '項目', '上次', '這次'],
    rows.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join('')}</tr>`)) : '<p>沒有變化。</p>'}</section>`
}

const CSS = `
:root{color-scheme:light dark;--bg:#fff;--card:#f6f6f6;--text:#191919;--soft:#666;--line:#e0e0e0;--accent:#1769c4;--ok:#087a5b;--warn:#a04a00}
@media (prefers-color-scheme:dark){:root{--bg:#191919;--card:#222;--text:#efefef;--soft:#a6a6a6;--line:#383838;--accent:#6db3ff;--ok:#3fd0a5;--warn:#ffa45c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.6 system-ui,-apple-system,"PingFang TC","Microsoft JhengHei",sans-serif}
main{max-width:1280px;margin:0 auto;padding:24px}h1{font-size:24px;margin:0}h2{font-size:18px;margin:40px 0 8px}h3{font-size:14px;margin:20px 0 6px}
a{color:var(--accent)}.muted,small{color:var(--soft)}code{font-size:12px;overflow-wrap:anywhere}td code{white-space:nowrap}
.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:8px}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}th{background:var(--card);white-space:nowrap}tbody tr:last-child td{border-bottom:0}
.num{white-space:nowrap;font-variant-numeric:tabular-nums}.wide{min-width:180px}.model{min-width:190px}td ul{margin:0;padding-left:16px}
.tag{display:inline-block;border:1px solid var(--line);border-radius:4px;padding:0 6px;margin:2px 4px 0 0;font-size:12px;white-space:nowrap}
.tag.ok,.tag.local{color:var(--ok);border-color:currentColor}.tag.warn,.tag.deprecated{color:var(--warn);border-color:currentColor}
.filters{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:12px 0}select{font:inherit;padding:4px 8px;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:6px}
.ids{columns:260px;padding-left:18px}details{margin:6px 0}summary{cursor:pointer}[hidden]{display:none}
@media (max-width:600px){main{padding:16px}}`

const JS = `
const box=document.getElementById('filters'),rows=[...document.querySelectorAll('#models tbody tr')];
box.hidden=false;
box.addEventListener('change',()=>{const f=[...box.querySelectorAll('select')];let n=0;
for(const r of rows){r.hidden=f.some(s=>s.value&&r.dataset[s.name]!==s.value);if(!r.hidden)n++}
document.getElementById('count').textContent=n+' 個模型'});`

const select = (name, label, options) => `<label>${label} <select name="${name}"><option value="">全部</option>${
  options.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('')}</select></label>`

export function renderHtml(report, prev, routing) {
  const order = (a, b) => (a.status === 'deprecated') - (b.status === 'deprecated') || String(b.released ?? '').localeCompare(String(a.released ?? ''))
  const vendors = [...new Set(report.models.filter(m => m.level === 'detail').map(m => m.vendor))]
  const detail = vendors.flatMap(v => report.models.filter(m => m.level === 'detail' && m.vendor === v).sort(order))
  const overview = report.models.filter(m => m.level === 'overview')
  const notes = report.models.flatMap(m => Object.entries(m.missing ?? {}).map(([f, why]) => ({ id: m.id, f: f.replace(/_note$/, ''), why, gap: m[f] === null })))
  const noteTable = gap => {
    const rows = notes.filter(n => n.gap === gap)
    return rows.length ? table(['模型', '欄位', '說明'], rows.map(n => `<tr><td><code>${esc(n.id)}</code></td><td>${esc(FIELD[n.f] ?? n.f)}</td><td class="wide">${esc(n.why)}</td></tr>`)) : '<p>無。</p>'
  }
  return `<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI 模型總覽 ${esc(report.date)}</title><style>${CSS}</style></head><body><main>
<h1>AI 模型總覽</h1><p class="muted">${esc(report.date)} 查證・${detail.length} 個詳查、${overview.length} 個概覽。價格是 API 標準牌價，用訂閱登入 CLI 時扣的是方案額度。</p>
<section id="summary"><h2>什麼工作用哪個模型</h2>${table(['工作', '建議', '思考等級', '替代', '理由'], report.recommendations.map(r =>
    `<tr><td class="wide"><b>${esc(r.task)}</b></td><td><code>${esc(r.model)}</code></td><td>${esc(r.effort ?? '—')}</td><td><code>${esc(r.alternative ?? '—')}</code></td><td class="wide">${esc(r.why)}</td></tr>`))}</section>
${routingSection(report, routing)}
${diffSection(prev)}
<section id="models"><h2>三大廠商模型</h2><div class="filters" id="filters" hidden>${select('vendor', '廠商', vendors.map(v => [v, v]))}${
    select('local', '本機', [['yes', '可用'], ['no', '不可用'], ['unknown', '未知（清單查詢失敗）']])}${select('status', '狀態', Object.entries(STATUS))}<span id="count" class="muted" aria-live="polite">${detail.length} 個模型</span></div>
<p class="muted">評測多為廠商自報，版本與條件不同，不宜跨廠商直接排名。</p>${table(MODEL_HEAD, detail.map(m => modelRow(report, m)))}</section>
<section id="overview"><h2>其他廠商</h2>${table(MODEL_HEAD, overview.map(m => modelRow(report, m)))}</section>
${inventorySection(report)}
<section id="gaps"><h2>查不到的資料</h2>${noteTable(true)}<h3>資料註記</h3>${noteTable(false)}</section>
</main><script>${JS}</script></body></html>`
}
