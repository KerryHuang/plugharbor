import assert from 'node:assert/strict'
import { test } from 'node:test'
import { cellWidth, register, rowBody } from '../config/subagent-row/hooks/register.mjs'

const plain = s => s.replace(/\x1b\[[\d;]*m/g, '')
const agent = { id: 'a1', type: 'general-purpose', model: 'claude-sonnet-5-5', effort: 'medium', label: 'Scan', tokenCount: 42318, columns: 80 }

test('類型、模型簡稱／effort、標籤、token 依序顯示', () => {
  assert.equal(plain(rowBody(agent)), 'general-purpose · sonnet/medium · Scan · 42K')
})

test('有名稱用名稱；沒設 effort 只顯示模型；模型未定顯示 ?', () => {
  assert.equal(plain(rowBody({ ...agent, name: 'scout', effort: undefined })), 'scout · sonnet · Scan · 42K')
  assert.equal(plain(rowBody({ ...agent, model: undefined, effort: undefined })), 'general-purpose · ? · Scan · 42K')
})

test('過長標籤截斷，token 留在欄寬內（中文算兩格）', () => {
  for (const label of ['a very long description '.repeat(10), '掃描很長的說明'.repeat(10)]) {
    const row = plain(rowBody({ ...agent, columns: 60, label }))
    assert.match(row, /… · 42K$/)
    assert.ok(cellWidth(row) <= 60, `${cellWidth(row)} 格：${row}`)
  }
})

test('標籤的換行與控制字元不會撐高或染色整列', () => {
  assert.equal(plain(rowBody({ ...agent, label: 'one\n two\x1b[31m' })), 'general-purpose · sonnet/medium · one two [31m · 42K')
})

test('註冊 AgentRow，只改 body，其他 props 原樣往下傳', () => {
  let hook
  register((event, matcher, fn) => {
    assert.equal(event, 'ui.render')
    assert.deepEqual(matcher, { component: 'AgentRow' })
    hook = fn
  })
  const passed = hook({}, { surface: 'terminal', props: { ...agent, isHidden: true } }, e => e)
  assert.equal(passed.surface, 'terminal')
  assert.equal(passed.props.isHidden, true)
  assert.equal(passed.props.body, rowBody(agent))
})
