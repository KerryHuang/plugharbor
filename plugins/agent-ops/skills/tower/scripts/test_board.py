"""塔台看板資料來源測試。"""
import contextlib
import http.client
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.parse
import urllib.request

import board as b
import board_merge as m
import board_schedules as sc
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
        self.assertEqual(flights["A"]["collision_with"],
                         [{"flight": "B", "goal": "", "files": ["src/a.py"]}])
        self.assertEqual(flights["B"]["collision_with"],
                         [{"flight": "A", "goal": "", "files": ["src/a.py"]}])
        self.assertEqual(flights["C"]["collision_with"], [])

    def test_landed_at_falls_back_to_mtime(self):
        landed = self.tmp / "landed"
        landed.mkdir()
        self.flight("C", landed, "landed")
        self.flight("D", landed, "landed", landed_at="2026-01-01T00:00:00+00:00")
        path = self.tower / "flights" / "C.json"
        os.utime(path, (1_700_000_000, 1_700_000_000))
        flights = self.flights(self.collect(self.repo))
        self.assertEqual(flights["C"]["landed_at"],
                         datetime.fromtimestamp(1_700_000_000, timezone.utc).isoformat())
        self.assertEqual(flights["D"]["landed_at"], "2026-01-01T00:00:00+00:00")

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
        self.assertEqual({key: cards["orchard--etl"][key] for key in
                          ("id", "repo", "title", "state", "holder", "inbox", "blocked_reason", "updated")},
                         {"id": "orchard--etl", "repo": str(other), "title": "標題", "state": "blocked",
                          "holder": holder, "inbox": 1, "blocked_reason": "等帳號",
                          "updated": s.teamlib.iso(self.now)})
        etl = cards["orchard--etl"]
        self.assertEqual(etl["status"], "blocked")
        self.assertEqual(etl["sections"]["收件匣"], "- [ ] 甲\n- [x] 乙")
        self.assertEqual(list(etl["sections"]), list(s.teamlib.SECTIONS))
        self.assertEqual(etl["next"], "")
        self.assertEqual(cards["finished--old"]["state"], "done")
        json.dumps(snapshot)

    def test_card_null_status_becomes_empty_string(self):
        self.card("harbor--etl", self.repo, status=None)
        snapshot = self.collect(self.repo)
        self.assertEqual(snapshot["cards"][0]["status"], "")

    def test_card_next_is_first_non_empty_line(self):
        card = self.card("harbor-api--next", self.repo)
        card["body"] = s.teamlib.section_set(card["body"], "下一步", "\n  先跑測試  \n再改文件")
        s.teamlib.save_card(self.team, card)
        snapshot = self.collect(self.repo)
        self.assertEqual(snapshot["cards"][0]["next"], "先跑測試")
        self.assertTrue(snapshot["cards"][0]["sections"]["下一步"].startswith("先跑測試"))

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


NOW = datetime(2026, 1, 2, 3, 0, tzinfo=timezone.utc)
ROOT = "/w/harbor-api"


def term(tid, cwd=ROOT, **extra):
    detail = None if cwd is None else {"cwd": cwd, "title": f"標題 {tid}",
                                       "status_ms": int(NOW.timestamp() * 1000) - 40000}
    return {"machine": None, "space": "harbor", "tab_title": "設計", "tab_terminals": 1,
            "terminal": tid, "pane": f"p-{tid}", "status": "working", "app": "claude-code",
            "name": None, "subs": [], "detail": detail, **extra}


def flight(fid, worktree=ROOT, **extra):
    return {"id": fid, "goal": f"目標 {fid}", "branch": "main", "worktree": worktree, "state": "flying",
            "beat": (NOW - timedelta(seconds=90)).isoformat(), "touched": ["src/a.py", "src/b.py"],
            "session": "", "collisions": [], **extra}


def card(cid, pane="", state="active", repo=ROOT, **extra):
    return {"id": cid, "repo": repo, "title": f"卡 {cid}", "state": state, "inbox": 2,
            "holder": {"sid": "x", "pane": pane} if pane else None,
            "blocked_reason": "等帳號" if state == "blocked" else "",
            "updated": "2026-01-02T02:59:00Z", **extra}


def snap(flights=(), cards=(), sessions=None, paths=None, progress=None, repos=None):
    repos = repos or {f"{ROOT}/.git/tower": {"root": ROOT, "name": "harbor-api", "flights": list(flights)}}
    if paths is None:
        paths = {ROOT: {"repo": f"{ROOT}/.git/tower", "worktree": ROOT, "branch": "main"}}
    return {"schema": 1, "repos": repos, "paths": paths, "cards": list(cards),
            "sessions": sessions or {}, "progress": progress or {}, "errors": []}


class Merge(unittest.TestCase):
    def build(self, terminals, snapshot, name="本機", local=True):
        machine = m.build_machine(name, local, terminals, snapshot, None, None, now=NOW)
        json.dumps(machine)
        return machine

    def only(self, machine):
        self.assertEqual(len(machine["projects"]), 1, machine["projects"])
        return machine["projects"][0]

    def rows(self, machine):
        return [r for w in self.only(machine)["worktrees"] for r in w["rows"]]

    def test_role_and_app_letter(self):
        machine = self.build([term("t1", subs=["t14q"]),
                              term("t2", name="x--y", app="codex")], snap())
        main, worker = self.rows(machine)
        self.assertEqual((main["role"], main["app"], main["kind"]), ("main", "C", "terminal"))
        self.assertEqual((worker["role"], worker["app"]), ("worker", "X"))
        self.assertEqual((main["title"], main["age_s"], main["terminal"]), ("標題 t1", 40, "t1"))
        self.assertEqual([(r["role"], r["state"], r["title"], r["terminal"], r["age_s"]) for r in main["subs"]],
                         [("sub", "working", "t14q", None, None)])
        self.assertEqual((machine["name"], machine["local"], machine["fetched_at"], machine["error"]),
                         ("本機", True, None, None))

    def test_sub_terminal_in_same_worktree_is_nested(self):
        machine = self.build([term("t1", subs=["t2", "t3"]),
                              term("t2", status="idle", app="codex"),
                              term("t3", name="x--y", status="done", subs=["t1"])], snap())
        (main,) = self.rows(machine)
        self.assertEqual([(r["terminal"], r["role"], r["state"], r["app"], r["age_s"]) for r in main["subs"]],
                         [("t2", "sub", "idle", "X", 40), ("t3", "worker", "done", "C", 40)])

    def test_sub_terminal_in_other_worktree_stays_top_level(self):
        machine = self.build([term("t1", subs=["t2"]), term("t2", cwd="/w/harbor-api-x", name="x--y")],
                             snap(flights=[flight("B", "/w/harbor-api-x")]))
        project = self.only(machine)
        self.assertEqual([w["path"] for w in project["worktrees"]], [ROOT, "/w/harbor-api-x"])
        self.assertEqual(project["worktrees"][0]["rows"][0]["subs"], [])
        self.assertEqual(project["worktrees"][1]["rows"][0]["role"], "worker")

    def test_waiting_from_tab_title(self):
        machine = self.build([term("t1", tab_title="[ ! ] Action Required | 設計")], snap())
        self.assertEqual(self.rows(machine)[0]["state"], "waiting")
        self.assertTrue(self.only(machine)["alert"])

    def test_waiting_from_hc_blocked_status(self):
        machine = self.build([term("t1", status="blocked"), term("t2", status="idle")], snap())
        self.assertEqual([r["state"] for r in self.rows(machine)], ["waiting", "idle"])
        self.assertTrue(self.only(machine)["alert"])

    def test_waiting_skips_working_terminal_in_split_tab(self):
        tab = {"tab_title": "[ ! ] Action Required", "tab_terminals": 2}
        machine = self.build([term("t1", **tab), term("t2", status="idle", **tab)], snap())
        self.assertEqual([r["state"] for r in self.rows(machine)], ["working", "waiting"])

    def test_session_match_beats_cwd(self):
        machine = self.build([term("t1"), term("t2")],
                             snap(flights=[flight("A", session="s2")], sessions={"t2": "s2"}))
        first, second = self.rows(machine)
        self.assertIsNone(first["flight"])
        self.assertEqual(second["flight"], {"id": "A", "goal": "目標 A", "touched_n": 2,
                                            "state": "flying", "collision": False,
                                            "with": [], "landed_age_s": None, "repo": ROOT})
        self.assertEqual(self.only(machine)["orphans"], [])

    def test_flight_info_carries_partners_and_landed_age(self):
        landed_at = (NOW - timedelta(seconds=300)).isoformat()
        machine = self.build([term("t1")], snap(flights=[
            flight("A", worktree="/w/y", collisions=["src/a.py"],
                   collision_with=[{"flight": "B", "goal": "g", "files": ["src/a.py"]}]),
            flight("L", worktree="/w/x", state="landed", landed_at=landed_at)]),)
        info = {r["flight"]["id"]: r["flight"] for r in self.only(machine)["orphans"]}
        self.assertEqual(info["L"]["landed_age_s"], 300)
        self.assertEqual(info["A"]["with"], [{"flight": "B", "goal": "g", "files": ["src/a.py"]}])
        self.assertIsNone(info["A"]["landed_age_s"])

    def test_flight_repo_is_source_not_terminal_cwd(self):
        other = "/w/other"
        repos = {f"{ROOT}/.git/tower": {"root": ROOT, "name": "harbor-api",
                                        "flights": [flight("A", session="s1")]},
                 f"{other}/.git/tower": {"root": other, "name": "other", "flights": []}}
        paths = {ROOT: {"repo": f"{ROOT}/.git/tower", "worktree": ROOT, "branch": "main"},
                 other: {"repo": f"{other}/.git/tower", "worktree": other, "branch": "main"}}
        machine = self.build([term("t1", cwd=other)],
                             snap(repos=repos, paths=paths, sessions={"t1": "s1"}))
        flights = [r["flight"] for p in machine["projects"] for w in p["worktrees"]
                   for r in w["rows"] if r["flight"]]
        self.assertEqual([f["repo"] for f in flights], [ROOT])

    def test_single_candidate_matches_by_cwd(self):
        machine = self.build([term("t1", cwd=ROOT + "/src")],
                             snap(flights=[flight("old", state="landed"), flight("A")],
                                  paths={ROOT + "/src": {"repo": f"{ROOT}/.git/tower", "worktree": ROOT,
                                                         "branch": "main"}}))
        self.assertEqual(self.rows(machine)[0]["flight"]["id"], "A")
        self.assertEqual([r["flight"]["id"] for r in self.only(machine)["orphans"]], ["old"])

    def test_ambiguous_cwd_goes_orphan(self):
        machine = self.build([term("t1"), term("t2")], snap(flights=[flight("A")]))
        self.assertEqual([r["flight"] for r in self.rows(machine)], [None, None])
        (orphan,) = self.only(machine)["orphans"]
        self.assertEqual((orphan["kind"], orphan["role"], orphan["state"], orphan["age_s"], orphan["app"]),
                         ("flight", "flight", "working", 90, ""))
        self.assertEqual((orphan["title"], orphan["terminal"]), ("目標 A", None))

    def test_two_flights_one_terminal_not_forced(self):
        machine = self.build([term("t1")], snap(flights=[flight("A"), flight("B")]))
        self.assertIsNone(self.rows(machine)[0]["flight"])
        self.assertEqual(len(self.only(machine)["orphans"]), 2)

    def test_flight_of_known_session_not_rehung_by_cwd(self):
        older = (NOW - timedelta(hours=1)).isoformat()
        machine = self.build([term("t1"), term("t2")],
                             snap(flights=[flight("new", session="s2"),
                                           flight("old", state="landed", session="s2", beat=older)],
                                  sessions={"t2": "s2"}))
        self.assertEqual([r["flight"] and r["flight"]["id"] for r in self.rows(machine)], [None, "new"])
        self.assertEqual([r["flight"]["id"] for r in self.only(machine)["orphans"]], ["old"])
        # 另一個終端在別的 worktree 也一樣：session 已知屬於它，就不掛到這裡
        machine = self.build([term("t1"), term("t2", cwd="/tmp/plain")],
                             snap(flights=[flight("new", session="s2"),
                                           flight("old", state="landed", session="s2", beat=older)],
                                  sessions={"t2": "s2"}))
        self.assertEqual([r["flight"]["id"] for p in machine["projects"] for r in p["orphans"]], ["old"])

    def test_cwd_fallback_counts_every_terminal_in_worktree(self):
        machine = self.build([term("t1"), term("t2")],
                             snap(flights=[flight("A", session="s2"), flight("B")], sessions={"t2": "s2"}))
        self.assertEqual([r["flight"] and r["flight"]["id"] for r in self.rows(machine)], [None, "A"])
        self.assertEqual([r["flight"]["id"] for r in self.only(machine)["orphans"]], ["B"])

    def test_remote_prefix_stripped(self):
        machine = self.build([term("work-pc/t9", cwd="C:\\Src\\Orchard\\", machine="work-pc")],
                             snap(flights=[flight("A", "D:/other", session="s9")], sessions={"t9": "s9"},
                                  repos={"k": {"root": "c:/src/orchard", "name": "orchard",
                                               "flights": [flight("A", "D:/other", session="s9")]}},
                                  paths={}),
                             name="work-pc", local=False)
        self.assertEqual(self.only(machine)["name"], "orchard")
        self.assertEqual(self.rows(machine)[0]["flight"]["id"], "A")

    def test_card_by_pane_and_blocked(self):
        machine = self.build([term("t1")], snap(cards=[card("x--y", "p-t1", "blocked")]))
        row = self.rows(machine)[0]
        self.assertEqual(row["card"], {"id": "x--y", "inbox": 2, "blocked_reason": "等帳號", "holder": True})
        self.assertEqual(row["state"], "blocked")
        self.assertEqual(self.only(machine)["orphans"], [])

    def test_card_holder_pane_may_be_terminal_id(self):
        machine = self.build([term("work-pc/t9", machine="work-pc")],
                             snap(cards=[card("x--y", "work-pc/t9")]), name="work-pc", local=False)
        self.assertTrue(self.rows(machine)[0]["card"]["holder"])

    def test_card_via_flight_then_orphan(self):
        machine = self.build([], snap(flights=[flight("A", card="a--a")],
                                      cards=[card("a--a"), card("b--b", state="blocked"),
                                             card("c--c", state="vacant"), card("d--d", state="done")]))
        orphans = {r["title"]: r for r in self.only(machine)["orphans"]}
        self.assertEqual(sorted(orphans), ["卡 b--b", "卡 c--c", "目標 A"])
        self.assertEqual(orphans["目標 A"]["card"]["holder"], False)
        blocked = orphans["卡 b--b"]
        self.assertEqual((blocked["kind"], blocked["role"], blocked["state"], blocked["age_s"]),
                         ("card", "card", "blocked", 60))
        self.assertEqual(orphans["卡 c--c"]["state"], "vacant")

    def test_no_herdr_flights_only(self):
        machine = self.build([], snap(flights=[flight("A"), flight("B", "/w/gone", state="lost"),
                                               flight("C", state="landed"), flight("D", state="released")]))
        project = self.only(machine)
        self.assertEqual([(r["flight"]["id"], r["state"]) for r in project["orphans"]],
                         [("A", "working"), ("B", "lost"), ("C", "landed")])
        self.assertEqual(project["worktrees"], [])
        self.assertTrue(project["alert"])

    def test_lost_flight_on_live_terminal_alerts(self):
        machine = self.build([term("t1")], snap(flights=[flight("A", state="lost")]))
        self.assertEqual(self.rows(machine)[0]["flight"]["state"], "lost")
        self.assertTrue(self.only(machine)["alert"])

    def test_alert_sorting(self):
        repos = {key: {"root": f"/w/{key}", "name": key, "flights": flights} for key, flights in [
            ("quiet", [flight("Q", "/w/quiet", state="landed")]),
            ("busy", [flight("W", "/w/busy")]),
            ("clash", [flight("A", "/w/clash", collisions=["src/b.py"]),
                       flight("B", "/w/clash-x", collisions=["src/b.py", "src/a.py"])]),
            ("empty", [])]}
        machine = self.build([], snap(repos=repos, paths={}))
        self.assertEqual([p["name"] for p in machine["projects"]], ["clash", "busy", "quiet"])
        clash = machine["projects"][0]
        self.assertTrue(clash["alert"])
        self.assertEqual([(w["path"], w["collisions"], w["rows"]) for w in clash["worktrees"]],
                         [("/w/clash", ["src/b.py"], []), ("/w/clash-x", ["src/a.py", "src/b.py"], [])])

    def test_unknown_cwd_uses_space_name(self):
        machine = self.build([term("t1", cwd="/tmp/plain"), term("t2", cwd=None)], None)
        project = self.only(machine)
        self.assertEqual((project["name"], project["root"], project["alert"]), ("harbor", "", False))
        self.assertEqual([(w["path"], len(w["rows"])) for w in project["worktrees"]],
                         [("", 1), ("/tmp/plain", 1)])
        self.assertEqual(self.rows(machine)[0]["title"], "設計")

    def test_linked_worktree_from_paths(self):
        linked = "/w/harbor-api-x"
        machine = self.build([term("t1", cwd=linked)],
                             snap(paths={linked: {"repo": f"{ROOT}/.git/tower", "worktree": linked,
                                                  "branch": "feat/x"}}))
        project = self.only(machine)
        self.assertEqual(project["name"], "harbor-api")
        self.assertEqual([(w["path"], w["branch"]) for w in project["worktrees"]], [(linked, "feat/x")])

    def test_blocked_card_wins_the_row_and_none_is_lost(self):
        machine = self.build([term("t1")], snap(cards=[card("a--a", "p-t1"), card("b--b", "p-t1", "blocked"),
                                                       card("c--c", repo="/w/gone")]))
        self.assertEqual(self.rows_of(machine, "harbor-api")[0]["card"]["id"], "b--b")
        self.assertEqual([(p["name"], [r["title"] for r in p["orphans"]]) for p in machine["projects"]],
                         [("harbor-api", ["卡 a--a"]), ("gone", ["卡 c--c"])])

    def rows_of(self, machine, name):
        return [r for p in machine["projects"] if p["name"] == name
                for w in p["worktrees"] for r in w["rows"]]

    def test_progress_only_on_flight_rows(self):
        # 同一 checkout 多個 session 時，只有掛航班（照計畫跑）的那列顯示進度
        done = {"done": 1, "total": 2, "next": "乙", "plan": "a.md"}
        machine = self.build([term("t1"), term("t2")],
                             snap(flights=[flight("A", ROOT, session="s2")], cards=[card("a--a")],
                                  sessions={"t2": "s2"}, progress={ROOT: done}))
        by_terminal = {r["terminal"]: r["progress"] for r in self.rows(machine)}
        self.assertEqual(by_terminal, {"t1": None, "t2": done})
        self.assertEqual([r["progress"] for r in self.only(machine)["orphans"]], [None])


