import contextlib, importlib.util, io, pathlib, tempfile, unittest, sys
from unittest import mock
HERE = pathlib.Path(__file__).parent
spec = importlib.util.spec_from_file_location("doctor", HERE / "browser-doctor.py")
doctor = importlib.util.module_from_spec(spec); spec.loader.exec_module(doctor)

class Registration(unittest.TestCase):
    def test_claude_isolated_ok(self):
        self.assertIsNone(doctor.check_claude_args(["/c", "npx", "-y", "chrome-devtools-mcp@latest", "--isolated", "--viewport", "1680x1000"]))
    def test_claude_browserurl_fails(self):
        r = doctor.check_claude_args(["/c", "npx", "chrome-devtools-mcp@latest", "--browserUrl=http://127.0.0.1:9222"])
        self.assertIn("--isolated", r)
    def test_codex_autoconnect_fails(self):
        r = doctor.check_codex_args(["/c", "npx", "chrome-devtools-mcp@latest", "--autoConnect", "--channel=stable"])
        self.assertIn("--isolated", r)

class Redact(unittest.TestCase):
    def test_missing_redact_warns(self):
        r = doctor.redact_warning(["-y", "chrome-devtools-mcp@latest", "--isolated"])
        self.assertIn("--redact-network-headers", r)
    def test_with_redact_no_warning(self):
        self.assertIsNone(doctor.redact_warning(["-y", "chrome-devtools-mcp@latest", "--isolated", "--redact-network-headers"]))
    def test_missing_registration_no_warning(self):
        self.assertIsNone(doctor.redact_warning("MISSING"))
        self.assertIsNone(doctor.redact_warning(None))
    def test_missing_redact_still_passes_check(self):
        self.assertIsNone(doctor.check_claude_args(["-y", "chrome-devtools-mcp@latest", "--isolated"]))

class Version(unittest.TestCase):
    def test_floor(self):
        self.assertTrue(doctor.version_ok("1.9.0"))
        self.assertTrue(doctor.version_ok("1.8.0"))
        self.assertFalse(doctor.version_ok("1.7.12"))

class MissingEntry(unittest.TestCase):
    def test_check_missing_entry(self):
        r = doctor.check_claude_args("MISSING")
        self.assertIn("未註冊", r)

class ParseUserDataDirs(unittest.TestCase):
    def test_live_dirs_regex_with_space(self):
        text = (
            'chrome.exe --user-data-dir="C:\\Users\\John Doe\\AppData\\Local\\Temp\\puppeteer_dev_chrome_profile-abc" --type=renderer\n'
            'chrome.exe --user-data-dir=C:\\Temp\\puppeteer_dev_chrome_profile-xyz\n'
            'chrome.exe --user-data-dir="C:\\Users\\username\\.cache\\claude-shared-chrome"'
        )
        got = doctor.parse_user_data_dirs(text)
        self.assertEqual(got, [
            "C:\\Users\\John Doe\\AppData\\Local\\Temp\\puppeteer_dev_chrome_profile-abc",
            "C:\\Temp\\puppeteer_dev_chrome_profile-xyz",
        ])

class Stale(unittest.TestCase):
    def test_only_unreferenced_dirs(self):
        with tempfile.TemporaryDirectory() as t:
            tmp = pathlib.Path(t)
            a = tmp / "puppeteer_dev_chrome_profile-aaaaaa"; a.mkdir()
            b = tmp / "puppeteer_dev_chrome_profile-bbbbbb"; b.mkdir()
            (tmp / "unrelated").mkdir()
            got = doctor.stale_profiles(tmp, live_dirs={str(b)})
            self.assertEqual(got, [a])

class Orphans(unittest.TestCase):
    def test_ppid1_server_only(self):
        lines = [
            "100 1 node /x/node_modules/.bin/chrome-devtools-mcp --isolated",
            "101 100 node /x/telemetry/watchdog",
            "102 1 npm exec chrome-devtools-mcp",
            "103 555 node /x/node_modules/.bin/chrome-devtools-mcp --isolated",
        ]
        self.assertEqual(doctor.orphan_server_pids(lines), [100])

