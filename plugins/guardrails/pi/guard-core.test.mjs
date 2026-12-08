// 本檔在 agent-ops 與 guardrails 是逐位元組相同的副本（共用副本檢查）：
// 規則案例只跑所在 plugin 的 guards/ 裡有的那幾條，並斷言至少跑到一條。
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { PLUGIN_ROOT, judge, toClaude } from "./guard-core.mjs";

const cwd = mkdtempSync(join(tmpdir(), "pi-guard-"));
// 不讀使用者真正的 ~/.claude/guards
process.env.HOME = process.env.USERPROFILE = mkdtempSync(join(tmpdir(), "pi-guard-home-"));

// {guard 檔名: {deny|ask: 一條會命中的指令, pass: 一條放行的指令}}
const RULES = {
  "git-add-all.md": { cmd: "git add -A --dry-run", action: "deny", pass: "git status" },
  "git-destructive.md": { cmd: "git reset --hard HEAD~1", action: "ask", pass: "git status" },
  "herdr-tab-create.md": { cmd: "herdr tab create --cwd /w --no-focus", action: "ask", pass: "herdr tab list" },
  "herdr-pane-run-agent.md": { cmd: "herdr pane run w:p1 claude", action: "deny", pass: "herdr pane run p1 'npm test'" },
  "hc-run-agent.md": { cmd: "hc run --bg claude --model sonnet", action: "deny", pass: "hc ls --all" },
};
const have = readdirSync(join(PLUGIN_ROOT, "guards")).filter((f) => f.endsWith(".md"));

test("pi 工具對應到 Claude 形狀", () => {
  assert.deepEqual(toClaude("bash", { command: "ls" }), { tool_name: "Bash", tool_input: { command: "ls" } });
  assert.deepEqual(toClaude("powershell", { command: "ls" }).tool_name, "Bash");
  assert.deepEqual(toClaude("write", { path: "a", content: "x" }), { tool_name: "Write", tool_input: { content: "x" } });
  assert.deepEqual(toClaude("edit", { path: "a", edits: [{ oldText: "o", newText: "n" }] }).tool_input, { edits: [{ new_string: "n" }] });
  assert.equal(toClaude("read", { path: "a" }), undefined);
});

test("所在 plugin 的 guards 都登記在案例表，且至少跑到一條", () => {
  assert.ok(have.length > 0, "guards/ 沒有任何 guard");
  assert.deepEqual(have.filter((f) => !(f in RULES)), []);
});

for (const [guard, c] of Object.entries(RULES)) {
  if (!have.includes(guard)) continue;
  test(`${guard}：命中回 ${c.action}、一般指令放行`, async () => {
    const v = await judge("bash", { command: c.cmd }, cwd);
    assert.equal(v?.action, c.action);
    assert.match(v.reason, new RegExp(guard.replace(/\.md$/, "")));
    assert.equal(await judge("bash", { command: c.pass }, cwd), undefined);
  });
}

test("非判定工具放行", async () => {
  assert.equal(await judge("read", { path: "git add -A" }, cwd), undefined);
});

test("找不到 python 時 fail-open", async () => {
  const c = Object.entries(RULES).find(([g]) => have.includes(g))[1];
  assert.equal(await judge("bash", { command: c.cmd }, cwd, { pythons: ["no-such-python-xyz"] }), undefined);
});

test("第一個 python 不能用（非零結束、無輸出，如 Windows Store 別名）時改試下一個", async () => {
  const c = Object.entries(RULES).find(([g]) => have.includes(g))[1];
  // node 不認得 -X，exit 9 且 stdout 為空，模擬 Store 別名的 exit 9009
  const v = await judge("bash", { command: c.cmd }, cwd, { pythons: [process.execPath, "python3", "python"] });
  assert.equal(v?.action, c.action);
});
