// models.json 的驗證：缺來源、漏列、派工建議用了叫不動的型號，都在這裡擋下。格式見 ../references/data-format.md。
const CLAUDE_EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max']
const NUMBERS = ['context', 'maxOutput', 'priceIn', 'priceOut']
const REQUIRED = { detail: ['released', 'context', 'maxOutput', 'efforts', 'priceIn', 'priceOut'], overview: ['priceIn', 'priceOut'] }
const CLIS = ['claude', 'codex', 'agy', 'pi']
const DETAIL_VENDORS = ['Anthropic', 'OpenAI', 'Google']
const LEVEL = /-(low|medium|high|xhigh)$/
const isObject = v => !!v && typeof v === 'object' && !Array.isArray(v)
const isStrings = v => Array.isArray(v) && v.every(x => typeof x === 'string' && x)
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
  if (cli === 'agy' && !LEVEL.test(model)) return `${model} 的 ID 要以等級結尾，派工才帶得進等級`
  const efforts = found.alias ? CLAUDE_EFFORTS : found.efforts ?? report.models.find(m => m.id === found.canonical)?.efforts
  if (!Array.isArray(efforts)) return `${model} 的思考等級未知（本機清單與官方資料都沒有）`
  return efforts.includes(effort) ? null : `${model} 不支援思考等級 ${effort}（可用：${efforts.join('、') || '無'}）`
}

function checkModel(m, err) {
  for (const f of ['vendor', 'name', 'id']) if (!m[f]) err(f, '不可空白')
  const level = Object.hasOwn(REQUIRED, m.level) ? m.level : null
  if (!level) err('level', '要是 detail 或 overview')
  else if (level === 'overview' && DETAIL_VENDORS.includes(m.vendor)) err('level', `${m.vendor} 的模型要是 detail`)
  if (!STATUS.includes(m.status)) err('status', `要是 ${STATUS.join('、')}`)
  for (const f of REQUIRED[level] ?? []) {
    if (m[f] == null && !m.missing?.[f]) err(f, '沒有值，也沒在 missing 寫原因')
  }
  for (const f of NUMBERS) if (m[f] != null && !(Number.isFinite(m[f]) && m[f] >= 0)) err(f, `要是數字，收到 ${JSON.stringify(m[f])}`)
  if (m.released != null && !isDate(m.released)) err('released', '要是 yyyy-mm-dd 日期')
  if (!isDate(m.checkedAt)) err('checkedAt', '要是 yyyy-mm-dd 日期')
  if (m.efforts != null && !isStrings(m.efforts)) err('efforts', '要是字串陣列')
  if (!isStrings(m.goodFor)) err('goodFor', '要是字串陣列，至少一項推薦情境')
  else if (!m.goodFor.length) err('goodFor', '至少一項推薦情境')
  if (m.avoidFor != null && !isStrings(m.avoidFor)) err('avoidFor', '要是字串陣列')
  for (const f of ['spec', 'price']) {
    if (!m.sources?.[f]) err(`sources.${f}`, '缺少來源網址')
    else if (!isHttps(m.sources[f])) err(`sources.${f}`, '來源要是 https 網址')
  }
  if (m.benchmarks != null && !Array.isArray(m.benchmarks)) return err('benchmarks', '要是陣列')
  for (const [i, b] of (m.benchmarks ?? []).entries()) {
    if (!isObject(b)) { err(`benchmarks[${i}]`, '要是物件'); continue }
    if (!b.by) err(`benchmarks[${i}].by`, '要寫誰測的')
    if (!isHttps(b.source)) err(`benchmarks[${i}].source`, '來源要是 https 網址')
  }
}

// 結構先過關，後面的檢查與 render 才不會丟出看不懂的例外
function checkShape(report) {
  if (!isObject(report)) return ['report：要是物件']
  if (report.schema !== 1) return [`report.schema：只支援 1，收到 ${report.schema}`]
  const errors = []
  if (!isDate(report.date)) errors.push('report.date：要是 yyyy-mm-dd 日期')
  for (const f of ['models', 'recommendations', 'evaluations']) {
    if (!Array.isArray(report[f])) errors.push(`report.${f}：要是陣列`)
    else if (!report[f].length) errors.push(`report.${f}：不可為空`)
    else report[f].forEach((x, i) => { if (!isObject(x)) errors.push(`${f}[${i}]：要是物件`) })
  }
  if (report.routingNotes != null && !isStrings(report.routingNotes)) errors.push('report.routingNotes：要是字串陣列')
  for (const cli of CLIS) {
    const inv = report.inventory?.[cli]
    if (!isObject(inv)) errors.push(`inventory.${cli}：缺少這個 CLI 的清單`)
    else if (!Array.isArray(inv.models) || !inv.models.every(isObject)) errors.push(`inventory.${cli}：models 要是物件陣列`)
    else if (inv.status === 'ok' ? !inv.models.length : inv.status !== 'error') errors.push(`inventory.${cli}：清單是空的，或 status 不是 ok／error`)
    else if (inv.status === 'error' && !inv.reason) errors.push(`inventory.${cli}：查詢失敗要寫原因`)
  }
  return errors
}

export function check(report, routing) {
  const errors = checkShape(report)
  if (errors.length) return errors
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

  for (const [i, r] of report.recommendations.entries()) {
    const err = (field, msg) => errors.push(`recommendations[${i}].${field}：${msg}`)
    for (const f of ['task', 'why']) if (!r[f]) err(f, '不可空白')
    const m = report.models.find(x => x.id === r.model)
    if (!m) err('model', `${r.model} 不在 models，沒有查證資料`)
    else if (r.effort != null && Array.isArray(m.efforts) && !m.efforts.includes(r.effort)) err('effort', `${r.model} 不支援 ${r.effort}`)
    if (r.alternative != null && !ids.has(r.alternative)) err('alternative', `${r.alternative} 不在 models，沒有查證資料`)
  }

  const same = (a, b) => a?.model === b?.model && a?.effort === b?.effort
  const provider = x => x?.model?.includes('/') ? x.model.split('/')[0] : null
  const seen = new Set()
  const rows = Object.entries(routing.tiers).flatMap(([tier, list]) => list.map(c => ({ tier, ...c })))
  const matches = (e, c) => e.tier === c.tier && e.cli === c.cli && (same(c, e.from) || (wasVerified(e) && same(c, e.to)))
  for (const e of report.evaluations) {
    const err = (field, msg) => errors.push(`${e.tier}/${e.cli}.${field}：${msg}`)
    if (!rows.some(c => matches(e, c))) err('from', `${e.from?.model}／${e.from?.effort} 和派工表現值不符`)
    if (!e.why) err('why', '缺少理由')
    const key = [e.tier, e.cli, e.from?.model, e.from?.effort].join('|')
    if (seen.has(key)) err('from', '重複評估')
    seen.add(key)
    if (!e.to) continue
    const no = allowed(report, e.cli, e.to)
    if (no) err('to', no)
    if (same(e.to, e.from)) err('to', '和現值相同，維持請填 null')
    if (provider(e.to) !== provider(e.from)) err('to', `不可換 provider（${provider(e.from)} → ${provider(e.to)}），會打亂額度分工與跨家族審查`)
  }
  for (const c of rows) {
    if (!report.evaluations.some(e => matches(e, c))) errors.push(`${c.tier}/${c.cli}.from：派工表的 ${c.model}／${c.effort} 沒有評估`)
  }
  return errors
}