class CardBoard(unittest.TestCase):
    def board(self, cards, terminals=None, machine=None):
        return m.card_board([(machine, cards, terminals or {})], NOW)

    def test_lanes(self):
        cases = [("done", None, "done"), ("blocked", None, "attention"), ("stale", None, "attention"),
                 ("vacant", "blocked", "attention"), ("vacant", "active", "open"), ("active", None, "active")]
        for state, status, lane in cases:
            self.assertEqual(m.card_lane({"state": state, "status": status}), lane, (state, status))

    def test_inbox_does_not_move_lane(self):
        self.assertEqual(m.card_lane(card("a--a", inbox=3)), "active")

    def test_order_within_lanes(self):
        def at(cid, state, minute, **extra):
            return card(cid, state=state, updated=f"2026-01-02T02:{minute:02d}:00Z", **extra)

        cards = [at("done-old", "done", 1), at("active-old", "active", 1),
                 at("stale", "stale", 1), at("blocked-new", "blocked", 9),
                 at("gone-old", "vacant", 5, status="blocked"),
                 at("open-new", "vacant", 9, inbox=0), at("open-inbox", "vacant", 1, inbox=1),
                 at("open-inbox-new", "vacant", 2, inbox=1),
                 at("active-new", "active", 9), at("done-new", "done", 9)]
        self.assertEqual([c["id"] for c in self.board(cards)],
                         ["gone-old", "blocked-new", "stale",
                          "open-inbox-new", "open-inbox", "open-new",
                          "active-new", "active-old", "done-new", "done-old"])

    def test_terminal_row_for_every_card_of_same_pane(self):
        cards = [card("a--a", "p-t1"), card("b--b", "p-t1", "blocked")]
        column = m.build_machine("本機", True, [term("t1")], snap(cards=cards), None, None, now=NOW)
        self.assertEqual(column["card_terminals"], {"a--a": "t1", "b--b": "t1"})
        self.assertEqual([c["terminal_row"] for c in self.board(cards, column["card_terminals"])],
                         ["t1", "t1"])
        remote = m.build_machine("work-pc", False, [term("work-pc/t9", machine="work-pc")],
                                 snap(cards=[card("c--c", "t9")]), None, None, now=NOW)
        self.assertEqual(remote["card_terminals"], {"c--c": "work-pc/t9"})

    def test_done_and_paneless_cards_have_no_terminal(self):
        cards = [card("a--a", "p-t1", "done"), card("b--b")]
        column = m.build_machine("本機", True, [term("t1")], snap(cards=cards), None, None, now=NOW)
        self.assertEqual(column["card_terminals"], {})
        self.assertEqual([c["terminal_row"] for c in self.board(cards)], [None, None])

    def test_outdated_remote_card(self):
        (old,) = self.board([card("a--a", state="vacant")])
        self.assertEqual((old["outdated"], old["sections"], old["next"], old["lane"]),
                         (True, None, None, "open"))
        (new,) = self.board([card("b--b", sections={"下一步": "跑測試"}, next="跑測試")])
        self.assertEqual((new["outdated"], new["sections"], new["next"], new["age_s"]),
                         (False, {"下一步": "跑測試"}, "跑測試", 60))

    def test_flags(self):
        cards = [card("a--a", state="vacant", status="blocked"), card("b--b", state="stale"),
                 card("c--c", state="blocked", status="blocked")]
        flags = {c["id"]: (c["holder_gone"], c["lease_expired"]) for c in self.board(cards)}
        self.assertEqual(flags, {"a--a": (True, False), "b--b": (False, True), "c--c": (False, False)})

    def test_machine_tag(self):
        cards = m.card_board([(None, [card("a--a")], {}), ("work-pc", [card("b--b")], {})], NOW)
        self.assertEqual({c["id"]: c["machine"] for c in cards}, {"a--a": None, "b--b": "work-pc"})


def finfo(fid, **extra):
    return {"id": fid, "goal": f"目標 {fid}", "touched_n": 1, "state": "flying", "collision": False,
            "with": [], "landed_age_s": None, "repo": ROOT, **extra}


def manual(rows, name="本機", local=True, orphans=()):
    return {"name": name, "local": local, "fetched_at": None, "error": None, "card_terminals": {},
            "projects": [{"name": "harbor-api", "root": ROOT, "alert": False, "orphans": list(orphans),
                          "worktrees": [{"path": ROOT, "branch": "main", "collisions": [],
                                         "rows": list(rows)}]}]}


def named(name, flights=(), cards=()):
    root = f"/w/{name}"
    return snap(repos={f"{root}/.git/tower": {"root": root, "name": name, "flights": list(flights)}},
                paths={}, cards=cards)


