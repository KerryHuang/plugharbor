#!/usr/bin/env python3
"""隨單包交付的離線入口，不掃描其他套件或宿主。"""
import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
from pathlib import Path

RECEIPT = ".plugharbor.json"
ROOT_MARKER = ".plugharbor-root"


def snapshot(root):
    result = {}
    for folder, dirs, files in os.walk(root, onerror=fail):
        for name in dirs + files:
            p = Path(folder) / name
            rel = p.relative_to(root).as_posix()
            mode = p.lstat().st_mode
            if p.is_symlink() or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError(f"保留特殊檔案 {rel}")
            if rel != RECEIPT:
                result[rel] = [mode, hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None]
    return result


def fail(error):
    raise error


def verify(root, target=None):
    path = root / RECEIPT
    if root.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError(f"缺少可用的安裝紀錄，保留 {root}")
    info = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(info, dict) or not isinstance(info.get("files"), dict)
            or info.get("format") != 1 or info.get("target") != str(target or root)
            or not info.get("name") or not info.get("version") or not info.get("files")):
        raise ValueError(f"安裝紀錄與位置不符，保留 {root}")
    expected = info["files"]
    actual = snapshot(root)
    changes = [p for p in sorted(set(actual) | set(expected)) if p not in expected or
               p not in actual or expected[p] != actual[p]]
    if changes or "ph.py" not in expected:
        raise ValueError(f"保留 {root}，安裝後有變動 " + ", ".join(changes[:12]))
    return info


def remove(root):
    verify(root)
    shutil.rmtree(root)
    parent = root.parent
    marker = parent / ROOT_MARKER
    if (marker.is_file() and not marker.is_symlink() and list(parent.iterdir()) == [marker]
            and marker.read_bytes() == os.fsencode(parent)):
        marker.unlink()
        parent.rmdir()
    print(f"已移除 {root}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["list", "show", "verify", "remove"])
    parser.add_argument("skill", nargs="?")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    if args.action == "remove":
        if args.skill:
            parser.error("移除以單包為單位，不接受 skill 名稱")
        return remove(root)
    if args.action == "verify":
        print(verify(root)["version"])
        return
    info = json.loads((root / RECEIPT).read_text(encoding="utf-8"))
    project = info.get("project")
    if project and Path(project) not in (Path.cwd(), *Path.cwd().parents):
        raise ValueError("目前目錄在指定專案之外")
    if args.action == "list":
        print(*info["skills"], sep="\n")
        return
    if args.skill not in info["skills"]:
        parser.error("請從 list 指定單一入口")
    path = root / "skills" / args.skill / "SKILL.md"
    if info["host"] == "agy" and path.with_name("MANUAL.md").is_file():
        path = path.with_name("MANUAL.md")
    if path.resolve() != path or path.relative_to(root).as_posix() not in info["files"]:
        raise ValueError("入口位置有變")
    print(f"本包根目錄 {root}\n本次入口 {path}")
    print(path.read_text(encoding="utf-8").replace("${CLAUDE_PLUGIN_ROOT}", str(root))
          .replace("${CLAUDE_SKILL_DIR}", str(path.parent)))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"FAIL: {error}")
