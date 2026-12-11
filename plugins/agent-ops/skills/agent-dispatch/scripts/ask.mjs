#!/usr/bin/env node
// 派工短問答：把 prompt 檔交給另一個 agent CLI 以唯讀模式跑一輪。
// 對象：--to 指定，或 --type／--tier 查 ../references/routing.json 依序挑；額度用盡就封鎖該家、改派下一家。
// 一般派工遇到 codex 回「帳號不支援這個模型」時拿掉 -m、同一家重試一次（stderr 會說明），不封鎖。
// 第一行固定印「[ask] 交給 <cli>（<模型>／<等級>），理由：…」；輸出超過 16000 字元時全文寫進結果檔，只印摘要；codex 另把最終答案存 *.answer.md。
// exit：目標 CLI 的 exit code；逾時（含無輸出逾時）124；PATH 上找不到 127；用法錯誤 2；所有候選都不能用 75。
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { CLIS, resolveBin, buildArgs, cliEnv, run, quotaInfo, blockInfo, launchError, modelUnsupported } from '../../agent-mesh-check/scripts/clis.mjs'
import { statePath as meshStatePath } from '../../agent-mesh-check/scripts/mesh.mjs'
import { loadRouting, statePath, readState, blockCli, readMesh, candidates, finalReviewers } from './route.mjs'
import { diffWarning } from './diff-size.mjs'

const usage = `用法：node ask.mjs (--to <${CLIS.join('|')}> | --reviewer <作者 CLI，以逗號分隔> | --type <類型> | --tier <top|standard|cheap>)
  [--model <模型>] [--effort <low|medium|high|xhigh|max>] [--timeout <秒，預設 600>] [--idle-timeout <秒，預設 480，0 關閉>] [--cwd <目錄>]
  [--out <結果檔，預設 <prompt 檔>.out.md>] [--state <狀態檔>] [--mesh <agent-mesh last.json>] <prompt 檔>`