class TowerView(unittest.TestCase):
    def view(self, *sources):
        """sources：（機器名或 None, 終端, 快照）。"""
        machines, cards = [], []
        for name, terminals, snapshot in sources:
            machine = m.build_machine(name or "本機", name is None, terminals, snapshot, None, None, now=NOW)
            machines.append(machine)
            cards += m.card_board([(name, snapshot["cards"], machine["card_terminals"])], NOW)
        result = m.tower_view(machines, cards, NOW)
        json.dumps(result)
        return result

    @staticmethod
    def kinds(view):
        return [e["kind"] for e in view["attention"]]

    @staticmethod
    def terminals(view, column):
        return [c["terminal"] for c in view["columns"][column]]

    def lost(self, n, root="/w/a", prefix="L"):
        return [flight(f"{prefix}{i}", f"{root}/wt{i}", state="lost") for i in range(n)]

    def test_ac02_mixed_fixture(self):
        clash = flight("A", "/w/a", session="s2", collisions=["src/a.py"],
                       collision_with=[{"flight": "Z", "goal": "別人", "files": ["src/a.py"]}])
        repos = {"ka": {"root": "/w/a", "name": "a", "flights": [clash, *self.lost(3)]},
                 "kb": {"root": "/w/b", "name": "b", "flights": self.lost(1, "/w/b", "M")}}
        snapshot = snap(repos=repos, paths={}, sessions={"t2": "s2"},
                        cards=[card("c1", "p-t3", "blocked", repo="/w/a")])
        terminals = [term("t1", "/w/a", tab_title="[ ! ] Action Required"), term("t2", "/w/a"),
                     term("t3", "/w/a")]
        view = self.view((None, terminals, snapshot))
        self.assertEqual(self.kinds(view), ["collision", "waiting", "blocked", "lost", "lost"])
        lost = {e["project"]: e for e in view["attention"] if e["kind"] == "lost"}
        self.assertEqual((lost["a"]["title"], len(lost["a"]["lost"]), lost["a"]["repo"]),
                         ("3 個航班失聯", 3, "/w/a"))
        self.assertEqual(len(lost["b"]["lost"]), 1)
        working = self.terminals(view, "working")
        self.assertNotIn("t1", working + self.terminals(view, "idle"))
        self.assertEqual(sorted(working), ["t2", "t3"])
        self.assertTrue(next(c for c in view["columns"]["working"] if c["terminal"] == "t2")["collision"])
        blocked = next(e for e in view["attention"] if e["kind"] == "blocked")
        self.assertEqual((blocked["terminal"], blocked["card"], blocked["reason"]), ("t3", "c1", "等帳號"))
        self.assertEqual(view["columns"]["working"][0]["state"], "working")

    def test_two_lost_not_merged(self):
        view = self.view((None, [], named("a", self.lost(2, "/w/a"))))
        self.assertEqual(self.kinds(view), ["lost", "lost"])
        self.assertEqual([len(e["lost"]) for e in view["attention"]], [1, 1])

    def test_lost_grouped_by_repo_root(self):
        repos = {"k1": {"root": "/w/x/app", "name": "app", "flights": self.lost(3, "/w/x/app", "P")},
                 "k2": {"root": "/w/y/app", "name": "app", "flights": self.lost(3, "/w/y/app", "Q")}}
        view = self.view((None, [], snap(repos=repos, paths={})))
        self.assertEqual(sorted((e["repo"], len(e["lost"])) for e in view["attention"]),
                         [("/w/x/app", 3), ("/w/y/app", 3)])

    def test_hc_blocked_terminal_is_waiting_event_not_column(self):
        view = self.view((None, [term("t1", status="blocked")], snap()))
        self.assertEqual([(e["kind"], e["terminal"]) for e in view["attention"]], [("waiting", "t1")])
        self.assertEqual([view["columns"][k] for k in ("working", "idle", "done")], [[], [], []])

    def test_work_card_blocked_keeps_terminal_in_working_column(self):
        view = self.view((None, [term("t1")], snap(cards=[card("x--y", "p-t1", "blocked")])))
        self.assertEqual(self.kinds(view), ["blocked"])
        self.assertEqual(self.terminals(view, "working"), ["t1"])

    def test_nested_sub_terminal_waiting_event(self):
        sub = m._row("terminal", "sub", "子", "waiting", app="C", terminal="t2")
        parent = m._row("terminal", "main", "父", "working", app="C", terminal="t1", subs=[sub])
        view = m.tower_view([manual([parent])], [], NOW)
        self.assertEqual([(e["kind"], e["key"], e["terminal"]) for e in view["attention"]],
                         [("waiting", "waiting:t2", "t2")])
        (card_,) = view["columns"]["working"]
        self.assertEqual((card_["terminal"], [s["terminal"] for s in card_["subs"]]), ("t1", ["t2"]))

    def test_nested_sub_terminal_waiting_from_hc_blocked(self):
        view = self.view((None, [term("t1", subs=["t2"]), term("t2", status="blocked")], snap()))
        self.assertEqual([e["terminal"] for e in view["attention"]], ["t2"])
        self.assertEqual(self.terminals(view, "working"), ["t1"])

    def test_nested_sub_plain_shell_never_waiting_event(self):
        sub = m._row("terminal", "sub", "子", "waiting", terminal="t2")  # 沒有 app：一般 shell
        parent = m._row("terminal", "main", "父", "working", app="C", terminal="t1", subs=[sub])
        view = m.tower_view([manual([parent])], [], NOW)
        self.assertEqual(view["attention"], [])

    def test_placeholder_sub_never_waiting_event(self):
        view = self.view((None, [term("t1", status="blocked", subs=["ghost"])], snap()))
        self.assertEqual([e["terminal"] for e in view["attention"]], ["t1"])

    def test_waiting_with_collision_two_events(self):
        clash = flight("A", session="s1", collisions=["x"])
        view = self.view((None, [term("t1", tab_title="[ ! ] Action Required")],
                          snap(flights=[clash], sessions={"t1": "s1"})))
        self.assertEqual(self.kinds(view), ["collision", "waiting"])
        self.assertEqual({e["terminal"] for e in view["attention"]}, {"t1"})
        self.assertEqual([view["columns"][k] for k in ("working", "idle", "done")], [[], [], []])

    def test_terminal_with_landed_flight_stays_in_column(self):
        old = (NOW - timedelta(hours=1)).isoformat()
        view = self.view((None, [term("t1")], snap(
            flights=[flight("A", state="landed", session="s1", landed_at=old)], sessions={"t1": "s1"})))
        self.assertEqual(self.terminals(view, "working"), ["t1"])
        self.assertEqual((view["columns"]["done"], view["done_older"]), ([], []))

    def test_sub_flight_collision_uses_parent_terminal(self):
        sub = m._row("terminal", "sub", "子", "working", flight=finfo("S", collision=True))
        parent = m._row("terminal", "main", "父", "working", app="C", terminal="t1", subs=[sub])
        view = m.tower_view([manual([parent])], [], NOW)
        (event,) = view["attention"]
        self.assertEqual((event["kind"], event["terminal"], event["flight"]), ("collision", "t1", "S"))
        self.assertTrue(view["columns"]["working"][0]["subs"][0]["collision"])

    def test_collision_partner_terminal_includes_waiting(self):
        a = flight("A", session="s1", collisions=["x"],
                   collision_with=[{"flight": "B", "goal": "乙", "files": ["x"]}])
        b_ = flight("B", session="s2", collisions=["x"])
        view = self.view((None, [term("t1"), term("t2", tab_title="[ ! ] Action Required")],
                          snap(flights=[a, b_], sessions={"t1": "s1", "t2": "s2"})))
        event = next(e for e in view["attention"] if e["flight"] == "A" and e["kind"] == "collision")
        self.assertEqual(event["with"][0]["terminal"], "t2")
        self.assertEqual((event["with"][0]["flight"], event["with"][0]["goal"]), ("B", "乙"))

    def test_collision_partner_orphan_has_no_terminal(self):
        a = flight("A", session="s1", collisions=["x"],
                   collision_with=[{"flight": "B", "goal": "乙", "files": ["x"]}])
        b_ = flight("B", "/w/harbor-api-b", collisions=["x"])
        view = self.view((None, [term("t1")], snap(flights=[a, b_], sessions={"t1": "s1"})))
        event = next(e for e in view["attention"] if e["flight"] == "A")
        self.assertEqual((event["with"][0]["terminal"], event["with"][0]["machine"]), (None, None))

    def test_lost_on_terminal_uses_flight_repo(self):
        repos = {"ka": {"root": "/w/a", "name": "a", "flights": [flight("L", "/w/a", state="lost", session="s1")]},
                 "kb": {"root": "/w/b", "name": "b", "flights": []}}
        view = self.view((None, [term("t1", "/w/b/")], snap(repos=repos, paths={}, sessions={"t1": "s1"})))
        (event,) = view["attention"]
        self.assertEqual((event["kind"], event["repo"], event["project"]), ("lost", "/w/a", "a"))
        self.assertEqual(self.terminals(view, "working"), ["t1"])

    def test_event_keys_unique(self):
        cards = [card("c1", "p-t1", "blocked"), card("c2", "p-t1", "blocked")]
        local = snap(flights=[flight("L", state="lost", worktree="/w/harbor-api/x")], cards=cards)
        remote = snap(flights=[flight("L", state="lost", worktree="/w/harbor-api/x")])
        subs = [m._row("terminal", "sub", f"s{i}", "working", flight=finfo(f"S{i}", collision=True))
                for i in range(2)]
        parent = m._row("terminal", "main", "父", "working", app="C", terminal="t5", subs=subs)
        machines = [m.build_machine("本機", True, [term("t1")], local, None, None, now=NOW),
                    m.build_machine("work-pc", False, [], remote, None, None, now=NOW),
                    manual([parent], "msi", False)]
        board = m.card_board([(None, local["cards"], machines[0]["card_terminals"])], NOW)
        view = m.tower_view(machines, board, NOW)
        keys = [e["key"] for e in view["attention"]]
        self.assertEqual(sorted(self.kinds(view)),
                         ["blocked", "blocked", "collision", "collision", "lost", "lost"])
        self.assertEqual(len(keys), len(set(keys)), keys)

    def test_columns_group_projects_across_machines(self):
        local = m.build_machine("本機", True, [term("t1", "/w/alpha"), term("t2", "/w/beta")],
                                {**named("alpha"), "repos": {**named("alpha")["repos"], **named("beta")["repos"]}},
                                None, None, now=NOW)
        remote = m.build_machine("work-pc", False, [term("work-pc/t9", "/w/alpha", machine="work-pc")],
                                 named("alpha"), None, None, now=NOW)
        view = m.tower_view([local, remote], [], NOW)
        self.assertEqual([(c["project"], c["machine"]) for c in view["columns"]["working"]],
                         [("alpha", None), ("alpha", "work-pc"), ("beta", None)])

    def test_vacant_blocked_and_stale_cards_excluded(self):
        cards = [card("v", state="vacant", status="blocked"), card("s", state="stale"),
                 card("b", state="blocked")]
        view = self.view((None, [], snap(cards=cards)))
        self.assertEqual([(e["kind"], e["card"]) for e in view["attention"]], [("blocked", "b")])

    def test_done_column_24h(self):
        def landed(fid, seconds):
            return flight(fid, f"/w/harbor-api/{fid}", state="landed",
                          landed_at=(NOW - timedelta(seconds=seconds)).isoformat())
        view = self.view((None, [], snap(flights=[landed("A", 86399), landed("B", 86400)])))
        self.assertEqual([c["flight"] for c in view["columns"]["done"]], ["A"])
        self.assertEqual([c["flight"] for c in view["done_older"]], ["B"])

    def test_age_none_sorts_last(self):
        def aged(tid, ms):
            detail = {"cwd": ROOT, "title": tid, "status_ms": ms}
            return term(tid, detail=detail)
        base = int(NOW.timestamp() * 1000)
        view = self.view((None, [aged("t1", base - 40000), aged("t2", None), aged("t3", base - 100000)],
                          snap()))
        self.assertEqual(self.terminals(view, "working"), ["t3", "t1", "t2"])

    def test_shell_terminal_hidden(self):
        view = self.view((None, [term("t1", app=None, tab_title="[ ! ] Action Required")], snap()))
        self.assertEqual((view["attention"], view["columns"]["working"], view["columns"]["idle"]), ([], [], []))

    def test_turn_done_goes_idle(self):
        view = self.view((None, [term("t1", status="done"), term("t2", status="idle")], snap()))
        self.assertEqual({c["terminal"]: c["turn_done"] for c in view["columns"]["idle"]},
                         {"t1": True, "t2": False})
        self.assertEqual(view["columns"]["working"], [])

    def test_multi_flag(self):
        one = m.tower_view([manual([])], [], NOW)
        two = m.tower_view([manual([]), manual([], "work-pc", False)], [], NOW)
        self.assertEqual((one["multi"], one["machines"]), (False, 1))
        self.assertEqual((two["multi"], two["machines"]), (True, 2))

    def test_view_tolerates_old_remote_rows(self):
        old_flight = {"id": "A", "goal": "舊", "touched_n": 0, "state": "flying", "collision": True}
        landed = {"id": "B", "goal": "舊落地", "touched_n": 0, "state": "landed", "collision": False}
        lost = {"id": "C", "goal": "舊失聯", "touched_n": 0, "state": "lost", "collision": False}
        rows = [m._row("terminal", "main", "終端", "working", app="C", terminal="work-pc/t1", age_s=5,
                       flight=old_flight)]
        orphans = [m._row("flight", "flight", "舊落地", "landed", age_s=7, flight=landed),
                   m._row("flight", "flight", "舊失聯", "lost", age_s=9, flight=lost)]
        view = m.tower_view([manual(rows, "work-pc", False, orphans)], [], NOW)
        self.assertEqual(self.kinds(view), ["collision", "lost"])
        self.assertEqual(view["attention"][0]["with"], [])
        self.assertEqual([c["flight"] for c in view["columns"]["done"]], ["B"])

    def test_reply_only_for_agent_terminals(self):
        sub = m._row("terminal", "sub", "子", "working", terminal="t2")  # 沒有 app
        parent = m._row("terminal", "main", "父", "working", app="C", terminal="t1", subs=[sub])
        waiting = m._row("terminal", "main", "問", "waiting", app="X", terminal="t3")
        machines = [manual([parent, waiting])]
        view = m.tower_view(machines, [], NOW)
        (card_,) = view["columns"]["working"]
        self.assertEqual((card_["reply"], card_["subs"][0]["reply"]), (True, False))
        self.assertEqual([e["reply"] for e in view["attention"]], [True])
        self.assertEqual(m.reply_terminals(machines), {"t1", "t3"})

    def test_reply_false_when_collision_flight_sits_on_plain_shell(self):
        a = flight("A", collisions=["x"], collision_with=[{"flight": "B", "goal": "乙", "files": ["x"]}])
        b_ = flight("B", "/w/harbor-api-b", session="s2", collisions=["x"],
                    collision_with=[{"flight": "A", "goal": "甲", "files": ["x"]}])
        view = self.view((None, [term("t1", app=None), term("t2", "/w/harbor-api-b")],
                          snap(flights=[a, b_], sessions={"t2": "s2"})))
        events = {e["flight"]: e for e in view["attention"]}
        self.assertEqual((events["A"]["terminal"], events["A"]["reply"]), ("t1", False))
        self.assertEqual((events["A"]["with"][0]["terminal"], events["A"]["with"][0]["reply"]), ("t2", True))
        self.assertEqual((events["B"]["reply"], events["B"]["with"][0]["reply"]), (True, False))

    def test_reply_on_blocked_and_lost_events(self):
        lost = flight("L", state="lost", session="s1")
        view = self.view((None, [term("t1", app=None)],
                          snap(flights=[lost], cards=[card("c1", "p-t1", "blocked")], sessions={"t1": "s1"})))
        self.assertEqual([(e["kind"], e["terminal"], e["reply"]) for e in view["attention"]],
                         [("blocked", "t1", False), ("lost", "t1", False)])

    def test_waiting_parent_promotes_working_sub_holding_card(self):
        view = self.view((None, [term("t1", status="blocked", subs=["t2"]), term("t2")],
                          snap(cards=[card("c1", "p-t2")])))
        self.assertEqual([e["terminal"] for e in view["attention"]], ["t1"])
        (card_,) = view["columns"]["working"]
        self.assertEqual((card_["terminal"], card_["card"], card_["reply"]), ("t2", "c1", True))

    def test_waiting_parent_promotes_subs_by_own_state_through_levels(self):
        view = self.view((None, [term("t1", status="blocked", subs=["t2", "t3", "ghost"]),
                                 term("t2", status="blocked", subs=["t4"]),
                                 term("t3", status="idle", app=None, subs=["t5"]),
                                 term("t4"), term("t5", status="blocked")], snap()))
        self.assertEqual(sorted(e["terminal"] for e in view["attention"]), ["t1", "t2", "t5"])
        self.assertEqual(self.terminals(view, "working"), ["t4"])
        self.assertEqual(view["columns"]["idle"], [])  # t3 沒有 app 不成卡，底下的 t5 照樣出事件

    def test_waiting_parent_skips_shell_sub_but_keeps_its_agent_child(self):
        view = self.view((None, [term("t1", status="blocked", subs=["t2"]),
                                 term("t2", app=None, subs=["t3"]), term("t3")], snap()))
        self.assertEqual(self.terminals(view, "working"), ["t3"])
        self.assertEqual(view["columns"]["idle"], [])

    def on_board(self, terminals, **card_kw):
        """回 (卡持有者終端, 該終端是否在塔台分頁上可跳)。"""
        machine = m.build_machine("本機", True, terminals, snap(cards=[card("c1", "p-t2", **card_kw)]),
                                  None, None, now=NOW)
        cards = m.card_board([(None, [card("c1", "p-t2", **card_kw)], machine["card_terminals"])], NOW)
        m.tower_view([machine], cards, NOW)
        return cards[0]["terminal_row"], cards[0]["on_board"]

    def test_card_jump_only_when_holder_terminal_is_on_board(self):
        parent = term("t1", status="blocked", subs=["t2"])
        self.assertEqual(self.on_board([parent, term("t2", app=None)]), ("t2", False))  # shell 子列不提升
        self.assertEqual(self.on_board([term("t2", app=None)]), ("t2", False))
        self.assertEqual(self.on_board([term("t2", app=None)], state="blocked"), ("t2", False))  # 卡住事件列不是終端
        self.assertEqual(self.on_board([parent, term("t2")]), ("t2", True))
        self.assertEqual(self.on_board([term("t2", status="blocked")]), ("t2", True))  # 只在要你處理清單
        self.assertEqual(self.on_board([term("t1", subs=["t2"]), term("t2")]), ("t2", True))  # 收在父卡裡

    def test_agent_sub_under_top_level_shell_stays_on_board(self):
        def tree(status):
            return [term("t1", app=None, subs=["t2"]), term("t2", status=status)]

        view = self.view((None, tree("blocked"), snap()))
        self.assertEqual([(e["kind"], e["terminal"], e["reply"]) for e in view["attention"]],
                         [("waiting", "t2", True)])
        self.assertEqual((view["columns"]["working"], view["columns"]["idle"]), ([], []))
        view = self.view((None, tree("working"), snap()))
        self.assertEqual((view["attention"], self.terminals(view, "working")), ([], ["t2"]))
        for status in ("blocked", "working"):
            self.assertEqual(self.on_board(tree(status)), ("t2", True), status)

    def test_top_level_shell_without_agent_subs_stays_hidden(self):
        view = self.view((None, [term("t1", app=None, status="blocked", subs=["t2"]), term("t2", app=None),
                                 term("t3", app=None)], snap()))
        self.assertEqual((view["attention"], view["columns"]["working"], view["columns"]["idle"]), ([], [], []))

    def test_view_card_carries_worktree(self):
        view = self.view((None, [], snap(flights=[flight("A", "/w/harbor-feat")])))
        (card_,) = view["columns"]["working"]
        self.assertEqual((card_["terminal"], card_["worktree"], card_["reply"]),
                         (None, "/w/harbor-feat", False))

    def test_empty_view_shape(self):
        view = m.tower_view([], [], NOW)
        self.assertEqual(view, m.EMPTY_VIEW)
        self.assertEqual(sorted(view), ["attention", "columns", "done_older", "machines", "multi"])


