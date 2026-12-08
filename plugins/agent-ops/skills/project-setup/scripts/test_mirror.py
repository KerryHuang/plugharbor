#!/usr/bin/env python3
"""mirror.py 的測試：python3 test_mirror.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import mirror  # noqa: E402

GIT_ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, env=GIT_ENV, check=True,
                   capture_output=True, text=True)


def can_symlink():
    with tempfile.TemporaryDirectory() as d:
        try:
            os.symlink(d, os.path.join(d, "probe"), target_is_directory=True)
            return True
        except (OSError, NotImplementedError):  # 沒開開發人員模式的 Windows
            return False


CAN_SYMLINK = can_symlink()
needs_symlink = unittest.skipUnless(CAN_SYMLINK, "不能建 symlink")


class MirrorBase(unittest.TestCase):
    dirname = "proj"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / self.dirname
        self.root.mkdir()

    def skill(self, name, body="# x\n"):
        d = self.root / ".claude" / "skills" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(body, encoding="utf-8")
        return d


class TestMirror(MirrorBase):
    @needs_symlink
    def test_links_each_skill(self):
        self.skill("a", "hello")
        r = mirror.mirror(self.root)
        link = self.root / ".agents" / "skills" / "a"
        self.assertEqual(r["linked"], ["a"])
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), os.path.join("..", "..", ".claude", "skills", "a"))
        self.assertEqual((link / "SKILL.md").read_text(encoding="utf-8"), "hello")

    def test_ignores_files_and_dirs_without_skill_md(self):
        self.skill("a")
        (self.root / ".claude" / "skills" / "noskill").mkdir()
        (self.root / ".claude" / "skills" / "file.txt").write_text("x", encoding="utf-8")
        r = mirror.mirror(self.root)
        self.assertEqual(r["linked" if CAN_SYMLINK else "copied"], ["a"])

    def test_no_skills_dir(self):
        self.assertEqual(mirror.mirror(self.root), {"linked": [], "copied": [], "skipped": []})

    def test_existing_real_dir_skipped(self):
        self.skill("a")
        d = self.root / ".agents" / "skills" / "a"
        d.mkdir(parents=True)
        (d / "mine.txt").write_text("keep", encoding="utf-8")
        r = mirror.mirror(self.root)
        self.assertEqual(r["skipped"], ["a"])
        self.assertEqual(r["linked"], [])
        self.assertEqual((d / "mine.txt").read_text(encoding="utf-8"), "keep")
        self.assertFalse(d.is_symlink())

    @needs_symlink
    def test_symlink_elsewhere_skipped(self):
        self.skill("a")
        other = self.root / "other"
        other.mkdir()
        dest = self.root / ".agents" / "skills" / "a"
        dest.parent.mkdir(parents=True)
        os.symlink(str(other), str(dest))
        r = mirror.mirror(self.root)
        self.assertEqual(r["skipped"], ["a"])
        self.assertEqual(dest.resolve(), other.resolve())  # Windows 的 readlink 帶 \\?\ 前綴，不比字串

    def test_rerun_idempotent(self):
        self.skill("a")
        mirror.mirror(self.root)
        r = mirror.mirror(self.root)
        self.assertEqual(r, {"linked": [], "copied": [], "skipped": []})

    def test_symlink_unsupported_falls_back_to_copy(self):
        d = self.skill("a", "hello")
        (d / "sub").mkdir()
        (d / "sub" / "f.txt").write_text("f", encoding="utf-8")
        with mock.patch("os.symlink", side_effect=OSError):
            r = mirror.mirror(self.root)
            self.assertEqual(r["copied"], ["a"])
            dest = self.root / ".agents" / "skills" / "a"
            self.assertFalse(dest.is_symlink())
            self.assertTrue((dest / ".mirror-source").is_file())
            self.assertEqual((dest / "sub" / "f.txt").read_text(encoding="utf-8"), "f")
            r2 = mirror.mirror(self.root)
            self.assertEqual(r2, {"linked": [], "copied": [], "skipped": []})

    def test_copy_changed_source_not_overwritten(self):
        d = self.skill("a", "v1")
        with mock.patch("os.symlink", side_effect=OSError):
            mirror.mirror(self.root)
            (d / "SKILL.md").write_text("v2", encoding="utf-8")
            r = mirror.mirror(self.root)
        self.assertEqual(r["skipped"], ["a"])
        dest = self.root / ".agents" / "skills" / "a"
        self.assertEqual((dest / "SKILL.md").read_text(encoding="utf-8"), "v1")

    @needs_symlink
    def test_copy_does_not_follow_symlinks(self):
        d = self.skill("a")
        secret = self.root / "secret.txt"
        secret.write_text("s", encoding="utf-8")
        os.symlink(str(secret), str(d / "link.txt"))
        real = os.symlink
        calls = []

        def fail_first(*a, **k):  # 只讓鏡像那次建 link 失敗；copytree 還原 symlink 要正常
            if not calls:
                calls.append(1)
                raise OSError
            return real(*a, **k)

        with mock.patch("os.symlink", side_effect=fail_first):
            mirror.mirror(self.root)
        copied = self.root / ".agents" / "skills" / "a" / "link.txt"
        self.assertTrue(copied.is_symlink())

    def test_copy_failure_removes_partial(self):
        self.skill("a")
        with mock.patch("os.symlink", side_effect=OSError), \
                mock.patch("mirror._write_marker", side_effect=OSError("boom")):
            r = mirror.mirror(self.root)
        self.assertEqual(r["skipped"], ["a"])
        self.assertFalse((self.root / ".agents" / "skills" / "a").exists())


class TestCjk(MirrorBase):
    dirname = "我的 專案"

    def test_path_with_space_and_cjk(self):
        self.skill("技能 一", "內容")
        git("init", "-q", str(self.root))
        r = mirror.mirror(self.root)
        self.assertEqual(r["linked" if CAN_SYMLINK else "copied"], ["技能 一"])
        link = self.root / ".agents" / "skills" / "技能 一"
        self.assertEqual((link / "SKILL.md").read_text(encoding="utf-8"), "內容")
        added = mirror.exclude(self.root, [".agents/skills/技能 一"])
        self.assertEqual(added, ["/.agents/skills/技能 一"])
        text = (self.root / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertIn("/.agents/skills/技能 一\n", text)


class TestExclude(MirrorBase):
    def setUp(self):
        super().setUp()
        git("init", "-q", str(self.root))
        self.file = self.root / ".git" / "info" / "exclude"

    def test_exclude_idempotent(self):
        self.assertEqual(mirror.exclude(self.root, [".agents/skills/a"]), ["/.agents/skills/a"])
        self.assertEqual(mirror.exclude(self.root, ["/.agents/skills/a"]), [])
        lines = self.file.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count("/.agents/skills/a"), 1)

    def test_unanchored_existing_line_counts_as_present(self):
        self.file.write_text(".pi/settings.json\n", encoding="utf-8")
        self.assertEqual(mirror.exclude(self.root, [".pi/settings.json"]), [])
        self.assertEqual(self.file.read_text(encoding="utf-8"), ".pi/settings.json\n")

    def test_preserves_existing_without_trailing_newline(self):
        self.file.write_text("# keep\n*.log", encoding="utf-8")
        mirror.exclude(self.root, ["x"])
        self.assertEqual(self.file.read_text(encoding="utf-8"), "# keep\n*.log\n/x\n")

    def test_dedupe_within_call(self):
        self.assertEqual(mirror.exclude(self.root, ["a", "a"]), ["/a"])

    def test_not_git_repo_errors_without_creating_git(self):
        plain = self.root.parent / "plain"
        plain.mkdir()
        with self.assertRaises(mirror.NotGitRepo):
            mirror.exclude(plain, ["a"])
        self.assertFalse((plain / ".git").exists())

    def test_git_file_worktree_style(self):
        wt = self.root.parent / "wt"
        gitdir = self.root.parent / "realgit"
        git("init", "-q", "--separate-git-dir", str(gitdir), str(wt))
        self.assertTrue((wt / ".git").is_file())
        with mock.patch.dict(os.environ, GIT_ENV):
            added = mirror.exclude(wt, ["a"])
        self.assertEqual(added, ["/a"])
        self.assertIn("/a\n", (gitdir / "info" / "exclude").read_text(encoding="utf-8"))


class TestExcludeSubdir(MirrorBase):
    def setUp(self):
        super().setUp()
        git("init", "-q", str(self.root))
        self.sub = self.root / "sub"
        self.sub.mkdir()

    def test_subdir_lines_anchored_to_toplevel(self):
        added = mirror.exclude(self.sub, [".agents/skills/x", "AGENTS.md"])
        self.assertEqual(added, ["/sub/.agents/skills/x", "/sub/AGENTS.md"])
        text = (self.root / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertIn("/sub/AGENTS.md\n", text)
        self.assertEqual(mirror.exclude(self.sub, ["AGENTS.md"]), [])

    def test_subdir_really_ignored(self):
        (self.sub / "AGENTS.md").write_text("x", encoding="utf-8")
        mirror.exclude(self.sub, ["AGENTS.md"])
        out = subprocess.run(["git", "status", "--short"], cwd=self.root, env=GIT_ENV,
                             capture_output=True, text=True).stdout
        self.assertEqual(out.strip(), "")

    def test_subdir_not_confused_by_toplevel_line(self):
        f = self.root / ".git" / "info" / "exclude"
        f.write_text("/AGENTS.md\n", encoding="utf-8")
        self.assertEqual(mirror.exclude(self.sub, ["AGENTS.md"]), ["/sub/AGENTS.md"])


class TestAnchorNormalize(MirrorBase):
    def setUp(self):
        super().setUp()
        git("init", "-q", str(self.root))
        self.file = self.root / ".git" / "info" / "exclude"

    def test_leading_dot_slash_and_trailing_slash(self):
        self.assertEqual(mirror.exclude(self.root, ["./x", "y/"]), ["/x", "/y"])

    def test_existing_trailing_slash_line_counts_as_present(self):
        self.file.write_text(".agents/plugharbor/\n", encoding="utf-8")
        self.assertEqual(mirror.exclude(self.root, [".agents/plugharbor"]), [])
        self.assertEqual(mirror.exclude(self.root, ["./.agents/plugharbor/"]), [])

    def test_dot_slash_equals_plain_in_one_call(self):
        self.assertEqual(mirror.exclude(self.root, ["./a", "a", "a/"]), ["/a"])

    def test_symlink_with_trailing_slash_really_ignored(self):
        self.skill("s")
        mirror.mirror(self.root)
        mirror.exclude(self.root, [".agents/skills/s/", ".claude/skills/s/"])
        out = subprocess.run(["git", "status", "--short"], cwd=self.root, env=GIT_ENV,
                             capture_output=True, text=True).stdout
        self.assertEqual(out.strip(), "")


class TestOutsideProject(MirrorBase):
    @needs_symlink
    def test_symlinked_agents_dir_outside_is_skipped(self):
        self.skill("a")
        outside = self.root.parent / "outside"
        outside.mkdir()
        os.symlink(str(outside), str(self.root / ".agents"))
        r = mirror.mirror(self.root)
        self.assertEqual(r, {"linked": [], "copied": [], "skipped": ["a"]})
        self.assertEqual(list(outside.iterdir()), [])

    @needs_symlink
    def test_symlinked_agents_skills_outside_is_skipped(self):
        self.skill("a")
        outside = self.root.parent / "outside"
        outside.mkdir()
        (self.root / ".agents").mkdir()
        os.symlink(str(outside), str(self.root / ".agents" / "skills"))
        self.assertEqual(mirror.mirror(self.root)["skipped"], ["a"])
        self.assertEqual(list(outside.iterdir()), [])


class TestAgentsRules(MirrorBase):
    """原 dual-tool-mirror 的 agents／rules 轉換：同一套「不覆寫別人的檔」規則。"""

    def put(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
        return p

    def read(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    AGENT = ('---\nname: 審查者\ndescription: 看 "引號" 與 \\ 反斜線\ntools: Read\n---\n\n'
             '內文 """ 三引號 C:\\x\n\n')

    def test_converts_agent_and_rule(self):
        self.put(".claude/agents/r.md", self.AGENT)
        self.put(".claude/rules/sub/p.md", '---\r\npaths:\r\n  - "a/**"\r\n---\r\n內文\r\n')
        self.put(".claude/rules/plain.md", "# 無 frontmatter\n")
        r = mirror.mirror_agents_rules(self.root)
        self.assertEqual(sorted(r["written"]), [".agents/rules/plain.md", ".agents/rules/sub/p.md", ".codex/agents/r.toml"])
        toml = self.read(".codex/agents/r.toml")
        self.assertEqual(toml, 'name = "審查者"\ndescription = "看 \\"引號\\" 與 \\\\ 反斜線"\n'
                               'developer_instructions = """\n內文 \\"\\"\\" 三引號 C:\\\\x"""\n')
        self.assertNotIn("Read", toml)
        self.assertEqual(self.read(".agents/rules/sub/p.md"), '---\npaths:\n  - "a/**"\ntrigger: always_on\n---\n內文\n')
        self.assertEqual(self.read(".agents/rules/plain.md"), "---\ntrigger: always_on\n---\n# 無 frontmatter\n")
        again = mirror.mirror_agents_rules(self.root)
        self.assertEqual(again, {"written": [], "removed": [], "skipped": []})

    def test_updates_own_output_when_source_changes(self):
        src = self.put(".claude/rules/a.md", "v1\n")
        mirror.mirror_agents_rules(self.root)
        src.write_text("v2\n", encoding="utf-8")
        self.assertEqual(mirror.mirror_agents_rules(self.root)["written"], [".agents/rules/a.md"])
        self.assertIn("v2", self.read(".agents/rules/a.md"))

    def test_never_overwrites_foreign_or_hand_edited_file(self):
        self.put(".claude/rules/a.md", "src\n")
        self.put(".agents/rules/a.md", "別人寫的\n")
        r = mirror.mirror_agents_rules(self.root)
        self.assertEqual(r["skipped"], [".agents/rules/a.md"])
        self.assertEqual(self.read(".agents/rules/a.md"), "別人寫的\n")
        (self.root / ".agents/rules/a.md").unlink()
        mirror.mirror_agents_rules(self.root)
        self.put(".agents/rules/a.md", "手改\n")
        self.put(".claude/rules/a.md", "src v2\n")
        self.assertEqual(mirror.mirror_agents_rules(self.root)["skipped"], [".agents/rules/a.md"])
        self.assertEqual(self.read(".agents/rules/a.md"), "手改\n")

    def test_adopts_identical_existing_output_even_with_crlf(self):
        self.put(".claude/rules/a.md", "x\n")
        self.put(".agents/rules/a.md", "---\r\ntrigger: always_on\r\n---\r\nx\r\n")
        self.assertEqual(mirror.mirror_agents_rules(self.root), {"written": [], "removed": [], "skipped": []})
        self.put(".claude/rules/a.md", "y\n")
        self.assertEqual(mirror.mirror_agents_rules(self.root)["written"], [".agents/rules/a.md"])

    def test_removes_only_own_unchanged_output(self):
        self.put(".claude/rules/keep.md", "k\n")
        gone = self.put(".claude/rules/gone.md", "g\n")
        edited = self.put(".claude/rules/edited.md", "e\n")
        agent = self.put(".claude/agents/a.md", self.AGENT)
        self.put(".codex/agents/mine.toml", "name = 1\n")
        mirror.mirror_agents_rules(self.root)
        self.put(".agents/rules/edited.md", "手改\n")
        for f in (gone, edited, agent):
            f.unlink()
        r = mirror.mirror_agents_rules(self.root)
        self.assertEqual(sorted(r["removed"]), [".agents/rules/gone.md", ".codex/agents/a.toml"])
        self.assertEqual(r["skipped"], [".agents/rules/edited.md"])
        self.assertTrue((self.root / ".codex/agents/mine.toml").is_file())
        self.assertTrue((self.root / ".agents/rules/edited.md").is_file())

    def test_empty_rules_source_does_not_delete(self):
        src = self.put(".claude/rules/a.md", "a\n")
        mirror.mirror_agents_rules(self.root)
        src.unlink()
        self.assertEqual(mirror.mirror_agents_rules(self.root)["removed"], [])
        self.assertTrue((self.root / ".agents/rules/a.md").is_file())

    @needs_symlink
    def test_output_dir_symlinked_outside_is_skipped(self):
        self.put(".claude/agents/a.md", self.AGENT)
        outside = self.root.parent / "outside"
        outside.mkdir()
        os.symlink(str(outside), str(self.root / ".codex"))
        self.assertEqual(mirror.mirror_agents_rules(self.root)["skipped"], [".codex/agents/a.toml"])
        self.assertEqual(list(outside.iterdir()), [])


