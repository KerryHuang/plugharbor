"""validate.py 的共用副本同步檢查測試。直接執行：python3 scripts/ci/test_validate.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate  # noqa: E402

A = {"tickets": {"scout": "tickets-scout"}}


class ExpectedCopy(unittest.TestCase):
    def test_alias_rewrites_bare_and_prefixed(self):
        src = "派 `scout`；`lifecycle:scout`；scouting；`scout-x`；`lifecycle:domain-advisor`"
        self.assertEqual(
            validate.expected_copy(src, "tickets", A),
            "派 `tickets-scout`；`tickets:tickets-scout`；scouting；`scout-x`；`lifecycle:domain-advisor`",
        )


class SharedCopyErrors(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def manifest(self, aliases=None, copy="browser"):
        return {
            "aliases": aliases or {},
            "groups": [["plugins/lifecycle/references/x.md", f"plugins/{copy}/references/x.md"]],
        }

    def test_identical_copies_pass(self):
        self.write("plugins/lifecycle/references/x.md", "a\n")
        self.write("plugins/browser/references/x.md", "a\n")
        self.assertEqual(validate.shared_copy_errors(self.root, self.manifest()), [])

    def test_drift_names_both_files(self):
        self.write("plugins/lifecycle/references/x.md", "a\n")
        self.write("plugins/browser/references/x.md", "a\nb\n")
        errs = validate.shared_copy_errors(self.root, self.manifest())
        self.assertEqual(len(errs), 1)
        self.assertIn("plugins/browser/references/x.md", errs[0])
        self.assertIn("plugins/lifecycle/references/x.md", errs[0])

    def test_missing_copy_reported(self):
        self.write("plugins/lifecycle/references/x.md", "a\n")
        errs = validate.shared_copy_errors(self.root, self.manifest())
        self.assertEqual(len(errs), 1)
        self.assertIn("缺副本", errs[0])

    def test_alias_applied_before_compare(self):
        self.write("plugins/lifecycle/references/x.md", "派 `scout`\n")
        self.write("plugins/tickets/references/x.md", "派 `tickets-scout`\n")
        m = self.manifest(A, copy="tickets")
        self.assertEqual(validate.shared_copy_errors(self.root, m), [])


class ChangelogRefExempt(unittest.TestCase):
    """CHANGELOG 是歷史紀錄：壞引用不報錯；同一個壞引用在其他檔仍要報。"""

    BAD = "見 references/gone.md 與 demo:gone\n"

    def run_refs(self, rel):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        f = root / "plugins" / "demo" / rel
        f.parent.mkdir(parents=True)
        f.write_text(self.BAD, encoding="utf-8")
        old_root, old_errors = validate.ROOT, validate.errors
        validate.ROOT, validate.errors = root, []
        try:
            validate.check_refs(root / "plugins" / "demo", {"demo": set()})
            return list(validate.errors)
        finally:
            validate.ROOT, validate.errors = old_root, old_errors

    def test_changelog_bad_refs_ignored(self):
        self.assertEqual(self.run_refs("CHANGELOG.md"), [])

    def test_same_bad_refs_in_readme_reported(self):
        self.assertEqual(len(self.run_refs("README.md")), 2)

    def test_same_bad_refs_in_skill_md_reported(self):
        self.assertEqual(len(self.run_refs("skills/x/SKILL.md")), 2)


class DepsGuard(unittest.TestCase):
    SKILL = "plugins/demo/skills/demo"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.pdir = self.root / "plugins" / "demo"
        src = validate.ROOT / "plugins" / "agent-ops" / "scripts"
        for dest in (self.root / "plugins" / "agent-ops" / "scripts", self.pdir / "scripts"):
            dest.mkdir(parents=True)
            for name in ("ensure-deps.py", "deps_bootstrap.py"):
                shutil.copy(src / name, dest / name)
        self.skill_md()

    write = SharedCopyErrors.write

    def skill_md(self, extra="", line=True):
        head = validate.preflight_line("demo") if line else ""
        self.write(f"{self.SKILL}/SKILL.md", f"{head}\n{extra}\n")

    def decl(self, *deps, **top):
        self.write(f"{self.SKILL}/deps.json", json.dumps({**top, "deps": list(deps)}))

    def item(self, name, kind="python", **kw):
        check = f"import {name}" if kind == "python" else f"{name} --version"
        return {"name": name, "kind": kind, "tier": "ask", "check": check, **kw}

    def errs(self):
        return validate.skill_dep_errors(self.pdir, self.root / self.SKILL)

    def test_undeclared_import_blocked(self):
        self.write(f"{self.SKILL}/scripts/x.py", "import yaml\n")
        self.decl()
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("deps.json 加上 yaml", errs[0])
        self.assertIn(self.SKILL, errs[0])

    def test_declared_passes(self):
        self.write(f"{self.SKILL}/scripts/x.py", "import json\nimport yaml\n")
        self.decl(self.item("yaml"))
        self.assertEqual(self.errs(), [])

    def test_guarded_import_still_required(self):
        self.write(f"{self.SKILL}/scripts/x.py", "try:\n    import yaml\nexcept ImportError:\n    yaml = None\n")
        self.decl()
        self.assertEqual(len(self.errs()), 1)

    def test_local_module_not_flagged(self):
        self.write(f"{self.SKILL}/scripts/a.py", "from b import f\nfrom . import c\n")
        self.write(f"{self.SKILL}/scripts/b.py", "def f(): pass\n")
        self.decl()
        self.assertEqual(self.errs(), [])

    def test_test_files_skipped(self):
        self.write(f"{self.SKILL}/scripts/test_x.py", "import yaml\n")
        self.write(f"{self.SKILL}/scripts/tests/y.py", "import yaml\n")
        self.write(f"{self.SKILL}/scripts/z.test.mjs", 'import "side-pkg";\n')
        self.decl()
        self.assertEqual(self.errs(), [])

    def test_plugin_script_scanned(self):
        self.write("plugins/demo/scripts/config.py", "import yaml\n")
        self.write(f"{self.SKILL}/references/r.md", "`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/config.py`\n")
        self.decl(include=["plugin"])
        self.write("plugins/demo/deps.json", json.dumps({"deps": [self.item("yaml")]}))
        self.assertEqual(self.errs(), [])
        self.write("plugins/demo/deps.json", json.dumps({"deps": []}))
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("config.py", errs[0])

    def test_checker_itself_not_scanned(self):  # 固定句型引用 ensure-deps.py，它可選用的 uv 不算 skill 相依
        self.decl()
        self.assertEqual(self.errs(), [])

    def test_cli_undeclared(self):
        self.write(f"{self.SKILL}/scripts/x.py", 'import subprocess\nsubprocess.run(["gh", "x"])\n')
        self.decl()
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("加上 gh", errs[0])
        self.decl(self.item("gh", "cli"))
        self.assertEqual(self.errs(), [])

    def test_whitelisted_cli(self):
        self.write(f"{self.SKILL}/scripts/x.sh", "command -v python3 >/dev/null\n")
        self.decl()
        self.assertEqual(self.errs(), [])

    def test_cli_alias_covered_by_declared_name(self):
        self.write(f"{self.SKILL}/scripts/x.sh", "command -v google-chrome\ncommand -v chromium\n")
        self.decl()
        self.assertEqual(len(self.errs()), 2)
        self.decl(self.item("chrome", "cli"))
        self.assertEqual(self.errs(), [])

    def test_ffprobe_needs_its_own_declaration(self):  # check 裡提到名稱不代表真的檢查了
        self.write(f"{self.SKILL}/scripts/x.py", 'import subprocess\nsubprocess.run(["ffprobe"])\n')
        for check in ("ffmpeg -version", "python3 -c \"print('ffprobe')\""):
            self.decl(self.item("ffmpeg", "cli", check=check))
            errs = self.errs()
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("加上 ffprobe", errs[0])
        self.decl(self.item("ffmpeg", "cli"), self.item("ffprobe", "cli", check="ffprobe -version"))
        self.assertEqual(self.errs(), [])

    def test_os_builtin_cli_not_flagged(self):
        self.write(f"{self.SKILL}/scripts/x.py", 'import subprocess\nsubprocess.run(["taskkill"])\nsubprocess.run(["ps"])\n')
        self.decl()
        self.assertEqual(self.errs(), [])

    def test_undeclared_ok_is_per_file(self):
        self.write(f"{self.SKILL}/scripts/x.py", "import soundcard\n")
        self.decl()
        self.assertEqual(len(self.errs()), 1)  # 例外只對列名的那個檔
        with mock.patch.object(validate, "UNDECLARED_OK", {(f"{self.SKILL}/scripts/x.py", "soundcard")}):
            self.assertEqual(self.errs(), [])

    def test_node_imports(self):
        self.write(f"{self.SKILL}/scripts/x.mjs",
                   'import "side-pkg";\nimport y from "@s/pkg/sub";\nimport fs from "node:fs";\nimport z from "./z.mjs";\n')
        self.decl()
        errs = self.errs()
        self.assertEqual(len(errs), 2, errs)
        self.assertIn("加上 @s/pkg", errs[0])
        self.assertIn("加上 side-pkg", errs[1])
        self.decl(self.item("side-pkg", "node"), self.item("@s/pkg", "node"))
        self.assertEqual(self.errs(), [])

    def test_line_without_decl(self):
        self.assertEqual(len(self.errs()), 1)

    def test_decl_without_line(self):
        self.skill_md(line=False)
        self.decl()
        self.assertEqual(len(self.errs()), 1)

    def test_undeclared_package_blocked_without_decl(self):  # 沒有 deps.json 也要偵測
        self.skill_md(line=False)
        self.write(f"{self.SKILL}/scripts/x.py", "import yaml\n")
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("deps.json 加上 yaml", errs[0])

    def test_no_decl_no_external_deps_passes(self):
        self.skill_md(line=False)
        self.write(f"{self.SKILL}/scripts/x.py", "import json\nimport subprocess\nsubprocess.run(['git'])\n")
        self.assertEqual(self.errs(), [])

    def test_windows_only_stdlib_not_flagged(self):  # 本機 3.9 走內建清單的退路
        self.skill_md(line=False)
        self.write(f"{self.SKILL}/scripts/x.py", "import msvcrt\nimport winreg\n")
        with mock.patch.object(validate, "stdlib_names", validate._stdlib_fallback):
            self.assertEqual(self.errs(), [])

    def test_platform_cli_not_flagged(self):  # 平台附帶、腳本偵測到才用的指令
        self.skill_md(line=False)
        self.write(f"{self.SKILL}/scripts/x.py", 'import shutil\nshutil.which("cygpath")\n')
        self.write(f"{self.SKILL}/scripts/x.sh", "command -v osascript\n")
        self.assertEqual(self.errs(), [])

    TO_OTHER = ("import sys\nfrom pathlib import Path\nHERE = Path(__file__).resolve().parent\n"
                "OTHER = HERE.parents[1] / 'other' / 'scripts' / 'helper.py'\n"
                "sys.path.insert(0, str(HERE))\nsys.path.insert(0, str(OTHER.parent))\nimport helper\n")

    def sibling(self, importer, helper=""):
        self.skill_md(line=False)
        self.write("plugins/demo/skills/other/scripts/helper.py", helper)
        self.write(f"{self.SKILL}/scripts/x.py", importer)
        return self.errs()

    def test_sibling_module_via_resolved_sys_path(self):
        self.assertEqual(self.sibling(self.TO_OTHER), [])

    def test_sibling_module_other_write_forms(self):
        for write in ("sys.path.append(os.path.join(base, 'other', 'scripts'))",
                      "sys.path += [f'{base}/other/scripts']",
                      "sys.path[0:0] = [str(base / 'other/scripts')]",
                      "sys.path.extend([str(base / 'other' / 'scripts')])"):
            self.assertEqual(self.sibling(f"import os, sys\nbase = '..'\n{write}\nimport helper\n"), [], write)

    def test_sibling_module_not_allowed_without_write_to_it(self):
        for prelude in ("", "# sys.path 指到 other/scripts\n", "NOTE = 'sys.path other scripts'\n",
                        "import sys\nfrom pathlib import Path\nHERE = Path(__file__).parent\nsys.path.insert(0, str(HERE))\n",
                        "import sys\nsys.path.insert(0, 'other/data')\n",
                        "import sys\nsys.path.insert(0, 'third/scripts')\n"):
            errs = self.sibling(prelude + "import helper\n")
            self.assertEqual(len(errs), 1, (prelude, errs))
            self.assertIn("加上 helper", errs[0])

    def test_sibling_test_file_not_importable(self):
        self.write("plugins/demo/skills/other/scripts/test_x.py", "")
        errs = self.sibling(self.TO_OTHER.replace("import helper", "import test_x"))
        self.assertEqual(len(errs), 1, errs)

    def test_sibling_script_deps_belong_to_importer(self):
        self.write("plugins/demo/skills/other/scripts/deep.py", "import numpy\n")
        errs = self.sibling(self.TO_OTHER, helper="import yaml\nimport deep\n")
        self.assertEqual(len(errs), 2, errs)
        self.assertIn("other/scripts/helper.py 用到 yaml", errs[0])
        self.assertIn("other/scripts/deep.py 用到 numpy", errs[1])
        self.skill_md()
        self.decl(self.item("yaml"), self.item("numpy"))
        self.assertEqual(self.errs(), [])

    def test_scanning_sibling_does_not_open_its_dir_to_others(self):
        self.write("plugins/demo/skills/other/scripts/deep.py", "")
        self.write(f"{self.SKILL}/scripts/y.py", "import deep\n")
        errs = self.sibling(self.TO_OTHER)
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("scripts/y.py 用到 deep", errs[0])

    def test_real_team_imports_tower(self):
        pdir = validate.ROOT / "plugins" / "agent-ops"
        self.assertEqual(validate.skill_dep_errors(pdir, pdir / "skills" / "team"), [])

    def test_notify_send_not_globally_whitelisted(self):
        self.skill_md(line=False)
        self.write(f"{self.SKILL}/scripts/x.py", 'import subprocess\nsubprocess.run(["notify-send", "hi"])\n')
        self.write(f"{self.SKILL}/scripts/y.sh", "command -v notify-send\n")
        errs = self.errs()
        self.assertEqual(len(errs), 2, errs)

    def test_notify_send_exempt_only_for_self_rotate(self):
        self.assertIn(("plugins/agent-ops/skills/handoff/scripts/self-rotate.sh", "notify-send"),
                      validate.UNDECLARED_OK)

    def deferred(self, *deps, **top):
        self.write(f"{self.SKILL}/video-deps.json", json.dumps({**top, "deps": list(deps)}))

    def test_deferred_decl_covers_usage_without_line(self):
        self.skill_md(line=False)
        self.write(f"{self.SKILL}/scripts/x.py", "F = 'video-deps.json'\nimport yaml\n")
        self.deferred(self.item("yaml"))
        self.assertEqual(self.errs(), [])

    def test_deferred_decl_still_needs_every_package(self):
        self.skill_md(line=False)
        self.write(f"{self.SKILL}/scripts/x.py", "F = 'video-deps.json'\nimport yaml\nimport numpy\n")
        self.deferred(self.item("yaml"))
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("加上 numpy", errs[0])

    def test_deferred_decl_schema_checked(self):
        self.skill_md("video-deps.json", line=False)
        self.deferred(self.item("yaml", tier="maybe"))
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("video-deps.json", errs[0])
        self.assertIn("maybe", errs[0])

    def test_deferred_decl_rejects_include(self):
        self.skill_md("video-deps.json", line=False)
        self.write("plugins/demo/deps.json", json.dumps({"deps": []}))
        self.deferred(include=["plugin"])
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("include", errs[0])

    def test_deferred_decl_must_be_referenced(self):  # 沒人讀的宣告檔等於沒檢查
        self.skill_md(line=False)
        for name in ("test_x.py", "tests/helper.py", "x.test.mjs"):
            self.write(f"{self.SKILL}/scripts/{name}", "// video-deps.json\n")
        self.deferred(self.item("yaml"))
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("沒有引用", errs[0])

    def test_deferred_decl_only_exempts_referencing_script(self):
        self.skill_md(line=False)
        self.write(f"{self.SKILL}/references/note.md", "extra-deps.json\n")
        self.write(f"{self.SKILL}/extra-deps.json", json.dumps({"deps": [self.item("yaml")]}))
        self.write(f"{self.SKILL}/scripts/main.py", "import yaml\n")
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("scripts/main.py 用到 yaml", errs[0])
        self.write(f"{self.SKILL}/scripts/late.py", "F = 'extra-deps.json'\nimport yaml\n")
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("scripts/main.py", errs[0])

    def test_deferred_name_must_match_whole_filename(self):
        self.skill_md(line=False)
        self.deferred(self.item("yaml"))
        self.write(f"{self.SKILL}/scripts/x.py", "F = 'my-video-deps.json'\nimport yaml\n")
        self.assertEqual(len(self.errs()), 2)  # 沒人引用＋漏宣告

    def test_deferred_bad_check_names_its_file(self):
        self.skill_md("video-deps.json", line=False)
        self.deferred(self.item("yaml", check="import ("))
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn(f"{self.SKILL}/video-deps.json: yaml", errs[0])

    def test_empty_prefix_is_not_a_deferred_decl(self):
        self.skill_md(line=False)
        self.write(f"{self.SKILL}/-deps.json", json.dumps({"deps": [self.item("yaml")]}))
        self.write(f"{self.SKILL}/scripts/x.py", "F = '-deps.json'\nimport yaml\n")
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("加上 yaml", errs[0])

    def test_real_graphify_video_deps(self):
        pdir = validate.ROOT / "plugins" / "graphify"
        self.assertEqual(validate.skill_dep_errors(pdir, pdir / "skills" / "graphify"), [])

    def test_preflight_line_survives_spaces_in_plugin_path(self):
        command = validate.preflight_line("demo").split("`")[1]
        self.assertEqual(command, 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py" demo')

    def test_fragment_only_not_enough(self):
        self.skill_md('`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py" demo`', line=False)
        self.decl()
        self.assertEqual(len(self.errs()), 1)

    def test_bad_schema(self):
        self.decl(self.item("yaml", tier="maybe"))
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("maybe", errs[0])

    def test_bad_json(self):
        self.write(f"{self.SKILL}/deps.json", "{")
        self.assertEqual(len(self.errs()), 1)

    def test_bad_plugin_level_decl(self):
        self.decl(include=["plugin"])
        self.write("plugins/demo/deps.json", json.dumps({"include": ["plugin"], "deps": []}))
        self.assertEqual(len(self.errs()), 1)

    def test_check_deps_collects_into_errors(self):
        before = list(validate.errors)
        self.addCleanup(validate.errors.__setitem__, slice(None), before)
        validate.check_deps(self.pdir)
        self.assertEqual(len(validate.errors), len(before) + 1)

    def test_python_hint(self):
        self.write(f"{self.SKILL}/scripts/x.py", "import yaml\n")
        self.decl()
        self.assertIn('（kind python、tier auto，check 必須是 "import yaml"；kind、tier 見 references/deps-preflight.md）',
                      self.errs()[0])

    def test_cli_hint(self):
        self.write(f"{self.SKILL}/scripts/x.sh", "command -v gh\n")
        self.decl()
        self.assertIn('（kind cli、tier ask，check 例如 "gh --version"；見 references/deps-preflight.md）', self.errs()[0])

    def test_node_hint(self):
        self.write(f"{self.SKILL}/scripts/x.mjs", 'import fs from "fs";\n')
        self.decl()
        self.assertIn('（kind node；Node 內建模組改寫成 "node:fs" 即可，不必宣告；見 references/deps-preflight.md）',
                      self.errs()[0])

    def test_missing_decl_message_has_path(self):
        self.assertIn(f"{self.SKILL}/deps.json", self.errs()[0])

    def test_non_utf8_script_reported(self):
        for name in ("x.py", "y.sh"):
            self.write(f"{self.SKILL}/scripts/{name}", "")
            (self.root / self.SKILL / "scripts" / name).write_bytes(b"# \xa4\xa4\n")
        self.decl()
        errs = self.errs()
        self.assertEqual(len(errs), 2, errs)
        self.assertIn("x.py 不是 UTF-8，無法檢查相依", errs[0])
        self.assertIn("y.sh 不是 UTF-8，無法檢查相依", errs[1])

    def test_non_utf8_skill_md_reported(self):
        (self.root / self.SKILL / "SKILL.md").write_bytes(b"\xa4\xa4\n")
        self.decl()
        errs = self.errs()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("SKILL.md 不是 UTF-8，無法檢查相依", errs[0])

    def test_stdlib_fallback(self):
        names = validate._stdlib_fallback()
        for name in ("json", "math", "os", "msvcrt", "winreg"):
            self.assertIn(name, names)
        self.assertNotIn("yaml", names)


class LoadDenylistOrder(unittest.TestCase):
    """查找順序：LEAK_DENYLIST > 家目錄 ~/.config/plugharbor/leak-denylist > repo 根目錄。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "repo"
        self.home = self.base / "home"
        self.repo.mkdir()
        self.home.mkdir()
        env = {k: v for k, v in os.environ.items() if k != "LEAK_DENYLIST"}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home))  # Windows 的 Path.home() 讀 USERPROFILE
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        r = mock.patch.object(validate, "ROOT", self.repo)
        r.start()
        self.addCleanup(r.stop)

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def words(self):
        return sorted(p.pattern.replace("\\", "") for p in validate.load_denylist())

    def test_none_found_returns_empty(self):
        self.assertEqual(validate.load_denylist(), [])

    def test_home_location_is_read(self):
        self.put(self.home / ".config" / "plugharbor" / "leak-denylist", "HomeCorp\n")
        self.assertEqual(self.words(), ["HomeCorp"])

    def test_env_wins_over_home(self):
        self.put(self.home / ".config" / "plugharbor" / "leak-denylist", "HomeCorp\n")
        f = self.put(self.base / "elsewhere.txt", "EnvCorp\n")
        with mock.patch.dict(os.environ, {"LEAK_DENYLIST": str(f)}):
            self.assertEqual(self.words(), ["EnvCorp"])

    def test_env_pointing_nowhere_falls_back_to_home(self):
        self.put(self.home / ".config" / "plugharbor" / "leak-denylist", "HomeCorp\n")
        with mock.patch.dict(os.environ, {"LEAK_DENYLIST": str(self.base / "nope")}):
            self.assertEqual(self.words(), ["HomeCorp"])

    def test_home_wins_over_repo_root(self):
        self.put(self.home / ".config" / "plugharbor" / "leak-denylist", "HomeCorp\n")
        self.put(self.repo / ".leak-denylist", "RepoCorp\n")
        self.assertEqual(self.words(), ["HomeCorp"])

    def test_repo_root_still_works(self):
        self.put(self.repo / ".leak-denylist", "RepoCorp\n")
        self.assertEqual(self.words(), ["RepoCorp"])


