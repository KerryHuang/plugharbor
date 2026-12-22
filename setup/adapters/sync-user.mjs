#!/usr/bin/env node
// plugharbor 的 setup/home 與 reviewer agents 是來源；各 CLI 的副本由 manifest 管理，不覆蓋使用者的其他檔案。
import { existsSync, lstatSync, readFileSync, writeFileSync, mkdirSync, readdirSync, unlinkSync, rmdirSync } from 'node:fs'
import { join, dirname, relative, basename, resolve } from 'node:path'
import { isDeepStrictEqual } from 'node:util'
import { homedir } from 'node:os'
import { createHash } from 'node:crypto'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { execFileSync } from 'node:child_process'

const here = dirname(fileURLToPath(import.meta.url))
const digest = body => createHash('sha256').update(body).digest('hex')
// manifest 的 key 一律用 '/'，Windows 的反斜線在產生與讀取時都轉掉。
export const manifestKey = p => p.replace(/\\/g, '/')
const read = path => existsSync(path) ? readFileSync(path, 'utf8') : ''
const split = raw => {
  const text = raw.replace(/\r\n/g, '\n')
  const end = text.startsWith('---\n') ? text.indexOf('\n---\n', 4) : -1
  if (end < 0) throw new Error('缺少有效 frontmatter')
  return { header: text.slice(0, end + 5), body: text.slice(end + 5), meta: text.slice(4, end) }
}
const field = (meta, name) => meta.match(new RegExp(`^${name}:\\s*(.+)$`, 'm'))?.[1].trim()
const walk = path => existsSync(path) ? readdirSync(path, { withFileTypes: true }).flatMap(e => {
  if (e.name === '__pycache__' || e.name.endsWith('.pyc')) return []
  const p = join(path, e.name)
  return e.isDirectory() ? walk(p) : e.isFile() ? [p] : []
}) : []

