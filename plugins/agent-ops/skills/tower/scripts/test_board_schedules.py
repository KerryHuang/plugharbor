"""board_schedules 的測試：launchd、Orca 與 hc 常駐服務來源。"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import plistlib
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import board_schedules as sc

TZ = timezone(timedelta(hours=8))
_OLD_TZ = os.environ.get("TZ")


def setUpModule():
    # launchd 以系統本地時間解讀排程：測試固定在無夏令時間的 +08:00
    if hasattr(time, "tzset"):
        os.environ["TZ"] = "Asia/Taipei"
        time.tzset()


def tearDownModule():
    if hasattr(time, "tzset"):
        if _OLD_TZ is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = _OLD_TZ
        time.tzset()
WED_10 = datetime(2026, 12, 16, 10, 0, tzinfo=TZ)  # 週三
WEEKDAYS_0830 = [{"Weekday": d, "Hour": 8, "Minute": 30} for d in range(1, 6)]
DAILY_21 = {"Hour": 21, "Minute": 0}


def fake(outputs):
    return lambda argv: outputs.get(tuple(argv), (1, "", "nope"))


def launchctl_out(state="not running", exit_code="0", runs=3):
    return (f"gui/501/x = {{\n\tstate = {state}\n\truns = {runs}\n\tlast exit code = {exit_code}\n"
            "\tendpoints = {\n\t\tstate = active\n\t}\n}\n")


class Rule(unittest.TestCase):
    def test_daily(self):
        self.assertEqual(sc.describe_rule({"StartCalendarInterval": DAILY_21}), "每天 21:00")

    def test_weekdays(self):
        self.assertEqual(sc.describe_rule({"StartCalendarInterval": WEEKDAYS_0830}), "平日 08:30")

    def test_some_weekdays_and_sunday(self):
        rule = [{"Weekday": 1, "Hour": 9, "Minute": 0}, {"Weekday": 3, "Hour": 9, "Minute": 0}]
        self.assertEqual(sc.describe_rule({"StartCalendarInterval": rule}), "週一、週三 09:00")
        for sunday in (0, 7):
            self.assertEqual(sc.describe_rule({"StartCalendarInterval": {"Weekday": sunday, "Hour": 9, "Minute": 0}}),
                             "週日 09:00")

    def test_monthly(self):
        self.assertEqual(sc.describe_rule({"StartCalendarInterval": {"Day": 1, "Hour": 9, "Minute": 0}}), "每月 1 日 09:00")

    def test_interval(self):
        self.assertEqual(sc.describe_rule({"StartInterval": 3600}), "每 1 小時")
        self.assertEqual(sc.describe_rule({"StartInterval": 900}), "每 15 分鐘")

    def test_not_scheduled(self):
        self.assertEqual(sc.describe_rule({"RunAtLoad": True}), "非排程")

    def test_wildcard_calendar_is_not_guessed(self):
        plist = {"StartCalendarInterval": {"Hour": 9}}
        self.assertIn("Hour=9", sc.describe_rule(plist))
        self.assertEqual(sc.next_and_prev(plist, WED_10), (None, None))


class NextPrev(unittest.TestCase):
    def test_daily(self):
        nxt, prev = sc.next_and_prev({"StartCalendarInterval": DAILY_21}, WED_10)
        self.assertEqual(nxt, datetime(2026, 12, 16, 21, 0, tzinfo=TZ))
        self.assertEqual(prev, datetime(2026, 12, 15, 21, 0, tzinfo=TZ))

    def test_weekdays(self):
        nxt, prev = sc.next_and_prev({"StartCalendarInterval": WEEKDAYS_0830}, WED_10)
        self.assertEqual(nxt, datetime(2026, 12, 17, 8, 30, tzinfo=TZ))
        self.assertEqual(prev, datetime(2026, 12, 16, 8, 30, tzinfo=TZ))

    def test_friday_night_skips_weekend(self):
        nxt, _ = sc.next_and_prev({"StartCalendarInterval": WEEKDAYS_0830}, datetime(2026, 12, 18, 22, 0, tzinfo=TZ))
        self.assertEqual(nxt, datetime(2026, 12, 21, 8, 30, tzinfo=TZ))

    def test_interval_has_no_calendar(self):
        self.assertEqual(sc.next_and_prev({"StartInterval": 3600}, WED_10), (None, None))


class Dst(unittest.TestCase):
    def setUp(self):
        if not hasattr(time, "tzset"):
            self.skipTest("需要 time.tzset")
        old = os.environ.get("TZ")
        os.environ["TZ"] = "America/New_York"
        time.tzset()
        def restore():
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()
        self.addCleanup(restore)

    def test_prev_keeps_its_own_offset_across_dst(self):
        # 11-01 凌晨結束夏令時間：now 用 EST，前一天 09:00 是 EDT
        now = datetime(2026, 11, 1, 8, 30).astimezone()
        nxt, prev = sc.next_and_prev({"StartCalendarInterval": {"Hour": 9, "Minute": 0}}, now)
        self.assertEqual(prev.timestamp(), datetime(2026, 10, 31, 13, 0, tzinfo=timezone.utc).timestamp())
        self.assertEqual(nxt.timestamp(), datetime(2026, 11, 1, 14, 0, tzinfo=timezone.utc).timestamp())


class Launchctl(unittest.TestCase):
    def test_running_with_exit(self):
        self.assertEqual(sc.parse_launchctl(0, launchctl_out("running", "1", 3)),
                         {"loaded": True, "running": True, "exit_code": 1, "runs": 3})

    def test_never_exited(self):
        self.assertIsNone(sc.parse_launchctl(0, launchctl_out(exit_code="(never exited)"))["exit_code"])

    def test_not_loaded(self):
        self.assertFalse(sc.parse_launchctl(113, "Could not find service")["loaded"])


class LaunchdItems(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.agents = self.root / "LaunchAgents"
        self.agents.mkdir()
        self.repo = self.root / "repo"
        (self.repo / ".git").mkdir(parents=True)
        (self.repo / ".tmp").mkdir()
        self.outputs = {}

    def add(self, label, log_mtime=None, log_key="StandardOutPath", content="ran\n", **plist):
        log = self.repo / ".tmp" / f"{label}.log"
        plist = {"Label": label, "ProgramArguments": ["/bin/true"], log_key: str(log), **plist}
        (self.agents / f"{label}.plist").write_bytes(plistlib.dumps(plist))
        if log_mtime is not None:
            log.write_text(content, encoding="utf-8")
            os.utime(log, (log_mtime.timestamp(), log_mtime.timestamp()))
        self.outputs.setdefault(("launchctl", "print", f"gui/501/{label}"), (0, launchctl_out(), ""))
        return log

    def items(self, now=WED_10, **kwargs):
        source, items = sc.launchd_items(fake(self.outputs), now, agents_dir=self.agents,
                                         platform="darwin", uid=501, **kwargs)
        return source, {i["id"]: i for i in items}

    def test_failed_exit_code(self):
        self.add("com.plugharbor.a", WED_10 - timedelta(hours=13), StartCalendarInterval=DAILY_21)
        self.outputs[("launchctl", "print", "gui/501/com.plugharbor.a")] = (0, launchctl_out(exit_code="1"), "")
        item = self.items()[1]["com.plugharbor.a"]
        self.assertEqual(item["state"], "failed")
        self.assertEqual(item["exit_code"], 1)

    def test_calendar_overdue_boundaries(self):
        self.add("com.plugharbor.late", datetime(2026, 12, 14, 21, 1, tzinfo=TZ), StartCalendarInterval=DAILY_21)
        self.add("com.plugharbor.fine", datetime(2026, 12, 15, 21, 1, tzinfo=TZ), StartCalendarInterval=DAILY_21)
        # 上一次應執行在 now 前 10 分鐘，還在寬限內
        self.add("com.plugharbor.grace", datetime(2026, 12, 15, 9, 51, tzinfo=TZ),
                 StartCalendarInterval={"Hour": 9, "Minute": 50})
        items = self.items()[1]
        self.assertEqual(items["com.plugharbor.late"]["state"], "overdue")
        self.assertEqual(items["com.plugharbor.fine"]["state"], "ok")
        self.assertEqual(items["com.plugharbor.grace"]["state"], "ok")

    def test_dense_calendar_does_not_reset_grace(self):
        # 09:00 已過寬限、09:10 還在寬限內：仍要判逾期
        now = datetime(2026, 12, 16, 9, 20, tzinfo=TZ)
        self.add("com.plugharbor.a", datetime(2026, 12, 15, 9, 11, tzinfo=TZ),
                 StartCalendarInterval=[{"Hour": 9, "Minute": 0}, {"Hour": 9, "Minute": 10}])
        self.assertEqual(self.items(now)[1]["com.plugharbor.a"]["state"], "overdue")

    def test_grace_boundary(self):
        self.add("com.plugharbor.a", datetime(2026, 12, 15, 9, 1, tzinfo=TZ), StartCalendarInterval={"Hour": 9, "Minute": 0})
        self.assertEqual(self.items(datetime(2026, 12, 16, 9, 15, tzinfo=TZ))[1]["com.plugharbor.a"]["state"], "overdue")
        self.assertEqual(self.items(datetime(2026, 12, 16, 9, 14, tzinfo=TZ))[1]["com.plugharbor.a"]["state"], "ok")

    def test_interval_overdue(self):
        self.add("com.plugharbor.late", WED_10 - timedelta(minutes=80), StartInterval=3600)
        self.add("com.plugharbor.fine", WED_10 - timedelta(minutes=50), StartInterval=3600)
        items = self.items()[1]
        self.assertEqual(items["com.plugharbor.late"]["state"], "overdue")
        self.assertEqual(items["com.plugharbor.fine"]["state"], "ok")

    def test_no_log_is_not_overdue(self):
        self.add("com.plugharbor.a", None, StartCalendarInterval=DAILY_21)
        item = self.items()[1]["com.plugharbor.a"]
        self.assertIsNone(item["last_run"])
        self.assertEqual(item["state"], "ok")

    def test_unloaded_and_running(self):
        self.add("com.plugharbor.off", None, StartCalendarInterval=DAILY_21)
        self.add("com.plugharbor.busy", None, StartCalendarInterval=DAILY_21)
        self.outputs[("launchctl", "print", "gui/501/com.plugharbor.off")] = (113, "Could not find service", "")
        self.outputs[("launchctl", "print", "gui/501/com.plugharbor.busy")] = (0, launchctl_out("running"), "")
        items = self.items()[1]
        self.assertEqual(items["com.plugharbor.off"]["state"], "unloaded")
        self.assertEqual(items["com.plugharbor.busy"]["state"], "running")

    def test_only_plugharbor_labels(self):
        self.add("com.plugharbor.a", None, StartCalendarInterval=DAILY_21)
        self.add("com.example.updater", None, StartInterval=3600)
        self.assertEqual(list(self.items()[1]), ["com.plugharbor.a"])

    def test_fields(self):
        log = self.add("com.plugharbor.a", datetime(2026, 12, 15, 21, 1, tzinfo=TZ), StartCalendarInterval=DAILY_21)
        item = self.items()[1]["com.plugharbor.a"]
        self.assertEqual(item["source"], "launchd")
        self.assertEqual(item["name"], "com.plugharbor.a")
        self.assertEqual(item["rule"], "每天 21:00")
        self.assertEqual(item["next_run"], datetime(2026, 12, 16, 21, 0, tzinfo=TZ).isoformat())
        self.assertEqual(datetime.fromisoformat(item["last_run"]), datetime(2026, 12, 15, 21, 1, tzinfo=TZ))
        self.assertEqual(item["repo"], str(self.repo))
        self.assertEqual(item["copy"], str(log))

    def test_working_directory_repo(self):
        other = self.root / "other"
        (other / ".git").mkdir(parents=True)
        self.add("com.plugharbor.a", None, StartCalendarInterval=DAILY_21, WorkingDirectory=str(other))
        self.assertEqual(self.items()[1]["com.plugharbor.a"]["repo"], str(other))

    def test_stderr_only_gives_no_last_run(self):
        # 實機：工作沒寫 stderr 時 .err 是 0 bytes、mtime 停在很久以前，不能當上次執行
        log = self.add("com.plugharbor.a", datetime(2026, 11, 16, 21, 0, tzinfo=TZ), log_key="StandardErrorPath",
                       content="", StartCalendarInterval=DAILY_21)
        item = self.items()[1]["com.plugharbor.a"]
        self.assertIsNone(item["last_run"])
        self.assertEqual(item["state"], "ok")
        self.assertEqual(item["repo"], str(self.repo))
        self.assertEqual(item["copy"], str(log))

    def test_empty_stdout_gives_no_last_run(self):
        self.add("com.plugharbor.a", datetime(2026, 11, 16, 21, 0, tzinfo=TZ), content="",
                 StartCalendarInterval=DAILY_21)
        item = self.items()[1]["com.plugharbor.a"]
        self.assertIsNone(item["last_run"])
        self.assertEqual(item["state"], "ok")

    def test_no_repo_and_no_log_copies_plist(self):
        plist = {"Label": "com.plugharbor.bare", "StartInterval": 60}
        (self.agents / "com.plugharbor.bare.plist").write_bytes(plistlib.dumps(plist))
        self.outputs[("launchctl", "print", "gui/501/com.plugharbor.bare")] = (0, launchctl_out(), "")
        item = self.items()[1]["com.plugharbor.bare"]
        self.assertIsNone(item["repo"])
        self.assertEqual(item["copy"], str(self.agents / "com.plugharbor.bare.plist"))

    def test_broken_plist_skipped(self):
        self.add("com.plugharbor.good", None, StartCalendarInterval=DAILY_21)
        (self.agents / "com.plugharbor.bad.plist").write_text("not a plist")
        source, items = self.items()
        self.assertEqual(list(items), ["com.plugharbor.good"])
        self.assertIn("com.plugharbor.bad.plist", source["message"])

    def test_truncated_xml_plist_skipped(self):
        self.add("com.plugharbor.good", None, StartCalendarInterval=DAILY_21)
        (self.agents / "com.plugharbor.cut.plist").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0">\n<dict>\n<key>Label</key>', encoding="utf-8")
        source, items = self.items()
        self.assertEqual(list(items), ["com.plugharbor.good"])
        self.assertIn("com.plugharbor.cut.plist", source["message"])

    def test_unreadable_plist_skipped(self):
        self.add("com.plugharbor.good", None, StartCalendarInterval=DAILY_21)
        self.add("com.plugharbor.locked", None, StartCalendarInterval=DAILY_21)
        real = Path.read_bytes

        def read_bytes(path):
            if path.name == "com.plugharbor.locked.plist":
                raise OSError("permission denied")
            return real(path)

        with patch.object(Path, "read_bytes", read_bytes):
            source, items = self.items()
        self.assertEqual(list(items), ["com.plugharbor.good"])
        self.assertIn("com.plugharbor.locked.plist", source["message"])

    def test_wildcard_and_never_exited_through_items(self):
        self.add("com.plugharbor.wild", datetime(2026, 12, 1, 9, 0, tzinfo=TZ), StartCalendarInterval={"Hour": 9})
        self.add("com.plugharbor.fresh", None, StartCalendarInterval=DAILY_21)
        self.outputs[("launchctl", "print", "gui/501/com.plugharbor.fresh")] = (
            0, launchctl_out(exit_code="(never exited)"), "")
        items = self.items()[1]
        self.assertIsNone(items["com.plugharbor.wild"]["next_run"])
        self.assertEqual(items["com.plugharbor.wild"]["state"], "ok")
        self.assertEqual(items["com.plugharbor.fresh"]["state"], "ok")

    def test_other_platform_unsupported(self):
        calls = []
        source, items = sc.launchd_items(lambda argv: calls.append(argv) or (0, "", ""), WED_10,
                                         agents_dir=self.agents, platform="linux", uid=501)
        self.assertEqual(source["source"], "launchd")
        self.assertEqual(source["status"], "unsupported")
        self.assertEqual(items, [])
        self.assertEqual(calls, [])

    def test_source_ok(self):
        self.add("com.plugharbor.a", None, StartCalendarInterval=DAILY_21)
        source, _ = self.items()
        self.assertEqual((source["source"], source["status"]), ("launchd", "ok"))


ORCA_LIST = ["orca", "automations", "list", "--json"]
ORCA_RUNS = ["orca", "automations", "runs", "--limit", "50", "--json"]
NEXT_MS = 1797555600000  # 2026-12-18 09:00 +08:00


def orca_automation(aid="a1", name="nightly", rrule="FREQ=DAILY;BYHOUR=9;BYMINUTE=0", enabled=True):
    return {"id": aid, "name": name, "rrule": rrule, "nextRunAt": NEXT_MS, "enabled": enabled,
            "timezone": "Asia/Taipei", "runContext": {"kind": "workspace-run", "path": "/Users/example/repo"}}


def orca_run(aid="a1", status="completed", started=1797491399670, error=None):
    return {"id": f"r-{aid}-{started}", "automationId": aid, "status": status, "startedAt": started,
            "createdAt": started, "error": error}


def orca_reply(result):
    return json.dumps({"id": "x", "ok": True, "result": result})


class Orca(unittest.TestCase):
    def fetch(self, automations, runs, runs_reply=None):
        outputs = {tuple(ORCA_LIST): (0, orca_reply({"automations": automations, "items": [], "orphanCount": 0}), ""),
                   tuple(ORCA_RUNS): runs_reply or (0, orca_reply({"runs": runs, "nextCursor": None}), "")}
        return sc.orca_fetch(fake(outputs))

    def test_ok(self):
        result = self.fetch([orca_automation()], [orca_run()])
        self.assertEqual((result["source"], result["status"]), ("orca", "ok"))
        self.assertTrue(result["fetched_at"])
        item = result["items"][0]
        self.assertEqual(item["source"], "orca")
        self.assertEqual(item["id"], "a1")
        self.assertEqual(item["name"], "nightly")
        self.assertEqual(item["rule"], "每天 09:00")
        self.assertEqual(datetime.fromisoformat(item["next_run"]), datetime(2026, 12, 18, 9, 0, tzinfo=TZ))
        self.assertEqual(datetime.fromisoformat(item["last_run"]).timestamp(), 1797491399.670)
        self.assertEqual(item["repo"], "/Users/example/repo")
        self.assertEqual(item["copy"], "orca automations show a1")
        self.assertEqual(item["state"], "ok")
        self.assertIsNone(item["exit_code"])

    def test_latest_run_decides_state(self):
        runs = [orca_run("a1", "completed", 2000), orca_run("a1", "failed", 1000),
                orca_run("a2", "running", 3000), orca_run("a3", "completed", 3000, error={"message": "boom"})]
        result = self.fetch([orca_automation("a1"), orca_automation("a2"), orca_automation("a3")], runs)
        states = {i["id"]: i["state"] for i in result["items"]}
        self.assertEqual(states, {"a1": "ok", "a2": "running", "a3": "failed"})

    def test_failed_status(self):
        result = self.fetch([orca_automation()], [orca_run(status="failed")])
        self.assertEqual(result["items"][0]["state"], "failed")

    def test_disabled_is_unloaded(self):
        result = self.fetch([orca_automation(enabled=False)], [])
        self.assertEqual(result["items"][0]["state"], "unloaded")

    def test_rules(self):
        cases = {"FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;BYHOUR=8;BYMINUTE=30": "平日 08:30",
                 "FREQ=WEEKLY;BYDAY=MO,WE;BYHOUR=9;BYMINUTE=0": "週一、週三 09:00",
                 "FREQ=HOURLY;INTERVAL=2": "每 2 小時",
                 "FREQ=MONTHLY;BYMONTHDAY=1": "FREQ=MONTHLY;BYMONTHDAY=1"}
        for rrule, text in cases.items():
            self.assertEqual(sc.describe_rrule(rrule), text, rrule)

    def test_unavailable(self):
        reply = json.dumps({"id": "local", "ok": False, "error": {"code": "runtime_unavailable", "message": "x"}})
        result = sc.orca_fetch(fake({tuple(ORCA_LIST): (1, reply, "")}))
        self.assertEqual((result["status"], result["message"], result["items"]), ("unavailable", "Orca 未連線", []))

    def test_not_installed(self):
        result = sc.orca_fetch(fake({tuple(ORCA_LIST): (127, "", "command not found: orca")}))
        self.assertEqual((result["status"], result["message"]), ("not_installed", "未安裝 Orca"))

    def test_orca_garbage_output(self):
        garbage = sc.orca_fetch(fake({tuple(ORCA_LIST): (0, "not json", "")}))
        self.assertEqual(garbage["status"], "unavailable")
        self.assertIn("解析", garbage["message"])
        slow = sc.orca_fetch(fake({tuple(ORCA_LIST): (124, "", "timeout")}))
        self.assertEqual(slow["status"], "unavailable")
        self.assertIn("timeout", slow["message"])

    def test_runs_failure_keeps_items(self):
        result = self.fetch([orca_automation()], [], runs_reply=(1, "", "boom"))
        self.assertEqual(result["status"], "ok")
        self.assertIsNone(result["items"][0]["last_run"])
        self.assertEqual(result["items"][0]["state"], "ok")


class OrcaPollerTest(unittest.TestCase):
    def start(self, run, store, **kwargs):
        poller = sc.OrcaPoller(run, store, tick=0.01, **kwargs)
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

    def test_fetches_at_once_then_waits_interval(self):
        calls = []
        def run(argv):
            calls.append(argv)
            return 127, "", "command not found"
        store = {}
        self.start(run, store, interval=60)
        self.wait(lambda: sc.read_orca(store))
        threading.Event().wait(0.1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(sc.read_orca(store)["status"], "not_installed")

    def test_survives_exceptions(self):
        first = [True]
        def run(argv):
            if first:
                first.clear()
                raise RuntimeError("壞了")
            return 127, "", "command not found"
        store = {}
        poller = self.start(run, store, interval=0.05)
        self.wait(lambda: sc.read_orca(store))
        self.assertTrue(poller.is_alive())


class Sort(unittest.TestCase):
    def test_problems_first_then_next_run(self):
        items = [
            {"id": "none", "state": "ok", "next_run": None},
            {"id": "late", "state": "ok", "next_run": "2026-12-17T09:00:00+08:00"},
            {"id": "over", "state": "overdue", "next_run": "2026-12-16T21:00:00+08:00"},
            {"id": "soon", "state": "ok", "next_run": "2026-12-16T11:00:00+08:00"},
            {"id": "fail", "state": "failed", "next_run": None},
        ]
        self.assertEqual([i["id"] for i in sc.sort_items(items)], ["fail", "over", "soon", "late", "none"])


# ── hc 常駐服務 ──────────────────────────────────────────────────
HC_NOW = datetime(2026, 12, 17, 12, 0, tzinfo=TZ)
HC_LS = ("hc", "ls", "--all", "--json")


def hc_ms(hours):
    return int((HC_NOW - timedelta(hours=hours)).timestamp() * 1000)


def hc_term(address, agent="pwsh", name="svc", state="live", **extra):
    term = {"address": address, "agent": agent, "state": state, "cwd": "C:/x/svc", **extra}
    if name is not None:
        term["name"] = name
    return term


def hc_run(terms, finished=None, ls=None, counter=None):
    """假 runner：hc ls 回 terms；hc get <addr> --json 依 finished（addr → ms、None＝缺欄、"fail"＝exit 1）。"""
    finished = finished or {}

    def run(argv):
        if tuple(argv) == HC_LS:
            return ls if ls is not None else (0, json.dumps({"hidden_finished": 0, "machines": [], "terminals": terms}), "")
        if argv[:2] == ["hc", "get"]:
            if counter is not None:
                counter[argv[2]] = counter.get(argv[2], 0) + 1
            value = finished.get(argv[2], "fail")
            if value == "fail":
                return 1, "", "no"
            if value == "empty":
                return 0, "{}", ""
            return 0, json.dumps({"finished_ms": value}), ""
        return 1, "", "unexpected"
    return run


class Hc(unittest.TestCase):
    def items(self, terms, finished=None, cache=None, **kw):
        source, items = sc.hc_items(hc_run(terms, finished, **kw), HC_NOW, {} if cache is None else cache)
        return source, items

    def test_lists_remote_service(self):
        source, items = self.items([hc_term("office-pc/t10d", name="pr-watch")])
        self.assertEqual(source["status"], "ok")
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual((item["source"], item["machine"], item["name"], item["state"]),
                         ("hc", "office-pc", "pr-watch", "running"))
        self.assertEqual(item["copy"], "hc read office-pc/t10d")
        self.assertEqual((item["rule"], item["next_run"], item["last_run"]), ("常駐", None, None))

    def test_agents_and_unnamed_skipped(self):
        _, items = self.items([
            hc_term("office-pc/t107", agent="C:\\x\\codex.cmd", name="rotation-smoke-cli"),
            hc_term("t14w", agent="zsh", name=None),
            hc_term("msi/t3h", agent="C:\\Program Files\\Git\\bin\\bash.exe", name="ph-update"),
        ])
        self.assertEqual([i["name"] for i in items], ["ph-update"])

    def test_agent_path_variants(self):
        _, items = self.items([
            hc_term("a/t1", agent="C:\\x\\Codex.CMD", name="a"),
            hc_term("a/t2", agent="/usr/local/bin/claude", name="b"),
            hc_term("a/t3", agent="claude-code", name="c"),
        ])
        self.assertEqual(items, [])

    def test_failed_service(self):
        _, items = self.items([hc_term("msi/t3h", name="ph-update", state="finished", exit_code=2)],
                              {"msi/t3h": hc_ms(1)})
        self.assertEqual((items[0]["state"], items[0]["exit_code"]), ("failed", 2))
        self.assertEqual(items[0]["last_run"], (HC_NOW - timedelta(hours=1)).isoformat())

    def test_window(self):
        term = [hc_term("msi/t1", state="finished", exit_code=0)]
        _, items = self.items(term, {"msi/t1": hc_ms(23)})
        self.assertEqual([i["state"] for i in items], ["ok"])
        _, items = self.items(term, {"msi/t1": hc_ms(25)})
        self.assertEqual(items, [])

    def test_restart_keeps_live(self):
        _, items = self.items([
            hc_term("office-pc/t105", name="pr-watch", state="finished", exit_code=1, reason="killed"),
            hc_term("office-pc/t10d", name="pr-watch"),
        ], {"office-pc/t105": hc_ms(0.5)})
        self.assertEqual([i["id"] for i in items], ["office-pc/t10d"])

    def test_same_name_other_machine_kept(self):
        _, items = self.items([hc_term("office-pc/t1", name="pr-watch"), hc_term("msi/t2", name="pr-watch")])
        self.assertEqual(sorted(i["machine"] for i in items), ["msi", "office-pc"])

    def test_killed_is_stopped(self):
        _, items = self.items([hc_term("office-pc/t105", name="pr-watch", state="finished", exit_code=1,
                                       reason="killed")], {"office-pc/t105": hc_ms(0.2)})
        self.assertEqual(items[0]["state"], "stopped")

    def test_finished_states(self):
        _, items = self.items([hc_term("m/t1", name="a", state="finished", exit_code=0),
                               hc_term("m/t2", name="b", state="finished")],
                              {"m/t1": hc_ms(1), "m/t2": hc_ms(1)})
        self.assertEqual({i["name"]: i["state"] for i in items}, {"a": "ok", "b": "failed"})

    def test_finished_time_unknown_still_listed(self):
        term = [hc_term("m/t1", state="finished", exit_code=0)]
        for bad in ("fail", "empty", None):
            with self.subTest(bad=bad):
                cache, counter = {}, {}
                for _ in range(2):
                    _, items = sc.hc_items(hc_run(term, {"m/t1": bad}, counter=counter), HC_NOW, cache)
                    self.assertEqual(len(items), 1)
                    self.assertIsNone(items[0]["last_run"])
                self.assertEqual(counter["m/t1"], 2)
                self.assertNotIn("m/t1", cache)
        cache, counter = {}, {}
        for _ in range(2):
            sc.hc_items(hc_run(term, {"m/t1": hc_ms(1)}, counter=counter), HC_NOW, cache)
        self.assertEqual(counter["m/t1"], 1)

    def test_finished_dedupe_keeps_newest(self):
        newer = hc_term("m/t2", name="job", state="finished", exit_code=2)
        older = hc_term("m/t1", name="job", state="finished", exit_code=0)
        times = {"m/t2": hc_ms(1), "m/t1": hc_ms(2)}
        for terms in ([newer, older], [older, newer]):
            _, items = self.items(terms, times)
            self.assertEqual([(i["id"], i["state"]) for i in items], [("m/t2", "failed")])
        _, items = self.items([newer, older], {"m/t1": hc_ms(2)})  # m/t2 時間未知
        self.assertEqual([i["id"] for i in items], ["m/t2"])

    def test_bad_finished_value_not_cached(self):
        term = [hc_term("m/t1", state="finished", exit_code=0)]
        for bad in (True, 18446744073709551615):
            with self.subTest(bad=bad):
                cache, counter = {}, {}
                for _ in range(2):
                    source, items = sc.hc_items(hc_run(term, {"m/t1": bad}, counter=counter), HC_NOW, cache)
                    self.assertEqual(source["status"], "ok")
                    self.assertEqual([i["last_run"] for i in items], [None])
                self.assertEqual(counter["m/t1"], 2)
                self.assertNotIn("m/t1", cache)

    def test_registry_excludes_one_shots_and_other_machines(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "services.json"
            services = [{"name": "watch", "enabled": True}, {"name": "off", "enabled": False},
                        {"name": "absent", "enabled": True}]
            path.write_text(json.dumps(services), encoding="utf-8")
            terms = [hc_term("t1", name="watch"), hc_term("a/t2", name="watch"),
                     hc_term("t3", name="off"), hc_term("t4", name="once"),
                     hc_term("t5", name="task", state="finished")]
            with patch.dict(os.environ, TOWER_HC_SERVICES=str(path)):
                counter = {}
                result = sc.hc_fetch(hc_run(terms, counter=counter))
                self.assertEqual(result["status"], "ok")
                self.assertEqual([(i["name"], i["state"]) for i in result["items"]],
                                 [("watch", "running"), ("absent", "stopped")])
                self.assertFalse(counter)
                stopped = sc.hc_fetch(hc_run([hc_term("t6", name="watch", state="finished", exit_code=0)],
                                             {"t6": hc_ms(1)}))
                self.assertEqual(stopped["items"][0]["state"], "stopped")
                for bad in ("null", "[{}]", "[]", "broken"):
                    path.write_text(bad, encoding="utf-8")
                    result = sc.hc_fetch(hc_run(terms))
                    self.assertEqual((result["items"], result["status"]), ([], "unavailable"))

    def test_fetch_wraps_items(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "services.json"
            path.write_text(json.dumps([dict(machine="office-pc", name="pr-watch", enabled=True)]), encoding="utf-8")
            with patch.dict(os.environ, TOWER_HC_SERVICES=str(path)):
                result = sc.hc_fetch(hc_run([hc_term("office-pc/t10d", name="pr-watch")]))
        self.assertEqual((result["source"], result["status"]), ("hc", "ok"))
        self.assertEqual([i["name"] for i in result["items"]], ["pr-watch"])
        self.assertIsNotNone(result["fetched_at"])

    def test_local_machine(self):
        _, items = self.items([hc_term("t14w", name="dev-server")])
        self.assertEqual(items[0]["machine"], "本機")

    def test_ls_missing(self):
        source, items = self.items([], ls=(127, "", "not found"))
        self.assertEqual((source["status"], source["message"], items), ("not_installed", "未安裝 hc", []))

    def test_ls_failed(self):
        source, items = self.items([], ls=(1, "", "core down"))
        self.assertEqual(source["status"], "unavailable")
        self.assertTrue(source["message"].startswith("hc 讀不到（"))
        self.assertEqual(items, [])

    def test_unexpected_shape(self):
        for out in ("{}", "[]", '{"terminals": "x"}', "not json"):
            with self.subTest(out=out):
                source, items = self.items([], ls=(0, out, ""))
                self.assertEqual((source["status"], items), ("unavailable", []))


if __name__ == "__main__":
    unittest.main()
