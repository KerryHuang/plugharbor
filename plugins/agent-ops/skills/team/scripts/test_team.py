"""team（工作卡與名冊）測試：teamlib 核心與 team.py CLI。

一律用 tmp 狀態目錄（AGENT_TEAM_DIR）與 tmp git repo；不碰真的狀態目錄。
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import teamlib  # noqa: E402

TEAM = HERE / "team.py"
TOWER = HERE.parents[1] / "tower" / "scripts" / "tower.py"
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def iso(dt):
    return teamlib.iso(dt)


def make_card(state, cid="web--leave", sid="A", repo="/r/web", status="active",
              lease=NOW + timedelta(minutes=20), pane="", mux="", title="假勤模組", body=None):
    card = teamlib.blank_card(cid, repo, title, now=NOW)
    card["status"] = status
    card["holder"] = None if status in ("vacant", "done") else {
        "sid": sid, "name": "", "pane": pane, "mux": mux, "cli": "claude", "since": iso(NOW)}
    card["lease_until"] = iso(lease) if lease is not None and card["holder"] else ""
    if body is not None:
        card["body"] = body
    teamlib.save_card(state, card)
    if card["holder"]:
        teamlib.held_add(state, sid, cid)
    return card


class TmpState(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.state = self.base / "state"


class LibTest(TmpState):
    def test_roundtrip(self):
        card = make_card(self.state)
        text = (self.state / "cards" / "web--leave.md").read_text(encoding="utf-8")
        self.assertIn("假勤模組", text)
        back = teamlib.parse_card(text)
        for k in teamlib.FIELDS:
            self.assertEqual(back[k], card[k], k)
        for name in teamlib.SECTIONS:
            self.assertIn(f"## {name}", back["body"])

    def test_section_set_replace_append(self):
        body = teamlib.blank_card("a--b", "/r", "t", now=NOW)["body"]
        b2 = teamlib.section_set(body, "下一步", "做 X")
        self.assertEqual(teamlib.section_get(b2, "下一步"), "做 X")
        self.assertEqual(teamlib.section_get(b2, "職責"), "")
        b3 = teamlib.section_set(b2, "下一步", "做 Y", append=True)
        self.assertEqual(teamlib.section_get(b3, "下一步"), "做 X\n做 Y")
        later = NOW + timedelta(hours=1)
        b4 = teamlib.section_set(b3, "進度", "一半", now=later)
        self.assertIn(f"## 進度（最後更新 {iso(later)}）", b4)
        self.assertEqual(teamlib.section_get(b4, "進度"), "一半")
        self.assertEqual(teamlib.section_get(b4, "下一步"), "做 X\n做 Y")
        with self.assertRaises(teamlib.TeamError):
            teamlib.section_set(body, "不存在", "x")
        with self.assertRaises(teamlib.TeamError):
            teamlib.section_set(body, "收件匣", "- [ ] x\n## 下一步\n亂入")

    def test_inbox_count(self):
        body = teamlib.section_set(teamlib.blank_card("a--b", "/r", "t", now=NOW)["body"],
                                   "收件匣", "- [ ] a\n- [x] b\n- [ ] c")
        self.assertEqual(teamlib.inbox_count(body), 2)

    def test_effective_state(self):
        def card(status="active", lease=NOW + timedelta(minutes=5), pane="", holder=True,
                 lease_raw=None):
            c = {"status": status, "updated": iso(NOW - timedelta(days=1)),
                 "holder": {"sid": "A", "pane": pane, "mux": "hc"} if holder else None,
                 "lease_until": lease_raw if lease_raw is not None else iso(lease)}
            return c
        cases = [
            ("active", card(), None, "active"),
            ("blocked", card(status="blocked"), None, "blocked"),
            ("done", card(status="done"), None, "done"),
            ("no holder", card(holder=False), None, "vacant"),
            ("expired 10m", card(lease=NOW - timedelta(minutes=10)), None, "stale"),
            ("beat 4h+ ago", card(lease=NOW - timedelta(hours=3, minutes=31)), None, "vacant"),
            ("pane alive", card(lease=NOW - timedelta(hours=5), pane="t1"), lambda h: True, "stale"),
            ("pane gone", card(lease=NOW - timedelta(minutes=1), pane="t1"), lambda h: False, "vacant"),
            ("pane unknown", card(lease=NOW - timedelta(minutes=10), pane="t1"), lambda h: None, "stale"),
            ("pane unknown 5h", card(lease=NOW - timedelta(hours=5), pane="t1"), lambda h: None, "vacant"),
            ("bad lease, updated 1d", card(lease_raw="xx"), None, "vacant"),
            ("empty lease", card(lease_raw=""), None, "vacant"),
            ("naive lease", card(lease_raw=(NOW + timedelta(minutes=5)).replace(tzinfo=None).isoformat()),
             None, "active"),
        ]
        for name, c, alive, want in cases:
            with self.subTest(name):
                self.assertEqual(teamlib.effective_state(c, NOW, alive), want)

    def test_pane_of_orca(self):
        orca = {"ORCA_TERMINAL_HANDLE": "term_a"}
        self.assertEqual(teamlib.pane_of(orca), ("orca", "term_a"))
        self.assertEqual(teamlib.pane_of(dict(orca, HC_TERMINAL_ID="t1")), ("hc", "t1"))
        self.assertEqual(teamlib.pane_of(dict(orca, HERDR_ENV="1", HERDR_PANE_ID="p1")), ("herdr", "p1"))
        self.assertEqual(teamlib.pane_of({}), ("", ""))

    def test_own_depth_from_pane_record(self):
        env = {"AGENT_TEAM_DIR": str(self.state), "ORCA_TERMINAL_HANDLE": "term_a"}
        self.assertEqual(teamlib.own_depth(env), 0)
        teamlib.save_pane_record(self.state, "term_a", depth=2, done="d.done")
        self.assertEqual(teamlib.pane_record(env), {"depth": 2, "done": "d.done"})
        self.assertEqual(teamlib.own_depth(env), 2)
        self.assertEqual(teamlib.own_depth(dict(env, AGENT_TEAM_DEPTH="1")), 1)
        (self.state / "wake" / "by-pane" / "term_a.json").write_text("{壞", encoding="utf-8")
        self.assertEqual((teamlib.pane_record(env), teamlib.own_depth(env)), ({}, 0))
        self.assertEqual(teamlib.pane_record(dict(env, ORCA_TERMINAL_HANDLE="../x")), {})

    def test_lock_excludes(self):
        code = ("import sys;sys.path.insert(0,sys.argv[1]);import teamlib;from pathlib import Path\n"
                "try:\n with teamlib.Lock(Path(sys.argv[2])): print('ok')\n"
                "except teamlib.TeamError as e: print(e.kind)")
        env = dict(os.environ, TEAM_LOCK_TIMEOUT="0.3")
        run = lambda: subprocess.run([sys.executable, "-c", code, str(HERE), str(self.state)],
                                     capture_output=True, text=True, env=env).stdout.strip()
        with teamlib.Lock(self.state):
            self.assertEqual(run(), "lock_timeout")
        self.assertEqual(run(), "ok")

    @unittest.skipUnless(sys.platform == "win32", "只有 Windows 讀檔時 os.replace 會被拒")
    def test_save_retries_while_reader_open(self):
        import threading
        make_card(self.state)
        fh = open(self.state / "cards" / "web--leave.md", encoding="utf-8")
        threading.Timer(0.3, fh.close).start()
        card = teamlib.load_card(self.state, "web--leave")
        card["title"] = "改"
        teamlib.save_card(self.state, card)
        self.assertEqual(teamlib.load_card(self.state, "web--leave")["title"], "改")

    def test_beat_renew_throttle_lost(self):
        who = {"sid": "A", "pane": "", "mux": "", "cli": "claude", "name": ""}
        make_card(self.state, "web--fresh", lease=NOW + timedelta(minutes=28))
        make_card(self.state, "web--old", lease=NOW + timedelta(minutes=20))
        make_card(self.state, "web--taken", sid="B", lease=NOW + timedelta(minutes=20))
        teamlib.held_add(self.state, "A", "web--taken")
        teamlib.held_add(self.state, "A", "web--gone")
        res = teamlib.beat(self.state, who, NOW, throttle=True)
        self.assertEqual(res["renewed"], ["web--old"])
        self.assertEqual([x["id"] for x in res["lost"]], ["web--taken"])
        self.assertEqual(teamlib.load_card(self.state, "web--fresh")["lease_until"],
                         iso(NOW + timedelta(minutes=28)))
        self.assertEqual(teamlib.load_card(self.state, "web--old")["lease_until"],
                         iso(NOW + teamlib.LEASE))
        self.assertEqual(sorted(teamlib.held_get(self.state, "A")), ["web--fresh", "web--old"])
        res = teamlib.beat(self.state, who, NOW, throttle=False)
        self.assertEqual(sorted(res["renewed"]), ["web--fresh", "web--old"])
        self.assertEqual(res["lost"], [])

    def test_beat_released_by_other_is_lost(self):
        who = {"sid": "A", "pane": "", "mux": "", "cli": "claude", "name": ""}
        make_card(self.state, "web--rel", status="vacant")
        teamlib.held_add(self.state, "A", "web--rel")
        self.assertEqual(teamlib.beat(self.state, who, NOW),
                         {"renewed": [], "lost": [{"id": "web--rel", "by": ""}]})
        self.assertEqual(teamlib.held_get(self.state, "A"), [])

    def test_beat_without_notify_keeps_lost(self):
        who = {"sid": "A", "pane": "", "mux": "", "cli": "claude", "name": ""}
        make_card(self.state, "web--t", sid="B")
        teamlib.held_add(self.state, "A", "web--t")
        self.assertEqual(teamlib.beat(self.state, who, NOW, notify=False)["lost"], [])
        self.assertEqual(teamlib.held_get(self.state, "A"), ["web--t"])

    def test_resume_by_pane(self):
        make_card(self.state, "web--p", sid="old", pane="t1", mux="hc",
                  lease=NOW - timedelta(minutes=40))
        make_card(self.state, "web--q", sid="other", pane="t2", mux="hc")
        who = {"sid": "new", "pane": "t1", "mux": "hc", "cli": "claude", "name": ""}
        self.assertEqual(teamlib.resume_by_pane(self.state, who, NOW), ["web--p"])
        card = teamlib.load_card(self.state, "web--p")
        self.assertEqual(card["holder"]["sid"], "new")
        self.assertEqual(card["lease_until"], iso(NOW + teamlib.LEASE))
        self.assertEqual(teamlib.held_get(self.state, "new"), ["web--p"])
        self.assertEqual(teamlib.load_card(self.state, "web--q")["holder"]["sid"], "other")
        self.assertEqual(teamlib.resume_by_pane(
            self.state, dict(who, pane=""), NOW), [])

    def test_load_all_skips_corrupt(self):
        make_card(self.state)
        (self.state / "cards" / "bad--x.md").write_text("not a card", encoding="utf-8")
        import io
        from contextlib import redirect_stderr
        err = io.StringIO()
        with redirect_stderr(err):
            cards = teamlib.load_all(self.state)
        self.assertEqual([c["id"] for c in cards], ["web--leave"])
        self.assertIn("bad--x.md", err.getvalue())

    def test_roster_cache(self):
        make_card(self.state, body=teamlib.section_set(
            teamlib.blank_card("x--y", "/r", "t", now=NOW)["body"], "收件匣", "- [ ] a"))
        teamlib.rebuild_roster(self.state)
        r = teamlib.read_roster(self.state)
        self.assertEqual(r["cards"][0]["id"], "web--leave")
        self.assertEqual(r["cards"][0]["inbox"], 1)
        (self.state / "roster.json").unlink()
        self.assertEqual(teamlib.read_roster(self.state)["cards"][0]["id"], "web--leave")

    def test_me(self):
        env = {"CLAUDE_CODE_SESSION_ID": "s1", "HC_TERMINAL_ID": "t3"}
        w = teamlib.me(env)
        self.assertEqual((w["sid"], w["mux"], w["pane"]), ("s1", "hc", "t3"))
        w = teamlib.me({"HERDR_ENV": "1", "HERDR_PANE_ID": "p2"}, payload={"session_id": "s9"})
        self.assertEqual((w["sid"], w["mux"], w["pane"]), ("s9", "herdr", "p2"))
        self.assertEqual(teamlib.me({"HC_TERMINAL_ID": "t3"})["sid"], "pane:hc:t3")
        with self.assertRaises(teamlib.TeamError):
            teamlib.me({})


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class CliBase(TmpState):
    def setUp(self):
        super().setUp()
        self.home = self.base / "home"
        self.home.mkdir()
        self.repo = self.mkrepo("web")

    def mkrepo(self, name):
        repo = self.base / name
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.email", "t@example.com")
        git(repo, "config", "user.name", "t")
        (repo / "a.py").write_text("x\n")
        git(repo, "add", "a.py")
        git(repo, "commit", "-q", "-m", "init")
        return repo

    def env(self, sid, **extra):
        drop = ("HC_TERMINAL_ID", "ORCA_TERMINAL_HANDLE", "HERDR_ENV", "HERDR_PANE_ID", "PYTHONIOENCODING", "PYTHONUTF8",
                "CLAUDE_SESSION_ID", "TEAM_MUX", "XDG_STATE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_THREAD_ID",
                "AGENT_TEAM_DEPTH", "AGENT_DISPATCH_RESULT", "AGENT_DISPATCH_UNATTENDED")
        e = {k: v for k, v in os.environ.items() if k not in drop}
        e.update(HOME=str(self.home), USERPROFILE=str(self.home), AGENT_TEAM_DIR=str(self.state),
                 CLAUDE_CODE_SESSION_ID=sid, TEAM_ORCA=str(self.base / "no-orca"))
        e.update(extra)
        return e

    def team(self, sid, *args, cwd=None, code=0, **env):
        r = subprocess.run([sys.executable, str(TEAM), *args], cwd=str(cwd or self.repo),
                           env=self.env(sid, **env), capture_output=True)
        out = r.stdout.decode("utf-8")
        if code is not None:
            self.assertEqual(r.returncode, code, out + r.stderr.decode("utf-8", "replace"))
        return out

    def j(self, *a, **k):
        return json.loads(self.team(*a, **k))

    def card(self, cid):
        return teamlib.load_card(self.state, cid)

    def set_card(self, cid, **kv):
        c = self.card(cid)
        c.update(kv)
        teamlib.save_card(self.state, c)

    def ago(self, **kw):
        return iso(datetime.now(timezone.utc) - timedelta(**kw))

    def fake_mux(self, body):
        p = self.base / "fake_mux.py"
        p.write_text(body, encoding="utf-8")
        return str(p)


class CliTest(CliBase):
    def new(self, sid="A", slug="leave", *extra):
        return self.j(sid, "card", "new", "--slug", slug, "--title", "假勤模組", *extra)

    def test_new_and_roster_chinese(self):
        out = self.new("A", "leave", "--paths", "src/**")
        self.assertEqual(out["id"], "web--leave")
        self.assertEqual(out["tower"]["exit"], 0, out)
        roster = self.team("A", "roster")
        self.assertIn("假勤模組", roster)
        self.assertIn("active", roster)
        cached = json.loads((self.state / "roster.json").read_text(encoding="utf-8"))
        self.assertEqual(cached["cards"][0]["id"], "web--leave")
        flights = list((self.repo / ".git" / "tower" / "flights").glob("*.json"))
        self.assertEqual(json.loads(flights[0].read_text(encoding="utf-8"))["card"], "web--leave")
        self.assertEqual(self.card("web--leave")["holder"]["sid"], "A")
        self.team("A", "card", "new", "--slug", "leave", "--title", "x", code=4)

    def test_new_in_worktree_uses_main_repo(self):
        wt = self.base / "web-feat"
        git(self.repo, "worktree", "add", "-q", "-b", "feat", str(wt))
        out = self.j("A", "card", "new", "--slug", "x", "--title", "t", cwd=wt)
        self.assertEqual(out["id"], "web--x")
        self.assertEqual(Path(self.card("web--x")["repo"]), self.repo)

    def test_other_sessions_flight_not_amended(self):
        # wake 開的 worker 與派工方同一個 worktree：不能把卡掛到派工方的航班上
        self.new("A", "leave", "--paths", "src/**")
        out = self.new("B", "other")
        self.assertIsNone(out["tower"])
        flights = list((self.repo / ".git" / "tower" / "flights").glob("*.json"))
        self.assertEqual(json.loads(flights[0].read_text(encoding="utf-8"))["card"], "web--leave")
        self.set_card("web--leave", lease_until=self.ago(hours=5))
        self.assertIsNone(self.j("B", "card", "claim", "web--leave")["tower"])

    def test_new_outside_repo_no_tower(self):
        out = self.j("A", "card", "new", "--slug", "x", "--title", "t", "--repo", str(self.repo),
                     cwd=self.base)
        self.assertIsNone(out["tower"])

    def test_bad_slug(self):
        self.team("A", "card", "new", "--slug", "Leave_X", "--title", "t", code=2)

    def test_claim_refused_while_leased(self):
        self.new()
        out = self.j("B", "card", "claim", "web--leave", code=3)
        self.assertEqual(out["error"], "held")
        self.assertEqual(out["holder"]["sid"], "A")

    def test_claim_same_session_renews(self):
        self.new()
        self.set_card("web--leave", lease_until=self.ago(minutes=1))
        self.j("A", "card", "claim", "web--leave")
        self.assertEqual(self.card("web--leave")["holder"]["sid"], "A")

    def test_claim_stale_and_force(self):
        self.new()
        self.set_card("web--leave", lease_until=self.ago(hours=1))
        self.assertEqual(self.j("B", "card", "claim", "web--leave", code=3)["error"], "stale")
        self.set_card("web--leave", lease_until=self.ago(hours=5))
        out = self.j("B", "card", "claim", "web--leave")
        self.assertEqual(out["previous"]["sid"], "A")
        self.assertEqual(self.card("web--leave")["holder"]["sid"], "B")
        self.assertIn("web--leave", teamlib.held_get(self.state, "B"))
        self.assertIn("web--leave", teamlib.held_get(self.state, "A"))  # 留給原 session 的 hook 發現被接手
        self.new("C", "two")
        self.set_card("web--two", lease_until=self.ago(hours=1))
        self.j("B", "card", "claim", "web--two", "--force")
        self.assertEqual(self.card("web--two")["previous"]["sid"], "C")

    def test_claim_pane_alive(self):
        self.new("A", "leave")
        holder = dict(self.card("web--leave")["holder"], pane="t1", mux="hc")
        self.set_card("web--leave", holder=holder, lease_until=self.ago(hours=1))
        alive = self.fake_mux('import json;print(json.dumps({"alive": True}))')
        self.assertEqual(self.j("B", "card", "claim", "web--leave", code=3, TEAM_MUX=alive)["error"],
                         "stale")
        broken = self.fake_mux("import sys;sys.exit(4)")
        self.assertEqual(self.j("B", "card", "claim", "web--leave", code=3, TEAM_MUX=broken)["error"],
                         "stale")
        gone = self.fake_mux('import json;print(json.dumps({"alive": False}))')
        herdr = dict(holder, pane="p1", mux="herdr")
        self.set_card("web--leave", holder=herdr)
        self.assertEqual(self.j("B", "card", "claim", "web--leave", code=3, TEAM_MUX=gone)["error"],
                         "stale")  # 自己不在 herdr：查不到不等於不在
        self.j("B", "card", "claim", "web--leave", TEAM_MUX=gone, HERDR_ENV="1", HERDR_PANE_ID="p9")
        self.set_card("web--leave", holder=holder, lease_until=self.ago(hours=1))
        self.j("C", "card", "claim", "web--leave", TEAM_MUX=gone)

    def test_claim_same_pane_after_clear(self):
        self.j("A","card", "new", "--slug", "leave", "--title", "t", HC_TERMINAL_ID="t7")
        self.j("A2", "card", "claim", "web--leave", HC_TERMINAL_ID="t7")
        self.assertEqual(self.card("web--leave")["holder"]["sid"], "A2")

    def test_claim_race(self):
        self.new()
        self.set_card("web--leave", status="vacant", holder=None, lease_until="")
        procs = [subprocess.Popen([sys.executable, str(TEAM), "card", "claim", "web--leave"],
                                  cwd=str(self.base), env=self.env(f"S{i}"),
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for i in range(8)]
        codes = [p.wait() for p in procs]
        for p in procs:
            p.stdout.close()
            p.stderr.close()
        self.assertEqual(sorted(codes), [0] + [3] * 7, codes)

    def test_update_and_release(self):
        self.new()
        self.j("A", "card", "update", "web--leave", "--section", "下一步", "--text", "x")
        self.assertEqual(teamlib.section_get(self.card("web--leave")["body"], "下一步"), "x")
        self.assertEqual(self.j("B", "card", "update", "web--leave", "--section", "下一步",
                                "--text", "y", code=3)["error"], "not_holder")
        self.j("B", "card", "update", "web--leave", "--section", "收件匣", "--text", "- [ ] y",
               "--append")
        self.assertEqual(teamlib.inbox_count(self.card("web--leave")["body"]), 1)
        self.j("A", "card", "update", "web--leave", "--status", "blocked", "--reason", "等 API 規格")
        self.assertIn("blocked", self.team("A", "roster"))
        self.assertEqual(self.card("web--leave")["blocked_reason"], "等 API 規格")
        self.assertEqual(self.j("B", "card", "release", "web--leave", code=3)["error"], "not_holder")
        self.j("A", "card", "release", "web--leave", "--done")
        c = self.card("web--leave")
        self.assertEqual((c["status"], c["holder"]), ("done", None))
        self.assertEqual(teamlib.held_get(self.state, "A"), [])
        self.assertEqual(self.j("B", "card", "claim", "web--leave", code=3)["error"], "done")
        self.assertEqual(self.j("B", "card", "release", "web--leave", code=3)["error"], "done")
        self.j("B", "card", "release", "web--leave", "--force")
        self.assertEqual(self.card("web--leave")["status"], "vacant")

    def test_release_done_closes_inbox(self):
        self.new()
        self.j("B", "card", "update", "web--leave", "--section", "收件匣",
               "--text", "- [x] 做完的\n- [ ] 沒做的", "--append")
        out = self.j("A", "card", "release", "web--leave", "--done")
        self.assertEqual(out["unhandled"], ["沒做的"])
        body = self.card("web--leave")["body"]
        self.assertEqual(teamlib.inbox_count(body), 0)
        self.assertEqual(teamlib.section_get(body, "收件匣"), "- [x] 做完的\n- [x] 沒做的（結案時未處理）")

    def test_release_without_done_keeps_inbox(self):
        self.new()
        self.j("B", "card", "update", "web--leave", "--section", "收件匣", "--text", "- [ ] y", "--append")
        out = self.j("A", "card", "release", "web--leave")
        self.assertNotIn("unhandled", out)
        self.assertEqual(teamlib.inbox_count(self.card("web--leave")["body"]), 1)

    def test_release_done_releases_its_flights(self):
        self.new("A", "leave", "--paths", "a.py")
        def flights():
            return [json.loads(p.read_text(encoding="utf-8")).get("card")
                    for p in (self.repo / ".git" / "tower" / "flights").glob("*.json")]
        self.assertEqual(flights(), ["web--leave"])
        self.j("A", "card", "release", "web--leave")
        self.assertEqual(len(flights()), 1)  # 只是交出去：航班留著
        self.j("A", "card", "claim", "web--leave")
        self.j("A", "card", "release", "web--leave", "--done")
        self.assertEqual(flights(), [])

    def test_force_release_keeps_holder_index(self):
        self.new()
        self.j("B", "card", "release", "web--leave", "--force")
        self.assertEqual(teamlib.held_get(self.state, "A"), ["web--leave"])

    def test_release_then_claim(self):
        self.new()
        self.j("A", "card", "release", "web--leave")
        self.assertEqual(self.card("web--leave")["status"], "vacant")
        self.j("B", "card", "claim", "web--leave")
        self.assertEqual(self.card("web--leave")["status"], "active")

    def test_beat_cli(self):
        self.new()
        self.set_card("web--leave", lease_until=self.ago(minutes=-5))
        out = self.j("A", "beat")
        self.assertEqual(out["renewed"], ["web--leave"])
        lease = teamlib.parse_time(self.card("web--leave")["lease_until"])
        self.assertGreater(lease, datetime.now(timezone.utc) + timedelta(minutes=25))

    def test_missing_card(self):
        self.team("A", "card", "claim", "nope--x", code=5)


class BoardTest(CliBase):
    def test_board_groups_by_repo(self):
        api = self.mkrepo("api")
        self.j("A", "card", "new", "--slug", "leave", "--title", "假勤模組", "--name", "web-A")
        self.j("B", "card", "new", "--slug", "billing", "--title", "帳務", "--name", "api-B", cwd=api)
        out = self.team("C", "board", cwd=self.base)
        lines = out.splitlines()
        web_head = next(i for i, l in enumerate(lines) if l.startswith("== web"))
        api_head = next(i for i, l in enumerate(lines) if l.startswith("== api"))
        web_line = next(l for l in lines if l.startswith("web--leave"))
        api_line = next(l for l in lines if l.startswith("api--billing"))
        self.assertIn("web-A", web_line)
        self.assertIn("active", web_line)
        self.assertIn("假勤模組", web_line)
        self.assertIn("api-B", api_line)
        self.assertGreater(lines.index(web_line), web_head)
        self.assertGreater(lines.index(api_line), api_head)

    def test_archive_rules(self):
        cases = {"old-vacant": ("vacant", 15, ""), "old-inbox": ("vacant", 15, "- [ ] x"),
                 "young": ("vacant", 13, ""), "old-done": ("done", 15, ""),
                 "leased": ("active", 15, ""), "done-inbox": ("done", 15, "- [ ] x")}
        for slug, (status, days, inbox) in cases.items():
            self.j("A", "card", "new", "--slug", slug, "--title", slug)
            cid = f"web--{slug}"
            c = self.card(cid)
            c["updated"] = self.ago(days=days)
            c["body"] = teamlib.section_set(c["body"], "收件匣", inbox)
            if status != "active":
                c.update(status=status, holder=None, lease_until="")
            teamlib.save_card(self.state, c)
        out = self.j("A", "board", "--json")
        self.assertEqual(sorted(out["archived"]), ["web--done-inbox", "web--old-done", "web--old-vacant"])
        self.assertTrue((self.state / "archive" / "web--old-vacant.md").is_file())
        roster = self.team("A", "roster")
        self.assertNotIn("web--old-vacant", roster)
        for cid in ("web--old-inbox", "web--young", "web--leased"):
            self.assertIn(cid, roster)
        # 再建同名卡、再封存：不覆蓋舊檔
        self.j("A", "card", "new", "--slug", "old-vacant", "--title", "t")
        self.set_card("web--old-vacant", status="vacant", holder=None, lease_until="",
                      updated=self.ago(days=20))
        self.assertEqual(self.j("A", "board", "--json")["archived"], ["web--old-vacant"])
        self.assertEqual(len(list((self.state / "archive").glob("web--old-vacant*.md"))), 2)

    def test_board_blocked_reason(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t")
        self.j("A", "card", "update", "web--leave", "--status", "blocked", "--reason", "等 API 規格")
        line = next(l for l in self.team("A", "board").splitlines() if l.startswith("web--leave"))
        self.assertIn("blocked", line)
        self.assertIn("等 API 規格", line)

    def test_board_blocked_reason_when_holder_gone(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t")
        self.j("A", "card", "update", "web--leave", "--status", "blocked", "--reason", "等 API 規格")
        self.set_card("web--leave", lease_until=self.ago(hours=5))
        line = next(l for l in self.team("B", "board").splitlines() if l.startswith("web--leave"))
        self.assertIn("vacant", line)
        self.assertIn("卡住：等 API 規格", line)

    def test_board_vacant_shows_former_holder(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t", "--name", "web-A")
        self.set_card("web--leave", lease_until=self.ago(hours=5))
        line = next(l for l in self.team("B", "board").splitlines() if l.startswith("web--leave"))
        self.assertIn("vacant  -（原 web-A）", line)

    def test_board_empty(self):
        self.assertIn("沒有工作卡", self.team("A", "board"))


# ---- M2：上限、帳本、比對、信任、額度 ----

def scoped(state, cid, repo="/r/web", status="active", **scope):
    card = make_card(state, cid=cid, repo=repo, status=status)
    card["scope"] = {"paths": [], "features": [], "tickets": [], "keywords": []} | scope
    teamlib.save_card(state, card)
    return card


class RouteLibTest(TmpState):
    def test_limits_default_and_file(self):
        self.assertEqual(teamlib.load_limits(self.state), teamlib.DEFAULT_LIMITS)
        self.state.mkdir(parents=True)
        p = self.state / "limits.json"
        p.write_text('{"max_depth": 1}', encoding="utf-8")
        got = teamlib.load_limits(self.state)
        self.assertEqual(got["max_depth"], 1)
        self.assertEqual(got["max_live_panes"], 3)
        for bad in ('{"max_live_panes": "3"}', '{"max_live_pane": 3}', '{"max_depth": -1}',
                    'not json', '[1]', '{"max_depth": true}'):
            with self.subTest(bad=bad):
                p.write_text(bad, encoding="utf-8")
                with self.assertRaises(teamlib.TeamError) as cm:
                    teamlib.load_limits(self.state)
                self.assertEqual(cm.exception.kind, "corrupt")
        p.unlink()
        teamlib.ensure_limits_file(self.state)
        self.assertEqual(json.loads(p.read_text(encoding="utf-8")), teamlib.DEFAULT_LIMITS)
        p.write_text('{"max_depth": 1}', encoding="utf-8")
        teamlib.ensure_limits_file(self.state)  # 已存在不覆寫
        self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"max_depth": 1})

    def test_ledger_roundtrip_and_corrupt_line(self):
        teamlib.ledger_append(self.state, {"action": "send", "to": "a--b"}, now=NOW - timedelta(days=2))
        teamlib.ledger_append(self.state, {"action": "send", "to": "a--c"}, now=NOW)
        with open(self.state / "ledger.jsonl", "a", encoding="utf-8") as fh:
            fh.write("not json\n")
        e = teamlib.ledger_append(self.state, {"action": "wake", "to": "a--d"}, now=NOW)
        self.assertEqual(e["ts"], iso(NOW))
        from io import StringIO
        from unittest import mock
        err = StringIO()
        with mock.patch("sys.stderr", err):
            rows = teamlib.ledger_read(self.state, NOW - timedelta(days=1))
        self.assertEqual([r["to"] for r in rows], ["a--c", "a--d"])
        self.assertIn("ledger", err.getvalue())
        self.assertEqual(teamlib.ledger_read(self.base / "none", NOW), [])

    def test_wake_stats(self):
        local_noon = NOW.astimezone().replace(hour=12, minute=0, second=0, microsecond=0)
        now = local_noon
        rows = [
            {"ts": iso(now - timedelta(hours=1)), "action": "wake", "wid": "w1", "to": "x--a"},
            {"ts": iso(now - timedelta(hours=1)), "action": "spawned", "wid": "w1", "pane": "p1", "mux": "hc"},
            {"ts": iso(now - timedelta(minutes=50)), "action": "wake", "wid": "w2", "to": "x--b"},
            {"ts": iso(now - timedelta(minutes=50)), "action": "wake_failed", "wid": "w2", "error": "x"},
            {"ts": iso(now - timedelta(days=1)), "action": "wake", "wid": "w3", "to": "x--c"},
            {"ts": iso(now - timedelta(days=1)), "action": "spawned", "wid": "w3", "pane": "p3", "mux": "hc"},
            {"ts": iso(now - timedelta(minutes=2)), "action": "wake", "wid": "w4", "to": "x--d"},
            {"ts": iso(now - timedelta(minutes=10)), "action": "wake", "wid": "w5", "to": "x--e"},
            {"ts": iso(now - timedelta(minutes=30)), "action": "send", "to": "x--f"},
        ]
        alive = {"p1": True, "p3": False}
        st = teamlib.wake_stats(rows, now, lambda r: alive.get(r["pane"]))
        self.assertEqual(st["today"], 3)  # w1、w4、w5（w2 失敗、w3 昨天）
        self.assertEqual(sorted(r["wid"] for r in st["live"]), ["w1", "w4"])
        self.assertEqual(st["last_wake"]["x--a"], now - timedelta(hours=1))
        self.assertNotIn("x--b", st["last_wake"])
        self.assertEqual(st["sends"], 1)
        alive["p1"] = None  # 查不到存活：保守算活
        self.assertIn("w1", [r["wid"] for r in teamlib.wake_stats(rows, now, lambda r: alive.get(r["pane"]))["live"]])

    def test_match_order(self):
        cards = [
            scoped(self.state, "web--a", tickets=["#12"]),
            scoped(self.state, "web--b", features=["請假申請"]),
            scoped(self.state, "web--c", paths=["src/Leave/**"]),
            scoped(self.state, "web--d", keywords=["加班"]),
        ]
        m = teamlib.match_cards
        self.assertEqual(m(cards, ticket="#12"), [{"id": "web--a", "by": "ticket"}])
        self.assertEqual(m(cards, text="處理 #12 的事"), [{"id": "web--a", "by": "ticket"}])
        self.assertEqual(m(cards, text="處理 #123 的事"), [])
        self.assertEqual(m(cards, text="請假申請要加欄位，順便看加班"), [{"id": "web--b", "by": "feature"}])
        self.assertEqual(m(cards, feature="請假申請"), [{"id": "web--b", "by": "feature"}])
        self.assertEqual(m(cards, paths=["src/Leave/x.cs"]), [{"id": "web--c", "by": "path"}])
        self.assertEqual(m(cards, paths=["/r/web/src/Leave/x.cs"]), [{"id": "web--c", "by": "path"}])
        self.assertEqual(m(cards, paths=["src\\Leave\\x.cs"]), [{"id": "web--c", "by": "path"}])
        self.assertEqual(m(cards, paths=["/r/other/src/Leave/x.cs"]), [])
        self.assertEqual(m(cards, text="加班單"), [{"id": "web--d", "by": "keyword"}])
        cards.append(scoped(self.state, "web--e", keywords=["加班"]))
        self.assertEqual([x["id"] for x in m(cards, text="加班單")], ["web--d", "web--e"])
        cards[3]["status"] = "done"
        self.assertEqual(m(cards, text="加班單"), [{"id": "web--e", "by": "keyword"}])
        self.assertEqual(m(cards), [])

    def test_trusted(self):
        home = self.base / "home"
        proj = self.base / "work" / "web"
        proj.mkdir(parents=True)
        home.mkdir()
        env = {"HOME": str(home), "USERPROFILE": str(home)}
        self.assertFalse(teamlib.trusted(proj, env))
        (home / ".claude.json").write_text(json.dumps({"projects": {
            (self.base / "work").as_posix(): {"hasTrustDialogAccepted": True}}}), encoding="utf-8")
        self.assertTrue(teamlib.trusted(proj, env))
        (home / ".claude.json").write_text("{bad", encoding="utf-8")
        self.assertFalse(teamlib.trusted(proj, env))

    def test_quota_blocked(self):
        env = {"XDG_STATE_HOME": str(self.base / "xdg")}
        self.assertIsNone(teamlib.quota_blocked("claude", NOW, env))
        f = self.base / "xdg" / "agent-dispatch" / "state.json"
        f.parent.mkdir(parents=True)
        until = NOW + timedelta(hours=1)
        f.write_text(json.dumps({"blocks": {"claude": {"until": int(until.timestamp() * 1000)}}}),
                     encoding="utf-8")
        self.assertEqual(teamlib.quota_blocked("claude", NOW, env), iso(until))
        self.assertIsNone(teamlib.quota_blocked("claude", NOW + timedelta(hours=2), env))
        self.assertIsNone(teamlib.quota_blocked("codex", NOW, env))

    def test_wake_model(self):
        routing = HERE.parents[1] / "agent-dispatch" / "references" / "routing.json"
        self.assertEqual(teamlib.wake_model(routing), ("sonnet", "medium"))
        fake = self.base / "routing.json"
        fake.write_text(json.dumps({"types": {"implement": "standard"},
                                    "tiers": {"standard": [{"cli": "codex", "model": "x", "effort": "m"}]}}),
                        encoding="utf-8")
        with self.assertRaises(teamlib.TeamError) as cm:
            teamlib.wake_model(fake)
        self.assertEqual(cm.exception.kind, "corrupt")

    def test_own_depth(self):
        self.assertEqual(teamlib.own_depth({}), 0)
        self.assertEqual(teamlib.own_depth({"AGENT_TEAM_DEPTH": "2"}), 2)
        with self.assertRaises(teamlib.TeamError) as cm:
            teamlib.own_depth({"AGENT_TEAM_DEPTH": "x"})
        self.assertEqual(cm.exception.kind, "usage")


FAKE_MUX = r'''
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_MUX_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args, ensure_ascii=False) + "\n")
cmd = args[0]
if cmd == "env":
    b = os.environ.get("FAKE_BACKEND", "hc")
    if b == "broken":
        print(json.dumps({"error": "core_not_running", "hint": "x"})); sys.exit(3)
    print(json.dumps({"backend": b, "self": None, "window": True}))
elif cmd == "alive":
    print(json.dumps({"alive": os.environ.get("FAKE_ALIVE", "0") == "1"}))
elif cmd == "session":
    print(json.dumps({"session": os.environ.get("FAKE_SESSION", "W") or None}))
elif cmd == "spawn":
    if os.environ.get("TAKEN_NAME") == args[args.index("--name")+1]:
        print(json.dumps({"error": "name_taken"})); sys.exit(1)
    if os.environ.get("FAKE_SPAWN_FAIL"):
        print(json.dumps({"error": "spawn_failed", "hint": "cwd 不存在"})); sys.exit(1)
    print(json.dumps({"id": "t9", "visible": True}))
elif cmd == "send":
    print(json.dumps({"status": os.environ.get("FAKE_SEND_STATUS", "working"), "raw": None}))
'''


class TeamM2Base(CliBase):
    """M2 CLI 測試：假 mux（記錄 argv）、隔離 agent-dispatch 狀態檔、信任設定。"""

    def setUp(self):
        super().setUp()
        self.mux = self.base / "fake_mux_full.py"
        self.mux.write_text(FAKE_MUX, encoding="utf-8")
        self.log = self.base / "mux.log"

    def env(self, sid, **extra):
        e = super().env(sid)
        e.update(TEAM_MUX=str(self.mux), FAKE_MUX_LOG=str(self.log),
                 XDG_STATE_HOME=str(self.base / "xdg"),
                 AGENT_DISPATCH_UNATTENDED="1")  # 上限測試模擬自動來源；在場主 session 的案例自己清掉
        for k in ("AGENT_TEAM_DEPTH", "MUX_BACKEND"):
            e.pop(k, None)
        e.update(extra)
        return e

    def trust(self, *paths):
        (self.home / ".claude.json").write_text(json.dumps({"projects": {
            Path(p).as_posix(): {"hasTrustDialogAccepted": True} for p in paths}}), encoding="utf-8")

    def mux_calls(self, cmd=None):
        if not self.log.exists():
            return []
        rows = [json.loads(l) for l in self.log.read_text(encoding="utf-8").splitlines() if l.strip()]
        return [r for r in rows if cmd is None or r[0] == cmd]

    def ledger(self):
        return teamlib.ledger_read(self.state, NOW - timedelta(days=3650))

    def add_ledger(self, *rows):
        for r in rows:
            teamlib.ledger_append(self.state, r, now=r.pop("_at", None) or datetime.now(timezone.utc))

    def vacant(self, slug="leave", **kw):
        args = ["card", "new", "--slug", slug, "--title", "假勤", "--vacant"]
        for k, v in kw.items():
            args += [f"--{k}", *v]
        return self.j("A", *args)["id"]


class RouteTest(TeamM2Base):
    def test_route_self_send_none_new(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "假勤", "--keywords", "加班",
               "--name", "web-A")
        r = self.j("A", "route", "--text", "加班單要改")
        self.assertEqual((r["action"], r["card"]), ("self", "web--leave"))
        r = self.j("B", "route", "--text", "加班單要改")
        self.assertEqual(r["action"], "send")
        self.assertEqual((r["send_to"], r["via"]), ("web-A", "sendmessage"))
        self.assertEqual(r["matches"][0]["by"], "keyword")
        self.assertEqual(self.j("B", "route", "--text", "無關的事")["action"], "none")
        self.assertEqual(self.j("B", "route", "--text", "無關的事", "--long")["action"], "new")
        other = self.mkrepo("api")
        self.assertEqual(self.j("B", "route", "--text", "無關", "--repo", str(other))["action"], "new")
        self.assertEqual(self.j("B", "route", "--text", "無關", "--repo", str(self.repo))["action"], "none")
        self.assertEqual(self.ledger(), [])  # route 唯讀

    def test_route_send_without_name_or_pane(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t", "--keywords", "加班")
        r = self.j("B", "route", "--text", "加班")
        self.assertEqual((r["action"], r["via"]), ("send", "inbox"))
        self.assertNotIn("send_to", r)
        self.j("C", "card", "new", "--slug", "pay", "--title", "t", "--keywords", "薪資", "--cli", "codex",
               HC_TERMINAL_ID="t1")
        r = self.j("B", "route", "--text", "薪資")
        self.assertEqual((r["action"], r["via"], r["pane"]), ("send", "mux", {"mux": "hc", "id": "t1"}))

    def test_route_vacant_wake_and_limits(self):
        cid = self.vacant(keywords=["加班"])
        route = lambda **env: self.j("B", "route", "--text", "加班", **env)
        r = route()
        self.assertEqual((r["action"], r["reason"][:0]), ("untrusted", ""))
        self.assertIn("👉", r["reason"])
        self.trust(self.repo)
        self.assertEqual(route()["action"], "wake")
        for env, kind in (({"FAKE_BACKEND": "none"}, "no_mux"), ({"FAKE_BACKEND": "broken"}, "no_mux"),
                          ({"AGENT_TEAM_DEPTH": "2"}, "depth")):
            with self.subTest(kind=kind):
                r = route(**env)
                self.assertEqual((r["action"], r["limit"]), ("limit", kind))
        f = self.base / "xdg" / "agent-dispatch" / "state.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"blocks": {"claude": {"until": int(time.time() * 1000) + 3600_000}}}),
                     encoding="utf-8")
        self.assertEqual(route()["limit"], "quota")
        f.unlink()
        now = datetime.now(timezone.utc)
        for i in range(3):
            self.add_ledger({"action": "wake", "wid": f"p{i}", "to": f"web--o{i}", "_at": now - timedelta(hours=2)},
                            {"action": "spawned", "wid": f"p{i}", "pane": f"x{i}", "mux": "hc",
                             "_at": now - timedelta(hours=2)})
        self.assertEqual(route(FAKE_ALIVE="1")["limit"], "panes")
        self.assertEqual(route(FAKE_ALIVE="0")["action"], "wake")  # pane 都關了
        (self.state / "limits.json").write_text('{"max_wakes_per_day": 3}', encoding="utf-8")
        if (now - timedelta(hours=2)).astimezone().date() == now.astimezone().date():
            self.assertEqual(route(FAKE_ALIVE="0")["limit"], "daily")
        (self.state / "limits.json").write_text('{"max_live_panes": 1}', encoding="utf-8")
        self.add_ledger({"action": "wake", "wid": "c1", "to": cid, "_at": now - timedelta(minutes=30)},
                        {"action": "spawned", "wid": "c1", "pane": "y", "mux": "hc", "_at": now - timedelta(minutes=30)})
        self.assertEqual(route(FAKE_ALIVE="1")["limit"], "panes")
        self.assertEqual(route(FAKE_ALIVE="0")["limit"], "cooldown")
        (self.state / "limits.json").write_text('{"max_live_panes": "1"}', encoding="utf-8")
        self.assertEqual(self.j("B", "route", "--text", "加班", code=1)["error"], "corrupt")

    def test_route_paths_scoped_to_repo(self):
        api = self.mkrepo("api")
        self.j("A", "card", "new", "--slug", "web", "--title", "t", "--paths", "src/**", "--name", "A")
        self.j("C", "card", "new", "--slug", "api", "--title", "t", "--paths", "src/**", "--repo", str(api))
        r = self.j("B", "route", "--paths", "src/app.ts")
        self.assertEqual([m["id"] for m in r["matches"]], ["web--web"])
        r = self.j("B", "route", "--paths", "src/app.ts", cwd=api)
        self.assertEqual([m["id"] for m in r["matches"]], ["api--api"])
        wt = self.base / "web-feat"
        git(self.repo, "worktree", "add", "-q", "-b", "feat", str(wt))
        r = self.j("B", "route", "--paths", str(wt / "src" / "app.ts"), cwd=wt)
        self.assertEqual([m["id"] for m in r["matches"]], ["web--web"])
        r = self.j("B", "route", "--paths", "src/app.ts", cwd=wt)
        self.assertEqual([m["id"] for m in r["matches"]], ["web--web"])

    def test_route_ambiguous(self):
        self.j("A", "card", "new", "--slug", "a", "--title", "t", "--keywords", "加班", "--name", "A")
        self.j("C", "card", "new", "--slug", "b", "--title", "t", "--keywords", "加班", "--name", "C")
        r = self.j("B", "route", "--text", "加班")
        self.assertTrue(r["ambiguous"])
        self.assertEqual([(m["id"], m["action"]) for m in r["matches"]], [("web--a", "send"), ("web--b", "send")])
        r = self.j("B", "route", "--card", "web--b")
        self.assertEqual((r["card"], r["send_to"]), ("web--b", "C"))
        self.assertNotIn("ambiguous", r)
        self.assertEqual(self.j("B", "route", "--card", "web--zz", code=5)["error"], "not_found")

    def test_attended_main_session_exempt_daily_and_cooldown(self):
        cid = self.vacant(keywords=["加班"])
        self.trust(self.repo)
        (self.state / "limits.json").write_text('{"max_wakes_per_day": 1}', encoding="utf-8")
        now = datetime.now(timezone.utc)
        self.add_ledger({"action": "wake", "wid": "c1", "to": cid, "_at": now},
                        {"action": "wake_failed", "wid": "zz", "_at": now})
        (self.state / "wake").mkdir(exist_ok=True)
        (self.state / "wake" / "c1.done").write_text("ok", encoding="utf-8")  # 上次的接手人已收尾
        attended = {"AGENT_DISPATCH_UNATTENDED": ""}
        route = lambda **env: self.j("B", "route", "--text", "加班", **env)
        self.assertEqual(route(**attended)["action"], "wake")
        # worker、派工出來的 session、沒有 agent session 身分（PR 盯場服務）照舊受限
        for env in ({}, {**attended, "AGENT_TEAM_DEPTH": "1"}, {**attended, "AGENT_DISPATCH_RESULT": "r.md"},
                    {**attended, "CLAUDE_CODE_SESSION_ID": ""}):
            with self.subTest(env=env):
                self.assertEqual(route(**env).get("limit"), "daily")
        # pane 上限不豁免
        (self.state / "limits.json").write_text('{"max_live_panes": 0}', encoding="utf-8")
        self.assertEqual(route(**attended)["limit"], "panes")

    def test_attended_wake_not_counted(self):
        cid = self.vacant()
        self.trust(self.repo)
        self.assertEqual(self.j("B", "wake", cid, AGENT_DISPATCH_UNATTENDED="")["action"], "wake")
        self.assertEqual(self.j("B", "board", "--json")["quota"]["wakes"], 0)

    def test_wait_service_wake_and_unattended_flight_not_exempt(self):
        self.vacant(keywords=["加班"])
        self.trust(self.repo)
        (self.state / "limits.json").write_text('{"max_wakes_per_day": 0}', encoding="utf-8")
        tower = TEAM.parents[2] / "tower" / "scripts" / "tower.py"
        subprocess.run([sys.executable, str(tower), "takeoff", "--goal", "g", "--paths", "a.py",
                        "--mode", "unattended", "--session", "before-clear"], cwd=self.repo, check=True,
                       capture_output=True)  # /clear 後 session id 換了，航班還是舊的
        r = self.j("B", "route", "--text", "加班", AGENT_DISPATCH_UNATTENDED="")
        self.assertEqual(r["limit"], "daily")

    def test_wait_service_wake_not_exempt(self):
        cid = self.vacant()
        self.trust(self.repo)
        (self.state / "limits.json").write_text('{"max_wakes_per_day": 0}', encoding="utf-8")
        job = {"card": cid, "phase": "dispatch", "attempt": "a1", "created": self.ago(minutes=1)}
        (self.state / "waits.json").write_text(json.dumps(
            {"jobs": {"k": job}, "events": [], "outbox": {}, "heartbeat": None}), encoding="utf-8")
        r = self.j("B", "wake", cid, "--wait-key", "k", "--attempt", "a1", AGENT_DISPATCH_UNATTENDED="")
        self.assertEqual(r["limit"], "daily")

    def test_attended_no_second_worker_while_first_starting(self):
        cid = self.vacant()
        self.trust(self.repo)
        attended = {"AGENT_DISPATCH_UNATTENDED": "", "FAKE_ALIVE": "1"}
        self.assertEqual(self.j("B", "deliver", cid, "--text", "一", **attended)["action"], "wake")
        r = self.j("B", "deliver", cid, "--text", "二", **attended)
        self.assertEqual((r["action"], r["limit"]), ("limit", "starting"))
        self.assertEqual(len(self.mux_calls("spawn")), 1)
        self.j("W", "card", "claim", cid)
        self.j("W", "card", "release", cid)  # 認領過又釋放、收尾訊號檔還沒寫：不算啟動中
        later = iso(datetime.now(timezone.utc) + timedelta(seconds=2))  # 時間戳到秒：避免和喚醒落在同一秒
        self.set_card(cid, previous=dict(self.card(cid)["previous"], since=later))
        self.assertEqual(self.j("B", "route", "--card", cid, **attended)["action"], "wake")
        self.set_card(cid, previous=None)
        wid = next(r["wid"] for r in self.ledger() if r["action"] == "wake")
        (self.state / "wake" / f"{wid}.done").write_text("ok", encoding="utf-8")  # 接手人收尾了
        self.assertEqual(self.j("B", "deliver", cid, "--text", "三", **attended)["action"], "wake")

    def test_unknown_alive_counted_and_reported(self):
        self.vacant(keywords=["加班"])
        self.trust(self.repo)
        (self.state / "limits.json").write_text('{"max_live_panes": 1}', encoding="utf-8")
        now = datetime.now(timezone.utc)
        self.add_ledger({"action": "wake", "wid": "u1", "to": "web--o", "_at": now},
                        {"action": "spawned", "wid": "u1", "pane": "x", "mux": "herdr", "_at": now})
        r = self.j("B", "route", "--text", "加班")  # 不在 herdr 裡查 herdr 的 pane：查不到
        self.assertEqual(r["limit"], "panes")
        self.assertIn("1 個查不到狀態", r["reason"])
        self.assertIn("查不到 1", self.team("B", "board"))

    def test_unclaimed_vacant_card_writable(self):
        cid = self.vacant()
        self.j("A", "card", "update", cid, "--section", "職責", "--text", "管假勤")
        self.assertIn("管假勤", self.card(cid)["body"])
        self.assertEqual(self.j("A", "card", "update", cid, "--status", "blocked", code=3)["error"], "not_holder")
        self.j("C", "card", "update", cid, "--section", "收件匣", "--text", "- [x] 勾掉", code=3)
        self.j("C", "card", "update", cid, "--section", "職責", "--text", " ## 收件匣", code=2)
        self.j("C", "card", "update", cid, "--section", "職責", "--text", "x\r## 收件匣", code=2)
        self.j("B", "card", "claim", cid)
        self.j("B", "card", "release", cid)  # 有人持有過就照舊只有持有者能寫
        out = self.j("A", "card", "update", cid, "--section", "職責", "--text", "x", code=3)
        self.assertEqual(out["error"], "not_holder")

    def test_new_vacant_parent_depth(self):
        self.vacant(parent=["web--a"])
        c = self.card("web--leave")
        self.assertEqual((c["holder"], c["status"], c["parent"], c["depth"]), (None, "vacant", "web--a", 0))
        self.assertEqual(teamlib.held_get(self.state, "A"), [])
        self.j("B", "card", "claim", "web--leave", AGENT_TEAM_DEPTH="1")
        self.assertEqual(self.card("web--leave")["depth"], 1)
        self.j("C", "card", "new", "--slug", "x", "--title", "t", AGENT_TEAM_DEPTH="2")
        self.assertEqual(self.card("web--x")["depth"], 2)


FAKE_ORCA = """
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_ORCA_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args, ensure_ascii=False) + "\\n")
def out(result=None, code=""):
    print(json.dumps({"ok": not code, "result": result, "error": {"code": code} if code else None}))
    sys.exit(1 if code else 0)
