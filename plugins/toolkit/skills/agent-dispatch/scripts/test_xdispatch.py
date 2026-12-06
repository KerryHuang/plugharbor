import io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import xdispatch as x  # noqa: E402

REPO = Path(__file__).resolve().parents[5]
# 安裝快取只有 plugin 目錄；在 repo 內缺檔仍要失敗
IN_REPO = (REPO / ".claude-plugin" / "marketplace.json").is_file()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(x.real(tmp.name))
        self.root = self.tmp / "projects"
        for n in ("alpha", "beta", "gamma"):
            (self.root / n).mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(self.root / n)], check=True)
        self.alpha, self.beta, self.gamma = (str(self.root / n) for n in ("alpha", "beta", "gamma"))
        (self.tmp / ".claude.json").write_text(json.dumps(
            {"projects": {str(self.root): {"hasTrustDialogAccepted": True}}}), encoding="utf-8")
        self.env = {"CLAUDE_CONFIG_DIR": str(self.tmp)}

    def registry(self, rows="", limit=2):
        return x.parse_registry(f"根目錄：{self.root.as_posix()}\n並行上限：{limit}\n"
                                f"| 專案 | 層級 | 可再派工 | 例外 |\n|---|---|---|---|\n{rows}")

    def row(self, name, level="完整", again="否"):
        return f"| {(self.root / name).as_posix()} | {level} | {again} | |\n"

    def decide(self, sessions=(), pane_rows=(), flights=(), registry=None, own=None, env=None, backend="hc",
               exclude=(), other=()):
        return x.decide(registry or self.registry(), own or self.alpha, self.beta, ["#12", "login"],
                        {**self.env, **(env or {})}, list(sessions),
                        (backend, list(pane_rows), list(other)), list(flights), exclude)

    def session(self, name, cwd=None, sid="s1"):
        return {"sessionId": sid, "name": name, "cwd": cwd or self.beta, "status": "busy"}

    def pane(self, ident, name, cwd=None, session=None):
        return {"id": ident, "name": name, "cwd": cwd or self.beta, "title": "", "status": "working",
                "session": session}


