import contextlib, importlib.util, io, json, pathlib, tempfile, unittest
from unittest import mock
HERE = pathlib.Path(__file__).parent
spec = importlib.util.spec_from_file_location("emit_spec", HERE / "emit_spec.py")
emit = importlib.util.module_from_spec(spec); spec.loader.exec_module(emit)

BASE = "https://app.example.test"
LOGIN = ("await page.goto('https://app.example.test/login');\n"
         "await page.getByRole('textbox', { name: '帳號' }).fill('qa-user');\n"
         "await page.getByRole('textbox', { name: '密碼' }).fill('p\\'w');\n"
         "await page.getByRole('button', { name: '登入' }).click();")
CREDS = {"USERNAME": "qa-user", "PASSWORD": "p'w"}
SECRETS_MD = "uat-username: qa-user\nuat-password: p'w\nprod-username: boss\n"
SECRETS = {"qa-user", "p'w", "boss"}
CONFIG = "import { defineConfig } from '@playwright/test';\nexport default defineConfig({ testDir: './e2e', use: { baseURL: 'http://localhost:3000' } });\n"


def case(cid="TC-01", title="送出請假單", codegen="await page.getByRole('button', { name: '送出' }).click();",
         messages=(), requires=()):
    return {"id": cid, "title": title, "codegen": codegen,
            "expect_messages": list(messages), "requires": list(requires)}


def inp(*cases, login=LOGIN):
    return {"feature": "LV001", "source": "qa-verify", "login": login, "cases": list(cases)}


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        self.project = self.root / "project"
        self.fallback = self.root / "fallback"
        self.project.mkdir()
        self.secrets = self.root / "qa.local.md"
        self.secrets.write_text(SECRETS_MD, encoding="utf-8")
        self.pii = self.root / "pii-values.local.txt"
        self.pii.write_text("", encoding="utf-8")
        self.target = self.project / "e2e" / "LV001.qa.spec.ts"

    def playwright_project(self, config=CONFIG, deps=None):
        (self.project / "playwright.config.ts").write_text(config, encoding="utf-8")
        deps = {"devDependencies": {"@playwright/test": "^1.50.0"}} if deps is None else deps
        (self.project / "package.json").write_text(json.dumps(deps), encoding="utf-8")

    def run_cli(self, data, *extra, prefix="uat", base=BASE, pii=True):
        source = self.root / "spec-input.json"
        source.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = emit.main([str(source), "--secrets", str(self.secrets), "--prefix", prefix,
                              "--base-url", base, "--project", str(self.project),
                              "--fallback-dir", str(self.fallback),
                              *(["--pii", str(self.pii if pii is True else pii)] if pii else []), *extra])
        return code, out.getvalue(), err.getvalue()

    def written(self):
        """project 與 fallback 底下所有 spec 相關檔（含半成品暫存檔）。"""
        return [p for d in (self.project / "e2e", self.fallback) if d.exists() for p in d.rglob("*")]


class Scrub(unittest.TestCase):
    def test_scrub_creds_and_url(self):
        out = emit.scrub(LOGIN, CREDS, "UAT", BASE)
        self.assertIn("fill(process.env.UAT_USERNAME)", out)
        self.assertIn("fill(process.env.UAT_PASSWORD)", out)
        self.assertIn("page.goto('/login')", out)
        self.assertNotIn("qa-user", out)
        self.assertNotIn("p\\'w", out)
        self.assertIn("getByRole('textbox', { name: '帳號' })", out)

    def test_scrub_all_quote_styles_and_escapes(self):
        code = 'a.fill("p\'w");\nb.fill(`qa-user`);\nc.fill(\'p\\x27w\');\nd.fill("p\\u0027w");'
        out = emit.scrub(code, CREDS, "UAT", BASE)
        self.assertEqual(out, "a.fill(process.env.UAT_PASSWORD);\nb.fill(process.env.UAT_USERNAME);\n"
                              "c.fill(process.env.UAT_PASSWORD);\nd.fill(process.env.UAT_PASSWORD);")

    def test_scrub_replaces_only_whole_literal(self):
        out = emit.scrub("await page.getByText('qa-user 您好').click();", CREDS, "UAT", BASE)
        self.assertEqual(out, "await page.getByText('qa-user 您好').click();")

    def test_scrub_wait_for_url(self):  # Review Focus 2
        out = emit.scrub("await page.waitForURL('https://app.example.test/done');", CREDS, "UAT", BASE)
        self.assertIn("waitForURL('/done')", out)

    def test_scrub_root_url_and_trailing_slash(self):
        out = emit.scrub("await page.goto('https://app.example.test');\nawait page.goto(\"https://app.example.test?a=1\");",
                         CREDS, "UAT", BASE + "/")
        self.assertEqual(out, "await page.goto('/');\nawait page.goto(\"?a=1\");")

    def test_scrub_keeps_lookalike_host(self):  # 前綴相同的別台主機不能被截成相對路徑
        line = "await page.goto('https://app.example.test.evil.test/x');"
        self.assertEqual(emit.scrub(line, CREDS, "UAT", BASE), line)

    def test_scrub_cuts_origin_only(self):  # base_url 帶路徑時路徑要留著
        code = "await page.goto('https://h.test:8443/app/login');\nawait page.goto('https://h.test:8443');"
        for base in ("https://h.test:8443/app", "https://h.test:8443/app/"):
            with self.subTest(base=base):
                self.assertEqual(emit.scrub(code, CREDS, "UAT", base),
                                 "await page.goto('/app/login');\nawait page.goto('/');")

    def test_scrub_drops_noise(self):
        code = ("await page.evaluate('() => { localStorage.setItem(\\'k\\',\\'A\\'); }');\n"
                "await page.getByRole('link', { name: 'Learn more' }).click();\n"
                "await page.screenshot({ path: 'a.png' });\n"
                "await page.getByRole('img').screenshot({ path: 'b.png' });\n"
                "await browser.close();")
        self.assertEqual(emit.scrub(code, CREDS, "UAT", BASE),
                         "await page.getByRole('link', { name: 'Learn more' }).click();")


