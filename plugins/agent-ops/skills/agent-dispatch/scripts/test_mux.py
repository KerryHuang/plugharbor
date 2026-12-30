#!/usr/bin/env python3
"""mux.py 測試。後端一律用 PATH stub，PATH 只含 stub 目錄與 /usr/bin:/bin，絕不碰真的 hc／herdr。

用法：python3 test_mux.py
"""
import importlib.util, json, os, shutil, socket, subprocess, sys, tempfile, unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mux  # noqa: E402

MUX = HERE / "mux.py"

# 每次呼叫記錄：calls.log（一行）、argv.log（一個參數一行，看原字串）、env.log
# 回應：resp.<程式>.<$1>.<$2>，找不到退而求其次 resp.<程式>.<$1>；err.<程式>.<$1> 寫 stderr；rc.<程式>.<$1> 設 exit code
STUB = r"""#!/bin/sh
n=$(basename "$0")
echo "$n $*" >> "$STUB_DIR/calls.log"
{ echo "CALL $n"; for a in "$@"; do echo "ARG:$a"; done; } >> "$STUB_DIR/argv.log"
echo "$n HC_TERMINAL_ID=[${HC_TERMINAL_ID-}]" >> "$STUB_DIR/env.log"
r="$STUB_DIR/resp.$n.$1.$2"; [ -f "$r" ] || r="$STUB_DIR/resp.$n.$1"
[ -f "$r" ] && cat "$r"
e="$STUB_DIR/err.$n.$1"; [ -f "$e" ] && cat "$e" >&2
rc="$STUB_DIR/rc.$n.$1"; [ -f "$rc" ] && exit "$(cat "$rc")"
exit 0
"""

HC_ENV = {"HC_TERMINAL_ID": "t1", "MUX_BACKEND": "hc"}
HERDR_ENV = {"HERDR_ENV": "1", "HERDR_PANE_ID": "main1", "MUX_BACKEND": "herdr"}


@unittest.skipIf(sys.platform == "win32", "需要 AF_UNIX 與 shebang stub；Windows 路徑由 TestWindows 覆蓋")
class MuxCase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="mx"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for name in ("hc", "herdr", "herdr-app", "claude", "codex", "herdr_layout.py", "app_layout.py", "cygpath"):
            (self.dir / name).write_text(STUB, encoding="utf-8")
            (self.dir / name).chmod(0o755)
        self.sock = None

    # core 在跑：真的開一個 listening socket（connect 成功才算在跑）
    def start_core(self):
        path = str(self.dir / "s")
        if self.sock:
            return path
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(path)
        self.sock.listen(8)
        self.addCleanup(self.sock.close)
        return path

    def resp(self, prog, key, text, rc=None, err=None):
        (self.dir / f"resp.{prog}.{key}").write_text(text, encoding="utf-8")
        if rc is not None:
            (self.dir / f"rc.{prog}.{key.split('.')[0]}").write_text(str(rc), encoding="utf-8")
        if err is not None:
            (self.dir / f"err.{prog}.{key.split('.')[0]}").write_text(err, encoding="utf-8")

    def mux(self, args, env=None, core=True):
        e = {"PATH": f"{self.dir}:/usr/bin:/bin", "HOME": str(self.dir), "STUB_DIR": str(self.dir),
             "MUX_CORE_SOCKET": self.start_core() if core else str(self.dir / "nosock")}
        e.update(env or {})
        r = subprocess.run([sys.executable, str(MUX), *args], capture_output=True, text=True,
                           encoding="utf-8", env=e)
        return r.returncode, r.stdout, r.stderr

    def calls(self):
        f = self.dir / "calls.log"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    def hc_run(self):
        return next(c for c in self.calls() if c.startswith("hc run")).split()

    def argv_log(self):
        f = self.dir / "argv.log"
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def ok(self, args, env, **kw):
        code, out, err = self.mux(args, env, **kw)
        self.assertEqual(code, 0, f"stdout={out} stderr={err}")
        return json.loads(out)


class TestDetect(unittest.TestCase):
    def test_hc_only(self):
        self.assertEqual(mux.detect_backend({"HC_TERMINAL_ID": "t1"}), "hc")

    def test_herdr_only(self):
        self.assertEqual(mux.detect_backend({"HERDR_ENV": "1", "HERDR_PANE_ID": "w:p1"}), "herdr")

    def test_herdr_env_without_pane_id_is_none(self):
        self.assertEqual(mux.detect_backend({"HERDR_ENV": "1"}), "none")

    def test_nothing_is_none(self):
        self.assertEqual(mux.detect_backend({}), "none")

    def test_both_sets_prefers_nearest_ancestor(self):
        env = {"HC_TERMINAL_ID": "t1", "HERDR_ENV": "1", "HERDR_PANE_ID": "w:p1"}
        self.assertEqual(mux.detect_backend(env, [100, 200, 300], hc_pid=300, herdr_pid=200), "herdr")
        self.assertEqual(mux.detect_backend(env, [100, 200, 300], hc_pid=200, herdr_pid=300), "hc")

    def test_both_sets_unknown_ancestry_defaults_hc(self):
        env = {"HC_TERMINAL_ID": "t1", "HERDR_ENV": "1", "HERDR_PANE_ID": "w:p1"}
        self.assertEqual(mux.detect_backend(env, None, None, None), "hc")
        self.assertEqual(mux.detect_backend(env, [100, 200], None, None), "hc")

    def test_mux_backend_override(self):
        env = {"HC_TERMINAL_ID": "t1", "HERDR_ENV": "1", "HERDR_PANE_ID": "w:p1", "MUX_BACKEND": "none"}
        self.assertEqual(mux.detect_backend(env), "none")
        self.assertEqual(mux.detect_backend({"MUX_BACKEND": "herdr"}), "herdr")

    @mock.patch.object(mux.sys, "platform", "linux")
    def test_clean_env_prefix_posix_extra_unset(self):
        out = mux.clean_env_prefix({"A": "1"}, ("ANTHROPIC_API_KEY",))
        i = out.index("ANTHROPIC_API_KEY")
        self.assertEqual(out[i - 1], "-u")
        self.assertLess(i, out.index("A=1"))
        self.assertNotIn("ANTHROPIC_API_KEY", mux.clean_env_prefix({"A": "1"}))

    @mock.patch.object(mux.sys, "platform", "linux")
    def test_clean_env_prefix(self):
        want = ["env"] + [x for v in mux.POLLUTED_VARS for x in ("-u", v)] + ["A=1", "B=x y"]
        self.assertEqual(mux.clean_env_prefix({"A": "1", "B": "x y"}), want)
        for v in ("CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_ENTRYPOINT", "HERDR_ENV",
                  "HERDR_PANE_ID", "HERDR_SOCKET_PATH", "HERDR_TAB_ID", "HERDR_WORKSPACE_ID"):
            self.assertIn(v, mux.POLLUTED_VARS)
        self.assertFalse([v for v in mux.POLLUTED_VARS if v.startswith("HC_")])