class ConfigKeyErrors(unittest.TestCase):
    TABLE = "## 鍵\n\n| 鍵 | 說明 |\n|----|----|\n| `ticket.tool` | x |\n\n## 範例\n| `not.a.key` | x |\n"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def errs(self, body, table=TABLE):
        self.write("plugins/lifecycle/references/config.md", table)
        self.write("plugins/tickets/skills/a/SKILL.md", body)
        return validate.config_key_errors(self.root)

    def test_listed_key_and_placeholder_pass(self):
        self.assertEqual(self.errs("`python3 x/config.py get ticket.tool`；config.py get <key>\n"), [])

    def test_unlisted_key_reported_with_file(self):
        out = self.errs('python3 "x/config.py" get ticket.nope；退出碼 2\n')
        self.assertEqual(len(out), 1)
        self.assertIn("plugins/tickets/skills/a/SKILL.md", out[0])
        self.assertIn("ticket.nope", out[0])

    def test_key_outside_key_section_does_not_count(self):
        self.assertEqual(len(self.errs("config.py get not.a.key\n")), 1)

    def test_second_call_on_same_line_checked(self):
        for line in ('config.py get ticket.tool; config.py get ""\n',
                     "config.py get ticket.tool; config.py get ticket.nope\n",
                     "config.py get ticket.tool; config.py get\n"):
            with self.subTest(line=line):
                self.assertEqual(len(self.errs(line)), 1, line)

    def test_empty_key_reported(self):
        for body in ('config.py get ""\n', "`python3 x/config.py get ''`\n", 'config.py" get ""；退出碼 2\n'):
            with self.subTest(body=body):
                self.assertEqual(len(self.errs(body)), 1)

    def test_missing_argument_reported(self):
        for body in ("config.py get\n", "`python3 x/config.py get`\n", "config.py get   # 缺鍵\n",
                     "config.py get\nticket.tool\n"):
            with self.subTest(body=body):
                self.assertEqual(len(self.errs(body)), 1)

    def test_malformed_key_reported(self):
        for body in ("config.py get .tool\n", "config.py get ticket..tool\n", "config.py get ticket.tool/x\n",
                     "config.py get $KEY\n", 'config.py get "ticket.tool\n'):
            with self.subTest(body=body):
                self.assertEqual(len(self.errs(body)), 1)

    def test_documented_forms_still_pass(self):
        for body in ("config.py get <key>\n", 'config.py get "<鍵>"\n', 'config.py get "ticket.tool"\n',
                     "{config.py get ticket.tool；退出碼 2 就省略}\n", "(config.py get ticket.tool)。\n",
                     "config.py get ticket.tool   # 說明\n", "`config.py get ticket.tool`\n", "跑 config.py get ticket.tool.\n",
                     "config.py getter\n"):
            with self.subTest(body=body):
                self.assertEqual(self.errs(body), [])

    def test_unparsable_table_is_an_error(self):
        out = self.errs("沒有用鍵\n", table="# 沒有鍵表\n")
        self.assertEqual(len(out), 1)
        self.assertIn("鍵表", out[0])


