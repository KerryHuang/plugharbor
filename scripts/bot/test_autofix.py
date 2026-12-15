"""autofix.py 的白名單、三個小修與 push 關卡測試。直接執行：python3 scripts/bot/test_autofix.py

只在 tempfile 建的 git repo 夾具裡跑；validate、push、ls-remote 一律用 fake run 攔下，不碰任何 remote。
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import autofix  # noqa: E402

GIT_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
FINDINGS = {"mode": "weekly", "findings": [
    {"id": "validate-fail", "kind": "validate-fail", "severity": "high", "detail": "d", "autofix": True}]}
MARKET = "\n".join([
    "{",
    '  "plugins": [',
    '    {"name": "alpha", "source": "./plugins/alpha", "version": "1.0.0"},',
    '    {"name": "beta", "source": "./plugins/beta", "version": "1.0.0"}',
    "  ]",
    "}",
    "",
])
README = "\n".join([
    "# demo",
    "",
    "| 外掛 | 版本 | 內容 |",
    "|------|------|------|",
    "| [alpha](./plugins/alpha/README.md) | 1.0.0 | a |",
    "| [beta](./plugins/beta/README.md) | 1.0.0 | b |",
    "",
    "### skills 與 agents",
    "",
    "| 外掛 | skills | agents |",
    "|------|--------|--------|",
    "| alpha | `one` | — |",
    "| beta | `two` | — |",
    "",
    "## 其他",
    "",
])


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, env=GIT_ENV, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout


def write(repo, rel, text):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def read(repo, rel):
    return (repo / rel).read_bytes().decode("utf-8")


def plugin_json(name, version):
    return json.dumps({"name": name, "version": version}) + "\n"


def changelog(*versions):
    return "# Changelog\n" + "".join(f"\n## [{v}] - 2026-01-01\n\n- x\n" for v in versions)


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.hooks = self.tmp / "hooks"
        self.repo.mkdir()
        self.hooks.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false"),
                           ("commit.gpgsign", "false"), ("core.hooksPath", self.hooks.as_posix())):
            git(self.repo, "config", key, value)
        write(self.repo, ".claude-plugin/marketplace.json", MARKET)
        write(self.repo, "README.md", README)
        for name, skill in (("alpha", "one"), ("beta", "two")):
            write(self.repo, f"plugins/{name}/.claude-plugin/plugin.json", plugin_json(name, "1.0.0"))
            write(self.repo, f"plugins/{name}/CHANGELOG.md", changelog("1.0.0"))
            write(self.repo, f"plugins/{name}/README.md", f"# {name}\n")
            write(self.repo, f"plugins/{name}/skills/{skill}/SKILL.md", f"---\nname: {skill}\n---\n")
        write(self.repo, "docs/bot/state/snap.json", "{}\n")
        self.commit("init")
        self.findings = self.tmp / "findings.json"
        self.findings.write_text(json.dumps(FINDINGS), encoding="utf-8")
        self.calls = []
        # 不讀本機真正的黑名單（CI 上也沒有）
        self.denylist = self.tmp / "denylist"
        self.denylist.write_text("# 說明\nsecret-word\n", encoding="utf-8")
        patcher = mock.patch.object(autofix.denylist.validate, "denylist_candidates", lambda: [self.denylist])
        patcher.start()
        self.addCleanup(patcher.stop)

    def commit(self, message):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", message)

    def head(self):
        return git(self.repo, "rev-parse", "HEAD").strip()

    def status(self):
        return git(self.repo, "status", "--porcelain", "--untracked-files=all")

    def bump(self, name="alpha", version="1.1.0", log=True):
        write(self.repo, f"plugins/{name}/.claude-plugin/plugin.json", plugin_json(name, version))
        if log:
            write(self.repo, f"plugins/{name}/CHANGELOG.md", changelog(version, "1.0.0"))
        self.commit("bump")

    def fake_run(self, validate=0, push=0, remote=None, output="validate says\n", broken=None):
        remote = remote or self.head()

        def run(args, **kwargs):
            if str(args[1]).endswith("validate.py"):
                return subprocess.CompletedProcess(args, validate, output, "")
            if args[2] == broken:
                return subprocess.CompletedProcess(args, 128, b"", f"{broken} broke\n".encode())
            if "ls-remote" in args:
                return subprocess.CompletedProcess(args, 0, f"{remote}\trefs/heads/main\n".encode(), b"")
            if "push" in args:
                self.calls.append(list(args))
                return subprocess.CompletedProcess(args, push, b"", b"rejected\n" if push else b"")
            return subprocess.run(args, **kwargs)

        return run

    def main(self, *extra, run=None, repo=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = autofix.main(["--findings", str(self.findings), "--repo", str(repo or self.repo), *extra],
                                run=run or self.fake_run())
        self.err = err.getvalue()
        return code, out.getvalue()


class Versions(Fixture):
    def test_version_sync_when_changelog_has_it(self):
        self.bump()
        changed = autofix.fix_versions(self.repo)
        self.assertEqual(sorted(changed), [".claude-plugin/marketplace.json", "README.md"])
        self.assertEqual(read(self.repo, ".claude-plugin/marketplace.json"),
                         MARKET.replace('alpha", "version": "1.0.0"', 'alpha", "version": "1.1.0"'))
        self.assertEqual(read(self.repo, "README.md"),
                         README.replace("alpha/README.md) | 1.0.0 |", "alpha/README.md) | 1.1.0 |"))

    def test_version_skip_when_changelog_missing(self):
        self.bump(log=False)
        skipped = []
        self.assertEqual(autofix.fix_versions(self.repo, skipped), [])
        self.assertEqual(read(self.repo, ".claude-plugin/marketplace.json"), MARKET)
        self.assertEqual(read(self.repo, "README.md"), README)
        self.assertIn("alpha", "".join(skipped))

    def test_version_skip_when_changelog_top_is_newer(self):
        self.bump()
        write(self.repo, "plugins/alpha/CHANGELOG.md", changelog("1.2.0", "1.1.0"))
        self.assertEqual(autofix.fix_versions(self.repo), [])

    def test_version_keeps_crlf(self):
        write(self.repo, "README.md", README.replace("\n", "\r\n"))
        self.bump()
        autofix.fix_versions(self.repo)
        text = read(self.repo, "README.md")
        self.assertEqual(text.count("\r\n"), README.count("\n"))
        self.assertIn("| 1.1.0 |", text)


class Lists(Fixture):
    def test_readme_adds_missing_row_only(self):
        extra = README.replace("| beta | `two` | — |\n", "").replace("| alpha | `one` |", "| alpha | `one` `gone` |")
        write(self.repo, "README.md", extra)
        self.assertEqual(autofix.fix_readme_lists(self.repo), ["README.md"])
        # beta 整列補回；alpha 多列的 gone 不動
        self.assertEqual(read(self.repo, "README.md"),
                         extra.replace("| alpha | `one` `gone` | — |\n",
                                       "| alpha | `one` `gone` | — |\n| beta | `two` | — |\n"))

    def test_readme_appends_missing_names(self):
        write(self.repo, "plugins/alpha/skills/three/SKILL.md", "x\n")
        write(self.repo, "plugins/alpha/agents/helper.md", "x\n")
        autofix.fix_readme_lists(self.repo)
        self.assertEqual(read(self.repo, "README.md"),
                         README.replace("| alpha | `one` | — |", "| alpha | `one` `three` | `helper` |"))

    def test_readme_row_with_extra_is_left_alone(self):
        text = README.replace("| alpha | `one` |", "| alpha | `old` |")
        write(self.repo, "README.md", text)
        self.assertEqual(autofix.fix_readme_lists(self.repo), [])
        self.assertEqual(read(self.repo, "README.md"), text)


class Refs(Fixture):
    def setup_rename(self, doc, old, new):
        write(self.repo, old, "content\n" * 5)
        write(self.repo, doc, "見 `references/old.md`。\n")
        self.commit("add")
        (self.repo / new).parent.mkdir(parents=True, exist_ok=True)
        git(self.repo, "mv", old, new)
        self.commit("rename")

    def test_rewrites_unique_rename(self):
        self.setup_rename("plugins/alpha/README.md", "plugins/alpha/references/old.md",
                          "plugins/alpha/references/new.md")
        self.assertEqual(autofix.fix_broken_refs(self.repo), ["plugins/alpha/README.md"])
        self.assertEqual(read(self.repo, "plugins/alpha/README.md"), "見 `references/new.md`。\n")

    def test_ambiguous_rename_is_left_alone(self):
        old = "plugins/alpha/references/old.md"
        self.setup_rename("plugins/alpha/README.md", old, "plugins/alpha/references/new.md")
        write(self.repo, old, "other\n" * 5)
        self.commit("again")
        git(self.repo, "mv", old, "plugins/alpha/references/else.md")
        self.commit("rename again")
        self.assertEqual(autofix.fix_broken_refs(self.repo), [])

    def test_never_edits_skill_files(self):
        doc = "plugins/alpha/skills/one/SKILL.md"
        self.setup_rename(doc, "plugins/alpha/references/old.md", "plugins/alpha/references/new.md")
        self.assertEqual(autofix.fix_broken_refs(self.repo), [])
        self.assertIn("old.md", read(self.repo, doc))


class Gate(Fixture):
    def test_gate_accepts_whitelist(self):
        changed = [".claude-plugin/marketplace.json", "README.md", "plugins/alpha/README.md",
                   "plugins/alpha/.claude-plugin/plugin.json", "docs/agent-parity.md", "docs/bot/state/snap.json"]
        ok, reason = autofix.gate(self.repo, changed, run=self.fake_run())
        self.assertTrue(ok, reason)

    def test_gate_rejects_skills_path(self):
        for path in ("plugins/x/skills/y/SKILL.md", "docs/bot/skills/a.md", "docs/bot/hooks/a.sh",
                     "plugins/agents/README.md"):
            ok, _ = autofix.gate(self.repo, [path], run=self.fake_run())
            self.assertFalse(ok, path)

    def test_gate_rejects_non_whitelist(self):
        for path in ("scripts/ci/validate.py", "plugins/x/y/README.md", "docs/bot/../../x", "AGENTS.md",
                     "README.md\nx"):
            ok, _ = autofix.gate(self.repo, [path], run=self.fake_run())
            self.assertFalse(ok, path)

    def test_gate_requires_validate_pass(self):
        ok, reason = autofix.gate(self.repo, ["README.md"], run=self.fake_run(validate=1))
        self.assertFalse(ok)
        self.assertIn("validate says", reason)


class Main(Fixture):
    def test_dirty_worktree_returns_4(self):
        self.bump()
        for rel in ("plugins/alpha/README.md", "docs/bot/reports/r.md"):
            with self.subTest(rel=rel):
                write(self.repo, rel, "殘留\n")
                code, out = self.main("--push")
                self.assertEqual(code, 4)
                self.assertIn(rel, out)
                self.assertEqual(read(self.repo, rel), "殘留\n")
                self.assertEqual(read(self.repo, ".claude-plugin/marketplace.json"), MARKET)
                git(self.repo, "checkout", "-q", "--", ".")
                git(self.repo, "clean", "-qfd")  # 夾具 repo，清掉本子案例的殘留
        self.assertEqual(self.calls, [])

    def test_gate_fail_restores_and_returns_5(self):
        self.bump()
        write(self.repo, "docs/bot/state/snap.json", '{"new": 1}\n')
        head = self.head()
        code, out = self.main("--push", run=self.fake_run(validate=1))
        self.assertEqual(code, 5)
        self.assertIn("validate says", out)
        self.assertEqual(read(self.repo, ".claude-plugin/marketplace.json"), MARKET)
        self.assertEqual(read(self.repo, "README.md"), README)
        self.assertEqual(read(self.repo, "docs/bot/state/snap.json"), '{"new": 1}\n')  # 快照不還原
        self.assertEqual(self.head(), head)
        self.assertEqual(self.calls, [])

    def test_no_push_leaves_changes(self):
        self.bump()
        head = self.head()
        self.assertEqual(self.main()[0], 0)
        self.assertIn("1.1.0", read(self.repo, "README.md"))
        self.assertEqual(self.head(), head)
        self.assertEqual(self.calls, [])

    def test_push_commits_fixes_and_state(self):
        self.bump()
        write(self.repo, "docs/bot/state/snap.json", '{"new": 1}\n')
        write(self.repo, "docs/bot/state/fresh.json", "{}\n")
        start = self.head()
        code, out = self.main("--push")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.status(), "")
        self.assertEqual(git(self.repo, "rev-parse", "HEAD^").strip(), start)
        self.assertEqual(sorted(git(self.repo, "diff", "--name-only", start, "HEAD").splitlines()),
                         [".claude-plugin/marketplace.json", "README.md",
                          "docs/bot/state/fresh.json", "docs/bot/state/snap.json"])
        message = git(self.repo, "log", "-1", "--format=%B")
        self.assertTrue(message.startswith("fix(bot): "))
        self.assertEqual(message.rstrip().splitlines()[-1], "Harbor-Bot: autofix")
        self.assertNotIn("Co-Authored-By", message)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][-3:], ["push", "origin", "HEAD:main"])

    def assert_rolled_back(self, start):
        self.assertEqual(self.head(), start)
        self.assertEqual(self.status(), "")
        self.assertEqual(read(self.repo, "README.md"), README)

    def test_push_failure_rolls_back(self):
        self.bump()
        start = self.head()
        self.assertEqual(self.main("--push", run=self.fake_run(push=1))[0], 5)
        self.assertIn("git push exit 1", self.err)
        self.assert_rolled_back(start)

    def test_unpushed_commits_are_not_pushed(self):
        remote = self.head()
        self.bump()
        start = self.head()
        self.assertEqual(self.main("--push", run=self.fake_run(remote=remote))[0], 5)
        self.assertIn("遠端 main 不一致", self.err)
        self.assertEqual(self.calls, [])
        self.assert_rolled_back(start)

    def test_hook_adding_files_blocks_push(self):
        self.bump()
        hook = self.hooks / "pre-commit"
        hook.write_bytes(b"#!/bin/sh\necho x > extra.txt\ngit add extra.txt\n")
        hook.chmod(0o755)
        start = self.head()
        code, out = self.main("--push")
        self.assertEqual(code, 5)
        self.assertIn("被 hook 改過", self.err)
        self.assertIn("需人工處理", out)  # hook 多塞的檔留著，不能當成還原完成
        self.assertIn("extra.txt", out)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.head(), start)
        self.assertEqual(read(self.repo, "README.md"), README)

    def test_crash_mid_fix_restores(self):
        self.bump()
        start = self.head()
        with mock.patch.object(autofix, "fix_readme_lists", side_effect=RuntimeError("boom")):
            code, out = self.main("--push")
        self.assertEqual(code, 5)
        self.assertIn("boom", out)
        self.assertIn("RuntimeError: boom", self.err)
        self.assert_rolled_back(start)

    def test_rollback_failure_still_returns_5(self):
        self.bump()
        for command in ("reset", "restore"):
            with self.subTest(command=command):
                code, out = self.main("--push", run=self.fake_run(validate=1, broken=command))
                self.assertEqual(code, 5)
                report = json.loads(out.splitlines()[-1])
                self.assertEqual(report["kind"], "autofix-blocked")
                self.assertIn("validate says", report["detail"])  # 原拒絕原因保留
                self.assertIn("還原未完成，需人工處理", report["detail"])
                self.assertIn(f"{command} broke", report["detail"])
                self.assertIn(f"{command} broke", self.err)
                git(self.repo, "checkout", "-q", "--", ".")

    def assert_hides(self, root, text):
        for form in (str(root), root.as_posix(), str(root).replace("\\", "\\\\")):
            self.assertNotIn(form.lower(), text.lower())

    def test_output_hides_paths_outside_home(self):
        self.bump()
        linked = self.tmp / "linked"
        git(self.repo, "worktree", "add", "-q", "-b", "bot", str(linked))
        repo, main = linked.resolve(), self.repo.resolve()
        leaks = f"{repo}\n{repo.as_posix()}/a\n{str(repo)!r}\n{main}\n{main.as_posix()}/.git/index.lock"
        with mock.patch.object(Path, "home", return_value=self.tmp / "home"):
            for name, run, crash in (("crash", self.fake_run(), FileNotFoundError(leaks)),
                                     ("gate", self.fake_run(validate=1, output=leaks), None)):
                with self.subTest(name=name):
                    fix = mock.patch.object(autofix, "fix_readme_lists", side_effect=crash, return_value=[])
                    with fix:
                        code, out = self.main(run=run, repo=linked)
                    self.assertEqual(code, 5)
                    detail = json.loads(out.splitlines()[-1])["detail"]
                    self.assertIn("<repo>", detail)
                    for root in (repo, main):
                        self.assert_hides(root, detail)
                        self.assert_hides(root, self.err)

    BAD_DENYLISTS = {"缺檔": None, "空檔": b"", "只有註解": b"# a\n\n  # b\n",
                     "正規式壞掉": b"regex:(\n", "帶 BOM": b"\xef\xbb\xbf# a\n"}

    def set_denylist(self, content):
        self.denylist.unlink(missing_ok=True)
        if content is not None:
            self.denylist.write_bytes(content)

    def test_push_refused_without_usable_denylist(self):
        self.bump()
        start = self.head()
        for name, content in self.BAD_DENYLISTS.items():
            with self.subTest(name=name):
                self.set_denylist(content)
                code, out = self.main("--push")
                self.assertEqual(code, 5)
                self.assertIn("黑名單", json.loads(out.splitlines()[-1])["detail"])
                self.assertEqual(self.calls, [])
                self.assert_rolled_back(start)

    def test_denylist_cli_exit_code(self):
        for name, content in {**self.BAD_DENYLISTS, "正常": b"regex:ab+c\n"}.items():
            with self.subTest(name=name):
                self.set_denylist(content)
                with redirect_stdout(io.StringIO()) as out:
                    code = autofix.denylist.main()
                self.assertEqual(code, 0 if name == "正常" else 1, out.getvalue())

    def test_no_autofix_findings_does_nothing(self):
        self.bump()
        self.findings.write_text(json.dumps({"findings": [{"autofix": False}]}), encoding="utf-8")
        self.assertEqual(self.main("--push")[0], 0)
        self.assertEqual(read(self.repo, "README.md"), README)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