class TestCore(MuxCase):
    def test_core_not_running_never_calls_hc(self):
        code, out, _ = self.mux(["send", "t1", "--text", "x"], HC_ENV, core=False)
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)["error"], "core_not_running")
        self.assertEqual(self.calls(), [])

    def test_stale_socket_is_not_running(self):
        path = str(self.dir / "stale")
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(path)
        s.close()  # 檔還在但沒人聽
        self.assertTrue(os.path.exists(path))
        code, out, _ = self.mux(["alive", "t1"], {**HC_ENV, "MUX_CORE_SOCKET": path}, core=False)
        self.assertEqual(code, 3)
        self.assertEqual(self.calls(), [])

    def test_core_running_function(self):
        os.environ["MUX_CORE_SOCKET"] = self.start_core()
        self.addCleanup(os.environ.pop, "MUX_CORE_SOCKET", None)
        self.assertTrue(mux.core_running())
        os.environ["MUX_CORE_SOCKET"] = str(self.dir / "nope")
        self.assertFalse(mux.core_running())


class TestEnv(MuxCase):
    def test_env_hc_with_window(self):
        r = self.ok(["env"], HC_ENV)
        self.assertEqual(r, {"backend": "hc", "self": "t1", "window": True})
        self.assertEqual(self.calls(), ["herdr-app status"])

    def test_env_hc_without_window(self):
        self.resp("herdr-app", "status", "", rc=2, err="no Herdr window")
        self.assertFalse(self.ok(["env"], HC_ENV)["window"])

    def test_env_window_error_does_not_fail_env(self):
        # 只有 exit 2 且訊息含 no Herdr window 才算沒開；其他失敗不當成沒開，但 env 本身不失敗（回 window_error 欄位）
        for rc, err in ((1, "boom"), (2, "path must be shorter than SUN_LEN"), (2, "")):
            with self.subTest(rc=rc):
                self.resp("herdr-app", "status", "", rc=rc, err=err)
                r = self.ok(["env"], HC_ENV)
                self.assertEqual((r["backend"], r["self"], r["window"]), ("hc", "t1", False))
                self.assertIn(f"exit {rc}", r["window_error"])

    def test_env_hc_core_down_no_hc_call(self):
        r = self.ok(["env"], HC_ENV, core=False)
        self.assertEqual(r, {"backend": "hc", "self": "t1", "window": False})
        self.assertEqual(self.calls(), [])

    def test_env_herdr(self):
        self.assertEqual(self.ok(["env"], HERDR_ENV), {"backend": "herdr", "self": "main1", "window": False})

    def test_env_none(self):
        self.assertEqual(self.ok(["env"], {"MUX_BACKEND": "none"}),
                         {"backend": "none", "self": None, "window": False})

    def test_none_backend_errors(self):
        for args in (["send", "x", "--text", "y"], ["wait", "x"], ["read", "x"], ["alive", "x"],
                     ["session", "x"], ["close", "x"], ["attach-hint", "x"],
                     ["spawn", "--name", "n", "--kind", "claude", "--cwd", "/tmp"]):
            with self.subTest(args=args):
                code, out, _ = self.mux(args, {"MUX_BACKEND": "none"})
                self.assertEqual(code, 4)
                self.assertEqual(json.loads(out)["error"], "no_backend")


