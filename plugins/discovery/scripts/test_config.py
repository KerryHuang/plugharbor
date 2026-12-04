import os, pathlib, subprocess, sys, tempfile, unittest

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402

CLI = HERE / "config.py"


def write_cfg(root, text):
    d = pathlib.Path(root) / ".plugharbor"
    d.mkdir(exist_ok=True)
    (d / "lifecycle.yml").write_text(text, encoding="utf-8")


class ConfigTest(unittest.TestCase):
    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(config.ConfigMissing) as cm:
                config.load_config(pathlib.Path(t))
            self.assertIn(".plugharbor/lifecycle.yml", cm.exception.hint)

    def test_missing_key(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "publish-target: file:docs/meetings\n")
            cfg = config.load_config(pathlib.Path(t))
            with self.assertRaises(config.ConfigMissing) as cm:
                config.require(cfg, "ticket.tool")
            self.assertEqual(cm.exception.key, "ticket.tool")
            self.assertIn("ticket.tool", cm.exception.hint)

    def test_jira_accepted(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "ticket:\n  tool: jira\n  states:\n    todo: To Do\n")
            cfg = config.load_config(pathlib.Path(t))
            self.assertEqual(config.require(cfg, "ticket.tool"), "jira")
            self.assertEqual(config.require(cfg, "ticket.states.todo"), "To Do")

    def test_dotted_top_level_key_is_format_error(self):
        # 寫成 `spec.dir: x`（最上層點號鍵）原本默默退回預設 docs/superpowers/specs，implement／spec-check 就找不到規格
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "spec.dir: docs/design\n")
            r = subprocess.run([sys.executable, str(CLI), "get", "spec.dir"], cwd=t, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertIn("spec:", r.stderr)

    def test_nested_spec_dir_is_read(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "ticket:\n  tool: linear\nspec:\n  dir: docs/design\n")
            r = subprocess.run([sys.executable, str(CLI), "get", "spec.dir"], cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "docs/design"))

    def test_cli_missing_key(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "ticket:\n  tool: linear\n")
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.team"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            self.assertEqual(len(r.stderr.strip().splitlines()), 1)

    def test_cli_missing_file(self):
        with tempfile.TemporaryDirectory() as t:
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)

    def test_missing_file_hint_names_requested_key(self):
        with tempfile.TemporaryDirectory() as t:
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.team"],
                               cwd=t, capture_output=True, text=True)
            self.assertIn("ticket.team", r.stderr)

    def test_yaml_syntax_error(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "ticket: [unclosed\n  tool: : x\n")
            with self.assertRaises(config.ConfigMissing) as cm:
                config.load_config(pathlib.Path(t))
            self.assertIn("格式錯誤", cm.exception.hint)
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            self.assertEqual(len(r.stderr.strip().splitlines()), 1)

    def test_non_mapping(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "- a\n- b\n")
            with self.assertRaises(config.ConfigMissing) as cm:
                config.load_config(pathlib.Path(t))
            self.assertIn("格式錯誤", cm.exception.hint)
            self.assertNotIn("建立", cm.exception.hint)

    def test_empty_file(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "")
            cfg = config.load_config(pathlib.Path(t))
            self.assertEqual(cfg, {})
            with self.assertRaises(config.ConfigMissing):
                config.require(cfg, "ticket.tool")
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)

    def test_null_value_is_missing(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "ticket:\n  tool:\n")
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertEqual(r.stdout.strip(), "")

    def test_empty_string_is_missing(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, 'ticket:\n  tool: ""\n')
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertEqual(r.stdout.strip(), "")

    def test_non_utf8_file_is_format_error_without_traceback(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t) / ".plugharbor"
            d.mkdir()
            (d / "lifecycle.yml").write_bytes("ticket:\n  tool: 票\n".encode("big5"))
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            self.assertIn("UTF-8", r.stderr)

    def test_missing_pyyaml_exits_6_with_install_hint(self):
        # 沒裝 PyYAML（Windows 常見）：給安裝指令、退出碼 6，不丟 traceback、不走「缺設定」的 2（#78）
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as fake:
            (pathlib.Path(fake) / "yaml.py").write_text("raise ImportError('no yaml')\n", encoding="utf-8")
            write_cfg(t, "ticket:\n  tool: github\n")
            env = {**os.environ, "PYTHONPATH": fake, "PYTHONIOENCODING": "utf-8",
                   "PLUGHARBOR_DEPS_REEXEC": "1"}  # 本機有 plugin venv 時仍測原行為
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual((r.returncode, r.stdout), (6, ""))
            self.assertNotIn("Traceback", r.stderr)
            self.assertIn("-m pip install pyyaml", r.stderr)

    def test_missing_pyyaml_without_venv_exits_6(self):
        # 找不到 plugin venv：bootstrap 不 re-exec，照原缺件處理
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as fake, \
                tempfile.TemporaryDirectory() as data:
            (pathlib.Path(fake) / "yaml.py").write_text("raise ImportError('no yaml')\n", encoding="utf-8")
            write_cfg(t, "ticket:\n  tool: github\n")
            env = {**os.environ, "PYTHONPATH": fake, "PYTHONIOENCODING": "utf-8",
                   "XDG_DATA_HOME": data, "LOCALAPPDATA": data}
            env.pop("PLUGHARBOR_DEPS_REEXEC", None)
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual((r.returncode, r.stdout), (6, ""))
            self.assertNotIn("Traceback", r.stderr)

    def test_cli_get_ok(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "ticket:\n  tool: github\n")
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "github"))

    def test_old_delivery_flow_yml_only_asks_rename(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t) / ".plugharbor"
            d.mkdir()
            (d / "delivery-flow.yml").write_text("ticket:\n  tool: linear\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(CLI), "get", "ticket.tool"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (3, ""))
            self.assertIn("lifecycle.yml", r.stderr)
            self.assertIn("delivery-flow.yml", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_old_delivery_flow_yml_blocks_defaulted_key(self):
        # 有預設值的鍵也不能默默回預設：舊檔存在時一律要使用者先改名
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t) / ".plugharbor"
            d.mkdir()
            (d / "delivery-flow.yml").write_text("spec:\n  dir: specs\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(CLI), "get", "spec.dir"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (3, ""))
            self.assertIn("delivery-flow.yml", r.stderr)

    def test_spec_dir_reads_legacy_sdlc_docs_path(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "ticket:\n  tool: github\n")
            (pathlib.Path(t) / "CLAUDE.md").write_text("# 專案\n\nsdlc-docs-path: ../docs\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(CLI), "get", "spec.dir"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "../docs"))
            self.assertIn("sdlc-docs-path", r.stderr)

    def test_spec_dir_in_lifecycle_yml_wins_over_legacy(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "spec:\n  dir: specs\n")
            (pathlib.Path(t) / "CLAUDE.md").write_text("sdlc-docs-path: ../docs\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(CLI), "get", "spec.dir"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "specs"))

    def test_scale_defaults_to_lean(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "ticket:\n  tool: github\n")
            r = subprocess.run([sys.executable, str(CLI), "get", "scale"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "lean"))

    def test_spec_dir_defaults_to_docs_specs(self):
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "ticket:\n  tool: github\n")
            r = subprocess.run([sys.executable, str(CLI), "get", "spec.dir"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "docs/superpowers/specs"))

    def test_defaults_apply_without_config_file(self):
        with tempfile.TemporaryDirectory() as t:
            r = subprocess.run([sys.executable, str(CLI), "get", "spec.dir"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "docs/superpowers/specs"))

    def test_scale_removed_prints_notice_and_lean(self):
        # 舊設定 scale: full 不報錯、不走舊路：stdout 回 lean，stderr 提示已移除
        with tempfile.TemporaryDirectory() as t:
            write_cfg(t, "scale: full\n")
            r = subprocess.run([sys.executable, str(CLI), "get", "scale"],
                               cwd=t, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "lean"))
            self.assertIn("已在 lifecycle 3.0.0 移除", r.stderr)

    def test_scale_without_key_is_silent(self):
        # 沒設過 scale（有設定檔沒這個鍵，或沒有設定檔）不提示，照樣回 lean
        for cfg in ("ticket:\n  tool: github\n", None):
            with tempfile.TemporaryDirectory() as t:
                if cfg:
                    write_cfg(t, cfg)
                r = subprocess.run([sys.executable, str(CLI), "get", "scale"],
                                   cwd=t, capture_output=True, text=True)
                self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, "lean", ""))

    def test_defaults_without_scale(self):
        self.assertNotIn("scale", config.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
