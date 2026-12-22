#!/usr/bin/env python3
"""把指定套件組裝到宿主搜尋路徑以外。原生登錄由使用者另行選用。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from ph import RECEIPT, ROOT_MARKER, snapshot, verify, remove

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "plugins"


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def entry(path, host):
    import yaml

    head, body = path.read_text(encoding="utf-8").split("---\n", 2)[1:]
    fields = yaml.safe_load(head)
    meta = {k: fields[k] for k in ("name", "description")}
    if path.name == "SKILL.md":
        name = meta["name"]
        if (name != path.parent.name or len(name) > 64 or not re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", name)
                or not 1 <= len(meta["description"].strip()) <= 1024):
            raise ValueError(f"skill 名稱或描述不合法 {path}")
        if host == "claude":
            meta.update({k: v for k, v in fields.items() if k != "triggers"})
        if host == "codex" and fields.get("disable-model-invocation"):
            save(path.parent / "agents/openai.yaml", {"policy": {"allow_implicit_invocation": False}})
    elif host == "agy":
        meta["model"] = "pro" if fields["model"] == "opus" else "inherit"
        if "tools" in fields:
            tools = fields["tools"]
            if isinstance(tools, str):
                tools = [t.strip() for t in tools.split(",")]
            mapping = {"Read": "read_file", "Write": "write_file", "Edit": "edit_file",
                       "Bash": "run_command", "WebSearch": "search_web"}
            meta["tools"] = [mapping[t] for t in tools if t in mapping]
            if not meta["tools"]:
                raise ValueError(f"無法保留 agent 工具限制 {path.name}")
            # agy 官方指出未知的工具名可能讓子程序卡住，不能把專用 MCP 白名單放寬成任意呼叫。
            missing = sorted({"MCP" if t.startswith("mcp__") else t for t in tools if t not in mapping})
            if missing:
                note = "、".join(missing) + " 尚未確認可用。需要這些工具時回報缺件並停止，不得擴大權限。"
                print(f"agy {path.name}，{note}", file=sys.stderr)
                body = "\n" + note + "\n" + body
    else:
        return
    header = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=100000)
    path.write_text("---\n" + header + "---\n" + body, encoding="utf-8")
    if host == "agy" and path.name == "SKILL.md" and fields.get("disable-model-invocation"):
        # agy 沒有對應的手動限定欄位。保留同目錄資源，只允許顯式 show。
        path.rename(path.with_name("MANUAL.md"))


def build(name, host, directory, target, project):
    src = SOURCE / name
    manifest = json.loads((src / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    if manifest["name"] != name or not manifest["version"]:
        raise ValueError(f"manifest 不符 {name}")
    # 僅打包版本控制內的檔案，避免把本機設定、秘密及 build 暫存一起帶走。
    files = subprocess.check_output(["git", "-C", str(src), "ls-files", "-z", "--", "."])
    for raw in files.split(b"\0"):
        if not raw:
            continue
        rel = Path(os.fsdecode(raw))
        if (rel.parts[0] == "pi" or rel.name == "gen-pi-roles.py" or rel.as_posix() in {"hooks/hooks.json", "package.json", "CHANGELOG.md"}
                or "tests" in rel.parts or rel.name.startswith("test_") and rel.name != "test_handoff.py"):
            continue
        path = src / rel
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"來源不是一般檔案 {path}")
        out = directory / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, out)
        out.chmod(0o755 if os.access(path, os.X_OK) else 0o644)
        if rel.name.endswith("deps.json"):
            decl = json.loads(out.read_text(encoding="utf-8"))
            for dep in decl["deps"]:
                if dep["tier"] == "auto":
                    dep["tier"] = "manual"
            save(out, decl)
    if not (directory / ".claude-plugin/plugin.json").is_file():
        raise ValueError("建置需要完整的 Git checkout")
    # 兩個舊版純 hook 套件改成明確叫用的入口，保留原本的腳本供指定操作使用。
    guide = HERE / "on-demand" / (name + ".md")
    if guide.exists():
        path = directory / "skills" / name / "SKILL.md"
        path.parent.mkdir(parents=True)
        shutil.copyfile(guide, path)
    if name == "guardrails":
        shutil.copyfile(HERE / "git_guard.py", directory / "git_guard.py")
    # deps_bootstrap 以 .claude-plugin/plugin.json 辨識單包，在三端都保留這份 metadata。
    if host == "agy":
        save(directory / "plugin.json", {k: manifest[k] for k in ["name", "version", "description"]})
    elif host == "codex":
        save(directory / ".codex-plugin/plugin.json", {k: manifest[k] for k in ["name", "version", "description"]})
    skills = sorted(directory.glob("skills/*/SKILL.md"))
    if not skills:
        raise ValueError(f"缺少入口 {name}")
    for path in skills + list(directory.glob("agents/*.md")):
        entry(path, host)
    manual = [p.parent.name for p in directory.glob("skills/*/MANUAL.md")]
    for path in directory.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        for item in manual:
            text = text.replace(f"/skills/{item}/SKILL.md", f"/skills/{item}/MANUAL.md")
        # 交付指令不在套件內留下 __pycache__，避免執行一次就無法乾淨移除。
        text = re.sub(r'\bpython3 (?=["\x27]?[$][{]CLAUDE_(PLUGIN_ROOT|SKILL_DIR)\})', "python3 -B ", text)
        if host != "claude":
            rel = path.relative_to(directory)
            skill = target.joinpath(*rel.parts[:2]) if rel.parts[0] == "skills" else target / rel.parent
            text = text.replace("${CLAUDE_PLUGIN_ROOT}", str(target)).replace("${CLAUDE_SKILL_DIR}", str(skill))
        path.write_text(text, encoding="utf-8")
    shutil.copyfile(HERE / "ph.py", directory / "ph.py")
    info = {"format": 1, "name": name, "version": manifest["version"], "host": host,
            "target": str(target), "project": project, "skills": [p.parent.name for p in skills],
            "files": snapshot(directory)}
    save(directory / RECEIPT, info)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=["install", "remove", "project"])
    parser.add_argument("--root", type=Path, default=os.getenv("PLUGHARBOR_ROOT") or Path.home() / ".plugharbor-packs")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--host", choices=["portable", "claude", "codex", "agy"], default="portable")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("packages", nargs="*")
    args = parser.parse_intermixed_args()
    names = args.packages
    if args.action == "project":
        if not names or args.project:
            parser.error("需要專案路徑與套件名稱")
        args.project = Path(names.pop(0))
    if not names and args.action == "install":
        names = os.getenv("PLUGHARBOR_PLUGINS", "").split()
    if not names:
        parser.error("請指定至少一個套件，例如 tickets。舊版整合須明確指定 --legacy")
    if args.action == "remove" and args.check:
        parser.error("移除不接受 --check，請先執行套件的 ph.py verify")
    root = args.root.expanduser().absolute()
    if root.is_symlink() or root == Path.home() or root == root.parent:
        raise ValueError("請指定獨立套件目錄")
    root = root.resolve()
    if (root in (Path.home().resolve(), root.parent)
            or any((d / ".git").exists() for d in (root, *root.parents))):
        raise ValueError("套件目錄須獨立且在 Git 工作樹外")
    project = None
    prefix = ""
    if args.project:
        project = args.project.resolve()
        if not project.is_dir() or root == project or project in root.parents:
            raise ValueError("需要既有專案，安裝根目錄須在專案外")
        project = str(project)
        prefix = hashlib.sha256(os.fsencode(project)).hexdigest()[:16] + "-"
    for name in names:
        if not re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", name):
            parser.error(f"套件名稱不合法 {name}")
        if args.action != "remove" and not (SOURCE / name / ".claude-plugin/plugin.json").is_file():
            parser.error(f"找不到套件 {name}")
    changed = False
    for name in dict.fromkeys(names):
        target = root / (prefix + name)
        previous = root / ("." + target.name + ".previous")
        if previous.is_symlink() or target.is_symlink():
            raise ValueError(f"安裝目標為 symlink，已保留 {target}")
        if previous.exists():
            verify(previous, target)
            if args.check:
                raise ValueError(f"更新中斷，請重新執行安裝以復原 {name}")
            if target.exists():
                verify(target)
                shutil.rmtree(previous)
            else:
                previous.rename(target)
        if args.action == "remove":
            if target.exists():
                remove(target)
            continue
        current = verify(target) if target.exists() else None
        if not args.check and not root.exists():
            root.mkdir(parents=True, mode=0o700)
            (root / ROOT_MARKER).write_bytes(os.fsencode(root))
        with tempfile.TemporaryDirectory(dir=None if args.check else root) as tmp:
            staged = Path(tmp) / "package"
            staged.mkdir()
            info = build(name, args.host, staged, target, project)
            if current == info:
                print(f"一致 {target}")
            elif args.check:
                print(f"缺少或版本不同 {target}")
                changed = True
            else:
                if target.exists():
                    verify(target)
                    target.rename(previous)
                try:
                    staged.rename(target)
                except OSError:
                    if previous.exists() and not target.exists():
                        previous.rename(target)
                    raise
                if previous.exists():
                    shutil.rmtree(previous)
                print(f"{name} {info['version']} → {target}/ph.py")
    return 3 if changed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ImportError as e:
        sys.exit(f"缺少建置工具 {e.name}，請使用已安裝 PyYAML 的 Python 環境")
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as e:
        sys.exit(f"FAIL: {e}")