class TestHc(MuxCase):
    LS = json.dumps({"spaces": [{"tabs": [{"tab": "tb1", "terminals": [
        {"terminal": "t1", "pane": "p1"}, {"terminal": "t5", "pane": "p5", "name": "w0"}]}]}]})

    def layout_env(self):
        return {**HC_ENV, "MUX_APP_LAYOUT_CMD": str(self.dir / "app_layout.py")}

    def spawn_args(self):
        return ["spawn", "--name", "w1", "--kind", "claude", "--cwd", "/tmp", "--", "--model", "m"]

    def test_spawn_with_window_places_next_to_main(self):
        self.resp("hc", "run", '{"address":"t7"}')
        self.resp("herdr-app", "ls", self.LS)
        self.resp("app_layout.py", "place", '{"pane":"p7","visible":true}')
        r = self.ok(self.spawn_args(), self.layout_env())
        self.assertEqual(r, {"id": "t7", "visible": True, "pane": "p7"})
        self.assertIn("app_layout.py place --main p1 --terminal t7", self.calls())
        calls = self.calls()
        self.assertLess(calls.index("herdr-app status"), [i for i, c in enumerate(calls) if c.startswith("hc run")][0])

    def test_spawn_without_window_stays_hidden(self):
        self.resp("herdr-app", "status", "", rc=2, err="herdr-app: no Herdr window at x/herdr-app.sock")
        self.resp("hc", "run", '{"address":"t7"}')
        r = self.ok(self.spawn_args(), self.layout_env())
        self.assertEqual(r, {"id": "t7", "visible": False})
        self.assertFalse([c for c in self.calls() if c.startswith("app_layout.py")])
        self.assertFalse([c for c in self.calls() if c.startswith("herdr-app ls")])

    def test_spawn_window_error_does_not_start_worker(self):
        self.resp("herdr-app", "status", "", rc=1, err="boom")
        code, out, _ = self.mux(self.spawn_args(), self.layout_env())
        self.assertEqual((code, json.loads(out)["error"]), (1, "window_error"))
        self.assertFalse([c for c in self.calls() if c.startswith("hc run")])

    def test_spawn_main_pane_not_in_window_stays_hidden(self):
        self.resp("hc", "run", '{"address":"t7"}')
        self.resp("herdr-app", "ls", '{"spaces":[]}')
        r = self.ok(self.spawn_args(), self.layout_env())
        self.assertEqual(r, {"id": "t7", "visible": False})
        self.assertFalse([c for c in self.calls() if c.startswith("app_layout.py")])

    def test_spawn_layout_failure_keeps_worker_hidden(self):
        self.resp("hc", "run", '{"address":"t7"}')
        self.resp("herdr-app", "ls", self.LS)
        self.resp("app_layout.py", "place", '{"error":"layout_failed","hint":"x"}', rc=1)
        code, out, err = self.mux(self.spawn_args(), self.layout_env())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"id": "t7", "visible": False})
        self.assertIn("版面", err)

    def test_spawn_relayouts_without_widen(self):
        self.resp("hc", "run", '{"address":"t7"}')
        self.resp("herdr-app", "ls", self.LS)
        self.resp("app_layout.py", "place", '{"pane":"p7","visible":true}')
        self.ok(self.spawn_args(), self.layout_env())
        self.assertIn("app_layout.py relayout --main p1 --no-widen", self.calls())

    def test_spawn_names_worker_pane_via_app_layout(self):
        self.resp("hc", "run", '{"address":"t7"}')
        self.resp("herdr-app", "ls", self.LS)
        self.resp("app_layout.py", "place", '{"pane":"p7","visible":true}')
        self.ok(self.spawn_args(), self.layout_env())
        self.assertIn("app_layout.py name --main p1 --pane p7 --label w1", self.calls())

    def test_close_relayouts_main_pane_and_waits_for_gone(self):
        self.resp("herdr-app", "ls", self.LS)
        self.assertEqual(self.ok(["close", "t5"], self.layout_env()), {"closed": True})
        calls = self.calls()
        self.assertEqual(calls[:2], ["hc kill t5", "hc rm t5"])
        self.assertIn("app_layout.py relayout --main p1 --gone t5", calls)

    def test_close_without_window_skips_relayout(self):
        self.resp("herdr-app", "status", "", rc=2, err="no Herdr window")
        self.ok(["close", "t5"], self.layout_env())
        self.assertFalse([c for c in self.calls() if c.startswith("app_layout.py")])

    def test_close_relayout_failure_still_closes(self):
        self.resp("herdr-app", "ls", self.LS)
        self.resp("app_layout.py", "relayout", "", rc=1, err="boom")
        code, out, err = self.mux(["close", "t5"], self.layout_env())
        self.assertEqual((code, json.loads(out)), (0, {"closed": True}))
        self.assertIn("版面重排失敗", err)

    REMOTE_LS = json.dumps({"spaces": [{"machine": "msi", "tabs": [{"terminals": [
        {"terminal": "msi/t1", "pane": "msi/p1"}]}]}]})

    def test_spawn_without_local_window_places_in_remote_window(self):
        # Mac 的 Herdr.app 遠端看這台 core：本機沒視窗，改經 hc exec --on 擺進遠端主 tab
        self.resp("herdr-app", "status", "", rc=2, err="no Herdr window")
        self.resp("hc", "machine.ls", '{"machines":[{"name":"mac","state":"connected"},{"name":"off","state":"offline"}]}')
        self.resp("hc", "exec.--on", self.REMOTE_LS)
        self.resp("hc", "run", '{"address":"t7"}')
        self.resp("app_layout.py", "place", '{"pane":"msi/p7","visible":true}')
        r = self.ok(self.spawn_args(), self.layout_env())
        self.assertEqual(r, {"id": "t7", "visible": True, "pane": "msi/p7"})
        self.assertIn("app_layout.py place --main msi/p1 --terminal msi/t7", self.calls())
        self.assertEqual([c for c in self.calls() if c.startswith("hc exec")], ["hc exec --on mac -- herdr-app ls"])

    def test_env_reports_remote_window(self):
        self.resp("herdr-app", "status", "", rc=2, err="no Herdr window")
        self.resp("hc", "machine.ls", '{"machines":[{"name":"mac","state":"connected"}]}')
        self.resp("hc", "exec.--on", self.REMOTE_LS)
        self.assertEqual(self.ok(["env"], HC_ENV), {"backend": "hc", "self": "t1", "window": True, "window_on": "mac"})

    def test_send_turn0_started_false_but_working_is_working(self):
        # pi：hc send 回 started:false，但隨後 status 轉 working（其實已送出），不能報 blocked
        self.resp("hc", "get", '{"address":"t1","state":"live","turn":0,"status":{"state":"working"}}')
        self.resp("hc", "send", '{"started":false,"status":"idle","turn":0}')
        self.assertEqual(self.ok(["send", "t1", "--text", "hi"], HC_ENV)["status"], "working")

    def test_send_restores_msys_converted_slash_command(self):
        # Git Bash 把 /clear 改寫成 <Git 根>/clear 才交給 python；mux 還原成 /clear
        self.resp("cygpath", "-m", "C:/Git/")
        self.resp("hc", "send", '{"started":true}')
        self.ok(["send", "t2", "--text", "C:/Git/clear"], {**HC_ENV, "MSYSTEM": "MINGW64"})
        self.assertIn("hc send --json -- t2 /clear", self.calls())

    def test_send_strips_hc_terminal_id(self):
        self.resp("hc", "send", '{"started":true}')
        self.ok(["send", "t2", "--text", "hi"], HC_ENV)
        self.assertIn("hc HC_TERMINAL_ID=[]", (self.dir / "env.log").read_text(encoding="utf-8"))

    def test_spawn_hc_unsets_polluted_env(self):
        self.resp("hc", "run", '{"address":"t7","name":"w1","state":"live"}')
        r = self.ok(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "/tmp", "--env", "A=1",
                     "--", "--model", "m"], HC_ENV)
        self.assertEqual(r, {"id": "t7", "visible": False})
        argv = self.hc_run()
        self.assertEqual(argv[:2], ["hc", "run"])
        for flag in ("--bg", "--no-notify"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("--name") + 1], "w1")
        self.assertFalse([a for a in argv if a.startswith("herdr.")])
        i = argv.index("env")
        j = argv.index("A=1")
        self.assertEqual(argv[i + 1:j], [x for v in mux.POLLUTED_VARS for x in ("-u", v)])
        for v in ("CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_ENTRYPOINT", "HERDR_ENV",
                  "HERDR_PANE_ID", "HERDR_SOCKET_PATH"):
            self.assertIn(v, argv[i:j])
        self.assertFalse([a for a in argv if a.startswith("HC_")])
        self.assertTrue(argv[j + 1].endswith("/claude"))
        self.assertEqual(argv[j + 2:], ["--model", "m"])

    def test_spawn_claude_api_is_claude_with_note_and_unsets_key(self):
        # 互動 pane 不吃 API 額度：claude-api 一律以 claude 開，並清掉繼承的 key（否則會按量計費）
        self.resp("hc", "run", '{"address":"t7","name":"w1","state":"live"}')
        r = self.ok(["spawn", "--name", "w1", "--kind", "claude-api", "--cwd", "/tmp"],
                    {**HC_ENV, "AGENT_DISPATCH_CLAUDE_API_KEY_CMD": "echo k"})
        self.assertEqual(r["note"], "pane 為互動模式，改用訂閱")
        argv = self.hc_run()
        self.assertTrue(argv[argv.index("env") + 1:][-1].endswith("/claude"))
        for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
            self.assertIn(v, argv)

    def test_spawn_claude_unsets_key_only_when_key_cmd_set(self):
        self.resp("hc", "run", '{"address":"t7","name":"w1","state":"live"}')
        self.ok(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "/tmp"],
                {**HC_ENV, "AGENT_DISPATCH_CLAUDE_API_KEY_CMD": " echo k "})
        self.assertIn("ANTHROPIC_API_KEY", self.hc_run())
        (self.dir / "calls.log").unlink()
        for val in (None, "  "):  # 沒設或只有空白＝沒設，行為與改動前相同
            env = dict(HC_ENV)
            if val is not None:
                env["AGENT_DISPATCH_CLAUDE_API_KEY_CMD"] = val
            r = self.ok(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "/tmp"], env)
            self.assertNotIn("note", r)
            argv = self.hc_run()
            self.assertNotIn("ANTHROPIC_API_KEY", argv)
            self.assertNotIn("ANTHROPIC_AUTH_TOKEN", argv)
            (self.dir / "calls.log").unlink()

    def test_spawn_codex_keeps_key_even_when_key_cmd_set(self):
        self.resp("hc", "run", '{"address":"t7","name":"w1","state":"live"}')
        self.ok(["spawn", "--name", "w1", "--kind", "codex", "--cwd", "/tmp"],
                {**HC_ENV, "AGENT_DISPATCH_CLAUDE_API_KEY_CMD": "echo k"})
        self.assertNotIn("ANTHROPIC_API_KEY", self.hc_run())

    def test_spawn_carries_mcp_json_vars(self):
        # hc run 用 core 的環境：.mcp.json 引用、只在呼叫者 shell 裡的變數要帶過去（2026-11-20 MCP ENOENT）
        cwd = self.dir / "proj"
        cwd.mkdir()
        (cwd / ".mcp.json").write_text(
            '{"mcpServers":{"s":{"command":"${TOOL_MCP}","args":["${EXPLICIT}","${MISSING:-x}"]}}}',
            encoding="utf-8")
        self.resp("hc", "run", '{"address":"t7"}')
        self.ok(["spawn", "--name", "w1", "--kind", "claude", "--cwd", str(cwd), "--env", "EXPLICIT=cli"],
                {**HC_ENV, "TOOL_MCP": "/opt/s", "EXPLICIT": "fromenv"})
        argv = self.hc_run()
        self.assertIn("TOOL_MCP=/opt/s", argv)
        self.assertIn("EXPLICIT=cli", argv)
        self.assertNotIn("EXPLICIT=fromenv", argv)
        self.assertFalse([a for a in argv if a.startswith("MISSING=")])

    def test_spawn_hc_resolves_absolute_cli(self):
        self.resp("hc", "run", '{"address":"t7"}')
        self.ok(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "/tmp", "--", "--model", "m"], HC_ENV)
        argv = self.hc_run()
        self.assertIn(str(self.dir / "claude"), argv)
        self.assertNotIn("claude", argv)  # 不能是裸名稱

    def test_spawn_hc_cli_not_found(self):
        (self.dir / "claude").unlink()
        code, out, _ = self.mux(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "/tmp"], HC_ENV)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["error"], "cli_not_found")
        self.assertEqual(self.calls(), [])

    def test_spawn_codex_adds_no_daemon(self):
        self.resp("hc", "run", '{"address":"t7"}')
        self.ok(["spawn", "--name", "w1", "--kind", "codex", "--cwd", "/tmp", "--", "-m", "x"], HC_ENV)
        argv = self.hc_run()
        i = argv.index(str(self.dir / "codex"))
        self.assertEqual(argv[i + 1:], ["--no-daemon", "-m", "x"])

    def test_send_wait_status_mapping(self):
        for raw, want in (("done", "done"), ("idle", "idle"), ("working", "working"),
                          ("blocked", "blocked"), ("error", "error"), ("weird", "error")):
            with self.subTest(raw=raw):
                body = {"started": True, "status": raw,
                        "wait": {"ended": True, "reason": "status", "status": raw, "terminal": "t1"}}
                self.resp("hc", "send", json.dumps(body))
                r = self.ok(["send", "t1", "--text", "x", "--wait", "--timeout", "540"], HC_ENV)
                self.assertEqual(r["status"], want)
                self.assertEqual(r["raw"], body)
        self.assertIn("hc send --json --wait --timeout 540 -- t1 x", self.calls())

    def test_wait_not_ended_is_timeout(self):
        self.resp("hc", "wait", '{"ended":false,"reason":"timeout","status":"working"}')
        self.assertEqual(self.ok(["wait", "t1", "--timeout", "5"], HC_ENV)["status"], "timeout")

    def test_send_turn0_adds_if_idle(self):
        self.resp("hc", "get", '{"address":"t1","state":"live","turn":0}')
        self.resp("hc", "send", '{"started":true}')
        self.ok(["send", "t1", "--text", "hi"], HC_ENV)
        self.assertIn("hc send --json --if idle -- t1 hi", self.calls())
        self.assertIn("hc get --json t1", self.calls())

    def test_send_wait_turn0_adds_if_idle(self):
        self.resp("hc", "get", '{"address":"t1","state":"live","turn":0}')
        self.resp("hc", "send", '{"started":true,"status":"done","wait":{"ended":true,"status":"done"}}')
        r = self.ok(["send", "t1", "--text", "hi", "--wait", "--timeout", "30"], HC_ENV)
        self.assertEqual(r["status"], "done")
        self.assertIn("hc send --json --if idle --wait --timeout 30 -- t1 hi", self.calls())

    def test_send_turn0_waits_for_idle_before_send(self):
        # spawn 剛回傳時 status 還是 null：先 hc wait（預設 60 秒），再 send --if idle
        self.resp("hc", "get", '{"address":"t1","state":"live","turn":0}')
        self.resp("hc", "wait", '{"ended":true,"reason":"status","status":"idle","turn":0}')
        self.resp("hc", "send", '{"started":true}')
        self.ok(["send", "t1", "--text", "hi"], HC_ENV)
        hc = [c for c in self.calls() if c.startswith("hc ")]
        self.assertEqual(hc, ["hc get --json t1", "hc wait --json --timeout 60 t1", "hc send --json --if idle -- t1 hi"])

    def test_send_turn0_wait_timeout_is_min_of_arg_and_60(self):
        self.resp("hc", "get", '{"address":"t1","state":"live","turn":0}')
        self.resp("hc", "send", '{"started":true,"status":"done","wait":{"ended":true,"status":"done"}}')
        for arg, want in (("30", "30"), ("540", "60")):
            with self.subTest(arg=arg):
                self.ok(["send", "t1", "--text", "hi", "--wait", "--timeout", arg], HC_ENV)
                self.assertIn(f"hc wait --json --timeout {want} t1", self.calls())

    def test_send_turn0_wait_timeout_then_mismatch_is_blocked(self):
        # 對話框情境：status 一直是 null，wait 逾時，send --if idle 仍被呼叫一次且 mismatch → blocked
        self.resp("hc", "get", '{"address":"t1","state":"live","turn":0}')
        self.resp("hc", "wait", '{"ended":false,"reason":"timeout","status":null}', rc=1)
        self.resp("hc", "send", "", rc=10, err="status_mismatch")
        r = self.ok(["send", "t1", "--text", "hi"], HC_ENV)
        self.assertEqual(r["status"], "blocked")
        calls = self.calls()
        self.assertEqual(len([c for c in calls if c.startswith("hc send")]), 1)
        self.assertLess(calls.index("hc wait --json --timeout 60 t1"),
                        [i for i, c in enumerate(calls) if c.startswith("hc send")][0])

    def test_send_turn_positive_has_no_if(self):
        self.resp("hc", "get", '{"address":"t1","state":"live","turn":2}')
        self.resp("hc", "send", '{"started":true}')
        self.ok(["send", "t1", "--text", "hi"], HC_ENV)
        self.assertIn("hc send --json -- t1 hi", self.calls())
        self.assertNotIn("--if", self.argv_log())
        self.assertFalse([c for c in self.calls() if c.startswith("hc wait")])

    def test_send_status_mismatch_is_blocked(self):
        # 啟動對話框期間 status 是 null：--if idle 不成立，hc 以 exit 10 拒絕；不重試、回 blocked 與處置提示
        self.resp("hc", "get", '{"address":"t1","state":"live","turn":0}')
        for wait in (False, True):
            with self.subTest(wait=wait):
                self.resp("hc", "send", "", rc=10, err="status_mismatch")
                n = len([c for c in self.calls() if c.startswith("hc send")])
                args = ["send", "t1", "--text", "hi"] + (["--wait"] if wait else [])
                r = self.ok(args, HC_ENV)
                self.assertEqual(r["status"], "blocked")
                self.assertIn("尚未就緒", r["hint"])
                self.assertEqual(len([c for c in self.calls() if c.startswith("hc send")]), n + 1)

    def test_send_agent_blocked_exit9_is_blocked(self):
        # 實機（agy）：status 為 blocked 時 hc send 以 exit 9 拒絕打字；應回 blocked 而不是 backend_error，任何 turn 皆然
        err = '{"error":{"hint":"typing would answer its dialog; read its screen","code":"blocked"}}'
        for turn in (0, 3):
            with self.subTest(turn=turn):
                self.resp("hc", "get", '{"address":"t1","state":"live","turn":%d}' % turn)
                self.resp("hc", "send", "", rc=9, err=err)
                r = self.ok(["send", "t1", "--text", "hi", "--wait"], HC_ENV)
                self.assertEqual(r["status"], "blocked")
                self.assertIn("read", r["hint"])

    def test_send_not_started_is_blocked(self):
        self.resp("hc", "get", '{"address":"t1","state":"live","turn":0}')
        self.resp("hc", "send", '{"started":false}')
        r = self.ok(["send", "t1", "--text", "hi"], HC_ENV)
        self.assertEqual(r["status"], "blocked")

    def test_wait_ended_without_status_is_gone(self):
        self.resp("hc", "wait", '{"ended":true,"reason":"killed","status":null}')
        self.assertEqual(self.ok(["wait", "t1"], HC_ENV)["status"], "gone")

    def test_wait_message_reason_is_timeout_with_reason(self):
        self.resp("hc", "wait", '{"ended":false,"reason":"message","status":"working"}')
        r = self.ok(["wait", "t1"], HC_ENV)
        self.assertEqual((r["status"], r["reason"]), ("timeout", "message"))

    def test_send_file_reads_content(self):
        text = "echo `date` $(whoami)\n\"quoted\" 第二行"
        f = self.dir / "prompt.txt"
        f.write_text(text, encoding="utf-8")
        self.resp("hc", "send", '{"started":true}')
        self.ok(["send", "t1", "--file", str(f)], HC_ENV)
        self.assertIn(f"ARG:{text}\n", self.argv_log())

    def test_actions(self):
        self.resp("hc", "wait", '{"ended":true,"status":"done"}')
        r = self.ok(["wait", "t1", "--timeout", "30"], HC_ENV)
        self.assertEqual(r["status"], "done")
        self.assertIn("hc wait --json --timeout 30 t1", self.calls())

        self.resp("hc", "read", "line1\nline2\n")
        code, out, _ = self.mux(["read", "t1", "--lines", "20"], HC_ENV)
        self.assertEqual((code, out), (0, "line1\nline2\n"))
        self.assertIn("hc read t1 --lines 20", self.calls())

        self.resp("hc", "get", '{"address":"t1","state":"live","status":"working"}')
        self.assertEqual(self.ok(["alive", "t1"], HC_ENV), {"alive": True})
        self.assertIn("hc get --json t1", self.calls())
        self.resp("hc", "get", '{"address":"t1","state":"finished"}')
        self.assertEqual(self.ok(["alive", "t1"], HC_ENV), {"alive": False})
        self.resp("hc", "get", "", rc=1, err="no such terminal")
        self.assertEqual(self.ok(["alive", "t1"], HC_ENV), {"alive": False})

        self.assertEqual(self.ok(["session", "t1"], HC_ENV)["session"], None)

        n = len(self.calls())
        self.assertEqual(self.ok(["close", "t1"], HC_ENV), {"closed": True})
        # kill 之後找主 pane 排版面：stub 的 ls 是空的，找不到主 pane 就不呼叫 app_layout.py
        self.assertEqual(self.calls()[n:], ["hc kill t1", "hc rm t1", "herdr-app status", "herdr-app ls"])

    def test_session_hc_reads_file(self):
        state = self.dir / "state"
        (state / "plugharbor" / "hc-sessions").mkdir(parents=True)
        (state / "plugharbor" / "hc-sessions" / "t7").write_text("sess-abc\n", encoding="utf-8")
        self.resp("hc", "get", '{"address":"t7","state":"live"}')
        r = self.ok(["session", "w1"], {**HC_ENV, "XDG_STATE_HOME": str(state)})
        self.assertEqual(r, {"session": "sess-abc"})  # 讀得到時不帶 hint
        self.assertIn("hc get --json w1", self.calls())

    def test_session_hc_missing_returns_null(self):
        self.resp("hc", "get", '{"address":"t7","state":"live"}')
        r = self.ok(["session", "w1"], {**HC_ENV, "XDG_STATE_HOME": str(self.dir / "state")})
        self.assertEqual(r, {"session": None, "hint": "hc 下需 agent-ops 的 SessionStart hook 記錄 session id"})

    def test_attach_hint(self):
        self.assertIn("hc attach t1", self.ok(["attach-hint", "t1"], HC_ENV)["hint"])


