import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOWER = Path(__file__).resolve().parent / "tower.py"
sys.path.insert(0, str(TOWER.parent))
import tower  # noqa: E402


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


PLANNING_CASES = [
    ("ticket:\n  tool: github\n  planning:\n    areas: [a]\n", True),
    ("ticket:\n  planning: {rank: {mode: native}}\n", True),
    ("ticket: {tool: github, planning: {areas: [a]}}\n", True),
    ("ticket:\n  tool: github\n  # planning:\n  #   areas: [a]\n", False),
    ("ticket:\n  tool: github\n  planning:\n", False),
    ("ticket:\n  tool: github\nother:\n  planning: {x: 1}\n", False),
    ("ticket:\n  project:\n    planning: x\n", False),
    # 空值：和 tickets 的 require() 同一套判定
    ('ticket:\n  planning: ""\n', False),
    ("ticket:\n  planning: ''\n", False),
    ("ticket:\n  planning: ~\n", False),
    ("ticket:\n  planning:\n    null\n", False),
    ("ticket:\n  planning:\n    ~\n", False),
    ('ticket:\n  planning:\n    ""\n', False),
    ('ticket: {planning: ""}\n', False),
    ("ticket: {planning: null}\n", False),
    ("ticket: {tool: github, planning: }\n", False),
    # {} tickets 讀得進去（全用預設值），算有設
    ("ticket:\n  planning: {}\n", True),
    ("ticket:\n  planning:\n    {}\n", True),
    ("ticket: {planning: {}}\n", True),
]


def write_config(root, text):
    d = Path(root) / ".plugharbor"
    d.mkdir(exist_ok=True)
    (d / "lifecycle.yml").write_text(text, encoding="utf-8")


class HasTicketPlanningTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_cases(self):
        for text, expected in PLANNING_CASES:
            with self.subTest(text=text):
                write_config(self.root, text)
                self.assertIs(tower.has_ticket_planning(self.root), expected)

    def test_no_config_file(self):
        self.assertIs(tower.has_ticket_planning(self.root), False)


PAUSE_AFTER = """
import sys
sys.path.insert(0, sys.argv[1])
import tower
name = sys.argv[2]
real = getattr(tower, name)
def paused(*args):
    out = real(*args)
    print("paused", flush=True)
    sys.stdin.readline()
    return out
setattr(tower, name, paused)
sys.exit(tower.main(sys.argv[3:]))
"""


class TowerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name).resolve()
        self.home = base / "home"
        self.home.mkdir()
        self.repo = base / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        (self.repo / "a.py").write_text("x\n")
        git(self.repo, "add", "a.py")
        git(self.repo, "commit", "-q", "-m", "init")
        self.tdir = self.repo / ".git" / "tower"

    def run_cli(self, cwd, *args, env_extra=None):
        env = dict(os.environ, HOME=str(self.home))
        for k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID", "AGENT_DISPATCH_UNATTENDED"):
            env.pop(k, None)  # 不繼承外層 session，否則撞檔測試在 Claude session 內會被判同主控
        env.update(env_extra or {})
        return subprocess.run(
            [sys.executable, str(TOWER), *args],
            cwd=cwd, env=env, capture_output=True, text=True,
        )

    def takeoff(self, cwd=None, goal="g", paths=("a.py",)):
        r = self.run_cli(cwd or self.repo, "takeoff", "--goal", goal, "--paths", *paths)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def flight(self, fid):
        return json.loads((self.tdir / "flights" / f"{fid}.json").read_text())

    def test_takeoff_creates_flight_in_git_common_dir(self):
        out = self.takeoff()
        f = self.flight(out["id"])
        self.assertEqual(f["state"], "flying")
        self.assertEqual(f["schema"], 1)
        self.assertEqual(len(f["host"]), 8)
        self.assertNotEqual(f["host"], socket.gethostname())
        self.assertEqual(out["overlaps"], [])

    def test_worktree_shares_board(self):
        out = self.takeoff()
        wt = self.repo.parent / "wt2"
        git(self.repo, "worktree", "add", "-q", "-b", "other", str(wt))
        r = self.run_cli(wt, "radar", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        ids = [f["id"] for f in json.loads(r.stdout)]
        self.assertIn(out["id"], ids)

    def test_second_takeoff_same_worktree_rejected(self):
        out = self.takeoff()
        r = self.run_cli(self.repo, "takeoff", "--goal", "g2", "--paths", "b.py")
        self.assertEqual(r.returncode, 2)
        self.assertIn(out["id"], r.stdout + r.stderr)
        self.assertNotIn("release", r.stderr)

    def test_takeoff_over_other_session_flight_hints_release(self):
        r = self.run_cli(self.repo, "takeoff", "--goal", "g", "--paths", "a.py",
                         env_extra={"CLAUDE_CODE_SESSION_ID": "dead"})
        fid = json.loads(r.stdout)["id"]
        r = self.run_cli(self.repo, "takeoff", "--goal", "g2", "--paths", "b.py",
                         env_extra={"CLAUDE_CODE_SESSION_ID": "new"})
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout.strip(), fid)
        self.assertIn(f"release --id {fid}", r.stderr)

    def test_beat_updates_time_and_touched(self):
        out = self.takeoff()
        before = self.flight(out["id"])["beat"]
        r = self.run_cli(self.repo, "beat", "--touched", "a.py", str(self.repo / "a.py"))
        self.assertEqual(r.returncode, 0, r.stderr)
        f = self.flight(out["id"])
        self.assertEqual(f["touched"], ["a.py"])
        self.assertGreaterEqual(f["beat"], before)

    def test_beat_in_subdir_records_repo_relative_path(self):
        out = self.takeoff()
        sub = self.repo / "hooks"
        sub.mkdir()
        r = self.run_cli(sub, "beat", "--touched", "x.py", "../a.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.flight(out["id"])["touched"], ["hooks/x.py", "a.py"])

    def test_beat_backslash_path_normalized(self):
        out = self.takeoff()
        r = self.run_cli(self.repo, "beat", "--touched", "sub\\x.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.flight(out["id"])["touched"], ["sub/x.py"])

    def test_incoming_changes_and_scope_filters(self):
        git(self.repo, "checkout", "-q", "-b", "side")
        (self.repo / "src").mkdir()
        (self.repo / "src" / "c.py").write_text("c\n")
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "feature.md").write_text("f\n")
        git(self.repo, "add", "src/c.py", "docs/feature.md")
        git(self.repo, "commit", "-q", "-m", "side")
        git(self.repo, "checkout", "-q", "main")
        inc = tower.incoming_changes(self.repo, ["side", "not-a-ref", "-m", "sync", "main"])
        self.assertEqual(inc, {"src/c.py", "docs/feature.md"})
        self.assertEqual(tower.incoming_changes(self.repo, ["not-a-ref"]), set())
        self.assertEqual(tower.incoming_changes(self.repo, []), set())
        # 共用跑道檔與 scope override 的略過由 hook 端的 add_incoming_scope 負責
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "tower_landing_hook", TOWER.parents[3] / "hooks" / "tower-landing.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        me = {"paths": ["docs/**"], "overrides": []}
        res = {"scope_extra": [], "code": 0}
        mod.add_incoming_scope(tower, me, str(self.repo), ["side"], res)
        self.assertEqual((res["scope_extra"], res["code"]), (["src/c.py"], 10))  # docs/feature.md 在範圍內
        res = {"scope_extra": [], "code": 0}
        mod.add_incoming_scope(tower, dict(me, paths=[]), str(self.repo), ["side"], res)
        self.assertEqual(res["scope_extra"], ["src/c.py"])  # docs/feature.md 是共用跑道
        res = {"scope_extra": [], "code": 0}
        mod.add_incoming_scope(tower, dict(me, overrides=[{"kind": "scope"}]), str(self.repo), ["side"], res)
        self.assertEqual((res["scope_extra"], res["code"]), ([], 0))

    def _race(self, args, mutate):
        """in-process 跑 CLI；_target 回傳後呼叫 mutate，模擬讀寫之間航班檔被改。"""
        from unittest import mock
        real = tower._target

        def racing(a, tdir, root):
            f = real(a, tdir, root)
            mutate(f)
            return f

        old = os.getcwd()
        os.chdir(self.repo)
        try:
            with mock.patch.object(tower, "_target", racing):
                return tower.main(args)
        finally:
            os.chdir(old)

    def test_cli_writes_skip_released_or_landed_flight(self):
        out = self.takeoff()
        path = self.tdir / "flights" / f"{out['id']}.json"
        for args in (["beat"], ["amend", "--goal", "z"], ["override", "--kind", "scope", "--reason", "r"]):
            self.assertEqual(self._race(args, lambda f: path.unlink()), 1, args)
            self.assertFalse(path.exists(), args)
            out = self.takeoff()
            path = self.tdir / "flights" / f"{out['id']}.json"
            code = self._race(args, lambda f: self.set_state(f["id"], "landed"))
            self.assertEqual(code, 1, args)
            self.assertEqual(self.flight(out["id"])["state"], "landed", args)
            path.unlink()
            out = self.takeoff()
            path = self.tdir / "flights" / f"{out['id']}.json"

    def set_state(self, fid, state):
        p = self.tdir / "flights" / f"{fid}.json"
        d = json.loads(p.read_text())
        d["state"] = state
        p.write_text(json.dumps(d))

    def test_paths_backslash_normalized(self):
        out = self.takeoff(paths=("docs\\sub\\**",))
        self.assertEqual(self.flight(out["id"])["paths"], ["docs/sub/**"])
        r = self.run_cli(self.repo, "amend", "--paths", "src\\a.py", "b.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.flight(out["id"])["paths"], ["src/a.py", "b.py"])

    def test_release_deletes_file_and_logs(self):
        out = self.takeoff()
        r = self.run_cli(self.repo, "release")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.tdir / "flights" / f"{out['id']}.json").exists())
        last = (self.tdir / "log.jsonl").read_text().strip().splitlines()[-1]
        self.assertEqual(json.loads(last)["kind"], "release")

    def test_corrupt_flight_skipped(self):
        self.takeoff()
        (self.tdir / "flights" / "bad.json").write_text("{")
        r = self.run_cli(self.repo, "radar")
        self.assertEqual(r.returncode, 0)
        self.assertIn("bad.json", r.stderr)

    def test_amend_override_landed(self):
        out = self.takeoff()
        r = self.run_cli(self.repo, "amend", "--goal", "new", "--paths", "x/**")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_cli(self.repo, "override", "--kind", "scope", "--reason", "why")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_cli(self.repo, "landed")
        self.assertEqual(r.returncode, 0, r.stderr)
        f = self.flight(out["id"])
        self.assertEqual(f["goal"], "new")
        self.assertEqual(f["paths"], ["x/**"])
        self.assertEqual(f["overrides"][0]["reason"], "why")
        self.assertEqual(f["state"], "landed")

    # ---- landed_at／release-lost ----

    def lost_flight(self):
        old = (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat(timespec="seconds")
        self.fake(self.B, beat=old)
        return self.B

    def release_lost(self, fid, repo=None):
        return self.run_cli(self.repo, "release-lost", "--repo", str(repo or self.repo), "--id", fid)

    def events(self, kind):
        p = self.tdir / "log.jsonl"
        if not p.exists():
            return []
        recs = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        return [r for r in recs if r["kind"] == kind]

    def test_landed_records_time(self):
        out = self.takeoff()
        r = self.run_cli(self.repo, "landed")
        self.assertEqual(r.returncode, 0, r.stderr)
        landed_at = self.flight(out["id"])["landed_at"]
        self.assertIsNotNone(datetime.fromisoformat(landed_at).tzinfo)

    def test_release_lost_removes_lost_flight(self):
        fid = self.lost_flight()
        r = self.release_lost(fid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), {"released": fid})
        self.assertFalse((self.tdir / "flights" / f"{fid}.json").exists())
        self.assertEqual(len(self.events("release")), 1)

    def test_release_lost_refuses_live_flight(self):
        self.fake(self.B)
        r = self.release_lost(self.B)
        self.assertEqual(r.returncode, 3)
        self.assertTrue((self.tdir / "flights" / f"{self.B}.json").exists())

    def test_release_lost_refuses_landed(self):
        self.fake(self.B, state="landed")
        r = self.release_lost(self.B)
        self.assertEqual(r.returncode, 3)
        self.assertTrue((self.tdir / "flights" / f"{self.B}.json").exists())

    def test_release_lost_twice(self):
        fid = self.lost_flight()
        self.assertEqual(self.release_lost(fid).returncode, 0)
        self.assertEqual(self.release_lost(fid).returncode, 1)
        self.assertEqual(len(self.events("release")), 1)

    def flight_files(self):
        return sorted(p.name for p in (self.tdir / "flights").iterdir() if p.name != ".lock")

    def test_release_lost_strict_refusals(self):
        fid = self.lost_flight()
        path = self.tdir / "flights" / f"{fid}.json"
        good = json.loads(path.read_text(encoding="utf-8"))
        cases = [("id", {k: v for k, v in good.items() if k != "id"}),
                 ("id", {**good, "id": self.B + "x"}),
                 ("beat", {k: v for k, v in good.items() if k != "beat"}),
                 ("beat", {**good, "beat": "昨天"}),
                 ("beat", {**good, "beat": 1}),
                 ("state", {**good, "state": 1}),
                 ("state", {k: v for k, v in good.items() if k != "state"}),
                 ("worktree", {k: v for k, v in good.items() if k != "worktree"}),
                 ("worktree", {**good, "worktree": 0}),
                 ("branch", {k: v for k, v in good.items() if k != "branch"}),
                 ("branch", {**good, "branch": 1}),
                 ("branch", {**good, "branch": None})]
        for field, data in cases:
            with self.subTest(field=field, data=data):
                text = json.dumps(data)
                path.write_text(text, encoding="utf-8")
                r = self.release_lost(fid)
                self.assertEqual(r.returncode, 3, r.stderr)
                self.assertIn(field, r.stderr)
                self.assertEqual(path.read_text(encoding="utf-8"), text)
                self.assertEqual(self.flight_files(), [f"{fid}.json"])
        self.assertEqual(self.events("release"), [])

    def test_release_lost_damaged_file_is_kept(self):
        fid = self.lost_flight()
        path = self.tdir / "flights" / f"{fid}.json"
        path.write_text("{", encoding="utf-8")
        self.assertEqual(self.release_lost(fid).returncode, 1)
        self.assertEqual(path.read_text(encoding="utf-8"), "{")
        self.assertEqual(self.flight_files(), [f"{fid}.json"])

    def test_release_lost_deeply_nested_file_is_kept(self):
        fid = self.lost_flight()
        path = self.tdir / "flights" / f"{fid}.json"
        text = "[" * 200000
        path.write_text(text, encoding="utf-8")
        r = self.release_lost(fid)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(path.read_text(encoding="utf-8"), text)
        self.assertEqual(self.flight_files(), [f"{fid}.json"])

    # ---- 跨程序鎖 ----

    def spawn(self, argv):
        env = dict(os.environ, HOME=str(self.home))
        for k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID"):
            env.pop(k, None)
        proc = subprocess.Popen([sys.executable, *argv], cwd=self.repo, env=env, text=True,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        def cleanup():
            if proc.poll() is None:
                proc.kill()
            proc.communicate()
        self.addCleanup(cleanup)
        return proc

    def spawn_cli(self, *args):
        return self.spawn([str(TOWER), *args])

    def spawn_paused(self, fn, *args):
        """另一個程序跑 CLI，在 tower.<fn> 回傳後停住（此時應持鎖），收到一行 stdin 才繼續。"""
        proc = self.spawn(["-c", PAUSE_AFTER, str(TOWER.parent), fn, *args])
        self.assertEqual(proc.stdout.readline(), "paused\n")
        return proc

    def resume(self, proc):
        out, err = proc.communicate("\n", timeout=30)
        return proc.returncode, out, err

    def assert_blocked(self, proc):
        with self.assertRaises(subprocess.TimeoutExpired, msg="沒有等鎖就做完了"):
            proc.wait(timeout=1.5)

    def test_every_writer_waits_for_the_lock(self):
        cases = [("beat",), ("amend", "--goal", "z"), ("override", "--kind", "scope", "--reason", "r"),
                 ("landed",), ("release",), ("takeoff", "--goal", "g2", "--paths", "b.py"),
                 ("release-lost", "--repo", str(self.repo), "--id", self.B)]
        for args in cases:
            with self.subTest(cmd=args[0]):
                flights = self.tdir / "flights"
                for old in flights.glob("*.json"):
                    old.unlink()
                if args[0] == "release-lost":
                    self.lost_flight()
                elif args[0] != "takeoff":
                    self.takeoff()
                before = {p.name: p.read_text(encoding="utf-8") for p in flights.glob("*.json")}
                with tower._flights_lock(self.tdir):
                    proc = self.spawn_cli(*args)
                    self.assert_blocked(proc)
                    self.assertEqual({p.name: p.read_text(encoding="utf-8") for p in flights.glob("*.json")},
                                     before)
                _, err = proc.communicate(timeout=30)
                self.assertEqual(proc.returncode, 0, err)

    def test_takeoff_waiting_for_lock_stamps_time_after_acquiring(self):
        # 等鎖期間（例如持鎖者遇到休眠）不能沿用等鎖前的時間，否則一建立就被判失聯
        from datetime import datetime, timezone
        with tower._flights_lock(self.tdir):
            proc = self.spawn_cli("takeoff", "--goal", "g", "--paths", "a.py")
            self.assert_blocked(proc)
            time.sleep(2)
            released = datetime.now(timezone.utc).replace(microsecond=0)
        out, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, err)
        f = json.loads((self.tdir / "flights" / f"{json.loads(out)['id']}.json").read_text(encoding="utf-8"))
        for key in ("started", "beat"):
            self.assertGreaterEqual(datetime.fromisoformat(f[key]), released, key)

    def test_release_lost_beat_cannot_slip_between_check_and_delete(self):
        fid = self.lost_flight()
        remover = self.spawn_paused("_release_refusal", "release-lost", "--repo", str(self.repo), "--id", fid)
        beat = self.spawn_cli("beat", "--id", fid)
        self.assert_blocked(beat)
        code, out, err = self.resume(remover)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), {"released": fid})
        _, err = beat.communicate(timeout=30)
        self.assertEqual(beat.returncode, 1, err)  # 航班已收掉，心跳不得讓它復活
        self.assertEqual(self.flight_files(), [])

    def test_release_lost_never_hides_flight_from_concurrent_takeoff(self):
        fid = self.takeoff()["id"]  # 同 worktree、心跳正常
        remover = self.spawn_paused("_release_refusal", "release-lost", "--repo", str(self.repo), "--id", fid)
        self.assertEqual([f["id"] for f in tower.load_flights(self.tdir)], [fid])  # 判定中仍看得到
        second = self.spawn_cli("takeoff", "--goal", "g2", "--paths", "b.py")
        self.assert_blocked(second)
        self.assertEqual(self.resume(remover)[0], 3)
        out, _ = second.communicate(timeout=30)
        self.assertEqual((second.returncode, out.strip()), (2, fid))
        self.assertEqual(self.flight_files(), [f"{fid}.json"])

    def test_concurrent_takeoff_creates_one_flight(self):
        first = self.spawn_paused("find_flight", "takeoff", "--goal", "g1", "--paths", "a.py")
        second = self.spawn_cli("takeoff", "--goal", "g2", "--paths", "b.py")
        self.assert_blocked(second)
        code, _, err = self.resume(first)
        self.assertEqual(code, 0, err)
        second.communicate(timeout=30)
        self.assertEqual(second.returncode, 2)
        self.assertEqual(len(self.flight_files()), 1)

    def test_track_hook_waits_for_the_lock(self):
        fid = self.takeoff()["id"]
        path = self.tdir / "flights" / f"{fid}.json"
        before = path.read_text(encoding="utf-8")
        payload = json.dumps({"cwd": str(self.repo), "hook_event_name": "PostToolUse",
                              "tool_input": {"file_path": "a.py"}})
        with tower._flights_lock(self.tdir):
            proc = self.spawn([str(TOWER.parents[3] / "hooks" / "tower-track.py")])
            proc.stdin.write(payload)
            proc.stdin.close()
            proc.stdin = None
            self.assert_blocked(proc)
            self.assertEqual(path.read_text(encoding="utf-8"), before)
        proc.communicate(timeout=30)
        self.assertEqual(self.flight(fid)["touched"], ["a.py"])

    def test_windows_lock_keeps_retrying_until_acquired(self):
        import errno
        from unittest import mock
        calls = []

        class FakeMsvcrt:
            LK_LOCK, LK_UNLCK = 1, 0

            def locking(self, fd, mode, size):
                calls.append(mode)
                if mode == 1 and len(calls) < 3:
                    raise OSError(errno.EACCES, "locked")

        with mock.patch.object(tower, "fcntl", None), \
                mock.patch.object(tower, "msvcrt", FakeMsvcrt(), create=True):
            with tower._flights_lock(self.tdir):
                self.assertEqual(calls, [1, 1, 1])
        self.assertEqual(calls, [1, 1, 1, 0])

    def test_release_lost_bad_repo(self):
        r = self.release_lost(self.B, repo=self.repo.parent / "nope")
        self.assertEqual(r.returncode, 1)
        self.assertIn("repo", r.stderr)

    def test_release_lost_bad_id(self):
        r = self.release_lost("../x")
        self.assertEqual(r.returncode, 2)

    # ---- Task 2 ----

    def fake(self, fid, **kw):
        wt = self.repo.parent / f"wt-{fid}"
        wt.mkdir(exist_ok=True)
        f = {"id": fid, "schema": 1, "goal": f"goal-{fid}",
             "work": {"segment": None, "feature": None, "ticket": None},
             "paths": [], "touched": [], "branch": "b", "worktree": str(wt),
             "session": "", "cli": "claude", "host": "00000000", "mode": "",
             "started": "2026-01-01T00:00:00+00:00",
             "beat": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "overrides": [], "state": "flying"}
        work = kw.pop("work", {})
        f["work"].update(work)
        f.update(kw)
        d = self.tdir / "flights"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{fid}.json").write_text(json.dumps(f))
        return f

    def take(self, *extra, paths=("a.py",)):
        r = self.run_cli(self.repo, "takeoff", "--goal", "me", "--paths", *paths, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    B = "20260101-0000-aaaa"

    def test_same_segment_is_work_overlap(self):
        self.fake(self.B, work={"segment": "a7"})
        out = self.take("--segment", "a7")
        self.assertEqual(out["overlaps"][0]["kind"], "work")
        self.assertEqual(out["overlaps"][0]["flight"], self.B)

    def test_same_feature_or_ticket_is_work_overlap(self):
        self.fake(self.B, work={"feature": "login", "ticket": "T-1"})
        out = self.take("--feature", "login")
        self.assertEqual([o["kind"] for o in out["overlaps"]], ["work"])
        self.run_cli(self.repo, "release")
        out = self.take("--ticket", "T-1")
        self.assertEqual([o["kind"] for o in out["overlaps"]], ["work"])

    def test_path_overlap_glob(self):
        self.fake(self.B, touched=["plugins/agent-ops/hooks/x.py"])
        out = self.take(paths=("plugins/agent-ops/**",))
        self.assertEqual(out["overlaps"][0]["kind"], "path")
        self.assertIn("plugins/agent-ops/hooks/x.py", out["overlaps"][0]["detail"])

    def test_shared_runway_excluded(self):
        self.fake(self.B, touched=["docs/feature.md", "plugins/a/CHANGELOG.md"])
        out = self.take(paths=("docs/feature.md", "plugins/a/CHANGELOG.md"))
        self.assertEqual(out["overlaps"], [])

    def test_project_shared_config(self):
        self.fake(self.B, touched=["README.md"])
        self.assertEqual(len(self.take(paths=("README.md",))["overlaps"]), 1)
        self.run_cli(self.repo, "release")
        (self.repo / ".plugharbor").mkdir()
        (self.repo / ".plugharbor" / "tower.yml").write_text("shared:\n  - README.md\n")
        self.assertEqual(self.take(paths=("README.md",))["overlaps"], [])

    def test_lost_flight_not_overlap(self):
        old = (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat(timespec="seconds")
        self.fake(self.B, work={"segment": "a7"}, beat=old)
        self.assertEqual(self.take("--segment", "a7")["overlaps"], [])
        r = self.run_cli(self.repo, "radar", "--json")
        states = {f["id"]: f["state"] for f in json.loads(r.stdout)}
        self.assertEqual(states[self.B], "lost")

    def test_proxy_flight_not_lost_by_stale_beat(self):
        # 起因：主控替 subagent 代管航班，subagent 不送心跳，30 分鐘後被判 lost
        old = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(timespec="seconds")
        r = self.run_cli(self.repo, "takeoff", "--goal", "g", "--paths", "a.py", "--proxy")
        self.assertEqual(r.returncode, 0, r.stderr)
        fid = json.loads(r.stdout)["id"]
        f = self.flight(fid)
        self.assertTrue(f["proxy"])
        f["beat"] = old
        self.assertFalse(tower.is_lost(f, datetime.now(timezone.utc)))
        f["proxy"] = False
        self.assertTrue(tower.is_lost(f, datetime.now(timezone.utc)))
        self.assertIn(fid + "  flying*", self.run_cli(self.repo, "radar").stdout)

    def test_missing_worktree_is_lost(self):
        f = self.fake(self.B)
        f["worktree"] = str(self.repo.parent / "gone")
        self.assertTrue(tower.is_lost(f, datetime.now(timezone.utc)))
        f["worktree"] = str(self.repo)
        self.assertFalse(tower.is_lost(f, datetime.now(timezone.utc)))

    def test_beat_outputs_overlaps(self):
        self.take("--segment", "a7")
        self.fake(self.B, work={"segment": "a7"})
        r = self.run_cli(self.repo, "beat")
        self.assertEqual(json.loads(r.stdout)["overlaps"][0]["kind"], "work")

    def test_match_glob(self):
        self.assertTrue(tower.match("a/b/CHANGELOG.md", "**/CHANGELOG.md"))
        self.assertTrue(tower.match("CHANGELOG.md", "**/CHANGELOG.md"))
        self.assertTrue(tower.match("a/b/c.py", "a/**"))
        self.assertFalse(tower.match("a/b/c.py", "a/*"))
        self.assertTrue(tower.match("a/c.py", "a/*.py"))

    def test_match_dir_prefix(self):
        self.assertTrue(tower.match("backend/tests/a.py", "backend/tests"))
        self.assertTrue(tower.match("backend/tests/a.py", "backend/tests/"))
        self.assertTrue(tower.match("backend/tests", "backend/tests/"))
        self.assertFalse(tower.match("backend/tests2/a.py", "backend/tests"))
        self.assertTrue(tower._in_scope("backend/src/x/y.py", ["backend/src"]))
        self.assertTrue(tower._path_hits("backend/src", "backend/src/x.py"))
        self.assertTrue(tower._path_hits("backend/src/x.py", "backend/src"))

    def test_dir_vs_file_overlap(self):
        self.fake(self.B, touched=["backend/src/x.py"])
        out = self.take(paths=("backend/src",))
        self.assertEqual(out["overlaps"][0]["kind"], "path")

    def test_repeated_paths_flag_accumulates(self):
        r = self.run_cli(self.repo, "takeoff", "--goal", "g", "--paths", "backend/src",
                         "--paths", "backend/tests")
        self.assertEqual(r.returncode, 0, r.stderr)
        fid = json.loads(r.stdout)["id"]
        self.assertEqual(self.flight(fid)["paths"], ["backend/src", "backend/tests"])
        r = self.run_cli(self.repo, "amend", "--paths", "a.py", "--paths", "b.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.flight(fid)["paths"], ["a.py", "b.py"])

    def test_warns_stale_in_progress_feature(self):
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "feature.md").write_text(
            "- [ ] 🚧 登入流程\n- [x] 其他\n")
        out = self.take("--feature", "登入流程")
        self.assertEqual(len(out["warnings"]), 1)
        self.assertIn("登入流程", out["warnings"][0])
        self.run_cli(self.repo, "release")
        self.fake(self.B, work={"feature": "登入流程"})
        self.assertEqual(self.take("--feature", "登入流程")["warnings"], [])

    def test_ticket_planning_silences_stale_feature_warning(self):
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "feature.md").write_text("- [ ] 🚧 登入流程\n")
        write_config(self.repo, PLANNING_CASES[0][0])
        self.assertEqual(self.take("--feature", "登入流程")["warnings"], [])

    def test_non_dict_flight_json_skipped(self):
        self.takeoff()
        (self.tdir / "flights" / "arr.json").write_text("[1]")
        r = self.run_cli(self.repo, "radar")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("arr.json", r.stderr)

    def test_bad_id_rejected(self):
        self.takeoff()
        r = self.run_cli(self.repo, "release", "--id", "../../x")
        self.assertEqual(r.returncode, 2)

    # ---- land-check ----

    def mkwt(self, name, paths=("a.py",), feature=None, session=None):
        wt = self.repo.parent / name
        git(self.repo, "worktree", "add", "-q", "-b", name, str(wt))
        args = ["takeoff", "--goal", name, "--paths", *paths]
        if feature:
            args += ["--feature", feature]
        r = self.run_cli(wt, *args, env_extra={"CLAUDE_CODE_SESSION_ID": session} if session else None)
        self.assertEqual(r.returncode, 0, r.stderr)
        return wt, json.loads(r.stdout)["id"]

    def land(self, wt):
        r = self.run_cli(wt, "land-check")
        return r.returncode, json.loads(r.stdout)

    def test_clean_land_returns_0(self):
        wt, _ = self.mkwt("fa")
        (wt / "a.py").write_text("y\n")
        code, out = self.land(wt)
        self.assertEqual(code, 0, out)
        self.assertEqual(out["code"], 0)

    def test_scope_extra_returns_10(self):
        wt, _ = self.mkwt("fa")
        (wt / "x.txt").write_text("y\n")
        code, out = self.land(wt)
        self.assertEqual(code, 10)
        self.assertEqual(out["scope_extra"], ["x.txt"])

    def test_override_clears_10(self):
        wt, _ = self.mkwt("fa")
        (wt / "x.txt").write_text("y\n")
        r = self.run_cli(wt, "override", "--kind", "scope", "--reason", "r")
        self.assertEqual(r.returncode, 0, r.stderr)
        code, _ = self.land(wt)
        self.assertEqual(code, 0)

    def test_collision_actual_changes_returns_11(self):
        wa, _ = self.mkwt("fa")
        wb, _ = self.mkwt("fb")
        (wb / "a.py").write_text("b\n")
        (wa / "a.py").write_text("a\n")
        code, out = self.land(wa)
        self.assertEqual(code, 11)
        self.assertEqual(out["collisions"][0]["files"], ["a.py"])

    def test_takeoff_card_field(self):
        _, fa = self.mkwt("fa")
        self.assertNotIn("card", self.flight(fa))
        wb = self.repo.parent / "fb"
        git(self.repo, "worktree", "add", "-q", "-b", "fb", str(wb))
        r = self.run_cli(wb, "takeoff", "--goal", "g", "--paths", "a.py", "--card", "web--leave")
        self.assertEqual(r.returncode, 0, r.stderr)
        fb = json.loads(r.stdout)["id"]
        self.assertEqual(self.flight(fb)["card"], "web--leave")
        r = self.run_cli(wb, "amend", "--card", "web--other")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.flight(fb)["card"], "web--other")

    def test_overlap_and_collision_carry_card(self):
        wa, _ = self.mkwt("fa")
        wb = self.repo.parent / "fb"
        git(self.repo, "worktree", "add", "-q", "-b", "fb", str(wb))
        r = self.run_cli(wb, "takeoff", "--goal", "g", "--paths", "a.py", "--card", "web--leave")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_cli(wa, "beat")
        self.assertEqual(json.loads(r.stdout)["overlaps"][0]["card"], "web--leave")
        (wb / "a.py").write_text("b\n")
        (wa / "a.py").write_text("a\n")
        code, out = self.land(wa)
        self.assertEqual(code, 11)
        self.assertEqual(out["collisions"][0]["card"], "web--leave")

    def test_takeoff_reads_claude_code_session_id(self):
        _, fid = self.mkwt("fa", session="s-1")
        self.assertEqual(self.flight(fid)["session"], "s-1")

    def test_same_session_collision_is_warning(self):
        wa, _ = self.mkwt("fa", session="s-1")
        wb, fb = self.mkwt("fb", session="s-1")
        (wb / "a.py").write_text("b\n")
        (wa / "a.py").write_text("a\n")
        code, out = self.land(wa)
        self.assertEqual(code, 0, out)
        self.assertEqual(out["collisions"], [])
        self.assertTrue(any(fb in w and "a.py" in w for w in out["warnings"]), out)

    def test_different_session_still_11(self):
        wa, _ = self.mkwt("fa", session="s-1")
        wb, _ = self.mkwt("fb", session="s-2")
        (wb / "a.py").write_text("b\n")
        (wa / "a.py").write_text("a\n")
        self.assertEqual(self.land(wa)[0], 11)

    def _confirm(self, wt, *flights, **kw):
        return self.run_cli(wt, "override", "--kind", "collision", "--flight", *flights,
                            "--confirmed-by", "kerry", "--reason", "先推", **kw)

    def _mutual(self, **kw):
        wa, fa = self.mkwt("fa", **kw)
        wb, fb = self.mkwt("fb")
        (wa / "a.py").write_text("a\n")
        (wb / "a.py").write_text("b\n")
        return wa, fa, wb, fb

    def test_mutual_collision_released_by_confirmation(self):
        """#76：兩班互撞都回 11；使用者確認後一班能落地，另一班改走 rebase（12）。"""
        wa, fa, wb, fb = self._mutual()
        self.assertEqual((self.land(wa)[0], self.land(wb)[0]), (11, 11))
        r = self._confirm(wa, fb)
        self.assertEqual(r.returncode, 0, r.stderr)
        code, out = self.land(wa)
        self.assertEqual(code, 0, out)
        self.assertTrue(any(fb in w and "kerry" in w for w in out["warnings"]), out)
        self.assertEqual(self.land(wb)[0], 11)  # 只放行確認過的那一班
        git(wa, "commit", "-q", "-am", "a")
        git(self.repo, "merge", "-q", "--ff-only", "fa")
        self.assertEqual(self.land(wb)[0], 12)

    def test_collision_override_is_recorded(self):
        wa, fa, _, fb = self._mutual()
        self.assertEqual(self._confirm(wa, fb).returncode, 0)
        rec = self.flight(fa)["overrides"][0]
        self.assertEqual((rec["kind"], rec["flights"], rec["confirmed_by"], rec["reason"]),
                         ("collision", [fb], "kerry", "先推"))
        self.assertTrue(rec["at"])
        log = json.loads((self.tdir / "log.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((log["kind"], log["id"], log["override"], log["flights"], log["confirmed_by"]),
                         ("override", fa, "collision", [fb], "kerry"))
        self.assertTrue(log["at"])

    def test_collision_override_only_covers_confirmed_flight(self):
        wa, _, _, fb = self._mutual()
        wc, fc = self.mkwt("fc")
        (wc / "a.py").write_text("c\n")
        self.assertEqual(self._confirm(wa, fb).returncode, 0)
        code, out = self.land(wa)
        self.assertEqual(code, 11, out)
        self.assertEqual([c["flight"] for c in out["collisions"]], [fc])

    def test_collision_override_requires_confirmation_fields(self):
        wa, fa, _, fb = self._mutual()
        base = ("override", "--kind", "collision", "--reason", "r")
        for extra in ((), ("--flight", fb), ("--confirmed-by", "kerry"),
                      ("--flight", fb, "--confirmed-by", " "),
                      ("--flight", fa, "--confirmed-by", "kerry"),
                      ("--flight", "20200101-0000-dead", "--confirmed-by", "kerry")):
            with self.subTest(extra=extra):
                self.assertEqual(self.run_cli(wa, *base, *extra).returncode, 2)
        self.assertEqual(self.flight(fa)["overrides"], [])
        self.assertEqual(self.land(wa)[0], 11)

    def test_collision_override_refused_when_unattended_env(self):
        wa, fa, _, fb = self._mutual()
        r = self._confirm(wa, fb, env_extra={"AGENT_DISPATCH_UNATTENDED": "1"})
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.flight(fa)["overrides"], [])

    def test_override_rejects_unknown_kind(self):
        self.takeoff()
        r = self.run_cli(self.repo, "override", "--kind", "colision", "--reason", "r")
        self.assertEqual(r.returncode, 2)

    def test_legacy_collision_override_without_confirmation_ignored(self):
        wa, fa, _, _ = self._mutual()
        f = self.flight(fa)
        f["overrides"].append({"at": f["beat"], "kind": "collision", "reason": "r"})
        (self.tdir / "flights" / f"{fa}.json").write_text(json.dumps(f), encoding="utf-8")
        self.assertEqual(self.land(wa)[0], 11)

    def test_declared_only_not_collision(self):
        wa, _ = self.mkwt("fa")
        self.mkwt("fb")
        (wa / "a.py").write_text("a\n")
        code, out = self.land(wa)
        self.assertEqual(code, 0, out)
        self.assertEqual(out["collisions"], [])

    def _advance_main(self):
        (self.repo / "m.txt").write_text("m\n")
        git(self.repo, "add", "m.txt")
        git(self.repo, "commit", "-q", "-m", "m")

    def test_same_worktree_sibling_not_self_collision(self):
        wa, fid = self.mkwt("fa")
        (wa / "a.py").write_text("a\n")
        me = self.flight(fid)
        sibling = dict(me, id="20260101-0000-abcd", goal="dup")
        tower.save_flight(self.tdir, sibling)
        code, out = self.land(wa)
        self.assertEqual(code, 0, out)
        self.assertEqual(out["collisions"], [])
        self.assertEqual(tower.compute_overlaps(self.tdir, me), [])

    def test_behind_main_returns_12(self):
        wa, _ = self.mkwt("fa")
        self._advance_main()
        code, out = self.land(wa)
        self.assertEqual(code, 12)
        self.assertTrue(out["behind"])

    def test_priority_11_over_12_over_10(self):
        wa, _ = self.mkwt("fa")
        wb, _ = self.mkwt("fb")
        (wb / "a.py").write_text("b\n")
        self._advance_main()
        (wa / "a.py").write_text("a\n")
        (wa / "x.txt").write_text("x\n")
        code, out = self.land(wa)
        self.assertEqual(code, 11)
        self.assertTrue(out["behind"])
        self.assertEqual(out["scope_extra"], ["x.txt"])
        git(wb, "checkout", "-q", "a.py")  # B 還原後不再碰撞，剩 12 > 10
        code, _ = self.land(wa)
        self.assertEqual(code, 12)

    def test_shared_runway_not_collision(self):
        wa, _ = self.mkwt("fa", paths=("docs/feature.md",))
        wb, _ = self.mkwt("fb", paths=("docs/feature.md",))
        for w in (wa, wb):
            (w / "docs").mkdir(exist_ok=True)
            (w / "docs" / "feature.md").write_text(f"{w.name}\n")
        code, out = self.land(wa)
        self.assertNotEqual(code, 11, out)
        self.assertEqual(out["collisions"], [])

    def test_lost_flight_touch_is_warning(self):
        wa, _ = self.mkwt("fa")
        wb, bid = self.mkwt("fb")
        (wb / "a.py").write_text("b\n")
        f = self.flight(bid)
        f["beat"] = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        f["touched"] = ["a.py"]
        (self.tdir / "flights" / f"{bid}.json").write_text(json.dumps(f))
        (wa / "a.py").write_text("a\n")
        code, out = self.land(wa)
        self.assertNotEqual(code, 11, out)
        self.assertTrue(any(bid in w for w in out["warnings"]), out)

    def test_lost_missing_worktree_no_crash(self):
        wa, _ = self.mkwt("fa")
        wb, bid = self.mkwt("fb")
        f = self.flight(bid)
        f["touched"] = ["a.py"]
        (self.tdir / "flights" / f"{bid}.json").write_text(json.dumps(f))
        subprocess.run(["rm", "-rf", str(wb)], check=True)
        (wa / "a.py").write_text("a\n")
        code, out = self.land(wa)
        self.assertEqual(code, 0, out)
        self.assertTrue(any(bid in w for w in out["warnings"]), out)

    def test_feature_not_checked_warning(self):
        wa, _ = self.mkwt("fa", feature="塔台")
        (wa / "docs").mkdir()
        fm = wa / "docs" / "feature.md"
        fm.write_text("- [ ] 📋 塔台\n")
        _, out = self.land(wa)
        self.assertTrue(any("feature.md" in w for w in out["warnings"]), out)
        fm.write_text("- [x] 塔台\n")
        _, out = self.land(wa)
        self.assertFalse(any("feature.md" in w for w in out["warnings"]), out)

    def test_ticket_planning_silences_unchecked_feature_warning(self):
        wa, _ = self.mkwt("fa", feature="塔台")
        (wa / "docs").mkdir()
        (wa / "docs" / "feature.md").write_text("- [ ] 🚧 塔台\n")
        write_config(wa, PLANNING_CASES[0][0])
        _, out = self.land(wa)
        self.assertFalse(any("feature.md" in w for w in out["warnings"]), out)

    def test_flight_missing_keys_skipped(self):
        self.takeoff()
        (self.tdir / "flights" / "bad.json").write_text('{"id": "x"}')
        r = self.run_cli(self.repo, "radar")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("bad.json", r.stderr)

    def test_on_default_branch_uses_origin_base(self):
        bare = self.repo.parent / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
        git(self.repo, "remote", "add", "origin", str(bare))
        git(self.repo, "push", "-q", "origin", "main")
        self.takeoff()
        (self.repo / "c.txt").write_text("c\n")
        git(self.repo, "add", "c.txt")
        git(self.repo, "commit", "-q", "-m", "c")
        (self.repo / "a.py").write_text("y\n")
        self.assertEqual(tower.actual_changes(self.repo, "origin/main"),
                         {"a.py", "c.txt"})
        code, out = self.land(self.repo)
        self.assertEqual(code, 10)
        self.assertEqual(out["scope_extra"], ["c.txt"])

    def test_on_default_branch_no_origin_uncommitted(self):
        self.takeoff()
        (self.repo / "a.py").write_text("y\n")
        (self.repo / "x.txt").write_text("x\n")
        code, out = self.land(self.repo)
        self.assertEqual(code, 10)
        self.assertEqual(out["scope_extra"], ["x.txt"])

    def test_default_branch_fallback(self):
        self.assertEqual(tower.default_branch(self.repo), "main")


if __name__ == "__main__":
    unittest.main()
