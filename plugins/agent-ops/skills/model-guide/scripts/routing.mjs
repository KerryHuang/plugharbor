// 派工建議：實際呼叫一次確認叫得動，再把成功的寫進 routing.json。
// 不經 ask.mjs：它遇到不支援的型號會改用預設模型重試，會把叫不動的型號驗成成功。
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { isDeepStrictEqual } from 'node:util'
import { buildArgs, run, cliEnv, resolveBin, quotaInfo } from '../../agent-mesh-check/scripts/clis.mjs'
import { targetOf, wasVerified } from './check.mjs'

const SWAPPED = /fall(?:ing|s)?[ -]?back|not recognized|using (?:the )?default model|instead of/i
const fourDigits = () => 1000 + Math.floor(Math.random() * 4000)

// 用加法題驗：答案不在 prompt 裡，CLI 回顯 prompt 不會被當成答對；答案要自成一行，診斷訊息裡的數字不算
export async function callCli(cli, model, effort, { runner = run, resolve = resolveBin } = {}) {
  const fail = detail => ({ ok: false, detail })
  const bin = resolve(cli)
  if (!bin) return fail('未安裝')
  const env = cliEnv(cli, process.env)
  if (!env) return fail('取不到 API key')
  const a = fourDigits(), b = fourDigits(), answer = new RegExp(`^[\\s*_\`]*${a + b}[\\s*_\`.。]*$`, 'm')
  const dir = mkdtempSync(join(tmpdir(), 'model-guide-'))
  try {
    const lastFile = join(dir, 'answer.txt')
    const args = buildArgs(cli, 'probe', `${a} 加 ${b} 等於多少？只回答數字，不要用任何工具。`, { model, effort, lastFile })
    const r = await runner(bin, args, { cwd: dir, env, timeoutMs: 120_000 })
    if (r.timedOut) return fail('逾時')
    if (r.code !== 0) return fail(quotaInfo(r.out) ? '額度用盡' : `exit ${r.code}：${r.out.trim().slice(-200)}`)
    if (SWAPPED.test(r.out)) return fail('CLI 改用其他模型回答')
    let text = r.out
    const used = r.out.match(/^model: (\S+)/m)?.[1]
    if (used ? used !== model : cli === 'codex') return fail(`實際用的是 ${used ?? '未知型號'}`)
    if (cli === 'codex') {
      try { text = readFileSync(lastFile, 'utf8') } catch { return fail('沒有最後答案') }
    }
    if (!answer.test(text)) return fail(`沒答對測試題：${text.trim().slice(-100)}`)
    return { ok: true, detail: used ? `實際型號 ${model}` : '呼叫成功（CLI 未回報實際型號）' }
  } finally { rmSync(dir, { recursive: true, force: true }) }
}

export function verify(evaluations, call = callCli) {
  return Promise.all(evaluations.map(async e => {
    if (!e.to) return { ...e, verified: null }
    const { ok, detail } = await call(e.cli, e.to.model, e.to.effort)
    return { ...e, verified: { ok, target: targetOf(e), at: new Date().toISOString(), detail } }
  }))
}

// 逐行替換保留原排版（每個候選一行），只動同一家候選的型號與等級；改完和預期結果整份比對
export function applyText(text, evaluations) {
  const lines = text.split('\n'), want = JSON.parse(text)
  for (const e of evaluations) {
    if (!e.to || !e.verified?.ok) continue
    if (!wasVerified(e)) throw new Error(`${targetOf(e)} 的實測對象是 ${e.verified.target}，請重跑 verify`)
    const isFrom = c => c.cli === e.cli && c.model === e.from.model && c.effort === e.from.effort
    const start = lines.findIndex(l => l.trim().startsWith(`"${e.tier}": [`))
    const end = lines.findIndex((l, i) => i > start && l.trim().startsWith(']'))
    const at = start < 0 ? -1 : lines.findIndex((l, i) => i > start && i < end && isFrom(JSON.parse(l.trim().replace(/,$/, ''))))
    if (at < 0) throw new Error(`派工表找不到 ${e.tier}/${e.cli} 的 ${e.from.model}／${e.from.effort}`)
    for (const f of ['model', 'effort']) lines[at] = lines[at].replace(new RegExp(`("${f}"\\s*:\\s*)"[^"]*"`), (_, key) => key + JSON.stringify(e.to[f]))
    Object.assign(want.tiers[e.tier].find(isFrom), e.to)
  }
  const out = lines.join('\n')
  if (!isDeepStrictEqual(JSON.parse(out), want)) throw new Error('改完的派工表和預期不符，沒有寫入')
  return out
}

// 套用時一律當場實測，不採信檔案裡的 verified（可能是舊的或手填的）
export async function applyFresh(text, evaluations, call = callCli) {
  const tiers = JSON.parse(text).tiers
  const pending = e => e.to && tiers[e.tier]?.some(c => c.cli === e.cli && c.model === e.from.model && c.effort === e.from.effort)
  const fresh = await verify(evaluations.filter(pending), call)
  // claude 與 claude-api 是同一個候選的兩種計費，同級必須一致：另一半沒通過就都不套用
  const PAIR = { claude: 'claude-api', 'claude-api': 'claude' }
  const checked = fresh.map(e => {
    const other = PAIR[e.cli]
    if (!e.verified.ok || !tiers[e.tier].some(c => c.cli === other)) return e
    const twin = fresh.find(x => x.tier === e.tier && x.cli === other)
    if (twin?.verified.ok && isDeepStrictEqual(twin.to, e.to)) return e
    return { ...e, verified: { ...e.verified, ok: false, detail: `同級的 ${other} 沒有一起換成同一型號` } }
  })
  const applied = checked.filter(e => e.verified.ok)
  const rest = [...checked]
  return { text: applied.length ? applyText(text, applied) : text, applied, evaluations: evaluations.map(e => pending(e) ? rest.shift() : e) }
}