class Clean(unittest.TestCase):
    def assert_leak(self, text):
        with self.assertRaises(emit.LeakError) as ctx:
            emit.assert_clean(text, SECRETS, BASE)
        for value in SECRETS:
            self.assertNotIn(value, str(ctx.exception))

    def test_assert_clean_passes(self):
        self.assertIsNone(emit.assert_clean("await page.goto('/login');", SECRETS, BASE))

    def test_assert_clean_raises_on_other_env_secret(self):
        self.assert_leak("await page.getByText('boss').click();")

    def test_assert_clean_raises_on_host(self):
        self.assert_leak("await page.goto('http://app.example.test:8080/x');")
        self.assert_leak("// APP.Example.TEST")

    def test_assert_clean_raises_on_escaped_forms(self):
        for text in ("x('p\\'w')",            # JS 跳脫
                     "x('p\\x27w')",
                     'x("p\\u0027w")',
                     "x('p\\u{27}w')",
                     "x('\\u0062oss')",
                     "x('() => f(\\'p\\\\\\'w\\')')",  # 字串裡再包一層字串
                     "goto('/x?pwd=p%27w')"):  # 網址編碼
            with self.subTest(text=text):
                self.assert_leak(text)

    def test_assert_clean_secret_with_backslash_and_newline_escape(self):
        for text in (r"x('a\\b')", r"x('a\b')"):
            with self.subTest(text=text), self.assertRaises(emit.LeakError):
                emit.assert_clean(text, {r"a\b"}, BASE)

    def test_assert_clean_raises_on_secret_split_across_literals(self):
        text = ("await page.keyboard.press('p');\n"
                "await page.keyboard.press(\"'\");\n"
                "await page.keyboard.press('w');")
        self.assert_leak(text)

    def test_assert_clean_base_url_without_host_raises(self):  # 缺席不等於通過
        with self.assertRaises(ValueError):
            emit.assert_clean("x", SECRETS, "app.example.test")


class Creds(Workspace):
    def test_load_creds(self):
        self.assertEqual(emit.load_creds(str(self.secrets), "uat"), CREDS)

    def test_load_creds_bom_and_crlf(self):
        self.secrets.write_bytes("﻿uat-username: qa-user\r\nuat-password: p'w\r\n".encode("utf-8"))
        self.assertEqual(emit.load_creds(str(self.secrets), "uat"), CREDS)

    def test_load_creds_missing_raises(self):
        for prefix in ("stg", "prod"):  # 整組缺、只缺密碼
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                emit.load_creds(str(self.secrets), prefix)

    def test_secret_values_all_envs(self):
        self.assertEqual(emit.secret_values(str(self.secrets)), SECRETS)

    def test_secret_values_quoted_also_bare(self):  # 有人把值加引號時，去引號的寫法也要擋
        self.secrets.write_text('live-drive-password: "s3cret"\n', encoding="utf-8")
        self.assertEqual(emit.secret_values(str(self.secrets)), {'"s3cret"', "s3cret"})

    def test_secret_values_loose_spacing(self):  # 手改設定檔多了空格、清單符號，值仍要擋
        self.secrets.write_text("  - stg-password : s3cret  \n", encoding="utf-8")
        self.assertEqual(emit.secret_values(str(self.secrets)), {"s3cret"})

    def test_env_name(self):
        self.assertEqual(emit.env_name("uat-2"), "UAT_2")
        self.assertEqual(emit.env_name("live-drive"), "LIVE_DRIVE")


