"""塔台看板資料來源測試。"""
import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import board_sources as s


def fake(outputs):
    return lambda argv: outputs.get(tuple(argv), (1, "", "nope"))


class Sources(unittest.TestCase):
    def test_herdr_terminals_flattens_spaces(self):
        spaces = [{"name": "harbor-api", "machine": None, "tabs": [
            {"name": "[ ! ] Action Required | 設計", "terminals": [
                {"terminal": "t1", "pane": "p1", "status": "idle", "app": "claude-code", "name": None, "sub_agents": []}]}]},
            {"name": "orchard", "machine": "work-pc", "tabs": [
                {"name": "ETL", "terminals": [
                    {"terminal": "work-pc/t9", "pane": "p9", "status": "working", "app": "codex", "name": "orchard--etl", "sub_agents": ["work-pc/t14q"]}]}]}]
        ts = s.herdr_terminals(fake({("herdr-app", "ls"): (0, json.dumps({"spaces": spaces}), "")}))
        self.assertEqual([t["terminal"] for t in ts], ["t1", "work-pc/t9"])
        self.assertIsNone(ts[0]["machine"])
        self.assertEqual(ts[1]["machine"], "work-pc")
        self.assertEqual(ts[0]["tab_title"], "[ ! ] Action Required | 設計")
        self.assertEqual(ts[1]["subs"], ["work-pc/t14q"])
        self.assertEqual(ts[0]["tab_terminals"], 1)

    def test_herdr_unavailable_on_bad_output(self):
        for output in ["warning: x", "null", "{}", '{"spaces": null}']:
            self.assertIsNone(s.herdr_terminals(fake({("herdr-app", "ls"): (0, output, "")})))
        self.assertIsNone(s.herdr_terminals(fake({})))

    def test_terminal_detail_cached(self):
        calls = []
        def runner(argv):
            calls.append(argv)
            return (0, json.dumps({"cwd": "/repo", "title": "T", "status_ms": len(calls)}), "")
        cache = {}
        s.terminal_detail(runner, "t1", cache, "idle")
        s.terminal_detail(runner, "t1", cache, "idle")
        self.assertEqual(calls, [["hc", "get", "t1"]])
        self.assertEqual(cache["t1"]["cwd"], "/repo")
        self.assertEqual(s.terminal_detail(runner, "t1", cache, "working")["status_ms"], 2)

    def test_terminal_detail_failure_not_cached(self):
        cache = {}
        for output in ["warning", "null", "{}"]:
            self.assertIsNone(s.terminal_detail(fake({("hc", "get", "t1"): (0, output, "")}), "t1", cache))
        self.assertIsNone(s.terminal_detail(fake({}), "t1", cache))
        self.assertNotIn("t1", cache)

    def test_session_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(s.session_map(root), {})
            directory = root / "plugharbor/hc-sessions"
            directory.mkdir(parents=True)
            (directory / "t1").write_text("sid-1\n", encoding="utf-8")
            self.assertEqual(s.session_map(root), {"t1": "sid-1"})
        with patch.dict(os.environ, {"XDG_STATE_HOME": "/state"}):
            self.assertEqual(s.default_state_root(), Path("/state"))

    def progress(self, content, age=0):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / "docs/superpowers/plans"
            directory.mkdir(parents=True)
            path = directory / "a.md"
            path.write_text(content, encoding="utf-8")
            os.utime(path, (100000 - age, 100000 - age))
            return s.plan_progress(root, 100000)

    def test_plan_progress_counts_and_next(self):
        self.assertEqual(self.progress("- [x] **Step 1：** 甲\n- [ ] **Step 2：** 乙\n  - [ ] 丙\n"),
                         {"done": 1, "total": 3, "next": "Step 2：乙", "plan": "a.md"})

    def test_plan_progress_stale_or_missing(self):
        self.assertIsNone(self.progress("- [ ] 甲", 13 * 3600))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(s.plan_progress(Path(tmp), 100000))

    def test_plan_progress_latest_and_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / "docs/superpowers/plans"
            directory.mkdir(parents=True)
            for name, stamp, content in [("a.md", 1, "- [ ] old"),
                                         ("b.md", 100000 - s.PLAN_WINDOW_S, "- [ ] newest")]:
                path = directory / name
                path.write_text(content, encoding="utf-8")
                os.utime(path, (stamp, stamp))
            self.assertEqual(s.plan_progress(root, 100000)["next"], "newest")
            (directory / "b.md").write_text("no checkboxes", encoding="utf-8")
            self.assertIsNone(s.plan_progress(root, 100000))

    def test_plan_progress_all_done(self):
        self.assertEqual(self.progress("- [x] 甲\n- [X] 乙"),
                         {"done": 2, "total": 2, "next": "", "plan": "a.md"})

    def test_herdr_terminals_only_terminal_required(self):
        spaces = [{"name": "harbor-api", "tabs": [{"name": "T", "terminals": [{"terminal": "t1"}]}]}]
        ts = s.herdr_terminals(fake({("herdr-app", "ls"): (0, json.dumps({"spaces": spaces}), "")}))
        self.assertEqual([ts[0][k] for k in ("terminal", "pane", "status", "app", "name")],
                         ["t1", None, None, None, None])

    def test_terminal_detail_failure_keeps_old_and_retries(self):
        ok = fake({("hc", "get", "t1"): (0, json.dumps({"cwd": "/repo", "title": "T", "status_ms": 1}), "")})
        cache = {}
        old = s.terminal_detail(ok, "t1", cache, "idle")
        for bad in [fake({}), fake({("hc", "get", "t1"): (0, "warning", "")})]:
            self.assertEqual(s.terminal_detail(bad, "t1", cache, "working"), old)
        new = fake({("hc", "get", "t1"): (0, json.dumps({"cwd": "/repo", "title": "T", "status_ms": 2}), "")})
        self.assertEqual(s.terminal_detail(new, "t1", cache, "working")["status_ms"], 2)

    def test_session_map_skips_unreadable_and_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "plugharbor/hc-sessions"
            directory.mkdir(parents=True)
            (directory / "t1").write_text("sid-1", encoding="utf-8")
            (directory / ".t2.tmp").write_text("sid-2", encoding="utf-8")
            (directory / "t3").write_bytes(b"\xff\xfe\xfa")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(s.session_map(Path(tmp)), {"t1": "sid-1"})
            self.assertIn("t3", err.getvalue())

    def test_plan_progress_ignores_fenced_checkboxes(self):
        content = ("- [x] 甲\n```markdown\n- [ ] 範例\n```\n"
                   "  ````md\n```\n- [ ] 巢狀範例\n```\n- [ ] 仍在外層圍欄\n  ````\n- [ ] 乙\n")
        self.assertEqual(self.progress(content), {"done": 1, "total": 2, "next": "乙", "plan": "a.md"})

    def test_run_missing_fallback_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(s.Path, "home", return_value=Path(tmp)), patch.object(s.shutil, "which", return_value=None):
            self.assertEqual(s.run(["missing"])[0], 127)
            executable = Path(tmp) / ".local/bin/hc"
            executable.parent.mkdir(parents=True)
            executable.touch()
            with patch.object(s.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "ok", "")) as run:
                self.assertEqual(s.run(["hc", "get", "t1"]), (0, "ok", ""))
                self.assertEqual(run.call_args.args[0][0], str(executable))
                self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")
                self.assertEqual(run.call_args.kwargs["errors"], "replace")
            with patch.object(s.subprocess, "run", side_effect=subprocess.TimeoutExpired([], 10)):
                self.assertEqual(s.run(["hc"]), (124, "", "timeout"))