// 只接受 paths 的字串陣列子集；不把未解析的 YAML 當成全域規則。
function agyRuleMeta(meta) {
  const lines = meta.split('\n')
  const fail = () => { throw new Error('無法安全轉換 rule paths 成 agy globs；請使用非空字串陣列') }
  // 有限子集只接受 plain mapping key；跳脫、explicit 或 flow key 不可落入全域分支。
  if (lines.some(line => line.trim() && !/^\s*#/.test(line) && (
    /^\s*(?:["']|\?(?:\s|$)|:(?:\s|$))/.test(line) ||
    !/^(?:\s|-[ \t]+|[A-Za-z_][\w-]*[ \t]*:)/.test(line)
  ))) fail()
  // 拒絕無法辨識的 key 寫法與來源中的 agy trigger，避免重複 key 改變範圍。
  if (lines.some(line => /^\s*["']?(?:trigger|globs)["']?\s*:/.test(line))) fail()
  const starts = lines.flatMap((line, i) => /^\s*["']?paths["']?\s*:/.test(line) ? [i] : [])
  if (!starts.length) return meta.trim() + (meta.trim() ? '\n' : '') + 'trigger: always_on'
  if (starts.length !== 1) fail()
  const at = starts[0]
  if (!/^paths\s*:/.test(lines[at])) fail()
  let end = at + 1
  while (end < lines.length && (!lines[end].trim() || /^\s|^#|^-\s/.test(lines[end]))) end++
  const scalar = value => {
    const text = value.trim()
    let parsed
    if (text.startsWith('"')) {
      const match = text.match(/^("(?:[^"\\]|\\.)*")(?:\s+#.*)?$/)
      if (!match) fail()
      try { parsed = JSON.parse(match[1]) } catch { fail() }
    } else if (text.startsWith("'")) {
      const match = text.match(/^'((?:[^']|'')*)'(?:\s+#.*)?$/)
      if (!match) fail()
      parsed = match[1].replace(/''/g, "'")
    } else {
      parsed = text.replace(/\s+#.*$/, '')
      if (!/^[\w./*?!{}-]+$/.test(parsed)) fail()
      if (/^[*!{]|^(?:null|true|false|[-+]?\d[\d.eE+-]*)$/i.test(parsed)) fail()
    }
    if (!parsed || /[,\r\n]/.test(parsed)) fail()
    return parsed
  }
  const value = lines[at].replace(/^paths\s*:/, '').trim()
  let patterns
  if (value && !value.startsWith('#')) {
    const match = value.match(/^\[(.*)\](?:\s+#.*)?$/)
    if (!match || lines.slice(at + 1, end).some(line => line.trim() && !/^\s*#/.test(line))) fail()
    const items = match[1].match(/"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^,]+/g) ?? []
    if (items.join(',') !== match[1] || !items.length) fail()
    patterns = items.map(scalar)
  } else {
    patterns = lines.slice(at + 1, end).filter(line => line.trim() && !/^\s*#/.test(line)).map(line => {
      const match = line.match(/^\s*-\s+(.+)$/)
      if (!match) fail()
      return scalar(match[1])
    })
  }
  if (!patterns.length) fail()
  const remaining = [...lines.slice(0, at), ...lines.slice(end)].join('\n').trim()
  return (remaining ? remaining + '\n' : '') + `trigger: glob\nglobs: ${JSON.stringify(patterns.join(','))}`
}

const MANIFEST = '.codex/plugharbor-manifest.json'
const LEGACY_MANIFEST = '.codex/claude-home-manifest.json'
const AGY = '.gemini/config/plugins/plugharbor-home'
const SUPPORT = '.codex/support/plugharbor'
// install.sh --with-home 留下的標記：有才同步 setup/home（作者的個人規則）。
export const homeOptedIn = home => existsSync(join(home, '.config/plugharbor/with-home'))

// pi 的 user 層 packages 有整包的 pi-code（字串，或沒篩 extensions 的物件）。讀不了設定就當沒有：寧可重複也不要缺。
export function piCodeLoadsClaudeMd(home) {
  let packages
  try { packages = JSON.parse(read(join(home, '.pi/agent/settings.json')) || '{}').packages } catch { return false }
  const isPiCode = source => typeof source === 'string' && /^npm:pi-code(@|$)/.test(source)
  return Array.isArray(packages) && packages.some(p => isPiCode(p) || (isPiCode(p?.source) && !('extensions' in p)))
}

function readManifest(home) {
  const path = join(home, MANIFEST)
  if (lstatSync(path, { throwIfNoEntry: false })?.isSymbolicLink()) throw new Error('安裝紀錄為 symlink，未修改')
  return existsSync(path) ? JSON.parse(read(path)) : { files: {}, mcpNames: [] }
}

function ownership(home, state = readManifest(home)) {
  const path = join(home, MANIFEST)
  state.files = Object.fromEntries(Object.entries(state.files ?? {}).map(([k, v]) => [manifestKey(k), v]))
  const changed = []
  const kept = []
  const desired = new Set()
  // 舊 claude-home 的副本：只動舊 manifest 列出且 hash 仍相符的檔案，其餘保留並回報。
  const legacyPath = join(home, LEGACY_MANIFEST)
  if (existsSync(legacyPath)) {
    const legacy = JSON.parse(read(legacyPath))
    for (const [raw, hash] of Object.entries(legacy.files ?? {})) {
      const rel = manifestKey(raw)
      const target = join(home, rel)
      if (!existsSync(target)) continue
      if (digest(readFileSync(target)) !== hash) { kept.push(rel); continue }
      unlinkSync(target)
      changed.push(rel)
      for (let dir = dirname(target); dir !== home && dir.startsWith(home); dir = dirname(dir)) {
        try { rmdirSync(dir) } catch { break }
      }
    }
    unlinkSync(legacyPath)
    if (!state.mcpNames?.length && legacy.mcpNames?.length) state.mcpNames = legacy.mcpNames
  }
  return {
    state, changed, kept,
    put(to, body) {
      const rel = manifestKey(relative(home, to))
      desired.add(rel)
      const current = existsSync(to) ? readFileSync(to) : null
      const expected = Buffer.from(body)
      // 相同只代表不用寫。沒有親手建立的檔案，不能在卸載時認領。
      if (current?.equals(expected)) return
      if (current !== null && state.files[rel] !== digest(current)) throw new Error(`conflict：${rel} 已有未受管理內容或手動修改，未覆寫`)
      mkdirSync(dirname(to), { recursive: true })
      writeFileSync(to, expected)
      state.files[rel] = digest(expected)
      changed.push(rel)
      mkdirSync(dirname(path), { recursive: true })
      writeFileSync(path, JSON.stringify(state, null, 2) + '\n')
    },
    prune(prefixes = [`${AGY}/rules/`, '.codex/agents/']) {
      for (const [rel, hash] of Object.entries(state.files)) {
        if (!prefixes.some(x => rel.startsWith(x))) continue
        if (desired.has(rel)) continue
        const target = join(home, rel)
        if (existsSync(target)) {
          if (digest(readFileSync(target)) !== hash) throw new Error(`conflict：${rel} 已手動修改，未刪除`)
          unlinkSync(target)
          changed.push(rel)
        }
        delete state.files[rel]
      }
    },
    save() {
      mkdirSync(dirname(path), { recursive: true })
      writeFileSync(path, JSON.stringify(state, null, 2) + '\n')
    },
  }
}

// 來源：repo/setup/home（CLAUDE.md、shared、rules；withHome 為 false 時不碰）與 repo/plugins/governance/agents。
// skill 由各 CLI 的 plugin 機制提供，這裡不鏡像。
export function syncUser({ home = homedir(), repo = resolve(here, '../..'), mcpNames, withHome = true } = {}) {
  const owned = ownership(home)
  if (mcpNames) owned.state.mcpNames = mcpNames
  const runtime = join(home, SUPPORT, 'runtime.md')
  const src = join(repo, 'setup/home')
  const reviewerPrefix = `你正在 Codex 執行唯讀審查。先讀 ${runtime} 的 reviewer 適配。若下文說 rules 已載入且禁止重讀，但實際只有索引，必須讀取相關來源再下結論。受審檔若是 Codex，使用 Codex schema，不用 Claude frontmatter／模型值判錯。缺乏證據時標未驗證。不得改檔、執行受審 hook、派工或呼叫 MCP。\n\n`
  for (const p of walk(join(repo, 'plugins/governance/agents')).filter(p => p.endsWith('.md'))) {
    const { meta, body } = split(read(p))
    const name = field(meta, 'name'), description = field(meta, 'description')
    if (!name || !description) throw new Error(`agent 缺 name/description：${p}`)
    const toml = [
      `name = ${JSON.stringify(name)}`, `description = ${JSON.stringify(description)}`,
      'sandbox_mode = "read-only"',
      `developer_instructions = ${JSON.stringify(reviewerPrefix + body.trim())}`,
      // agent TOML 先驗 transport 才合併 parent；disabled server 仍須提供合法 transport。
      ...(owned.state.mcpNames ?? []).map(n => `\n[mcp_servers.${JSON.stringify(n)}]\ncommand = "disabled-by-reviewer-policy"\nenabled = false`), '',
    ].join('\n')
    owned.put(join(home, '.codex/agents', `${name}.toml`), toml)
  }
  // agy 的 hooks.json（installSupport）也掛在這個 plugin 下，manifest 不論 withHome 都要有。
  owned.put(join(home, AGY, 'plugin.json'), JSON.stringify({
    name: 'plugharbor-home',
    description: 'User-level rules generated from plugharbor',
    version: '1.0.0',
  }, null, 2))
  if (!withHome) {
    owned.prune(['.codex/agents/'])
    owned.save()
    return { changed: owned.changed, kept: owned.kept }
  }
  let root = read(join(src, 'CLAUDE.md')).replace(/\r\n/g, '\n')
  root = root.replace(/^@(\S+\.md)\s*$/gm, (_, path) => {
    const value = read(join(src, path)).replace(/\r\n/g, '\n')
    if (!value) throw new Error(`找不到 user root 匯入：${path}`)
    return value.trim()
  })
  const rules = []
  const scoped = []
  for (const p of walk(join(src, 'rules')).filter(p => p.endsWith('.md'))) {
    const text = read(p).replace(/\r\n/g, '\n')
    const label = `~/.claude/rules/${basename(p)}`
    if (text.startsWith('---\n')) {
      const { meta, body: textBody } = split(text)
      owned.put(join(home, AGY, 'rules', basename(p)), '---\n' + agyRuleMeta(meta).trim() + '\n---\n' + textBody)
      if (/^paths:/m.test(meta)) { scoped.push(`- ${label}\n${meta}`); continue }
      rules.push(`\n## ${label}\n\n${textBody}`)
    } else {
      owned.put(join(home, AGY, 'rules', basename(p)), '---\ntrigger: always_on\n---\n' + text)
      rules.push(`\n## ${label}\n\n${text}`)
    }
  }
  owned.put(join(home, '.codex/AGENTS.md'), `<!-- plugharbor:generated -->\n${root}\n${rules.join('\n')}\n## 條件式規則：工作前按 paths 讀取原檔\n\n${scoped.join('\n')}\n\n## 雙工具適配\n\n涉及 reviewer 或跨工具交接時，先讀 ${runtime}。\n`)
  // pi 不讀 ~/.claude/CLAUDE.md，經 APPEND_SYSTEM.md 附加；~/.claude/rules 由 pi-code claude-rules.ts 載入，不在這裡重複。
  // 整包裝了 pi-code 時它的 context-imports 已載入 ~/.claude/CLAUDE.md，再寫一份就重複注入。
  if (!piCodeLoadsClaudeMd(home)) owned.put(join(home, '.pi/agent/APPEND_SYSTEM.md'), `<!-- plugharbor:generated -->\n${root}\n`)
  // agy 不讀 ~/.claude/CLAUDE.md，user root 改以 always_on rule 進 plugharbor-home plugin。
  owned.put(join(home, AGY, 'rules/plugharbor-root.md'), `---\ntrigger: always_on\n---\n${root}\n`)
  owned.prune([`${AGY}/rules/`, '.codex/agents/', '.pi/agent/APPEND_SYSTEM.md'])
  owned.save()
  return { changed: owned.changed, kept: owned.kept }
}

// Homebrew 的 Cellar 路徑含版本號，brew upgrade 後失效；有穩定 symlink 就用它。
function nodeBin() {
  const stable = '/opt/homebrew/bin/node'
  return process.platform === 'darwin' && existsSync(stable) ? stable : process.execPath
}

const quote = value => process.platform === 'win32' ? `"${value}"` : `'${value.replace(/'/g, "'\\''")}'`

function planCodexHooks(home, dest, records) {
  const hookPath = join(home, '.codex/hooks.json')
  if (lstatSync(hookPath, { throwIfNoEntry: false })?.isSymbolicLink()) throw new Error('hooks.json 為 symlink，未修改')
  const original = existsSync(hookPath) ? read(hookPath) : null
  const hooks = original === null ? { hooks: {} } : JSON.parse(original)
  const groups = hooks.hooks ??= {}
  if (Array.isArray(hooks) || Array.isArray(groups) || typeof groups !== 'object') throw new Error('hooks.json 格式錯誤，未修改')
  const retrust = []
  for (const [event, script, matcher] of [['SessionStart', 'session-start.mjs', undefined], ['PreToolUse', 'tool-policy.mjs', '^Bash$'], ['Stop', 'notify.mjs', undefined], ['PostToolUse', 'loop-guard.mjs', undefined]]) {
    // Windows 的 Codex 用 PowerShell 跑 hook：開頭是帶引號的路徑會被當成字串而解析失敗，改用 PATH 上的裸 node。
    const command = `${process.platform === 'win32' ? 'node' : quote(nodeBin())} ${quote(join(dest, script))}`
    const entries = groups[event] ??= []
    // 舊 claude-home 的 entry 已隨舊副本移除，指令不再有效，一併拿掉。
    const legacy = g => g.hooks?.length && g.hooks.every(h => h.command?.includes(`/claude-home/${script}`) || h.command?.includes(`\\claude-home\\${script}`))
    if (entries.some(legacy)) { entries.splice(0, entries.length, ...entries.filter(g => !legacy(g))); retrust.push(event) }
    const scriptArg = quote(join(dest, script))
    const matches = entries.flatMap(({ hooks, ...group }) => hooks
      .filter(h => h.command?.includes(scriptArg) || h.command?.includes(join(dest, script)))
      .map(handler => ({ ...group, handler })))
    const previous = records[event]
    const handler = { type: 'command', command, timeout: 10 }
    const group = matcher ? { matcher } : {}
    const expected = { ...group, handler }
    if (!matches.length && !previous) {
      entries.push({ ...group, hooks: [handler] })
      records[event] = expected
      retrust.push(event)
      continue
    }
    // 同組可有其他 handler。舊版未記錄的相同項目可以沿用，不能補認領。
    const [current] = matches
    if (matches.length !== 1 || !isDeepStrictEqual(current, previous ?? expected)) {
      throw new Error(`hook conflict：${event}，保留手動設定`)
    }
    if (isDeepStrictEqual(current, expected)) continue
    // 只遷移有紀錄、仍和安裝時一致的舊 node 路徑。
    const old = current.handler.command
    const prefix = old.endsWith(` ${scriptArg}`) && old.slice(0, -scriptArg.length - 1).replace(/^['"]|['"]$/g, '')
    if (!prefix || !/(^|[\\/])node(\.exe)?$/i.test(prefix) ||
        !isDeepStrictEqual(current, { ...group, handler: { ...handler, command: old } })) {
      throw new Error(`hook conflict：${event}，保留手動設定`)
    }
    current.handler.command = command
    records[event] = expected
    retrust.push(event)
  }
  return { hookPath, original, hooks, retrust }
}

export function installSupport({ home = homedir(), repo = resolve(here, '../..') } = {}) {
  const state = readManifest(home)
  const dest = join(home, SUPPORT)
  // 全部事件先核對完，避免設到一半才發現使用者改過 hook。
  const records = { ...state.codexHooks }
  const { hookPath, original, hooks, retrust } = planCodexHooks(home, dest, records)
  const owned = ownership(home, state)
  for (const name of ['sync-user.mjs', 'session-start.mjs', 'tool-policy.mjs', 'notify.mjs', 'loop-guard.mjs', 'runtime.md']) owned.put(join(dest, name), readFileSync(join(here, name)))
  // session-start 從這裡找回來源 repo。
  owned.put(join(dest, 'repo'), resolve(repo))
  // Codex /hooks 會在目前 profile 追加信任狀態；保留 runtime 的狀態區塊。
  const profile = join(home, '.codex/claude-coop.config.toml')
  const base = readFileSync(join(here, 'claude-coop.config.toml'), 'utf8')
  const currentProfile = read(profile)
  const stateAt = currentProfile.indexOf('\n[hooks.state]')
  // Windows 的 autocrlf 會讓範本與 Codex 寫回的 profile 換行不同，比對前統一成 LF。
  const lf = text => text.replace(/\r\n/g, '\n').trimEnd()
  if (stateAt >= 0 && lf(currentProfile.slice(0, stateAt)) === lf(base)) {
    owned.put(profile, currentProfile)
  } else owned.put(profile, base)
  // 只有自己建立、仍未被改過的檔案，才可在清空後整份移除。
  if (retrust.length) {
    const body = JSON.stringify(hooks, null, 2) + '\n'
    if (original !== null && read(hookPath) !== original) throw new Error('hooks.json 已變動，未覆寫')
    writeFileSync(hookPath, body, { flag: original === null ? 'wx' : 'w' })
    if (original === null || state.createdHooksHash === digest(original)) state.createdHooksHash = digest(body)
  }
  owned.state.codexHooks = records
  owned.save()
  // agy 讀已啟用 plugin 根目錄的 hooks.json（頂層鍵是 hook 名稱；Stop 是扁平的 handler 清單，不包 matcher）。
  const notify = `${process.platform === 'win32' ? 'node' : quote(nodeBin())} ${quote(join(dest, 'notify.mjs'))}`
  owned.put(join(home, AGY, 'hooks.json'), JSON.stringify({
    'plugharbor-notify': { Stop: [{ type: 'command', command: notify, timeout: 10 }] }
  }, null, 2) + '\n')
  // Codex 以內容雜湊記錄 hook 信任；指令一變就失效，不提示的話 Git guard 會靜默不跑。
  if (retrust.length) console.error(`Codex 的 ${[...new Set(retrust)].join('、')} hook 已新增或更新：請在 Codex 執行 /hooks 重新信任，否則該 hook 不會執行。`)
  return { changed: owned.changed, kept: owned.kept }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const args = process.argv.slice(2)
    const install = args.includes('--install')
    const at = args.indexOf('--repo')
    const repo = at >= 0 ? resolve(args[at + 1] ?? '') : resolve(here, '../..')
    if (at >= 0 && (!args[at + 1] || args[at + 1].startsWith('--'))) throw new Error('用法：sync-user.mjs --install [--quiet] [--repo <dir>] [--home <dir>]（--repo 需要路徑）')
    // --home：Windows 上 node 的 homedir() 讀 USERPROFILE、不看 HOME，install.sh 明確傳入
    const ah = args.indexOf('--home')
    if (ah >= 0 && (!args[ah + 1] || args[ah + 1].startsWith('--'))) throw new Error('用法：--home 需要路徑')
    const home = ah >= 0 ? resolve(args[ah + 1]) : homedir()
    let mcpNames
    const kept = []
    if (install) {
      kept.push(...installSupport({ repo, home }).kept)
      // codex 未安裝或失敗時沿用 manifest 內記錄的清單。
      try { mcpNames = JSON.parse(execFileSync('codex', ['mcp', 'list', '--json'], { encoding: 'utf8' })).map(x => x.name) } catch {}
    }
    const result = syncUser({ repo, home, mcpNames, withHome: homeOptedIn(home) })
    const changed = result.changed
    kept.push(...result.kept)
    if (!args.includes('--quiet')) console.log(`user 副本已同步：${changed.length} 個檔案。`)
    if (kept.length) console.error(`舊 claude-home 副本已被修改，保留未刪：\n${kept.map(k => '  ' + k).join('\n')}`)
  } catch (error) { console.error(error.message); process.exitCode = 1 }
}