class HookContract(unittest.TestCase):
    def test_review_matches_guardrails(self):
        root = Path(__file__).resolve().parents[2]
        reviewer = (root / "plugins/governance/agents/hook-reviewer.md").read_text(encoding="utf-8")
        rule = (root / "setup" / "home" / "shared" / "engineering.md").read_text(encoding="utf-8")
        for doc in (reviewer, rule):
            self.assertIn("permissionDecision", doc)
            self.assertIn("deny", doc)
        self.assertIn("hooks/hooks.json", reviewer)
        self.assertNotIn("Exit 0 = pass", reviewer)
        self.assertNotIn("只有 exit 2", rule)


class HealthContracts(unittest.TestCase):
    root = Path(__file__).resolve().parents[2]

    def test_session_end_deadline(self):
        data = json.loads((self.root / "plugins/agent-ops/hooks/hooks.json").read_text(encoding="utf-8"))
        commands = [h for group in data["hooks"]["SessionEnd"] for h in group["hooks"]]
        self.assertTrue(commands)
        for h in commands:
            self.assertTrue(0 < h["timeout"] <= 3)

    def test_dispatch_requires_node(self):
        data = json.loads((self.root / "plugins/agent-ops/skills/agent-dispatch/deps.json").read_text(encoding="utf-8"))
        self.assertEqual([d["optional"] for d in data["deps"] if d["name"] == "node"], [False])

    def test_plugin_rule_scoped(self):
        rule = (self.root / ".claude/rules/plugin-structure.md").read_text(encoding="utf-8")
        self.assertIn('paths:\n  - "plugins/**"', rule.split("---")[1])

    def test_doctor(self):
        import runpy
        doctor = runpy.run_path(str(self.root / "plugins/governance/skills/config-doctor/scripts/health_scan.py"))
        self.assertEqual(doctor["resolve_path"]("${HOME-}/hook.sh"), str(Path.home()) + "/hook.sh")
        self.assertIsNone(doctor["resolve_path"]("${UNKNOWN}/hook.sh"))
        issues = doctor["findings"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (".trash", "broken"):
                (root / "skills" / name).mkdir(parents=True)
            doctor["scan_layer"](root, "user")
            self.assertEqual([s for s, _, _ in issues if s == "P0"], ["P0"])
            self.assertTrue(any("broken" in msg for _, _, msg in issues))
            for triggers, lines, count in [('["hello"]', 300, 0), ('[]', 300, 1),
                                           ('[null]', 300, 1), ('bad', 300, 1), ('["ok"]', 301, 1)]:
                issues.clear()
                folder = root / "skills/broken"
                (folder / "SKILL.md").write_text(
                    f"---\ndescription: demo\ntriggers: {triggers}\n---\n" + "x\n" * (lines - 4), encoding="utf-8")
                doctor["check_skill_dir"](folder, "mkt/demo", plugharbor=True)
                self.assertEqual(len(issues), count, issues)


class ManualSkillFromHook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def skill(self, manual):
        flag = "disable-model-invocation: true\n" if manual else ""
        self.write("plugins/ops/skills/handoff/SKILL.md", f"---\nname: handoff\ndescription: x\n{flag}---\n")

    def test_hook_naming_manual_skill_reported(self):
        self.skill(True)
        self.write("plugins/style/hooks/rot.py", 'MSG = "已同意才執行 ops:handoff。"\n')
        out = validate.manual_skill_errors(self.root)
        self.assertEqual(len(out), 1)
        self.assertIn("plugins/style/hooks/rot.py", out[0])
        self.assertIn("ops:handoff", out[0])

    def test_invocable_skill_passes(self):
        self.skill(False)
        self.write("plugins/style/hooks/rot.py", 'MSG = "已同意才執行 ops:handoff。"\n')
        self.assertEqual(validate.manual_skill_errors(self.root), [])

    def test_longer_name_not_confused(self):
        self.skill(True)
        self.write("plugins/style/hooks/rot.py", 'MSG = "叫用 ops:handoff-lite。"\n')
        self.assertEqual(validate.manual_skill_errors(self.root), [])


class ShVarNonAscii(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def errs(self, text):
        (self.root / "a.sh").write_text(text, encoding="utf-8")
        return validate.sh_var_errors(self.root)

    def test_bare_var_before_fullwidth_reported(self):
        out = self.errs('echo "已複製到 $DST（保留）"\n')
        self.assertEqual(len(out), 1)
        self.assertIn("a.sh:1", out[0])

    def test_braced_and_comment_pass(self):
        self.assertEqual(self.errs('echo "${DST}（保留）"\n# 輸出到 $LOG，回傳\nrun() { # 輸出到 $LOG，回傳\necho "$X ok"\n'), [])


if __name__ == "__main__":
    unittest.main()