class RegistryTest(Base):
    def test_levels(self):
        r = self.registry(self.row("alpha") + self.row("beta", "唯讀"))
        self.assertEqual(x.authorization(r, self.alpha)["level"], "完整")
        self.assertEqual(x.authorization(r, self.beta)["level"], "唯讀")
        default = x.authorization(r, self.gamma)
        self.assertEqual((default["level"], default["listed"], default["redispatch"]), ("分支", False, False))

    def test_outside_root_has_no_authorization(self):
        with self.assertRaises(x.XError):
            x.authorization(self.registry(), str(self.tmp))

    def test_bad_registry_raises(self):
        for text in (self.row("beta", "全部"), self.row("beta") + self.row("beta", "唯讀")):
            with self.assertRaises(x.XError):
                self.registry(text)
        with self.assertRaises(x.XError):
            x.parse_registry("| 專案 |\n")
        with self.assertRaises(x.XError):
            x.load_registry(self.tmp / "none.md")

    @unittest.skipUnless(IN_REPO, "不在 plugharbor repo 內（安裝快取沒有 setup/）")
    def test_shipped_registry(self):
        r = x.load_registry(REPO.joinpath("setup", "home", "shared", "dispatch-registry.md"))
        full = {Path(k).name for k, v in r["projects"].items() if v["level"] == "完整"}
        self.assertEqual({n.lower() for n in full}, {"plugharbor", "formwright"})
        self.assertEqual(len(r["projects"]), 2)
        self.assertEqual(r["limit"], 2)

    def test_linked_worktree_belongs_to_main_project(self):
        git = ["git", "-C", self.beta, "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "i"], check=True)
        subprocess.run([*git, "worktree", "add", "-q", str(self.root / "beta-wt")], check=True)
        self.assertEqual(x.project_of(self.root / "beta-wt"), self.beta)


class IntakeTest(Base):
    def test_same_scope_session_merges(self):
        got = self.decide([self.session("beta-a1 #12 修正")])
        self.assertEqual(got["action"], "merge")
        self.assertEqual(got["matches"][0]["send_to"], "beta-a1 #12 修正")

    def test_pane_name_matches_and_joins_session(self):
        got = self.decide([self.session("beta-a1")], [self.pane("t1", "login-fix", session="s1")])
        self.assertEqual(len(got["matches"]), 1)
        self.assertEqual((got["matches"][0]["send_to"], got["matches"][0]["pane"]), ("beta-a1", "t1"))

    def test_flight_goal_matches(self):
        flight = {"id": "f1", "state": "flying", "goal": "修 Login 流程", "worktree": self.beta, "session": "s2"}
        got = self.decide([self.session("beta-a1"), self.session("beta-b2", sid="s2")], flights=[flight])
        self.assertEqual((got["action"], [c["send_to"] for c in got["matches"]]), ("merge", ["beta-b2"]))

    def test_flight_without_live_owner_is_not_a_merge_target(self):
        flight = {"id": "f1", "state": "flying", "goal": "login", "worktree": self.beta, "session": "gone"}
        got = self.decide([self.session("beta-a1")], flights=[flight])
        self.assertEqual((got["action"], got["flights"][0]["flight"]), ("occupied", "f1"))
        self.assertEqual([c["send_to"] for c in got["others"]], ["beta-a1"])

    def test_excluded_target_goes_through_guards_again(self):
        busy = [self.session("beta login")]
        got = self.decide(busy, exclude=["beta login"])
        self.assertEqual(got["action"], "spawn")
        two = [self.pane("t1", "x-a", cwd=self.gamma), self.pane("t2", "x-b", cwd=self.gamma)]
        self.assertEqual(self.decide(busy, pane_rows=two, exclude=["beta login"])["action"], "limit")

    def test_limit_counts_other_backend(self):
        one, other = [self.pane("t1", "x-a", cwd=self.gamma)], [self.pane("p1", "x-b", cwd=self.gamma)]
        self.assertEqual(self.decide(pane_rows=one, other=other)["action"], "limit")

    def test_no_session_spawns(self):
        got = self.decide([self.session("別的專案 login", cwd=self.gamma)])
        self.assertEqual((got["action"], got["level"], got["others"]), ("spawn", "分支", []))
        self.assertIn("--name x-beta-12 ", got["command"])
        self.assertIn("AGENT_DISPATCH_XDEPTH=1", got["command"])

    def test_different_scope_spawns_and_lists_others(self):
        got = self.decide([self.session("beta #123 報表")])
        self.assertEqual(got["action"], "spawn")
        self.assertEqual([c["send_to"] for c in got["others"]], ["beta #123 報表"])

    def test_self_is_excluded(self):
        got = self.decide([self.session("login")], env={"CLAUDE_CODE_SESSION_ID": "s1"})
        self.assertEqual((got["action"], got["others"]), ("spawn", []))

    def test_not_in_herdr(self):
        self.assertEqual(self.decide(backend="none")["action"], "inline")

    def test_untrusted(self):
        (self.tmp / ".claude.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.decide()["action"], "untrusted")


class GuardTest(Base):
    def test_parallel_limit(self):
        two = [self.pane("t1", "x-a", cwd=self.gamma), self.pane("t2", "x-b", cwd=self.gamma)]
        self.assertEqual(self.decide(pane_rows=two[:1])["action"], "spawn")
        self.assertEqual(self.decide(pane_rows=two)["action"], "limit")
        self.assertEqual(self.decide(pane_rows=two, registry=self.registry(limit=3))["action"], "spawn")

    def test_limit_does_not_block_merge(self):
        two = [self.pane("t1", "x-a", cwd=self.gamma), self.pane("t2", "x-b", cwd=self.gamma)]
        self.assertEqual(self.decide([self.session("login")], pane_rows=two)["action"], "merge")

    def test_depth(self):
        worker = {x.DEPTH_VAR: "1"}
        self.assertEqual(self.decide(env=worker)["action"], "depth")
        self.assertEqual(self.decide([self.session("login")], env=worker)["action"], "depth")
        allowed = self.registry(self.row("alpha", again="是"))
        got = self.decide(env=worker, registry=allowed)
        self.assertEqual(got["action"], "spawn")
        self.assertIn("AGENT_DISPATCH_XDEPTH=2", got["command"])
        self.assertEqual(self.decide(env={x.DEPTH_VAR: "2"}, registry=allowed)["action"], "depth")

    def test_exit_codes_and_query_failure(self):
        path = self.tmp / "reg.md"
        path.write_text(f"根目錄：{self.root.as_posix()}\n並行上限：2\n", encoding="utf-8")
        argv = ["check", "--target", self.beta, "--scope", "q", "--registry", str(path)]
        cwd = os.getcwd()
        os.chdir(self.alpha)
        self.addCleanup(os.chdir, cwd)
        for patch, code in (({"return_value": ("hc", [], [])}, 0), ({"side_effect": x.XError("hc ls 失敗")}, 1)):
            with mock.patch.object(x, "panes", **patch), redirect_stdout(io.StringIO()):
                self.assertEqual(x.main(argv, self.env), code)
        with mock.patch.object(x, "panes", return_value=("hc", [], [])), redirect_stdout(io.StringIO()):
            self.assertEqual(x.main(argv, {**self.env, x.DEPTH_VAR: "1"}), 10)


if __name__ == "__main__":
    unittest.main()
