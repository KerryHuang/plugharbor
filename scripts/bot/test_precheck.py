"""precheck.py 的 exit code 契約與各 check 測試。直接執行：python3 scripts/bot/test_precheck.py"""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import precheck  # noqa: E402

ONE = {"id": "x", "kind": "x", "severity": "low", "detail": "d", "autofix": False}


def fake_run(returncode=0, stdout="", stderr=""):
    def run(args, **kwargs):
        return subprocess.CompletedProcess(args, returncode, stdout, stderr)

    return run


class Main(unittest.TestCase):
    def run_main(self, checks):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "findings.json"
            buf = io.StringIO()
            with mock.patch.object(precheck, "build_checks", lambda mode, repo: checks):
                with redirect_stdout(buf):
                    code = precheck.main(["--mode", "weekly", "--out", str(out), "--repo", tmp])
            return code, buf.getvalue(), json.loads(out.read_text(encoding="utf-8"))

    def test_empty_findings_exit_3_and_prints_marker(self):
        code, stdout, data = self.run_main([lambda: [], lambda: []])
        self.assertEqual(code, 3)
        self.assertIn("NO_FINDINGS", stdout)
        self.assertEqual(data["findings"], [])
        self.assertEqual(data["mode"], "weekly")
        self.assertIn("T", data["generated"])

    def test_findings_exit_0(self):
        code, stdout, data = self.run_main([lambda: [ONE]])
        self.assertEqual(code, 0)
        self.assertNotIn("NO_FINDINGS", stdout)
        self.assertEqual(data["findings"], [ONE])

    def test_crashing_check_becomes_precheck_error(self):
        def check_boom():
            raise RuntimeError("boom")

        code, _, data = self.run_main([check_boom, lambda: [ONE]])
        self.assertEqual(code, 0)
        errors = [f for f in data["findings"] if f["kind"] == "precheck-error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["severity"], "high")
        self.assertIs(errors[0]["autofix"], False)
        self.assertIn("check_boom", errors[0]["detail"])
        self.assertIn("boom", errors[0]["detail"])
        self.assertIn(ONE, data["findings"])  # 一個 check 壞掉不影響其他


class Checks(unittest.TestCase):
    def test_validate_fail_is_autofix(self):
        stdout = "\n".join(f"line{i}" for i in range(30))
        findings = precheck.check_validate(Path("."), run=fake_run(1, stdout))
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["kind"], "validate-fail")
        self.assertEqual(findings[0]["severity"], "high")
        self.assertIs(findings[0]["autofix"], True)
        self.assertEqual(findings[0]["detail"].splitlines(), [f"line{i}" for i in range(10, 30)])
        self.assertEqual(precheck.check_validate(Path("."), run=fake_run(0, "ok")), [])

    def test_ci_red(self):
        findings = precheck.check_ci(run=fake_run(stdout='[{"conclusion":"failure"}]'))
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["kind"], "ci-red")
        self.assertEqual(findings[0]["severity"], "high")
        self.assertIs(findings[0]["autofix"], False)
        self.assertEqual(precheck.check_ci(run=fake_run(stdout='[{"conclusion":"success"}]')), [])

    def test_ci_unreachable_is_not_a_pass(self):
        with self.assertRaisesRegex(RuntimeError, "no network"):
            precheck.check_ci(run=fake_run(1, stderr="no network"))
        with self.assertRaises(RuntimeError):
            precheck.check_ci(run=fake_run(stdout="[]"))

    def test_monthly_always_has_finding(self):
        findings = precheck.check_monthly_due("monthly")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["kind"], "monthly-healthcheck")
        self.assertEqual(findings[0]["severity"], "medium")
        self.assertEqual(precheck.check_monthly_due("weekly"), [])


if __name__ == "__main__":
    unittest.main()