class TestSyncSkills(MirrorBase):
    """--sync：複製模式的副本要跟得上來源，但仍不覆寫別人的內容。"""

    def copy_mirror(self):
        with mock.patch("os.symlink", side_effect=OSError):
            return mirror.mirror(self.root, sync=True)

    def dest(self, name):
        return self.root / ".agents" / "skills" / name

    def test_updates_own_unchanged_copy_only(self):
        a, b = self.skill("a", "v1"), self.skill("b", "v1")
        self.copy_mirror()
        (a / "SKILL.md").write_text("v2", encoding="utf-8")
        (b / "SKILL.md").write_text("v2", encoding="utf-8")
        (self.dest("b") / "SKILL.md").write_text("手改", encoding="utf-8")
        r = self.copy_mirror()
        self.assertEqual((r["updated"], r["skipped"]), (["a"], ["b"]))
        self.assertEqual((self.dest("a") / "SKILL.md").read_text(encoding="utf-8"), "v2")
        self.assertEqual((self.dest("b") / "SKILL.md").read_text(encoding="utf-8"), "手改")

    def test_adopts_identical_unmarked_copy(self):
        self.skill("a", "v1")
        self.dest("a").mkdir(parents=True)
        (self.dest("a") / "SKILL.md").write_bytes((self.root / ".claude/skills/a/SKILL.md").read_bytes())
        self.assertEqual(self.copy_mirror()["skipped"], [])
        self.assertTrue((self.dest("a") / ".mirror-source").is_file())

    def test_removes_own_copy_but_keeps_others(self):
        self.skill("keep")
        gone = self.skill("gone")
        self.copy_mirror()
        installed = self.dest("installed")  # install-project 的複製模式
        installed.mkdir()
        (installed / ".plugharbor-root").write_text("x", encoding="utf-8")
        shutil.rmtree(gone)
        self.assertEqual(self.copy_mirror()["removed"], ["gone"])
        self.assertFalse(self.dest("gone").exists())
        self.assertTrue((installed / ".plugharbor-root").is_file())

    def test_empty_source_does_not_delete(self):
        a = self.skill("a")
        self.copy_mirror()
        shutil.rmtree(a)
        self.assertEqual(self.copy_mirror()["removed"], [])
        self.assertTrue(self.dest("a").is_dir())