class Render(unittest.TestCase):
    def test_render_shape(self):
        login = emit.scrub(LOGIN, CREDS, "UAT", BASE)
        out = emit.render(inp(case(messages=['已送出 "假單"']), case("TC-02", "查詢"), login=login), None, "UAT", True)
        self.assertTrue(out.startswith("// 由 qa-verify 產生，重跑前先備妥下列前置資料（不在本檔建立）\n"))
        self.assertNotIn("npx playwright test", out)
        self.assertIn("import { test, expect } from '@playwright/test';", out)
        before = out.split("test.beforeEach(async ({ page }) => {")[1].split("\n});")[0]
        self.assertIn("fill(process.env.UAT_PASSWORD)", before)
        self.assertIn('test("TC-01 送出請假單", async ({ page }) => {', out)
        self.assertIn('test.skip("TC-02 查詢", async ({ page }) => {', out)
        self.assertIn('  await expect(page.getByText("已送出 \\"假單\\"", { exact: true })).toBeVisible();', out)
        self.assertEqual(out.count("toBeVisible"), 1)
        self.assertNotIn("test.use", out)

    def test_render_keeps_unicode_line_separator_in_literal(self):  # U+2028 不是換行
        out = emit.render(inp(case(codegen="await page.getByText('a\u2028b').click();")), None, "UAT", True)
        self.assertIn("a\u2028b", out)
        self.assertEqual(len([l for l in out.split("\n") if "getByText('a" in l]), 1)
        self.assertEqual(emit.scrub("x('a\u2028b');\ny", CREDS, "UAT", BASE), "x('a\u2028b');\ny")

    def test_render_no_login(self):
        out = emit.render(inp(case(), login=None), None, "UAT", True)
        self.assertNotIn("beforeEach", out)

    def test_render_no_base_url(self):
        out = emit.render(inp(case()), None, "UAT", False)
        self.assertIn("test.use({ baseURL: process.env.BASE_URL });", out)

    def test_render_pass_filter(self):
        data = inp(case(), case("TC-02", "查詢", requires=["leave_id"]))
        out = emit.render(data, {"TC-01"}, "UAT", True)
        self.assertIn("TC-01", out)
        self.assertNotIn("TC-02", out)
        self.assertNotIn("leave_id", out)
        with self.assertRaises(ValueError):
            emit.render(data, {"TC-01", "TC-99"}, "UAT", True)

    def test_requires_header(self):
        data = inp(case(requires=["employee_id", "leave_type"]), case("TC-02", "查詢"))
        header = emit.render(data, None, "UAT", True).split("import ")[0]
        self.assertIn("//   TC-01：employee_id、leave_type\n", header)
        self.assertIn("//   TC-02：（無）\n", header)

    def test_render_comment_cannot_break_out(self):
        out = emit.render(inp(case(requires=["a\nthrow 1;"])), None, "UAT", True)
        self.assertNotIn("\nthrow 1;", out)

    def test_render_empty_raises(self):
        for data, ids in ((inp(), None), (inp(case()), set()), (inp(case(codegen="")), None)):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                emit.render(data, ids, "UAT", True)


class Detect(Workspace):
    def test_detect_project(self):
        self.playwright_project()
        found = emit.detect_project(str(self.project))
        self.assertEqual(found, {"config": str(self.project / "playwright.config.ts"),
                                 "test_dir": str(self.project / "e2e"), "has_base_url": True})

    def test_detect_needs_both(self):
        self.assertIsNone(emit.detect_project(str(self.project)))
        self.playwright_project(deps={"dependencies": {"playwright-core": "1"}})
        self.assertIsNone(emit.detect_project(str(self.project)))
        (self.project / "playwright.config.ts").unlink()
        (self.project / "package.json").write_text('{"dependencies": {"@playwright/test": "1"}}', encoding="utf-8")
        self.assertIsNone(emit.detect_project(str(self.project)))

    def test_detect_ignores_comments_and_defaults_to_config_dir(self):
        self.playwright_project("export default {\n  // testDir: './old',\n  testMatch: '**/*.spec.ts',\n"
                                "  /* use: { baseURL: 'x' }, */\n};\n")
        found = emit.detect_project(str(self.project))
        self.assertEqual(found["test_dir"], str(self.project))
        self.assertFalse(found["has_base_url"])


