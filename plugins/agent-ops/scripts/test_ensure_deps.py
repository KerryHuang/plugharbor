"""ensure-deps.py 的測試。直接執行：python3 plugins/agent-ops/scripts/test_ensure_deps.py"""
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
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
        d["install"] = name if kind == "python" else f"npm install --prefix work {name}"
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

    def run_cli(self, *args, skill="s", extra_env=None):
        data = str(self.tmp / "data")
        env = dict(os.environ, XDG_DATA_HOME=data, PYTHONIOENCODING="utf-8", LOCALAPPDATA=data, PIP_NO_INDEX="1", UV_OFFLINE="1")
        env.update(extra_env or {})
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

    def test_cli_check_python3_uses_current_interpreter(self):
        empty = self.tmp / "empty-path"
        empty.mkdir()
        for name in ("python3", "python"):
            self.decl(item(name, "cli", "ask", f'{name} -c "import sys; sys.exit(0)"', install=INSTALL_X))
            r = self.run_cli(extra_env={"PATH": str(empty)})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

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
        argv = (sys.executable, "-c", "open('marker','w').close()", "--prefix", "work")
        # install 交給本機 shell：Windows 的 cmd.exe 不認 POSIX 單引號
        make = subprocess.list2cmdline(argv) if sys.platform == "win32" else shlex.join(argv)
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

    def make_lock(self):
        lock = self.tmp / "data" / "plugharbor" / "venv" / "demo.lock"
        lock.mkdir(parents=True)
        return lock

    def locked_run(self, timeout):
        r = self.run_cli("--json", extra_env={"PLUGHARBOR_DEPS_LOCK_TIMEOUT": timeout})
        return r.returncode, json.loads(r.stdout)["items"][0]

    def test_lock_timeout_exit1(self):
        self.decl(BROKEN_PKG)
        lock = self.make_lock()
        rc, got = self.locked_run("1")
        self.assertEqual((rc, got["status"]), (1, "failed"))
        self.assertIn("等不到 venv 鎖：", got["detail"])
        self.assertIn("demo.lock", got["detail"])
        self.assertTrue(lock.is_dir(), "別人的鎖不能刪")
        self.assertFalse((lock.parent / "demo").exists())

    def test_lock_released_by_other_then_proceeds(self):
        self.decl(BROKEN_PKG)
        lock = self.make_lock()
        timer = threading.Timer(0.5, lock.rmdir)
        timer.start()
        self.addCleanup(timer.join)
        rc, got = self.locked_run("5")
        self.assertEqual(rc, 1)
        self.assertNotIn("venv 鎖", got["detail"])
        self.assertFalse(lock.exists(), "安裝失敗也要釋放鎖")

    def test_lock_recheck_skips_install(self):
        # 等鎖期間別的程序裝好了 → 取得鎖後重新檢查，不再建 venv
        check = "import os,sys; sys.exit(not os.path.exists('marker'))"
        self.decl(item("m", check=check))
        lock = self.make_lock()

        def other_process_finishes():
            (self.tmp / "marker").touch()
            lock.rmdir()

        timer = threading.Timer(1.0, other_process_finishes)
        timer.start()
        self.addCleanup(timer.join)
        rc, _ = self.locked_run("10")
        self.assertEqual(rc, 0)
        self.assertFalse((lock.parent / "demo").exists())

    def test_stale_lock_stolen(self):
        self.decl(BROKEN_PKG)
        lock = self.make_lock()
        old = time.time() - 1000
        os.utime(lock, (old, old))
        rc, got = self.locked_run("1")
        self.assertEqual(rc, 1)
        self.assertNotIn("venv 鎖", got["detail"])
        self.assertFalse(lock.exists())

    def test_url_install_is_described_not_command(self):
        url = "https://example.com/install"
        self.decl(dict(ASK, install={"darwin": url, "win32": url, "linux": url}))
        out = self.run_cli().stdout
        self.assertIn("安裝說明：" + url, out)
        self.assertNotIn("安裝：" + url, out)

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