class TestHerdr(MuxCase):
    def setUp(self):
        super().setUp()
        self.layout = {"MUX_LAYOUT_CMD": str(self.dir / "herdr_layout.py")}

    @staticmethod
    def layout_json(n):
        panes = [{"pane_id": "main1"}] + [{"pane_id": f"w{i}"} for i in range(n)]
        return json.dumps({"result": {"layout": {"panes": panes}}})

    def test_spawn_herdr_sequence(self):
        self.resp("herdr", "pane.layout", self.layout_json(5))
        self.resp("herdr", "pane.split", '{"result":{"pane":{"pane_id":"p9"}}}')
        self.resp("herdr", "pane.get", '{"result":{"pane":{"label":"★ 主題"}}}')
        r = self.ok(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "/tmp", "--env", "A=1",
                     "--", "--model", "m"], {**HERDR_ENV, **self.layout})
        self.assertEqual(r, {"id": "p9", "visible": True})
        want = ["herdr pane layout --pane main1",
                "herdr pane split --current --direction right --cwd /tmp --no-focus --env A=1",
                "herdr_layout.py --main main1",
                "herdr agent start w1 --kind claude --pane p9 -- --model m",
                "herdr pane get main1",
                "herdr pane rename p9 ↳ 主題 › w1"]
        self.assertEqual(self.calls(), want)

    def test_spawn_herdr_unlabelled_main_keeps_plain_worker_name(self):
        self.resp("herdr", "pane.layout", self.layout_json(0))
        self.resp("herdr", "pane.split", '{"result":{"pane":{"pane_id":"p9"}}}')
        self.ok(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "/tmp"], {**HERDR_ENV, **self.layout})
        self.assertIn("herdr pane rename p9 w1", self.calls())

    def test_spawn_herdr_claude_api_starts_claude(self):
        self.resp("herdr", "pane.layout", self.layout_json(5))
        self.resp("herdr", "pane.split", '{"result":{"pane":{"pane_id":"p9"}}}')
        r = self.ok(["spawn", "--name", "w1", "--kind", "claude-api", "--cwd", "/tmp"],
                    {**HERDR_ENV, **self.layout})
        self.assertEqual(r["note"], "pane 為互動模式，改用訂閱")
        self.assertIn("herdr agent start w1 --kind claude --pane p9 --", self.calls())

    def test_spawn_herdr_seventh_worker_opens_new_tab(self):
        # 主 tab 已有 6 個 worker：開新 tab（不切 pane、不跑版面腳本），主 session 不被切小
        self.resp("herdr", "pane.layout", self.layout_json(6))
        self.resp("herdr", "tab.create", '{"result":{"tab":{"tab_id":"tb2"},"root_pane":{"pane_id":"p20"}}}')
        r = self.ok(["spawn", "--name", "w7", "--kind", "claude", "--cwd", "/tmp", "--env", "A=1",
                     "--", "--model", "m"], {**HERDR_ENV, **self.layout})
        self.assertEqual(r, {"id": "p20", "visible": True})
        calls = self.calls()
        self.assertIn("herdr tab create --cwd /tmp --label w7 --no-focus --env A=1", calls)
        self.assertIn("herdr agent start w7 --kind claude --pane p20 -- --model m", calls)
        self.assertFalse([c for c in calls if c.startswith("herdr pane split") or c.startswith("herdr_layout")])

    def test_spawn_herdr_sixth_worker_still_splits(self):
        self.resp("herdr", "pane.layout", self.layout_json(5))
        self.resp("herdr", "pane.split", '{"result":{"pane":{"pane_id":"p9"}}}')
        self.ok(["spawn", "--name", "w6", "--kind", "claude", "--cwd", "/tmp"], {**HERDR_ENV, **self.layout})
        self.assertFalse([c for c in self.calls() if c.startswith("herdr tab create")])

    def test_spawn_herdr_start_failure_cleans_up(self):
        self.resp("herdr", "pane.split", '{"result":{"pane":{"pane_id":"p9"}}}')
        self.resp("herdr", "agent.start", "", rc=1, err='{"error":{"code":"agent_not_ready"}}')
        self.resp("herdr", "pane.read", "trust this folder?")
        code, out, _ = self.mux(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "/tmp"],
                                {**HERDR_ENV, **self.layout})
        self.assertEqual(code, 1)
        e = json.loads(out)
        self.assertEqual(e["error"], "spawn_failed")
        self.assertIn("trust this folder", e["hint"])
        self.assertIn("herdr pane close p9", self.calls())

    def test_send_wait_status_mapping(self):
        for raw, want in (("done", "done"), ("idle", "idle"), ("working", "working"),
                          ("blocked", "blocked"), ("error", "error"), ("unknown", "error"), ("zzz", "error")):
            with self.subTest(raw=raw):
                body = {"id": "x", "result": {"agent_status": raw, "name": "w1"}}
                self.resp("herdr", "agent.prompt", json.dumps(body))
                r = self.ok(["send", "p1", "--text", "hi", "--wait", "--timeout", "540"], HERDR_ENV)
                self.assertEqual(r["status"], want)
                self.assertEqual(r["raw"], body)
        self.assertIn("herdr agent prompt p1 hi --wait --timeout 540000", self.calls())

    def test_send_wait_error_codes(self):
        for code_name, want in (("timeout", "timeout"), ("agent_not_found", "gone"), ("agent_blocked", "blocked"),
                                ("something_else", "error")):
            with self.subTest(code=code_name):
                self.resp("herdr", "agent.prompt", "", rc=1, err=json.dumps({"error": {"code": code_name}}))
                r = self.ok(["send", "p1", "--text", "hi", "--wait"], HERDR_ENV)
                self.assertEqual(r["status"], want)
                self.assertEqual(r["raw"], {"error": {"code": code_name}})

    def test_send_file_reads_content(self):
        text = "echo `date` $(whoami)\n\"quoted\" 第二行"
        f = self.dir / "prompt.txt"
        f.write_text(text, encoding="utf-8")
        self.resp("herdr", "agent.prompt", '{"result":{}}')
        self.ok(["send", "p1", "--file", str(f)], HERDR_ENV)
        self.assertIn(f"ARG:{text}\n", self.argv_log())

    def test_actions(self):
        self.resp("herdr", "agent.wait", '{"result":{"agent_status":"idle"}}')
        self.assertEqual(self.ok(["wait", "p1", "--timeout", "30"], HERDR_ENV)["status"], "idle")
        self.assertIn("herdr agent wait p1 --timeout 30000", self.calls())

        self.resp("herdr", "agent.read", "screen text\n")
        code, out, _ = self.mux(["read", "p1", "--lines", "20"], HERDR_ENV)
        self.assertEqual((code, out), (0, "screen text\n"))
        self.assertIn("herdr agent read p1 --lines 20", self.calls())

        self.resp("herdr", "agent.get", '{"result":{"pane":{"agent_session":{"value":"sess-1"}}}}')
        self.assertEqual(self.ok(["alive", "p1"], HERDR_ENV), {"alive": True})
        self.assertEqual(self.ok(["session", "p1"], HERDR_ENV), {"session": "sess-1"})
        self.resp("herdr", "agent.get", "", rc=1, err='{"error":{"code":"agent_not_found"}}')
        self.assertEqual(self.ok(["alive", "p1"], HERDR_ENV), {"alive": False})
        self.assertEqual(self.ok(["session", "p1"], HERDR_ENV), {"session": None})

        n = len(self.calls())
        self.assertEqual(self.ok(["close", "p1"], {**HERDR_ENV, "MUX_LAYOUT_CMD": str(self.dir / "herdr_layout.py")}),
                         {"closed": True})
        self.assertEqual(self.calls()[n:], ["herdr pane close p1", "herdr_layout.py --main main1"])

    def test_herdr_never_touches_hc(self):
        self.resp("herdr", "agent.wait", '{"result":{"agent_status":"idle"}}')
        self.ok(["wait", "p1"], {**HERDR_ENV, "HC_TERMINAL_ID": "t1"}, core=False)
        self.assertEqual([c.split()[0] for c in self.calls()], ["herdr"])

    def test_attach_hint(self):
        self.assertIn("herdr agent attach p1", self.ok(["attach-hint", "p1"], HERDR_ENV)["hint"])


