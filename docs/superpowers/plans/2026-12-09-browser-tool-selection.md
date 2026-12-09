# 瀏覽器工具分工 實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 驗收／e2e 改用 Playwright MCP 並把通過的案例產成目標專案的 Playwright spec；除錯維持 chrome-devtools；登入後台才用 Claude in Chrome；browser-doctor 能逐項偵測兩個 MCP。

**Architecture:** browser-doctor 加 `--need` 與逐項輸出。新腳本 `emit_spec.py`（中立輸入 `spec-input.json` → `.qa.spec.ts`，清秘密、網址改相對、補訊息斷言）在 lifecycle 與 browser 各放一份並列入 `shared-copies.json`；lifecycle 另有 `qa_spec_input.py` 把 plan／run-ui／verdict 轉成中立輸入。qa-verify 三個 agent 與 browser-surveyor 加 Playwright 工具，Playwright 路徑用 `browser_tabs` 的 `isolatedContext` 隔離、一律依序派；chrome-devtools 留作退路。

**Tech Stack:** Python 3（unittest、PyYAML 只在 lifecycle 端用）、`@playwright/mcp` 0.0.86（實測版）、`@playwright/test`（目標專案既有）、Markdown skill／agent 定義。

**Spec:** `docs/superpowers/specs/2026-12-09-browser-tool-selection-design.md`

## Global Constraints

