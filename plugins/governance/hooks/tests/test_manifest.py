"""plugin 的 package.json 不放 version：版本只在 plugin.json／marketplace.json／README 三處同步。"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # 所在 plugin 根（本檔在各 plugin 是同一份副本）


class PiManifest(unittest.TestCase):
    def test_manifest_has_no_version_to_drift(self):
        manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertNotIn("version", manifest)

    def test_pi_extensions_exist(self):
        manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        for ext in manifest.get("pi", {}).get("extensions", []):
            self.assertTrue((ROOT / ext).is_file(), ext)

    def test_hooks_json_parses_and_scripts_exist(self):
        data = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        for groups in data["hooks"].values():
            for g in groups:
                for h in g["hooks"]:
                    script = h["command"].split('"')[1].replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT))
                    self.assertTrue(Path(script).is_file(), script)


if __name__ == "__main__":
    unittest.main()
