"""harbor-bot 的機械性小修：版號同步、README 清單補漏、改名後的引用。過關才直接 push main。

用法：python3 scripts/bot/autofix.py --findings <json> [--repo <path>] [--push]

exit 0：過關（有 --push 就已推上 main），或沒有東西要修。
exit 4：開工前 worktree 有殘留，完全不動手。
exit 5：沒過關，已還原，runbook 改開 PR。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import validate  # noqa: E402  版號、清單、引用的讀法一律照它
from precheck import finding, redact  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")

EXIT_OK = 0
EXIT_DIRTY = 4
EXIT_BLOCKED = 5

STATE = "docs/bot/state/"  # precheck 每輪改寫的快照，不算殘留
WHITELIST = re.compile(
    r"\.claude-plugin/marketplace\.json|README\.md|docs/agent-parity\.md|docs/bot/.+"
    r"|plugins/[^/]+/(?:README\.md|\.claude-plugin/plugin\.json)")
FORBIDDEN_DIRS = ("skills", "agents", "hooks")
TRAILER = "Harbor-Bot: autofix"
VERSION = re.compile(r"\d+\.\d+\.\d+(?:[-+][\w.]+)?")
NAME = re.compile(r"[A-Za-z0-9][\w.-]*")
CATALOG_HEADER = re.compile(r"\|\s*外掛\s*\|\s*skills\s*\|\s*agents\s*\|")
# 別人的 GIT_DIR 之類會讓 git 操作到另一個 repo
GIT_LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")


def git(repo: Path, *args: str, run=subprocess.run) -> str:
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION_VARS}
    result = run(["git", "--literal-pathspecs", *args], cwd=repo, env={**env, "GIT_TERMINAL_PROMPT": "0"},
                 capture_output=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(f"git {args[0]} exit {result.returncode}: {result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout.decode("utf-8")


def status(repo: Path, run=subprocess.run) -> list[tuple[str, str]]:
    """（狀態碼, 路徑）；改名的新舊路徑各一筆。"""
    fields = iter(git(repo, "status", "--porcelain", "-z", "--untracked-files=all", run=run).split("\0"))
    entries = []
    for field in filter(None, fields):
        code, path = field[:2], field[3:]
        entries.append((code, path))
        if "R" in code or "C" in code:
            entries.append((code, next(fields)))
    return entries


def read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")  # 不做換行轉換，寫回時 CRLF 原樣保留


def write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


# ---------- 版號 ----------

def _market_with_version(text: str, market: dict, index: int, version: str) -> str | None:
    """只換一個版號字串、保留原排版；換完解析結果必須恰好等於預期。"""
    old = market["plugins"][index].get("version")
    if not isinstance(old, str):
        return None
    expected = json.loads(json.dumps(market))
    expected["plugins"][index]["version"] = version
    for m in re.finditer(rf'("version"\s*:\s*"){re.escape(old)}"', text):
        candidate = f'{text[:m.start()]}{m.group(1)}{version}"{text[m.end():]}'
        if json.loads(candidate) == expected:
            return candidate
    return None


def fix_versions(repo: Path, skipped: list[str] | None = None) -> list[str]:
    """以 plugin.json 為準同步 marketplace.json 與根 README；CHANGELOG 最新條目不是該版號就跳過。"""
    skipped = [] if skipped is None else skipped
    market_path, readme_path = repo / ".claude-plugin" / "marketplace.json", repo / "README.md"
    market_text, readme = read(market_path), read(readme_path)
    market = json.loads(market_text)
    changed = set()
    for index, entry in enumerate(market["plugins"]):
        name = entry["name"]
        pdir = repo / entry["source"]
        try:
            version = json.loads(read(pdir / ".claude-plugin" / "plugin.json"))["version"]
            if not isinstance(version, str) or not VERSION.fullmatch(version):
                raise ValueError(f"版號格式不對：{version!r}")
        except (OSError, ValueError, KeyError, TypeError) as e:
            skipped.append(f"{name}: 讀不到 plugin.json 的版號（{e}）")
            continue
        row = re.search(rf"^\|\s*\[{re.escape(name)}\]\([^)]*\)\s*\|\s*([^|]+?)\s*\|", readme, re.M)
        if not row:
            skipped.append(f"{name}: README 版本表沒有這一列")
        stale_market = entry.get("version") != version
        stale_readme = bool(row) and row.group(1) != version
        if not stale_market and not stale_readme:
            continue
        log = pdir / "CHANGELOG.md"
        top = re.search(r"^## \[([^\]]+)\] - \d{4}-\d{2}-\d{2}", read(log), re.M) if log.is_file() else None
        if not top or top.group(1) != version:
            skipped.append(f"{name}: CHANGELOG 最新條目不是 {version}，版號不同步")
            continue
        if stale_market:
            updated = _market_with_version(market_text, market, index, version)
            if updated is None:
                skipped.append(f"{name}: marketplace.json 的版本欄改不動")
            else:
                market_text = updated
                market = json.loads(updated)
                changed.add(market_path)
        if stale_readme:
            readme = readme[:row.start(1)] + version + readme[row.end(1):]
            changed.add(readme_path)
    if market_path in changed:
        write(market_path, market_text)
    if readme_path in changed:
        write(readme_path, readme)
    return sorted(p.relative_to(repo).as_posix() for p in changed)


# ---------- README 清單 ----------

def _cell(old: str, names: list[str]) -> str:
    if not names:
        return old
    body = old.strip()
    body = "" if body in ("", "—", "-") else f"{body} "
    return f" {body}{' '.join(f'`{n}`' for n in names)} "


def _insert_row(text: str, row: str) -> str | None:
    """接在「skills 與 agents」表的最後一列之後；找不到表頭回 None。"""
    lines = text.splitlines(keepends=True)
    end = next((i for i, line in enumerate(lines) if CATALOG_HEADER.match(line)), None)
    if end is None:
        return None
    while end + 1 < len(lines) and lines[end + 1].startswith("|"):
        end += 1
    eol = "\r\n" if "\r\n" in text else "\n"
    if not lines[end].endswith("\n"):
        lines[end] += eol
    lines.insert(end + 1, row + eol)
    return "".join(lines)


def fix_readme_lists(repo: Path, skipped: list[str] | None = None) -> list[str]:
    """只補漏列；該列有多列的名稱（可能是改名）就整列不動。"""
    skipped = [] if skipped is None else skipped
    readme_path = repo / "README.md"
    original = readme = read(readme_path)
    for entry in json.loads(read(repo / ".claude-plugin" / "marketplace.json"))["plugins"]:
        name = entry["name"]
        pdir = repo / entry["source"]
        # 只列得進 git 的東西：沒有 SKILL.md 的空目錄列了，CI 上會變成「不存在」
        addable = (sorted(p.parent.name for p in pdir.glob("skills/*/SKILL.md")),
                   sorted(p.stem for p in pdir.glob("agents/*.md")))
        actual = ({p.name for p in pdir.glob("skills/*") if p.is_dir()}, set(addable[1]))
        if not NAME.fullmatch(name) or not all(NAME.fullmatch(n) for names in addable for n in names):
            skipped.append(f"{name}: 名稱含非預期字元，清單不動")
            continue
        row = re.search(rf"^\|\s*{re.escape(name)}\s*\|([^|]*)\|([^|]*)\|", readme, re.M)
        if not row:
            new_row = f"| {name} |{_cell(' — ', addable[0])}|{_cell(' — ', addable[1])}|"
            inserted = _insert_row(readme, new_row) if pdir.is_dir() else None
            if inserted is None:
                skipped.append(f"{name}: 找不到「skills 與 agents」表或 plugin 目錄，沒補列")
            else:
                readme = inserted
            continue
        if "\n" in row.group(0):
            skipped.append(f"{name}: 清單列格式讀不懂")
            continue
        listed = [set(re.findall(r"`([^`]+)`", row.group(i))) for i in (1, 2)]
        if listed[0] - actual[0] or listed[1] - actual[1]:
            skipped.append(f"{name}: 清單列了不存在的名稱，整列不動")
            continue
        for i in (2, 1):  # 先改後面那格，前面的位置才不會跑掉
            missing = [n for n in addable[i - 1] if n not in listed[i - 1]]
            readme = readme[:row.start(i)] + _cell(row.group(i), missing) + readme[row.end(i):]
    if readme == original:
        return []
    write(readme_path, readme)
    return ["README.md"]


# ---------- 引用 ----------

def _renames(repo: Path) -> dict[str, set[str]]:
    out = git(repo, "log", "--diff-filter=R", "-M", "--name-status", "--format=", "-z")
    fields = iter(out.split("\0"))
    renames: dict[str, set[str]] = {}
    for field in fields:
        if re.fullmatch(r"R\d+", field.strip()):
            old = next(fields)
            renames.setdefault(old, set()).add(next(fields))
    return renames


def _follow(repo: Path, path: str, renames: dict[str, set[str]]) -> str | None:
    """沿改名鏈找現存的檔；任何一步有分岔、斷掉或繞圈都回 None。"""
    seen = set()
    while path not in seen and len(renames.get(path, ())) == 1:
        seen.add(path)
        path = next(iter(renames[path]))
        if (repo / path).is_file():
            return path
    return None


def _renamed_token(repo: Path, token: str, f: Path, renames: dict[str, set[str]]) -> str | None:
    pdir = f.parent  # 只處理 plugin 的 README
    if not token.endswith(validate.REF_EXT) or not any(f"{d}/" in token for d in validate.REF_DIRS):
        return None
    if validate.PLACEHOLDER_STEM.match(Path(token).stem) or Path(token).name in validate.KNOWN_MISSING.get(pdir.name, set()):
        return None
    cands = validate.resolve_ref(token, f, pdir)
    if cands is None or any(c.exists() for c in cands):
        return None
    olds = {Path(os.path.relpath(os.path.normpath(c), repo)).as_posix() for c in cands}
    targets = {_follow(repo, old, renames) for old in olds if old in renames}
    if len(targets) != 1 or None in targets:
        return None
    rel = Path(os.path.relpath(repo / targets.pop(), pdir)).as_posix()
    prefix = "${CLAUDE_PLUGIN_ROOT}/" if token.startswith("${CLAUDE_PLUGIN_ROOT}/") else ""
    if rel.startswith("..") and not token.startswith("../"):
        return None
    return prefix + rel


def fix_broken_refs(repo: Path) -> list[str]:
    """只改白名單內、validate 會檢查的檔（plugin README）；改名對應不唯一就不動。"""
    repo = repo.resolve()
    renames = _renames(repo)
    changed = []
    for f in sorted(repo.glob("plugins/*/README.md")):
        def replace(m, f=f):
            token = m.group(0).rstrip(".,;:")
            new = _renamed_token(repo, token, f, renames)
            return m.group(0) if new is None else new + m.group(0)[len(token):]

        text = read(f)
        updated = validate.TOKEN.sub(replace, text)
        if updated != text:
            write(f, updated)
            changed.append(f.relative_to(repo).as_posix())
    return changed


# ---------- 關卡 ----------

def _allowed(path: str) -> bool:
    parts = path.split("/")
    return (bool(WHITELIST.fullmatch(path)) and "\\" not in path and not {".", ".."} & set(parts)
            and not set(FORBIDDEN_DIRS) & set(parts[:-1]))


def gate(repo: Path, changed: list[str], run=subprocess.run) -> tuple[bool, str]:
    outside = [p for p in changed if not _allowed(p)]
    if outside:
        return False, f"白名單以外的路徑：{', '.join(outside)}"
    result = run([sys.executable, str(repo / "scripts" / "ci" / "validate.py")], cwd=repo,
                 env={**os.environ, "PYTHONUTF8": "1"}, capture_output=True, text=True,
                 encoding="utf-8", errors="replace")
    if result.returncode != 0:
        output = result.stdout.strip() or result.stderr.strip()
        return False, "validate.py 沒過：\n" + "\n".join(output.splitlines()[-20:])
    return True, "通過"


# ---------- 主流程 ----------

def scrub(text: str, roots: set[str]) -> str:
    """輸出會進公開報告：repo 路徑換成 <repo>（正反斜線、repr 的雙反斜線都算），再走 redact。
    redact 只認家目錄，repo 放在別處要靠這裡。"""
    for root in sorted(roots, key=len, reverse=True):
        pattern = r"[\\/]+".join(map(re.escape, re.split(r"[\\/]+", root)))
        text = re.sub(pattern + r"(?![\w-])", "<repo>", text, flags=re.IGNORECASE)
    return redact(text)


def _report(kind: str, reason: str, roots: set[str]) -> None:
    print(json.dumps(finding(kind, "high", scrub(reason, roots)), ensure_ascii=False))


def _rollback(repo: Path, start: str, run) -> None:
    """開工時除了 state 是乾淨的，所以 state 以外的已追蹤變動都是本輪改的。還原不完就丟例外。"""
    head = git(repo, "rev-parse", "HEAD", run=run).strip()
    if head != start and git(repo, "rev-parse", "HEAD^", run=run).strip() != start:
        raise RuntimeError(f"HEAD 不是本輪的 commit，不 reset；起點是 {start}")
    git(repo, "reset", "-q", "--mixed", start, run=run)
    ours = [p for code, p in status(repo, run) if code != "??" and not p.startswith(STATE)]
    if ours:
        git(repo, "restore", "--", *ours, run=run)
    if left := [p for _, p in status(repo, run) if not p.startswith(STATE)]:
        raise RuntimeError(f"還原後仍有殘留：{', '.join(left)}")


def _push(repo: Path, start: str, changed: list[str], run) -> None:
    """commit 並推上 main；任何一步對不上就丟例外，由呼叫端還原。"""
    remote = git(repo, "ls-remote", "origin", "refs/heads/main", run=run).split()
    if not remote or remote[0] != start:
        raise RuntimeError("HEAD 與遠端 main 不一致（落後，或有沒推上去的 commit），不推")
    for path in changed:
        git(repo, "add", "--", path, run=run)
    staged = git(repo, "diff", "--cached", "--name-only", "--no-renames", "-z", run=run)
    if set(filter(None, staged.split("\0"))) != set(changed):
        raise RuntimeError("暫存區內容與過關的清單不一致")
    tree = git(repo, "write-tree", run=run).strip()
    fixed = [p for p in changed if not p.startswith(STATE)]
    more = f" 等 {len(fixed)} 個檔" if len(fixed) > 3 else ""
    git(repo, "commit", "-q", "-m", f"fix(bot): 機械性小修 {', '.join(fixed[:3])}{more}", "-m", TRAILER, run=run)
    parent = git(repo, "rev-parse", "HEAD^", run=run).strip()
    if parent != start or git(repo, "rev-parse", "HEAD^{tree}", run=run).strip() != tree:
        raise RuntimeError("commit 內容被 hook 改過，不推")
    git(repo, "push", "origin", "HEAD:main", run=run)


def main(argv: list[str], run=subprocess.run) -> int:
    parser = argparse.ArgumentParser(description="harbor-bot 機械性小修")
    parser.add_argument("--findings", required=True, type=Path)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--push", action="store_true")
    args = parser.parse_args(argv)
    repo = args.repo.resolve()

    dirty = [p for _, p in status(repo, run) if not p.startswith(STATE)]
    if git(repo, "rev-parse", "--show-prefix", run=run).strip():
        dirty.append("（--repo 不是 worktree 根目錄）")
    if dirty:
        _report("autofix-dirty", f"worktree 有未提交的殘留，不動手：{', '.join(dirty)}", {str(repo)})
        return EXIT_DIRTY
    findings = json.loads(args.findings.read_text(encoding="utf-8"))["findings"]
    if not any(f.get("autofix") is True for f in findings):
        print("沒有可自動修的 finding")
        return EXIT_OK

    start = git(repo, "rev-parse", "HEAD", run=run).strip()
    # linked worktree 的 git 錯誤訊息會帶主 checkout 的路徑
    common = (repo / git(repo, "rev-parse", "--git-common-dir", run=run).strip()).resolve()
    roots = {str(args.repo.absolute()), str(repo), str(common.parent if common.name == ".git" else common)}
    skipped: list[str] = []
    try:
        fix_versions(repo, skipped)
        fix_readme_lists(repo, skipped)
        fix_broken_refs(repo)
        changed = [p for _, p in status(repo, run)]
        ok, reason = gate(repo, changed, run=run)
        if ok:
            if all(p.startswith(STATE) for p in changed):
                print(scrub("\n".join(["沒有要改的檔", *skipped]), roots))
                return EXIT_OK
            if args.push:
                _push(repo, start, changed, run)
            done = "已推上 main" if args.push else "已修改（未 push）"
            print(scrub("\n".join([f"{done}：{', '.join(changed)}", *skipped]), roots))
            return EXIT_OK
    except Exception as e:
        print(scrub(traceback.format_exc(), roots), file=sys.stderr, end="")
        reason = f"autofix 中斷：{e}"
    try:
        _rollback(repo, start, run)
    except Exception as e:
        print(scrub(traceback.format_exc(), roots), file=sys.stderr, end="")
        reason += f"\n還原未完成，需人工處理：{e}"
    _report("autofix-blocked", "\n".join([reason, *skipped]), roots)
    return EXIT_BLOCKED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
