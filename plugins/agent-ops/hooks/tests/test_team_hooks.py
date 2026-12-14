"""team hooks 測試：SessionStart 一行摘要與 /clear 接續（team-context）、續約與被接手提示（tower-track 的 team 部分）。

一律用 tmp 狀態目錄（AGENT_TEAM_DIR）、tmp repo、HOME 指向 tmp。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2]
HOOKS = PLUGIN / "hooks"
sys.path.insert(0, str(PLUGIN / "skills" / "team" / "scripts"))
import teamlib  # noqa: E402


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class TeamHookTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        self.state = self.base / "state"
        self.repo = self.mkrepo("web")
        self.now = datetime.now(timezone.utc)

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

    def card(self, cid, repo, sid="A", status="active", lease_min=20, pane="", inbox=""):
        c = teamlib.blank_card(cid, Path(repo).as_posix(), cid, now=self.now)
        c["status"] = status
        if status not in ("vacant", "done"):
            c["holder"] = {"sid": sid, "name": "", "pane": pane, "mux": "hc" if pane else "",
                           "cli": "claude", "since": teamlib.iso(self.now)}
            c["lease_until"] = teamlib.iso(self.now + timedelta(minutes=lease_min))
            teamlib.held_add(self.state, sid, cid)
        if inbox:
            c["body"] = teamlib.section_set(c["body"], "收件匣", inbox)
        teamlib.save_card(self.state, c)
        teamlib.rebuild_roster(self.state)

    def hook(self, name, payload, cwd=None, **env_extra):
        cwd = str(cwd or self.repo)
        drop = ("HC_TERMINAL_ID", "HERDR_ENV", "HERDR_PANE_ID", "CLAUDE_CODE_SESSION_ID",
                "CLAUDE_SESSION_ID", "XDG_STATE_HOME")
        env = {k: v for k, v in os.environ.items() if k not in drop}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), AGENT_TEAM_DIR=str(self.state))
        env.update(env_extra)
        r = subprocess.run([sys.executable, str(HOOKS / name)],
                           input=json.dumps(dict({"cwd": cwd}, **payload)), cwd=cwd, env=env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else None

    def start(self, sid="S", cwd=None, source="startup", **env):
        return self.hook("team-context.py", {"hook_event_name": "SessionStart", "source": source,
                                             "session_id": sid}, cwd=cwd, **env)

    def track(self, event, sid="A", cwd=None, **payload):
        return self.hook("tower-track.py", dict({"hook_event_name": event, "session_id": sid},
                                                **payload), cwd=cwd)

    # ---- SessionStart ----

    def test_session_start_silent_without_cards(self):
        self.assertIsNone(self.start())

    def test_session_start_silent_when_repo_has_no_card(self):
        other = self.mkrepo("api")
        self.card("api--x", other)
        self.assertIsNone(self.start())

    def test_session_start_one_line(self):
        other = self.mkrepo("api")
        self.card("web--a", self.repo, inbox="- [ ] x")
        self.card("web--b", self.repo, status="vacant", inbox="- [ ] y")
        self.card("api--c", other, inbox="- [ ] z")
        out = self.start()
        self.assertNotIn("\n", out)
        self.assertLessEqual(len(out), 120)
        self.assertIn("本 repo 2 張卡（1 張空缺可認領）", out)
        self.assertIn("收件匣 2 件", out)
        self.assertIn("全部 3 張", out)

    def test_session_start_ignores_done_card_inbox(self):
        self.card("web--a", self.repo, inbox="- [ ] x")
        self.card("web--b", self.repo, status="done", inbox="- [ ] y")
        self.assertIn("收件匣 1 件", self.start())

    def test_session_start_in_worktree_counts_repo(self):
        self.card("web--a", self.repo)
        self.card("web--b", self.repo, status="vacant")
        wt = self.base / "web-wt"
        git(self.repo, "worktree", "add", "-q", "-b", "wt", str(wt))
        self.assertIn("本 repo 2 張卡", self.start(cwd=wt))

    def test_session_start_resume_by_pane(self):
        self.card("web--a", self.repo, sid="old", pane="t9", lease_min=-40)
        out = self.start(sid="child", HC_TERMINAL_ID="t9")  # pane 內跑的子 claude 不接續
        self.assertFalse(out.startswith("已接續"), out)
        self.assertEqual(teamlib.load_card(self.state, "web--a")["holder"]["sid"], "old")
        out = self.start(sid="new", source="clear", HC_TERMINAL_ID="t9")
        self.assertTrue(out.startswith("已接續持有卡 web--a"), out)
        self.assertEqual(teamlib.load_card(self.state, "web--a")["holder"]["sid"], "new")

    # ---- 續約與被接手 ----

    def test_pretooluse_takeover_notice(self):
        self.card("web--a", self.repo, sid="B")
        teamlib.held_add(self.state, "A", "web--a")
        out = self.track("PreToolUse", tool_name="Read", tool_input={})
        self.assertIn("卡 web--a 已由", out)
        self.assertIn("接手", out)
        self.assertIn("有事用 team deliver 交給它", out)
        self.assertIsNone(self.track("PreToolUse", tool_name="Read", tool_input={}))

    def test_stop_keeps_takeover_for_next_event(self):
        self.card("web--a", self.repo, sid="B")
        teamlib.held_add(self.state, "A", "web--a")
        self.assertIsNone(self.track("Stop"))
        self.assertIn("卡 web--a 已由", self.track("UserPromptSubmit", prompt="hi"))

    def test_released_by_other_notice(self):
        self.card("web--a", self.repo, status="vacant")
        teamlib.held_add(self.state, "A", "web--a")
        self.assertIn("卡 web--a 已被別人釋放或結案", self.track("PreToolUse", tool_name="Read",
                                                          tool_input={}))

    def test_hook_error_logged(self):
        self.card("web--a", self.repo, lease_min=10)
        with teamlib.Lock(self.state):
            r = subprocess.run([sys.executable, str(HOOKS / "tower-track.py")],
                               input=json.dumps({"hook_event_name": "Stop", "session_id": "A",
                                                 "cwd": str(self.repo)}),
                               env=dict(os.environ, AGENT_TEAM_DIR=str(self.state),
                                        TEAM_LOCK_TIMEOUT="0.2", HOME=str(self.home)),
                               capture_output=True, text=True, encoding="utf-8")
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertIn("lock_timeout", (self.state / "hook-errors.log").read_text(encoding="utf-8"))

    def test_team_beat_outside_repo(self):
        self.card("web--a", self.repo, lease_min=20)
        self.assertIsNone(self.track("UserPromptSubmit", cwd=self.base, prompt="hi"))
        lease = teamlib.parse_time(teamlib.load_card(self.state, "web--a")["lease_until"])
        self.assertGreater(lease, self.now + timedelta(minutes=29))

    def test_stop_renews_silently(self):
        self.card("web--a", self.repo, lease_min=10)
        self.assertIsNone(self.track("Stop"))
        lease = teamlib.parse_time(teamlib.load_card(self.state, "web--a")["lease_until"])
        self.assertGreater(lease, self.now + timedelta(minutes=29))

    def test_no_state_dir_silent(self):
        self.assertIsNone(self.track("PreToolUse", tool_name="Read", tool_input={}))
        self.assertFalse(self.state.exists())


if __name__ == "__main__":
    unittest.main()
