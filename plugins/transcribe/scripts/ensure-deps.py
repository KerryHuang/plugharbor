#!/usr/bin/env python3
"""skill 相依檢查與自動安裝（tier auto）。只用標準庫，相容 Python 3.9。

用法：python3 ensure-deps.py <skill> [--check] [--json]
exit：0 就緒、10 缺 ask、11 缺 manual、12 只缺 optional、1 自動安裝失敗、2 宣告檔錯或找不到 skill。
"""
import argparse
import contextlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

KINDS = ("python", "node", "cli", "mcp", "plugin", "credential", "model")
TIERS = ("auto", "ask", "manual")
AUTO_KINDS = ("python", "node")
AGENT_KINDS = ("mcp", "plugin")
PLATFORMS = ("darwin", "win32", "linux")
ITEM_KEYS = ("name", "kind", "tier", "check", "optional", "install", "fallback")
LEVEL_KEYS = {"skill": ("include", "deps"), "plugin": ("deps",)}
# 全域或系統級安裝：只比對獨立的字（@a/sudo-x 這類套件名不算）
NOT_LOCAL = re.compile(
    r"""(?<![^\s;&|()'"`])(?:
        -[A-Za-z]*g[A-Za-z]* | --global | --location(?:=|\s+)['"]?global
        | (?:/\S*/)?(?:sudo|brew|winget|apt|apt-get)(?:\.exe)?
    )(?![^\s;&|()'"`=])""", re.VERBOSE)
# 串接、重導向、命令替換：有任何一個就看不出指令會寫到哪
SHELL_CHAIN = re.compile(r"[;&|<>`\r\n]|\$\(")
LOCK_TIMEOUT = 300  # 秒；PLUGHARBOR_DEPS_LOCK_TIMEOUT 覆寫
LOCK_STALE = 600
# 子程序輸出不是 UTF-8 時用：Windows 的 cmd.exe 照 OEM code page 輸出（繁中是 cp950）
FALLBACK_ENCODING = "oem" if sys.platform == "win32" else "utf-8"


def _installs_locally(command: str) -> bool:
    """node auto 的指令是否只裝進工作目錄：--prefix 指向相對路徑、沒有串接。"""
    if SHELL_CHAIN.search(command) or NOT_LOCAL.search(command):
        return False
    try:
        # posix=False：保留 Windows 路徑的反斜線
        words = shlex.split(command, posix=False)
    except ValueError:
        return False
    prefixes = []
    for i, word in enumerate(words):
        if word == "--prefix":
            prefixes.append(words[i + 1] if i + 1 < len(words) else "")
        elif word.startswith("--prefix="):
            prefixes.append(word[len("--prefix="):])
    paths = [re.sub("['\"]", "", p) for p in prefixes]
    return bool(paths) and all(
        p and not re.match(r"[-~/\\]|[A-Za-z]:", p) and "$" not in p and "%" not in p
        and ".." not in re.split(r"[/\\]", p)
        for p in paths)