def herdr(*spaces, details=None):
    """假 runner：herdr-app ls 回指定 space；hc get 依 details（terminal → cwd）回。"""
    listing = [{"name": name, "machine": machine, "tabs": [{"name": "T", "terminals": [
        {"terminal": tid, "status": "idle", "app": "codex"} for tid in tids]}]}
        for name, machine, tids in spaces]
    outputs = {("herdr-app", "ls"): (0, json.dumps({"spaces": listing}), "")}
    for tid, cwd in (details or {}).items():
        body = json.dumps({"cwd": cwd, "title": f"標題 {tid}", "status_ms": 0})
        outputs[("hc", "get", tid)] = (0, body, "")
    return fake(outputs)


def entry():
    return {"snap": None, "error": None, "fetched_at": None, "terminals": {}, "details": {}}


class OrphanWorktree(unittest.TestCase):
    def test_orphan_flight_row_keeps_its_worktree(self):
        flight = {"id": "0911", "goal": "g", "worktree": "/w/harbor-feat", "state": "lost"}
        snap = {"repos": {"r": {"root": "/w/harbor-api", "name": "harbor-api", "flights": [flight]}}}
        column = m.build_machine("本機", True, [], snap, None, None)
        self.assertEqual(column["projects"][0]["orphans"][0]["worktree"], "/w/harbor-feat")


LAUNCHD_OK = {"source": "launchd", "status": "ok", "message": ""}


def hc_result(items):
    return {"source": "hc", "status": "ok", "message": "", "fetched_at": "2026-12-17T07:00:00+00:00",
            "items": items}


def orca_result(items):
    return {"source": "orca", "status": "ok", "message": "", "fetched_at": "2026-12-17T07:00:00+00:00",
            "items": items}


