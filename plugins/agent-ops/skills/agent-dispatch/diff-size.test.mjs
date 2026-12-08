import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { delimiter, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { MAX_FILE_BYTES, MAX_LINE_BYTES, oversized, diffWarning } from './scripts/diff-size.mjs'

const here = p => fileURLToPath(new URL(p, import.meta.url))
const section = (file, lines) => `diff --git a/${file} b/${file}\n--- a/${file}\n+++ b/${file}\n@@ -1 +1 @@\n${lines.join('\n')}\n`
const small = section('src/a.js', ['-a', '+b'])
const longLine = section('i18n/ui.json', ['+' + 'x'.repeat(MAX_LINE_BYTES)])
const bigFile = section('package-lock.json', Array(MAX_FILE_BYTES / 100 + 1).fill('+' + 'y'.repeat(100)))
const dir = () => mkdtempSync(join(tmpdir(), 'diff-size-'))

test('oversized 只列單行過長或單檔過大的檔', () => {
  assert.deepEqual(oversized(small + longLine + bigFile).map(f => f.file), ['i18n/ui.json', 'package-lock.json'])
  assert.deepEqual(oversized(small), [])
})

test('單行長度算 bytes，不是字元數', () => {
  assert.equal(oversized(section('zh.json', ['+' + '字'.repeat(MAX_LINE_BYTES / 2)])).length, 1)
})

test('diffWarning：prompt 引用的 .diff／.patch（相對 cwd 或絕對路徑）超標就警告', () => {
  const d = dir()
  writeFileSync(join(d, 'full.diff'), small + longLine)
  assert.match(diffWarning('對象：diff 檔 full.diff（範圍 A..B）', d), /i18n\/ui\.json/)
  assert.match(diffWarning(`讀 ${join(d, 'full.diff')}`, tmpdir()), /i18n\/ui\.json/)
})

test('diffWarning：diff 直接貼在 prompt 裡也警告', () => {
  assert.match(diffWarning(`審這份：\n${longLine}`, dir()), /i18n\/ui\.json/)
})

test('diffWarning：沒超標、引用的檔不存在都不警告', () => {
  const d = dir()
  writeFileSync(join(d, 'ok.diff'), small)
  assert.equal(diffWarning('看 ok.diff 與 gone.patch', d), null)
})

test('diffWarning：長串無空白內容不能卡住派工', { timeout: 20_000 }, () => {
  const start = Date.now()
  assert.equal(diffWarning('A'.repeat(300_000), dir()), null)
  assert.ok(Date.now() - start < 2000, `花了 ${Date.now() - start} ms`)
})

test('diffWarning：同一個檔用不同寫法引用只算一次；引用到目錄不拋錯', () => {
  const d = dir()
  writeFileSync(join(d, 'big.diff'), longLine)
  mkdirSync(join(d, 'dir.diff'))
  assert.match(diffWarning(`big.diff ./big.diff ${join(d, 'big.diff')} dir.diff`, d), /有 1 個超標/)
})

test('oversized 的檔名：含 b/ 目錄、空白、引號', () => {
  const names = ['x b/y.json', 'a b/c d.json']
  assert.deepEqual(oversized(names.map(n => section(n, ['+' + 'x'.repeat(MAX_LINE_BYTES)])).join('')).map(f => f.file), names)
  assert.equal(oversized(`diff --git "a/q\\t.json" "b/q\\t.json"\n+${'x'.repeat(MAX_LINE_BYTES)}\n`)[0].file, 'q\\t.json')
})

test('CLI：沒超標 0、超標 1、讀不到或不是 git diff 2', () => {
  const d = dir()
  const run = (name, text) => {
    if (text !== undefined) writeFileSync(join(d, name), text)
    return spawnSync(process.execPath, [here('./scripts/diff-size.mjs'), join(d, name)], { encoding: 'utf8' })
  }
  assert.equal(run('ok.diff', small).status, 0)
  const over = run('big.diff', small + longLine)
  assert.equal(over.status, 1)
  assert.match(over.stdout, /i18n\/ui\.json/)
  assert.equal(run('missing.diff').status, 2)
  assert.equal(run('empty.diff', '').status, 2)
})

test('ask.mjs 啟動前在 stderr 警告', () => {
  const d = dir()
  writeFileSync(join(d, 'full.diff'), longLine)
  writeFileSync(join(d, 'p.md'), '審 full.diff')
  // 空 PATH：沒有任何候選 CLI 可派，只驗警告
  const r = spawnSync(process.execPath, [here('./scripts/ask.mjs'), '--tier', 'top', '--cwd', d, '--state', join(d, 's.json'), join(d, 'p.md')],
    { encoding: 'utf8', env: { PATH: d, HOME: d, XDG_STATE_HOME: d } })
  assert.match(r.stderr, /i18n\/ui\.json/)
  assert.equal(r.status, 75, r.stderr)  // 警告後照常走派工流程（這裡沒有候選）
})

// 安裝快取只有 plugin 目錄；在 repo 內缺檔仍要失敗
const inRepo = existsSync(here('../../../../.claude-plugin/marketplace.json'))
const assertThresholds = f => {
  const kb = `${MAX_FILE_BYTES / 1000} KB`, line = `${MAX_LINE_BYTES.toLocaleString('en-US')} bytes`
  const text = readFileSync(here(f), 'utf8')
  assert.ok(text.includes(kb) && text.includes(line), `${f} 要寫到 ${kb} 與 ${line}`)
}

test('文件寫的門檻與腳本一致', () => assertThresholds('./references/review-prompt.md'))

test('workspace 的 unattended 寫的門檻與腳本一致', { skip: !inRepo && '不在 plugharbor repo 內（安裝快取讀不到 workspace plugin）' },
  () => assertThresholds('../../../workspace/skills/unattended/SKILL.md'))

test('bg.mjs start 派出前在 stderr 警告（相對路徑以 worktree 為準），stdout 末行不變', { skip: process.platform === 'win32' }, () => {
  const d = dir()
  const git = (...a) => spawnSync('git', ['-C', d, '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', ...a])
  git('init', '-q'); git('commit', '-q', '--allow-empty', '-m', 'init')
  writeFileSync(join(d, 'full.diff'), longLine)
  writeFileSync(join(d, 'p.md'), '審 full.diff')
  const bin = join(d, 'bin')
  mkdirSync(bin)
  writeFileSync(join(bin, 'codex'), '#!/bin/sh\nexit 0\n', { mode: 0o755 })
  const r = spawnSync(process.execPath, [here('./scripts/bg.mjs'), 'start', '--worktree', d, '--name', 'x', '--to', 'codex', '--ws', join(d, 'ws', 'x'), '--state', join(d, 's.json'), join(d, 'p.md')],
    { encoding: 'utf8', env: { PATH: `${bin}${delimiter}${process.env.PATH}`, HOME: d, XDG_STATE_HOME: d, AGENT_DISPATCH_NO_NOTIFY: '1' } })
  assert.equal(r.status, 0, r.stderr)
  assert.match(r.stderr, /i18n\/ui\.json/)
  assert.match(r.stdout.trim().split('\n').at(-1), /^下一步：/)
})
