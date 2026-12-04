"""ensure-deps.py 的測試。直接執行：python3 plugins/toolkit/scripts/test_ensure_deps.py"""
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load():
    spec = importlib.util.spec_from_file_location("ensure_deps_under_test", HERE / "ensure-deps.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FAIL_CHECK = " ".join(shlex.quote(a) for a in (sys.executable, "-c", "import sys; sys.exit(1)"))
INSTALL_X = {"darwin": "install-x", "win32": "install-x", "linux": "install-x"}


def item(name="x", kind="python", tier="auto", check="import json", **extra):
    d = {"name": name, "kind": kind, "tier": tier, "check": check}
    if kind in ("python", "node") and tier == "auto":
        d["install"] = name
    d.update(extra)
    return d


ASK = item("no-such-cli-xyz", "cli", "ask", "no-such-cli-xyz --version", install=INSTALL_X)
MANUAL = item("token", "credential", "manual", FAIL_CHECK)
BROKEN_PKG = item("no-such-pkg-xyz", check="import no_such_pkg_xyz")


class EnsureDepsCli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.plugin = self.tmp / "p"
        (self.plugin / "scripts").mkdir(parents=True)
        for name in ("ensure-deps.py", "deps_bootstrap.py"):
            shutil.copy(HERE / name, self.plugin / "scripts" / name)
        self.write(".claude-plugin/plugin.json", {"name": "demo"})

    def write(self, rel, data):
        p = self.plugin / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def decl(self, *deps, **top):
        self.write("skills/s/deps.json", dict(top, deps=list(deps)))

    def run_cli(self, *args, skill="s"):
        data = str(self.tmp / "data")
        env = dict(os.environ, XDG_DATA_HOME=data, PYTHONIOENCODING="utf-8", LOCALAPPDATA=data, PIP_NO_INDEX="1", UV_OFFLINE="1")
        script = str(self.plugin / "scripts" / "ensure-deps.py")
        return subprocess.run([sys.executable, script, skill, *args], env=env, cwd=str(self.tmp),
                              capture_output=True, text=True)

    def report(self, *args):
        r = self.run_cli("--json", *args)
        return r.returncode, json.loads(r.stdout)

    def test_all_ready_exit0(self):
        self.decl(item())
        rc, out = self.report()
        self.assertEqual(rc, 0)
        self.assertEqual((out["skill"], out["exit"], out["venv_python"]), ("s", 0, None))
        self.assertEqual(out["items"][0]["status"], "ok")
        self.assertEqual(set(out["items"][0]),
                         {"name", "kind", "tier", "optional", "status", "install", "fallback", "detail"})

    def test_ask_missing_exit10(self):
        self.decl(ASK)
        r = self.run_cli()
        self.assertEqual(r.returncode, 10, r.stderr)
        self.assertIn("[missing] no-such-cli-xyz（cli/ask）", r.stdout)
        self.assertIn("install-x", r.stdout)

    def test_manual_missing_exit11(self):
        self.decl(MANUAL)
        self.assertEqual(self.run_cli().returncode, 11)

    def test_optional_only_exit12(self):
        self.decl(dict(ASK, optional=True, fallback="改走 Y"))
        r = self.run_cli()
        self.assertEqual(r.returncode, 12, r.stderr)
        self.assertIn("改走 Y", r.stdout)

    def test_auto_install_success(self):
        # 安裝指令成功且 check 轉為通過 → installed（node 類以 shell 執行 install）
        check = " ".join(shlex.quote(a) for a in (
            sys.executable, "-c", "import os,sys; sys.exit(not os.path.exists('marker'))"))
        make = " ".join(shlex.quote(a) for a in (sys.executable, "-c", "open('marker','w').close()"))
        self.decl(item("m", "node", check=check, install=make))
        rc, out = self.report()
        self.assertEqual((rc, out["items"][0]["status"]), (0, "installed"))

    def test_auto_install_fail_exit1(self):
        self.decl(BROKEN_PKG)
        rc, out = self.report()
        self.assertEqual(rc, 1)
        self.assertEqual(out["items"][0]["status"], "failed")
        self.assertTrue(out["items"][0]["detail"])
        self.assertTrue(out["venv_python"])
        self.assertIn("venv python: " + out["venv_python"], self.run_cli().stdout.splitlines()[-1])

    def test_optional_install_fail_is_1(self):
        self.decl(dict(BROKEN_PKG, optional=True, fallback="改走 Y"), MANUAL)
        self.assertEqual(self.run_cli().returncode, 1)

    def test_priority_manual_over_ask(self):
        self.decl(ASK, MANUAL)
        self.assertEqual(self.run_cli().returncode, 11)

    def test_check_flag_never_installs(self):
        self.decl(BROKEN_PKG)
        rc, out = self.report("--check")
        self.assertEqual((rc, out["items"][0]["status"]), (10, "missing"))
        self.assertFalse((self.tmp / "data" / "plugharbor" / "venv" / "demo").exists())

    def test_include_plugin(self):
        self.write("deps.json", {"deps": [ASK]})
        self.decl(include=["plugin"])
        self.assertEqual(self.run_cli().returncode, 10)

    def test_mcp_agent_check(self):
        self.decl(item("linear", "mcp", "ask", "用 ToolSearch 確認"))
        rc, out = self.report()
        self.assertEqual((rc, out["items"][0]["status"]), (0, "agent-check"))
        self.assertIn("用 ToolSearch 確認", self.run_cli().stdout)

    def test_cli_exit2_cases(self):
        cases = {
            "壞 JSON": "{",
            "未知 tier": {"deps": [item(tier="maybe")]},
            "cli 配 auto": {"deps": [item(kind="cli", install="x")]},
            "include 無 plugin 層": {"include": ["plugin"], "deps": []},
            "頂層非物件": [],
            "skill 不存在": None,
        }
        for label, content in cases.items():
            with self.subTest(label):
                if content is not None:
                    self.write("skills/s/deps.json", content)
                r = self.run_cli(skill="s" if content is not None else "nope")
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertTrue(r.stderr.strip())
                self.assertNotIn("Traceback", r.stderr)

    def test_bad_plugin_layer_exit2(self):
        self.decl(include=["plugin"])
        for content in ("{", {"deps": [item(tier="maybe")]}, {"include": ["plugin"], "deps": []}):
            with self.subTest(content=content):
                self.write("deps.json", content)
                r = self.run_cli()
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertNotIn("Traceback", r.stderr)

    def test_broken_bootstrap_exit2(self):
        self.decl(item())
        path = self.plugin / "scripts" / "deps_bootstrap.py"
        for label, content in (("語法錯", "def (:\n"), ("檔案不在", None)):
            with self.subTest(label):
                if content is None:
                    path.unlink()
                else:
                    path.write_text(content, encoding="utf-8")
                r = self.run_cli()
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertIn("deps_bootstrap.py", r.stderr)


class SchemaErrors(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mod = load()

    def errors(self, *deps, **top):
        return self.mod.schema_errors(dict(top, deps=list(deps)), self.root)

    def test_schema_errors(self):
        no_check = item()
        del no_check["check"]
        bad = {
            "未知 tier": item(tier="maybe"),
            "未知 kind": item(kind="ruby", tier="ask"),
            "缺 check": no_check,
            "optional 無 fallback": item(optional=True),
            "auto 配 cli": item(kind="cli", install="x"),
            "node 全域安裝": item(kind="node", install="npm install -g x"),
            "node 系統級（單一平台）": item(kind="node", install=dict(INSTALL_X, linux="sudo npm i x")),
            "auto 缺 install": {"name": "x", "kind": "python", "tier": "auto", "check": "import x"},
            "install 型別錯": item(install=["x"]),
            "kind 型別錯": item(kind=[], tier="ask"),
            "item 非物件": "x",
        }
        for label, dep in bad.items():
            with self.subTest(label):
                self.assertEqual(len(self.errors(dep)), 1, self.errors(dep))
        self.assertEqual(len(self.errors(include=["plugin"])), 1)
        self.assertEqual(self.errors(item(kind="node", install="npm install --prefix work x")), [])

    def test_include_existing_plugin_decl(self):
        (self.root / "deps.json").write_text('{"deps": []}', encoding="utf-8")
        self.assertEqual(self.errors(include=["plugin"]), [])

    def test_unknown_keys(self):
        errs = self.errors(item(), includes=["plugin"])
        self.assertEqual(len(errs), 1, errs)
        for word in ("includes", "include", "deps"):
            self.assertIn(word, errs[0])
        errs = self.errors(item(optonal=True))
        self.assertEqual(len(errs), 1, errs)
        for word in ("optonal", "name", "kind", "tier", "check", "optional", "install", "fallback"):
            self.assertIn(word, errs[0])

    def test_plugin_level_forbids_include(self):
        (self.root / "deps.json").write_text('{"deps": []}', encoding="utf-8")
        decl = {"include": ["plugin"], "deps": []}
        self.assertEqual(self.mod.schema_errors(decl, self.root, level="skill"), [])
        errs = self.mod.schema_errors(decl, self.root, level="plugin")
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("include", errs[0])
        self.assertEqual(self.mod.schema_errors({"deps": []}, self.root, level="plugin"), [])

    def test_node_auto_global_forms(self):
        blocked = ("npm i -g x", "npm i -gD x", "npm i -ug x", "npm i --global x",
                   "npm i --location=global x", "npm i --location global x",
                   "sudo npm i x", "/usr/bin/sudo npm i x", "cd w&&brew install x", "apt-get install x")
        allowed = ("npm i @a/sudo-x", "npm install --prefix work x", "npm i x-g @g/apt",
                   "npm i --legacy-peer-deps x", "npm i --location=project x")
        for command in blocked:
            with self.subTest(command):
                self.assertEqual(len(self.errors(item(kind="node", install=command))), 1)
        for command in allowed:
            with self.subTest(command):
                self.assertEqual(self.errors(item(kind="node", install=command)), [])


if __name__ == "__main__":
    unittest.main()