class Board(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(os.path.realpath(temp.name))
        self.repo = self.tmp / "harbor-api"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True, capture_output=True)
        services = self.tmp / "services.json"
        services.write_text(json.dumps([dict(machine="office-pc", name="pr-watch", enabled=True)]), encoding="utf-8")
        # 隔離本機真實的工作卡、session 對照與目前目錄
        for patcher in (patch.dict(os.environ, {"AGENT_TEAM_DIR": str(self.tmp / "team"),
                                                "TOWER_HC_SERVICES": str(services),
                                                "XDG_STATE_HOME": str(self.tmp / "state")}),
                        patch.object(b.os, "getcwd", return_value=str(self.repo)),
                        # 不讀本機真實的 LaunchAgents
                        patch.object(sc, "launchd_items", return_value=(LAUNCHD_OK, [])),
):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.now = datetime.now(timezone.utc)
        s.tower.save_flight(self.repo / ".git/tower", {
            "id": "A", "branch": "main", "worktree": str(self.repo), "state": "flying",
            "beat": self.now.isoformat(), "goal": "目標"})

    def state(self, run, remotes=None, cache=None, orca_store=None):
        result = b.state(run, self.now, {} if cache is None else cache,
                         {} if remotes is None else remotes, orca_store)
        json.dumps(result)
        return result

    def test_parse_snapshot_skips_warning_lines(self):
        body = json.dumps({"schema": 1, "repos": {}})
        self.assertEqual(b.parse_snapshot("warn: x\r\n{舊的\n" + body + "\n"), {"schema": 1, "repos": {}})
        for bad in [json.dumps({"schema": 2}), "", "warn", "{broken"]:
            self.assertIsNone(b.parse_snapshot(bad), bad)

    def test_fetch_remote_command_and_error_message(self):
        calls = []
        def ok(argv):
            calls.append(argv)
            return 0, json.dumps({"schema": 1}), ""
        self.assertEqual(b.fetch_remote(ok, "work-pc", ["C:/src/orchard"]), ({"schema": 1}, None))
        self.assertEqual(calls, [["hc", "exec", "--on", "work-pc", "--", "python", b.REMOTE_BOARD,
                                  "--snapshot", "--repos", "C:/src/orchard"]])
        message = "work-pc 的 agent-ops 版本不符或未裝"
        for output in [(1, "", "not found"), (0, "garbage", ""), (1, json.dumps({"schema": 1}), "")]:
            self.assertEqual(b.fetch_remote(lambda argv: output, "work-pc", []), (None, message))
        self.assertEqual(b.fetch_remote(lambda argv: (124, "", "timeout"), "work-pc", []),
                         (None, "work-pc 的遠端抓取逾時"))

    def test_fetch_remote_falls_back_to_python3(self):
        # macOS 只有 python3：python 找不到時改用 python3 再試一次
        calls = []
        def mac(argv):
            calls.append(argv[5])
            return (0, json.dumps({"schema": 1}), "") if argv[5] == "python3" else (127, "", "not found")
        self.assertEqual(b.fetch_remote(mac, "mac", []), ({"schema": 1}, None))
        self.assertEqual(calls, ["python", "python3"])

    def test_main_stops_poller(self):
        class Server:
            server_address = ("127.0.0.1", 1)
            def serve_forever(self):
                raise KeyboardInterrupt
            def server_close(self):
                pass
        with patch.object(b, "make_server", return_value=Server()) as make, \
                patch.object(b, "RemotePoller") as poller, patch.object(sc, "OrcaPoller") as orca, \
                patch.object(sc, "HcPoller") as hc, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(b.main(["--no-open"]), 0)
        poller.return_value.stop.assert_called_once_with()
        orca.return_value.stop.assert_called_once_with()
        hc.return_value.stop.assert_called_once_with()
        store = orca.call_args.args[1]
        self.assertIs(hc.call_args.args[1], store)
        self.assertIs(make.call_args.args[4], store)  # 輪詢與 server 共用同一份 store

    def test_state_includes_schedules(self):
        failed = {"source": "launchd", "id": "com.plugharbor.a", "state": "failed", "next_run": None}
        store = {"orca": orca_result([{"source": "orca", "id": "o1", "state": "ok",
                                       "next_run": "2026-12-18T09:00:00+08:00"}])}
        with patch.object(sc, "launchd_items", return_value=(LAUNCHD_OK, [failed])) as launchd:
            result = self.state(lambda argv: (127, "", ""), orca_store=store)
        schedules = result["schedules"]
        self.assertEqual(schedules["alert"], 1)
        self.assertEqual([i["id"] for i in schedules["items"]], ["com.plugharbor.a", "o1"])
        self.assertEqual([src["source"] for src in schedules["sources"]], ["launchd", "orca", "hc"])
        self.assertIsNone(schedules["sources"][0]["fetched_at"])
        self.assertNotIn("items", schedules["sources"][1])
        self.assertEqual(schedules["sources"][1]["fetched_at"], "2026-12-17T07:00:00+00:00")
        passed_now = launchd.call_args.args[1]
        self.assertIsNotNone(passed_now.tzinfo)
        self.assertEqual(passed_now.utcoffset(), self.now.astimezone().utcoffset())

    def test_hc_alert_counts(self):
        failed = {"source": "hc", "id": "m/t1", "state": "failed", "next_run": None}
        stopped = {"source": "hc", "id": "m/t2", "state": "stopped", "next_run": None}
        for rows, alert in (([failed], 1), ([stopped], 0), ([failed, stopped], 1)):
            with self.subTest(rows=[r["state"] for r in rows]):
                store = {"hc": hc_result(rows)}
                self.assertEqual(self.state(lambda argv: (127, "", ""), orca_store=store)["schedules"]["alert"], alert)

    def test_hc_failure_keeps_others(self):
        item = {"source": "launchd", "id": "com.plugharbor.a", "state": "ok", "next_run": None}
        orca = orca_result([{"source": "orca", "id": "o1", "state": "ok", "next_run": None}])

        def runner(ls):
            return lambda argv: ls if argv == sc.HC_LS else (127, "", "")

        def boom(argv):
            raise RuntimeError("壞了")

        def polled(run):  # 背景輪詢跑一輪後的 store["hc"]
            store = {}
            poller = sc.HcPoller(run, store, tick=0.01)
            poller.start()
            self.addCleanup(poller.join, 5)
            deadline = time.monotonic() + 5
            while "hc" not in store and time.monotonic() < deadline:
                time.sleep(0.01)
            poller.stop()
            return store["hc"]

        with patch.object(sc, "launchd_items", return_value=(LAUNCHD_OK, [item])):
            baseline = len(self.state(lambda argv: (127, "", ""), orca_store={"orca": orca})["errors"])
            cases = [("例外", polled(boom), "unavailable"),
                     ("exit 1", sc.hc_fetch(runner((1, "", "down"))), "unavailable"),
                     ("exit 127", sc.hc_fetch(runner((127, "", ""))), "not_installed")]
            for label, hc_store, status in cases:
                with self.subTest(label):
                    result = self.state(lambda argv: (127, "", ""), orca_store={"orca": orca, "hc": hc_store})
                    schedules = result["schedules"]
                    self.assertEqual(sorted(i["id"] for i in schedules["items"]), ["com.plugharbor.a", "o1"])
                    self.assertEqual(len(result["errors"]), baseline)
                    hc = schedules["sources"][2]
                    self.assertEqual(hc["status"], status)
                    self.assertNotIn("items", hc)
                    if status == "not_installed":
                        self.assertEqual(hc["message"], "未安裝 hc")
                    else:
                        self.assertTrue(hc["message"].startswith("hc 讀不到（"), hc["message"])

    def test_items_have_machine(self):
        launchd = {"source": "launchd", "id": "com.plugharbor.a", "state": "ok", "next_run": None}
        live = [{"address": "office-pc/t10d", "agent": "pwsh", "name": "pr-watch", "state": "live"}]
        run = lambda argv: (0, json.dumps({"terminals": live}), "") if argv == sc.HC_LS else (127, "", "")
        store = {"orca": orca_result([{"source": "orca", "id": "o1", "state": "ok", "next_run": None}]),
                 "hc": sc.hc_fetch(run)}
        with patch.object(sc, "launchd_items", return_value=(LAUNCHD_OK, [launchd])):
            items = {i["id"]: i for i in self.state(lambda argv: (127, "", ""), orca_store=store)["schedules"]["items"]}
        self.assertEqual(items["com.plugharbor.a"]["machine"], "本機")
        self.assertEqual(items["o1"]["machine"], "本機")
        hc = items["office-pc/t10d"]
        self.assertEqual((hc["machine"], hc["rule"], hc["next_run"], hc["last_run"]),
                         ("office-pc", "常駐", None, None))

    def test_request_never_calls_hc(self):
        calls = []
        def run(argv):
            calls.append(argv)
            return 127, "", ""
        schedules = self.state(run, orca_store={})["schedules"]
        self.assertEqual([c for c in calls if c[0] == "hc"], [])
        self.assertEqual(schedules["sources"][2],
                         {"source": "hc", "status": "pending", "message": "讀取中", "fetched_at": None})

    def test_orca_pending_before_first_fetch(self):
        schedules = self.state(lambda argv: (127, "", ""), orca_store={})["schedules"]
        self.assertEqual(schedules["sources"][1],
                         {"source": "orca", "status": "pending", "message": "讀取中", "fetched_at": None})

    def test_state_survives_schedule_failure(self):
        with patch.object(sc, "launchd_items", side_effect=RuntimeError("壞了")):
            result = self.state(lambda argv: (127, "", ""))
        self.assertEqual([p["name"] for p in result["machines"][0]["projects"]], ["harbor-api"])
        self.assertIn("cards", result)
        self.assertEqual(result["schedules"]["sources"][0]["status"], "unavailable")
        self.assertEqual(result["schedules"]["items"], [])

    def test_launchd_failure_keeps_orca(self):
        store = {"orca": orca_result([{"source": "orca", "id": "o1", "state": "ok", "next_run": None}])}
        with patch.object(sc, "launchd_items", side_effect=RuntimeError("壞了")):
            result = self.state(lambda argv: (127, "", ""), orca_store=store)
        schedules = result["schedules"]
        self.assertEqual([i["id"] for i in schedules["items"]], ["o1"])
        self.assertEqual(schedules["sources"][0]["status"], "unavailable")
        self.assertIn("壞了", schedules["sources"][0]["message"])

    def test_orca_unavailable_not_in_errors(self):
        item = {"source": "launchd", "id": "com.plugharbor.a", "state": "ok", "next_run": None}
        store = {"orca": {"source": "orca", "status": "unavailable", "message": "Orca 未連線",
                          "fetched_at": "2026-12-17T07:00:00+00:00", "items": []}}
        with patch.object(sc, "launchd_items", return_value=(LAUNCHD_OK, [item])):
            result = self.state(lambda argv: (127, "", ""), orca_store=store)
        self.assertEqual([i["id"] for i in result["schedules"]["items"]], ["com.plugharbor.a"])
        self.assertFalse([e for e in result["errors"] if "Orca" in e])

    def test_state_does_not_wait_for_orca(self):
        release = threading.Event()
        self.addCleanup(release.set)
        def blocked(argv):
            release.wait(10)
            return 127, "", ""
        store = {}
        poller = sc.OrcaPoller(blocked, store, tick=0.01)
        poller.start()
        self.addCleanup(poller.join, 5)
        self.addCleanup(poller.stop)
        started = time.monotonic()
        result = self.state(lambda argv: (127, "", ""), orca_store=store)
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(result["schedules"]["sources"][1]["status"], "pending")
        self.assertEqual([p["name"] for p in result["machines"][0]["projects"]], ["harbor-api"])

    def test_state_without_herdr(self):
        result = self.state(lambda argv: (127, "", ""))
        self.assertEqual((result["schema"], result["herdr"], result["errors"]), (1, "unavailable", []))
        (local,) = result["machines"]
        self.assertEqual((local["name"], local["local"]), ("本機", True))
        self.assertEqual([p["name"] for p in local["projects"]], ["harbor-api"])  # 目前目錄的 repo
        self.assertEqual(len(result["view"]["columns"]["working"]), 1)  # 目前目錄 repo 的飛行中航班
        self.assertEqual(datetime.fromisoformat(result["generated_at"]), self.now.replace(microsecond=0))

    def test_state_has_view_not_kpi(self):
        result = self.state(lambda argv: (127, "", ""))
        self.assertIn("view", result)
        self.assertNotIn("kpi", result)
        self.assertEqual(result["view"]["machines"], 1)

    def test_state_reports_broken_herdr(self):
        for output in [(0, "warning", ""), (124, "", "timeout")]:
            result = self.state(lambda argv: output)
            self.assertEqual((result["herdr"], len(result["errors"])), ("unavailable", 1))

    def test_state_merges_local_and_remote(self):
        run = herdr(("harbor", None, ["t1"]), ("orchard", "work-pc", ["work-pc/t9", "work-pc/t10"]),
                    ("quarry", "home-pc", ["home-pc/t2"]),
                    details={"t1": str(self.repo), "work-pc/t9": "C:/src/orchard",
                             "work-pc/t10": "C:/src/orchard"})
        remotes = {"gone-pc": entry()}
        first = self.state(run, remotes)
        self.assertEqual((first["herdr"], first["errors"]), ("ok", []))
        self.assertEqual([(x["name"], x["local"]) for x in first["machines"]],
                         [("本機", True), ("work-pc", False), ("home-pc", False)])
        self.assertEqual(first["machines"][0]["projects"][0]["worktrees"][0]["rows"][0]["title"], "標題 t1")
        self.assertEqual(sorted(remotes), ["home-pc", "work-pc"])
        self.assertEqual(remotes["work-pc"]["terminals"], {"work-pc/t9": "idle", "work-pc/t10": "idle"})
        detail = {"cwd": "C:/src/orchard", "title": "遠端標題", "status_ms": 0}
        remotes["work-pc"]["details"] = {"work-pc/t9": detail, "work-pc/t10": detail}
        flights = [flight("R", "C:/src/orchard")]
        remote_snap = snap(paths={}, repos={
            "k": {"root": "C:/src/orchard", "name": "orchard", "flights": flights}})
        remote_snap["errors"] = ["航班檔壞了"]
        remotes["work-pc"].update(snap=remote_snap, fetched_at="2026-01-02T03:00:00+00:00")
        remotes["home-pc"].update(error="home-pc 的 agent-ops 版本不符或未裝")
        second = self.state(run, remotes)
        _, work, home = second["machines"]
        self.assertEqual(work["fetched_at"], "2026-01-02T03:00:00+00:00")
        self.assertEqual([p["name"] for p in work["projects"]], ["orchard"])
        self.assertIn("遠端標題", json.dumps(work, ensure_ascii=False))
        self.assertEqual(home["error"], "home-pc 的 agent-ops 版本不符或未裝")
        self.assertEqual([p["name"] for p in home["projects"]], ["quarry"])
        self.assertEqual(second["errors"], ["work-pc：航班檔壞了", "home-pc 的 agent-ops 版本不符或未裝"])
        # Herdr 暫時讀不到時保留遠端資料
        self.state(lambda argv: (124, "", ""), remotes)
        self.assertEqual(sorted(remotes), ["home-pc", "work-pc"])

    def test_state_cards_local_and_remote(self):
        team = self.tmp / "team"
        (team / "cards").mkdir(parents=True)
        s.teamlib.save_card(team, s.teamlib.blank_card("a--a", str(self.repo), "本機卡", self.now))
        remote_card = {"id": "c--c", "repo": "C:/src/orchard", "title": "遠端卡", "state": "active",
                       "status": "active", "updated": s.teamlib.iso(self.now)}  # 舊版快照沒有 sections
        remotes = {"work-pc": {**entry(), "snap": {**snap(paths={}, repos={}), "cards": [remote_card]}}}
        result = self.state(herdr(("orchard", "work-pc", ["work-pc/t9"])), remotes)
        cards = {c["id"]: c for c in result["cards"]}
        self.assertEqual(len(result["cards"]), 2)
        self.assertEqual((cards["a--a"]["machine"], cards["c--c"]["machine"]), (None, "work-pc"))
        self.assertTrue(cards["c--c"]["outdated"])

    def test_state_cards_failure_is_reported(self):
        with patch.object(b.m, "card_board", side_effect=ValueError("壞")):
            result = self.state(herdr(("harbor", None, ["t1"]), details={"t1": str(self.repo)}))
        self.assertEqual(result["cards"], [])
        self.assertTrue(any("工作卡整理" in e for e in result["errors"]), result["errors"])
        self.assertEqual([p["name"] for p in result["machines"][0]["projects"]], ["harbor-api"])

    def test_state_passes_status_to_detail_cache(self):
        cache = {}
        self.state(herdr(("harbor", None, ["t1"]), details={"t1": str(self.repo)}), cache=cache)
        self.assertEqual(cache[("status", "t1")], "idle")

    def test_state_cache_drops_closed_terminals(self):
        cache = {"t0": {}, ("status", "t0"): "idle"}
        run = herdr(("harbor", None, ["t1"]), details={"t1": str(self.repo)})
        self.state(lambda argv: (124, "", ""), cache=cache)
        self.assertIn("t0", cache)  # Herdr 暫時讀不到時不清
        self.state(run, cache=cache)
        self.assertEqual(set(cache), {"t1", ("status", "t1")})

    def test_state_source_exceptions_become_errors(self):
        run = herdr(("harbor", None, ["t1"]), ("orchard", "work-pc", ["work-pc/t9"]))
        def boom(*args, **kwargs):
            raise RuntimeError("壞了")
        for target, name in [(b.s, "herdr_terminals"), (b.s, "terminal_detail"), (b.s, "collect_local"),
                             (b.m, "build_machine"), (b.m, "tower_view")]:
            with patch.object(target, name, boom):
                result = self.state(run)
            self.assertTrue(any("壞了" in e for e in result["errors"]), name)
            self.assertIn("view", result)
        # 遠端快照形狀不對：該欄退回只顯示終端
        remotes = {"work-pc": {**entry(), "snap": {"schema": 1, "repos": {"k": {}}}}}
        result = self.state(run, remotes)
        self.assertEqual([p["name"] for p in result["machines"][1]["projects"]], ["orchard"])
        self.assertEqual(len(result["errors"]), 1)

    def test_snapshot_cli(self):
        script = str(Path(b.__file__).resolve())
        env = {**os.environ, "PYTHONIOENCODING": "cp950"}
        for extra, expected in [(["--repos", str(self.repo)], ["harbor-api"]), (["--repos"], []), ([], [])]:
            done = subprocess.run([sys.executable, script, "--snapshot", *extra], capture_output=True,
                                  env=env, cwd=str(self.tmp), timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            data = json.loads(done.stdout.decode("ascii"))
            self.assertEqual(data["schema"], 1)
            self.assertEqual([r["name"] for r in data["repos"].values()], expected)

    def arm(self, server, terminals=(), sources=(), shells=()):
        """假裝已取過 state：terminals 跑著 AI app、shells 是一般終端、sources 是航班的 (機器, repo)。"""
        def column(machine, rows):
            return {"name": machine or "本機", "local": machine is None,
                    "projects": [{"worktrees": [], "orphans": rows}]}
        rows = [m._row("terminal", "main", a, "idle", app="C", terminal=a) for a in terminals]
        rows += [m._row("terminal", "main", a, "idle", terminal=a) for a in shells]
        columns = [column(None, rows)]
        for machine, repo in sources:
            columns.append(column(machine, [m._row("flight", "main", "f", "flying", flight={"repo": repo})]))
        server.snapshot = {"machines": columns}

    def serve(self, orca_store=None, run=None, armed=True):
        server = b.make_server(0, run or (lambda argv: (127, "", "")), {}, {}, orca_store)
        if armed:
            self.arm(server, ["t1", "work-pc/t9", "office-pc/t10d", "a.b_c/t0"],
                     [(None, str(self.repo)), ("work-pc", "C:/src/orchard"), ("mac", str(self.repo))])
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return server

    def request(self, server, path, method="GET", host=None, body=None, headers=None):
        port = server.server_address[1]
        merged = {"Host": host} if host else {}
        merged.update(headers or {})
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                         headers=merged, data=body)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=10) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read()

    def post(self, server, path, payload, token=True, origin=True, host=None, raw=None):
        port = server.server_address[1]
        headers = {"Content-Type": "application/json"}
        if token is True:
            headers["X-Tower-Token"] = server.token
        elif token:
            headers["X-Tower-Token"] = token
        if origin is True:
            headers["Origin"] = f"http://127.0.0.1:{port}"
        elif origin:
            headers["Origin"] = origin
        body = raw if raw is not None else json.dumps(payload).encode("utf-8")
        status, data = self.request(server, path, "POST", host=host, body=body, headers=headers)
        try:
            return status, json.loads(data)
        except ValueError:
            return status, data

    def screen(self, server, addr="t1", token=True, headers=None):
        query = "" if addr is None else "?" + urllib.parse.urlencode({"terminal": addr})
        sent = {} if not token else {"X-Tower-Token": server.token if token is True else token}
        return self.request(server, "/api/screen" + query, headers={**sent, **(headers or {})})

    def raw(self, server, method, path, headers, body=b"", shutdown=False):
        """自己組請求：同名 header 可重複，Host 也由呼叫端給。回狀態碼。"""
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        self.addCleanup(conn.close)
        conn.putrequest(method, path, skip_host=True)
        for name, value in headers:
            conn.putheader(name, value)
        conn.endheaders()
        if body:
            conn.send(body)
        if shutdown:
            conn.sock.shutdown(socket.SHUT_WR)
        return conn.getresponse().status

    def recorder(self, reply=(0, "", "")):
        calls = []

        def run(argv):
            calls.append(list(argv))
            return reply(argv) if callable(reply) else reply
        return run, calls

    def test_html_served(self):
        server = self.serve()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        with opener.open(url, timeout=10) as response:
            status, kind, body = response.status, response.headers["Content-Type"], response.read()
        self.assertEqual((status, kind), (200, "text/html; charset=utf-8"))
        text = body.decode("utf-8")
        self.assertIn('id="attn"', text)
        self.assertIn('id="cols"', text)
        self.assertNotIn('id="kpis"', text)
        self.assertIn("tower-theme", text)
        self.assertIn('<link rel="icon" href="data:,">', text)

    def test_fixtures_match_view_schema(self):
        for name in ("view-multi", "view-single"):
            path = Path(__file__).parent / "fixtures" / f"{name}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(set(data["view"]), set(m.EMPTY_VIEW), name)
            self.assertEqual(set(data["view"]["columns"]), set(m.EMPTY_VIEW["columns"]), name)
            self.assertNotIn("kpi", data)
            self.assertEqual(data["view"]["multi"], name == "view-multi")
            view = data["view"]
            rebuilt = m.tower_view(data["machines"], data["cards"], datetime.fromisoformat(data["generated_at"]))
            self.assertEqual(view, rebuilt, name)  # 欄位增減時 fixtures 要跟著重產

    def test_html_reply_and_copy_wiring(self):
        # 行為以瀏覽器實測為準；這裡只防接線被整段拿掉
        text = (Path(__file__).parent / "board.html").read_text(encoding="utf-8")
        for needle in ("e.reply", "p.reply", "dispose()", "setEnabled(", "c.worktree", "'hc attach ' + c.terminal"):
            self.assertIn(needle, text)

    def test_html_conflict_panel_follows_latest_view(self):
        text = (Path(__file__).parent / "board.html").read_text(encoding="utf-8")
        render = text.split("function renderTower() {", 1)[1].split("\n}", 1)[0]
        self.assertIn("syncConflict()", render)  # 每輪輪詢都重判
        party = text.split("function partyRow(", 1)[1].split("\nfunction showConflict", 1)[0]
        self.assertIn("syncConflict()", party)  # 面板剛開時也要判
        sync = text.split("function syncConflict() {", 1)[1].split("\n}", 1)[0]
        self.assertIn("replyTargets(view)", sync)
        self.assertIn("panel.setEnabled(targets.has(panel.terminal))", sync)

    def test_html_card_jump_or_copy_attach(self):
        text = (Path(__file__).parent / "board.html").read_text(encoding="utf-8")
        modal = text.split("function renderModal() {", 1)[1].split("\n}", 1)[0]
        for needle in ("card.on_board ? '跳到終端' : '複製 attach'", "'hc attach ' + card.terminal_row",
                       "jumpTo(card.terminal_row)"):
            self.assertIn(needle, modal)

    ID1, ID2 = "20261221-0930-ab12", "20261221-0931-cd34"

    def test_html_has_token(self):
        server = self.serve()
        self.assertTrue(server.token)
        status, body = self.request(server, "/")
        text = body.decode("utf-8")
        self.assertIn(f"const TOKEN = '{server.token}';", text)
        self.assertNotIn("__TOWER_TOKEN__", text)

    def test_post_requires_token(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        port = server.server_address[1]
        payload = {"terminal": "t1", "text": "hi"}
        cases = [dict(token=False), dict(token="wrong"), dict(origin="http://evil.example"),
                 dict(origin=f"http://127.0.0.1:{port + 1}"), dict(origin=False)]
        for case in cases:
            self.assertEqual(self.post(server, "/api/send", payload, **case)[0], 403, case)
        self.assertEqual(self.post(server, "/api/send", payload, origin=f"http://localhost:{port}")[0], 200)
        self.assertEqual(len(calls), 1)  # 只有最後一個合法請求進到 runner

    def test_post_rejects_bad_host(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        port = server.server_address[1]
        for host in [f"evil.example:{port}", "127.0.0.1", f"127.0.0.1:{port + 1}"]:
            status, _ = self.post(server, "/api/send", {"terminal": "t1", "text": "x"}, host=host)
            self.assertEqual(status, 403, host)
        self.assertEqual(calls, [])

    def test_send_passes_text_verbatim(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        text = '選 2，"對"\n第二行'
        self.assertEqual(self.post(server, "/api/send", {"terminal": "work-pc/t9", "text": text}),
                         (200, {"ok": True}))
        self.assertEqual(calls, [["hc", "send", "work-pc/t9", "--", text]])
        for bad in ["", "x" * 4001, "a\x00b", 5, None]:
            self.assertEqual(self.post(server, "/api/send", {"terminal": "t1", "text": bad})[0], 400, bad)
        self.assertEqual(self.post(server, "/api/send", {"terminal": "t1", "text": "x" * 4000})[0], 200)
        self.assertEqual(len(calls), 2)

    def test_send_text_starting_with_dash(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        self.assertEqual(self.post(server, "/api/send", {"terminal": "t1", "text": "-1"}), (200, {"ok": True}))
        self.assertEqual(calls, [["hc", "send", "t1", "--", "-1"]])

    def test_send_reports_hc_failure(self):
        run, calls = self.recorder((1, "", "no such terminal\nmore"))
        server = self.serve(run=run)
        status, body = self.post(server, "/api/send", {"terminal": "t1", "text": "x"})
        self.assertEqual((status, body), (502, {"error": "no such terminal"}))

    def test_keys_whitelist(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        self.assertEqual(self.post(server, "/api/keys", {"terminal": "t1", "keys": ["1"]}), (200, {"ok": True}))
        self.assertEqual(calls, [["hc", "keys", "t1", "1"]])
        every = [*"0123456789", "up", "down", "enter", "esc", "tab"]
        for key in every:
            self.assertEqual(self.post(server, "/api/keys", {"terminal": "t1", "keys": [key]})[0], 200, key)
        before = len(calls)
        for bad in [["ctrl+c"], ["1"] * 11, [], "1", [1], ["Up"], ["1", "ctrl+c"]]:
            self.assertEqual(self.post(server, "/api/keys", {"terminal": "t1", "keys": bad})[0], 400, bad)
        self.assertEqual(self.post(server, "/api/keys", {"terminal": "t1", "keys": ["1"] * 10})[0], 200)
        self.assertEqual(len(calls), before + 1)

    def test_bad_terminal_address(self):
        run, calls = self.recorder((0, json.dumps({"text": "x"}), ""))
        server = self.serve(run=run)
        bads = ["t1;rm", "../t1", "./t1", "a/b/t1", "t1\n", "", "T1", "x/", "t" + "1" * 9, "-x/t1", "--json/t1"]
        for addr in bads:
            self.assertEqual(self.post(server, "/api/send", {"terminal": addr, "text": "x"})[0], 400, addr)
            self.assertEqual(self.post(server, "/api/keys", {"terminal": addr, "keys": ["1"]})[0], 400, addr)
            self.assertEqual(self.screen(server, addr)[0], 400, addr)
        self.assertEqual(self.screen(server, None)[0], 400)
        self.assertEqual(self.post(server, "/api/send", {"text": "x"})[0], 400)
        self.assertEqual(calls, [])
        for good in ["t1", "work-pc/t9", "office-pc/t10d", "a.b_c/t0"]:
            self.assertEqual(self.post(server, "/api/keys", {"terminal": good, "keys": ["1"]})[0], 200, good)

    def test_bad_body(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        self.assertEqual(self.post(server, "/api/send", None, raw=b"not json")[0], 400)
        self.assertEqual(self.post(server, "/api/send", None, raw=b"[1]")[0], 400)
        self.assertEqual(self.post(server, "/api/send", None, raw=b"\xff\xfe")[0], 400)
        big = json.dumps({"terminal": "t1", "text": "x" * 70000}).encode("utf-8")
        self.assertEqual(self.post(server, "/api/send", None, raw=big)[0], 400)
        self.assertEqual(self.post(server, "/api/nope", {})[0], 404)
        self.assertEqual(calls, [])

    def test_bad_content_length(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        port = server.server_address[1]
        for length in ["5_0", "+5", "-5", "", "0x5"]:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.putrequest("POST", "/api/send")
            conn.putheader("X-Tower-Token", server.token)
            conn.putheader("Origin", f"http://127.0.0.1:{port}")
            conn.putheader("Content-Length", length)
            conn.endheaders()
            conn.send(b'{"terminal":"t1","text":"x"}')
            response = conn.getresponse()
            self.assertEqual(response.status, 400, length)
            conn.close()
        self.assertEqual(calls, [])

    def test_oversized_content_length_is_400(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        body = b'{"terminal":"t1","text":"x"}'
        for length in ["9" * 5000, "1" * 60000, "65537"]:
            headers = self.good_headers(server, body)[:3] + [("Content-Length", length)]
            self.assertEqual(self.raw(server, "POST", "/api/send", headers, body), 400, len(length))
        self.assertEqual(calls, [])

    def test_deeply_nested_json_is_400(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        for raw in (b"[" * 60000, b'{"a":' * 12000):
            for path in ("/api/send", "/api/keys", "/api/release"):
                self.assertEqual(self.post(server, path, None, raw=raw)[0], 400, (path, raw[:5]))
        self.assertEqual(calls, [])

    def test_release_repo_must_be_absolute_and_exact(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        relative = ["repo", "./repo", "..", "C:repo"]
        self.arm(server, sources=[(None, r) for r in relative] + [(None, str(self.repo))])
        for repo in relative:  # 就算快照裡是這個值也不收
            self.assertEqual(self.release(server, repo=repo)[0], 400, repo)
        for repo in (str(self.repo) + "/", str(self.repo) + "/.", str(self.repo.parent) + "/x/../" + self.repo.name):
            self.assertEqual(self.release(server, repo=repo)[0], 400, repo)
        self.assertEqual(calls, [])
        self.assertEqual(self.release(server)[0], 200)

    def test_screen_requires_token_before_running(self):
        run, calls = self.recorder((0, json.dumps({"text": "x"}), ""))
        server = self.serve(run=run)
        for token in (False, "wrong"):
            self.assertEqual(self.screen(server, token=token)[0], 403, token)
        self.assertEqual(self.screen(server, "../t1", token=False)[0], 403)
        self.assertEqual(calls, [])
        self.assertEqual(self.screen(server)[0], 200)  # 同源 GET 不帶 Origin 也可
        self.assertEqual(len(calls), 1)

    def test_page_get_sends_token(self):
        page = b.PAGE.read_text(encoding="utf-8")
        self.assertIn("{cache: 'no-store', headers: {'X-Tower-Token': TOKEN}}", page)

    def test_responses_forbid_framing(self):
        server = self.serve()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        with opener.open(url, timeout=10) as response:
            self.assertEqual(response.headers.get_all("Content-Security-Policy"), ["frame-ancestors 'none'"])
            self.assertEqual(response.headers.get_all("X-Frame-Options"), ["DENY"])

    def good_headers(self, server, body):
        port = server.server_address[1]
        return [("Host", f"127.0.0.1:{port}"), ("Origin", f"http://127.0.0.1:{port}"),
                ("X-Tower-Token", server.token), ("Content-Length", str(len(body)))]

    def test_rejects_duplicate_sensitive_headers(self):
        run, calls = self.recorder((0, json.dumps({"text": "x"}), ""))
        server = self.serve(run=run)
        body = b'{"terminal":"t1","text":"x"}'
        good = self.good_headers(server, body)
        for name, value in good:
            self.assertEqual(self.raw(server, "POST", "/api/send", good + [(name, value)], body), 400, name)
        for name, value in good[:3]:
            self.assertEqual(self.raw(server, "GET", "/api/screen?terminal=t1", good[:3] + [(name, value)]),
                             400, name)
        self.assertEqual(calls, [])
        self.assertEqual(self.raw(server, "POST", "/api/send", good, body), 200)

    def test_rejects_transfer_encoding(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        body = b'{"terminal":"t1","text":"x"}'
        for value in ("chunked", "identity", ""):
            headers = self.good_headers(server, body) + [("Transfer-Encoding", value)]
            self.assertEqual(self.raw(server, "POST", "/api/send", headers, body), 400, value)
        self.assertEqual(calls, [])

    def test_rejects_short_body(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        body = b'{"terminal":"t1","text":"x"}'  # 本身是完整 JSON，但比宣告的短
        headers = self.good_headers(server, body + b" " * 10)
        self.assertEqual(self.raw(server, "POST", "/api/send", headers, body, shutdown=True), 400)
        self.assertEqual(calls, [])

    def test_reply_needs_snapshot(self):
        run, calls = self.recorder()
        server = self.serve(run=run, armed=False)
        for path, payload in [("/api/send", {"terminal": "t1", "text": "x"}),
                              ("/api/keys", {"terminal": "t1", "keys": ["1"]})]:
            self.assertEqual(self.post(server, path, payload)[0], 409, path)
        self.assertEqual(self.release(server)[0], 409)
        self.assertEqual(calls, [])

    def test_reply_only_to_agent_terminals_in_snapshot(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        self.arm(server, ["t1"], shells=["t2"])
        for addr in ("t2", "t3", "work-pc/t1"):
            self.assertEqual(self.post(server, "/api/send", {"terminal": addr, "text": "x"})[0], 409, addr)
            self.assertEqual(self.post(server, "/api/keys", {"terminal": addr, "keys": ["1"]})[0], 409, addr)
        self.assertEqual(calls, [])

    def test_state_request_sets_reply_targets_and_release_sources(self):
        sent = []
        listing = herdr(("harbor", None, ["t1"]), details={"t1": str(self.repo)})

        def run(argv):
            if argv[:2] in (["hc", "send"], ["hc", "keys"]):
                sent.append(argv)
                return 0, "", ""
            return listing(argv)
        server = self.serve(run=run, armed=False)
        self.assertEqual(self.request(server, "/api/state")[0], 200)
        payload = {"terminal": "t1", "text": "x"}
        self.assertEqual(self.post(server, "/api/send", payload)[0], 200)
        self.assertEqual(len(sent), 1)
        root = str(self.repo)
        with patch.object(b, "_release_one", return_value=(0, "", "")) as release:
            self.assertEqual(self.release(server, repo=root)[0], 200)
            for fields in [dict(repo="."), dict(repo=os.path.relpath(root)), dict(repo=root + "/x"),
                           dict(machine="work-pc", repo=root)]:
                self.assertEqual(self.release(server, **fields)[0], 400, fields)
            self.assertEqual(release.call_count, 1)
            # 組裝失敗就沒有授權依據：t1 可能已回到 shell，一律 409、不下任何指令
            with patch.object(b, "state", side_effect=RuntimeError("壞了")):
                self.request(server, "/api/state")
            self.assertIsNone(server.snapshot)
            self.assertEqual(self.post(server, "/api/send", payload)[0], 409)
            self.assertEqual(self.post(server, "/api/keys", {"terminal": "t1", "keys": ["1"]})[0], 409)
            self.assertEqual(self.release(server, repo=root)[0], 409)
            self.assertEqual(release.call_count, 1)
        self.assertEqual(len(sent), 1)

    def test_state_publish_shares_lock_with_assembly(self):
        # 組裝、序列化、發布或清空快照要在同一段互斥內：A 組好舊資料後暫停，B 組裝失敗清空快照，
        # A 恢復後不能把舊授權寫回（審查 P1-1 的交錯順序）
        server = self.serve()
        good = {"schema": 1, "machines": [], "cards": [], "view": m.EMPTY_VIEW}
        calls = {"n": 0}

        def fake_state(*_args, **_kw):
            calls["n"] += 1
            if calls["n"] == 1:
                return good
            raise RuntimeError("壞了")

        gate, entered = threading.Event(), threading.Event()
        real_dumps = b.json.dumps

        def slow_dumps(obj, *a, **kw):
            if obj is good:
                entered.set()
                gate.wait(10)
            return real_dumps(obj, *a, **kw)

        with patch.object(b, "state", side_effect=fake_state), patch.object(b.json, "dumps", side_effect=slow_dumps):
            a = threading.Thread(target=self.request, args=(server, "/api/state"), daemon=True)
            a.start()
            self.assertTrue(entered.wait(10))
            bt = threading.Thread(target=self.request, args=(server, "/api/state"), daemon=True)
            bt.start()
            bt.join(0.5)
            gate.set()
            a.join(10)
            bt.join(10)
        self.assertIsNone(server.snapshot)

    def test_screen_packs_blank_lines(self):
        text = "a  \n\n\n\n b\t\n" + "\n".join(f"l{i}" for i in range(40))
        run, calls = self.recorder((0, json.dumps({"text": text}), ""))
        server = self.serve(run=run)
        status, body = self.screen(server, "work-pc/t9")
        self.assertEqual(status, 200)
        lines = json.loads(body)["lines"]
        self.assertEqual(lines, [f"l{i}" for i in range(10, 40)])
        self.assertEqual(calls, [["hc", "read", "work-pc/t9", "--json"]])
        run, _ = self.recorder((0, json.dumps({"text": "a  \n\n\n\n b\t\nc"}), ""))
        server = self.serve(run=run)
        self.assertEqual(json.loads(self.screen(server)[1])["lines"],
                         ["a", "", " b", "c"])

    def test_screen_reports_hc_failure(self):
        for reply in [(1, "", "terminal gone\nx"), (0, "garbage", ""), (0, json.dumps({"x": 1}), "")]:
            run, _ = self.recorder(reply)
            server = self.serve(run=run)
            status, body = self.screen(server)
            self.assertEqual(status, 502, reply)
            self.assertTrue(json.loads(body)["error"], reply)
        run, _ = self.recorder((1, "", "terminal gone\nx"))
        self.assertEqual(json.loads(self.screen(self.serve(run=run))[1]),
                         {"error": "terminal gone"})

    def release(self, server, **fields):
        payload = {"machine": None, "repo": str(self.repo), "ids": [self.ID1], **fields}
        return self.post(server, "/api/release", payload)

    def test_release_local_and_remote_argv(self):
        run, calls = self.recorder((0, "", ""))
        server = self.serve(run=run)
        status, body = self.release(server, ids=[self.ID1, self.ID2])
        self.assertEqual((status, body), (200, {"released": [self.ID1, self.ID2], "refused": []}))
        tower = str(Path(b.__file__).resolve().with_name("tower.py"))
        self.assertEqual(calls, [[sys.executable, tower, "release-lost", "--repo", str(self.repo), "--id", i]
                                 for i in (self.ID1, self.ID2)])
        calls.clear()
        self.assertEqual(self.release(server, machine="work-pc", repo="C:/src/orchard")[0], 200)
        self.assertEqual(calls, [["hc", "exec", "--on", "work-pc", "--", "python", b.REMOTE_TOWER,
                                  "release-lost", "--repo", "C:/src/orchard", "--id", self.ID1]])
        self.assertTrue(b.REMOTE_TOWER.endswith("/tower.py"))
        self.assertEqual(b.REMOTE_TOWER.rsplit("/", 1)[0], b.REMOTE_BOARD.rsplit("/", 1)[0])

    def test_release_python3_fallback_only_on_127(self):
        for code in (127, 9009):
            run, calls = self.recorder(lambda argv, code=code: (code, "", "nf") if argv[5] == "python" else (0, "", ""))
            server = self.serve(run=run)
            status, body = self.release(server, machine="mac")
            self.assertEqual((status, body["released"]), (200, [self.ID1]), code)
            self.assertEqual([c[5] for c in calls], ["python", "python3"], code)
        run, calls = self.recorder((3, "", "不是失聯"))
        server = self.serve(run=run)
        status, body = self.release(server, machine="mac")
        self.assertEqual([c[5] for c in calls], ["python"])
        self.assertEqual(body["refused"], [{"id": self.ID1, "reason": "不是失聯"}])
        run, calls = self.recorder((1, "", "x"))
        self.release(self.serve(run=run), machine="mac")
        self.assertEqual(len(calls), 1)

    def test_release_maps_exit_codes(self):
        codes = {self.ID1: (0, "", ""), self.ID2: (1, "", "找不到航班\n其他"), "20261221-0932-ef56": (3, "", "不是失聯狀態"),
                 "20261221-0933-0a1b": (2, "", "bad"), "20261221-0934-0a1c": (99, "", ""),
                 "20261221-0935-0a1d": (1, "", "")}
        run, _ = self.recorder(lambda argv: codes[argv[-1]])
        server = self.serve(run=run)
        status, body = self.release(server, ids=list(codes))
        self.assertEqual(status, 200)
        self.assertEqual(body["released"], [self.ID1])
        self.assertEqual(body["refused"], [
            {"id": self.ID2, "reason": "找不到航班"},
            {"id": "20261221-0932-ef56", "reason": "不是失聯狀態"},
            {"id": "20261221-0933-0a1b", "reason": "exit 2"},
            {"id": "20261221-0934-0a1c", "reason": "exit 99"},
            {"id": "20261221-0935-0a1d", "reason": "exit 1"}])

    def test_release_rejects_bad_ids(self):
        run, calls = self.recorder()
        server = self.serve(run=run)
        many = ["20261221-0930-ab12"] * 201
        for ids in [["../x"], many, [], "x", [self.ID1, "bad"], [5], [self.ID1 + "\n"]]:
            self.assertEqual(self.release(server, ids=ids)[0], 400, ids)
        for fields in [dict(machine="../x"), dict(machine=".."), dict(machine="a b"), dict(machine="-x"), dict(machine=5),
                       dict(repo=""), dict(repo=5), dict(repo="-x"), dict(repo="a\x00b")]:
            self.assertEqual(self.release(server, **fields)[0], 400, fields)
        self.assertEqual(calls, [])
        self.assertEqual(self.release(server, ids=many[:200])[0], 200)
        self.assertEqual(len(calls), 200)

    def test_release_runs_one_at_a_time(self):
        active, peak, guard = [0], [0], threading.Lock()

        def run(argv):
            with guard:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.05)
            with guard:
                active[0] -= 1
            return 0, "", ""
        server = self.serve(run=run)
        threads = [threading.Thread(target=self.release, args=(server,)) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(peak[0], 1)


    def test_server_routes(self):
        server = self.serve()
        self.assertEqual(server.server_address[0], "127.0.0.1")
        status, body = self.request(server, "/api/state")
        self.assertEqual((status, json.loads(body)["schema"]), (200, 1))
        self.assertEqual(self.request(server, "/x")[0], 404)
        self.assertEqual(self.request(server, "/api/state", "POST")[0], 403)  # 沒帶 token
        for method in ("PUT", "DELETE", "HEAD", "OPTIONS", "BREW"):
            self.assertEqual(self.request(server, "/api/state", method)[0], 405, method)

    def test_server_rejects_foreign_host(self):
        server = self.serve()
        port = server.server_address[1]
        self.assertEqual(self.request(server, "/api/state", host=f"localhost:{port}")[0], 200)
        for host in [f"evil.example:{port}", "127.0.0.1", f"127.0.0.1:{port + 1}"]:
            self.assertEqual(self.request(server, "/api/state", host=host)[0], 403, host)

    def test_server_answers_200_when_state_fails(self):
        server = self.serve()
        with patch.object(b, "state", side_effect=RuntimeError("壞了")):
            status, body = self.request(server, "/api/state")
        data = json.loads(body)
        self.assertEqual((status, data["machines"], data["cards"]), (200, [], []))
        self.assertIn("壞了", data["errors"][0])
        self.assertEqual(data["schedules"], {"sources": [], "items": [], "alert": 0})

    def test_http_serves_orca_store(self):
        item = {"source": "orca", "id": "o1", "state": "ok", "next_run": None}
        server = self.serve(orca_store={"orca": orca_result([item])})
        status, body = self.request(server, "/api/state")
        orca = json.loads(body)["schedules"]["sources"][1]
        self.assertEqual((status, orca["status"]), (200, "ok"))
        self.assertTrue(orca["fetched_at"])
        self.assertEqual([i["id"] for i in json.loads(body)["schedules"]["items"]], ["o1"])


class Poller(unittest.TestCase):
    def start(self, run, remotes, **kwargs):
        poller = b.RemotePoller(run, remotes, tick=0.01, **kwargs)
        self.assertTrue(poller.daemon)
        poller.start()
        self.addCleanup(poller.join, 5)
        self.addCleanup(poller.stop)
        return poller

    def wait(self, condition):
        pause = threading.Event()
        for _ in range(500):
            if condition():
                return
            pause.wait(0.01)
        self.fail("等不到")

    def test_new_machine_fetched_at_once_and_slow_one_does_not_block(self):
        release, calls = threading.Event(), []
        def run(argv):
            calls.append(argv[3])
            if argv[3] == "home-pc":
                release.wait(10)
            return 0, json.dumps({"schema": 1}), ""
        remotes = {"home-pc": entry()}
        self.start(run, remotes)
        self.addCleanup(release.set)
        self.wait(lambda: calls == ["home-pc"])
        remotes["work-pc"] = entry()
        self.wait(lambda: remotes["work-pc"]["snap"] == {"schema": 1})
        self.assertTrue(remotes["work-pc"]["fetched_at"])
        self.assertIsNone(remotes["home-pc"]["snap"])
        self.assertEqual(calls, ["home-pc", "work-pc"])  # 30 秒內不重抓

    def test_repeats_and_survives_exceptions(self):
        first, release = [True], threading.Event()
        def run(argv):
            if first:
                first.clear()
                raise RuntimeError("壞了")
            release.wait(10)
            return 0, json.dumps({"schema": 1}), ""
        remotes = {"work-pc": entry()}
        poller = self.start(run, remotes, interval=0.05)
        self.addCleanup(release.set)
        self.wait(lambda: remotes["work-pc"]["error"])
        self.assertIn("壞了", remotes["work-pc"]["error"])
        release.set()
        self.wait(lambda: remotes["work-pc"]["snap"])
        self.assertIsNone(remotes["work-pc"]["error"])
        self.assertTrue(poller.is_alive())

    def test_state_returns_while_remote_detail_is_still_fetching(self):
        listing = herdr(("orchard", "home-pc", ["home-pc/t2"]), ("quarry", "work-pc", ["work-pc/t9"]))
        release, request_calls, poller_calls = threading.Event(), [], []
        def request_run(argv):
            request_calls.append(argv)
            return listing(argv)
        def poller_run(argv):
            poller_calls.append(argv)
            if argv == ["hc", "get", "home-pc/t2"]:
                release.wait(10)
            if argv[1] == "get":
                return 0, json.dumps({"cwd": f"C:/src/{argv[2][:4]}", "title": "T", "status_ms": 0}), ""
            return 0, json.dumps({"schema": 1}), ""
        remotes = {}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                os.environ, {"AGENT_TEAM_DIR": tmp, "XDG_STATE_HOME": tmp}):
            def state():
                return b.state(request_run, datetime.now(timezone.utc), {}, remotes)
            state()
            self.start(poller_run, remotes)
            self.addCleanup(release.set)
            # 慢的那台卡在 hc get，另一台照樣抓完
            self.wait(lambda: remotes["work-pc"]["snap"])
            self.wait(lambda: ["hc", "get", "home-pc/t2"] in poller_calls)
            result = state()
        self.assertFalse(release.is_set())
        self.assertEqual([x["name"] for x in result["machines"]], ["本機", "home-pc", "work-pc"])
        self.assertIsNone(remotes["home-pc"]["snap"])
        self.assertEqual([c for c in request_calls if c[0] == "hc"], [])
        self.assertIn(["hc", "exec", "--on", "work-pc", "--", "python", b.REMOTE_BOARD,
                       "--snapshot", "--repos", "C:/src/work"], poller_calls)

    def test_poller_survives_dict_errors_outside_fetch(self):
        class Flaky(dict):
            fails = 2
            def items(self):
                if self.fails:
                    self.fails -= 1
                    raise RuntimeError("dictionary changed size during iteration")
                return super().items()
        remotes = Flaky({"work-pc": entry()})
        poller = self.start(lambda argv: (0, json.dumps({"schema": 1}), ""), remotes)
        self.wait(lambda: remotes["work-pc"]["snap"])
        self.assertTrue(poller.is_alive())

    def test_bad_entry_records_error_and_others_still_fetched(self):
        remotes = {"home-pc": {**entry(), "job": object()}, "work-pc": entry()}
        # home-pc 記下錯誤後的下一輪重抓卡住，否則抓成功會把 error 清掉，機器忙時測試就看不到
        release = threading.Event()
        def run(argv):
            if argv[3] == "home-pc":
                release.wait(10)
            return 0, json.dumps({"schema": 1}), ""
        poller = self.start(run, remotes)
        self.addCleanup(release.set)
        self.wait(lambda: remotes["work-pc"]["snap"])
        self.wait(lambda: remotes["home-pc"]["error"])
        self.assertIn("home-pc 的快照抓取失敗", remotes["home-pc"]["error"])
        self.assertTrue(poller.is_alive())

    def test_poller_and_state_wait_for_remotes_lock(self):
        calls, done = [], threading.Event()
        def run(argv):
            calls.append(argv)
            return 0, json.dumps({"schema": 1}), ""
        remotes = {"work-pc": entry()}
        listing = herdr(("orchard", "work-pc", ["work-pc/t9"]))
        def state():
            b.state(listing, datetime.now(timezone.utc), {}, remotes)
            done.set()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                os.environ, {"AGENT_TEAM_DIR": tmp, "XDG_STATE_HOME": tmp}):
            thread = threading.Thread(target=state, daemon=True)
            with b._REMOTES_LOCK:
                self.start(run, remotes)
                thread.start()
                self.assertFalse(done.wait(1))
                self.assertEqual(calls, [])
                self.assertNotIn("job", remotes["work-pc"])
            self.assertTrue(done.wait(5))
            self.wait(lambda: remotes["work-pc"]["snap"])

    def test_remote_cache_drops_closed_terminals(self):
        def run(argv):
            if argv[1] == "get":
                return 0, json.dumps({"cwd": "C:/src/x", "title": "T", "status_ms": 0}), ""
            return 0, json.dumps({"schema": 1}), ""
        item = {**entry(), "terminals": {"work-pc/t9": "idle"},
                "cache": {"work-pc/t1": {}, ("status", "work-pc/t1"): "idle"}}
        b.RemotePoller(run, {"work-pc": item})._fetch("work-pc", item)
        self.assertEqual(set(item["cache"]), {"work-pc/t9", ("status", "work-pc/t9")})

    def test_defaults(self):
        self.assertEqual(b.RemotePoller(b.remote_run, {}).interval, 30)
        self.assertGreaterEqual(b.remote_run.keywords["timeout"], 40)
        self.assertIs(b.remote_run.func, s.run)


if __name__ == "__main__":
    unittest.main()
