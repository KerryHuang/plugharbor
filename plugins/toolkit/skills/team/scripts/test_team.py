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
        drop = ("HC_TERMINAL_ID", "HERDR_ENV", "HERDR_PANE_ID", "PYTHONIOENCODING", "PYTHONUTF8",
                "CLAUDE_SESSION_ID", "TEAM_MUX", "XDG_STATE_HOME")
        e = {k: v for k, v in os.environ.items() if k not in drop}
        e.update(HOME=str(self.home), USERPROFILE=str(self.home), AGENT_TEAM_DIR=str(self.state),
                 CLAUDE_CODE_SESSION_ID=sid)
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
                 "leased": ("active", 15, "")}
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
        self.assertEqual(sorted(out["archived"]), ["web--old-done", "web--old-vacant"])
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

    def test_board_vacant_shows_former_holder(self):
        self.j("A", "card", "new", "--slug", "leave", "--title", "t", "--name", "web-A")
        self.set_card("web--leave", lease_until=self.ago(hours=5))
        line = next(l for l in self.team("B", "board").splitlines() if l.startswith("web--leave"))
        self.assertIn("vacant  -（原 web-A）", line)

    def test_board_empty(self):
        self.assertIn("沒有工作卡", self.team("A", "board"))


if __name__ == "__main__":
    unittest.main()
