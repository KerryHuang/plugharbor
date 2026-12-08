#!/usr/bin/env python3
"""操作手冊產線腳本的品牌參數化測試。直接執行：python3 test_manual_brand.py

- 品牌來源優先序：--brand > 設定 manual-brand > 空字串（不寫任何品牌）
- 腳本、skill、agent 與範本原始碼不得含 .leak-denylist 的字串（檔案不存在時只略過該項）
- manual-reference.docx 的 metadata 與內容不得有作者、公司資訊
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent
ROOT = PLUGIN.parents[1]

MANUAL = """# 操作手冊：示範功能

| 項目 | 內容 |
|------|------|
| 功能名稱 | 示範功能 |
| 版本 | 1.0 |

## 1. 開始之前

內文。
"""


def load_module(name, filename):
    if str(HERE) not in sys.path:  # 腳本之間用裸 import（manual_brand）；從 repo 根目錄跑時要補
        sys.path.insert(0, str(HERE))
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_prep(cwd, *extra):
    src = Path(cwd) / "m.md"
    src.write_text(MANUAL, encoding="utf-8")
    out = Path(cwd) / "out.md"
    r = subprocess.run([sys.executable, str(HERE / "prep-docx-cover.py"), str(src), str(out), *extra],
                       cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return out.read_text(encoding="utf-8")


def write_config(cwd, brand):
    d = Path(cwd) / ".plugharbor"
    d.mkdir()
    (d / "lifecycle.yml").write_text("manual-brand: %s\n" % brand, encoding="utf-8")


class DocxCoverBrand(unittest.TestCase):
    def test_brand_argument_appears_in_cover(self):
        with tempfile.TemporaryDirectory() as d:
            out = run_prep(d, "--brand", "Acme")
            self.assertIn('custom-style="CoverBrand"', out)
            self.assertIn("Acme", out)

    def test_no_brand_no_config_writes_no_brand(self):
        with tempfile.TemporaryDirectory() as d:
            out = run_prep(d)
            self.assertNotIn("CoverBrand", out)
            self.assertIn("CoverTitle", out)

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "未安裝 PyYAML；無 PyYAML 的行為見 test_missing_pyyaml_fails_loudly")
    def test_brand_read_from_config(self):
        with tempfile.TemporaryDirectory() as d:
            write_config(d, "Beta")
            out = run_prep(d)
            self.assertIn("Beta", out)

    def test_argument_overrides_config(self):
        with tempfile.TemporaryDirectory() as d:
            write_config(d, "Beta")
            out = run_prep(d, "--brand", "Acme")
            self.assertIn("Acme", out)
            self.assertNotIn("Beta", out)

    def test_missing_pyyaml_fails_loudly(self):
        # config.py 退出碼 6（沒裝 PyYAML）不能被當成「沒設定品牌」而靜默寫出沒有品牌的手冊
        mod = load_module("manual_brand", "manual_brand.py")
        fake = subprocess.CompletedProcess([], 6, stdout="", stderr="缺少 PyYAML：請安裝\n")
        with mock.patch.object(mod.subprocess, "run", return_value=fake):
            with self.assertRaises(SystemExit) as cm:
                mod.resolve_brand(None)
        self.assertIn("PyYAML", str(cm.exception))

    def test_malformed_config_fails_loudly(self):
        mod = load_module("manual_brand", "manual_brand.py")
        fake = subprocess.CompletedProcess([], 2, stdout="", stderr=".plugharbor/lifecycle.yml 格式錯誤：...\n")
        with mock.patch.object(mod.subprocess, "run", return_value=fake):
            with self.assertRaises(SystemExit):
                mod.resolve_brand(None)

    def test_unset_config_is_not_an_error(self):
        mod = load_module("manual_brand", "manual_brand.py")
        fake = subprocess.CompletedProcess([], 2, stdout="", stderr="缺設定\n")
        with mock.patch.object(mod.subprocess, "run", return_value=fake):
            self.assertEqual(mod.resolve_brand(None), "")

    def test_empty_brand_argument_suppresses_config(self):
        with tempfile.TemporaryDirectory() as d:
            write_config(d, "Beta")
            out = run_prep(d, "--brand", "")
            self.assertNotIn("CoverBrand", out)
            self.assertNotIn("Beta", out)


@unittest.skipUnless(importlib.util.find_spec("markdown"), "未安裝 markdown，略過 PDF 封面測試")
class PdfCoverBrand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module("build_manual_pdf", "build-manual-pdf.py")

    def render(self, cwd, brand):
        src = Path(cwd) / "m.md"
        src.write_text(MANUAL, encoding="utf-8")
        return self.mod.render_html(str(src), brand)

    def test_brand_in_cover(self):
        with tempfile.TemporaryDirectory() as d:
            html = self.render(d, "Acme")
            self.assertIn('<div class="brand">Acme</div>', html)

    def test_empty_brand_writes_no_brand_div(self):
        with tempfile.TemporaryDirectory() as d:
            html = self.render(d, "")
            self.assertNotIn('class="brand"', html)

    def test_brand_is_escaped(self):
        with tempfile.TemporaryDirectory() as d:
            html = self.render(d, "A<b>&Co")
            self.assertIn("A&lt;b&gt;&amp;Co", html)


# 安裝快取只有本 plugin；在 repo 內缺檔仍要失敗
IN_REPO = (PLUGIN.parents[1] / ".claude-plugin" / "marketplace.json").is_file()


def find_bash():
    """Windows 的裸 bash 會解析成 WSL（看不到 Windows 路徑），改用 Git for Windows 的 bash.exe。"""
    if sys.platform != "win32":
        return "bash"
    git = shutil.which("git")
    if not git:
        return None
    # git.exe 在 Git\\cmd 或 Git\\mingw64\\bin：往上找有 bin\\bash.exe 的那層
    for parent in Path(git).resolve().parents[:3]:
        cand = parent / "bin" / "bash.exe"
        if cand.is_file():
            return str(cand)
    raise AssertionError("找到 git（%s）卻找不到 Git for Windows 的 bash.exe" % git)


class ScriptsSanity(unittest.TestCase):
    def test_shell_scripts_pass_bash_n(self):
        bash = find_bash()
        if not bash:
            self.skipTest("Windows 上沒有 git，無從找 Git Bash")
        for sh in HERE.glob("*.sh"):
            r = subprocess.run([bash, "-n", str(sh)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, "%s: %s" % (sh.name, r.stderr))

    @unittest.skipIf(sys.platform == "win32" and not IN_REPO, "不在 plugharbor repo 內（Windows 要讀 git index 的 x bit）")
    def test_shell_scripts_are_executable(self):
        for sh in HERE.glob("*.sh"):
            if sys.platform == "win32":  # NTFS 沒有 x bit，看 git index 記的 mode
                ls = subprocess.run(["git", "ls-files", "-s", "--", sh.name], cwd=HERE, capture_output=True, text=True)
                self.assertTrue(ls.stdout.startswith("100755 "), "%s 不可執行：%r" % (sh.name, ls.stdout))
            else:
                self.assertTrue(sh.stat().st_mode & 0o111, "%s 不可執行" % sh.name)

    def test_manual_packages_installed_together(self):
        # venv 看不到系統套件：手冊腳本（含它叫起的 config.py）要的套件必須在同一筆，一起裝
        deps = json.loads((PLUGIN / "skills" / "operation-manual" / "deps.json").read_text(encoding="utf-8"))["deps"]
        item = [d for d in deps if d["kind"] == "python"]
        self.assertEqual(len(item), 1)
        for mod in ("markdown", "fitz", "PIL", "yaml"):
            self.assertIn(mod, item[0]["check"])
        self.assertEqual(sorted(item[0]["install"].split()), ["markdown", "pillow", "pymupdf", "pyyaml"])

    def test_annotator_is_bundled(self):
        # lifecycle 要能單獨安裝：文件引用的標註器與換假資料工具必須在本 plugin 內
        for rel in ("scripts/annotate.py", "scripts/anonymize-page.js",
                    "references/annotate-spec.md", "references/anonymize-before-capture.md"):
            self.assertTrue((PLUGIN / rel).is_file(), rel)


class MissingDependencyHint(unittest.TestCase):
    """依賴缺失時要一行提示與正確退出碼，不是 traceback。"""

    def run_blocked(self, script, blocked, *args):
        code = ("import sys, runpy\n"
                "sys.path.insert(0, %r)\n"
                "for m in %r: sys.modules[m] = None\n"
                "sys.argv = [%r] + %r\n"
                "runpy.run_path(%r, run_name='__main__')\n") % (str(HERE), blocked, script, list(args), str(HERE / script))
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")

    def test_pdf_build_without_markdown_gives_hint(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "m.md"
            src.write_text(MANUAL, encoding="utf-8")
            r = self.run_blocked("build-manual-pdf.py", ["markdown"], str(src), "--brand", "")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("ensure-deps.py operation-manual", r.stderr)

    def test_stamp_without_fitz_gives_hint(self):
        r = self.run_blocked("build-manual-pdf.py", ["fitz"], "--help")
        self.assertEqual(r.returncode, 0)  # --help 不需要 fitz，確認腳本頂層沒有硬 import
        code = ("import sys, importlib.util\nsys.path.insert(0, %r)\nsys.modules['fitz'] = None\n"
                "spec = importlib.util.spec_from_file_location('b', %r)\n"
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
                "m.stamp_page_numbers('x.pdf')\n") % (str(HERE), str(HERE / "build-manual-pdf.py"))
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("ensure-deps.py operation-manual", r.stderr)

    def test_overflow_check_without_pillow_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = Path(d) / "x.pdf"
            pdf.write_bytes(b"%PDF-1.4\n")
            r = self.run_blocked("check-deck-overflow.py", ["PIL"], str(pdf))
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("ensure-deps.py operation-manual", r.stdout)

    def test_overflow_check_corrupt_pdf_exits_2(self):
        if importlib.util.find_spec("PIL") is None:
            self.skipTest("未安裝 Pillow")
        with tempfile.TemporaryDirectory() as d:
            pdf = Path(d) / "bad.pdf"
            pdf.write_text("not a pdf", encoding="utf-8")
            r = self.run_blocked("check-deck-overflow.py", [], str(pdf))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_overflow_check_missing_pdf_exits_2(self):
        if importlib.util.find_spec("PIL") is None:
            self.skipTest("未安裝 Pillow")
        r = self.run_blocked("check-deck-overflow.py", [], str(HERE / "nope.pdf"))
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)


def main_checkout():
    """在 linked worktree 裡回傳主 checkout 的根（.git 是檔案：gitdir: <主>/.git/worktrees/<名>）。"""
    git = ROOT / ".git"
    if not git.is_file():
        return None
    m = re.match(r"gitdir:\s*(.+)", git.read_text(encoding="utf-8").strip())
    return Path(m.group(1)).resolve().parents[2] if m else None


DENYLIST_PLACES = "$LEAK_DENYLIST、~/.config/plugharbor/leak-denylist、repo 根目錄或主 checkout 的 .leak-denylist"


def load_denylist():
    """依序取第一個存在的檔：$LEAK_DENYLIST、~/.config/plugharbor/leak-denylist、repo 根目錄、主 checkout 根目錄。"""
    cands = [Path(os.environ["LEAK_DENYLIST"])] if os.environ.get("LEAK_DENYLIST") else []
    cands += [Path.home() / ".config" / "plugharbor" / "leak-denylist", ROOT / ".leak-denylist"]
    if main := main_checkout():
        cands.append(main / ".leak-denylist")
    f = next((c for c in cands if c.is_file()), None)
    if f is None:
        return None
    pats = []
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pats.append(re.compile(line[len("regex:"):]) if line.startswith("regex:") else re.compile(re.escape(line)))
    return pats


def shipped_files():
    out = [p for p in HERE.iterdir() if p.is_file() and p.suffix in {".py", ".sh", ".css", ".docx"}]
    out += [p for p in (PLUGIN / "skills" / "operation-manual").rglob("*") if p.is_file()]
    out += list((PLUGIN / "agents").glob("manual-*.md"))
    return sorted(out)


def texts_of(path):
    """docx 展開成各個 zip 部件的文字，其餘直接讀。"""
    if path.suffix == ".docx":
        with zipfile.ZipFile(path) as z:
            return [z.read(n).decode("utf-8", "replace") for n in z.namelist()]
    return [path.read_text(encoding="utf-8", errors="replace")]


class DenylistLookupOrder(unittest.TestCase):
    """查找順序：LEAK_DENYLIST > 家目錄 ~/.config/plugharbor/leak-denylist > repo 根目錄。用假字串與暫存目錄。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "repo"
        self.home = self.base / "home"
        self.repo.mkdir()
        self.home.mkdir()
        env = {k: v for k, v in os.environ.items() if k != "LEAK_DENYLIST"}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home))  # Windows 的 Path.home() 讀 USERPROFILE
        for p in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys.modules[__name__], "ROOT", self.repo)):
            p.start()
            self.addCleanup(p.stop)

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def words(self):
        return [p.pattern for p in load_denylist()]

    def test_none_found_returns_none(self):
        self.assertIsNone(load_denylist())

    def test_home_location_is_read(self):
        self.put(self.home / ".config" / "plugharbor" / "leak-denylist", "HomeCorp\n")
        self.assertEqual(self.words(), ["HomeCorp"])

    def test_home_wins_over_repo_root(self):
        self.put(self.home / ".config" / "plugharbor" / "leak-denylist", "HomeCorp\n")
        self.put(self.repo / ".leak-denylist", "RepoCorp\n")
        self.assertEqual(self.words(), ["HomeCorp"])

    def test_env_wins_over_home(self):
        self.put(self.home / ".config" / "plugharbor" / "leak-denylist", "HomeCorp\n")
        f = self.put(self.base / "elsewhere.txt", "EnvCorp\n")
        with mock.patch.dict(os.environ, {"LEAK_DENYLIST": str(f)}):
            self.assertEqual(self.words(), ["EnvCorp"])

    def test_repo_root_still_works(self):
        self.put(self.repo / ".leak-denylist", "RepoCorp\n")
        self.assertEqual(self.words(), ["RepoCorp"])


