"""validate.py 的共用副本同步檢查測試。直接執行：python3 scripts/ci/test_validate.py"""
import os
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

    def manifest(self, aliases=None, copy="browser-docs"):
        return {
            "aliases": aliases or {},
            "groups": [["plugins/lifecycle/references/x.md", f"plugins/{copy}/references/x.md"]],
        }

    def test_identical_copies_pass(self):
        self.write("plugins/lifecycle/references/x.md", "a\n")
        self.write("plugins/browser-docs/references/x.md", "a\n")
        self.assertEqual(validate.shared_copy_errors(self.root, self.manifest()), [])

    def test_drift_names_both_files(self):
        self.write("plugins/lifecycle/references/x.md", "a\n")
        self.write("plugins/browser-docs/references/x.md", "a\nb\n")
        errs = validate.shared_copy_errors(self.root, self.manifest())
        self.assertEqual(len(errs), 1)
        self.assertIn("plugins/browser-docs/references/x.md", errs[0])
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


if __name__ == "__main__":
    unittest.main()