# ---------- Windows（Python 沒有 AF_UNIX、PATH 沒有 env／ps）：同程序內以 sys.platform 與假 socket 模擬 ----------

class TestMainPane(unittest.TestCase):
    def test_codex_terminal_after_resume(self):
        panes = [{"terminal": t, "pane": "p" + t} for t in ("t1", "t2", "remote/t3")]
        for me, thread, expected in [
            ("old", "current", "pt2"), ("t1", "current", "pt1"),
            ("old", "", None), ("old", "unknown", None),
        ]:
            backend = mux.HcBackend({"HC_TERMINAL_ID": me, "CODEX_THREAD_ID": thread})
            with self.subTest(me=me, thread=thread), mock.patch.object(
                mux, "run", return_value=(0, json.dumps(panes), "")
            ), mock.patch.object(backend, "session", side_effect={"t1": "other", "t2": "current", "remote/t3": "current"}.get):
                self.assertEqual(backend._main_pane(), expected)

    def test_ambiguous_codex_session_stays_hidden(self):
        backend = mux.HcBackend({"HC_TERMINAL_ID": "old", "CODEX_THREAD_ID": "same"})
        panes = [{"terminal": "t1", "pane": "p1"}, {"terminal": "t2", "pane": "p2"}]
        with mock.patch.object(mux, "run", return_value=(0, json.dumps(panes), "")), \
                mock.patch.object(backend, "session", return_value="same"):
            self.assertIsNone(backend._main_pane())


