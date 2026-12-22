import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync, existsSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { dirname, join, resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { syncUser, installSupport, manifestKey } from '../sync-user.mjs'
import { notificationScript } from '../notify.mjs'
import { loopGuardScript } from '../loop-guard.mjs'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { inspectCommand } from '../tool-policy.mjs'

const here = dirname(fileURLToPath(import.meta.url))

const fixture = () => {
  const home = mkdtempSync(join(tmpdir(), 'plugharbor-home-test-'))
  const repo = mkdtempSync(join(tmpdir(), 'plugharbor-repo-test-'))
  mkdirSync(join(repo, 'plugins/governance/agents'), { recursive: true })
  writeFileSync(join(repo, 'plugins/governance/agents/reviewer.md'), '---\nname: reviewer\ndescription: Review settings.\nmodel: opus\neffort: medium\ntools: ["Read"]\n---\nRead evidence.\n')
  mkdirSync(join(repo, 'setup/home/shared'), { recursive: true })
  mkdirSync(join(repo, 'setup/home/rules'), { recursive: true })
  writeFileSync(join(repo, 'setup/home/CLAUDE.md'), '# User\n@shared/rules.md\n')
  writeFileSync(join(repo, 'setup/home/shared/rules.md'), 'Use Traditional Chinese.\n')
  return { home, repo, rules: join(repo, 'setup/home/rules') }
}
const done = (...dirs) => dirs.forEach(d => rmSync(d, { recursive: true, force: true }))
const agy = home => join(home, '.gemini/config/plugins/plugharbor-home')
const sha = body => createHash('sha256').update(body).digest('hex')

test('pi-code loads ~/.claude/CLAUDE.md itself, so APPEND_SYSTEM.md is not written and an earlier copy is removed', () => {
  const { home, repo } = fixture()
  const piSettings = join(home, '.pi/agent/settings.json')
  const append = join(home, '.pi/agent/APPEND_SYSTEM.md')
  try {
    syncUser({ home, repo })
    assert.ok(existsSync(append))
    writeFileSync(piSettings, JSON.stringify({ packages: ['npm:pi-code@1.10.2'] }))
    assert.ok(syncUser({ home, repo }).changed.includes('.pi/agent/APPEND_SYSTEM.md'))
    assert.ok(!existsSync(append))
    assert.deepEqual(syncUser({ home, repo }).changed, [])
    // 只載入部分 extension 時不確定 context-imports 在不在：寧可重複也不要缺
    writeFileSync(piSettings, JSON.stringify({ packages: [{ source: 'npm:pi-code', extensions: ['+extensions/claude-rules.ts'] }] }))
    syncUser({ home, repo })
    assert.ok(existsSync(append))
    writeFileSync(piSettings, '{ broken')
    syncUser({ home, repo })
    assert.ok(existsSync(append))
  } finally { done(home, repo) }
})

test('withHome false skips user rules but keeps agents, and leaves earlier rule copies alone', () => {
  const { home, repo, rules } = fixture()
  try {
    writeFileSync(join(rules, 'git.md'), 'Commit carefully.\n')
    syncUser({ home, repo, withHome: false })
    assert.ok(existsSync(join(home, '.codex/agents/reviewer.toml')))
    assert.ok(existsSync(join(agy(home), 'plugin.json')))
    assert.ok(!existsSync(join(home, '.codex/AGENTS.md')))
    assert.ok(!existsSync(join(home, '.pi/agent/APPEND_SYSTEM.md')))
    assert.ok(!existsSync(join(agy(home), 'rules')))
    syncUser({ home, repo })
    assert.ok(existsSync(join(agy(home), 'rules/git.md')))
    assert.deepEqual(syncUser({ home, repo, withHome: false }).changed, [])
    assert.ok(existsSync(join(agy(home), 'rules/git.md')))
    assert.ok(existsSync(join(home, '.codex/AGENTS.md')))
  } finally { done(home, repo) }
})

test('sync produces guidance and read-only agents from repo sources, with no skill mirrors', () => {
  const { home, repo } = fixture()
  try {
    assert.ok(syncUser({ home, repo, mcpNames: ['example-mcp'] }).changed.length > 0)
    assert.deepEqual(syncUser({ home, repo, mcpNames: ['example-mcp'] }).changed, [])
    const agent = readFileSync(join(home, '.codex/agents/reviewer.toml'), 'utf8')
    assert.ok(agent.includes('sandbox_mode = "read-only"'))
    assert.ok(agent.replace(/\\+/g, '/').includes('plugharbor/runtime.md'))
    assert.ok(agent.includes('[mcp_servers."example-mcp"]\ncommand = "disabled-by-reviewer-policy"\nenabled = false'))
    assert.ok(!agent.includes('model = "opus"'))
    const codex = readFileSync(join(home, '.codex/AGENTS.md'), 'utf8')
    assert.ok(codex.startsWith('<!-- plugharbor:generated -->'))
    assert.ok(codex.includes('Use Traditional Chinese.'))
    assert.ok(readFileSync(join(home, '.pi/agent/APPEND_SYSTEM.md'), 'utf8').startsWith('<!-- plugharbor:generated -->'))
    const agyRoot = readFileSync(join(agy(home), 'rules/plugharbor-root.md'), 'utf8')
    assert.ok(agyRoot.startsWith('---\ntrigger: always_on\n---\n'), agyRoot)
    assert.ok(agyRoot.includes('Use Traditional Chinese.'), agyRoot)
    assert.equal(JSON.parse(readFileSync(join(agy(home), 'plugin.json'), 'utf8')).name, 'plugharbor-home')
    assert.ok(existsSync(join(home, '.codex/plugharbor-manifest.json')))
    assert.ok(!existsSync(join(home, '.agents')), 'no skill mirror')
    assert.ok(!existsSync(join(agy(home), 'skills')), 'no agy skill mirror')
  } finally { done(home, repo) }
})

test('foreign files and manual edits are preserved; ownership does not allow silent overwrites', () => {
  const { home, repo } = fixture()
  try {
    mkdirSync(join(home, '.agents/skills/other'), { recursive: true })
    writeFileSync(join(home, '.agents/skills/other/SKILL.md'), 'foreign')
    syncUser({ home, repo })
    writeFileSync(join(home, '.codex/agents/reviewer.toml'), 'manual edit')
    assert.throws(() => syncUser({ home, repo }), /手動修改|conflict/)
    assert.equal(readFileSync(join(home, '.codex/agents/reviewer.toml'), 'utf8'), 'manual edit')
    assert.equal(readFileSync(join(home, '.agents/skills/other/SKILL.md'), 'utf8'), 'foreign')
  } finally { done(home, repo) }
})

test('相同內容不代表歸屬，重裝也不能認領既有檔或 profile 的信任紀錄', () => {
  const { home, repo } = fixture()
  try {
    const codex = join(home, '.codex')
    const profile = 'claude-coop.config.toml'
    const trust = readFileSync(join(here, '..', profile), 'utf8') + '\n[hooks.state]\ntrusted = "fixture"\n'
    mkdirSync(codex)
    writeFileSync(join(codex, profile), trust)
    mkdirSync(agy(home), { recursive: true })
    const plugin = join(agy(home), 'plugin.json')
    writeFileSync(plugin, JSON.stringify({ name: 'plugharbor-home', description: 'User-level rules generated from plugharbor', version: '1.0.0' }, null, 2))
    for (let i = 0; i < 2; i++) {
      installSupport({ home, repo })
      syncUser({ home, repo })
    }
    const { files } = JSON.parse(readFileSync(join(codex, 'plugharbor-manifest.json')))
    assert.ok(files['.codex/AGENTS.md'])
    assert.equal(files['.gemini/config/plugins/plugharbor-home/plugin.json'], undefined)
    assert.equal(files['.codex/' + profile], undefined)
    assert.equal(readFileSync(join(codex, profile), 'utf8'), trust)
  } finally { done(home, repo) }
})

test('migrates claude-home generated files', () => {
  const { home, repo } = fixture()
  try {
    const files = {
      '.agents/skills/config-doctor/SKILL.md': 'old mirror',
      '.gemini/config/plugins/claude-home/skills/config-doctor/SKILL.md': 'old agy mirror',
      '.gemini/config/plugins/claude-home/plugin.json': '{}',
      '.codex/AGENTS.md': 'legacy agents',
      '.agents/skills/edited/SKILL.md': 'was generated',
    }
    const manifest = { files: {}, mcpNames: [] }
    for (const [rel, body] of Object.entries(files)) {
      mkdirSync(join(home, rel, '..'), { recursive: true })
      writeFileSync(join(home, rel), body)
      manifest.files[rel] = sha(body)
    }
    writeFileSync(join(home, '.agents/skills/edited/SKILL.md'), 'user modified this')
    writeFileSync(join(home, '.agents/skills/unlisted.md'), 'not in manifest')
    writeFileSync(join(home, '.codex/claude-home-manifest.json'), JSON.stringify(manifest))
    const result = syncUser({ home, repo })
    assert.ok(!existsSync(join(home, '.agents/skills/config-doctor/SKILL.md')))
    assert.ok(!existsSync(join(home, '.gemini/config/plugins/claude-home/skills/config-doctor/SKILL.md')))
    assert.ok(!existsSync(join(home, '.gemini/config/plugins/claude-home')), 'emptied legacy plugin dir removed')
    assert.equal(readFileSync(join(home, '.agents/skills/edited/SKILL.md'), 'utf8'), 'user modified this')
    assert.equal(readFileSync(join(home, '.agents/skills/unlisted.md'), 'utf8'), 'not in manifest')
    assert.deepEqual(result.kept, ['.agents/skills/edited/SKILL.md'])
    assert.ok(!existsSync(join(home, '.codex/claude-home-manifest.json')))
    const next = JSON.parse(readFileSync(join(home, '.codex/plugharbor-manifest.json'), 'utf8'))
    assert.ok(next.files['.codex/AGENTS.md'])
    assert.ok(readFileSync(join(home, '.codex/AGENTS.md'), 'utf8').includes('plugharbor:generated'))
    assert.deepEqual(syncUser({ home, repo }).changed, [])
  } finally { done(home, repo) }
})

test('migration replaces legacy claude-home hooks when installing support', () => {
  const { home, repo } = fixture()
  try {
    mkdirSync(join(home, '.codex'), { recursive: true })
    writeFileSync(join(home, '.codex/hooks.json'), JSON.stringify({ hooks: {
      SessionStart: [{ hooks: [{ type: 'command', command: "node '/h/.codex/support/claude-home/session-start.mjs'", timeout: 10 }] }],
      Stop: [{ hooks: [{ type: 'command', command: 'foreign-hook' }] }],
    } }))
    installSupport({ home, repo })
    const text = readFileSync(join(home, '.codex/hooks.json'), 'utf8')
    assert.ok(!text.includes('claude-home'))
    assert.ok(text.includes('foreign-hook'))
    assert.ok(text.replace(/\\+/g, '/').includes('/plugharbor/session-start.mjs'))
  } finally { done(home, repo) }
})

test('support installation merges hooks, preserves foreign hooks, and is idempotent', () => {
  const { home, repo } = fixture()
  try {
    mkdirSync(join(home, '.codex'), { recursive: true })
    writeFileSync(join(home, '.codex/hooks.json'), JSON.stringify({ hooks: { Stop: [{ hooks: [{ type: 'command', command: 'foreign-hook' }] }] } }))
    installSupport({ home, repo })
    const first = readFileSync(join(home, '.codex/hooks.json'), 'utf8')
    installSupport({ home, repo })
    assert.equal(readFileSync(join(home, '.codex/hooks.json'), 'utf8'), first)
    assert.ok(first.includes('foreign-hook'))
    assert.ok(first.includes('tool-policy.mjs'))
    assert.ok(JSON.parse(first).hooks.PostToolUse[0].hooks[0].command.includes('loop-guard.mjs'))
    const stop = JSON.parse(first).hooks.Stop
    assert.equal(stop.length, 2, 'foreign Stop hook kept beside notify.mjs')
    assert.ok(stop[1].hooks[0].command.includes('notify.mjs'))
    const hooks = JSON.parse(readFileSync(join(agy(home), 'hooks.json'), 'utf8'))
    assert.ok(hooks['plugharbor-notify'].Stop[0].command.includes('notify.mjs'))
    assert.ok(existsSync(join(home, '.codex/support/plugharbor/runtime.md')))
    assert.ok(existsSync(join(home, '.codex/claude-coop.config.toml')))
  } finally { done(home, repo) }
})

test('Git guard denies dangerous commands without executing them and permits scoped staging', () => {
  for (const command of ['git add -vA', 'git clean -d --force', 'git push -vf origin main', 'git push origin +main', "bash -lc 'git add .'", 'git add .', 'git -C repo add -A', 'git add --all', 'git push origin main --force', 'git --no-pager tag v1', 'git reset --hard', 'git clean -fd', 'git push origin --delete main']) {
    assert.ok(inspectCommand(command), command)
  }
  for (const command of ['git status --short', 'git add file.md', 'git -C repo push origin feature/x', 'git tag --list', 'git log --oneline', 'printf "git add ."', 'echo git add .', "echo ';' git add .", "printf '%s' ';' git add .", "printf '%s\\n' git add ."]) {
    assert.equal(inspectCommand(command), null, command)
  }
})

test('sync removes deleted owned sources but preserves manual files', () => {
  const { home, repo } = fixture()
  try {
    syncUser({ home, repo })
    rmSync(join(repo, 'plugins/governance/agents/reviewer.md'))
    syncUser({ home, repo })
    assert.throws(() => readFileSync(join(home, '.codex/agents/reviewer.toml')), /ENOENT/)
    writeFileSync(join(home, '.codex/AGENTS.md'), '')
    assert.throws(() => syncUser({ home, repo }), /conflict/)
  } finally { done(home, repo) }
})

test('installation detects modified hook matcher instead of silently disabling protection', () => {
  const { home, repo } = fixture()
  try {
    installSupport({ home, repo })
    const path = join(home, '.codex/hooks.json')
    const value = JSON.parse(readFileSync(path, 'utf8'))
    value.hooks.PreToolUse[0].matcher = 'NeverMatch'
    writeFileSync(path, JSON.stringify(value))
    const runtime = join(home, '.codex/support/plugharbor/runtime.md')
    rmSync(runtime)
    assert.throws(() => installSupport({ home, repo }), /hook conflict/)
    assert.ok(!existsSync(runtime), '應先核對 hook，再更新支援檔')
  } finally { done(home, repo) }
})

test('installation migrates own hooks whose only difference is the node path', () => {
  const { home, repo } = fixture()
  try {
    installSupport({ home, repo })
    const path = join(home, '.codex/hooks.json')
    const value = JSON.parse(readFileSync(path, 'utf8'))
    const hook = value.hooks.PreToolUse[0].hooks[0]
    const current = hook.command
    hook.command = current.replace(/^('[^']*'|"[^"]*"|\S+)/, "'/opt/homebrew/Cellar/node/0.0.1/bin/node'")
    writeFileSync(path, JSON.stringify(value))
    // 模擬舊版安裝器確實寫過這個 node 路徑。
    const manifest = join(home, '.codex/plugharbor-manifest.json')
    const state = JSON.parse(readFileSync(manifest))
    state.codexHooks.PreToolUse.handler.command = hook.command
    writeFileSync(manifest, JSON.stringify(state))
    installSupport({ home, repo })
    assert.equal(JSON.parse(readFileSync(path, 'utf8')).hooks.PreToolUse[0].hooks[0].command, current)
    assert.equal(JSON.parse(readFileSync(manifest)).codexHooks.PreToolUse.handler.command, current)
    writeFileSync(path, JSON.stringify(value))
    assert.throws(() => installSupport({ home, repo }), /hook conflict/)
    assert.deepEqual(JSON.parse(readFileSync(path)), value)
  } finally { done(home, repo) }
})

test('重裝保留同組第三方 hook，沒有安裝紀錄就不補認領', () => {
  const { home, repo } = fixture()
  try {
    installSupport({ home, repo })
    const path = join(home, '.codex/hooks.json')
    const manifest = join(home, '.codex/plugharbor-manifest.json')
    const value = JSON.parse(readFileSync(path))
    value.hooks.Stop[0].hooks.push({ type: 'command', command: 'node /other/support/plugharbor/notify.mjs' })
    writeFileSync(path, JSON.stringify(value))
    installSupport({ home, repo })
    assert.equal(readFileSync(path, 'utf8'), JSON.stringify(value))
    const state = JSON.parse(readFileSync(manifest))
    assert.ok(state.codexHooks.Stop)
    delete state.codexHooks
    writeFileSync(manifest, JSON.stringify(state))
    installSupport({ home, repo })
    assert.deepEqual(JSON.parse(readFileSync(manifest)).codexHooks, {})
    assert.equal(readFileSync(path, 'utf8'), JSON.stringify(value))
  } finally { done(home, repo) }
})

test('hook command changes warn that Codex trust must be renewed', () => {
  const { home, repo } = fixture()
  const messages = []
  const original = console.error
  console.error = message => messages.push(String(message))
  try {
    installSupport({ home, repo })
    assert.ok(messages.some(m => m.includes('/hooks')), 'new hooks should ask to re-trust')
    messages.length = 0
    installSupport({ home, repo })
    assert.equal(messages.length, 0, 'unchanged hooks should stay quiet')
  } finally { console.error = original; done(home, repo) }
})

test('migration only rewrites a node interpreter prefix, never a foreign wrapper', () => {
  const { home, repo } = fixture()
  try {
    installSupport({ home, repo })
    const path = join(home, '.codex/hooks.json')
    const value = JSON.parse(readFileSync(path, 'utf8'))
    const hook = value.hooks.PreToolUse[0].hooks[0]
    hook.command = hook.command.replace(/^('[^']*'|"[^"]*"|\S+)/, "'/usr/bin/env' bash -c")
    writeFileSync(path, JSON.stringify(value))
    assert.throws(() => installSupport({ home, repo }), /hook conflict/)
  } finally { done(home, repo) }
})

test('installation preserves runtime hook trust appended to the cooperation profile', () => {
  const { home, repo } = fixture()
  try {
    installSupport({ home, repo })
    const path = join(home, '.codex/claude-coop.config.toml')
    const body = readFileSync(path, 'utf8') + '\n[hooks.state]\ntrusted = "fixture"\n'
    writeFileSync(path, body)
    installSupport({ home, repo })
    assert.equal(readFileSync(path, 'utf8'), body)
  } finally { done(home, repo) }
})

test('installation keeps runtime hook trust when the profile and template differ only in line endings', () => {
  const { home, repo } = fixture()
  try {
    installSupport({ home, repo })
    const path = join(home, '.codex/claude-coop.config.toml')
    // Windows 的 autocrlf 讓範本是 CRLF、Codex 寫回的 profile 是 LF（反之亦然）
    const body = readFileSync(path, 'utf8').replace(/\r?\n/g, '\r\n') + '\n[hooks.state]\ntrusted = "fixture"\n'
    writeFileSync(path, body)
    installSupport({ home, repo })
    assert.equal(readFileSync(path, 'utf8'), body)
  } finally { done(home, repo) }
})

const scopedSamples = [
  ['block.md', 'paths:\n  # not a pattern\n  - "**/*.cs" # code\n  - \'**/*.csproj\'', '**/*.cs,**/*.csproj'],
  ['inline.md', 'paths: ["**/*.md", \'**/*.mdx\'] # docs', '**/*.md,**/*.mdx'],
  ['crlf.md', 'paths:\n  - "**/*.py"\n# unrelated comment', '**/*.py'],
  ['indentless.md', 'paths: # selector\n- "**/*.vue"\n- "**/stores/**/*.ts"', '**/*.vue,**/stores/**/*.ts'],
  ['plain.md', 'paths: [src/**/*.js, tests/*.mjs]', 'src/**/*.js,tests/*.mjs'],
]

test('agy translates scoped rules to glob triggers and keeps global safety rules always on', () => {
  const { home, repo, rules } = fixture()
  try {
    for (const [name, meta] of scopedSamples) {
      const raw = `---\n${meta}\n---\nRule body.\n`
      writeFileSync(join(rules, name), name === 'crlf.md' ? raw.replace(/\n/g, '\r\n') : raw)
    }
    writeFileSync(join(rules, 'git-safety.md'), 'Global safety.\n')
    syncUser({ home, repo })
    for (const [name, , globs] of scopedSamples) {
      const out = readFileSync(join(agy(home), 'rules', name), 'utf8')
      assert.ok(out.includes('trigger: glob\n'), out)
      assert.ok(out.includes(`globs: ${JSON.stringify(globs)}\n`), out)
      assert.ok(!/^paths:/m.test(out), out)
      assert.ok(!out.includes('not a pattern'), out)
      assert.ok(out.endsWith('Rule body.\n'), out)
    }
    assert.equal(readFileSync(join(agy(home), 'rules/git-safety.md'), 'utf8'), '---\ntrigger: always_on\n---\nGlobal safety.\n')
    const codex = readFileSync(join(home, '.codex/AGENTS.md'), 'utf8')
    assert.ok(codex.includes('- "**/*.cs" # code'))
    assert.ok(codex.includes('Global safety.'))
    const pi = readFileSync(join(home, '.pi/agent/APPEND_SYSTEM.md'), 'utf8')
    assert.ok(!pi.includes('Global safety.'))
    assert.ok(!pi.includes('- "**/*.cs" # code'))
  } finally { done(home, repo) }
})

test('parses CRLF rule frontmatter', () => {
  const lf = fixture(), crlf = fixture()
  try {
    for (const [name, meta] of scopedSamples) {
      const raw = `---\n${meta}\n---\nRule body.\n`
      writeFileSync(join(lf.rules, name), raw)
      writeFileSync(join(crlf.rules, name), raw.replace(/\n/g, '\r\n'))
    }
    writeFileSync(join(lf.rules, 'plain-global.md'), '---\ndescription: x\n---\nBody.\n')
    writeFileSync(join(crlf.rules, 'plain-global.md'), '---\r\ndescription: x\r\n---\r\nBody.\r\n')
    syncUser({ home: lf.home, repo: lf.repo })
    syncUser({ home: crlf.home, repo: crlf.repo })
    for (const name of [...scopedSamples.map(s => s[0]), 'plain-global.md']) {
      const a = readFileSync(join(agy(lf.home), 'rules', name), 'utf8')
      const b = readFileSync(join(agy(crlf.home), 'rules', name), 'utf8')
      assert.equal(b, a, name)
      assert.ok(!b.includes('\r'), name)
    }
    assert.ok(readFileSync(join(agy(crlf.home), 'rules/plain-global.md'), 'utf8').includes('trigger: always_on'))
  } finally { done(lf.home, lf.repo, crlf.home, crlf.repo) }
})

test('invalid scoped rule selectors fail closed without emitting an always-on rule', () => {
  for (const paths of ['paths: []', 'paths: "**/*.cs"', 'paths:\n  - {bad: value}', 'paths: ["**/*.cs",', 'paths:\n  - "**/*.cs"\npaths: ["**/*.py"]', 'paths:\n  - ""', 'paths:\n  - "**/*,*.cs"', '"paths": ["**/*.cs"]', '  paths: ["**/*.cs"]', 'paths: ["**/*.cs"]\ntrigger: always_on', 'paths: ["**/*.cs"]\nglobs: "**/*"', 'paths: [*alias]', 'paths: [true]', 'paths: [123]', '"\\u0070aths": ["**/*.cs"]', '? paths\n: ["**/*.cs"]']) {
    const { home, repo, rules } = fixture()
    try {
      writeFileSync(join(rules, 'scoped.md'), `---\n${paths}\n---\nScoped.\n`)
      assert.throws(() => syncUser({ home, repo }), /paths|glob/)
      assert.throws(() => readFileSync(join(agy(home), 'rules/scoped.md')), /ENOENT/)
    } finally { done(home, repo) }
  }
})

test('manifestKey normalizes Windows separators', () => {
  assert.equal(manifestKey('.codex\\agents\\a.toml'), '.codex/agents/a.toml')
  assert.equal(manifestKey('.codex/AGENTS.md'), '.codex/AGENTS.md')
})

test('legacy manifest with backslash keys is still migrated', () => {
  const { home, repo } = fixture()
  try {
    mkdirSync(join(home, '.agents/skills/x'), { recursive: true })
    writeFileSync(join(home, '.agents/skills/x/SKILL.md'), 'old')
    mkdirSync(join(home, '.codex'), { recursive: true })
    writeFileSync(join(home, '.codex/claude-home-manifest.json'), JSON.stringify({ files: { '.agents\\skills\\x\\SKILL.md': sha('old') } }))
    syncUser({ home, repo })
    assert.ok(!existsSync(join(home, '.agents/skills/x/SKILL.md')))
  } finally { done(home, repo) }
})

test('CLI --install reports kept legacy files, and --repo needs a value', () => {
  const { home, repo } = fixture()
  try {
    mkdirSync(join(home, '.agents/skills/edited'), { recursive: true })
    mkdirSync(join(home, '.codex'), { recursive: true })
    writeFileSync(join(home, '.agents/skills/edited/SKILL.md'), 'user modified')
    writeFileSync(join(home, '.codex/claude-home-manifest.json'), JSON.stringify({ files: { '.agents/skills/edited/SKILL.md': sha('original') } }))
    const cli = fileURLToPath(new URL('../sync-user.mjs', import.meta.url))
    const env = { ...process.env, HOME: home, USERPROFILE: home, PATH: '/nonexistent' }
    const run = args => spawnSync(process.execPath, [cli, ...args], { env, encoding: 'utf8' })
    const r = run(['--install', '--repo', repo])
    assert.equal(r.status, 0, r.stderr)
    assert.ok(r.stderr.includes('.agents/skills/edited/SKILL.md'), r.stderr)
    assert.equal(readFileSync(join(home, '.agents/skills/edited/SKILL.md'), 'utf8'), 'user modified')
    const bad = run(['--repo'])
    assert.notEqual(bad.status, 0)
    assert.ok(bad.stderr.includes('--repo'))
  } finally { done(home, repo) }
})

test('CLI --home 指定目標，不靠 node 的 homedir()（Windows 上它讀 USERPROFILE、不讀 HOME）', () => {
  const { home, repo } = fixture()
  const other = mkdtempSync(join(tmpdir(), 'other-home-'))
  try {
    const cli = fileURLToPath(new URL('../sync-user.mjs', import.meta.url))
    const env = { ...process.env, HOME: other, USERPROFILE: other, PATH: '/nonexistent' }
    const r = spawnSync(process.execPath, [cli, '--install', '--quiet', '--repo', repo, '--home', home], { env, encoding: 'utf8' })
    assert.equal(r.status, 0, r.stderr)
    assert.ok(existsSync(join(home, '.codex/hooks.json')))
    assert.ok(!existsSync(join(other, '.codex')))
  } finally { done(home, repo); rmSync(other, { recursive: true, force: true }) }
})

test('notification script resolves from the recorded repo, then legacy path, else null', () => {
  const { home, repo } = fixture()
  try {
    assert.equal(notificationScript(home), null)
    mkdirSync(join(home, '.claude/hooks'), { recursive: true })
    writeFileSync(join(home, '.claude/hooks/notification.sh'), '')
    assert.equal(notificationScript(home), join(home, '.claude/hooks/notification.sh'))
    mkdirSync(join(home, '.codex/support/plugharbor'), { recursive: true })
    writeFileSync(join(home, '.codex/support/plugharbor/repo'), repo)
    assert.equal(notificationScript(home), join(home, '.claude/hooks/notification.sh'), 'repo script missing -> legacy')
    mkdirSync(join(repo, 'plugins/guardrails/hooks'), { recursive: true })
    writeFileSync(join(repo, 'plugins/guardrails/hooks/notification.sh'), '')
    assert.equal(notificationScript(home), join(repo, 'plugins/guardrails/hooks/notification.sh'))
  } finally { done(home, repo) }
})

test('loop-guard wrapper resolves the repo script and relays its output', () => {
  const { home, repo } = fixture()
  try {
    assert.equal(loopGuardScript(home), null)
    mkdirSync(join(home, '.codex/support/plugharbor'), { recursive: true })
    writeFileSync(join(home, '.codex/support/plugharbor/repo'), repo)
    assert.equal(loopGuardScript(home), null, 'repo script missing -> null')
    const real = resolve(here, '../../..')
    writeFileSync(join(home, '.codex/support/plugharbor/repo'), real)
    assert.equal(loopGuardScript(home), join(real, 'plugins/guardrails/hooks/loop-guard.py'))
    const transcript = join(home, 'rollout.jsonl')
    const outputs = [1, 2, 3].map(i => {
      const item = { type: 'CommandExecution', id: `exec-${i}`, status: 'failed', exit_code: 1 }
      writeFileSync(transcript, JSON.stringify({ type: 'event_msg', payload: { type: 'item_completed', item } }) + '\n', { flag: 'a' })
      const payload = { session_id: 'c1', turn_id: 't1', hook_event_name: 'PostToolUse', tool_name: 'Bash', tool_use_id: `exec-${i}`, tool_input: { command: 'ls' }, tool_response: 'ls: x: No such file or directory\n', transcript_path: transcript }
      const r = spawnSync(process.execPath, [join(here, '../loop-guard.mjs')], { input: JSON.stringify(payload), encoding: 'utf8', env: { ...process.env, HOME: home, USERPROFILE: home } })
      assert.equal(r.status, 0, r.stderr)
      return r.stdout
    })
    assert.equal(outputs[0], '')
    assert.equal(outputs[1], '')
    assert.equal(JSON.parse(outputs[2]).hookSpecificOutput.hookEventName, 'PostToolUse')
  } finally { done(home, repo) }
})
