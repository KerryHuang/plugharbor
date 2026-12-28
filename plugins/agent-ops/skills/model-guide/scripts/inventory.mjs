// 本機各 CLI 叫得動的模型。清單依帳號方案而定，所以每次現查，不寫死。
import { resolveBin, run, scrubEnv } from '../../agent-mesh-check/scripts/clis.mjs'

const LEVEL = /-(low|medium|high|xhigh)$/
const LIST = { codex: ['debug', 'models'], agy: ['models'], pi: ['--list-models'] }

const nonEmpty = (models, cli) => {
  if (!models.length) throw new Error(`${cli} 的輸出裡找不到模型（格式可能改了）`)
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
  return nonEmpty(text.split(/\r?\n/).filter(l => /^\S+\t/.test(l)).map(l => {
    const id = l.split('\t')[0], level = id.match(LEVEL)?.[1]
    return { id, canonical: id.replace(LEVEL, ''), efforts: level ? [level] : null, hidden: false }
  }), 'agy')
}

export function parsePi(text) {
  const lines = text.split(/\r?\n/)
  const head = lines.findIndex(l => /^provider\s+model\s/.test(l))
  const rows = head < 0 ? [] : lines.slice(head + 1).map(l => l.trim().split(/\s+/)).filter(c => c.length >= 6)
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
