#!/usr/bin/env python3
"""qa_spec_input.py 的測試。直接執行：python3 test_qa_spec_input.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from judge import judge
from qa_spec_input import build
from test_validate import fixtures, plan, run_ui

CODE = "await page.getByRole('button', { name: '儲存' }).click();"


def inputs(status="PASS", codegen=CODE):
    """一條 TC 的 plan／run-ui／verdict。"""
    r = run_ui()
    r["rules"]["TC-C-002"]["codegen"] = codegen
    return plan(), r, {"cases": [{"id": "TC-C-002", "狀態": status}]}


class TestBuild(unittest.TestCase):
    def test_only_pass_with_codegen(self):
        p, r, _ = inputs()
        base_case, base_rule = p["cases"][0], r["rules"]["TC-C-002"]
        variants = {"收": ("PASS", CODE), "沒過": ("FAIL", CODE), "null": ("PASS", None),
                    "空字串": ("PASS", ""), "只有空白": ("PASS", " \n")}
        p["cases"] = [dict(base_case, id=i) for i in variants]
        r["rules"] = {i: dict(base_rule, codegen=c) for i, (_, c) in variants.items()}
        del r["rules"]["null"]["codegen"]  # 舊檔沒有這個鍵
        r["_meta"]["login_codegen"] = "await page.goto('/login');"
        p["cases"][0]["前置資料"] = [{"條件": "存在一筆訂單分類", "用途": "被改"}]
        verdict = {"cases": [{"id": i, "狀態": s} for i, (s, _) in variants.items()]}
        self.assertEqual(build(p, r, verdict), {
            "feature": "ordercat", "source": "qa-verify", "login": "await page.goto('/login');",
            "cases": [{"id": "收", "title": "長度 分類代號", "codegen": CODE,
                       "expect_messages": ["最多 3 個字元"], "requires": ["存在一筆訂單分類"]}]})

    def test_real_judge_verdict(self):
        p, r, _ = inputs()
        r["rules"]["TC-C-002"].update(結果="擋下", 訊息="最多 3 個字元")
        out = build(p, r, judge(p, fixtures(解析=[]), r))
        self.assertEqual([c["id"] for c in out["cases"]], ["TC-C-002"])
        self.assertIsNone(out["login"])

    def test_verbatim_message_only(self):
        for mode, message, expected in (("逐字", "最多 3 個字元", ["最多 3 個字元"]),
                                        ("語意", "最多 3 個字元", []),
                                        ("逐字", None, []), ("逐字", "", [])):
            p, r, v = inputs()
            p["cases"][0]["預期"].update(訊息=message, 訊息比對=mode)
            self.assertEqual(build(p, r, v)["cases"][0]["expect_messages"], expected, (mode, message))

    def test_writes_reported_and_delete_skipped(self):
        base = inputs()[0]["cases"][0]
        print_cases = {"TC-W": "建立", "TC-N": "無", "TC-D": "刪除"}
        p, r, _ = inputs()
        p["cases"] = [dict(base, id=i, 寫入=w) for i, w in print_cases.items()]
        r["rules"] = {i: dict(r["rules"]["TC-C-002"]) for i in print_cases}
        verdict = {"cases": [{"id": i, "狀態": "PASS"} for i in print_cases]}
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            built = build(p, r, verdict)
        self.assertEqual([c["id"] for c in built["cases"]], ["TC-W", "TC-N"])
        lines = out.getvalue().splitlines()
        self.assertIn("WRITES TC-W 建立", lines)
        self.assertIn("SKIP_DELETE TC-D", lines)
        self.assertFalse(any(l.startswith("WRITES TC-N") for l in lines))

    def test_title_without_field(self):
        p, r, v = inputs()
        p["cases"][0]["欄位"] = None
        self.assertEqual(build(p, r, v)["cases"][0]["title"], "長度")

    def test_pass_case_missing_observation_raises(self):
        p, r, v = inputs()
        r["rules"] = {}
        with self.assertRaises(KeyError):
            build(p, r, v)


class TestCli(unittest.TestCase):
    def run_cli(self, d, status):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qa_spec_input.py")
        paths = [os.path.join(d, n) for n in ("plan.yml", "run-ui.yml", "verdict.json")]
        for path, doc in zip(paths, inputs(status)):
            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False)  # JSON 也是合法 YAML
        out = os.path.join(d, "spec-input.json")
        r = subprocess.run([sys.executable, script, *paths, out], capture_output=True, text=True,
                           encoding="utf-8")
        return r, out

    def test_writes_json(self):
        with tempfile.TemporaryDirectory() as d:
            r, out = self.run_cli(d, "PASS")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            with open(out, encoding="utf-8") as f:
                self.assertEqual(json.load(f), build(*inputs()))

    def test_no_pass_exit2(self):
        with tempfile.TemporaryDirectory() as d:
            r, out = self.run_cli(d, "FAIL")
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertEqual(r.stdout.strip(), "NO_PASS")
            self.assertFalse(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