class Leaks(unittest.TestCase):
    def test_denylist_has_no_hit_in_shipped_files(self):
        pats = load_denylist()
        if pats is None:
            self.skipTest(f"找不到 .leak-denylist（{DENYLIST_PLACES}；CI 環境正常），略過本項；其餘斷言照跑")
        hits = {}
        for path in shipped_files():
            n = sum(len(p.findall(t)) for t in texts_of(path) for p in pats)
            if n:
                hits[str(path.relative_to(ROOT))] = n
        # 只印命中數與檔案路徑，不印黑名單內容
        self.assertEqual(hits, {}, "denylist 命中（檔案: 次數）")

    def test_reference_docx_has_no_author_metadata(self):
        docx = HERE / "manual-reference.docx"
        with zipfile.ZipFile(docx) as z:
            core = z.read("docProps/core.xml").decode("utf-8") if "docProps/core.xml" in z.namelist() else ""
            app = z.read("docProps/app.xml").decode("utf-8") if "docProps/app.xml" in z.namelist() else ""
        for tag in ("dc:creator", "cp:lastModifiedBy"):
            m = re.search(r"<%s[^>]*>([^<]*)</%s>" % (tag, tag), core)
            self.assertTrue(m is None or m.group(1).strip() in ("", "unknown"), "%s 不是空或通用值" % tag)
        m = re.search(r"<Company>([^<]*)</Company>", app)
        self.assertTrue(m is None or m.group(1).strip() == "", "Company 不是空值")


if __name__ == "__main__":
    unittest.main()
