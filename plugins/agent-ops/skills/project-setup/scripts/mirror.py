#!/usr/bin/env python3
"""把 .claude/skills/* 鏡像到 .agents/skills/*（相對路徑 symlink，建不了就複製），並可寫 .git/info/exclude。

用法：python3 mirror.py [root] [--sync] [--hook] [--exclude PATH ...]，印出 JSON。
不覆寫既有的 .agents/skills/*；同名一律略過並列入 skipped。

--sync（持續同步）：另把 .claude/agents/*.md 轉成 .codex/agents/*.toml、.claude/rules/ 轉成 .agents/rules/，
並更新／清除「自己建立且之後沒被改過」的副本；別人的檔與手改過的檔一律不動，列入 skipped。
自己寫過哪些 toml／rule 記在 .agents/.mirror-manifest.json（跟副本一起 commit）。
--hook：給 SessionStart hook 用（隱含 --sync），有變動或略過才輸出 additionalContext，失敗也 exit 0。
root 省略時用環境變數 CLAUDE_PROJECT_DIR，再來是目前目錄。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

MARKER = ".mirror-source"
MANIFEST = ".mirror-manifest.json"


class NotGitRepo(ValueError):
    pass


def _junk(name):
    """執行期產物：跑過副本裡的腳本或用檔案總管看過就會多出來，不算內容。"""
    return name == ".DS_Store" or name.endswith(".pyc")


def _digest(src):
    """目錄的內容摘要（相對路徑＋檔案內容；symlink 記目標，不跟隨；略過執行期產物）。"""
    h = hashlib.sha256()
    for dirpath, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for f in sorted(f for f in files if not _junk(f)):
            p = Path(dirpath) / f
            if f == MARKER and Path(dirpath) == Path(src):
                continue
            h.update(str(p.relative_to(src)).replace(os.sep, "/").encode("utf-8") + b"\0")
            if p.is_symlink():
                h.update(b"L" + os.readlink(p).encode("utf-8", "replace"))
            else:
                h.update(p.read_bytes())
    return h.hexdigest()


def _write_marker(dest, digest):
    (dest / MARKER).write_text(digest + "\n", encoding="utf-8")


def _copy(src, dest):
    """複製（不跟隨 symlink）並寫標記；失敗時清掉半成品後往外丟。"""
    try:
        shutil.copytree(src, dest, symlinks=True)
        _write_marker(dest, _digest(src))
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def _already_copied(src, dest):
    try:
        return (dest / MARKER).read_text(encoding="utf-8").strip() == _digest(src)
    except OSError:
        return False


def _inside(root, path):
    """path 解開 symlink 後是否仍在 root（解開後）之內。"""
    r, p = os.path.realpath(root), os.path.realpath(path)
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)


def _in_source(root, path):
    """path 解開 symlink 後落在來源裡（兩邊用 link 共用）：寫進去或刪掉都等於動來源。"""
    claude = root / ".claude"
    return any(_inside(s, path) for s in (claude, claude / "skills", claude / "agents", claude / "rules"))


def _marker(dest):
    try:
        return (dest / MARKER).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _refresh(src, dest, out):
    """sync 模式處理既有的實體目錄：內容相同就認領，自己複製且沒被改過就更新。回傳是否處理掉了。"""
    mark = _marker(dest)
    have, want = _digest(dest), _digest(src)
    if have == want:
        if mark != want:
            _write_marker(dest, want)
        return True
    if mark != have:
        return False
    shutil.rmtree(dest)
    _copy(src, dest)
    out["updated"].append(dest.name)
    return True


def _prune_skills(root, names, out):
    """來源已刪的副本：只清指向自己來源的 symlink，與自己複製且沒被改過的目錄。"""
    base = root / ".agents" / "skills"
    # 來源空多半是目錄不存在或 checkout 到一半，不當成「全部刪除」
    if not names or not base.is_dir() or not _inside(root, base) or _in_source(root, base):
        return
    for dest in sorted(base.iterdir()):
        if dest.name in names:
            continue
        if dest.is_symlink():
            if os.readlink(dest) == os.path.join("..", "..", ".claude", "skills", dest.name):
                dest.unlink()
                out["removed"].append(dest.name)
        elif dest.is_dir() and _marker(dest) is not None:
            if _marker(dest) == _digest(dest):
                shutil.rmtree(dest)
                out["removed"].append(dest.name)
            else:
                out["skipped"].append(dest.name)


def mirror(project_root, sync=False):
    root = Path(project_root)
    skills = root / ".claude" / "skills"
    out = {"linked": [], "copied": [], "skipped": []}
    if sync:
        out.update(updated=[], removed=[])
    names = set()
    if not skills.is_dir():
        return out
    for src in sorted(skills.iterdir()):
        if not (src.is_dir() and (src / "SKILL.md").is_file()):
            continue
        name = src.name
        names.add(name)
        dest = root / ".agents" / "skills" / name
        target = os.path.join("..", "..", ".claude", "skills", name)
        # .agents／.agents/skills 是指向專案外或指回來源的 symlink
        if not _inside(root, dest.parent) or _in_source(root, dest.parent):
            out["skipped"].append(name)
            continue
        if dest.is_symlink():
            if os.readlink(dest) != target:
                out["skipped"].append(name)
            continue
        if dest.exists():
            if sync and dest.is_dir():
                if not _refresh(src, dest, out):
                    out["skipped"].append(name)
            elif not (dest.is_dir() and _already_copied(src, dest)):
                out["skipped"].append(name)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(target, dest, target_is_directory=True)
            out["linked"].append(name)
            continue
        except (OSError, NotImplementedError):
            pass
        try:
            _copy(src, dest)
            out["copied"].append(name)
        except OSError:
            out["skipped"].append(name)
    if sync:
        _prune_skills(root, names, out)
    return out


def _read_text(path):
    """讀文字並把 CRLF 正規化（Windows autocrlf checkout 也要認得 frontmatter）。"""
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _split(text):
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return text[4:end], text[end + 5:]
    return "", text


def codex_agent(md):
    """Claude 的 agent（frontmatter＋markdown）轉 Codex 的 TOML；缺 name／description 回 None。
    tools／model 是 Claude 專有欄位，刻意不帶過去。"""
    meta, body = _split(md)
    name = re.search(r"^name:\s*(.+)$", meta, re.M)
    desc = re.search(r"^description:\s*(.+)$", meta, re.M)
    if not name or not desc:
        return None
    fence = '"' * 3
    body = body.strip().replace("\\", "\\\\").replace(fence, '\\"\\"\\"')
    return (f"name = {json.dumps(name.group(1).strip(), ensure_ascii=False)}\n"
            f"description = {json.dumps(desc.group(1).strip(), ensure_ascii=False)}\n"
            f"developer_instructions = {fence}\n{body}{fence}\n")


def agent_rule(md):
    """rule 補上 trigger: always_on（給讀 .agents/rules 的工具）。"""
    meta, body = _split(md)
    if not meta:
        meta = "trigger: always_on"
    elif "trigger:" not in meta:
        meta += "\ntrigger: always_on"
    return "---\n" + meta.strip() + "\n---\n" + body


def _wanted(root):
    """回傳 ({副本相對路徑: 內容}, rules 來源是否有檔)。"""
    out = {}
    agents = root / ".claude" / "agents"
    for src in sorted(agents.glob("*.md")) if agents.is_dir() else []:
        toml = codex_agent(_read_text(src))
        if toml:
            out[f".codex/agents/{src.stem}.toml"] = toml
    rules = root / ".claude" / "rules"
    found = sorted(p for p in rules.rglob("*") if p.is_file()) if rules.is_dir() else []
    for src in found:
        out[".agents/rules/" + src.relative_to(rules).as_posix()] = agent_rule(_read_text(src))
    return out, bool(found)


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _current(path):
    try:
        return _read_text(path)
    except (OSError, UnicodeDecodeError):
        return None


def mirror_agents_rules(project_root):
    """agents／rules 轉換副本。只建立不存在的，或更新／刪除自己寫過且沒被改過的。"""
    root = Path(project_root)
    out = {"written": [], "removed": [], "skipped": []}
    manifest = root / ".agents" / MANIFEST
    try:
        old = dict(json.loads(manifest.read_text(encoding="utf-8"))["files"])
    except (OSError, ValueError, KeyError, TypeError):
        old = {}  # 讀不到就當沒有任何檔是自己的
    new = dict(old)
    wanted, has_rules = _wanted(root)
    for rel, text in wanted.items():
        dest = root / rel
        if dest.is_symlink() or not _inside(root, dest.parent) or _in_source(root, dest.parent):
            new.pop(rel, None)
            out["skipped"].append(rel)
            continue
        if dest.exists():
            now = _current(dest)
            if now == text:
                new[rel] = _hash(text)
                continue
            if now is None or old.get(rel) != _hash(now):
                out["skipped"].append(rel)
                continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(text.encode("utf-8"))
        new[rel] = _hash(text)
        out["written"].append(rel)
    for rel in sorted(set(old) - set(wanted)):
        if rel.startswith(".agents/rules/"):
            if not has_rules:
                continue
        elif not rel.startswith(".codex/agents/"):
            new.pop(rel)
            continue
        dest = root / rel
        if ".." in Path(rel).parts or not _inside(root, dest.parent) or _in_source(root, dest.parent):
            new.pop(rel)
            continue
        if dest.is_file() and not dest.is_symlink():
            now = _current(dest)
            if now is not None and _hash(now) == old[rel]:
                dest.unlink()
                out["removed"].append(rel)
            else:
                out["skipped"].append(rel)
        new.pop(rel)
    if (new != old and _inside(root, manifest.parent) and not _in_source(root, manifest.parent)
            and not manifest.is_symlink()):
        manifest.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps({"files": new}, ensure_ascii=False, indent=2, sort_keys=True)
        manifest.write_bytes((data + "\n").encode("utf-8"))
    return out


def hook(root):
    """SessionStart hook：失敗不擋 session，只在 stderr 留一行。"""
    try:
        skills, other = mirror(root, sync=True), mirror_agents_rules(root)
        changed = [n for k in ("linked", "copied", "updated") for n in skills[k]] + other["written"]
        changed += ["-" + n for n in skills["removed"] + other["removed"]]
        # 跟來源共用的目錄沒有副本可同步，也絕不能叫人「刪掉副本」
        base = Path(root)
        shared = {d for d in (".agents/rules", ".codex/agents") if _in_source(base, base / d)}
        skipped = [] if _in_source(base, base / ".agents" / "skills") else list(skills["skipped"])
        skipped += [r for r in other["skipped"] if not any(r.startswith(d + "/") for d in shared)]
        lines = []
        if changed:
            lines.append(f"【Codex 鏡像同步】已從 .claude/ 更新 {len(changed)} 項：{'、'.join(changed)}\n"
                         "> 這是給 Codex 讀的副本，請一併 commit；要改 skill／agent 一律改 .claude/ 那份。")
        if skipped:
            lines.append(f"【Codex 鏡像同步】{len(skipped)} 項副本不是本工具寫的或被手改過，沒有覆寫：{'、'.join(skipped)}\n"
                         "> 確認內容已在 .claude/ 後刪掉副本，下次就會重建。")
        if lines:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                     "additionalContext": "\n".join(lines)}}, ensure_ascii=False))
    except Exception as e:
        print(f"[mirror] 鏡像失敗：{e}", file=sys.stderr)
    return 0


def _exclude_file(root):
    """回傳 (info/exclude 路徑, root 相對 repo 頂層的前綴如 "sub/"；頂層本身為 "")。"""
    git = root / ".git"
    if git.is_dir():
        return git / "info" / "exclude", ""
    try:
        r = subprocess.run(["git", "rev-parse", "--git-path", "info/exclude", "--show-prefix"],
                           cwd=root, capture_output=True, text=True, encoding="utf-8")
    except OSError as e:
        raise NotGitRepo(f"無法執行 git：{e}")
    lines = r.stdout.split("\n")
    if r.returncode == 0 and lines[0].strip():
        return root / lines[0].strip(), (lines[1].strip() if len(lines) > 1 else "")
    raise NotGitRepo(f"{root} 不是 git repo（沒有可用的 .git）")


def _norm(p):
    """去掉 ./ 開頭、/ 開頭與結尾的 /（symlink 對 git 是檔案，`/x/` 比對不到；`/x` 檔案目錄皆可）。"""
    p = p.strip().replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.strip("/")


def exclude(project_root, paths):
    """把路徑（相對專案根）以錨定 repo 頂層的形式加進 info/exclude，冪等；回傳這次新增的行。"""
    f, prefix = _exclude_file(Path(project_root))
    text = f.read_text(encoding="utf-8") if f.is_file() else ""
    # 既有行（含無錨定、結尾 /）與頂層路徑等價視為已存在
    have = {"/" + _norm(s) for s in (line.strip() for line in text.splitlines())
            if s and not s.startswith(("#", "!"))}
    added = []
    for p in paths:
        core = _norm(p)
        line = "/" + prefix + core
        if core and line not in have:
            have.add(line)
            added.append(line)
    if added:
        f.parent.mkdir(parents=True, exist_ok=True)
        sep = "" if not text or text.endswith("\n") else "\n"
        with open(f, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(sep + "\n".join(added) + "\n")
    return added


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--hook", action="store_true")
    ap.add_argument("--exclude", nargs="*", default=None, metavar="PATH")
    a = ap.parse_args()
    if a.hook:
        return hook(a.root)
    result = {"mirror": mirror(a.root, sync=a.sync)}
    if a.sync:
        result["agents_rules"] = mirror_agents_rules(a.root)
    code = 0
    if a.exclude:
        try:
            result["exclude"] = exclude(a.root, a.exclude)
        except NotGitRepo as e:
            result["error"] = str(e)
            code = 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