cmd = " ".join(args[:2])
if args[0] == "status":
    state = os.environ.get("FAKE_ORCA_STATE", "ready")
    out({"runtime": {"reachable": True, "state": state}})
if os.environ.get("FAKE_ORCA_FAIL") == cmd:
    out(code="boom")
if cmd == "repo list":
    out({"repos": [{"path": p} for p in json.loads(os.environ.get("FAKE_ORCA_REPOS", "[]"))]})
if cmd == "agent launch":
    out({"outcome": {"kind": "terminal", "handle": "term_new"}})
blocked = os.environ.get("FAKE_ORCA_BLOCKED")  # 停在對話框：實測 wait 回 timeout，只能看畫面
if cmd == "terminal wait":
    if blocked:
        out(code="timeout")
    out({"wait": {"satisfied": True}})
if cmd == "terminal read":
    dialog = ["────────", " Ask · 顏色", " ❯ 1. 藍色（推薦）", "   2. 紅色"]
    out({"terminal": {"source": "screen", "tail": dialog if blocked else ["────────", "❯ ", "────────"]}})
if cmd == "terminal show":
    show = os.environ.get("FAKE_ORCA_SHOW", "alive")
    if show in ("stale", "error"):
        out(code="terminal_handle_stale" if show == "stale" else "runtime_unavailable")
    out({"terminal": {"connected": show == "alive"}})