class Playwright(unittest.TestCase):
    STD = ["-y", "@playwright/mcp@latest", "--isolated", "--headless", "--viewport-size", "1680x1000"]
    def test_ok(self): self.assertIsNone(doctor.check_playwright_args(self.STD))
    def test_windows_ok(self): self.assertIsNone(doctor.check_playwright_args(["/c", "npx"] + self.STD))
    def test_missing(self): self.assertIn("未註冊", doctor.check_playwright_args("MISSING"))
    def test_other_package(self):
        self.assertIn("不是 @playwright/mcp", doctor.check_playwright_args(["-y", "other-mcp", "--isolated"]))
    def test_not_isolated(self): self.assertIn("--isolated", doctor.check_playwright_args(["-y", "@playwright/mcp@latest"]))
    def test_codegen_none(self):
        self.assertIn("--codegen", doctor.check_playwright_args(self.STD + ["--codegen", "none"]))
        self.assertIn("--codegen", doctor.check_playwright_args(self.STD + ["--codegen=none"]))
    def test_output_dir_warn(self):
        self.assertIn("--output-dir", doctor.output_dir_warning(self.STD))
        self.assertIsNone(doctor.output_dir_warning(self.STD + ["--output-dir", "/tmp/playwright-mcp"]))
        self.assertIsNone(doctor.output_dir_warning(self.STD + ["--output-dir=/tmp/playwright-mcp"]))
        self.assertIsNone(doctor.output_dir_warning("MISSING"))
        self.assertIsNone(doctor.output_dir_warning(None))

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

class Main(unittest.TestCase):  # 接線：假註冊、副作用全部換掉
    CD = ["-y", "chrome-devtools-mcp@latest", "--isolated", "--redact-network-headers"]
    PW = ["-y", "@playwright/mcp@latest", "--isolated"]
    def run_(self, argv, claude, codex=None, version="1.9.0"):
        def args_of(reg):
            return lambda name="chrome-devtools": None if reg is None else reg.get(name, "MISSING")
        out = io.StringIO()
        with mock.patch.multiple(doctor, _claude_args=args_of(claude), _codex_args=args_of(codex),
                                 _pkg_version=mock.DEFAULT, stale_profiles=lambda *a: [],
                                 _live_profile_dirs=set, _ps_lines=list) as m, \
             mock.patch.object(sys, "argv", ["browser-doctor.py"] + argv), \
             contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as e:
            m["_pkg_version"].return_value = version
            doctor.main()
        return out.getvalue().splitlines(), e.exception.code, m["_pkg_version"].called
    def test_without_need_single_line_ignores_playwright(self):
        lines, code, _ = self.run_([], {"chrome-devtools": self.CD})
        self.assertEqual((lines, code), (["OK （清除殘留 profile 0、孤兒 server 0）"], 0))
    def test_need_playwright_skips_version_check_and_warns(self):
        lines, code, versioned = self.run_(["--need", "playwright"], {"chrome-devtools": self.CD, "playwright": self.PW})
        self.assertEqual((code, versioned, len(lines)), (0, False, 3))
        self.assertIn("；WARN playwright 註冊缺 --output-dir", lines[-1])
    def test_need_any_old_version_fails_only_chrome(self):
        lines, code, _ = self.run_(["--need", "any"], {"chrome-devtools": self.CD, "playwright": self.PW}, version="1.7.0")
        self.assertTrue(lines[0].startswith("chrome-devtools FAIL "))
        self.assertEqual((lines[1], code), ("playwright OK", 0))
    def test_unregistered_is_missing_without_version_check(self):
        lines, code, versioned = self.run_(["--need", "any"], {})
        self.assertTrue(lines[0].startswith("chrome-devtools MISSING "))
        self.assertTrue(lines[1].startswith("playwright MISSING "))
        self.assertEqual((code, versioned), (1, False))
    def test_one_host_lacking_is_fail(self):
        lines, code, _ = self.run_(["--need", "playwright"], {"playwright": self.PW}, codex={})
        self.assertTrue(lines[1].startswith("playwright FAIL "))
        self.assertEqual(code, 1)

if __name__ == "__main__":
    unittest.main()
