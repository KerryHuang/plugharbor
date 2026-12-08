#!/usr/bin/env python3
"""plugin 專屬 venv 的路徑與 re-exec。只用標準庫，相容 Python 3.9。"""
import json
import os
import subprocess
import sys
from pathlib import Path

GUARD = "PLUGHARBOR_DEPS_REEXEC"


def plugin_root(start: Path) -> Path:
    """從 start 往上找第一個含 .claude-plugin/plugin.json 的目錄。"""
    start = Path(start).resolve()
    for d in (start, *start.parents):
        if (d / ".claude-plugin" / "plugin.json").is_file():
            return d
    raise FileNotFoundError(f"找不到 .claude-plugin/plugin.json（起點 {start}）")


def plugin_name(root: Path) -> str:
    manifest = root / ".claude-plugin" / "plugin.json"
    return json.loads(manifest.read_text(encoding="utf-8"))["name"]


def venv_dir(plugin: str) -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "plugharbor" / "venv" / plugin


def venv_python(plugin: str) -> Path:
    sub = ("Scripts", "python.exe") if sys.platform == "win32" else ("bin", "python")
    return venv_dir(plugin).joinpath(*sub)


def in_venv(plugin: str) -> bool:
    # venv 的 python 常是 symlink，resolve 後跟系統 python 相同，所以比 sys.prefix
    return Path(sys.prefix).resolve() == venv_dir(plugin).resolve()


def reexec_in_venv(anchor: str) -> None:
    """本 plugin 的腳本改用 plugin venv 重跑；條件不符就直接返回。

    anchor 傳呼叫端的 __file__。只重跑一次（環境變數 GUARD 擋第二次）。
    """
    if os.environ.get(GUARD):
        return
    argv0 = sys.argv[0]
    script = Path(argv0)
    if script.suffix != ".py":
        return
    script = script.resolve()
    root = plugin_root(Path(anchor))
    if root not in script.parents or script.name.startswith("test_"):
        return
    plugin = plugin_name(root)
    python = venv_python(plugin)
    if not python.exists() or in_venv(plugin):
        return
    os.environ[GUARD] = "1"
    cmd = [str(python), argv0, *sys.argv[1:]]
    if sys.platform == "win32":
        # Windows 的 execv 不會等子程序，exit code 會遺失
        sys.exit(subprocess.run(cmd).returncode)
    os.execv(cmd[0], cmd)