def _load_bootstrap(path: Path):
    # 依路徑載入：不靠 sys.path，也不借用別處載入的同名模組
    spec = importlib.util.spec_from_file_location("_ensure_deps_bootstrap", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bootstrap = None  # main() 載入；schema_errors 用不到


def _unknown_keys(obj: dict, legal: tuple, label: str) -> list:
    return [f"{label}未知的鍵 {key!r}（合法：{' '.join(legal)}）" for key in obj if key not in legal]


def _item_errors(item) -> list:
    if not isinstance(item, dict):
        return ["deps 的項目必須是物件"]
    label = item.get("name") or "(未命名)"
    errs = _unknown_keys(item, ITEM_KEYS, f"{label}: ")
    missing = [f"{label}: 缺必填欄位 {key}" for key in ("name", "kind", "tier", "check")
               if not (isinstance(item.get(key), str) and item[key].strip())]
    if missing:
        return errs + missing
    kind, tier, install = item["kind"], item["tier"], item.get("install")
    optional = item.get("optional", False)
    if kind not in KINDS:
        errs.append(f"{label}: kind {kind!r} 不合法（{' '.join(KINDS)}）")
    if tier not in TIERS:
        errs.append(f"{label}: tier {tier!r} 不合法（{' '.join(TIERS)}）")
    if not isinstance(optional, bool):
        errs.append(f"{label}: optional 必須是 true／false")
    elif optional and not item.get("fallback"):
        errs.append(f"{label}: optional 為 true 必須有 fallback")
    commands = []
    if isinstance(install, str):
        commands = [install]
    elif isinstance(install, dict) and set(install) <= set(PLATFORMS) \
            and all(isinstance(v, str) for v in install.values()):
        commands = list(install.values())
    elif install is not None:
        errs.append(f"{label}: install 必須是字串或 {{darwin,win32,linux}} 物件")
        return errs
    if tier == "auto":
        if kind in KINDS and kind not in AUTO_KINDS:
            errs.append(f"{label}: tier auto 只准 kind 為 python 或 node")
        elif not any(c.strip() for c in commands):
            errs.append(f"{label}: tier auto 必須有 install")
        elif kind == "node" and not all(_installs_locally(c) for c in commands):
            errs.append(f"{label}: node auto 的 install 只能裝進工作目錄（不得全域、系統級或串接指令）；"
                        "改成 tier ask，或用 --prefix 指向工作目錄內的相對路徑")
    return errs


def schema_errors(decl: dict, plugin_root: Path, *, level: str = "skill") -> list:
    """宣告檔的結構錯誤清單；空清單代表合格。validate.py 共用。

    level 傳 "plugin" 表示 plugin 層宣告檔（不准有 include）。
    """
    if not isinstance(decl, dict) or not isinstance(decl.get("deps"), list):
        return ["宣告檔必須是含 deps 陣列的物件"]
    errs = _unknown_keys(decl, LEVEL_KEYS[level], "plugin 層：" if level == "plugin" else "")
    if "include" in decl and level == "skill":
        if decl["include"] != ["plugin"]:
            errs.append('include 只能是 ["plugin"]')
        elif not (Path(plugin_root) / "deps.json").is_file():
            errs.append("include 指向的 plugin 層 deps.json 不存在")
    for item in decl["deps"]:
        errs.extend(_item_errors(item))
    return errs


class DeclError(Exception):
    pass


def _read_decl(path: Path, root: Path, level: str = "skill") -> dict:
    try:
        decl = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise DeclError(f"讀不到宣告檔 {path}：{e}")
    errs = schema_errors(decl, root, level=level)
    if errs:
        raise DeclError(f"{path}：" + "；".join(errs))
    return decl


def load_items(root: Path, skill: str) -> list:
    path = root / "skills" / skill / "deps.json"
    if not path.is_file():
        raise DeclError(f"找不到 skill 的宣告檔：{path}")
    decl = _read_decl(path, root)
    items = list(decl["deps"])
    if "include" in decl:
        shared = _read_decl(root / "deps.json", root, level="plugin")
        items = shared["deps"] + items
    return items


def _decode(data: bytes) -> str:
    """逐行解碼：先試 UTF-8，不是才用平台的退路編碼（同一段輸出可能混兩種）。"""
    lines = []
    for line in data.split(b"\n"):
        try:
            lines.append(line.decode("utf-8"))
        except UnicodeDecodeError:
            lines.append(line.decode(FALLBACK_ENCODING, errors="replace"))
    return "\n".join(lines)


def _run(cmd, **kwargs):
    """回傳（成功與否, 失敗訊息）。"""
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, **kwargs)
    except (OSError, ValueError) as e:
        return False, str(e)
    if r.returncode == 0:
        return True, ""
    tail = (_decode(r.stderr).strip() or _decode(r.stdout).strip()).splitlines()[-5:]
    return False, "\n".join([f"exit {r.returncode}", *tail])


def check(item: dict, plugin: str):
    if item["kind"] == "python":
        ok, detail = _run([sys.executable, "-B", "-c", item["check"]])
        vp = bootstrap.venv_python(plugin)
        if not ok and vp.exists():
            ok, detail = _run([str(vp), "-B", "-c", item["check"]])
        return ok, detail
    try:
        cmd = shlex.split(item["check"])
    except ValueError as e:
        return False, f"check 無法解析：{e}"
    # Windows 可能沒有 python3 這個執行檔：用目前的直譯器
    if cmd[0] in ("python3", "python"):
        cmd[:1] = [sys.executable, "-B"]
    # Windows 的 npm 等是 .cmd，要先解析出完整路徑
    cmd[0] = shutil.which(cmd[0]) or cmd[0]
    return _run(cmd)


def platform_install(item: dict) -> str:
    install = item.get("install")
    if isinstance(install, dict):
        key = sys.platform if sys.platform in ("darwin", "win32") else "linux"
        return install.get(key, "")
    return install or ""


@contextlib.contextmanager
def venv_lock(plugin: str):
    """跨程序鎖：mkdir 是原子操作，Windows 也適用。逾時丟 TimeoutError。"""
    lock = Path(f"{bootstrap.venv_dir(plugin)}.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + float(os.environ.get("PLUGHARBOR_DEPS_LOCK_TIMEOUT", LOCK_TIMEOUT))
    while True:
        try:
            os.mkdir(lock)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE:
                    os.rmdir(lock)
                    continue
            except FileNotFoundError:
                continue  # 剛被持有者釋放
            if time.monotonic() >= deadline:
                raise TimeoutError(f"等不到 venv 鎖：{lock}")
            time.sleep(0.2)
    try:
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):  # 超過期限被別人搶走
            os.rmdir(lock)


