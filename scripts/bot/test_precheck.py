"""precheck.py 的 exit code 契約與各 check 測試。直接執行：python3 scripts/bot/test_precheck.py"""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import precheck  # noqa: E402

ONE = {"id": "x", "kind": "x", "severity": "low", "detail": "d", "autofix": False}


def fake_run(returncode=0, stdout="", stderr=""):
    def run(args, **kwargs):
        return subprocess.CompletedProcess(args, returncode, stdout, stderr)

    return run


class Main(unittest.TestCase):
    def run_main(self, checks):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "findings.json"
            buf = io.StringIO()
            with mock.patch.object(precheck, "build_checks", lambda mode, repo: checks):
                with redirect_stdout(buf):
                    code = precheck.main(["--mode", "weekly", "--out", str(out), "--repo", tmp])
            return code, buf.getvalue(), json.loads(out.read_text(encoding="utf-8"))

    def test_empty_findings_exit_3_and_prints_marker(self):
        code, stdout, data = self.run_main([lambda: [], lambda: []])
        self.assertEqual(code, 3)
        self.assertIn("NO_FINDINGS", stdout)
        self.assertEqual(data["findings"], [])
        self.assertEqual(data["mode"], "weekly")
        self.assertIn("T", data["generated"])

    def test_findings_exit_0(self):
        code, stdout, data = self.run_main([lambda: [ONE]])
        self.assertEqual(code, 0)
        self.assertNotIn("NO_FINDINGS", stdout)
        self.assertEqual(data["findings"], [ONE])

    def test_crashing_check_becomes_precheck_error(self):
        def check_boom():
            raise RuntimeError("boom")

        code, _, data = self.run_main([check_boom, lambda: [ONE]])
        self.assertEqual(code, 0)
        errors = [f for f in data["findings"] if f["kind"] == "precheck-error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["severity"], "high")
        self.assertIs(errors[0]["autofix"], False)
        self.assertIn("check_boom", errors[0]["detail"])
        self.assertIn("boom", errors[0]["detail"])
        self.assertIn(ONE, data["findings"])  # 一個 check 壞掉不影響其他


class Checks(unittest.TestCase):
    def test_validate_fail_is_autofix(self):
        stdout = "\n".join(f"line{i}" for i in range(30))
        findings = precheck.check_validate(Path("."), run=fake_run(1, stdout))
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["kind"], "validate-fail")
        self.assertEqual(findings[0]["severity"], "high")
        self.assertIs(findings[0]["autofix"], True)
        self.assertEqual(findings[0]["detail"].splitlines(), [f"line{i}" for i in range(10, 30)])
        self.assertEqual(precheck.check_validate(Path("."), run=fake_run(0, "ok")), [])

    def test_ci_red(self):
        findings = precheck.check_ci(run=fake_run(stdout='[{"conclusion":"failure"}]'))
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["kind"], "ci-red")
        self.assertEqual(findings[0]["severity"], "high")
        self.assertIs(findings[0]["autofix"], False)
        self.assertEqual(precheck.check_ci(run=fake_run(stdout='[{"conclusion":"success"}]')), [])

    def test_ci_every_non_success_is_red(self):
        for conclusion in ("failure", "timed_out", "startup_failure", "cancelled", "action_required", "stale"):
            with self.subTest(conclusion=conclusion):
                stdout = json.dumps([{"conclusion": conclusion}])
                self.assertEqual([f["id"] for f in precheck.check_ci(run=fake_run(stdout=stdout))], ["ci-red"])

    def test_ci_undecidable_is_not_a_pass(self):
        for stdout in ('[{"conclusion":""}]', '[{"conclusion":null}]', "[{}]"):
            with self.subTest(stdout=stdout), self.assertRaises(RuntimeError):
                precheck.check_ci(run=fake_run(stdout=stdout))

    def test_ci_running_run_does_not_hide_previous_failure(self):
        runs = [{"status": "in_progress", "conclusion": ""}, {"status": "completed", "conclusion": "failure"}]

        def gh(args, **kwargs):  # 模擬 gh 的 --status 篩選與 --limit
            found = runs
            if "--status" in args:
                found = [r for r in runs if r["status"] == args[args.index("--status") + 1]]
            found = found[:int(args[args.index("--limit") + 1])]
            return subprocess.CompletedProcess(args, 0, json.dumps(found), "")

        self.assertEqual([f["id"] for f in precheck.check_ci(run=gh)], ["ci-red"])

    def test_ci_unreachable_is_not_a_pass(self):
        with self.assertRaisesRegex(RuntimeError, "no network"):
            precheck.check_ci(run=fake_run(1, stderr="no network"))
        with self.assertRaises(RuntimeError):
            precheck.check_ci(run=fake_run(stdout="[]"))

    def test_monthly_always_has_finding(self):
        findings = precheck.check_monthly_due("monthly")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["kind"], "monthly-healthcheck")
        self.assertEqual(findings[0]["severity"], "medium")
        self.assertEqual(precheck.check_monthly_due("weekly"), [])