class RunOutputEncoding(unittest.TestCase):
    """失敗訊息：cmd.exe 輸出 OEM code page（繁中是 cp950），pip／uv 等可能輸出 UTF-8。"""

    def run_failing(self, stderr: bytes):
        mod = load()
        mod.FALLBACK_ENCODING = "cp950"  # 固定下來，非 Windows 的 CI 也驗得到
        code = f"import sys; sys.stderr.buffer.write({stderr!r}); sys.exit(3)"
        return mod._run([sys.executable, "-c", code])

    def test_oem_output_is_readable(self):
        self.assertEqual(self.run_failing("不是內部或外部命令\r\n".encode("cp950")),
                         (False, "exit 3\n不是內部或外部命令"))

    def test_mixed_utf8_and_oem_lines(self):
        stderr = "找不到套件\n".encode("utf-8") + "存取被拒\n".encode("cp950")
        self.assertEqual(self.run_failing(stderr), (False, "exit 3\n找不到套件\n存取被拒"))

    def test_undecodable_bytes_are_replaced(self):
        ok, detail = self.run_failing(b"bad \xff\n")
        self.assertFalse(ok)
        self.assertEqual(detail, "exit 3\nbad �")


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
                   "sudo npm i x", "/usr/bin/sudo npm i x", "brew install x", "apt-get install x")
        blocked = tuple(c + " --prefix work" for c in blocked)
        allowed = ("npm i @a/sudo-x", "npm i x-g @g/apt",
                   "npm i --legacy-peer-deps x", "npm i --location=project x")
        allowed = tuple(c + " --prefix work" for c in allowed) \
            + ("npm install --prefix work x", "npm i --prefix=work/sub x", 'npm i --prefix "my work" x')
        for command in blocked:
            with self.subTest(command):
                self.assertEqual(len(self.errors(item(kind="node", install=command))), 1)
        for command in allowed:
            with self.subTest(command):
                self.assertEqual(self.errors(item(kind="node", install=command)), [])

    def test_node_auto_requires_local_prefix(self):
        bad = ("npm install x", "npm install --prefix /usr/local x", "npm install --prefix ../x y",
               "npm install --prefix a/../../x y", "npm install --prefix ~/x y",
               "npm install --prefix=/opt y", r"npm install --prefix \\srv\x y",
               r"npm install --prefix C:\x y", "npm install --prefix $HOME/x y",
               "npm install --prefix %TEMP% y", "npm install --prefix '/usr' y",
               "npm install x --prefix", "npm install --prefix work --prefix /usr y",
               "npm install --prefix work x && rm -rf /", "npm install --prefix work x; ls",
               "npm install --prefix work x | sh", "npm install --prefix work x > /etc/f",
               "npm install --prefix work x < f", "npm install --prefix work `id`",
               "npm install --prefix work $(id)", "npm install --prefix work x\nrm -rf y")
        for command in bad:
            with self.subTest(command):
                errs = self.errors(item(kind="node", install=command))
                self.assertEqual(len(errs), 1, errs)
                self.assertIn("改成 tier ask，或用 --prefix 指向工作目錄內的相對路徑", errs[0])
        mixed = dict.fromkeys(("darwin", "win32"), "npm i --prefix work x")
        self.assertEqual(len(self.errors(item(kind="node", install=dict(mixed, linux="npm i x")))), 1)


class DispatchLayerDocs(unittest.TestCase):
    """派工層只有 agent-dispatch 第 5 節一份依據；缺 herdr TUI 不得被說成不能開 pane。"""

    SKILLS = HERE.parent / "skills"

    def read(self, rel):
        return (self.SKILLS / rel).read_text(encoding="utf-8")

    def test_missing_herdr_cli_does_not_rule_out_panes(self):
        for skill in ("unattended", "agent-dispatch"):
            deps = {d["name"]: d for d in json.loads(self.read(f"{skill}/deps.json"))["deps"]}
            for name in ("herdr", "herdr-app", "hc"):
                with self.subTest(skill=skill, dep=name):
                    fallback = deps[name]["fallback"]
                    self.assertIn("mux.py env", fallback)
                    self.assertNotIn("「backend 是 none」做法", fallback)
                    self.assertNotIn("依序退到下一層", fallback)

    def test_unattended_defers_to_agent_dispatch_layers(self):
        ref = self.read("unattended/references/dispatch.md")
        rows = [x for x in ref.splitlines() if x.startswith("| 實作（`implement`）")]
        self.assertEqual(len(rows), 1)
        self.assertIn("照下面選層", rows[0])
        self.assertNotIn("背景", rows[0])
        layer = ref.split("**派第一個 worker 前先選層**", 1)[1].split("\n## ", 1)[0]
        for text in ("agent-dispatch 第 5 節", "mux.py env", "派工層：", "只有這三種情況用背景 worker", "Orca worker", "Ghostty 分割", "各層合計", ".plugharbor/unattended.md", "告訴使用者原因"):
            self.assertIn(text, layer)
        pane = ref.split("## 開 Herdr pane", 1)[1].split("\n## ", 1)[0]
        for text in ("`visible:false` 不是退回背景的理由", "--add-dir", "不 push、不合併", "result-r<輪次>.md", "--resume", "`alive` 只表示終端還在", "只剩 `claude-api`"):
            self.assertIn(text, pane)
        subagent = ref.split("## 什麼時候改用 Agent subagent", 1)[1].split("\n## ", 1)[0]
        for text in ("`cli_not_found`", "要中途問人"):
            self.assertIn(text, subagent)
        impl = [x for x in self.read("unattended/SKILL.md").splitlines() if x.startswith("2. 派實作")]
        self.assertEqual(len(impl), 1)
        self.assertIn("看得見的 pane 優先", impl[0])

    def test_resume_covers_pane_workers(self):
        for rel in ("unattended/SKILL.md", "unattended/references/autopilot.md"):
            with self.subTest(rel=rel):
                self.assertIn("還沒收尾的 pane 與背景 worker", self.read(rel))

    def test_user_rule_rows_do_not_overlap(self):
        rule = HERE.parents[2] / "setup" / "home" / "rules" / "dispatch.md"
        rows = [x for x in rule.read_text(encoding="utf-8").splitlines() if x.startswith("| ")]
        background = [x for x in rows if "背景 worker" in x]
        visible = [x for x in rows if "看得見的 worker" in x]
        self.assertEqual((len(background), len(visible)), (1, 1))
        self.assertIn("下一列都不符合", background[0])
        self.assertIn("無人值守派實作", visible[0])
        self.assertEqual(rows.index(visible[0]), rows.index(background[0]) + 1)


if __name__ == "__main__":
    unittest.main()