class TestRemoteMain(unittest.TestCase):
    """遠端機器的 PATH 沒有 ~/.local/bin 時（Mac 的 core 實例），改用完整路徑；仍失敗要說出原因。"""
    LS = json.dumps({"spaces": [{"tabs": [{"terminals": [{"terminal": "msi/t1", "pane": "msi/p1"}]}]}]})
    NO_CLI = (1, "", '{"error":{"kind":"spawn_failed","message":"cannot start herdr-app: No such file or directory (os error 2)"}}')

    def remote(self, plain, fallback=None):
        calls = []

        def fake(argv, env=None, **kw):
            calls.append(argv)
            if argv[1:3] == ["machine", "ls"]:
                return 0, '{"machines":[{"name":"mac","state":"connected"}]}', ""
            return fallback if "sh" in argv else plain
        backend = mux.HcBackend({"HC_TERMINAL_ID": "t1"})
        with mock.patch.object(mux, "run", side_effect=fake):
            return backend, backend.remote_main(), calls

    def test_cli_not_on_remote_path_uses_home_local_bin(self):
        backend, hit, calls = self.remote(self.NO_CLI, (0, self.LS, ""))
        self.assertEqual(hit, ("mac", "msi/", "msi/p1"))
        self.assertIsNone(backend.remote_error)
        self.assertEqual(calls[-1][:5], ["hc", "exec", "--on", "mac", "--"])
        self.assertIn(".local/bin/herdr-app", calls[-1][7])
        self.assertEqual(calls[-1][-1], "ls")

    def test_failure_is_reported_with_machine_name(self):
        backend, hit, _ = self.remote(self.NO_CLI, (127, "", "not found"))
        self.assertIsNone(hit)
        self.assertIn("mac", backend.remote_error)
        self.assertIn("not found", backend.remote_error)

    def test_no_remote_window_is_not_an_error(self):
        backend, hit, calls = self.remote((2, "", "herdr-app: no Herdr window at x"))
        self.assertEqual((hit, backend.remote_error), (None, None))
        self.assertEqual(len(calls), 2)

    def test_spawn_and_env_report_the_error(self):
        backend = mux.HcBackend({"HC_TERMINAL_ID": "t1", "PATH": ""})

        def lost():
            backend.remote_error = "mac：找不到"
        with mock.patch.object(mux, "window_open", return_value=False), \
                mock.patch.object(mux.shutil, "which", return_value="claude"), \
                mock.patch.object(mux, "run", return_value=(0, '{"address":"t7"}', "")), \
                mock.patch.object(backend, "remote_main", side_effect=lost):
            self.assertEqual(backend.spawn("w", "claude", "/tmp", {}, []),
                             {"id": "t7", "visible": False, "hint": "mac：找不到"})
        with mock.patch.object(mux, "resolve_backend", return_value="hc"), \
                mock.patch.object(mux, "core_running", return_value=True), \
                mock.patch.object(mux, "window_open", return_value=False), \
                mock.patch.object(mux, "HcBackend", return_value=backend), \
                mock.patch.object(backend, "remote_main", side_effect=lost):
            r = mux.cmd_env({"HC_TERMINAL_ID": "t1"})
            self.assertEqual((r["window"], r["window_error"]), (False, "mac：找不到"))