def lock_repo(tmp, content='{"entries": [{"key": "a"}]}'):
    repo = Path(tmp)
    (repo / "harvest-lock.json").write_text(content, encoding="utf-8")
    return repo


def never_run(args, **kwargs):
    raise AssertionError(f"不該執行：{args}")


class Lock(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def test_lock_missing_is_empty(self):
        self.assertEqual(precheck.check_lock(Path(self.tmp), run=never_run), [])
        for content in ("", "[]", "{}\n"):
            with self.subTest(content=content):
                self.assertEqual(precheck.check_lock(lock_repo(self.tmp, content), run=never_run), [])

    def test_lock_all_same(self):
        self.assertEqual(precheck.check_lock(lock_repo(self.tmp), run=fake_run(0, "SAME a\n")), [])

    def test_lock_changed_lines(self):
        findings = precheck.check_lock(lock_repo(self.tmp), run=fake_run(3, "SAME a\nCHANGED b\n"))
        self.assertEqual([f["kind"] for f in findings], ["lock-changed"])
        self.assertEqual(findings[0]["severity"], "medium")
        self.assertIn("b", findings[0]["detail"])

    def test_lock_real_output_formats(self):
        stdout = (
            "SAME a（repo 有新 commit 1111111 -> 2222222，子目錄沒變）\n"
            "PINNED p 3333333\n"
            "UPDATED b 1111111 -> 2222222\n"
            "LICENSE-CHANGED c MIT -> 無（commit 1111111 -> 2222222）\n"
            "UNREACHABLE d https://github.com/o/d.git\n"
        )
        findings = precheck.check_lock(lock_repo(self.tmp), run=fake_run(3, stdout))
        self.assertEqual([f["id"] for f in findings], ["lock-changed:b", "lock-changed:c", "precheck-error:lock"])
        self.assertIn("UNREACHABLE d", findings[2]["detail"])

    def test_lock_unreachable_is_error(self):
        for stdout in ("", "UNREACHABLE a https://github.com/o/a.git\n"):
            with self.subTest(stdout=stdout):
                findings = precheck.check_lock(lock_repo(self.tmp), run=fake_run(3, stdout))
                self.assertEqual([f["kind"] for f in findings], ["precheck-error"])

    def test_lock_other_exit_is_not_a_pass(self):
        with self.assertRaisesRegex(RuntimeError, "格式壞了"):
            precheck.check_lock(lock_repo(self.tmp), run=fake_run(2, stderr="鎖定檔格式壞了"))


class LockSeen(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = lock_repo(tmp.name)
        self.seen = self.repo / "docs" / "bot" / "state" / "lock-seen.json"

    def check(self, stdout):
        return [f["id"] for f in precheck.check_lock(self.repo, run=fake_run(3, stdout))]

    def read(self):
        return json.loads(self.seen.read_text(encoding="utf-8"))

    def test_first_run_reports_and_records_new_commit(self):
        stdout = ("UPDATED o/b 1111111 -> 2222222\n"
                  "LICENSE-CHANGED c MIT -> 無（commit 3333333 -> 4444444）\n")
        self.assertEqual(self.check(stdout), ["lock-changed:o/b", "lock-changed:c"])
        self.assertEqual(self.read(), {"c": "4444444", "o/b": "2222222"})

    def test_same_upstream_commit_is_not_reported_again(self):
        self.check("UPDATED b 1111111 -> 2222222\n")
        self.assertEqual(self.check("UPDATED b 1111111 -> 2222222\n"), [])

    def test_upstream_advance_is_reported_again(self):
        self.check("UPDATED b 1111111 -> 2222222\n")
        self.check("SAME b\nUPDATED a 5555555 -> 6666666\n")  # 這輪沒出現的 key 要留著
        self.assertEqual(self.check("UPDATED b 1111111 -> 7777777\n"), ["lock-changed:b"])
        self.assertEqual(self.read(), {"a": "6666666", "b": "7777777"})

    def test_line_without_commit_is_always_reported(self):
        for _ in range(2):
            self.assertEqual(self.check("CHANGED b\n"), ["lock-changed:b"])

    def test_invalid_lock_seen_is_error_and_untouched(self):
        self.seen.parent.mkdir(parents=True)
        for content in ("null\n", "[]\n", "{broken", '{"b": 1}\n'):
            with self.subTest(content=content):
                self.seen.write_text(content, encoding="utf-8")
                findings = precheck.run_checks("weekly", [precheck.partial(
                    precheck.check_lock, self.repo, run=fake_run(3, "UPDATED b 1111111 -> 2222222\n"))])
                self.assertEqual([f["kind"] for f in findings], ["precheck-error"])
                self.assertEqual(self.seen.read_text(encoding="utf-8"), content)


class DeferredSnapshots(unittest.TestCase):
    """一次性 finding 要先進 pending.json，快照才能前進。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = lock_repo(tmp.name)
        self.state = self.repo / "docs" / "bot" / "state"
        self.state.mkdir(parents=True)
        self.out = self.repo / "findings.json"
        self.old = {"cli-versions.json": '{"codex": "1.0"}\n',
                    "external-rank.json": '{"o/a": "github"}\n',
                    "lock-seen.json": '{"b": "1111111"}\n'}
        for name, content in self.old.items():
            (self.state / name).write_text(content, encoding="utf-8")

    def run_main(self):
        def checks(mode, repo):
            return [
                precheck.partial(precheck.check_lock, repo,
                                 run=fake_run(3, "UPDATED b 1111111 -> 2222222\n")),
                precheck.partial(precheck.check_cli_versions, self.state,
                                 probe=lambda n: "2.0" if n == "codex" else None),
                precheck.partial(precheck.check_external, self.state,
                                 fetch=lambda: [row("o/a"), row("o/new")]),
            ]

        with mock.patch.object(precheck, "build_checks", checks), redirect_stdout(io.StringIO()):
            code = precheck.main(["--mode", "weekly", "--out", str(self.out), "--repo", str(self.repo)])
        ids = [f["id"] for f in json.loads(self.out.read_text(encoding="utf-8"))["findings"]]
        self.assertEqual(code, 0 if ids else 3)
        return ids

    def snapshots(self):
        return {name: (self.state / name).read_text(encoding="utf-8") for name in self.old}

    EVENTS = ["lock-changed:b", "cli-upgraded:codex", "external-new:o/new"]

    def test_pending_failure_keeps_baselines_and_next_run_reports_again(self):
        pending = self.state / "pending.json"
        pending.write_text("{broken", encoding="utf-8")
        self.assertEqual(self.run_main(), self.EVENTS + ["precheck-error:pending-write"])
        self.assertEqual(self.snapshots(), self.old)
        pending.unlink()
        self.assertEqual(self.run_main(), self.EVENTS)
        self.assertNotEqual(self.snapshots(), self.old)
        self.assertEqual(self.run_main(), [])  # 快照已前進（這裡的替身沒放 check_pending）

    def test_snapshot_write_failure_is_reported_and_others_still_written(self):
        real = precheck.save_snapshot

        def save(path, data):
            if path.name == "cli-versions.json":
                raise OSError("disk full")
            real(path, data)

        with mock.patch.object(precheck, "save_snapshot", save):
            ids = self.run_main()
        self.assertEqual(ids, self.EVENTS + ["precheck-error:snapshot:cli-versions.json"])
        self.assertIn("2222222", self.snapshots()["lock-seen.json"])


class CliVersions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "state"
        self.snapshot = self.state / "cli-versions.json"

    def write(self, data):
        self.state.mkdir(parents=True, exist_ok=True)
        self.snapshot.write_text(json.dumps(data), encoding="utf-8")

    def read(self):
        return json.loads(self.snapshot.read_text(encoding="utf-8"))

    def test_cli_first_run_writes_baseline_only(self):
        probed = []

        def probe(name):
            probed.append(name)
            return None if name == "herdr" else "1.0.0"

        self.assertEqual(precheck.check_cli_versions(self.state, probe=probe), [])
        self.assertEqual(probed, ["claude", "codex", "agy", "pi", "herdr", "orca"])
        self.assertEqual(self.read()["codex"], "1.0.0")
        self.assertIsNone(self.read()["herdr"])
        self.assertTrue(self.snapshot.read_text(encoding="utf-8").endswith("}\n"))

    def test_cli_upgrade_detected(self):
        self.write({"codex": "0.177.4"})
        findings = precheck.check_cli_versions(
            self.state, probe=lambda n: "0.178.0" if n == "codex" else None)
        self.assertEqual([f["id"] for f in findings], ["cli-upgraded:codex"])
        self.assertEqual(findings[0]["severity"], "low")
        self.assertIn("0.177.4", findings[0]["detail"])
        self.assertIn("0.178.0", findings[0]["detail"])
        self.assertEqual(self.read()["codex"], "0.178.0")

    def test_cli_missing_tool_not_upgrade(self):
        self.write({"herdr": None, "pi": "1.0"})
        self.assertEqual(precheck.check_cli_versions(self.state, probe=lambda n: None), [])

    def test_cli_probe_failure_keeps_baseline(self):
        self.write({"codex": "0.177.4", "pi": "1.0"})

        def probe(name):
            if name == "codex":
                raise RuntimeError("codex --version exit 1")
            return "2.0" if name == "pi" else None

        findings = precheck.check_cli_versions(self.state, probe=probe)
        self.assertEqual([f["id"] for f in findings], ["precheck-error:cli:codex", "cli-upgraded:pi"])
        self.assertEqual(self.read()["codex"], "0.177.4")

    def test_cli_invalid_snapshot_is_not_first_run(self):
        self.state.mkdir(parents=True)
        for content in ("null\n", "[]\n", "{broken"):
            with self.subTest(content=content):
                self.snapshot.write_text(content, encoding="utf-8")
                findings = precheck.run_checks("weekly", [precheck.partial(
                    precheck.check_cli_versions, self.state, probe=lambda n: "1.0")])
                self.assertEqual([f["kind"] for f in findings], ["precheck-error"])
                self.assertEqual(self.snapshot.read_text(encoding="utf-8"), content)

    def test_default_probe(self):
        self.assertIsNone(precheck.default_probe("x", run=never_run, which=lambda n: None))
        found = lambda n: n
        self.assertEqual(precheck.default_probe("x", run=fake_run(0, " 1.2 \nmore\n"), which=found), "1.2")
        for run in (fake_run(1, "1.2"), fake_run(0, "  \n")):
            with self.assertRaises(RuntimeError):
                precheck.default_probe("x", run=run, which=found)


def row(key, source="github"):
    return {"key": key, "source": source, "score": 1}


PARTIAL = {"key": "__partial__", "source": "github", "score": 0, "error": "gh 連不到"}


class External(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "state"
        self.snapshot = self.state / "external-rank.json"

    def check(self, *rows):
        return precheck.check_external(self.state, fetch=lambda: list(rows))

    def read(self):
        return json.loads(self.snapshot.read_text(encoding="utf-8"))

    def test_external_first_run_baseline(self):
        self.assertEqual(self.check(row("o/a"), row("o/b/s", "skills.sh")), [])
        self.assertEqual(self.read(), {"o/a": "github", "o/b/s": "skills.sh"})

    def test_external_new_key(self):
        self.check(row("o/a"))
        findings = self.check(row("o/a"), row("o/new"))
        self.assertEqual([f["id"] for f in findings], ["external-new:o/new"])
        self.assertEqual(findings[0]["severity"], "low")
        self.assertIn("o/new", findings[0]["detail"])
        self.assertIn("github", findings[0]["detail"])
        self.assertEqual(self.check(row("o/a"), row("o/new")), [])

    def test_external_fetch_raises_propagates(self):
        def fetch():
            raise RuntimeError("斷線")

        with self.assertRaisesRegex(RuntimeError, "斷線"):
            precheck.check_external(self.state, fetch=fetch)
        findings = precheck.run_checks(
            "weekly", [precheck.partial(precheck.check_external, self.state, fetch=fetch)])
        self.assertEqual([f["kind"] for f in findings], ["precheck-error"])
        self.assertIn("check_external", findings[0]["detail"])
        self.assertFalse(self.snapshot.exists())

    def test_external_empty_result_is_not_a_pass(self):
        self.check(row("o/a"))
        with self.assertRaises(RuntimeError):
            self.check()
        self.assertEqual(self.read(), {"o/a": "github"})

    def test_external_partial_marks_error(self):
        findings = self.check(row("o/b/s", "skills.sh"), PARTIAL)
        self.assertEqual([f["kind"] for f in findings], ["precheck-error"])
        self.assertEqual(findings[0]["severity"], "low")
        self.assertIn("gh 連不到", findings[0]["detail"])
        self.assertEqual(self.read(), {"o/b/s": "skills.sh"})

    def test_external_partial_keeps_failed_source_keys(self):
        self.check(row("o/a"), row("o/b/s", "skills.sh"))
        self.check(row("o/b/s", "skills.sh"), PARTIAL)
        self.assertEqual(self.check(row("o/a"), row("o/b/s", "skills.sh")), [])

    def test_external_partial_drops_fallen_keys_of_healthy_source(self):
        b, c = row("o/b/s", "skills.sh"), row("o/c/s", "skills.sh")
        self.check(row("o/a"), b, c)
        self.check(b, PARTIAL)  # GitHub 斷線，C 掉出 skills.sh 排行
        self.assertEqual(self.read(), {"o/a": "github", "o/b/s": "skills.sh"})
        findings = self.check(row("o/a"), b, c)
        self.assertEqual([f["id"] for f in findings], ["external-new:o/c/s"])

    def test_external_invalid_snapshot_is_not_first_run(self):
        self.state.mkdir(parents=True)
        for content in ("null\n", "[]\n", "{broken"):
            with self.subTest(content=content):
                self.snapshot.write_text(content, encoding="utf-8")
                findings = precheck.run_checks("weekly", [precheck.partial(
                    precheck.check_external, self.state, fetch=lambda: [row("o/a")])])
                self.assertEqual([f["kind"] for f in findings], ["precheck-error"])
                self.assertEqual(self.snapshot.read_text(encoding="utf-8"), content)

    def test_external_source_missing_from_baseline_is_not_new(self):
        self.check(row("o/b/s", "skills.sh"), PARTIAL)
        self.assertEqual(self.check(row("o/a"), row("o/b/s", "skills.sh")), [])
        self.assertEqual([f["id"] for f in self.check(row("o/new"))], ["external-new:o/new"])


class DefaultFetch(unittest.TestCase):
    @staticmethod
    def urlopen(skills):
        def open_(url, timeout):
            assert timeout == 20
            return io.BytesIO(json.dumps({"skills": skills}).encode())

        return open_

    SKILLS = [{"id": f"o/r/s{i}", "installs": i} for i in range(40)]
    REPOS = json.dumps([{"fullName": "o/a", "stargazersCount": 7}])

    def down(self, url, timeout):
        raise OSError("network down")

    def test_merges_top_30_of_each_source(self):
        rows = precheck.default_fetch(urlopen=self.urlopen(self.SKILLS), run=fake_run(0, self.REPOS))
        self.assertEqual(len(rows), 31)
        self.assertEqual(rows[0], {"key": "o/r/s39", "source": "skills.sh", "score": 39})
        self.assertEqual(rows[29]["key"], "o/r/s10")
        self.assertEqual(rows[30], {"key": "o/a", "source": "github", "score": 7})

    def test_one_source_down_is_partial(self):
        cases = {
            "skills.sh": (self.down, fake_run(0, self.REPOS)),
            "github": (self.urlopen(self.SKILLS), fake_run(1, stderr="HTTP 403")),
        }
        for failed, (urlopen, run) in cases.items():
            with self.subTest(failed=failed):
                rows = precheck.default_fetch(urlopen=urlopen, run=run)
                marks = [r for r in rows if r["key"] == "__partial__"]
                self.assertEqual([m["source"] for m in marks], [failed])
                self.assertGreater(len(rows), 1)

    def test_empty_source_counts_as_failed(self):
        rows = precheck.default_fetch(urlopen=self.urlopen([]), run=fake_run(0, self.REPOS))
        self.assertIn("__partial__", [r["key"] for r in rows])

    def test_both_down_raises(self):
        with self.assertRaisesRegex(RuntimeError, "network down.*HTTP 403"):
            precheck.default_fetch(urlopen=self.down, run=fake_run(1, stderr="HTTP 403"))


class Pending(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.path = self.state / "pending.json"

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    @staticmethod
    def item(fid, kind):
        return {"id": fid, "kind": kind, "detail": "d", "first_seen": "2026-12-15"}

    def test_missing_or_empty_is_nothing(self):
        self.assertEqual(precheck.check_pending(self.state), [])
        self.write([])
        self.assertEqual(precheck.check_pending(self.state), [])

    def test_only_cli_upgraded_does_not_wake(self):
        self.write([self.item("cli-upgraded:codex", "cli-upgraded")])
        self.assertEqual(precheck.check_pending(self.state), [])

    def test_other_kinds_become_one_finding(self):
        self.write([self.item("cli-upgraded:codex", "cli-upgraded"),
                    self.item("external-new:o/a", "external-new"),
                    self.item("ci-red", "ci-red")])
        findings = precheck.check_pending(self.state)
        self.assertEqual([(f["id"], f["kind"], f["severity"], f["autofix"]) for f in findings],
                         [("pending", "pending", "medium", False)])
        self.assertIn("external-new:o/a", findings[0]["detail"])
        self.assertIn("ci-red", findings[0]["detail"])
        self.assertNotIn("cli-upgraded", findings[0]["detail"])

    def test_invalid_file_is_not_a_pass(self):
        ok = self.item("ci-red", "ci-red")
        contents = ["{broken", "", "{}", "null", '["ci-red"]',
                    json.dumps([{k: v for k, v in ok.items() if k != "kind"}]),
                    json.dumps([{**ok, "id": 1}])]
        for content in contents:
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                findings = precheck.run_checks(
                    "weekly", [precheck.partial(precheck.check_pending, self.state)])
                self.assertEqual([f["id"] for f in findings], ["precheck-error:weekly:check_pending"])
                self.assertEqual(self.path.read_text(encoding="utf-8"), content)


class Delivery(unittest.TestCase):
    """一次性 finding 由 precheck 自己寫進 pending.json，agent 沒跑起來也不會掉。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.state = self.repo / "docs" / "bot" / "state"
        self.pending = self.state / "pending.json"
        self.ranks = [row("o/a")]
        self.version = "1.0"

    def checks(self, mode, repo):
        return [
            precheck.partial(precheck.check_cli_versions, self.state,
                             probe=lambda n: self.version if n == "codex" else None),
            precheck.partial(precheck.check_external, self.state, fetch=lambda: list(self.ranks)),
            precheck.partial(precheck.check_pending, self.state),
        ]

    def precheck(self):
        out = self.state / "findings.json"
        with mock.patch.object(precheck, "build_checks", self.checks), redirect_stdout(io.StringIO()):
            code = precheck.main(["--mode", "weekly", "--out", str(out), "--repo", str(self.repo)])
        return code, [f["id"] for f in json.loads(out.read_text(encoding="utf-8"))["findings"]]

    def items(self):
        return json.loads(self.pending.read_text(encoding="utf-8"))

    def test_external_new_survives_agent_never_running(self):
        self.assertEqual(self.precheck(), (3, []))
        self.assertFalse(self.pending.exists())
        self.ranks.append(row("o/new"))
        self.assertEqual(self.precheck(), (0, ["external-new:o/new"]))
        first = self.items()
        self.assertEqual(self.precheck(), (0, ["pending"]))
        self.assertEqual(self.items(), first)
        self.assertEqual([(i["id"], i["kind"]) for i in first], [("external-new:o/new", "external-new")])
        self.assertIn("o/new", first[0]["detail"])
        self.assertRegex(first[0]["first_seen"], r"^\d{4}-\d{2}-\d{2}$")

    def test_cli_upgrade_survives_next_round(self):
        self.precheck()
        self.version = "2.0"
        self.assertEqual(self.precheck(), (0, ["cli-upgraded:codex"]))
        self.assertEqual(self.precheck(), (3, []))  # 等月健檢，不叫醒
        self.assertEqual([i["id"] for i in self.items()], ["cli-upgraded:codex"])

    def test_merge_dedupes_and_keeps_first_seen(self):
        self.state.mkdir(parents=True)
        old = [{"id": "lock-changed:b", "kind": "lock-changed", "detail": "old", "first_seen": "2026-01-01"},
               {"id": "ci-red", "kind": "ci-red", "detail": "d", "first_seen": "2026-01-02"}]
        self.pending.write_text(json.dumps(old), encoding="utf-8")
        new = [precheck.finding("lock-changed", "medium", "new", key="b"),
               precheck.finding("validate-fail", "high", "v")]
        with mock.patch.object(self, "checks", lambda mode, repo: [lambda: new]):
            self.precheck()
        self.assertEqual(self.items(), [{**old[0], "detail": "new"}, old[1]])

    def test_invalid_pending_is_not_overwritten(self):
        self.precheck()
        self.ranks.append(row("o/new"))
        self.pending.write_text("{broken", encoding="utf-8")
        code, ids = self.precheck()
        self.assertEqual(code, 0)
        self.assertIn("external-new:o/new", ids)
        self.assertIn("precheck-error:pending-write", ids)
        self.assertEqual(self.pending.read_text(encoding="utf-8"), "{broken")


class RepoPaths(unittest.TestCase):
    """repo 與主 checkout 在家目錄外或內，結果檔、stdout、stderr 都只能寫 <repo>。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.main_root = self.tmp / "private-main"
        self.repo = self.tmp / "private-linked"
        gitdir = self.main_root / ".git" / "worktrees" / "bot"
        gitdir.mkdir(parents=True)
        (gitdir / "commondir").write_text("../..\n", encoding="utf-8")
        self.repo.mkdir()
        (self.repo / ".git").write_text(f"gitdir: {gitdir.as_posix()}\n", encoding="utf-8")

    def leaks(self):
        lines = []
        for root in (self.repo, self.main_root):
            native = str(root)
            lines += [f"{native}/a.txt", root.as_posix(), native.replace("\\", "/").replace("/", "\\"),
                      repr(native), native.upper()]
        return "\n".join(lines)

    def assert_clean(self, text):
        self.assertNotIn("private-", text.lower())

    def run_cli(self, checks, out, home):
        buf, err = io.StringIO(), io.StringIO()
        with mock.patch.object(precheck.Path, "home", return_value=home), \
                mock.patch.object(precheck, "build_checks", lambda mode, repo: checks):
            with redirect_stdout(buf), redirect_stderr(err):
                code = precheck.cli(["--mode", "weekly", "--out", str(out), "--repo", str(self.repo)])
        return code, buf.getvalue(), err.getvalue()

    def test_findings_and_report_file(self):
        def check_boom():
            raise RuntimeError(self.leaks())

        raw = {**ONE, "detail": self.leaks()}
        for where, home in (("outside", self.tmp / "home"), ("inside", self.tmp)):
            with self.subTest(home=where):
                out = self.tmp / "findings.json"
                checks = [check_boom, lambda: [raw], lambda: [precheck.finding("x", "low", self.leaks())]]
                self.run_cli(checks, out, home)
                findings = json.loads(out.read_text(encoding="utf-8"))["findings"]
                self.assertEqual(len(findings), 3)
                for f in findings:
                    self.assert_clean(f["detail"])
                    self.assertIn("<repo>", f["detail"])

    def test_repr_traceback_on_crash(self):
        out = self.repo / "isdir"
        out.mkdir()
        code, stdout, stderr = self.run_cli([], out, self.tmp / "home")
        self.assertEqual(code, 0)
        self.assertIn("Traceback", stderr)
        self.assert_clean(stdout)
        self.assert_clean(stderr)
        self.assertIn("<repo>", stderr)


class BuildChecks(unittest.TestCase):
    def test_weekly_checks_in_both_modes(self):
        for mode in ("weekly", "monthly"):
            checks = precheck.build_checks(mode, Path("r"))
            names = [c.func.__name__ for c in checks]
            for name in ("check_lock", "check_cli_versions", "check_external", "check_pending"):
                self.assertIn(name, names)
            states = [c.args[0] for c in checks if c.func.__name__ in ("check_cli_versions", "check_external", "check_pending")]
            self.assertEqual(states, [Path("r") / "docs" / "bot" / "state"] * 3)


class Redaction(unittest.TestCase):
    """家目錄與 email 不得出現在結果檔、stdout、stderr。用暫存目錄假冒家目錄。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "someone"
        self.home.mkdir()
        patcher = mock.patch.object(precheck.Path, "home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, checks, argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(precheck, "build_checks", lambda mode, repo: checks):
            with redirect_stdout(out), redirect_stderr(err):
                code = precheck.cli(argv)
        return code, out.getvalue(), err.getvalue()

    def assert_clean(self, text):
        self.assertNotIn("someone", text.lower())
        self.assertNotIn("user@example.com", text)

    def test_path_spellings(self):
        home = str(self.home)
        forward = home.replace("\\", "/")
        for spelled in (home, forward, forward.replace("/", "\\"), repr(home)[1:-1], home.upper()):
            with self.subTest(spelled=spelled):
                self.assert_clean(precheck.redact(f"open '{spelled}/a.txt'"))
                self.assertIn("~", precheck.redact(spelled))
        self.assertEqual(precheck.redact(f"{home}-other"), f"{home}-other")
        self.assertEqual(precheck.redact("mail <user@example.com>."), "mail <<email>>.")
        self.assertEqual(precheck.redact("actions/checkout@v5"), "actions/checkout@v5")

    def test_check_exception_and_validate_output_in_report(self):
        def check_boom():
            raise OSError(13, "denied for user@example.com", str(self.home / "secret.txt"))

        validate = fake_run(1, f"✗ {self.home / 'repo'}: user@example.com")
        checks = [check_boom, lambda: precheck.check_validate(Path("."), run=validate)]
        out = self.home.parent / "findings.json"
        code, _, _ = self.run_cli(checks, ["--mode", "weekly", "--out", str(out)])
        self.assertEqual(code, 0)
        findings = json.loads(out.read_text(encoding="utf-8"))["findings"]
        self.assertEqual([f["kind"] for f in findings], ["precheck-error", "validate-fail"])
        for f in findings:
            self.assert_clean(f["detail"])
            self.assertIn("~", f["detail"])
            self.assertIn("<email>", f["detail"])

    def test_raw_dict_from_check_is_redacted(self):
        raw = {**ONE, "detail": f"{self.home / 'a.txt'} user@example.com"}
        out = self.home.parent / "findings.json"
        self.run_cli([lambda: [raw]], ["--mode", "weekly", "--out", str(out)])
        detail = json.loads(out.read_text(encoding="utf-8"))["findings"][0]["detail"]
        self.assert_clean(detail)
        self.assertIn("~", detail)
        self.assertIn("<email>", detail)

    def test_cli_write_failure(self):
        out = self.home / "isdir"  # --out 指向目錄，寫檔必定失敗
        out.mkdir()
        code, stdout, stderr = self.run_cli([], ["--mode", "weekly", "--out", str(out)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["kind"], "precheck-error")
        self.assertIn("Traceback", stderr)
        self.assert_clean(stdout)
        self.assert_clean(stderr)

    def test_argument_error(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            precheck.cli(["--mode", "weekly", "--out", "x", str(self.home), "user@example.com"])
        self.assertIn("unrecognized arguments", err.getvalue())
        self.assert_clean(err.getvalue())


if __name__ == "__main__":
    unittest.main()
