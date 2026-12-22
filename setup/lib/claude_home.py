"""舊版 Claude user 層安裝。只撤銷有紀錄、內容未變的新增項目。"""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile

SETUP = Path(__file__).resolve().parent.parent
SCRIPTS = {
    "statusline.sh": SETUP / "config/statusline.sh",
    **{"skills/subagent-row/" + rel: SETUP / "config/subagent-row" / rel
       for rel in (".claude-plugin/plugin.json", "hooks/hooks.json", "hooks/register.mjs")},
    "hooks/herdr-parent-tag.py": SETUP / "herdr/hooks/herdr-parent-tag.py",
}
MARKER = ".config/plugharbor/with-home"
MANIFEST = ".config/plugharbor/claude-install.json"
LEGACY = re.compile(r"\.claude[/\\]hooks[/\\](guard|notification|agent-model-guard|ask-question-guard|"
                    r"auto-session-title|context-size-reminder|feedback-capture|feedback-reminder)\.(py|sh)\b")


def _file(root, rel):
    path = root / rel
    if root not in path.parents:
        sys.exit(f"FAIL: 無效路徑 {rel}")
    if ".." in path.parts or "\\" in rel:
        sys.exit(f"FAIL: 無效路徑 {rel}")
    for p in [path, *path.parents]:
        if p == root:
            break
        if p.is_symlink():
            sys.exit(f"FAIL: 保留 symlink {p}，停止變更 Claude 檔案")
    return path


def _validate(home, state):
    # 不信任損壞的紀錄。所有路徑、設定與備份先核對，再改第一個檔案。
    files = {".claude/" + s for s in SCRIPTS} | {MARKER, ".claude/CLAUDE.md"}
    files.add(".claude/subagent-statusline.sh")  # 相容升級前已登記的腳本
    for key, record in state["files"].items():
        if key not in files and not key.startswith((".claude/shared/", ".claude/rules/")):
            sys.exit(f"FAIL: 安裝紀錄超出管理範圍 {key}")
        path = _file(home, key)
        if not isinstance(record["id"], list) or len(record["id"]) != 2:
            sys.exit(f"FAIL: 無效的安裝紀錄 {key}")
        if "restore" in record and path.is_file() and _identity(path) == record["id"]:
            old = record["restore"]
            source = _file(home, old["path"])
            if not old["path"].startswith(".claude/backups/") or _identity(source) != old["id"]:
                sys.exit(f"FAIL: {key} 備份已變更，未還原")
    for folder in state["dirs"]:
        _file(home, folder)
        if not any(key.startswith(folder + "/") for key in [MANIFEST, *state["files"]]):
            sys.exit(f"FAIL: 無效的安裝目錄 {folder}")
    for key in state["fields"]:
        if key not in ("$schema", "statusLine", "subagentStatusLine", "autoCompactWindow") and not key.startswith(("env.", "skillOverrides.")):
            sys.exit(f"FAIL: 不支援的設定紀錄 {key}")
    if set(state["containers"]) - {"hooks", "hooks.PreToolUse", "hooks.PostToolUse", "env", "skillOverrides"}:
        sys.exit("FAIL: 無效的 Claude 設定紀錄")
    for event, group in state["hooks"].items():
        handler, = group["hooks"]
        if event not in ("PreToolUse", "PostToolUse") or ".claude/hooks/herdr-parent-tag.py" not in handler["command"]:
            sys.exit(f"FAIL: 未知的 hook 紀錄 {event}")


def _identity(path):
    return [hashlib.sha256(path.read_bytes()).hexdigest(), stat.S_IMODE(path.stat().st_mode)]