out({})
"""


class OrcaTest(TeamM2Base):
    """mux.py 回 none、Orca 在跑：改走 orca CLI。"""

    def setUp(self):
        super().setUp()
        self.orca = self.base / "fake_orca.py"
        self.orca.write_text(FAKE_ORCA, encoding="utf-8")
        self.orca_log = self.base / "orca.log"

    def env(self, sid, **extra):
        e = super().env(sid)
        e.update(TEAM_ORCA=str(self.orca), FAKE_ORCA_LOG=str(self.orca_log), FAKE_BACKEND="none")
        e.update(extra)
        return e

    def orca_calls(self, cmd=None):
        if not self.orca_log.exists():
            return []
        rows = [json.loads(l) for l in self.orca_log.read_text(encoding="utf-8").splitlines() if l.strip()]
        return [r for r in rows if cmd is None or " ".join(r[:2]) == cmd]

    def deliver(self, code=0, **env):
        return self.j("B", "deliver", "web--leave", "--text", "x", code=code, **env)

    def test_wake_registers_repo_and_launches(self):
        self.vacant()
        self.trust(self.repo)
        r = self.deliver()
        self.assertEqual((r["action"], r["pane"]), ("wake", "term_new"))
        self.assertTrue(r["prompt_sent"])
        self.assertEqual(r["repo_added"], self.repo.as_posix())
        self.assertIn("term_new", r["close"])
        add, = self.orca_calls("repo add")
        self.assertEqual(add[add.index("--path") + 1], self.repo.as_posix())
        launch, = self.orca_calls("agent launch")
        arg = lambda k: launch[launch.index(k) + 1]
        self.assertEqual((arg("--surface"), arg("--agent"), arg("--worktree")),
                         ("terminal", "claude", f"path:{self.repo.as_posix()}"))
        self.assertTrue(arg("--model") and arg("--effort"))
        self.assertIn("card claim web--leave", arg("--prompt"))
        rec = teamlib.pane_record({"AGENT_TEAM_DIR": str(self.state), "ORCA_TERMINAL_HANDLE": "term_new"})
        wid = self.ledger()[0]["wid"]
        self.assertEqual(rec, {"depth": 1, "done": str(self.state / "wake" / f"{wid}.done")})
        spawned = self.ledger()[-1]
        self.assertEqual((spawned["action"], spawned["pane"], spawned["mux"]), ("spawned", "term_new", "orca"))
        self.assertEqual(self.mux_calls("spawn"), [])

    def test_wake_stuck_at_dialog_reports_not_sent(self):
        self.vacant()
        self.trust(self.repo)
        r = self.deliver(FAKE_ORCA_BLOCKED="1", TEAM_ORCA_STARTUP="1")
        self.assertEqual((r["action"], r["pane"], r["prompt_sent"]), ("wake", "term_new", False))
        self.assertIn("term_new", r["hint"])
        self.assertEqual(self.ledger()[-1]["action"], "spawned")  # 分頁開了：算 pane 數、不重開

    def test_registered_repo_not_added(self):
        self.vacant()
        self.trust(self.repo)
        r = self.deliver(FAKE_ORCA_REPOS=json.dumps([str(self.repo)]))
        self.assertEqual(r["action"], "wake")
        self.assertNotIn("repo_added", r)
        self.assertEqual(self.orca_calls("repo add"), [])

    def test_deliver_and_wake_without_session_identity(self):
        # PR 盯場服務跑在一般終端：沒有 session id、沒有 pane，一樣要叫得醒空缺卡
        self.vacant()
        self.trust(self.repo)
        r = self.j("", "deliver", "web--leave", "--text", "x", "--from", "pr-bot--watch")
        self.assertEqual((r["action"], r["pane"], r["prompt_sent"]), ("wake", "term_new", True))
        self.assertIn("from pr-bot--watch", self.card("web--leave")["body"])
        cid = self.vacant("again")
        self.trust(self.repo)
        self.assertEqual(self.j("", "route", "--card", cid)["action"], "wake")
        self.assertEqual(self.j("", "wake", cid)["action"], "wake")
        # 要持卡的指令照舊要身分
        self.assertEqual(self.j("", "card", "claim", self.vacant("mine"), code=2)["error"], "usage")

    def test_orca_not_ready_degrades_to_inbox(self):
        self.vacant()
        self.trust(self.repo)
        r = self.deliver(FAKE_ORCA_STATE="graph_not_ready")
        self.assertEqual((r["action"], r["limit"]), ("limit", "no_mux"))
        self.assertEqual(self.orca_calls("agent launch"), [])

    def test_hc_backend_wins(self):
        self.vacant()
        self.trust(self.repo)
        r = self.deliver(FAKE_BACKEND="hc")
        self.assertEqual(r["action"], "wake")
        self.assertEqual(self.orca_calls(), [])
        self.assertEqual(len(self.mux_calls("spawn")), 1)

    def test_broken_mux_inside_herdr_does_not_use_orca(self):
        self.vacant()
        self.trust(self.repo)
        r = self.deliver(HC_TERMINAL_ID="t1")
        self.assertEqual(r["limit"], "no_mux")
        self.assertEqual(self.orca_calls(), [])

    def test_add_or_launch_failure(self):
        for step in ("repo add", "agent launch"):
            with self.subTest(step):
                cid = self.vacant(step.replace(" ", "-"))
                self.trust(self.repo)
                r = self.j("B", "deliver", cid, "--text", "x", code=1, FAKE_ORCA_FAIL=step)
                self.assertEqual(r["error"], "spawn_failed")
                self.assertIn("boom", r["hint"])
                self.assertEqual(self.ledger()[-1]["action"], "wake_failed")

    def test_holder_alive_states(self):
        self.vacant()
        holder = {"sid": "H", "name": "", "pane": "term_h", "mux": "orca", "cli": "claude"}
        for show, want in (("alive", "stale"), ("gone", "vacant"), ("stale", "vacant"), ("error", "stale")):
            with self.subTest(show):
                # 租約剛過期 1 分鐘：查得到不在才算空缺，查不到照 4 小時規則仍是 stale
                self.set_card("web--leave", status="active", holder=holder, lease_until=self.ago(minutes=1))
                rows = self.j("B", "roster", "--json", FAKE_ORCA_SHOW=show)
                self.assertEqual(rows[0]["state"], want)

    def test_claim_records_orca_pane_and_clear_resumes(self):
        self.vacant()
        self.j("A", "card", "claim", "web--leave", ORCA_TERMINAL_HANDLE="term_a")
        holder = self.card("web--leave")["holder"]
        self.assertEqual((holder["mux"], holder["pane"]), ("orca", "term_a"))
        hook = HERE.parents[2] / "hooks" / "team-context.py"
        subprocess.run([sys.executable, str(hook)], input=json.dumps(
            {"hook_event_name": "SessionStart", "source": "clear", "session_id": "A2",
             "cwd": str(self.repo)}).encode("utf-8"),
            env=self.env("A2", ORCA_TERMINAL_HANDLE="term_a"), capture_output=True, check=True)
        self.assertEqual(self.card("web--leave")["holder"]["sid"], "A2")

    def test_send_to_nameless_holder_uses_orca(self):
        self.vacant()
        self.set_card("web--leave", status="active", lease_until=iso(datetime.now(timezone.utc) + timedelta(hours=1)),
                      holder={"sid": "H", "name": "", "pane": "term_h", "mux": "orca", "cli": "codex"})
        r = self.deliver()
        self.assertEqual(r["via"], "mux")
        self.assertEqual(self.orca_calls("terminal send"), [])

        def run(**env):  # mux_send 是給呼叫端照跑的指令：停在對話框時它自己要擋下
            p = subprocess.run(r["mux_send"], env=self.env("B", **env), capture_output=True)
            return p.returncode, json.loads(p.stdout.decode("utf-8"))

        code, got = run(FAKE_ORCA_BLOCKED="1")
        self.assertEqual((code, got["sent"]), (1, False))
        self.assertEqual(self.orca_calls("terminal send"), [])
        code, got = run()
        self.assertEqual((code, got["sent"]), (0, True))
        send, = self.orca_calls("terminal send")
        self.assertIn("term_h", send)
        self.assertIn("--enter", send)


class DeliverWakeTest(TeamM2Base):
    def inbox(self, cid="web--leave"):
        return [l for l in teamlib.section_get(self.card(cid)["body"], "收件匣").split("\n") if l.strip()]

    def test_deliver_send_writes_inbox_ledger(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "假勤", "--name", "web-A")
        r = self.j("B", "deliver", "web--leave", "--text", "請假申請要加欄位")
        line = self.inbox()[0]
        self.assertRegex(line, r"^- \[ \] \d{4}-\d\d-\d\d \d\d:\d\d from 使用者：請假申請要加欄位$")
        self.assertEqual(teamlib.inbox_count(self.card("web--leave")["body"]), 1)
        self.assertEqual((r["action"], r["send_to"]), ("send", "web-A"))
        self.assertIn(str(teamlib.card_path(self.state, "web--leave")), r["message"])
        r = self.j("B", "deliver", "web--leave", "--text", "句號結尾。")
        self.assertIn("句號結尾，詳見卡", r["message"])
        self.assertIn("web--leave", r["notify"])
        last = self.ledger()[-1]
        self.assertEqual((last["action"], last["to"], last["via"], last["from"]),
                         ("send", "web--leave", "sendmessage", ""))
        self.assertTrue((self.state / "limits.json").exists())
        # 來源卡：自己在本 repo 持有的卡
        self.j("B", "card", "new", "--slug", "mine", "--title", "t")
        self.j("B", "deliver", "web--leave", "--text", "第三件")
        self.assertIn("from web--mine：第三件", self.inbox()[-1])
        self.assertEqual(self.ledger()[-1]["from"], "web--mine")

    def test_holder_rewrite_keeps_new_inbox_items(self):
        # 持有者整節改寫收件匣（打勾）時，讀卡之後別人 deliver 進來的未勾事項不能被蓋掉
        self.j("A", "card", "new", "--slug", "leave", "--title", "t")
        self.j("B", "deliver", "web--leave", "--text", "事項X")
        x = self.inbox()[0]
        self.j("C", "deliver", "web--leave", "--text", "事項Y")
        self.j("A", "card", "update", "web--leave", "--section", "收件匣", "--text", x.replace("- [ ]", "- [x]", 1))
        got = self.inbox()
        self.assertEqual(got[0], x.replace("- [ ]", "- [x]", 1))
        self.assertEqual(len(got), 2)
        self.assertTrue(got[1].startswith("- [ ] ") and got[1].endswith("：事項Y"))
        # 打勾或刪掉都算處理過：明寫成 [x] 的不會被補回成未勾
        self.j("A", "card", "update", "web--leave", "--section", "收件匣", "--text",
               "\n".join(l.replace("- [ ]", "- [x]", 1) for l in got))
        self.assertEqual(teamlib.inbox_count(self.card("web--leave")["body"]), 0)

    def test_deliver_text_newline_and_heading(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t")
        self.j("B", "deliver", "web--leave", "--text", "第一行\n第二行")
        self.assertTrue(self.inbox()[0].endswith("：第一行 第二行"))
        self.assertEqual(self.j("B", "deliver", "web--leave", "--text", "x\n## 偷改", code=2)["error"], "usage")
        self.assertEqual(len(self.inbox()), 1)

    def test_deliver_mux_send_for_other_cli(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t", "--cli", "codex", HC_TERMINAL_ID="t1")
        r = self.j("B", "deliver", "web--leave", "--text", "看一下")
        self.assertEqual(r["mux_send"][2:5], ["send", "t1", "--text"])
        self.assertIn("收件匣有新事項", r["mux_send"][5])

    def test_deliver_done_card_refused(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t")
        self.j("A", "card", "release", "web--leave", "--done")
        self.assertEqual(self.j("B", "deliver", "web--leave", "--text", "x", code=3)["error"], "done")
        self.assertEqual(self.inbox(), [])

    def test_deliver_wake_spawns(self):
        self.j("A", "card", "new", "--slug", "src", "--title", "來源", "--name", "web-A")
        self.vacant()
        self.trust(self.repo)
        r = self.j("A", "deliver", "web--leave", "--text", "請處理")
        self.assertEqual((r["action"], r["pane"], r["prompt_sent"]), ("wake", "t9", True))
        self.assertIn("web--leave", r["notify"])
        spawn, = self.mux_calls("spawn")
        joined = " ".join(spawn)
        for part in ("--name web--leave", "--kind claude", f"--cwd {self.repo.as_posix()}",
                     "AGENT_TEAM_DEPTH=1", "AGENT_DISPATCH_UNATTENDED=1", "AGENT_DISPATCH_INTERACTIVE=1",
                     f"AGENT_TEAM_DIR={self.state}",
                     "-- --model sonnet --effort medium"):
            self.assertIn(part, joined)
        send, = self.mux_calls("send")
        self.assertEqual(send[:3], ["send", "t9", "--text"])
        self.assertIn("card claim web--leave", send[3])
        self.assertIn(str(teamlib.card_path(self.state, "web--leave")), send[3])
        self.assertIn("web-A", send[3])
        self.assertIn("公開 repo", send[3])
        self.assertIn("tower", send[3])
        acts = [(e["action"], e.get("wid")) for e in self.ledger()]
        self.assertEqual([a for a, _ in acts], ["wake", "spawned"])
        self.assertEqual(acts[0][1], acts[1][1])
        c = self.card("web--leave")
        self.assertEqual((c["depth"], c["parent"]), (1, "web--src"))

    def test_wake_result_file_arms_stop_guard(self):
        self.vacant()
        self.trust(self.repo)
        self.j("B", "deliver", "web--leave", "--text", "x")
        spawn, = self.mux_calls("spawn")
        env = dict(spawn[i + 1].split("=", 1) for i, v in enumerate(spawn) if v == "--env")
        result = Path(env["AGENT_DISPATCH_RESULT"])
        wid = self.ledger()[0]["wid"]
        self.assertEqual(result, self.state / "wake" / f"{wid}.done")
        self.assertFalse(result.exists())
        self.assertTrue(result.parent.is_dir())
        send, = self.mux_calls("send")
        self.assertIn(str(result), send[3])
        guard = HERE.parents[2] / "hooks" / "dispatch-stop-guard.py"

        def stop():
            return subprocess.run([sys.executable, str(guard)], input=b"{}", env=dict(self.env("W"), **env),
                                  capture_output=True, check=True).stdout.decode("utf-8")

        self.assertEqual(json.loads(stop())["decision"], "block")
        result.write_text("done", encoding="utf-8")
        self.assertEqual(stop(), "")

    def test_do_wake_rechecked_send(self):
        # deliver 判成 wake 之後、do_wake 拿到鎖之前卡被認領：行為要和一般 send 一樣
        self.j("A", "card", "new", "--slug", "leave", "--title", "t", "--cli", "codex", HC_TERMINAL_ID="t1")
        import team
        who = {"sid": "B", "name": "", "pane": "", "mux": "", "cli": "claude"}
        with mock.patch.dict(os.environ, self.env("B"), clear=True):
            r = team.do_wake(self.state, "web--leave", who, datetime.now(timezone.utc), "web--src", "看一下。")
        self.assertEqual((r["action"], r["card"], r["via"]), ("send", "web--leave", "mux"))
        self.assertEqual(r["message"],
                         f"收件匣有新事項：看一下，詳見卡 {teamlib.card_path(self.state, 'web--leave')}")
        self.assertEqual(r["notify"], "已派卡 web--leave 處理：看一下。")
        self.assertEqual(r["mux_send"][2:], ["send", "t1", "--text", r["message"]])
        last = self.ledger()[-1]
        self.assertEqual((last["action"], last["from"], last["to"], last["via"], last["text"]),
                         ("send", "web--src", "web--leave", "mux", "看一下。"))
        self.assertEqual(self.mux_calls("spawn"), [])

    def test_wake_cmd_on_held_card_sends(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t", "--name", "web-A")
        r = self.j("B", "wake", "web--leave")
        self.assertEqual((r["action"], r["send_to"]), ("send", "web-A"))
        self.assertTrue(r["message"].startswith("收件匣有待處理事項，詳見卡 "))
        self.assertIn("web--leave", r["notify"])
        self.assertEqual(self.ledger()[-1]["action"], "send")

    def test_finished_pane_does_not_block_next_wake(self):
        self.vacant()
        self.trust(self.repo)
        result = self.j("B", "wake", "web--leave", TAKEN_NAME="web--leave")
        self.assertTrue(result["prompt_sent"])
        spawn, = self.mux_calls("spawn")
        self.assertEqual(spawn[spawn.index("--name") + 1], "web--leave-" + self.ledger()[0]["wid"])
        self.assertEqual(len(self.mux_calls("send")), 1)
        self.assertFalse(self.mux_calls("close"))

    def test_wake_long_id_pane_name(self):
        self.vacant(slug="a-very-long-slug-name-for-pane-test")
        self.trust(self.repo)
        self.j("B", "deliver", "web--a-very-long-slug-name-for-pane-test", "--text", "x")
        spawn, = self.mux_calls("spawn")
        name = spawn[spawn.index("--name") + 1]
        self.assertLessEqual(len(name), 32)
        self.assertRegex(name, r"^[a-z0-9][a-z0-9_-]*[a-z0-9]$")

    def test_wake_spawn_failed(self):
        self.vacant()
        self.trust(self.repo)
        r = self.j("B", "deliver", "web--leave", "--text", "x", code=1, FAKE_SPAWN_FAIL="1")
        self.assertEqual(r["error"], "spawn_failed")
        self.assertIn("cwd 不存在", r["hint"])
        self.assertEqual([e["action"] for e in self.ledger()], ["wake", "wake_failed"])
        self.assertEqual(len(self.inbox()), 1)
        self.assertEqual(self.j("B", "route", "--card", "web--leave")["action"], "wake")

    def test_wake_prompt_blocked(self):
        self.vacant()
        self.trust(self.repo)
        r = self.j("B", "deliver", "web--leave", "--text", "x", FAKE_SEND_STATUS="blocked")
        self.assertFalse(r["prompt_sent"])
        self.assertIn("mux.py read", r["hint"])

    def test_wake_twice_cooldown(self):
        self.vacant()
        self.trust(self.repo)
        self.assertEqual(self.j("B", "deliver", "web--leave", "--text", "一")["action"], "wake")
        r = self.j("C", "deliver", "web--leave", "--text", "二")
        self.assertEqual((r["action"], r["limit"]), ("limit", "cooldown"))
        self.assertEqual(len(self.mux_calls("spawn")), 1)
        self.assertEqual(len(self.inbox()), 2)
        self.assertEqual(self.ledger()[-1]["action"], "queued")

    def test_limit_panes_one(self):
        self.vacant("a")
        self.vacant("b")
        self.trust(self.repo)
        self.state.joinpath("limits.json").write_text('{"max_live_panes": 1}', encoding="utf-8")
        self.assertEqual(self.j("B", "deliver", "web--a", "--text", "x", FAKE_ALIVE="1")["action"], "wake")
        r = self.j("B", "deliver", "web--b", "--text", "y", FAKE_ALIVE="1")
        self.assertEqual((r["action"], r["limit"]), ("limit", "panes"))
        self.assertEqual(self.ledger()[-1]["limit"], "panes")
        self.assertEqual(len(self.inbox("web--b")), 1)

    def test_depth_two_cannot_wake(self):
        self.vacant()
        self.trust(self.repo)
        r = self.j("B", "deliver", "web--leave", "--text", "x", AGENT_TEAM_DEPTH="2")
        self.assertEqual(r["limit"], "depth")
        self.assertEqual(self.mux_calls("spawn"), [])

    def test_no_wake_flag_and_wake_cmd(self):
        self.vacant()
        self.trust(self.repo)
        r = self.j("B", "deliver", "web--leave", "--text", "x", "--no-wake")
        self.assertEqual((r["card"], r["action"], r["limit"]), ("web--leave", "limit", "no_wake"))
        self.assertIn("收件匣", r["reason"])
        self.assertEqual(self.mux_calls("spawn"), [])
        self.assertEqual([(e["action"], e["to"], e["limit"]) for e in self.ledger()],
                         [("queued", "web--leave", "no_wake")])
        self.assertEqual(len(self.inbox()), 1)
        self.assertEqual(self.j("B", "wake", "web--leave")["pane"], "t9")

    def test_no_mux_degrades(self):
        self.vacant()
        self.trust(self.repo)
        r = self.j("B", "deliver", "web--leave", "--text", "x", FAKE_BACKEND="none")
        self.assertEqual((r["action"], r["limit"]), ("limit", "no_mux"))
        hook = HERE.parents[2] / "hooks" / "team-context.py"
        p = subprocess.run([sys.executable, str(hook)], input=json.dumps(
            {"hook_event_name": "SessionStart", "source": "startup", "session_id": "Z",
             "cwd": str(self.repo)}).encode("utf-8"), env=self.env("Z"), capture_output=True)
        self.assertIn("收件匣 1 件", p.stdout.decode("utf-8"))

    def finished_worker(self, human_after=False, done=True, release=True):
        """喚醒的 worker 在 pane t9：寫了收尾訊號檔、卡已結案。"""
        self.vacant()
        self.add_ledger({"action": "wake", "wid": "w1", "to": "web--leave"},
                        {"action": "spawned", "wid": "w1", "pane": "t9", "mux": "hc"})
        holder = {"sid": "W", "pane": "t9", "mux": "hc", "cli": "claude"}
        if release:
            self.set_card("web--leave", status="done", holder=None, previous=holder)
        else:
            self.set_card("web--leave", status="blocked", holder=holder, lease_until=self.ago(minutes=-20))
        if done:
            (self.state / "wake").mkdir(parents=True, exist_ok=True)
            (self.state / "wake" / "w1.done").write_text("完成", encoding="utf-8")

        def msg(kind, when):
            return json.dumps({"type": "user", "origin": {"kind": kind}, "message": {"content": "x"},
                               "timestamp": when.strftime("%Y-%m-%dT%H:%M:%S.000Z")})
        now = datetime.now(timezone.utc)
        later = now + timedelta(minutes=5)
        rows = [msg("human", now - timedelta(minutes=5)), msg("peer", later), msg("task-notification", later)]
        if human_after:
            rows.append(msg("human", later))
        log = self.home / ".claude" / "projects" / "p" / "W.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("\n".join(rows) + "\n", encoding="utf-8")

    def closable(self):
        return [p["pane"] for p in self.j("A", "board", "--json", FAKE_ALIVE="1")["closable"]]

    def test_finished_worker_pane_is_closable(self):
        self.finished_worker()
        self.assertEqual(self.closable(), ["t9"])
        self.assertIn("可關的 pane", self.team("A", "board", FAKE_ALIVE="1"))

    def test_pane_user_talked_to_is_not_closable(self):
        self.finished_worker(human_after=True)
        self.assertEqual(self.closable(), [])

    def test_pane_without_done_signal_is_not_closable(self):
        self.finished_worker(done=False)
        self.assertEqual(self.closable(), [])

    def test_pane_still_holding_card_is_not_closable(self):
        self.finished_worker(release=False)
        self.assertEqual(self.closable(), [])

    def test_pane_holding_another_card_is_not_closable(self):
        self.finished_worker()
        self.vacant("billing")
        self.set_card("web--billing", status="active", lease_until=self.ago(minutes=-20),
                      holder={"sid": "W", "pane": "t9", "mux": "hc", "cli": "claude"})
        self.assertEqual(self.closable(), [])

    def test_pane_with_new_or_unknown_session_is_not_closable(self):
        self.finished_worker()  # /clear 後使用者在新 session 談話，舊 transcript 看不到
        for sid in ("NEW", ""):
            out = self.j("A", "board", "--json", FAKE_ALIVE="1", FAKE_SESSION=sid)
            self.assertEqual(out["closable"], [], sid)

    def test_pane_with_unreadable_transcript_is_not_closable(self):
        self.finished_worker()
        log = self.home / ".claude" / "projects" / "p" / "W.jsonl"
        for text in (log.read_text(encoding="utf-8") + '{"type": "user", "orig', ""):
            log.write_text(text, encoding="utf-8")
            self.assertEqual(self.closable(), [], text[-20:])

    def test_panes_limit_lists_closable(self):
        self.finished_worker()
        self.vacant("billing")
        self.trust(self.repo)
        teamlib.ensure_limits_file(self.state)
        limits = self.state / "limits.json"
        limits.write_text(json.dumps(dict(json.loads(limits.read_text()), max_live_panes=1)))
        r = self.j("B", "deliver", "web--billing", "--text", "x", FAKE_ALIVE="1")
        self.assertEqual(r["limit"], "panes")
        self.assertEqual([p["pane"] for p in r["closable"]], ["t9"])

    def test_board_quota_line(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t")
        now = datetime.now(timezone.utc)
        at = max(now - timedelta(minutes=10), now.astimezone().replace(hour=0, minute=0, second=1))
        self.add_ledger({"action": "wake", "wid": "a", "to": "web--x", "_at": at},
                        {"action": "spawned", "wid": "a", "pane": "p1", "mux": "hc", "_at": at},
                        {"action": "wake", "wid": "b", "to": "web--y", "_at": at},
                        {"action": "spawned", "wid": "b", "pane": "p2", "mux": "hc", "_at": at},
                        *({"action": "send", "to": "web--leave", "_at": at} for _ in range(3)),
                        {"action": "queued", "to": "web--leave", "limit": "panes", "_at": at})
        fake = self.base / "alive_one.py"
        fake.write_text("import json,sys\nprint(json.dumps({'alive': sys.argv[2] == 'p1'}))", encoding="utf-8")
        last = self.team("B", "board", TEAM_MUX=str(fake)).rstrip("\n").splitlines()[-1]
        self.assertEqual(last, "今日派工：wake 2/8、活著的團隊 pane 1/3、send 3、排隊 1")
        q = self.j("B", "board", "--json", TEAM_MUX=str(fake))["quota"]
        self.assertEqual((q["wakes"], q["live_panes"], q["max_panes"], q["sends"], q["queued"]), (2, 1, 3, 3, 1))
        f = self.base / "xdg" / "agent-dispatch" / "state.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"blocks": {"claude": {"until": int(time.time() * 1000) + 3600_000}}}),
                     encoding="utf-8")
        self.assertIn("；claude 額度封鎖到 ", self.team("B", "board", TEAM_MUX=str(fake)).splitlines()[-1])

    def test_daily_limit_notify(self):
        self.vacant()
        self.trust(self.repo)
        now = datetime.now(timezone.utc)
        self.add_ledger(*({"action": "wake", "wid": f"d{i}", "to": f"web--o{i}", "_at": now - timedelta(minutes=6)}
                          for i in range(8)))  # 已過進行中窗口，不算活 pane
        r = self.j("B", "deliver", "web--leave", "--text", "x", FAKE_ALIVE="0")
        self.assertEqual(r["limit"], "daily")
        self.assertIn("上限", r["notify"])


if __name__ == "__main__":
    unittest.main()
