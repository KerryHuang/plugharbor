#!/usr/bin/env python3
"""偵測到影音檔才跑：套件缺件照 ensure-deps.py 的做法裝進 plugin venv，模型只檢查不下載。

用法：python video_preflight.py [--check]
exit：0 可以轉錄、10 缺 whisper 模型（問過才下載）、1 套件不能用（跳過影音）。
印出的 `video python:` 是下載模型與轉錄要用的直譯器。
"""
import argparse
import importlib.util
import json
import shlex
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
ROOT = SKILL.parents[1]


def load_ensure_deps():
    spec = importlib.util.spec_from_file_location("_graphify_ensure_deps", ROOT / "scripts" / "ensure-deps.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.bootstrap = mod._load_bootstrap(ROOT / "scripts" / "deps_bootstrap.py")
    return mod


def main(argv=None, ed=None):
    parser = argparse.ArgumentParser(description="影音轉錄的相依檢查")
    parser.add_argument("--check", action="store_true", help="只檢查，不安裝")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ed = ed or load_ensure_deps()
    packages, model = json.loads((SKILL / "video-deps.json").read_text(encoding="utf-8"))["deps"]
    plugin = ed.bootstrap.plugin_name(ROOT)

    result = ed.evaluate(packages, plugin, args.check)
    if result["status"] not in ("ok", "installed"):
        print(f"[{result['status']}] {packages['name']}\n原因：{result['detail']}\nplugin venv：{ed.bootstrap.venv_dir(plugin)}\nfallback：{packages['fallback']}")
        return 1
    print(f"[{result['status']}] {packages['name']}")

    # 跟 evaluate 的判定順序一致：目前這支通過就用它，否則是 plugin venv
    python = sys.executable
    if not ed._run([python, "-c", packages["check"]])[0]:
        python = str(ed.bootstrap.venv_python(plugin))
    print(f"video python: {python}")

    ok = ed._run([python, *shlex.split(model["check"])[1:]])[0]
    print(f"[{'ok' if ok else 'missing'}] {model['name']}")
    if ok:
        return 0
    print(f"安裝：{model['install']}\nfallback：{model['fallback']}")
    return 10


if __name__ == "__main__":
    sys.exit(main())