class _NoUnixSocket:
    SOCK_STREAM = socket.SOCK_STREAM

    @staticmethod
    def socket(*a, **k):
        raise AssertionError("Windows 不得碰 AF_UNIX socket")


STATUS_JSON = '{"core":{"name":"msi"},"live":1,"pid":16416,"version":"0.1.20"}'


class TestWindows(unittest.TestCase):
    def setUp(self):
        self.calls, self.resp = [], {}
        for target, attr, value in ((sys, "platform", "win32"), (mux, "socket", _NoUnixSocket),
                                    (mux, "run", self.fake_run),
                                    (mux.shutil, "which", lambda n, path=None: f"C:\\bin\\{n}.EXE")):
            p = mock.patch.object(target, attr, value)
            p.start()
            self.addCleanup(p.stop)
        self.env = {"HC_TERMINAL_ID": "t1r", "PATH": "C:\\bin"}

    def fake_run(self, argv, env=None):
        self.calls.append(list(argv))
        r = self.resp.get(" ".join(argv[:3]), self.resp.get(" ".join(argv[:2]), (0, "", "")))
        if isinstance(r, Exception):
            raise r
        return r

    def test_core_running_uses_hc_server_status(self):
        self.resp["hc server status"] = (0, STATUS_JSON, "")
        self.assertTrue(mux.core_running(self.env))
        self.assertEqual(self.calls, [["hc", "server", "status", "--json"]])

    def test_core_down_or_hc_missing_is_not_running(self):
        for r in ((1, "", "core not running"), (0, "garbage", ""), mux.MuxError("command_not_found")):
            with self.subTest(r=r):
                self.resp["hc server status"] = r
                self.assertFalse(mux.core_running(self.env))

    def test_env_reports_hc_and_window(self):
        self.resp["hc server status"] = (0, STATUS_JSON, "")
        r = mux.dispatch(mux.parse_args(["env"]), self.env)
        self.assertEqual(r, {"backend": "hc", "self": "t1r", "window": True})
        self.assertIn(["herdr-app", "status"], self.calls)

    def test_core_not_running_hint_is_not_mac_dock(self):
        self.resp["hc server status"] = (1, "", "")
        with self.assertRaises(mux.MuxError) as cm:
            mux.get_backend(self.env)
        self.assertEqual(cm.exception.kind, "core_not_running")
        self.assertNotIn("Dock", cm.exception.hint)

    def spawn_from(self, env, ls='{"spaces":[]}'):
        self.resp["hc server status"] = (0, STATUS_JSON, "")
        self.resp["hc run"] = (0, '{"address":"t7"}', "")
        self.resp["herdr-app ls"] = (0, ls, "")
        self.resp[" ".join([sys.executable, str(MUX.with_name("app_layout.py")), "own-tab"])] = (
            0, '{"pane":"p9","visible":true,"tab":"tb9"}', "")
        args = mux.parse_args(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "D:\\x"])
        return mux.dispatch(args, env)

    def own_tab_calls(self):
        return [c[2:] for c in self.calls if "own-tab" in c]

    def test_spawn_from_outside_herdr_opens_own_tab(self):
        r = self.spawn_from({"MUX_BACKEND": "hc", "ORCA_TERMINAL_HANDLE": "term_x", "PATH": "C:\\bin"})
        self.assertEqual(r, {"id": "t7", "visible": True, "pane": "p9"})
        self.assertEqual(self.own_tab_calls(), [["own-tab", "--terminal", "t7", "--label", "w1"]])

    def test_spawn_inside_herdr_without_main_pane_stays_hidden(self):
        self.assertEqual(self.spawn_from(self.env), {"id": "t7", "visible": False})
        self.assertEqual(self.own_tab_calls(), [])

    def test_spawn_wraps_with_python_not_env(self):
        self.resp["hc server status"] = (0, STATUS_JSON, "")
        self.resp["hc run"] = (0, '{"address":"t7"}', "")
        args = mux.parse_args(["spawn", "--name", "w1", "--kind", "claude", "--cwd", "D:\\Repos\\x",
                               "--env", "A=1", "--", "--model", "m"])
        self.assertEqual(mux.dispatch(args, self.env)["id"], "t7")
        argv = next(c for c in self.calls if c[:2] == ["hc", "run"])
        self.assertNotIn("env", argv)
        i = argv.index(sys.executable)
        self.assertEqual(argv[i + 1], "-c")
        self.assertEqual(argv[i + 3:], ["C:\\bin\\claude.EXE", "--model", "m"])

    def test_spawn_claude_api_windows_unset_list_has_key(self):
        self.resp["hc server status"] = (0, STATUS_JSON, "")
        self.resp["hc run"] = (0, '{"address":"t7"}', "")
        env = {**self.env, "AGENT_DISPATCH_CLAUDE_API_KEY_CMD": "echo k"}
        args = mux.parse_args(["spawn", "--name", "w1", "--kind", "claude-api", "--cwd", "D:\\x"])
        self.assertEqual(mux.dispatch(args, env)["note"], "pane 為互動模式，改用訂閱")
        argv = next(c for c in self.calls if c[:2] == ["hc", "run"])
        code = argv[argv.index(sys.executable) + 2]
        self.assertIn("ANTHROPIC_API_KEY", code)
        self.assertIn("ANTHROPIC_AUTH_TOKEN", code)
        self.assertEqual(argv[-1], "C:\\bin\\claude.EXE")

    def test_clean_env_prefix_unset_param_both_paths(self):
        self.assertIn("ANTHROPIC_API_KEY", mux.clean_env_prefix({}, ("ANTHROPIC_API_KEY",))[2])
        self.assertNotIn("ANTHROPIC_API_KEY", mux.clean_env_prefix({})[2])

    def test_wrapper_unsets_polluted_sets_extra_and_keeps_exit_code(self):
        prefix = mux.clean_env_prefix({"A": "1", "B": "x y'\"\\中"})
        self.assertEqual(prefix[:2], [sys.executable, "-c"])
        child = ("import os,json,sys;print(json.dumps({k: os.environ.get(k) for k in "
                 "('A','B','CLAUDECODE','HERDR_PANE_ID','KEEP')}));sys.exit(7)")
        e = {**os.environ, "CLAUDECODE": "1", "HERDR_PANE_ID": "p", "KEEP": "k", "PYTHONUTF8": "1"}
        r = subprocess.run([*prefix, sys.executable, "-c", child], capture_output=True, text=True,
                           encoding="utf-8", env=e)
        self.assertEqual(r.returncode, 7, r.stderr)
        self.assertEqual(json.loads(r.stdout), {"A": "1", "B": "x y'\"\\中", "CLAUDECODE": None,
                                                "HERDR_PANE_ID": None, "KEEP": "k"})

    def test_process_ancestors_without_ps_is_unknown(self):
        with mock.patch.object(mux.subprocess, "run", side_effect=FileNotFoundError("ps")):
            self.assertEqual(mux.process_ancestors(), [])


class TestAppLayoutWindows(unittest.TestCase):
    def test_lock_uses_msvcrt_without_fcntl(self):
        locks = []
        fake = mock.Mock(LK_LOCK=1, LK_UNLCK=0)
        fake.locking.side_effect = lambda fd, mode, n: locks.append((mode, n))
        tmp = tempfile.mkdtemp(prefix="al")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with mock.patch.dict(sys.modules, {"fcntl": None, "msvcrt": fake}), \
                mock.patch.dict(os.environ, {"XDG_STATE_HOME": tmp}):
            spec = importlib.util.spec_from_file_location("app_layout_win", HERE / "app_layout.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            with mod.locked():
                self.assertEqual(locks, [(1, 1)])
        self.assertEqual(locks, [(1, 1), (0, 1)])


if __name__ == "__main__":
    unittest.main()