class Cli(Workspace):
    def test_pii_hit_exit4_writes_nothing(self):
        self.playwright_project()
        self.pii.write_text("王小明\n0912345678\n", encoding="utf-8")
        code, out, err = self.run_cli(inp(case("TC-07", codegen="await page.getByLabel('姓名').fill('王小明');")))
        self.assertEqual(code, 4)
        self.assertIn("PII TC-07 第 1 行", out + err)
        for value in ("王小明", "0912345678"):
            self.assertNotIn(value, out + err)
        self.assertEqual(self.written(), [])

    def test_pii_hit_in_escaped_form(self):
        self.playwright_project()
        self.pii.write_text("王小明\n", encoding="utf-8")
        code, out, err = self.run_cli(inp(case(codegen="await page.getByLabel('姓名').fill('\\u738b\\u5c0f\\u660e');")))
        self.assertEqual(code, 4)
        self.assertNotIn("王小明", out + err)
        self.assertEqual(self.written(), [])

    def test_pii_hit_in_header_requires(self):
        self.playwright_project()
        self.pii.write_text("\n王小明\n", encoding="utf-8")
        code, out, err = self.run_cli(inp(case(requires=["客戶 王小明 存在"])))
        self.assertEqual(code, 4)
        self.assertIn("第 2 行", out + err)
        self.assertEqual(self.written(), [])

    def test_pii_owner_with_prefix_ids(self):  # N6：T1 不能吃掉 T10 的命中
        self.playwright_project()
        self.pii.write_text("王小明\n", encoding="utf-8")
        data = inp(case("T1", codegen="await page.goto('/a');"),
                   case("T10", codegen="await page.getByLabel('姓名').fill('王小明');"), login=None)
        code, out, err = self.run_cli(data)
        self.assertEqual(code, 4)
        self.assertIn("PII T10 第 1 行", out + err)
        self.assertNotIn("PII T1 ", out + err)

    def test_existing_file_with_pii_diff_hidden(self):  # N7：舊檔含個資不印 diff，仍 exit 3
        self.playwright_project()
        self.pii.write_text("王小明\n", encoding="utf-8")
        self.target.parent.mkdir()
        self.target.write_text("// 舊內容\n// 客戶 王小明\n", encoding="utf-8")
        code, out, err = self.run_cli(inp(case()))
        self.assertEqual(code, 3)
        self.assertIn("舊檔含個資，不顯示 diff", out + err)
        self.assertNotIn("王小明", out + err)
        self.assertNotIn("舊內容", out)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "// 舊內容\n// 客戶 王小明\n")

    def test_pii_file_missing_exit1(self):
        self.playwright_project()
        code, out, err = self.run_cli(inp(case()), pii=str(self.root / "nope.txt"))
        self.assertEqual(code, 1)
        self.assertIn("個資清單不存在，無法檢查", err)
        self.assertEqual(self.written(), [])

    def test_pii_empty_file_passes(self):
        self.playwright_project()
        self.pii.write_text("\n \nx\n", encoding="utf-8")  # 空行與長度 < 2 的值略過
        code, _, _ = self.run_cli(inp(case()))
        self.assertEqual(code, 0)

    def test_secret_aliases_are_bound_to_the_selected_environment(self):
        self.playwright_project()
        login = ("await page.locator('#user').fill(process.env['uat-username']);\n"
                 "await page.locator('#pass').fill(process.env['uat-password']);")
        code, _, _ = self.run_cli(inp(case(), login=login))
        self.assertEqual(code, 0)
        text = self.target.read_text(encoding="utf-8")
        for key in ("USERNAME", "PASSWORD"):
            self.assertIn(f"fill(process.env.UAT_{key})", text)
        for wrong in ("prod-password", "missing-password"):
            code, _, _ = self.run_cli(inp(case(), login=login.replace("uat-password", wrong)), "--force")
            self.assertEqual(code, 1)
        code, _, _ = self.run_cli(inp(case(), login="await page.fill('#pass', 'uat-password');"), "--force")
        self.assertEqual(code, 1)

    def test_duplicate_secret_rejected(self):
        for extra in ("something", ""):
            self.secrets.write_text(SECRETS_MD + f"uat-password: {extra}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                emit.load_creds(str(self.secrets), "uat")

    def test_action_only_never_replays(self):
        self.playwright_project()
        code, out, _ = self.run_cli(inp(case(messages=[" ", ""])), "--replay")
        self.assertEqual(code, 0)
        self.assertIn("ACTION_ONLY TC-01", out.splitlines())
        self.assertIn("test.skip(", self.target.read_text(encoding="utf-8"))
        self.assertNotIn("toBeVisible", self.target.read_text(encoding="utf-8"))

    def test_repeated_id_rejected(self):
        code, _, _ = self.run_cli(inp(case(), case(title="同一案再送一次")))
        self.assertEqual(code, 1)
        self.assertEqual(self.written(), [])

    def test_unavailable_runner_only_delivers_spec(self):
        self.playwright_project()
        code, out, _ = self.run_cli(inp(case(messages=["已送出"])), "--replay")
        self.assertEqual(code, 0)
        self.assertIn("SKIP_REPLAY", out)
        self.assertTrue(self.target.is_file())

    def test_writes_into_test_dir(self):
        self.playwright_project()
        code, out, _ = self.run_cli(inp(case(messages=["已送出"])))
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[-1], f"WROTE {self.target}")
        self.assertNotIn("NO_PLAYWRIGHT", out)
        text = self.target.read_text(encoding="utf-8")
        self.assertIn("page.goto('/login')", text)
        for value in SECRETS | {"app.example.test", "p\\'w"}:
            self.assertNotIn(value, text)
        self.assertEqual(self.written(), [self.target])

    def test_fallback_without_playwright(self):
        code, out, _ = self.run_cli(inp(case()))
        target = self.fallback / "LV001.qa.spec.ts"
        self.assertEqual(code, 0)
        self.assertIn("NO_PLAYWRIGHT", out.splitlines())
        self.assertEqual(out.splitlines()[-1], f"WROTE {target}")
        self.assertIn("process.env.BASE_URL", target.read_text(encoding="utf-8"))

    def test_cli_leak_writes_nothing(self):  # AC-2
        self.playwright_project()
        leaks = {
            "別環境帳號": case(codegen="await page.getByText('boss').click();"),
            "標題": case(title="以 boss 登入"),
            "訊息": case(messages=["歡迎 qa-user"]),
            "前置鍵名": case(requires=["p'w"]),
            "別的網址寫法": case(codegen="await page.goto('http://app.example.test/x');"),
        }
        for name, leaking in leaks.items():
            with self.subTest(name):
                code, out, err = self.run_cli(inp(case("TC-00", "正常"), leaking))
                self.assertEqual(code, 1)
                self.assertNotIn("WROTE", out)
                self.assertEqual(self.written(), [])
                for value in SECRETS:
                    self.assertNotIn(value, out + err)

    def test_cli_per_key_password_writes_nothing(self):
        self.playwright_project()
        keys = "\n".join(f"await page.keyboard.press({json.dumps(k)});" for k in "p'w")
        code, out, err = self.run_cli(inp(case(codegen=keys)))
        self.assertEqual(code, 1)
        self.assertIn("串接", err)
        self.assertNotIn("p'w", out + err)
        self.assertEqual(self.written(), [])

    def assert_blocked(self, codegen, message, password="p'w"):
        self.secrets.write_text(f"uat-username: qa-user\nuat-password: {password}\n", encoding="utf-8")
        code, out, err = self.run_cli(inp(case(codegen=codegen), login=None))
        self.assertEqual(code, 1)
        self.assertIn(message, err)
        self.assertNotIn(password, out + err)
        self.assertEqual(self.written(), [])

    def test_per_key_typing_writes_nothing(self):  # 拆段之間夾了別的字面值或按鍵
        self.playwright_project()
        box = "await page.getByRole('textbox', { name: '密碼' })"
        key = "await page.keyboard.press"
        forms = {
            "press 帶 locator": [f"{box}.press('p');", f'{box}.press("\'");', f"{box}.press('w');"],
            "夾 Shift": [f"{key}('p');", f"{key}('Shift');", f'{key}("\'");', f"{key}('w');"],
            "Backspace 修正": [f"{key}('p');", f"{key}('x');", f"{key}('Backspace');",
                              f'{key}("\'");', f"{key}('w');"],
            "code 鍵名": [f"{key}('KeyP');", f"{key}('Quote');", f"{key}('KeyW');"],
        }
        for name, lines in forms.items():
            with self.subTest(name):
                self.assert_blocked("\n".join(lines), "逐鍵輸入可印字元")
        with self.subTest("大寫 Shift+X"):
            self.assert_blocked(f"{key}('p');\n{key}('Shift+W');\n{key}('9');", "逐鍵輸入可印字元", "pW9")

    def test_segmented_typing_writes_nothing(self):
        self.playwright_project()
        box = "await page.getByRole('textbox', { name: '密碼' })"
        for method in ("pressSequentially", "type", "insertText"):
            with self.subTest(method):
                self.assert_blocked("\n".join(f"{box}.{method}({json.dumps(v)});" for v in ("p", "'", "w")),
                                    "分段輸入")
        with self.subTest("分段加 Backspace 修正"):
            self.assert_blocked(f"{box}.pressSequentially(\"p'x\");\n{box}.press('Backspace');\n"
                                f"{box}.pressSequentially('w');", "分段輸入")

    def test_fill_then_press_sequentially_writes_nothing(self):  # fill 一段、再補完
        self.playwright_project()
        self.secrets.write_text("uat-username: qa-user\nuat-password: Hunter2pass!\n", encoding="utf-8")
        box = "await page.getByRole('textbox', { name: '密碼' })"
        code, out, err = self.run_cli(inp(case(codegen=f"{box}.fill('Hunter2');\n{box}.pressSequentially('pass!');"),
                                          login=None))
        self.assertEqual(code, 1)
        self.assertIn("分段輸入", err)
        self.assertNotIn("Hunter2", out + err)
        self.assertEqual(self.written(), [])

    def test_segmented_password_with_other_field_fill_between(self):  # N1：夾別欄 fill 不能讓分段漏網
        self.playwright_project()
        box = "await page.getByRole('textbox', { name: '密碼' })"
        name = "await page.getByRole('textbox', { name: '姓名' })"
        forms = {
            "夾別欄 fill": f"{box}.pressSequentially('Hunter2');\n{name}.fill('王');\n{box}.pressSequentially('pass!');",
            "夾別欄 fill 與 Backspace": f"{box}.pressSequentially('Hunter2x');\n{name}.fill('ab');\n"
                                       f"await page.keyboard.press('Backspace');\n{box}.pressSequentially('pass!');",
        }
        for label, code in forms.items():
            with self.subTest(label):
                self.assert_blocked(code, "分段輸入", "Hunter2pass!")

    def test_segmented_password_per_locator(self):  # 總審複審：fill 一段、別欄輸入、回密碼欄補完
        self.playwright_project()
        box = "await page.getByRole('textbox', { name: '密碼' })"
        name = "await page.getByRole('textbox', { name: '姓名' })"
        blocked = {
            "別欄 pressSequentially 切斷": f"{box}.fill('Hunter2');\n{name}.pressSequentially('abc');\n"
                                           f"{box}.pressSequentially('pass!');",
            "別欄 fill 加 Backspace": f"{box}.fill('Hunter2x');\n{name}.fill('ab');\n"
                                      f"{box}.press('Backspace');\n{box}.pressSequentially('pass!');",
            "keyboard Backspace 作用在最後輸入的欄": f"{box}.fill('Hunter2x');\n"
                                                  f"await page.keyboard.press('Backspace');\n{box}.pressSequentially('pass!');",
        }
        for label, code in blocked.items():
            with self.subTest(label):
                self.assert_blocked(code, "分段輸入", "Hunter2pass!")
        with self.subTest("密碼欄只有前半、後半打在別欄：fail-closed 擋（已接受的誤擋）"):
            self.assert_blocked(f"{box}.fill('Hunter');\n{name}.pressSequentially('2pass!');",
                                "分段輸入", "Hunter2pass!")
        same_field = {  # 同一個密碼欄的兩種寫法不能被當成兩欄
            "物件字面值空白": ("await page.getByRole('textbox', { name: '密碼' })",
                               "await page.getByRole('textbox', {name:'密碼'})"),
            "換行鏈式": ("await page.getByLabel('pwd')", "await page\n  .getByLabel('pwd')"),
            "getByLabel 對 locator": ("await page.getByLabel('pwd')", "await page.locator('#pwd')"),
            "單雙引號": ("await page.locator('#pwd')", 'await page.locator("#pwd")'),
            "變數對直寫": ("pw", "await page.locator('#pwd')"),
            ".first() 有無": ("await page.locator('#pwd')", "await page.locator('#pwd').first()"),
        }
        for label, (one, two) in same_field.items():
            with self.subTest(label):
                self.assert_blocked(f"{one}.fill('Hunter2');\n{two}.pressSequentially('pass!');",
                                    "分段輸入", "Hunter2pass!")
        with self.subTest("另一欄 press Tab 後 keyboard.type"):
            self.assert_blocked(f"{box}.fill('Hunter2');\n{name}.press('Tab');\n"
                                "await page.keyboard.type('pass!');", "分段輸入", "Hunter2pass!")
        with self.subTest("click 後 keyboard.type（密碼欄 fill、別欄 fill、回密碼欄 click）"):
            self.assert_blocked(f"{box}.fill('Hunter2');\n{name}.fill('王');\n{box}.click();\n"
                                "await page.keyboard.type('pass!');", "分段輸入", "Hunter2pass!")
        with self.subTest("無分號連續陳述式"):
            self.assert_blocked(f"{box}.fill('Hunter2')\n{name}.pressSequentially('abc')\n"
                                f"{box}.pressSequentially('pass!')", "分段輸入", "Hunter2pass!")
        with self.subTest("無分號同欄"):
            self.assert_blocked(f"{box}.fill('Hunter2')\n{box}.pressSequentially('pass!')",
                                "分段輸入", "Hunter2pass!")
        no_semi = lambda code: code.replace(";\n", "\n").rstrip(";")  # noqa: E731
        with self.subTest("無分號 b 型（別欄 fill 加 locator Backspace）"):
            self.assert_blocked(no_semi(blocked["別欄 fill 加 Backspace"]), "分段輸入", "Hunter2pass!")
        with self.subTest("無分號 未知欄 Backspace（I2 版）"):
            self.assert_blocked(
                f"{box}.fill('Hunter2x')\n{name}.pressSequentially('abc')\n{box}.click()\n"
                f"await page.keyboard.press('Backspace')\n{box}.pressSequentially('pass!')",
                "分段輸入", "Hunter2pass!")
        with self.subTest("無分號 I3 版（未知欄先打、密碼欄後出現）"):
            self.assert_blocked(
                f"{box}.click()\nawait page.keyboard.type('Hunter2')\n"
                f"{name}.pressSequentially('abc')\n{box}.pressSequentially('pass!')",
                "分段輸入", "Hunter2pass!")
        with self.subTest("N2 括號不平衡（陣列包住、沒有 await）"):
            self.assert_blocked("await page.locator('#pwd').fill('Hunter2');\n"
                                "await page.locator('#name').type('abc');\n"
                                "await Promise.all([page.locator('#pwd').type('pass!')]);",
                                "分段輸入", "Hunter2pass!")
        with self.subTest("N4 non-null keyboard!"):
            self.assert_blocked(f"{box}.click();\nawait page.keyboard!.type('Hunter2');\n"
                                f"{name}.pressSequentially('abc');\n{box}.pressSequentially('pass!');",
                                "分段輸入", "Hunter2pass!")
        with self.subTest("N5 未知欄 fill 之後才出現的已知欄"):
            self.assert_blocked("await (await page.$('#pwd')).fill('Hunter2');\n"
                                f"{name}.pressSequentially('abc');\n"
                                "await page.locator('#pwd').pressSequentially('pass!');",
                                "分段輸入", "Hunter2pass!")

    def test_segmented_unknown_locator(self):  # 判讀不到 locator（內層 await、keyboard）一律保守處理
        self.playwright_project()
        box = "await page.getByRole('textbox', { name: '密碼' })"
        name = "await page.getByRole('textbox', { name: '姓名' })"
        pw = "Hunter2pass!"
        inner = "await (await page.$('#pwd'))"
        cases = {
            "I1 內層 await（括號包住）": f"{box}.fill('Hunter2');\n{name}.pressSequentially('abc');\n{inner}.type('pass!');",
            "I1 locator 參數內的 await": f"{box}.fill('Hunter2');\n{name}.pressSequentially('abc');\n"
                                       "await page.locator(await sel()).pressSequentially('pass!');",
            "I2 未知欄 Backspace 後補完": f"{box}.fill('Hunter2x');\n{name}.pressSequentially('abc');\n{box}.click();\n"
                                        "await page.keyboard.press('End');\nawait page.keyboard.press('Backspace');\n"
                                        f"{box}.pressSequentially('pass!');",
            "I3 未知欄先打、密碼欄後出現": f"{box}.click();\nawait page.keyboard.type('Hunter2');\n"
                                        f"{name}.pressSequentially('abc');\n{box}.pressSequentially('pass!');",
            "I3 前面多一行姓名 fill": f"{name}.fill('王');\n{box}.click();\nawait page.keyboard.type('Hunter2');\n"
                                    f"{name}.pressSequentially('abc');\n{box}.pressSequentially('pass!');",
            "M4 optional chaining keyboard": f"{box}.click();\nawait page.keyboard?.type('Hunter2');\n"
                                            f"{name}.pressSequentially('abc');\n{box}.pressSequentially('pass!');",
            "M3 await( 緊接括號": f"{box}.fill('Hunter2');\n{name}.pressSequentially('abc');\n"
                                  "await(await page.$('#pwd')).type('pass!');",
        }
        for label, code in cases.items():
            with self.subTest(label):
                self.assert_blocked(code, "分段輸入", pw)

    def test_unknown_field_state_direct(self):  # 直接測累積邏輯：refilled 擋不到、只有 "?" 欄機制擋得到的輸入
        direct = {
            "M1 未知欄 fill、夾別欄輸入、未知欄補完":
                "await (await page.$('#pwd')).fill('Hunter2');\nawait x.pressSequentially('abc');\n"
                "await (await page.$('#pwd')).type('pass!');",
            "M2 兩個未知欄各自 fill，再補第一個":
                "await frameA.locator(await s).fill('Hunter2');\nawait frameB.locator(await s).fill('x');\n"
                "await frameA.locator(await s).type('pass!');",
        }
        for label, code in direct.items():
            with self.subTest(label), self.assertRaises(emit.LeakError):
                emit._assert_typing_clean(code, {"Hunter2pass!"})
        with self.subTest("候選數超過上限就 raise（fail-closed）"):
            code = "await a.fill('x');\n" + "await (await p).press('Backspace');\nawait (await p).type('ab');\n" * 80
            with self.assertRaises(emit.LeakError):
                emit._assert_typing_clean(code, {"zzzzzzzz"})

    def test_segmented_not_blocked(self):  # 各案例用乾淨目標檔，不依賴 subTest 順序
        box = "await page.getByRole('textbox', { name: '密碼' })"
        name = "await page.getByRole('textbox', { name: '姓名' })"
        allowed = {
            "姓名 fill、密碼欄 pressSequentially abc、多欄 fill 加 Enter":
                f"{name}.fill('王');\n{box}.pressSequentially('abc');\n"
                f"{name}.fill('李');\n{box}.fill('xyz');\nawait page.keyboard.press('Enter');",
            "密碼欄 fill Hunter2、姓名欄 fill pass!": f"{box}.fill('Hunter2');\n{name}.fill('pass!');",
        }
        for label, code in allowed.items():
            with self.subTest(label):
                self.playwright_project()
                self.target.unlink(missing_ok=True)
                self.secrets.write_text("uat-username: qa-user\nuat-password: Hunter2pass!\n", encoding="utf-8")
                status, _, err = self.run_cli(inp(case(codegen=code), login=None))
                self.assertEqual((status, err), (0, ""))
                self.assertTrue(self.target.exists())

    def test_unprintable_keys_and_shortcuts_allowed(self):
        self.playwright_project()
        keys = ("Enter", "Tab", "Control+A", "ControlOrMeta+a", "Meta+Shift+Z", "Alt+F4", "Shift", "Shift+Tab",
                "Escape", "Backspace", "Delete", "ArrowDown", "Home", "End", "PageUp", "PageDown", "F1", "F24")
        code = "\n".join(f"await page.keyboard.press('{k}');" for k in keys)
        code += "\nawait page.getByRole('textbox').pressSequentially('請假事由');"
        status, _, err = self.run_cli(inp(case(codegen=code)))
        self.assertEqual((status, err), (0, ""))
        self.assertIn("press('Control+A')", self.target.read_text(encoding="utf-8"))

    def test_other_keys_rejected(self):
        for key in ("a", "+", " ", "Shift+X", "KeyA", "Digit1", "Quote", "Space", "Numpad1", "F25"):
            with self.subTest(key=key), self.assertRaises(emit.LeakError):
                emit.assert_clean(f"await page.keyboard.press('{key}');", SECRETS, BASE)

    def test_secret_formed_by_header_comment(self):  # 檔頭行由多個欄位拼成
        self.playwright_project()
        for secret, cid, requires in (("ab：cd", "ab", ["cd"]), ("ab、cd", "TC-01", ["ab", "cd"])):
            with self.subTest(secret=secret):
                self.secrets.write_text(f"uat-username: qa-user\nuat-password: p'w\nprod-password: {secret}\n",
                                        encoding="utf-8")
                code, out, err = self.run_cli(inp(case(cid, requires=requires)))
                self.assertEqual(code, 1)
                self.assertNotIn(secret, out + err)
                self.assertEqual(self.written(), [])

    def test_account_matching_template_words_still_writes(self):  # 樣板自己寫的字不算外洩
        for user in ("test", "qa", "expect", "env"):
            with self.subTest(user=user):
                self.secrets.write_text(f"uat-username: {user}\nuat-password: Zx9-long-pass\n", encoding="utf-8")
                login = (f"await page.getByRole('textbox', {{ name: '帳號' }}).fill('{user}');\n"
                         "await page.getByRole('textbox', { name: '密碼' }).fill('Zx9-long-pass');")
                code, _, err = self.run_cli(inp(case(messages=["已送出"]), login=login), "--force")
                self.assertEqual((code, err), (0, ""))
                text = (self.fallback / "LV001.qa.spec.ts").read_text(encoding="utf-8")
                self.assertIn("fill(process.env.UAT_USERNAME)", text)
                self.assertNotIn("Zx9-long-pass", text)

    def test_account_overlapping_code_word_is_distinguishable(self):
        self.playwright_project()
        self.secrets.write_text("uat-username: page\nuat-password: Zx9-long-pass\n", encoding="utf-8")
        code, out, err = self.run_cli(inp(case(), login=None))
        self.assertEqual(code, 1)
        self.assertIn("帳密值與程式碼字詞重疊，請改用較長的測試帳號", err)
        self.assertNotIn("page", out + err)
        self.assertEqual(self.written(), [])

    def test_real_leak_is_not_reported_as_overlap(self):
        self.playwright_project()
        for name, leaking in (("字面值", case(codegen="await page.getByText('boss').click();")),
                              ("註解", case(codegen="await page.reload(); // boss")),
                              ("標題", case(title="boss"))):
            with self.subTest(name):
                code, _, err = self.run_cli(inp(leaking))
                self.assertEqual(code, 1)
                self.assertIn("含登入設定檔內的帳號或密碼", err)
                self.assertNotIn("重疊", err)
                self.assertEqual(self.written(), [])

    def test_requires_secret_formed_by_whitespace_folding(self):  # 檔頭會把空白併成一格
        self.playwright_project()
        self.secrets.write_text("uat-username: qa-user\nuat-password: p'w\nprod-password: ab cd\n", encoding="utf-8")
        code, _, _ = self.run_cli(inp(case(requires=["ab\ncd"])))
        self.assertEqual(code, 1)
        self.assertEqual(self.written(), [])

    def test_leak_keeps_existing_file_even_with_force(self):
        self.playwright_project()
        self.target.parent.mkdir()
        self.target.write_text("old\n", encoding="utf-8")
        code, _, _ = self.run_cli(inp(case(title="boss")), "--force")
        self.assertEqual(code, 1)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old\n")

    def test_existing_differs_exit3(self):
        self.playwright_project()
        self.target.parent.mkdir()
        self.target.write_text("// 舊內容\n// boss\n", encoding="utf-8")
        code, out, _ = self.run_cli(inp(case()))
        self.assertEqual(code, 3)
        self.assertIn("-// 舊內容", out)
        self.assertIn('+test.skip("TC-01 送出請假單"', out)
        self.assertNotIn("boss", out)  # 舊檔裡的秘密也不能印出來
        self.assertNotIn("WROTE", out)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "// 舊內容\n// boss\n")
        code, out, _ = self.run_cli(inp(case()), "--force")
        self.assertEqual(code, 0)
        self.assertIn("TC-01", self.target.read_text(encoding="utf-8"))
        code, out, _ = self.run_cli(inp(case()))  # 內容相同不算衝突
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[-1], f"WROTE {self.target}")

    def test_write_failure_leaves_no_partial_file(self):
        self.playwright_project()
        with mock.patch.object(emit.os, "replace", side_effect=OSError("disk full")):
            code, out, _ = self.run_cli(inp(case()))
        self.assertEqual(code, 1)
        self.assertNotIn("WROTE", out)
        self.assertEqual(self.written(), [])

    def test_empty_cases_raises(self):
        self.playwright_project()
        for data, extra in ((inp(), ()), (inp(case()), ("--pass", "")), (inp(case()), ("--pass", "TC-99"))):
            with self.subTest(extra=extra):
                code, out, _ = self.run_cli(data, *extra)
                self.assertEqual(code, 1)
                self.assertNotIn("WROTE", out)
                self.assertEqual(self.written(), [])

    def test_pass_option(self):
        self.playwright_project()
        code, _, _ = self.run_cli(inp(case(), case("TC-02", "查詢"), case("TC-03", "匯出")), "--pass", "TC-01,TC-03")
        self.assertEqual(code, 0)
        text = self.target.read_text(encoding="utf-8")
        self.assertIn("TC-03", text)
        self.assertNotIn("TC-02", text)

    def test_bad_input_exit1(self):
        self.playwright_project()
        bad = {
            "非 JSON": "not json",
            "缺 cases": {"feature": "LV001", "source": "qa-verify", "login": None},
            "feature 帶路徑": dict(inp(case()), feature="../evil"),
            "source 不明": dict(inp(case()), source="other"),
        }
        for name, data in bad.items():
            with self.subTest(name):
                code, out, err = self.run_cli(data)
                self.assertEqual(code, 1)
                self.assertTrue(err.strip())
                self.assertEqual(self.written(), [])
        code, _, _ = self.run_cli(inp(case()), prefix="stg")
        self.assertEqual(code, 1)
        self.assertEqual(self.written(), [])


if __name__ == "__main__":
    unittest.main()