- 每個 plugin 必須能單獨安裝：emit_spec 兩份副本內容完全相同，列進 `scripts/ci/shared-copies.json`；`emit_spec.py` 只用標準庫（browser 沒有 PyYAML 宣告）。
- 版號：lifecycle `5.1.1 → 6.0.0`、browser `0.8.0 → 0.9.0`、frontend `1.1.0 → 1.1.1`。每個 plugin 在第一個碰到它的 task bump 並開 CHANGELOG 段落，之後只加條目。用 `release-plugin` skill 同步 plugin.json、marketplace.json、根 README。
- CHANGELOG 段落第一行：「起因：使用者 2026-12-09 要求把 Playwright 納入瀏覽器工具分工（設計見 `docs/superpowers/specs/2026-12-09-browser-tool-selection-design.md`）。」
- skill／agent 的 description 不得變長（AGENTS.md「常駐 context 不變胖」）；SKILL.md 300 行以內。
- 公開 repo：不得出現個人絕對路徑、內網 IP、公司名稱；範例網址用 `https://app.example.test`。
- 產出的 spec 不得含帳號、密碼、完整環境網址（設計「反目標」）。
- 每個 commit 前跑 `python3 scripts/ci/validate.py` exit 0；逐檔 `git add`，不用 `-A`、不用 `--no-verify`。
- 改 agents/*.md 後跑 `python3 plugins/lifecycle/scripts/gen-pi-roles.py`，pi/roles 一起 commit。
- Playwright MCP 標準註冊（本計畫起）：`npx -y @playwright/mcp@latest --isolated --headless --viewport-size 1680x1000 --output-dir <絕對暫存路徑>`；Windows `command: cmd`、`args: ["/c", "npx", …]`；MCP 名稱固定 `playwright`。

## 計畫階段實測與補定（2026-12-09，Task 1 寫回設計）

- 工具清單（`mcp__playwright__` 前綴）：`browser_click, browser_close, browser_console_messages, browser_drag, browser_drop, browser_emulate_media, browser_evaluate, browser_file_upload, browser_fill_form, browser_find, browser_handle_dialog, browser_hover, browser_navigate, browser_navigate_back, browser_network_request, browser_network_requests, browser_press_key, browser_resize, browser_run_code_unsafe, browser_select_option, browser_snapshot, browser_tabs, browser_take_screenshot, browser_type, browser_wait_for`。元素參數名 `target`（snapshot ref 如 `e13`）。
- codegen：每個動作回應含 `### Ran Playwright code` 段，接 ```` ```js ```` 圍欄，一行一個 `await …;`；`browser_close` 產 `await browser.close();`、`browser_evaluate` 產 `await page.evaluate('…');`。
- **隔離**：`browser_tabs(action: "new", url, isolatedContext: "<名>")` 建獨立 context，實測 ctx-b 讀不到 ctx-a 的 cookie／localStorage。但所有工具沒有分頁 id、一律作用在「目前分頁」，所以同 session 仍**依序派、不並行**；每個 agent 用自己的 `isolatedContext`，自己登入（runner 因此一定有登入 codegen）。
- **汙染**：預設把快照寫進工作目錄的 `.playwright-mcp/`；標準註冊加 `--output-dir <絕對暫存路徑>`（macOS／Linux `/tmp/playwright-mcp`，Windows 註冊時展開的 `%TEMP%\playwright-mcp`）。doctor 缺此旗標只 WARN。
- **使用者裁決**：spec 從 plan 補訊息斷言（`預期.訊息比對 = 逐字` 且 `預期.訊息` 非空才補；`語意`、畫面斷言、資料斷言不補）。live-drive e2e 在可寫環境、主 session 經使用者確認後可送出；刪除、批次仍禁止。

## Review Focus

1. **秘密以非字面形式進 codegen**：密碼含單引號或反斜線時，codegen 是跳脫後的字串（`'a\'b'`），字面比對換不掉、掃描也抓不到原值。預期：emit_spec 用 JS 字串字面值的解析結果比對，換得掉也掃得到。測試在 Task 3。
2. **網址出現在 goto 以外**：`page.waitForURL('https://app.example.test/x')`、`expect(page).toHaveURL(…)` 也含完整網址。預期：所有字串字面值內的 base URL 前綴都改相對，清完再掃一次 host，殘留就拋錯。測試在 Task 3。
3. **同 session 第二輪驗收**：上一輪 agent 沒關自己的分頁，下一個 agent 的「目前分頁」是別人的。預期：agent 開場一律 `browser_tabs new` 帶自己的 `isolatedContext`，之後每個動作前不切走；收尾 `browser_tabs close` 自己那頁，回報 `分頁已關`。指示寫進 agent 定義，Task 8 的 e2e 連跑兩輪驗。
4. **目標專案 testDir 已有同名 spec**：預期列差異、exit 3、不覆寫，使用者同意後帶 `--force`。測試在 Task 3。
5. **只裝 chrome-devtools 的機器跑 qa-verify**：預期走退路完成驗收、不產 spec、報告註明。Task 8 的 AC-4 驗。

---

### Task 1：設計文件補定

**Files:**
- Modify: `docs/superpowers/specs/2026-12-09-browser-tool-selection-design.md`

- [ ] **Step 1：在「實作者檢查後補定」之後加一節「計畫階段實測與補定（2026-12-09）」**，內容照本計畫同名節；並把「qa-verify 改動 → 隔離」那條的「沒有 `isolatedContext`」改成實測結論（有 isolatedContext、無分頁 id、仍依序派）；狀態列改「已核准」。
- [ ] **Step 2：Commit** `docs(spec): 瀏覽器工具分工補定實測結果與兩項使用者裁決`

### Task 2：browser-doctor 逐項偵測

**Files:**
- Modify: `plugins/browser/scripts/browser-doctor.py`
- Test: `plugins/browser/scripts/test_browser_doctor.py`
- Modify: `plugins/browser/references/browser-setup.md`、`plugins/browser/README.md`（doctor 用法一行）
- Modify: `plugins/browser/CHANGELOG.md`、版號三處（browser → 0.9.0）

**Interfaces:**
- Produces（live-drive、qa-verify 依此呼叫）：
  - CLI：`browser-doctor.py [--host claude|codex|both] [--need chrome-devtools|playwright|any]`。不帶 `--need`：行為與輸出完全同現在（單行 `OK …`／`FAIL …`）。帶 `--need`：每個工具一行 `<chrome-devtools|playwright> OK|FAIL|MISSING <原因>`，最後一行 `OK`／`FAIL <原因>`；exit 0／1。
  - `check_playwright_args(args: list[str] | str) -> str | None`：`"MISSING"` → 含「playwright 未註冊」；沒有以 `@playwright/mcp` 開頭的參數 → 「不是 @playwright/mcp」；缺 `--isolated` → 含 `--isolated`；`--codegen` 後接 `none` → 含 `--codegen`。
  - `output_dir_warning(args) -> str | None`：list 且缺 `--output-dir` → 警告字串；其他 None。
  - `summarize(status: dict[str, tuple[str, str]], need: str) -> tuple[list[str], int]`：`status` 鍵為工具名，值 `(OK|FAIL|MISSING, 原因)`；回傳輸出行與 exit code。

- [ ] **Step 1：寫失敗測試**（加在 `test_browser_doctor.py`）

```python
class Playwright(unittest.TestCase):
    STD = ["-y", "@playwright/mcp@latest", "--isolated", "--headless", "--viewport-size", "1680x1000"]
    def test_ok(self): self.assertIsNone(doctor.check_playwright_args(self.STD))
    def test_windows_ok(self): self.assertIsNone(doctor.check_playwright_args(["/c", "npx"] + self.STD))
    def test_missing(self): self.assertIn("未註冊", doctor.check_playwright_args("MISSING"))
    def test_not_isolated(self): self.assertIn("--isolated", doctor.check_playwright_args(["-y", "@playwright/mcp@latest"]))
    def test_codegen_none(self): self.assertIn("--codegen", doctor.check_playwright_args(self.STD + ["--codegen", "none"]))
    def test_output_dir_warn(self):
        self.assertIn("--output-dir", doctor.output_dir_warning(self.STD))
        self.assertIsNone(doctor.output_dir_warning(self.STD + ["--output-dir", "/tmp/playwright-mcp"]))

class Summarize(unittest.TestCase):  # AC-1：四種設定 × need
    OK, MISS = ("OK", ""), ("MISSING", "未註冊")
    def run_(self, cd, pw, need):
        return doctor.summarize({"chrome-devtools": cd, "playwright": pw}, need)
    def test_matrix(self):
        cases = [  # (cd, pw, need, exit)
            (self.OK, self.OK, "any", 0), (self.OK, self.OK, "playwright", 0),
            (self.OK, self.MISS, "playwright", 1), (self.OK, self.MISS, "chrome-devtools", 0), (self.OK, self.MISS, "any", 0),
            (self.MISS, self.OK, "chrome-devtools", 1), (self.MISS, self.OK, "any", 0),
            (self.MISS, self.MISS, "any", 1), (self.MISS, self.MISS, "playwright", 1)]
        for cd, pw, need, code in cases:
            lines, got = self.run_(cd, pw, need)
            self.assertEqual(got, code, (cd, pw, need))
            self.assertTrue(lines[0].startswith("chrome-devtools ") and lines[1].startswith("playwright "))
            self.assertEqual(lines[-1].split()[0], "OK" if code == 0 else "FAIL")
```

- [ ] **Step 2：跑** `python3 plugins/browser/scripts/test_browser_doctor.py`，預期新測試 FAIL（AttributeError）。
- [ ] **Step 3：實作**。`_claude_args`／`_codex_args` 加參數 `name`（預設 `"chrome-devtools"`）；新增 `STD_PW_CLAUDE`／`STD_PW_CODEX` 標準字串（含 `--output-dir`）；`main` 帶 `--need` 時逐工具收 status（兩個 host 的問題合併，同現行），chrome-devtools 版本檢查只在 need 為 `chrome-devtools` 或 `any` 且已註冊時跑；清理殘留與孤兒照舊；WARN 附在最後一行後面（同現行格式）。
- [ ] **Step 4：跑測試** 全部 PASS；再跑 `python3 plugins/browser/scripts/browser-doctor.py --need any`，本機應印兩行逐項＋`OK`（playwright 那行此時會帶 `--output-dir` WARN，Task 8 才改註冊）。
- [ ] **Step 5：browser-setup.md** 加「Playwright MCP」節：Claude Code（macOS／Linux、Windows JSON）、Codex（`codex mcp add playwright -- npx -y @playwright/mcp@latest --isolated --headless --viewport-size 1680x1000 --output-dir <絕對暫存路徑>`）、為何要 `--output-dir`、不要 `--codegen none`；「改完之後」的 doctor 指令改成 `--need any`。開頭「全部走 chrome-devtools」改成指向 browser-tooling.md 的分工表。
- [ ] **Step 6：browser bump 0.9.0、CHANGELOG 開段**，`validate.py` exit 0，commit `feat(browser): browser-doctor 逐項偵測 chrome-devtools 與 Playwright MCP`。

### Task 3：emit_spec.py（中立輸入 → spec）

**Files:**
- Create: `plugins/lifecycle/skills/qa-verify/scripts/emit_spec.py`、`plugins/lifecycle/skills/qa-verify/scripts/test_emit_spec.py`
- Create（逐位元組副本）：`plugins/browser/skills/live-drive/scripts/emit_spec.py`、`plugins/browser/skills/live-drive/scripts/test_emit_spec.py`
- Modify: `scripts/ci/shared-copies.json`（兩組）
- Modify: lifecycle CHANGELOG、版號三處（lifecycle → 6.0.0）；browser CHANGELOG 加條目

**Interfaces:**
- Consumes：無。
- Produces：
  - 中立輸入 `spec-input.json`：`{"feature": str, "source": "qa-verify"|"live-drive", "login": str|null, "cases": [{"id": str, "title": str, "codegen": str, "expect_messages": [str], "requires": [str]}]}`。
  - CLI：`emit_spec.py <spec-input.json> --secrets <檔> --prefix <名> --base-url <url> --project <專案根> --fallback-dir <目錄> [--pass ID,ID] [--force]`。stdout 最後一行 `WROTE <路徑>`；exit 0 寫出、1 輸入錯或秘密外洩（不落檔）、3 目標檔已存在且內容不同（印 unified diff，不落檔）。`--pass` 省略＝收全部 cases。
  - `load_creds(path: str, prefix: str) -> dict[str, str]`：讀 `<prefix>-username`、`<prefix>-password`（`鍵: 值` 一行一鍵），回 `{"USERNAME": …, "PASSWORD": …}`；缺任一鍵拋 `ValueError`。
  - `secret_values(path: str) -> set[str]`：檔內所有 `*-username`／`*-password` 的值。
  - `env_name(prefix: str) -> str`：大寫、非英數換 `_`（`uat-2` → `UAT_2`）。
  - `scrub(code: str, creds: dict[str, str], env: str, base_url: str) -> str`：字串字面值（`'…'`、`"…"`、`` `…` ``）解析後等於帳號／密碼 → 換成 `process.env.<ENV>_USERNAME`／`_PASSWORD`；字面值以 base_url（去尾斜線）開頭 → 換成剩下的路徑（空字串換 `'/'`）；刪掉含 `browser.close(`、`.screenshot(`、`page.evaluate(` 的行。
  - `assert_clean(text: str, secrets: set[str], base_url: str) -> None`：任何秘密值（含 JS 跳脫形式）或 base_url 的 host 出現在 text → 拋 `LeakError`。
  - `detect_project(root: str) -> dict | None`：有 `playwright.config.{ts,js,mjs,cjs}` 且 `package.json` 的 dependencies／devDependencies 含 `@playwright/test` 才回 `{"config": 路徑, "test_dir": 絕對路徑, "has_base_url": bool}`；`testDir` 以正規式從 config 讀，讀不到用 config 所在目錄。
  - `render(inp: dict, pass_ids: set[str] | None, env: str, has_base_url: bool) -> str`。

- [ ] **Step 1：寫失敗測試** `test_emit_spec.py`（unittest，用 `importlib` 載入同目錄 `emit_spec.py`，比照 `test_browser_doctor.py` 開頭；不得寫入同目錄以外，fixture 用 `tempfile`）：

```python
BASE = "https://app.example.test"
LOGIN = "await page.goto('https://app.example.test/login');\nawait page.getByRole('textbox', { name: '帳號' }).fill('qa-user');\nawait page.getByRole('textbox', { name: '密碼' }).fill('p\\'w');\nawait page.getByRole('button', { name: '登入' }).click();"
# qa.local.md fixture: "uat-username: qa-user\nuat-password: p'w\nprod-username: boss\n"

def test_scrub_creds_and_url():  # 帳密換 env、網址變相對、跳脫過的密碼也換掉
    out = scrub(LOGIN, {"USERNAME": "qa-user", "PASSWORD": "p'w"}, "UAT", BASE)
    assert "process.env.UAT_USERNAME" in out and "process.env.UAT_PASSWORD" in out
    assert "page.goto('/login')" in out and "qa-user" not in out and "p\\'w" not in out
def test_scrub_wait_for_url(): # Review Focus 2
    assert "waitForURL('/done')" in scrub("await page.waitForURL('https://app.example.test/done');", {"USERNAME": "qa-user", "PASSWORD": "p'w"}, "UAT", BASE)
def test_scrub_drops_noise(): # browser.close / screenshot / evaluate 行被刪
def test_assert_clean_raises_on_other_env_secret():  # prod-username 'boss' 出現在任一 case → LeakError
def test_assert_clean_raises_on_host():  # 'app.example.test' 殘留 → LeakError
def test_cli_leak_writes_nothing():  # AC-2：exit 1 且 test_dir 下無新檔
def test_render_shape():  # beforeEach 含登入；每個 test 名為 id+title；逐字訊息 → expect(page.getByText("…", { exact: true })).toBeVisible()
def test_render_no_base_url():  # has_base_url False → 含 test.use({ baseURL: process.env.BASE_URL })
def test_render_pass_filter():  # --pass 只收指定 id；指定了不存在的 id → ValueError
def test_requires_header():  # 檔頭註解列每個 case 的 requires，不含值
def test_detect_project():  # 有 config＋@playwright/test → test_dir 照 config；缺其一 → None
def test_existing_differs_exit3():  # 目標已有不同內容 → exit 3、原檔不變；--force → 覆寫
def test_load_creds_missing_raises():  # prefix 不存在 → ValueError（缺席不等於通過）
def test_empty_cases_raises():  # cases 空或 pass 後為空 → exit 1，不寫空 spec
```

  實作者把上面每條補成完整斷言；值照這裡寫的。

- [ ] **Step 2：跑** `python3 plugins/lifecycle/skills/qa-verify/scripts/test_emit_spec.py`，預期 FAIL（模組不存在）。
- [ ] **Step 3：實作 `emit_spec.py`**（只用標準庫）。輸出位置：`detect_project` 有結果 → `<test_dir>/<feature>.qa.spec.ts`；沒有 → `<fallback-dir>/<feature>.qa.spec.ts` 並在 stdout 印 `NO_PLAYWRIGHT`。字串字面值解析用一個小 tokenizer（處理三種引號與反斜線跳脫），不要用整段字串取代。產出檔頭第一行 `// 由 <source> 產生，重跑前先備妥下列前置資料（不在本檔建立）`。
- [ ] **Step 4：跑測試** 全 PASS。
- [ ] **Step 5：複製兩檔到 browser**，`shared-copies.json` 加兩組（`emit_spec.py`、`test_emit_spec.py` 各一組）；跑 `python3 plugins/browser/skills/live-drive/scripts/test_emit_spec.py` PASS。
- [ ] **Step 6：lifecycle bump 6.0.0 開段、browser CHANGELOG 加條目**，`validate.py` exit 0，commit `feat: emit_spec——把驗收通過的 Playwright codegen 收成 spec（清秘密、相對網址、訊息斷言）`。

### Task 4：run-ui 記 codegen ＋ qa_spec_input.py

**Files:**
- Modify: `plugins/lifecycle/skills/qa-verify/scripts/validate.py`（run-ui 選填鍵）、`test_validate.py`
- Create: `plugins/lifecycle/skills/qa-verify/scripts/qa_spec_input.py`、`test_qa_spec_input.py`
- Modify: `plugins/lifecycle/skills/qa-verify/references/formats.md`（run-ui 表加三列）

**Interfaces:**
- Consumes：Task 3 的 `spec-input.json` 格式。
- Produces：
  - run-ui 新選填鍵：`_meta.browser`（`playwright`／`chrome-devtools`）、`_meta.login_codegen`（str／null）、`rules.<TC>.codegen`（str／null）。型別錯 → validate 報錯。
  - `build(plan: dict, run_ui: dict, verdict: dict) -> dict`：只收 `verdict["cases"]` 中 `狀態 == "PASS"` 且 run-ui 該 TC `codegen` 非空的；`title = f"{類型} {欄位}"`（欄位為 null 就只有類型）；`expect_messages` = `[預期.訊息]` 當 `預期.訊息比對 == "逐字"` 且訊息非空，否則 `[]`；`requires` = 該 case `前置資料[].條件`；`feature = plan.meta.功能碼`；`login = run_ui._meta.login_codegen`；`source = "qa-verify"`。
  - CLI：`qa_spec_input.py <plan.yml> <run-ui.yml> <verdict.json> <out.json>`；收到 0 條 → 印 `NO_PASS` exit 2、不寫檔。

- [ ] **Step 1：寫失敗測試**：`test_validate.py` 加 `test_codegen_optional_str`（`codegen: "await page…"` 與 `None` 都 `[]`；`codegen: 1` 報錯含 `codegen`）、`test_meta_login_codegen_type`、`test_meta_browser_enum`。`test_qa_spec_input.py`：`test_only_pass_with_codegen`、`test_verbatim_message_only`（`語意` → `[]`）、`test_title_without_field`、`test_no_pass_exit2`。
- [ ] **Step 2：跑兩支測試** 預期 FAIL。
- [ ] **Step 3：實作**；formats.md run-ui 表加 `_meta.browser`、`_meta.login_codegen`、`rules.<case_id>.codegen` 三列，`_meta.viewport` 那列補「Playwright 路徑 `emulate` 填 `註冊 1680x1000`，actual 照實讀」。
- [ ] **Step 4：跑測試** PASS，`validate.py` exit 0，commit `feat(lifecycle): run-ui 記 Playwright codegen，qa_spec_input 轉中立輸入`。

### Task 5：qa-verify 改走 Playwright（含退路）

**Files:**
- Modify: `plugins/lifecycle/agents/qa-planner.md`、`qa-fixture.md`、`qa-runner-ui.md`
- Regenerate: `plugins/lifecycle/pi/roles/lifecycle-qa-{planner,fixture,runner-ui}.md`
- Modify: `plugins/lifecycle/skills/qa-verify/SKILL.md`、`deps.json`、`references/browser-modes.md`、`references/step-dsl.md`、`scripts/preflight.sh`（最後一行文字）
- Modify: lifecycle CHANGELOG 條目（標 BREAKING：agent 工具清單與必要依賴改變）

**Interfaces:**
- Consumes：Task 2 doctor CLI、Task 3 emit_spec CLI、Task 4 `qa_spec_input.py` CLI 與 run-ui 新鍵。
- Produces：派工契約新欄位 `browser: playwright|chrome-devtools`（Step 0 決定，三個 agent 同一值）。

- [ ] **Step 1：三個 agent 的 `tools`** 保留原 chrome-devtools 工具，另加（皆 `mcp__playwright__` 前綴）：
  - planner：`browser_tabs, browser_navigate, browser_snapshot, browser_click, browser_type, browser_evaluate, browser_wait_for`
  - fixture：planner 那組＋`browser_network_requests`
  - runner：fixture 那組＋`browser_fill_form, browser_select_option, browser_press_key, browser_take_screenshot, browser_handle_dialog, browser_console_messages`

  description 不動。
- [ ] **Step 2：三個 agent 的瀏覽器 law** 改成兩段：「`browser: playwright`」——開場 `browser_tabs(action: new, url, isolatedContext: <isolated_context>)`，自己登入；不切到別的分頁；viewport 用 `browser_evaluate` 讀 `[innerWidth, innerHeight, devicePixelRatio]`；收尾 `browser_tabs(action: close)` 關自己那頁、`browser_tabs(action: list)` 確認；回傳那行改 `viewport：註冊 1680x1000 → 實讀 [w, h, dpr]；分頁已關：true/false`；`browser_network_requests` 只記方法、URL、狀態碼，headers 與回應內文不得寫進任何檔或回傳。「`browser: chrome-devtools`（退路）」——原四條原文保留。runner 另加：每個成功動作把回應裡 `### Ran Playwright code` 圍欄內的行原樣附加到該 TC 的 `codegen`；登入那幾行寫進 `_meta.login_codegen`、不進任何 TC；`_meta.browser` 照派工填。`fill` 段改成：Playwright 用 `browser_type`（整欄取代、不必先全選）；「先全選」只在退路。
- [ ] **Step 3：`browser-modes.md`** 改寫：兩條路徑的選擇規則（Step 0 決定）、Playwright 隔離（isolatedContext 有、分頁 id 無、依序派）、退路時不產 spec；分工表**不複製**，寫「見 browser plugin 的 `references/browser-tooling.md`」。
- [ ] **Step 4：`step-dsl.md`** 加 Playwright 對照表（navigate→`browser_navigate`、click→`browser_click`、fill→`browser_type`、fill_combobox→`browser_type`＋`browser_click` 候選項、select_option→`browser_select_option`、press→`browser_press_key`、wait→`browser_wait_for`、讀值→`browser_evaluate`）；原 chrome-devtools 附加語意標「退路」。行動裝置等 emulate 需求 → 該案例走退路、不產 spec。
- [ ] **Step 5：SKILL.md**：Step 0 第 2 項改為 `ToolSearch("select:mcp__playwright__browser_navigate")` 有 → `browser: playwright`；沒有而 chrome-devtools 有 → `browser: chrome-devtools`，告知「退路：不產 spec」；都沒有 → 停，指向 browser-modes.md。Step 2–4 派工加 `browser`、寫明「三個 agent 依序派、不並行」。新增 **Step 5b 產 spec**（Step 5 報告之後、只在 `browser: playwright`）：`qa_spec_input.py` → exit 2 跳過；`emit_spec.py … --secrets <ws>/.plugharbor/qa.local.md --prefix <環境名> --base-url <url> --project <ws> --fallback-dir <工作區>/spec`；exit 3 → `AskUserQuestion` 附 diff 問覆寫；`NO_PLAYWRIGHT` → 報告問要不要初始化、不自行 `npm init playwright`；寫出後用 `npm --prefix <ws> exec -- playwright test --config <config> <spec> --reporter=line` 跑一次，結果寫進報告；紅燈不改 spec。收尾條件加「Step 5b 有跑或寫明為何跳過」。總行數仍 < 300。
- [ ] **Step 6：deps.json** 加 `{"name": "playwright", "kind": "mcp", "tier": "ask", "optional": false, "check": "Step 0 第 2 項以 ToolSearch 確認", "install": "見 browser plugin 的 references/browser-setup.md「Playwright MCP」"}` 與 `{"name": "chrome-devtools", "kind": "mcp", "tier": "ask", "optional": true, "fallback": "沒有就只走 Playwright；兩者都沒有才停", …}`；preflight.sh 最後一行改 `MCP（playwright／chrome-devtools／票務工具）`。
- [ ] **Step 7：驗證**：`python3 plugins/lifecycle/scripts/gen-pi-roles.py`；`python3 plugins/lifecycle/scripts/test_pi_roles.py`、`python3 plugins/lifecycle/skills/qa-verify/scripts/test_preflight.py`、`python3 plugins/lifecycle/scripts/test_skill_contracts.py` 全 PASS；`validate.py` exit 0；`governance:subagent-reviewer` 審三個 agent、`governance:skill-reviewer` 審 SKILL.md，有問題修完再 commit `feat(lifecycle)!: qa-verify 改用 Playwright MCP 驗收並產 spec，chrome-devtools 改退路`。

### Task 6：live-drive e2e 改走 Playwright、可寫環境可送出

**Files:**
- Modify: `plugins/browser/skills/live-drive/SKILL.md`、`deps.json`、`references/browser-bootstrapping.md`、`references/modes.md`（e2e 產出段）
- Modify: `plugins/browser/agents/browser-surveyor.md`
- Modify: `plugins/browser/references/browser-tooling.md`
- Modify: browser CHANGELOG 條目

**Interfaces:**
- Consumes：Task 2 doctor、Task 3 emit_spec 與 `spec-input.json` 格式。
- Produces：surveyor 派工契約新欄位 `browser: playwright|chrome-devtools`（只有 e2e 可給 playwright）、`allow_submit: true|false`；e2e 時 surveyor 另寫 `{shot_dir}/spec-input.json`（`source: "live-drive"`、`expect_messages: []`、`requires: []`、每個 target 一個 case，id 用 targets 順序 `T01`…）。

- [ ] **Step 1：browser-tooling.md**：「誰用什麼」表換成設計的分工表（四列）＋退路段，標明「本表是正本，其他檔引用不複製」；加「Playwright MCP 隔離」節（isolatedContext 實測、無分頁 id → 依序派、收尾關自己的頁、`--output-dir`）。
- [ ] **Step 2：surveyor**：`tools` 加 Playwright 工具（同 Task 5 runner 那組）；「連線」節分兩條路徑（同 Task 5 Step 2 的 Playwright 段）；e2e＋playwright 時記 codegen 寫 `spec-input.json`。**送出鐵律**改為：預設永不送出；唯一例外是派工 `allow_submit: true` 且自己判定環境可寫——只准按 targets 流程裡的送出／儲存，刪除、批次、不可逆的對外動作（寄信、付款）仍不做；判不準或正式環境一律忽略 `allow_submit`。Red Flags 「為了看到下一畫面而按下送出」那列補「`allow_submit: true` 的 e2e 例外」。「唯一寫入路徑」law 的 `shot_dir` 句已涵蓋 `spec-input.json`，不改。description 不動。
- [ ] **Step 3：live-drive SKILL.md**：description 的「透過 chrome-devtools MCP（`--isolated`）」改「透過瀏覽器 MCP」（變短）；Step 1 doctor 依模式帶 `--need`（e2e → `playwright`，FAIL 但 chrome-devtools OK → 退路、報告註明不產 spec；其他模式 → `chrome-devtools`）；e2e 的派工加 `browser`、`allow_submit`（環境可寫且主 session 先 `AskUserQuestion` 列出會送出的 targets 經同意才 true）；「同 session 可平行派」限 chrome-devtools 模式，Playwright 一律依序；Step 3 e2e 列改成「逐項判 pass/fail → 用 `--pass` 只收通過的 target 跑 emit_spec（`--secrets` 用 Task 0 定位到的登入設定檔、`--prefix live-drive`）→ 跑一次 spec → 報告」，交棒欄改「spec 已寫進專案（或 `.tmp`），是否 commit 由使用者決定」。Red Flags 補「Playwright 模式並行派兩個 surveyor」。
- [ ] **Step 4：deps.json** 加 `playwright`（kind mcp、tier ask、`optional: true`、`fallback: "e2e 退回 chrome-devtools，不產 spec"`）；browser-bootstrapping.md 開頭 doctor 用法同步 `--need`；modes.md e2e 產出模板加「spec：路徑／重跑結果」一列。
- [ ] **Step 5：驗證**：`python3 plugins/browser/scripts/test_manifest.py`、`validate.py` exit 0；`governance:subagent-reviewer` 審 surveyor、`governance:skill-reviewer` 審 live-drive；commit `feat(browser): live-drive e2e 改用 Playwright 並產 spec，可寫環境經確認可送出`。

### Task 7：其他引用與全域一致性（AC-5）

**Files:**
- Modify: `plugins/frontend/skills/runtime-debug/SKILL.md`（第 20 行）、frontend CHANGELOG、版號 → 1.1.1
- Modify: `docs/agent-parity.md`
- Modify: `plugins/browser/README.md`、`plugins/lifecycle/README.md`（如有描述瀏覽器工具的句子）
- 不改：各 plugin 的 `references/harness-terms.md` 已有 `mcp__playwright__` 列（設計「補一列」已完成）。

- [ ] **Step 1：runtime-debug** 第 20 行改為「需登入的頁面：在 chrome-devtools 的 isolated 瀏覽器內自己登入；要沿用使用者既有登入的外部後台才用 Claude in Chrome」。
- [ ] **Step 2：agent-parity.md** 加一列：Playwright MCP——Claude Code、Codex 可用（2026-12-09 實測 Claude Code）；pi、agy 未驗證。
- [ ] **Step 3：AC-5 全域掃描**，判定基準而非清單：`grep -rnE "playwright|claude-in-chrome|Claude in Chrome" plugins setup docs/agent-parity.md --include=*.md | grep -v CHANGELOG`，逐筆判：除錯情境（runtime-debug、live-drive investigate／explore）不得指向 Playwright 當首選；驗收情境（qa-verify、live-drive e2e）不得指向 Claude in Chrome；分工表只在 browser-tooling.md 出現一份（其他檔出現表頭「情境 | 工具」即違規）。把掃描指令與結果貼進 commit message 之外的回報。
- [ ] **Step 4：frontend bump 1.1.1**，`validate.py` exit 0，commit `docs: 瀏覽器工具分工的其他引用對齊（runtime-debug、agent-parity）`。

### Task 8：本機註冊、實機驗收（AC-3／AC-4）、收尾

**Files:**
- Create（scratchpad，不進版控）：範例專案 fixture
- Modify: `docs/feature.md`

- [ ] **Step 1：👉 問使用者**是否把本機 Claude Code 與 Codex 的 `playwright` 註冊加上 `--output-dir /tmp/playwright-mcp`（系統級設定，安裝分級屬「先問」）；同意才改，改完 `browser-doctor.py --need any` 無 WARN。不同意就在回報註明實測期間會在 fixture 目錄出現 `.playwright-mcp/`。
- [ ] **Step 2：建 fixture**（session scratchpad）：`index.html` 假登入（帳密比對寫在前端 JS、成功設 localStorage）、`leave.html` 請假表單（日期留空送出顯示「請輸入請假日期」、填好送出顯示「已送出」）、`python3 -m http.server` 起站；`package.json` 含 `@playwright/test`、`playwright.config.ts` 設 `testDir: './tests'`、`use: { baseURL: 'http://127.0.0.1:<port>', channel: 'chrome' }`（用系統 Chrome，不下載瀏覽器）；`npm install`；`.plugharbor/lifecycle.yml` 的 `qa.environments` 一項 `local`（writable true）、`.plugharbor/qa.local.md`（假帳密）；驗收案例檔兩條（留空擋下、正常送出）。
- [ ] **Step 3：AC-3**：在 fixture 目錄 `claude -p --plugin-dir <repo>/plugins/lifecycle --plugin-dir <repo>/plugins/browser "驗收 <案例檔>"`，預期：三個 agent 用 Playwright 完成、`run-ui.yml` 過 validate、`tests/<功能碼>.qa.spec.ts` 產出且不含假帳密與 `127.0.0.1`、含 `toBeVisible` 斷言、`npx playwright test` 綠燈。同一指令再跑一次（Review Focus 3、4：第二輪 exit 3 走詢問或在 -p 模式停下回報）。
- [ ] **Step 4：AC-4**：同指令加 `--strict-mcp-config --mcp-config <只含 chrome-devtools 的 json>`，預期驗收完成、無 spec、報告註明退路。
- [ ] **Step 5：live-drive e2e 實測**：`claude -p … "/browser:live-drive e2e <fixture url>"` 給兩條斷言（含送出），預期 surveyor 經 `allow_submit` 送出、`spec-input.json` 產出、emit_spec 寫 spec 且綠燈。`-p` 下 `AskUserQuestion` 不可用時改在派工 prompt 預先授權並於回報註明。
- [ ] **Step 6：收尾**：關掉自己起的 http.server、確認無殘留 Chrome；`docs/feature.md` 該項改 `[x]`；`validate.py` exit 0；commit `docs(feature): 瀏覽器工具分工標為完成`。push 前照記憶「push 前先試用」：上面三步都綠才 push。