class CollectLocal(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(os.path.realpath(temp.name))
        self.team = self.tmp / "team"
        self.state = self.tmp / "state"
        # 隔離本機真實的工作卡與 session 對照
        env = patch.dict(os.environ, {"AGENT_TEAM_DIR": str(self.team), "XDG_STATE_HOME": str(self.state)})
        env.start()
        self.addCleanup(env.stop)
        self.now = datetime.now(timezone.utc)
        self.repo = self.init("harbor-api")
        self.tower = self.repo / ".git/tower"

    def init(self, name):
        repo = self.tmp / name
        subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
        return repo

    def flight(self, fid, worktree, state="flying", **extra):
        s.tower.save_flight(self.tower, {"id": fid, "branch": "main", "worktree": str(worktree),
                                         "state": state, "beat": self.now.isoformat(),
                                         "touched": ["src/a.py"], **extra})

    def collect(self, *paths):
        return s.collect_local([str(p) for p in paths], self.now, self.team, self.state)

    def flights(self, snapshot):
        return {f["id"]: f for f in snapshot["repos"][str(self.tower)]["flights"]}

    def card(self, cid, repo, **extra):
        card = s.teamlib.blank_card(cid, str(repo), "標題", self.now)
        card.update(extra)
        s.teamlib.save_card(self.team, card)
        return card

    def test_lost_flight_is_not_a_collision(self):
        self.flight("A", self.repo)
        self.flight("B", self.tmp / "gone")
        snapshot = self.collect(self.repo)
        self.assertEqual(snapshot["schema"], 1)
        self.assertEqual(snapshot["repos"][str(self.tower)]["root"], str(self.repo))
        self.assertEqual(snapshot["repos"][str(self.tower)]["name"], "harbor-api")
        flights = self.flights(snapshot)
        self.assertEqual((flights["A"]["state"], flights["B"]["state"]), ("flying", "lost"))
        self.assertEqual((flights["A"]["collisions"], flights["B"]["collisions"]), ([], []))
        self.assertEqual(flights["A"]["touched"], ["src/a.py"])
        self.assertEqual(snapshot["errors"], [])

    def test_two_live_flights_collide_but_landed_does_not(self):
        other = self.tmp / "other"
        other.mkdir()
        landed = self.tmp / "landed"
        landed.mkdir()
        self.flight("A", self.repo)
        self.flight("B", other)
        self.flight("C", landed, "landed")
        flights = self.flights(self.collect(self.repo))
        self.assertEqual(flights["A"]["collisions"], ["src/a.py"])
        self.assertEqual(flights["B"]["collisions"], ["src/a.py"])
        self.assertEqual((flights["C"]["state"], flights["C"]["collisions"]), ("landed", []))

    def test_paths_linked_worktree_and_non_repo(self):
        linked = self.tmp / "harbor-api-x"
        gitdir = self.repo / ".git/worktrees/x"
        gitdir.mkdir(parents=True)
        (gitdir / "commondir").write_text("../..\n", encoding="utf-8")
        (gitdir / "HEAD").write_text("ref: refs/heads/feat/x\n", encoding="utf-8")
        linked.mkdir()
        (linked / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")
        plain = self.tmp / "plain"
        plain.mkdir()
        snapshot = self.collect(self.repo, linked, plain, self.repo / "gone", "")
        self.assertEqual(list(snapshot["repos"]), [str(self.tower)])
        self.assertEqual(sorted(snapshot["paths"]), sorted([str(self.repo), str(linked)]))
        self.assertEqual(snapshot["paths"][str(linked)],
                         {"repo": str(self.tower), "worktree": str(linked), "branch": "feat/x"})
        self.assertEqual(snapshot["errors"], [])

    def test_collisions_use_given_time(self):
        self.now = datetime(2020, 1, 1, tzinfo=timezone.utc)
        other = self.tmp / "other"
        other.mkdir()
        self.flight("A", self.repo)
        for age, state, collisions in [(s.tower.LOST_AFTER, "flying", ["src/a.py"]),
                                       (s.tower.LOST_AFTER + timedelta(seconds=1), "lost", [])]:
            self.flight("B", other, beat=(self.now - age).isoformat())
            flights = self.flights(self.collect(self.repo))
            self.assertEqual((flights["B"]["state"], flights["B"]["collisions"]), (state, collisions))
            self.assertEqual((flights["A"]["state"], flights["A"]["collisions"]), ("flying", collisions))

    def test_progress_covers_given_paths(self):
        plain = self.tmp / "plain"
        sub = self.repo / "sub"
        for directory in (plain, sub):
            plans = directory / "docs/superpowers/plans"
            plans.mkdir(parents=True)
            (plans / "a.md").write_text("- [ ] 甲", encoding="utf-8")
        snapshot = self.collect(plain, sub)
        self.assertEqual(sorted(snapshot["progress"]), sorted([str(plain), str(sub)]))
        self.assertEqual(snapshot["errors"], [])

    def test_bad_files_are_reported(self):
        self.flight("A", self.repo)
        self.card("orchard--etl", self.repo)
        sessions = self.state / "plugharbor/hc-sessions"
        sessions.mkdir(parents=True)
        (sessions / "t1").write_text("sid-1", encoding="utf-8")
        bad = {self.tower / "flights/broken.json": b"{", self.tower / "flights/list.json": b"[]",
               self.tower / "flights/partial.json": b'{"id": "P"}',
               self.team / "cards/bad--card.md": b"no frontmatter",
               self.team / "cards/bad--bytes.md": b"\xff\xfe\xfa",
               sessions / "t2": b"\xff\xfe\xfa"}
        for path, content in bad.items():
            path.write_bytes(content)
        snapshot = self.collect(self.repo)
        self.assertEqual(list(self.flights(snapshot)), ["A"])
        self.assertEqual([c["id"] for c in snapshot["cards"]], ["orchard--etl"])
        self.assertEqual(snapshot["sessions"], {"t1": "sid-1"})
        self.assertEqual(len(snapshot["errors"]), len(bad), snapshot["errors"])
        for path in bad:
            self.assertTrue(any(path.name in error for error in snapshot["errors"]), path.name)

    def test_cards_bring_their_repo_unless_done(self):
        other = self.init("orchard")
        finished = self.init("finished")
        holder = {"sid": "s9", "pane": "p9"}
        card = self.card("orchard--etl", other, holder=holder, status="blocked", blocked_reason="等帳號",
                         lease_until=s.teamlib.iso(self.now + s.teamlib.LEASE))
        card["body"] = s.teamlib.section_set(card["body"], "收件匣", "- [ ] 甲\n- [x] 乙")
        s.teamlib.save_card(self.team, card)
        self.card("finished--old", finished, status="done")
        snapshot = s.collect_local([], self.now)
        self.assertEqual([r["name"] for r in snapshot["repos"].values()], ["orchard"])
        cards = {c["id"]: c for c in snapshot["cards"]}
        self.assertEqual(cards["orchard--etl"],
                         {"id": "orchard--etl", "repo": str(other), "title": "標題", "state": "blocked",
                          "holder": holder, "inbox": 1, "blocked_reason": "等帳號",
                          "updated": s.teamlib.iso(self.now)})
        self.assertEqual(cards["finished--old"]["state"], "done")
        json.dumps(snapshot)

    def test_sessions_and_progress(self):
        other = self.tmp / "other"
        for worktree in (self.repo, other):
            plans = worktree / "docs/superpowers/plans"
            plans.mkdir(parents=True)
            (plans / "a.md").write_text("- [ ] 甲", encoding="utf-8")
        self.flight("B", other)
        (self.repo / "src").mkdir()
        sessions = self.state / "plugharbor/hc-sessions"
        sessions.mkdir(parents=True)
        (sessions / "t1").write_text("sid-1", encoding="utf-8")
        snapshot = self.collect(self.repo / "src")
        self.assertEqual(snapshot["sessions"], {"t1": "sid-1"})
        self.assertEqual(sorted(snapshot["progress"]), sorted([str(self.repo), str(other)]))
        self.assertEqual(snapshot["progress"][str(self.repo)]["next"], "甲")

    def test_broken_source_is_reported_not_fatal(self):
        plans = self.repo / "docs/superpowers/plans"
        plans.mkdir(parents=True)
        (plans / "a.md").write_bytes(b"\xff\xfe\xfa")
        self.flight("A", self.repo)
        with patch.object(s, "teamlib", None):
            snapshot = self.collect(self.repo)
        self.assertEqual(snapshot["cards"], [])
        self.assertEqual(list(self.flights(snapshot)), ["A"])
        self.assertEqual(len(snapshot["errors"]), 2)


if __name__ == "__main__":
    unittest.main()