def install(item: dict, plugin: str):
    command = platform_install(item)
    if not command.strip():
        return False, f"沒有本平台（{sys.platform}）的安裝指令"
    if item["kind"] == "node":
        return _run(command, shell=True)
    try:
        with venv_lock(plugin):
            # 等鎖期間別的程序可能已經裝好
            if check(item, plugin)[0]:
                return True, ""
            return _install_python(command, plugin)
    except (OSError, ValueError) as e:  # TimeoutError 是 OSError
        return False, str(e)


def _install_python(command: str, plugin: str):
    uv = shutil.which("uv")
    vp = bootstrap.venv_python(plugin)
    if not vp.exists():
        target = str(bootstrap.venv_dir(plugin))
        make = [uv, "venv", "--python", sys.executable, target] if uv \
            else [sys.executable, "-m", "venv", target]
        ok, detail = _run(make)
        if not ok:
            return False, detail
    pip = [uv, "pip", "install", "--python", str(vp)] if uv else [str(vp), "-m", "pip", "install"]
    try:
        packages = shlex.split(command)
    except ValueError as e:
        return False, f"install 無法解析：{e}"
    return _run(pip + packages)


def evaluate(item: dict, plugin: str, check_only: bool) -> dict:
    detail = ""
    if item["kind"] in AGENT_KINDS:
        status, detail = "agent-check", item["check"]
    else:
        ok, detail = check(item, plugin)
        if ok:
            status = "ok"
        elif check_only or item["tier"] != "auto":
            status = "missing"
        else:
            ok, detail = install(item, plugin)
            if ok:
                ok, detail = check(item, plugin)
            status = "installed" if ok else "failed"
    return {
        "name": item["name"], "kind": item["kind"], "tier": item["tier"],
        "optional": item.get("optional", False), "status": status,
        "install": platform_install(item), "fallback": item.get("fallback", ""), "detail": detail,
    }


def exit_code(results: list) -> int:
    if any(r["status"] == "failed" for r in results):
        return 1
    missing = [r for r in results if r["status"] == "missing"]
    required = [r for r in missing if not r["optional"]]
    if any(r["tier"] == "manual" for r in required):
        return 11
    if required:  # ask，或 --check 下沒安裝的 auto
        return 10
    return 12 if missing else 0


def print_text(results: list) -> None:
    for r in results:
        print(f"[{r['status']}] {r['name']}（{r['kind']}/{r['tier']}）")
        if r["status"] in ("missing", "failed"):
            if r["install"]:
                is_url = r["install"].startswith(("http://", "https://"))
                print(f"  {'安裝說明' if is_url else '安裝'}：{r['install']}")
            if r["fallback"]:
                print(f"  fallback：{r['fallback']}")
        if r["status"] == "failed":
            print("  錯誤：" + r["detail"].replace("\n", "\n    "))
        if r["status"] == "agent-check":
            print(f"  待 agent 確認：{r['detail']}")
            if r["fallback"]:
                print(f"  fallback：{r['fallback']}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="檢查 skill 相依，tier auto 缺件自動安裝")
    parser.add_argument("skill")
    parser.add_argument("--check", action="store_true", help="只檢查，不安裝")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    # Windows 重導向時 stdout 預設 cp950
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")

    global bootstrap
    path = Path(__file__).with_name("deps_bootstrap.py")
    try:
        bootstrap = _load_bootstrap(path)
    except Exception as e:  # 任何載入失敗都不能回 1（1 專指自動安裝失敗）
        reason = " ".join(f"{type(e).__name__}: {e}".split())
        print(f"ensure-deps: 載入 {path} 失敗：{reason}", file=sys.stderr)
        return 2

    root = Path(__file__).resolve().parent.parent
    try:
        plugin = bootstrap.plugin_name(root)
        items = load_items(root, args.skill)
    except (DeclError, OSError, ValueError, KeyError) as e:
        print(f"ensure-deps: {e}", file=sys.stderr)
        return 2

    results = [evaluate(item, plugin, args.check) for item in items]
    code = exit_code(results)
    vp = bootstrap.venv_python(plugin)
    venv = str(vp) if vp.exists() else None
    if args.json:
        print(json.dumps({"skill": args.skill, "exit": code, "venv_python": venv, "items": results},
                         ensure_ascii=False))
    else:
        print_text(results)
        if venv:
            print(f"venv python: {venv}")
    return code


if __name__ == "__main__":
    sys.exit(main())
