"""rm-scratch-allow 測試：rm 目標全在暫存區（scratchpad、.tmp/、.superpowers/）才自動核准，其他不表態。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1]
HOOK = HOOKS / "rm-scratch-allow.py"


class RmScratchAllow(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(os.path.realpath(self._tmp.name))
        self.repo = root / "repo"
        (self.repo / ".tmp" / "20261113-x").mkdir(parents=True)
        (self.repo / ".superpowers" / "sdd").mkdir(parents=True)
        (self.repo / "src").mkdir()
        self.scratch = root / "claude-501" / "-proj" / "sess-1" / "scratchpad"
        (self.scratch / "e2e").mkdir(parents=True)
        try:
            os.symlink(self.repo / "src", self.repo / ".tmp" / "link")
            self.link_error = None
        except (OSError, NotImplementedError) as e:  # 沒開開發人員模式的 Windows
            self.link_error = e

    def need_link(self):
        if self.link_error:
            self.skipTest(f"不能建 symlink：{self.link_error}")

    def tearDown(self):
        self._tmp.cleanup()

    def run_hook(self, command, cwd=None, tool="Bash"):
        payload = {"hook_event_name": "PermissionRequest", "tool_name": tool, "cwd": str(cwd or self.repo),
                   "tool_input": {"command": command}}
        env = dict(os.environ, CLAUDE_SCRATCH_BASE=str(self.scratch.parents[3]))
        p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload).encode("utf-8"),
                           capture_output=True, timeout=10, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        out = p.stdout.decode("utf-8").strip()
        if not out:
            return None
        return json.loads(out)["hookSpecificOutput"]["decision"]["behavior"]

    # 放行
    def test_scratchpad_allows(self):
        self.assertEqual(self.run_hook(f"rm -rf {self.scratch.as_posix()}/e2e"), "allow")

    def test_repo_tmp_relative_allows(self):
        self.assertEqual(self.run_hook("rm -rf .tmp/20261113-x"), "allow")

    def test_superpowers_allows(self):
        self.assertEqual(self.run_hook(f"rm -r {self.repo.as_posix()}/.superpowers/sdd"), "allow")

    def test_with_harmless_chain_allows(self):
        cmd = f"rm -rf {self.scratch.as_posix()}/e2e && echo cleaned; cd {self.repo.as_posix()} && ls"
        self.assertEqual(self.run_hook(cmd), "allow")

    def test_with_readonly_chain_allows(self):
        cmd = "rm -rf .superpowers/sdd && git status --short && git branch --show-current | head -3; sed -n 1,5p a.md; grep -n x b | wc -l"
        self.assertEqual(self.run_hook(cmd), "allow")

    def test_cd_then_relative_allows(self):
        self.assertEqual(self.run_hook(f"cd {self.repo.as_posix()} && rm -rf .tmp/20261113-x", cwd=self.scratch), "allow")

    def test_symlink_itself_allows(self):
        self.need_link()
        self.assertEqual(self.run_hook("rm -f .tmp/link"), "allow")

    # 不表態（照常跳確認）
    def test_outside_target(self):
        self.assertIsNone(self.run_hook("rm -rf src"))

    def test_one_of_many_outside(self):
        self.assertIsNone(self.run_hook(f"rm -rf .tmp/20261113-x {self.repo.as_posix()}/src"))

    def test_dotdot_escape(self):
        self.assertIsNone(self.run_hook("rm -rf .tmp/../src"))

    def test_symlink_trailing_slash(self):
        self.need_link()
        self.assertIsNone(self.run_hook("rm -rf .tmp/link/"))

    def test_scratch_root_itself(self):
        self.assertIsNone(self.run_hook(f"rm -rf {self.scratch.parents[2].as_posix()}"))

    def test_tmp_dir_name_only_in_middle_of_word(self):
        self.assertIsNone(self.run_hook(f"rm -rf {self.repo.as_posix()}/src.tmp"))

    def test_other_command_in_chain(self):
        self.assertIsNone(self.run_hook("rm -rf .tmp/20261113-x && git push --force"))

    def test_writing_variants_of_readonly_commands(self):
        for cmd in ("rm -rf .tmp/20261113-x && sed -i s/a/b/ f", "rm -rf .tmp/20261113-x && git branch -D x",
                    "rm -rf .tmp/20261113-x && git checkout .", "rm -rf .tmp/20261113-x && python3 x.py"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.run_hook(cmd))

    def test_scratch_root_needs_uid_name(self):
        other = self.scratch.parents[3] / "claude-del.bak" / "a" / "b" / "c"
        other.mkdir(parents=True)
        env_root = self.scratch.parents[3]
        payload = {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "cwd": str(self.repo),
                   "tool_input": {"command": f"rm -rf {other.as_posix()}"}}
        env = dict(os.environ, CLAUDE_SCRATCH_BASE=str(env_root))
        p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload).encode("utf-8"),
                           capture_output=True, timeout=10, env=env)
        self.assertEqual(p.stdout, b"")
        payload["tool_input"]["command"] = f"rm -rf {self.scratch.as_posix()}/e2e"
        p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload).encode("utf-8"),
                           capture_output=True, timeout=10, env=env)
        self.assertIn(b"allow", p.stdout)

    def test_substitution_variables_globs(self):
        for cmd in ("rm -rf $(pwd)/.tmp", "rm -rf $HOME/.tmp", "rm -rf .tmp/*", "rm -rf `pwd`", "echo x > a && rm -rf .tmp/20261113-x"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.run_hook(cmd))

    def test_literal_variable_allows(self):
        s = self.scratch.as_posix()
        for cmd in (f"S={s}; rm -rf $S/e2e", f'S="{s}" && rm -rf "${{S}}/e2e" && ls $S',
                    f"T={self.repo.as_posix()}/.tmp\nrm -rf $T/20261113-x"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.run_hook(cmd), "allow")

    def test_variable_not_literal_or_unsafe(self):
        s = self.scratch.as_posix()
        for cmd in (f"rm -rf $S/e2e; S={s}",              # 用在賦值之前＝環境變數
                    f"S={s}; S=/etc; rm -rf $S",           # 重複賦值
                    f"S=$HOME/x; rm -rf $S",               # 值不是字面
                    f"S={s}; rm -rf $S/e2e $HOME",         # 其他變數
                    f"S={s} rm -rf $S/e2e",                # 前置環境變數，不是賦值
                    f"S={s}; rm -rf $SX/e2e",              # 名稱只是前綴
                    "S=/etc; rm -rf $S"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.run_hook(cmd))

    def test_no_target(self):
        self.assertIsNone(self.run_hook("rm -rf"))

    def test_no_rm_at_all(self):
        self.assertIsNone(self.run_hook("echo hi"))

    def test_non_bash_tool(self):
        self.assertIsNone(self.run_hook("rm -rf .tmp/x", tool="Write"))

    def test_bad_stdin(self):
        p = subprocess.run([sys.executable, str(HOOK)], input=b"not json", capture_output=True, timeout=10)
        self.assertEqual((p.returncode, p.stdout), (0, b""))

    def test_registered_on_permission_request(self):
        cfg = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PermissionRequest"]
        cmds = [h["command"] for m in cfg if m.get("matcher") == "Bash" for h in m["hooks"]]
        self.assertTrue(any("rm-scratch-allow.py" in c for c in cmds), cfg)


def msys(p):
    """C:\\x\\y → /c/x/y（Git Bash 寫法）。"""
    s = str(p).replace("\\", "/")
    return "/" + s[0].lower() + s[2:]


@unittest.skipUnless(sys.platform == "win32", "Git Bash 的 /c/ 路徑只在 Windows 轉換")
class RmScratchAllowMsysPath(RmScratchAllow):
    def setUp(self):  # 不建 symlink：沒開開發人員模式的 Windows 也能跑
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(os.path.realpath(self._tmp.name))
        self.repo = root / "repo"
        (self.repo / ".tmp" / "20261113-x").mkdir(parents=True)
        self.scratch = root / "claude-501" / "-proj" / "sess-1" / "scratchpad"
        (self.scratch / "e2e").mkdir(parents=True)

    def test_msys_scratchpad_allows(self):
        self.assertEqual(self.run_hook(f"rm -rf {msys(self.scratch)}/e2e"), "allow")

    def test_msys_cd_then_relative_allows(self):
        self.assertEqual(self.run_hook(f"cd {msys(self.repo)} && rm -rf .tmp/20261113-x", cwd=self.scratch), "allow")

    def test_windows_scratch_layout_allows(self):
        # Windows 的 scratchpad 在 %TEMP%\claude\<hash>\<session>\scratchpad，不是 claude-<uid>
        self.scratch = self.scratch.parents[3] / "claude" / "0159abcd" / "sess-1" / "scratchpad"
        (self.scratch / "e2e").mkdir(parents=True)
        self.assertEqual(self.run_hook(f"rm -rf {msys(self.scratch)}/e2e"), "allow")
        self.assertIsNone(self.run_hook(f"rm -rf {msys(self.scratch.parents[1])}"))
        # Git Bash 的 /tmp 掛在 %TEMP%
        rel = os.path.relpath(self.scratch, os.path.realpath(tempfile.gettempdir())).replace("\\", "/")
        self.assertEqual(self.run_hook(f"rm -rf /tmp/{rel}/e2e"), "allow")


for _name in [n for n in vars(RmScratchAllow) if n.startswith("test_")]:
    setattr(RmScratchAllowMsysPath, _name, None)  # 不重跑父類別的 case


if __name__ == "__main__":
    unittest.main()
