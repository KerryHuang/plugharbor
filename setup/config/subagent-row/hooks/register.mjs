// subagent 列（輸入框下方）：類型 · 模型/effort · 進度 · token。
// 取代已淘汰的 settings.json `subagentStatusLine`。
const DIM = '\x1b[38;5;240m'
const RESET = '\x1b[0m'
const SEP = `${DIM} · ${RESET}`
const COLORS = { opus: '\x1b[38;5;177m', sonnet: '\x1b[38;5;110m', haiku: '\x1b[38;5;78m', fable: '\x1b[38;5;220m' }
const WIDE = /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe6f\uff00-\uff60\uffe0-\uffe6\u{1f300}-\u{1faff}\u{20000}-\u{3fffd}]/u

// 終端機格數：中日韓文與 emoji 佔兩格
export const cellWidth = text => [...text].reduce((n, c) => n + (WIDE.test(c) ? 2 : 1), 0)

function cut(text, room) {
  if (cellWidth(text) <= room) return text
  let out = ''
  let used = 1 // 留給 …
  for (const c of text) {
    used += cellWidth(c)
    if (used > room) break
    out += c
  }
  return `${out}…`
}

export function rowBody(agent) {
  const name = agent.name || agent.type || 'agent'
  const model = agent.model ?? ''
  const short = model.match(/opus|sonnet|haiku|fable/)?.[0] ?? (model.replace('claude-', '') || '?')
  const tag = agent.effort ? `${short}/${agent.effort}` : short
  const tokens = `${Math.floor(agent.tokenCount / 1000)}K`
  const label = agent.label.replace(/[\s\x00-\x1f\x7f-\x9f]+/g, ' ').trim()
  const fixed = cellWidth(name + tag + tokens) + 9 // 三個 " · "
  const room = Math.max((agent.columns ?? 80) - fixed, 8)
  return `${name}${SEP}${COLORS[short] ?? ''}${tag}${RESET}${SEP}${cut(label, room)}${DIM} · ${tokens}${RESET}`
}

/** @type {import('claude-code').Register} */
export const register = on => {
  on('ui.render', { component: 'AgentRow' }, ($, e, next) =>
    next({ ...e, props: { ...e.props, body: rowBody(e.props) } }))
}