// 本地時間並標時區：只印 UTC 又不標，主控曾把 08:41（台北 16:41）誤讀成本地時間、以為封鎖已過
export const fmt = t => {
  const d = new Date(t), p = n => String(n).padStart(2, '0')
  const off = -d.getTimezoneOffset(), a = Math.abs(off)
  const tz = `UTC${off < 0 ? '-' : '+'}${Math.floor(a / 60)}${a % 60 ? ':' + p(a % 60) : ''}`
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}（${tz}）`
}

export function summarize(text, limit = 16000, head = 4000, file) {
  if (text.length <= limit) return text
  return `${text.slice(0, head)}\n…（以下省略）\n全文 ${text.length} 字元，見 ${file}`
}

// claude-api 沒有「安裝」的問題，是沒設 key 來源
const missing = cli => cli === 'claude-api' ? '未設定 AGENT_DISPATCH_CLAUDE_API_KEY_CMD（claude-api 的 key 來源）' : `${cli} 不在 PATH 上（未安裝？）`

async function main(argv) {
  const o = { timeout: 600, idleTimeout: 480, cwd: process.cwd() }
  let file = null
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--help' || a === '-h') { console.log(usage); return 0 }
    const key = { '--to': 'to', '--reviewer': 'reviewer', '--type': 'type', '--tier': 'tier', '--model': 'model', '--effort': 'effort',
      '--timeout': 'timeout', '--idle-timeout': 'idleTimeout', '--cwd': 'cwd', '--out': 'out', '--state': 'state', '--mesh': 'mesh' }[a]
    if (key) {
      if (!argv[i + 1] || argv[i + 1].startsWith('--')) { console.error(usage); return 2 }
      o[key] = argv[++i]
    }
    else if (!file) file = a
    else { console.error(usage); return 2 }
  }
  const authors = o.reviewer?.split(',')
  if (!file || (o.to ? !CLIS.includes(o.to) : !(o.type || o.tier || o.reviewer)) ||
      (o.reviewer && (authors.some(cli => !CLIS.includes(cli)) || o.to || o.type || o.tier || o.model || o.effort))) {
    console.error(usage); return 2
  }
  const strict = Boolean(o.reviewer) || o.type === 'review-critical'
  o.timeout = Number(o.timeout)
  if (!(Number.isFinite(o.timeout) && o.timeout > 0)) { console.error(`--timeout 要是正數（秒）\n${usage}`); return 2 }
  o.idleTimeout = Number(o.idleTimeout)
  if (!(Number.isFinite(o.idleTimeout) && o.idleTimeout >= 0)) { console.error(`--idle-timeout 要是 0 或正數（秒）\n${usage}`); return 2 }
  if (o.to && !resolveBin(o.to)) { console.error(missing(o.to)); return 127 }
  let prompt
  try { prompt = readFileSync(file, 'utf8') } catch (e) { console.error(`讀不到 prompt 檔：${e.message}`); return 2 }
  const warning = diffWarning(prompt, o.cwd)
  if (warning) console.error(warning)

  const stateFile = o.state ?? statePath()
  const routing = loadRouting()
  let list, reason
  if (o.to) {
    // 指定對象：不查表；模型與等級照 --model／--effort，沒給就不帶參數（用該 CLI 自己的預設）
    list = [{ cli: o.to }]; reason = '使用者指定'
  } else {
    try {
      const ctx = { routing, state: readState(stateFile), available: readMesh(o.mesh ?? meshStatePath(process.env)) }
      list = o.reviewer ? finalReviewers({ author: authors, ...ctx })
        : candidates({ type: o.type, tier: o.tier, ...ctx })
    } catch (e) { console.error(e.message); return 2 }
    reason = o.type ?? o.tier
  }

  // 參數擋不住寫檔的 CLI（agy）只能靠指示；四家一律加，行為一致。
  const guarded = `唯讀任務：不要建立、修改或刪除任何檔案，不要執行有副作用的指令；只讀取與回答；結果直接在回覆中交付（不能寫檔，呼叫端會存檔）。\n\n${prompt}`
  for (let i = 0; i < list.length; i++) {
    const c = { ...list[i], ...(o.model && { model: o.model }), ...(o.effort && { effort: o.effort }) }
    if (strict && !c.model) {
      console.error(`[ask] ${c.cli} 沒有指定審查模型，略過`)
      continue
    }
    if (c.defaultModel) delete c.model  // 帳號不支援指定模型的重試（--model 也一併拿掉）
    const bin = resolveBin(c.cli)
    if (!bin) {
      console.error(missing(c.cli))
      if (o.to) return 127
      continue
    }
    const env = cliEnv(c.cli, process.env)  // key 只放子程序環境，不進 argv
    if (!env) {
      console.error(`[ask] ${c.cli} 取 key 失敗，略過`)
      // 封 1 小時：否則 route 只看有沒有設環境變數，下次又挑它（例如鑰匙圈授權框沒人按）
      blockCli(stateFile, c.cli, Date.now() + 3_600_000, 'key')
      if (o.to) return 127
      continue
    }
    const tmp = c.cli === 'codex' ? mkdtempSync(join(tmpdir(), 'ask-')) : null
    const lastFile = tmp && join(tmp, 'last.md')
    const r = await run(bin, buildArgs(c.cli, 'ask', guarded, { ...c, lastFile }), { cwd: o.cwd, timeoutMs: o.timeout * 1000, idleMs: o.idleTimeout * 1000, env })
    let last = ''
    if (tmp) { try { last = readFileSync(lastFile, 'utf8').trim() } catch {} rmSync(tmp, { recursive: true, force: true }) }
    if (c.model && r.code !== 0 && !r.timedOut && !last && modelUnsupported(c.cli, r.out, c.model)) {
      if (strict) {
        console.error(`[ask] ${c.cli} 不支援模型 ${c.model}，略過此候選`)
        continue
      }
      console.error(`[ask] ${c.cli} 不支援模型 ${c.model}（登入帳號的方案沒有），改用預設模型重試；能力可能較低，回報要寫明`)
      list[i] = { ...list[i], defaultModel: true }
      i--
      continue
    }
    const q = r.code !== 0 && !r.timedOut ? blockInfo(c.cli, r.out) : null
    if (q) {
      const why = quotaInfo(r.out) ? 'quota' : 'auth'  // blockInfo 非 null 而 quotaInfo 是 null＝claude-api 的 key 失效
      blockCli(stateFile, c.cli, q.resetAt, why)
      const next = list.slice(i + 1).find(n => resolveBin(n.cli))
      console.error(`[ask] ${c.cli} ${why === 'auth' ? 'API key 認證失敗' : '額度用盡'}，封鎖到 ${fmt(q.resetAt)}${next && !o.to ? `，改派 ${next.cli}` : ''}`)
      if (o.to) { process.stdout.write(r.out); return r.code ?? 1 }
      continue
    }
    if (!o.reviewer && r.code !== 0 && !r.timedOut && !last && launchError(r.out)) {  // 啟動參數錯誤：同 bg.mjs，封 1 小時、改派下一家
      blockCli(stateFile, c.cli, Date.now() + 3_600_000, 'launch', { keepLonger: true })
      const next = list.slice(i + 1).find(n => resolveBin(n.cli))
      console.error(`[ask] ${c.cli} 啟動參數錯誤（${r.out.trim().split('\n')[0].slice(0, 200)}），封鎖 1 小時${next && !o.to ? `，改派 ${next.cli}` : ''}`)
      if (o.to) { process.stdout.write(r.out); return r.code ?? 1 }
      continue
    }
    if (strict && (r.code !== 0 || r.timedOut || !(c.cli === 'codex' ? last : r.out.trim()))) {
      const failure = r.timedOut ? '逾時' : r.code !== 0 ? `exit ${r.code}` : '沒有審查結果'
      console.error(`[ask] ${c.cli}（${c.model}）審查失敗（${failure}），略過此候選`)
      if (r.out.trim()) console.error(r.out.trim().slice(-2000))
      continue
    }
    if (o.reviewer) reason = c.crossFamily ? '重要審查（跨家族）' : '重要審查（退回同家審查）'
    const out = o.out ?? `${file}.out.md`
    console.log(`[ask] 交給 ${c.cli}（${c.model ?? '預設模型'}／${c.effort ?? '預設等級'}），理由：${reason}`)
    if (last) {  // 有獨立的最後答案：只印答案，執行紀錄存檔備查
      const ans = `${out.replace(/(\.out)?\.md$/, '')}.answer.md`  // 答案另存一檔，要重讀答案讀它，不讀整份執行紀錄
      writeFileSync(out, r.out); writeFileSync(ans, last)
      process.stdout.write(`${summarize(last, 16000, 4000, ans)}\n\n（最終答案全文見 ${ans}；執行紀錄 ${r.out.length} 字元，見 ${out}，不要整份讀）\n`)
    } else {
      if (r.out.length > 16000 || r.timedOut) writeFileSync(out, r.out)
      process.stdout.write(summarize(r.out, 16000, 4000, out))
    }
    if (r.timedOut) {
      console.error(r.idle ? `\n[ask] ${c.cli} 連續 ${o.idleTimeout} 秒無輸出，判定卡住，已中斷` : `\n[ask] ${c.cli} 超過 ${o.timeout} 秒，已中斷`)
      return 124
    }
    return r.code ?? 1
  }
  const exhausted = strict ? '未完成合格審查：沒有候選使用指定模型交付結果'
    : '沒有可用的候選（未安裝、未通過 agent-mesh-check 或額度封鎖中）'
  const blocks = Object.values(readState(stateFile).blocks).map(b => b.until).filter(t => t > Date.now())
  console.error(`[ask] ${exhausted}${blocks.length ? `；最早 ${fmt(Math.min(...blocks))} 解封` : ''}`)
  return 75
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).then(code => { process.exitCode = code })
}