def _write(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False) as f:
        f.write(data)
    tmp = Path(f.name)
    try:
        tmp.chmod(mode)
        tmp.replace(path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _files(with_home):
    for rel, src in SCRIPTS.items():
        yield ".claude/" + rel, src
    if with_home:
        root = SETUP / "home"
        yield ".claude/CLAUDE.md", root / "CLAUDE.md"
        for folder in ("shared", "rules"):
            for p in sorted((root / folder).rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                    yield ".claude/" + p.relative_to(root).as_posix(), p
        yield MARKER, None


def _old_row(value):
    # 限先前範本的兩種命令，不憑相同檔名判定。
    if not isinstance(value, dict) or set(value) != {"type", "command"} or value["type"] != "command":
        return False
    cmd = value["command"]
    return cmd == "bash ~/.claude/subagent-statusline.sh" or bool(re.fullmatch(
        r'"[A-Za-z]:/[\w ./()-]+/bin/bash\.exe" [A-Za-z]:/[\w ./()-]+/\.claude/subagent-statusline\.sh', cmd))


def _install_settings(cur, state, home, check, force):
    template = json.loads((SETUP / "config/claude-settings.template.json").read_text(encoding="utf-8"))
    # 權限、停用清單與舊防護由使用者決定，無法從名稱反推來源。
    template.pop("permissions", None)
    # 不可為同名的外部程式補上會自動啟用它的 manifest。
    if not check and force != "1":
        for rel, src in SCRIPTS.items():
            if rel.startswith("skills/subagent-row/"):
                key = ".claude/" + rel
                dst = _file(home, key)
                recorded = state["files"].get(key, {}).get("id")
                if dst.exists() and dst.read_bytes() != src.read_bytes() and _identity(dst) != recorded:
                    sys.exit(f"FAIL: 保留既有的 {rel}，不啟用混合來源的 mod")
    if _old_row(cur.get("subagentStatusLine")):
        if check:
            print("STALE:   settings.json subagentStatusLine（改用 subagent-row mod）")
        old = cur.pop("subagentStatusLine")
        if state["fields"].pop("subagentStatusLine", None) != old:
            state["removedRow"] = old
    # 不讓同名的自訂腳本因為安裝而自動執行。
    if not check and force != "1":
        for rel, key in (("statusline.sh", "statusLine"), ("hooks/herdr-parent-tag.py", "hooks")):
            target = _file(home, ".claude/" + rel)
            if target.exists() and target.read_bytes() != SCRIPTS[rel].read_bytes():
                template.pop(key)
    for event, groups in cur.get("hooks", {}).items():
        for group in groups:
            for hook in group["hooks"]:
                old = LEGACY.search(hook.get("command", ""))
                if old:
                    print(f"STALE:   settings.json hooks.{event} {old[1]}.{old[2]}（無安裝紀錄，保留）")
    bash = os.environ.get("PH_GIT_BASH")
    cmd = template.get("statusLine", {}).get("command", "")
    if bash and cmd.startswith("bash ~/"):
        template["statusLine"]["command"] = f'"{bash}" {home.as_posix()}/{cmd[7:]}'

    def add_fields(target, source, prefix=""):
        for name, value in source.items():
            key = prefix + name
            if isinstance(value, dict) and name not in ("statusLine", "subagentStatusLine"):
                if name not in target:
                    state["containers"].append(key)
                    target[name] = {}
                if isinstance(target[name], dict):
                    add_fields(target[name], value, key + ".")
            elif name not in target:
                if check:
                    print(f"MISSING: settings.json {key}")
                target[name] = value
                state["fields"][key] = value
            elif check and target[name] != value:
                print(f"DIFF:    settings.json {key}（保留自訂值）")

    wanted = template.pop("hooks", None)
    add_fields(cur, template)
    if not wanted:
        return
    if "hooks" not in cur:
        cur["hooks"] = {}
        state["containers"].append("hooks")
    for event, (group,) in wanted.items():
        if event not in cur["hooks"]:
            state["containers"].append("hooks." + event)
        groups = cur["hooks"].setdefault(event, [])
        present = [h for g in groups for h in g["hooks"]
                   if ".claude/hooks/herdr-parent-tag.py" in h.get("command", "").replace("\\", "/")]
        if not present:
            if check:
                print(f"MISSING: settings.json hooks.{event} herdr-parent-tag.py")
            groups.append(group)
            state["hooks"][event] = group
        elif check and group not in groups:
            print(f"DIFF:    settings.json hooks.{event} herdr-parent-tag.py（保留自訂值）")


def _remove_settings(cur, state, quiet):
    if _old_row(state.get("removedRow")):
        cur.setdefault("subagentStatusLine", state["removedRow"])
    for key, value in state["fields"].items():
        prefix, _, name = key.rpartition(".")
        parent = cur.get(prefix) if prefix else cur
        if isinstance(parent, dict) and name in parent:
            if parent[name] == value:
                del parent[name]
            elif not quiet:
                print(f"WARN: 未完全還原，保留手改的 settings.json {key}")
    for event, expected in state["hooks"].items():
        groups = cur.get("hooks", {}).get(event, [])
        handler, = expected["hooks"]
        matches = [g for g in groups for h in g["hooks"] if h == handler and dict(g, hooks=[h]) == expected]
        if len(matches) == 1:
            group, = matches
            group["hooks"].remove(handler)
            if not group["hooks"]:
                groups.remove(group)
        elif matches and not quiet:
            print(f"WARN: 未完全還原，保留重複的 settings.json hooks.{event}")
    for key in reversed(state["containers"]):
        prefix, _, name = key.rpartition(".")
        parent = cur.get(prefix) if prefix else cur
        if isinstance(parent, dict) and parent.get(name) in ({}, []):
            del parent[name]


def main():
    action, root, backup, force, with_home = sys.argv[1:]
    if action not in ("install", "check", "verify", "remove"):
        sys.exit("FAIL: 未知的 Claude 安裝操作")
    home = Path(root)
    check = action == "check"
    remove = action in ("verify", "remove")
    manifest = _file(home, MANIFEST)
    if manifest.exists():
        state = json.loads(manifest.read_text(encoding="utf-8"))
        _validate(home, state)
        if state["version"] != 1:
            sys.exit("FAIL: 不支援的 Claude 安裝紀錄版本")
    elif remove:
        if action == "remove" and (home / ".claude").exists():
            print("WARN: 無 Claude 安裝紀錄，保留既有規則、設定與掛鉤")
        return
    else:
        state = {"version": 1, "files": {}, "fields": {}, "containers": [], "hooks": {}, "dirs": []}
    path = _file(home, ".claude/settings.json")
    raw = path.read_bytes() if path.exists() else None
    settings = json.loads(raw.decode("utf-8")) if raw is not None else {}
    before = _encode(settings)
    if remove:
        _remove_settings(settings, state, quiet=action == "verify")
        if action == "verify":
            return
    else:
        # 直到 settings.json 寫入成功，逐檔保存的紀錄都不能包含尚未加入的設定。
        pending = copy.deepcopy(state)
        _install_settings(settings, pending, home, check, force)
    body = _encode(settings)
    backup_dir = Path(backup).relative_to(home).as_posix()

    def save():
        _write(manifest, _encode(state))

    def backup_file(p):
        name = p.relative_to(home / ".claude").as_posix()
        dest = _file(home, backup_dir + "/" + name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            sys.exit(f"FAIL: 已有備份 {dest}，停止覆寫")
        shutil.copy2(p, dest)
        return {"path": dest.relative_to(home).as_posix(), "id": _identity(dest)}

    if not remove:
        enabled = with_home == "1" or _file(home, MARKER).is_file()
        if not enabled and not check:
            print("SKIP: setup/home（個人規則，需 --with-home）")
        targets = [(_file(home, key), key, src) for key, src in _files(enabled)]
        for p, key, src in targets:
            value = src.read_bytes() if src else b""
            name = key.split("/", 1)[1]
            if p.exists() and (not src or p.read_bytes() == value):
                continue
            if check:
                print(("DIFF:    " if p.exists() else "MISSING: ") + name)
                continue
            record = state["files"].get(key, {})
            if p.exists():
                owned_row = name.startswith("skills/subagent-row/") and record.get("id") == _identity(p)
                if force != "1" and not owned_row:
                    print(f"SKIP: {name} 內容不同（--force 會先備份）")
                    continue
                old = backup_file(p)
                if record.get("id") != old["id"]:
                    record["restore"] = old
            for parent in (p.parent, manifest.parent):
                for folder in [parent, *parent.parents]:
                    if folder == home or folder.exists():
                        break
                    rel = folder.relative_to(home).as_posix()
                    if rel not in state["dirs"]:
                        state["dirs"].append(rel)
            _write(p, value, stat.S_IMODE(src.stat().st_mode) if src else 0o600)
            record["id"] = _identity(p)
            state["files"][key] = record
            save()
            print(f"OK:   {name}")
        if check:
            return

    if before != body:
        if (path.read_bytes() if path.exists() else None) != raw:
            sys.exit("FAIL: settings.json 已變動，停止覆寫")
        # 重新序列化會改到既有縮排與換行。只有設定和備份都未變、逐項移除結果
        # 也與原值相同，才採用原始 bytes。手改過就只撤銷有紀錄的鍵。
        intact = remove and raw is not None and state.get("installedSettings") == _identity(path)
        if intact and not settings and state.get("originalSettings", {}) is None:
            path.unlink()
        else:
            old = backup_file(path) if raw is not None else None
            if intact and state.get("originalSettings"):
                saved = state["originalSettings"]
                src = _file(home, saved["path"])
                if (saved["path"].startswith(".claude/backups/") and src.is_file() and
                        _identity(src) == saved["id"] and json.loads(src.read_text(encoding="utf-8")) == settings):
                    body = src.read_bytes()
            _write(path, body, stat.S_IMODE(path.stat().st_mode) if raw is not None else 0o600)
            if not remove:
                state.setdefault("originalSettings", old)
                state["installedSettings"] = _identity(path)
        print("OK:   settings.json")
    if not remove:
        for key in ("fields", "hooks", "containers", "removedRow"):
            if key in pending:
                state[key] = pending[key]
        save()
        return

    commands = re.sub(r"\\+", "/", body.decode("utf-8"))
    for key, record in state["files"].items():
        p = _file(home, key)
        if not p.exists():
            continue
        if _identity(p) != record["id"]:
            print(f"WARN: 未完全還原，保留手改的 {key}")
            continue
        if "restore" in record:
            old = record["restore"]
            source = _file(home, old["path"])
            _write(p, source.read_bytes(), old["id"][1])
        elif key.startswith(".claude/") and key in commands:
            print(f"WARN: 未完全還原，保留仍被設定引用的 {key}")
            continue
        else:
            p.unlink()
        print(f"還原: {key}")
    manifest.unlink()
    for rel in sorted(state["dirs"], key=len, reverse=True):
        folder = _file(home, rel)
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        sys.exit(f"FAIL: Claude 安裝紀錄或設定無法處理（{error}）")
