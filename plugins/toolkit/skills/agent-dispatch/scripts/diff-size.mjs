#!/usr/bin/env node
// 審查材料大檔檢查：單行或機器產生的大檔（minified／單行 JSON、lock、快照）會讓整份 diff 暴肥、審查者讀不完。
// 處理方式見 ../references/review-prompt.md「大檔先排除」。
//   node diff-size.mjs <diff 檔>    exit 0 沒有超標、1 有超標（逐檔列出）、2 讀不到或不是 git diff
import { readFileSync, statSync } from 'node:fs'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

export const MAX_FILE_BYTES = 100_000
export const MAX_LINE_BYTES = 5000

// 檔頭 `diff --git a/<路徑> b/<路徑>`（可能帶引號）；兩邊同名才拆得準，改名等其他情況原樣顯示
const fileOf = header => header.match(/^diff --git "?a\/(.+?)"? "?b\/\1"?$/)?.[1] ?? header.slice('diff --git '.length)

export function oversized(text) {
  return text.split(/^(?=diff --git )/m).filter(s => s.startsWith('diff --git ')).map(s => ({
    file: fileOf(s.slice(0, s.indexOf('\n')).trimEnd()),
    bytes: Buffer.byteLength(s),
    line: s.split('\n').reduce((max, l) => Math.max(max, Buffer.byteLength(l)), 0),
  })).filter(f => f.bytes > MAX_FILE_BYTES || f.line > MAX_LINE_BYTES)
}

const kb = n => `${Math.ceil(n / 1000)} KB`
const describe = list => list.map(f => `  ${f.file}（diff ${kb(f.bytes)}，最長行 ${kb(f.line)}）`).join('\n')

// 派工前的提醒：看 prompt 本身，以及它引用的 .diff／.patch 檔（相對路徑以 cwd 為準；含空白或非 ASCII 的路徑抓不到）。
// 只提醒，不擋：任何錯誤都回 null，不能讓派工失敗。
export function diffWarning(prompt, cwd) {
  try { return warn(prompt, cwd) } catch { return null }
}

// 開頭的 lookbehind 不能拿掉：沒有它，長串無空白內容（base64、貼上的單行資料）會比對成二次方時間
const REF = /(?<![\w./\\:@+~-])[\w./\\:@+~-]+\.(?:diff|patch)\b/g

function warn(prompt, cwd) {
  const texts = [prompt]
  for (const path of new Set((prompt.match(REF) ?? []).map(ref => resolve(cwd, ref)))) {
    // 只讀一般檔（目錄、FIFO 略過）；提到但不存在（例如叫對方去產生）也略過
    try { if (statSync(path).isFile()) texts.push(readFileSync(path, 'utf8')) } catch { /* 略過 */ }
  }
  const list = texts.flatMap(oversized)
  if (!list.length) return null
  return `[派工] 注意：材料裡有 ${list.length} 個超標的大檔，對方可能讀很久或讀不完：\n${describe(list.slice(0, 5))}\n機器產生或單行的檔先用 ':(top,exclude)<路徑>' 排除、改附摘要（agent-dispatch 的 references/review-prompt.md「大檔先排除」）；prompt 已叫對方不要讀就忽略。`
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  let text = null
  try { text = readFileSync(process.argv[2], 'utf8') } catch (e) { console.error(`讀不到 diff 檔：${e.message}`) }
  if (text !== null && !/^diff --git /m.test(text)) console.error('內容不是 git diff（沒有任何 diff --git 行），無法檢查')
  if (text === null || !/^diff --git /m.test(text)) process.exitCode = 2
  else {
    const list = oversized(text)
    console.log(list.length ? `超標 ${list.length} 檔：\n${describe(list)}` : '沒有超標的檔')
    process.exitCode = list.length ? 1 : 0
  }
}
