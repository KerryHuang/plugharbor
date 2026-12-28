// models.json 的驗證：缺來源、漏列、派工建議用了叫不動的型號，都在這裡擋下。格式見 ../references/data-format.md。
const CLAUDE_EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max']
const NUMBERS = ['context', 'maxOutput', 'priceIn', 'priceOut']
const REQUIRED = { detail: ['released', 'context', 'maxOutput', 'efforts', 'priceIn', 'priceOut'], overview: ['priceIn', 'priceOut'] }
const STATUS = ['active', 'preview', 'deprecated']
const isDate = v => /^\d{4}-\d{2}-\d{2}$/.test(v ?? '')
const isHttps = v => { try { return new URL(v).protocol === 'https:' } catch { return false } }

export const targetOf = e => [e.tier, e.cli, e.to.model, e.to.effort].join('|')
export const wasVerified = e => !!e.to && e.verified?.ok === true && e.verified.target === targetOf(e)

export function allowed(report, cli, { model, effort }) {
  const inv = report.inventory[cli === 'claude-api' ? 'claude' : cli]
  if (inv?.status !== 'ok') return `${cli} 的本機清單查詢失敗，無法確認`
  const found = inv.models.find(m => m.id === model)
  if (!found) return `${model} 不在 ${cli} 的本機清單`
  const efforts = found.alias ? CLAUDE_EFFORTS : found.efforts ?? report.models.find(m => m.id === found.canonical)?.efforts
  if (!efforts) return `${model} 的思考等級未知（本機清單與官方資料都沒有）`
  return efforts.includes(effort) ? null : `${model} 不支援思考等級 ${effort}（可用：${efforts.join('、') || '無'}）`
}

function checkModel(m, err) {
  for (const f of ['vendor', 'name', 'id']) if (!m[f]) err(f, '不可空白')
  if (!REQUIRED[m.level]) err('level', '要是 detail 或 overview')
  if (!STATUS.includes(m.status)) err('status', `要是 ${STATUS.join('、')}`)
  for (const f of REQUIRED[m.level] ?? []) {
    if (m[f] == null && !m.missing?.[f]) err(f, '沒有值，也沒在 missing 寫原因')
  }
  for (const f of NUMBERS) if (m[f] != null && !(Number.isFinite(m[f]) && m[f] >= 0)) err(f, `要是數字，收到 ${JSON.stringify(m[f])}`)
  if (m.released != null && !isDate(m.released)) err('released', '要是 yyyy-mm-dd 日期')
  if (!isDate(m.checkedAt)) err('checkedAt', '要是 yyyy-mm-dd 日期')
  if (m.efforts != null && !Array.isArray(m.efforts)) err('efforts', '要是陣列')
  if (!m.goodFor?.length) err('goodFor', '至少一項推薦情境')
  for (const f of ['spec', 'price']) {
    if (!m.sources?.[f]) err(`sources.${f}`, '缺少來源網址')
    else if (!isHttps(m.sources[f])) err(`sources.${f}`, '來源要是 https 網址')
  }
  for (const [i, b] of (m.benchmarks ?? []).entries()) {
    if (!b.by) err(`benchmarks[${i}].by`, '要寫誰測的')
    if (!isHttps(b.source)) err(`benchmarks[${i}].source`, '來源要是 https 網址')
  }
}

export function check(report, routing) {
  const errors = []
  if (report.schema !== 1) return [`report.schema：只支援 1，收到 ${report.schema}`]
  const ids = new Set()
  for (const m of report.models) {
    const err = (field, msg) => errors.push(`${m.id ?? m.name}.${field}：${msg}`)
    checkModel(m, err)
    if (ids.has(m.id)) err('id', '重複列出')
    ids.add(m.id)
  }
  for (const [cli, inv] of Object.entries(report.inventory)) {
    for (const m of inv.models) {
      const unresolved = m.alias && m.canonical === m.id  // 別名還沒填實際型號
      if (!m.hidden && !unresolved && !ids.has(m.canonical)) errors.push(`${m.canonical}.id：${cli} 叫得動，但沒有列入 models`)
    }
  }

  const same = (a, b) => a.model === b?.model && a.effort === b?.effort
  const rows = Object.entries(routing.tiers).flatMap(([tier, list]) => list.map(c => ({ tier, ...c })))
  const matches = (e, c) => e.tier === c.tier && e.cli === c.cli && (same(c, e.from) || (wasVerified(e) && same(c, e.to)))
  for (const e of report.evaluations) {
    const err = (field, msg) => errors.push(`${e.tier}/${e.cli}.${field}：${msg}`)
    if (!rows.some(c => matches(e, c))) err('from', `${e.from?.model}／${e.from?.effort} 和派工表現值不符`)
    if (!e.why) err('why', '缺少理由')
    const no = e.to && allowed(report, e.cli, e.to)
    if (no) err('to', no)
  }
  for (const c of rows) {
    if (!report.evaluations.some(e => matches(e, c))) errors.push(`${c.tier}/${c.cli}.from：派工表的 ${c.model}／${c.effort} 沒有評估`)
  }
  return errors
}
