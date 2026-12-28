// 本機各 CLI 叫得動的模型。清單依帳號方案而定，所以每次現查，不寫死。
import { resolveBin, run, scrubEnv } from '../../agent-mesh-check/scripts/clis.mjs'

const LEVEL = /-(low|medium|high|xhigh)$/
const LIST = { codex: ['debug', 'models'], agy: ['models'], pi: ['--list-models'] }

const nonEmpty = (models, cli) => {
  if (!models.length || models.some(m => typeof m.id !== 'string' || !m.id)) throw new Error(`${cli} 的輸出裡找不到模型（格式可能改了）`)
  return models
}

export function parseCodex(text) {
  return nonEmpty((JSON.parse(text).models ?? []).map(m => ({
    id: m.slug, canonical: m.slug,
    efforts: (m.supported_reasoning_levels ?? []).map(l => l.effort),
    hidden: m.visibility === 'hide',
  })), 'codex')
}

export function parseAgy(text) {
  return nonEmpty(text.split(/\r?\n/).filter(l => /^[a-z0-9][\w.-]*\t/.test(l)).map(l => {
    const id = l.split('\t')[0], level = id.match(LEVEL)?.[1]
    return { id, canonical: id.replace(LEVEL, ''), efforts: level ? [level] : null, hidden: false }
  }), 'agy')
}

export function parsePi(text) {
  const lines = text.split(/\r?\n/)
  const head = lines.findIndex(l => /^provider\s+model\s/.test(l))
  const rows = []
  for (const l of head < 0 ? [] : lines.slice(head + 1)) {
    if (!l.trim()) break  // 表格到空行為止，後面可能是提示訊息
    const cols = l.trim().split(/\s+/)
    if (cols.length !== 6) throw new Error(`pi 的清單有一列不是 6 欄：${l.trim().slice(0, 80)}`)
    rows.push(cols)
  }
  return nonEmpty(rows.map(([provider, model]) => ({
    id: `${provider}/${model}`, canonical: model.replace(/-\d{8}$/, ''), efforts: null, hidden: false,
  })), 'pi')
}

const PARSE = { codex: parseCodex, agy: parseAgy, pi: parsePi }

export async function execCli(cli, args) {
  const bin = resolveBin(cli)
  if (!bin) throw new Error('未安裝')
  const r = await run(bin, args, { timeoutMs: 60_000, env: scrubEnv(process.env) })
  if (r.timedOut) throw new Error('逾時')
  if (r.code !== 0) throw new Error(`exit ${r.code}：${r.out.trim().slice(-200)}`)
  return r.out
}

// claude 沒有列清單的指令，改列派工表用到的別名
export async function collect({ routing, exec = execCli }) {
  const aliases = new Set(Object.values(routing.tiers).flat().filter(c => c.cli.startsWith('claude')).map(c => c.model))
  const inv = { claude: { status: 'ok', models: [...aliases].map(id => ({ id, canonical: id, efforts: null, hidden: false, alias: true })) } }
  await Promise.all(Object.entries(LIST).map(async ([cli, args]) => {
    try { inv[cli] = { status: 'ok', models: PARSE[cli](await exec(cli, args)) } }
    catch (e) { inv[cli] = { status: 'error', reason: e.message, models: [] } }
  }))
  return inv
}