class TestRuntimeJunk(MirrorBase):
    def test_pycache_in_copy_still_updates(self):
        src = self.skill("a", "v1")
        with mock.patch("os.symlink", side_effect=OSError):
            mirror.mirror(self.root, sync=True)
            dest = self.root / ".agents" / "skills" / "a"
            (dest / "scripts" / "__pycache__").mkdir(parents=True)
            (dest / "scripts" / "__pycache__" / "m.cpython-312.pyc").write_bytes(b"x")
            (dest / "stray.pyc").write_bytes(b"x")
            (dest / ".DS_Store").write_bytes(b"x")
            (src / "SKILL.md").write_text("v2", encoding="utf-8")
            r = mirror.mirror(self.root, sync=True)
        self.assertEqual((r["updated"], r["skipped"]), (["a"], []))
        self.assertEqual((dest / "SKILL.md").read_text(encoding="utf-8"), "v2")


@needs_symlink
class TestSharedWithSource(MirrorBase):
    """副本位置解開 symlink 後就是來源：不認領、不寫標記、不寫 manifest，也不叫人刪。"""

    def link(self, target, rel):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, str(p), target_is_directory=True)

    def files(self):
        return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file())

    def test_agents_skills_links_into_claude(self):
        self.skill("a")
        extra = self.root / ".claude" / "skills" / "no-skill-md"
        extra.mkdir()
        (extra / ".mirror-source").write_text(mirror._digest(extra), encoding="utf-8")
        self.link(os.path.join("..", ".claude", "skills"), ".agents/skills")
        before = self.files()
        for sync in (False, True):
            r = mirror.mirror(self.root, sync=sync)
            self.assertEqual(r["skipped"], ["a"])
            self.assertEqual(self.files(), before)

    def test_source_links_into_agents(self):
        d = self.root / ".agents" / "skills" / "a"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text("x", encoding="utf-8")
        self.link(os.path.join("..", ".agents", "skills"), ".claude/skills")
        before = self.files()
        self.assertEqual(mirror.mirror(self.root, sync=True)["skipped"], ["a"])
        self.assertEqual(self.files(), before)

    def test_whole_agents_dir_and_rules_link_into_claude(self):
        rules = self.root / ".claude" / "rules"
        rules.mkdir(parents=True)
        (rules / "r.md").write_text("---\ntrigger: always_on\n---\nx\n", encoding="utf-8")
        self.link(".claude", ".agents")
        before = self.files()
        r = mirror.mirror_agents_rules(self.root)
        self.assertEqual(r, {"written": [], "removed": [], "skipped": [".agents/rules/r.md"]})
        self.assertEqual(self.files(), before)

    def test_hook_stays_quiet_about_shared_dirs(self):
        self.skill("a")
        self.link(os.path.join("..", ".claude", "skills"), ".agents/skills")
        r = subprocess.run([sys.executable, str(Path(__file__).parent / "mirror.py"), str(self.root), "--hook"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)


class TestCliFlags(MirrorBase):
    def cli(self, *args):
        return subprocess.run([sys.executable, str(Path(__file__).parent / "mirror.py"), str(self.root), *args],
                              capture_output=True, text=True, encoding="utf-8")

    def test_agents_rules_only_with_sync(self):
        (self.root / ".claude" / "rules").mkdir(parents=True)
        (self.root / ".claude" / "rules" / "a.md").write_text("a\n", encoding="utf-8")
        self.assertEqual(self.cli().returncode, 0)
        self.assertFalse((self.root / ".agents" / "rules").exists())
        self.assertEqual(self.cli("--sync").returncode, 0)
        self.assertTrue((self.root / ".agents" / "rules" / "a.md").is_file())

    def test_hook_mode_speaks_only_on_change_and_never_fails(self):
        self.skill("a")
        first = self.cli("--hook")
        self.assertEqual(first.returncode, 0, first.stderr)
        out = json.loads(first.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("a", out["additionalContext"])
        self.assertEqual(self.cli("--hook").stdout, "")
        (self.root / ".claude" / "rules").mkdir()
        (self.root / ".claude" / "rules" / "bad.md").write_bytes(b"\xff\xfe")
        broken = self.cli("--hook")
        self.assertEqual((broken.returncode, broken.stdout), (0, ""))
        self.assertIn("鏡像失敗", broken.stderr)


class TestCliEncoding(MirrorBase):
    def test_cli_utf8_stdout_even_if_locale_ascii(self):
        self.skill("技能")
        env = dict(os.environ, LC_ALL="C", LANG="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0")
        env.pop("PYTHONIOENCODING", None)
        p = subprocess.run([sys.executable, str(Path(__file__).parent / "mirror.py"), str(self.root)],
                           capture_output=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        self.assertIn("技能", p.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
