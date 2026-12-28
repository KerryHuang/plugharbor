#!/usr/bin/env python3
"""marketplace 內容驗證：CI 與 pre-commit 共用。只用標準函式庫。

檢查項目：
  1. 版號一致：plugin.json ＝ marketplace.json ＝ 根 README 版本欄 ＝ CHANGELOG 最新條目；plugin 不得宣告 dependencies
  2. frontmatter：skill／agent 必有 name、description；description 不得用 `|` 區塊
  3. 交互引用：references／templates／scripts／agents 路徑與 `<plugin>:<skill>` 指向實際存在
  4. README 清單：根 README「skills 與 agents」表與實際目錄一致
  5. 名稱衝突：skill、agent 名稱跨 plugin 不得重複（pi／Codex 是扁平命名）
  6. 外洩掃描：個人路徑、非範例 email、CGNAT（Tailscale）IP；
     另讀本機黑名單逐行比對（$LEAK_DENYLIST、~/.config/plugharbor/leak-denylist、
     repo 根目錄 `.leak-denylist`、主 checkout 依序取第一個存在的；皆不進版控），
     commit 作者與提交者身分（name／email）也比對同一份黑名單
  7. 相依宣告：SKILL.md 固定句型 ⇔ deps.json；所有 skill 的腳本用到的套件／CLI 都有宣告
     （deps.json 或延後宣告檔 `<用途>-deps.json`）

用法：python3 scripts/ci/validate.py
"""
from __future__ import annotations

import ast
import importlib.util
import itertools
import json
import os
import re
import subprocess
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGINS = ROOT / "plugins"
TEXT_EXT = {".md", ".py", ".sh", ".js", ".css", ".json", ".yml", ".yaml", ".txt"}
REF_DIRS = ("references", "templates", "scripts", "agents")
REF_EXT = (".md", ".py", ".sh", ".js", ".css", ".docx", ".json")
# plugin 內的 docs/ 是設計決策紀錄，保留當時的名稱，不檢查 skill 引用
REF_EXEMPT_DIRS = ("docs",)
PLACEHOLDER_STEM = re.compile(r"^(x+|foo|bar|example|sample)$", re.I)
# 已知且已在文件中說明的缺檔：{plugin 目錄: {檔名}}，每筆要附理由
KNOWN_MISSING = {
    # reviewer agent 內文的 YAML 範例路徑（示意用，不是真檔）
    "governance": {"checklist.md", "my-agent.md"},
}

errors: list[str] = []


def err(path: Path | str, msg: str) -> None:
    rel = path.relative_to(ROOT) if isinstance(path, Path) else path
    errors.append(f"{rel}: {msg}")


def text_files(base: Path):
    for f in sorted(base.rglob("*")):
        # .claude/worktrees/ 是其他 worktree 的整份副本（含 gitignore 的 .private、.superpowers），不屬本 checkout
        if f.relative_to(ROOT).parts[:2] == (".claude", "worktrees"):
            continue
        if f.is_file() and f.suffix in TEXT_EXT and ".git" not in f.parts and "__pycache__" not in f.parts:
            yield f


def frontmatter(f: Path) -> dict[str, str] | None:
    lines = f.read_text(encoding="utf-8").split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    fm = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fm
        m = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip()
    return None


# ---------- 1. 版號一致 ----------

def check_versions(market: dict, readme: str) -> None:
    for entry in market["plugins"]:
        name, ver = entry["name"], entry.get("version")
        pdir = ROOT / entry["source"]
        pj = pdir / ".claude-plugin" / "plugin.json"
        if not pj.exists():
            err(".claude-plugin/marketplace.json", f"{name} 的 source 找不到 plugin.json（核對 source 路徑，或補 .claude-plugin/plugin.json）")
            continue
        pdata = json.loads(pj.read_text(encoding="utf-8"))
        pver = pdata.get("version")
        if pdata.get("dependencies") or entry.get("dependencies"):
            err(pj, "不得宣告 dependencies：每個 plugin 要能單獨安裝使用，跨 plugin 叫用改成可選並寫退路")
        if pver != ver:
            err(pj, f"version {pver} ≠ marketplace.json 的 {ver}（用 release-plugin skill 同步 plugin.json、marketplace.json、README 三處）")
        row = re.search(rf"^\|\s*\[{re.escape(name)}\]\([^)]*\)\s*\|\s*([^|]+?)\s*\|", readme, re.M)
        if not row:
            err("README.md", f"版本表缺 {name}（根 README 版本表補一列 `| [name](路徑) | 版本 |`）")
        elif row.group(1) != pver:
            err("README.md", f"{name} 版本欄 {row.group(1)} ≠ plugin.json 的 {pver}（用 release-plugin skill 同步 plugin.json、marketplace.json、README 三處）")
        cl = pdir / "CHANGELOG.md"
        if not cl.exists():
            err(pdir, "缺 CHANGELOG.md（新建，最上方寫 `## [x.y.z] - yyyy-mm-dd` 對應目前版號）")
            continue
        top = re.search(r"^## \[([^\]]+)\] - \d{4}-\d{2}-\d{2}", cl.read_text(encoding="utf-8"), re.M)
        if not top:
            err(cl, "找不到 `## [x.y.z] - yyyy-mm-dd` 格式的條目（最上方補一條，版號等於 plugin.json）")
        elif top.group(1) != pver:
            err(cl, f"最新條目 {top.group(1)} ≠ plugin.json 的 {pver}（升版要同步補 CHANGELOG）")


# ---------- 2. frontmatter ----------

def triggers_error(raw: str) -> str | None:
    """SKILL.md 的 `triggers`：單行 JSON 字串陣列、每項至少 4 字（governance 的 disabled-skills.py 比對用）。"""
    try:
        value = json.loads(raw)
    except ValueError:
        return "triggers 須是單行 JSON 陣列，如 `triggers: [\"開始錄音\"]`"
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        return "triggers 須是字串陣列"
    short = [t for t in value if len(t.strip()) < 4]
    if short:
        return f"triggers 每項至少 4 字（太短易誤觸）：{short}"
    return None


def check_frontmatter(pdir: Path) -> None:
    targets = [(f, "skill") for f in sorted(pdir.glob("skills/*/SKILL.md"))]
    targets += [(f, "agent") for f in sorted(pdir.glob("agents/*.md"))]
    for d in sorted(p for p in pdir.glob("skills/*") if p.is_dir()):
        if not (d / "SKILL.md").exists():
            err(d, "skill 目錄缺 SKILL.md（補上，或刪掉這個空目錄）")
    for f, kind in targets:
        fm = frontmatter(f)
        if fm is None:
            err(f, "缺 frontmatter（檔首加 `---` 包住的 `name`、`description`）")
            continue
        for key in ("name", "description"):
            if not fm.get(key):
                err(f, f"frontmatter 缺 `{key}`（name 要等於目錄／檔名）")
        if fm.get("description", "").startswith("|"):
            err(f, "description 不得用 `|` 區塊（會保留換行、破壞清單呈現），改用 `>-` 或單行")
        if kind == "skill" and fm.get("triggers") and (msg := triggers_error(fm["triggers"])):
            err(f, msg)
        if kind == "skill" and len(f.read_text(encoding="utf-8").splitlines()) > 300:
            err(f, "SKILL.md 超過 300 行，實作邏輯移到 references/ 或 scripts/")
        expect = f.parent.name if kind == "skill" else f.stem
        if fm.get("name") and fm["name"] != expect:
            err(f, f"name `{fm['name']}` 與檔名／目錄名 `{expect}` 不一致（改 name；要改目錄名就同步 README 表與所有引用）")


def check_name_collisions(pdirs: list[Path]) -> None:
    # Claude Code 以 <plugin>:<name> 區分，但 pi 的 skills 與 ~/.codex/agents/ 是扁平命名，同名會互蓋
    for kind, pattern in (("skill", "skills/*/SKILL.md"), ("agent", "agents/*.md")):
        seen: dict[str, Path] = {}
        for pdir in pdirs:
            for f in sorted(pdir.glob(pattern)):
                name = f.parent.name if kind == "skill" else f.stem
                if name in seen:
                    err(f, f"{kind} 名稱 `{name}` 與 {seen[name].relative_to(ROOT)} 重複（扁平命名的 CLI 會互蓋；改名其中一個）")
                else:
                    seen[name] = f


# ---------- 3. 交互引用 ----------

TOKEN = re.compile(r"[^\s`'\"()\[\]<>|，。、；：「」（）]+")


def resolve_ref(token: str, f: Path, pdir: Path) -> list[Path] | None:
    """回傳候選路徑；不是本 plugin 的引用（或是佔位）回 None。"""
    if any(c in token for c in "{}*<>$") and not token.startswith(("${CLAUDE_PLUGIN_ROOT}/", "${CLAUDE_SKILL_DIR}/")):
        return None
    skill_dir = next((a for a in f.parents if a.parent.name == "skills"), None)
    if token.startswith("${CLAUDE_PLUGIN_ROOT}/"):
        return [pdir / token.split("/", 1)[1]]
    if token.startswith("${CLAUDE_SKILL_DIR}/"):
        return [skill_dir / token.split("/", 1)[1]] if skill_dir else None
    if token.startswith("../"):
        return [(f.parent / token).resolve()]
    if token.startswith(REF_DIRS) or token.startswith("skills/"):
        cands = [pdir / token, f.parent / token]
        if skill_dir:
            cands.append(skill_dir / token)
        return cands
    return None


def check_refs(pdir: Path, all_plugins: dict[str, set[str]]) -> None:
    prefix_re = re.compile(rf"(?<![\w/-])({'|'.join(map(re.escape, all_plugins))}):([a-z][a-z0-9-]*)")
    for f in text_files(pdir):
        rel_parts = f.relative_to(pdir).parts
        # CHANGELOG 是歷史紀錄，會提到已搬走或刪除的檔案與 skill
        if rel_parts[0] in REF_EXEMPT_DIRS or f.name == "CHANGELOG.md":
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for token in TOKEN.findall(text):
            token = token.rstrip(".,;:")
            if not token.endswith(REF_EXT) or not any(f"{d}/" in token for d in REF_DIRS):
                continue
            if PLACEHOLDER_STEM.match(Path(token).stem):
                continue
            cands = resolve_ref(token, f, pdir)
            if Path(token).name in KNOWN_MISSING.get(pdir.name, set()):
                continue
            if cands is not None and not any(c.exists() for c in cands):
                err(f, f"引用不存在：{token}（修正路徑或補檔；範例檔名用 example／foo 這類佔位名）")
        for m in prefix_re.finditer(text):
            plugin, target = m.groups()
            if target not in all_plugins[plugin]:
                err(f, f"引用不存在的 skill／agent：{plugin}:{target}（改成現有名稱；對方改名或刪除就同步改這裡）")


# ---------- 4. README 清單 ----------

def check_catalog(market: dict, readme: str) -> None:
    for entry in market["plugins"]:
        name = entry["name"]
        pdir = ROOT / entry["source"]
        row = re.search(rf"^\|\s*{re.escape(name)}\s*\|([^|]*)\|([^|]*)\|", readme, re.M)
        if not row:
            err("README.md", f"「skills 與 agents」表缺 {name}（根 README 該表補一列）")
            continue
        listed_s = set(re.findall(r"`([^`]+)`", row.group(1)))
        listed_a = set(re.findall(r"`([^`]+)`", row.group(2)))
        actual_s = {p.name for p in pdir.glob("skills/*") if p.is_dir()}
        actual_a = {p.stem for p in pdir.glob("agents/*.md")}
        for kind, listed, actual in (("skill", listed_s, actual_s), ("agent", listed_a, actual_a)):
            if missing := sorted(actual - listed):
                err("README.md", f"{name} 表格漏列 {kind}：{', '.join(missing)}（補進根 README 表與該 plugin 的 README）")
            if extra := sorted(listed - actual):
                err("README.md", f"{name} 表格列了不存在的 {kind}：{', '.join(extra)}（從根 README 表與該 plugin 的 README 移除）")


# ---------- 5. 外洩掃描 ----------

PLACEHOLDER_USERS = {"example", "user", "username", "you", "yourname", "your-username", "me", "john doe", "<user>"}
PERSONAL_PATH = re.compile(r"(?:/Users/|/home/|C:(?:\\\\|\\)Users(?:\\\\|\\))([A-Za-z][\w. -]*?)(?=[\\/\"'`]|$)", re.M)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
EMAIL_OK = re.compile(r"(@example\.(com|org|net)|@[\w.-]+\.test$|^noreply@|@users\.noreply\.github\.com$|@anthropic\.com$|^git@)", re.I)
CGNAT_IP = re.compile(r"\b100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b")


def main_checkout() -> Path | None:
    """在 linked worktree 裡回傳主 checkout 的根（.git 是檔案：gitdir: <主>/.git/worktrees/<名>）。"""
    git = ROOT / ".git"
    if not git.is_file():
        return None
    m = re.match(r"gitdir:\s*(.+)", git.read_text(encoding="utf-8").strip())
    return Path(m.group(1)).resolve().parents[2] if m else None


def denylist_candidates() -> list[Path]:
    """黑名單查找順序（取第一個存在的檔）：$LEAK_DENYLIST、家目錄、repo 根目錄、主 checkout 根目錄。"""
    cands = [Path(os.environ["LEAK_DENYLIST"])] if os.environ.get("LEAK_DENYLIST") else []
    cands += [Path.home() / ".config" / "plugharbor" / "leak-denylist", ROOT / ".leak-denylist"]
    if main := main_checkout():
        cands.append(main / ".leak-denylist")  # gitignore 的檔不會跟著開 worktree，最後退回主 checkout 那份
    return cands


def load_denylist() -> list[re.Pattern]:
    f = next((c for c in denylist_candidates() if c.is_file()), None)
    if f is None:
        return []
    pats = []
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            pats.append(re.compile(line[6:] if line.startswith("regex:") else re.escape(line), re.I))
    return pats


def check_leaks() -> None:
    deny = load_denylist()
    scan_roots = [ROOT / "plugins", ROOT / "README.md", ROOT / ".claude-plugin", ROOT / ".claude", ROOT / "scripts", ROOT / "setup", ROOT / "docs", ROOT / "AGENTS.md", ROOT / "LICENSE", ROOT / ".github"]
    files = []
    for r in scan_roots:
        files += [r] if r.is_file() else list(text_files(r)) if r.exists() else []
    for f in files:
        if f.name == ".leak-denylist":
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for lineno, line in enumerate(text.split("\n"), 1):
            for m in PERSONAL_PATH.finditer(line):
                if m.group(1).strip().lower() not in PLACEHOLDER_USERS:
                    err(f, f"L{lineno} 個人路徑：{m.group(0)}（改成 `~/` 或 /Users/example 這類佔位）")
            for m in EMAIL.finditer(line):
                if not EMAIL_OK.search(m.group(0)):
                    err(f, f"L{lineno} 非範例 email：{m.group(0)}（改成 @example.com）")
            if m := CGNAT_IP.search(line):
                err(f, f"L{lineno} 內網（CGNAT／Tailscale）IP：{m.group(0)}（改成 192.0.2.x 這類文件用位址或主機名佔位）")
            for p in deny:
                if m := p.search(line):
                    err(f, f"L{lineno} 命中本機黑名單：{m.group(0)}（改內容，絕不加白名單放行）")
    # 檔案掃不到 commit 身分：別台機器的 git 設定若是公司信箱，會直接公開在歷史裡
    for var in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        r = subprocess.run(["git", "var", var], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        ident = r.stdout.rsplit(" ", 2)[0] if r.returncode == 0 else ""
        for p in deny:
            if m := p.search(ident):
                err(var, f"commit 身分命中本機黑名單：{m.group(0)}（改 `git config user.email`）")


def expected_copy(text: str, copy_plugin: str, aliases: dict) -> str:
    """把 canonical 文字依改名對照轉成副本應有的內容。"""
    for orig, new in aliases.get(copy_plugin, {}).items():
        pat = re.compile(rf"(?<![\w-])(?:([a-z][a-z0-9-]*):)?{re.escape(orig)}(?![\w-])")
        text = pat.sub(lambda m: f"{copy_plugin}:{new}" if m.group(1) else new, text)
    return text


def _plugin_of(rel: str) -> str:
    return rel.split("/")[1]


def shared_copy_errors(root: Path, manifest: dict) -> list[str]:
    """每組第一個是 canonical，其餘是副本；副本須等於 expected_copy(canonical)。"""
    out = []
    aliases = manifest.get("aliases", {})
    for group in manifest["groups"]:
        canon_rel, copies = group[0], group[1:]
        canon = root / canon_rel
        if not canon.is_file():
            out.append(f"{canon_rel}: 缺 canonical（檔案搬家就改 scripts/ci/shared-copies.json 該組第一個路徑）")
            continue
        raw = canon.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        for copy_rel in copies:
            copy = root / copy_rel
            if not copy.is_file():
                out.append(f"{copy_rel}: 缺副本（從 canonical {canon_rel} 複製一份）")
                continue
            if text is None:
                want = raw
            else:
                want = expected_copy(text, _plugin_of(copy_rel), aliases).encode("utf-8")
            if copy.read_bytes() != want:
                out.append(f"{copy_rel}: 與 canonical {canon_rel} 不同步，請從 canonical 重新複製（改名對照見 scripts/ci/shared-copies.json）")
    return out


def check_shared_copies() -> None:
    manifest = json.loads((ROOT / "scripts" / "ci" / "shared-copies.json").read_text(encoding="utf-8"))
    for msg in shared_copy_errors(ROOT, manifest):
        errors.append(msg)


# ---------- 設定鍵歸屬 ----------

CONFIG_DOC = "plugins/lifecycle/references/config.md"
# 先抓出每一個 get 呼叫（含缺引數的），再判斷引數；只抓合法外形會讓空值漏過
CONFIG_GET = re.compile(r"""config\.py["']?[ \t]+get(?![\w-])[ \t]*""")
CONFIG_ARG = re.compile(r"""(["'])(.*?)\1|([^\s`"'；;，,。、：）)}|&#]*)""")
CONFIG_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)*")


def _config_key_problem(rest: str, keys: set[str]) -> str | None:
    """rest 是 `get` 之後到行尾的文字；沒問題回 None。"""
    if re.match(r"""["']?<[^<>]+>""", rest):  # 文件示意，如 <key>
        return None
    quoted, inner, bare = CONFIG_ARG.match(rest).groups()
    if quoted is None and rest[:1] in ('"', "'"):
        return "`config.py get` 的鍵引號沒有成對"
    key = inner if quoted else bare.rstrip(".")
    if not key:
        return "`config.py get` 沒給鍵（空字串或缺引數）"
    if not CONFIG_KEY.fullmatch(key):
        return f"`config.py get {key}` 的鍵格式不合"
    if key not in keys:
        return f"`config.py get {key}` 的鍵不在 {CONFIG_DOC} 的鍵表"
    return None


def config_key_errors(root: Path) -> list[str]:
    """skill／agent／reference 裡 `config.py get <key>` 用到的鍵都要出現在鍵表。"""
    doc = root / CONFIG_DOC
    section = re.search(r"^## 鍵$(.*?)(?=^## |\Z)", doc.read_text(encoding="utf-8"), re.M | re.S) if doc.is_file() else None
    keys = set(re.findall(r"^\|\s*`([^`]+)`\s*\|", section.group(1), re.M)) if section else set()
    if not keys:
        return [f"{CONFIG_DOC}: 解析不到鍵表（「## 鍵」節裡以 `鍵` 開頭的表格列）"]
    out = []
    for sub_dir in ("skills", "agents", "references"):
        for f in sorted(root.glob(f"plugins/*/{sub_dir}/**/*.md")):
            text = f.read_text(encoding="utf-8")
            for m in CONFIG_GET.finditer(text):  # 逐個呼叫取到行尾，同一行有多個呼叫也各驗一次
                end = text.find("\n", m.end())
                rest = text[m.end(): end if end != -1 else len(text)]
                problem = _config_key_problem(rest, keys)
                if problem:
                    out.append(f"{f.relative_to(root).as_posix()}: {problem}")
    return out


# ---------- 7. 相依宣告 ----------

PREFLIGHT = ("先跑 `python3 \"${CLAUDE_PLUGIN_ROOT}/scripts/ensure-deps.py\" <skill>`，"
             "單獨一次呼叫：不串接其他指令、不與其他工具並行，"
             "看到 exit code 照 `${CLAUDE_PLUGIN_ROOT}/references/deps-preflight.md` 處置後才繼續。")
CLI_WHITELIST = {
    "python", "python3", "node", "git", "bash", "sh", "curl",
    "ps", "tasklist", "taskkill", "say", "system_profiler",  # 作業系統內建，裝不了也不必裝
    "osascript",    # macOS 內建
    "powershell.exe",  # Windows 內建
    "cygpath",      # Git Bash／MSYS 附帶；只在那個環境裡用，別的平台沒有也不需要
}
# 同一個工具的其他執行檔名：宣告右邊那個就涵蓋左邊
CLI_ALIASES = {"google-chrome": "chrome", "chromium": "chrome", "libreoffice": "soffice"}
# 刻意不宣告的相依（逐檔逐名列，不做整類豁免）
UNDECLARED_OK = {
    ("plugins/transcribe/skills/transcribe/scripts/transcribe.py", "soundcard"),  # Windows 系統聲音，該路徑尚未開放
    # Linux 桌面通知：先 command -v 才發，沒有就不通知
    ("plugins/agent-ops/skills/handoff/scripts/self-rotate.sh", "notify-send"),
    ("plugins/agent-ops/skills/handoff/scripts/move-session.sh", "notify-send"),
    # Orca 隨 app 附的 CLI：只在 Orca 終端裡、command -v 找得到才走，否則照手動換新
    ("plugins/agent-ops/skills/handoff/scripts/self-rotate.sh", "orca"),
}
CLI_CALL = re.compile(
    r"""shutil\.which\(\s*["']([^"'\s]+)["']
    | \bcommand\s+-v\s+["']?([A-Za-z0-9_][\w.+-]*)
    | \bsubprocess\.(?:run|call|check_call|check_output|Popen)\(\s*\[\s*["']([^"']+)["']""", re.VERBOSE)
NODE_IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)["']([^"'\s]+)["']""")
PLUGIN_SCRIPT = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/scripts/([\w./-]*\w)")
SCAN_EXT = (".py", ".sh", ".js", ".mjs")
# 固定句型引用的檢查器本身：它可選用的工具（uv）有自己的退路，不算 skill 相依
CHECKER = "ensure-deps.py"
_module_serial = itertools.count()
DEPS_HINT = {
    "python": '（kind python、tier auto，check 必須是 "import <name>"；kind、tier 見 references/deps-preflight.md）',
    "cli": '（kind cli、tier ask，check 例如 "<name> --version"；見 references/deps-preflight.md）',
    "node": '（kind node；Node 內建模組改寫成 "node:<name>" 即可，不必宣告；見 references/deps-preflight.md）',
}


def load_ensure_deps(root: Path):
    path = root / "plugins" / "agent-ops" / "scripts" / "ensure-deps.py"
    spec = importlib.util.spec_from_file_location(f"_validate_ensure_deps_{next(_module_serial)}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def preflight_line(skill: str) -> str:
    return PREFLIGHT.replace("<skill>", skill)


def _stdlib_fallback() -> set[str]:
    names = set(sys.builtin_module_names) | {"msvcrt", "winreg"}  # Windows 專屬，別的平台的 stdlib 目錄裡沒有
    lib = Path(sysconfig.get_paths()["stdlib"])
    for p in lib.iterdir():
        if p.suffix == ".py":
            names.add(p.stem)
        elif p.name != "site-packages" and (p / "__init__.py").is_file():
            names.add(p.name)
    for p in (lib / "lib-dynload").glob("*"):
        if p.suffix in (".so", ".pyd"):
            names.add(p.name.split(".")[0])
    return names


def stdlib_names() -> set[str]:
    names = getattr(sys, "stdlib_module_names", None)  # 3.10+
    return set(names) if names else _stdlib_fallback()


def _imported_modules(code: str) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            out.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            out.add(node.module.split(".")[0])
    return out


def py_imports(f: Path) -> set[str]:
    return _imported_modules(f.read_text(encoding="utf-8"))


def cli_calls(f: Path) -> set[str]:
    text = f.read_text(encoding="utf-8", errors="ignore")
    return {next(filter(None, m.groups())) for m in CLI_CALL.finditer(text)}


def node_imports(f: Path) -> set[str]:
    out = set()
    for spec in NODE_IMPORT.findall(f.read_text(encoding="utf-8", errors="ignore")):
        if spec.startswith(("node:", ".", "/")):
            continue
        parts = spec.split("/")
        out.add("/".join(parts[:2]) if spec.startswith("@") else parts[0])
    return out


def _is_test_script(scripts: Path, f: Path) -> bool:
    return (f.name.startswith("test_") and f.suffix == ".py") or f.name.endswith(".test.mjs") \
        or "tests" in f.relative_to(scripts).parts[:-1]


def _scanned_files(pdir: Path, skill_dir: Path) -> list[Path]:
    scripts = skill_dir / "scripts"
    files = [f for f in sorted(scripts.rglob("*")) if not _is_test_script(scripts, f)]
    for doc in [skill_dir / "SKILL.md", *sorted((skill_dir / "references").rglob("*"))]:
        if doc.is_file():
            for rel in PLUGIN_SCRIPT.findall(doc.read_text(encoding="utf-8", errors="ignore")):
                if rel != CHECKER:
                    files.append(pdir / "scripts" / rel)
    return [f for f in dict.fromkeys(files) if f.is_file() and f.suffix in SCAN_EXT]


def _is_utf8(f: Path) -> bool:
    try:
        f.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return True


DEFERRED_GLOB = "?*-deps.json"  # 延後宣告檔：skill 流程中途用到才檢查（命名見 references/deps-preflight.md）


def _mentions(f: Path, name: str) -> bool:
    """檔案內容有沒有提到這個完整檔名（my-video-deps.json 不算提到 video-deps.json）。"""
    return re.search(rf"(?<![\w-]){re.escape(name)}", f.read_text(encoding="utf-8", errors="ignore")) is not None


def _is_referenced(skill_dir: Path, name: str) -> bool:
    """SKILL.md、references/、scripts/（不含測試）裡有沒有人提到這個檔名。"""
    scripts = skill_dir / "scripts"
    docs = [skill_dir / "SKILL.md", *(skill_dir / "references").rglob("*")]
    docs += [f for f in scripts.rglob("*") if not _is_test_script(scripts, f) and not f.name.startswith("test_")]
    return any(f.is_file() and f.suffix in TEXT_EXT | set(SCAN_EXT) and _mentions(f, name) for f in docs)


def _is_sys_path(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "path" \
        and isinstance(node.value, ast.Name) and node.value.id == "sys"


def _sys_path_values(tree: ast.AST):
    """寫進 sys.path 的運算式：insert／append／extend、`+=`、索引或切片賦值。"""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in ("insert", "append", "extend") and _is_sys_path(node.func.value):
            yield from node.args[1 if node.func.attr == "insert" else 0:]
        elif isinstance(node, ast.AugAssign) and _is_sys_path(node.target):
            yield node.value
        elif isinstance(node, ast.Assign) \
                and any(isinstance(t, ast.Subscript) and _is_sys_path(t.value) for t in node.targets):
            yield node.value


def _path_segments(node: ast.AST, names: dict, seen: frozenset = frozenset()) -> list[str]:
    """運算式裡依序出現的路徑片段；變數追到同檔的賦值。"""
    if isinstance(node, ast.Constant):
        return [p for p in re.split(r"[/\\]", node.value) if p] if isinstance(node.value, str) else []
    if isinstance(node, ast.Name):
        return [s for v in names.get(node.id, []) if node.id not in seen
                for s in _path_segments(v, names, seen | {node.id})]
    return [s for child in ast.iter_child_nodes(node) for s in _path_segments(child, names, seen)]


def _sibling_modules(pdir: Path, code: str) -> dict[str, Path]:
    """這支腳本寫進 sys.path 的路徑指到同 plugin 哪些 skill 的 scripts/，回傳那裡可匯入的模組。"""
    tree = ast.parse(code)
    names: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.setdefault(target.id, []).append(node.value)
    pairs = set()
    for value in _sys_path_values(tree):
        segments = _path_segments(value, names)
        pairs.update(zip(segments, segments[1:]))
    return {f.stem: f for skill, sub in pairs if sub == "scripts"
            for f in sorted((pdir / "skills" / skill / "scripts").glob("*.py"))
            if not f.name.startswith("test_")}


def skill_dep_errors(pdir: Path, skill_dir: Path) -> list[str]:
    root = pdir.parents[1]
    where = skill_dir.relative_to(root).as_posix()
    skill_md = skill_dir / "SKILL.md"
    if skill_md.is_file() and not _is_utf8(skill_md):
        return [f"{where}: {skill_md.relative_to(root).as_posix()} 不是 UTF-8，無法檢查相依"]
    has_line = skill_md.is_file() and preflight_line(skill_dir.name) in skill_md.read_text(encoding="utf-8")
    decl_file = skill_dir / "deps.json"
    has_decl = decl_file.is_file()
    out = []
    if has_line and not has_decl:
        out.append(f"{where}: SKILL.md 有相依檢查句型但缺 {where}/deps.json（補宣告檔，或拿掉句型）")
    elif has_decl and not has_line:
        out.append(f"{where}: 有 deps.json 但 SKILL.md 缺固定句型，加上這一行：{preflight_line(skill_dir.name)}")

    items = []
    if has_decl:
        schema_errors = load_ensure_deps(root).schema_errors
        try:
            decl = json.loads(decl_file.read_text(encoding="utf-8"))
            bad = schema_errors(decl, pdir)
            if not bad and "include" in decl:
                shared = json.loads((pdir / "deps.json").read_text(encoding="utf-8"))
                bad = [f"plugin 層 deps.json：{m}" for m in schema_errors(shared, pdir, level="plugin")]
                if not bad:
                    items += [(i, f"{pdir.relative_to(root).as_posix()}/deps.json") for i in shared["deps"]]
        except ValueError as e:
            bad = [f"JSON 讀取失敗：{e}"]
        if bad:
            return out + [f"{where}/deps.json: {m}" for m in bad]
        items += [(i, f"{where}/deps.json") for i in decl["deps"]]

    deferred = []  # (檔名, 項目)：只豁免引用該檔名的腳本
    for extra in sorted(skill_dir.glob(DEFERRED_GLOB)):
        label = f"{where}/{extra.name}"
        try:
            decl = json.loads(extra.read_text(encoding="utf-8"))
            if isinstance(decl, dict) and "include" in decl:
                bad = ["延後宣告檔不支援 include（只有讀它的腳本會用，併不到 plugin 層）"]
            else:
                bad = load_ensure_deps(root).schema_errors(decl, pdir)
        except ValueError as e:
            bad = [f"JSON 讀取失敗：{e}"]
        if bad:
            return out + [f"{label}: {m}" for m in bad]
        if not _is_referenced(skill_dir, extra.name):
            out.append(f"{label}: SKILL.md、references/、scripts/ 都沒有引用這個檔（沒人讀就等於沒檢查）")
        deferred.append((extra.name, [(i, label) for i in decl["deps"]]))

    def declared_by(pairs) -> set:  # {(name, kind)}
        found = set()
        for item, source in pairs:
            if item["kind"] == "python":
                try:
                    found |= {(m, "python") for m in _imported_modules(item["check"])}
                except SyntaxError as e:
                    out.append(f"{source}: {item['name']} 的 check 不是合法的 Python：{e.msg}")
            else:
                found.add((item["name"], item["kind"]))
        return found

    declared = declared_by(items)
    deferred = [(name, declared_by(pairs)) for name, pairs in deferred]

    files = _scanned_files(pdir, skill_dir)
    local_dirs = {f.parent for f in files} | {skill_dir / "scripts", pdir / "scripts"}
    stdlib = stdlib_names()
    queue = [(f, False) for f in files]  # (檔案, 是否因跨 skill 匯入而納入)
    queued = set(files)
    for f, borrowed in queue:  # 迴圈中會追加被匯入的兄弟腳本
        rel = f.relative_to(root).as_posix()
        if not _is_utf8(f):
            out.append(f"{where}: {rel} 不是 UTF-8，無法檢查相依")
            continue
        allowed = declared.union(*(d for name, d in deferred if _mentions(f, name)))
        used = set()  # (name, kind)
        if f.suffix == ".py":
            try:
                imports = py_imports(f)
                siblings = _sibling_modules(pdir, f.read_text(encoding="utf-8"))
            except SyntaxError as e:
                out.append(f"{where}: {rel} 解析失敗（第 {e.lineno} 行：{e.msg}），無法檢查相依")
                imports, siblings = set(), {}
            # 兄弟腳本自己目錄的模組只對它本身算本地，不放寬匯入端
            dirs = local_dirs | ({f.parent} if borrowed else set())
            for m in sorted(imports - stdlib):
                own = [d / f"{m}.py" for d in dirs if (d / f"{m}.py").is_file()]
                if own or any((d / m).is_dir() for d in dirs):
                    target = f.parent / f"{m}.py" if borrowed else None
                else:
                    target = siblings.get(m)
                    if target is None and (m, "python") not in allowed:
                        used.add((m, "python"))
                if target and target.is_file() and target not in queued:
                    queued.add(target)
                    queue.append((target, True))
        elif f.suffix in (".js", ".mjs"):
            used |= {(m, "node") for m in node_imports(f) if (m, "node") not in allowed}
        used |= {(c, "cli") for c in cli_calls(f) - CLI_WHITELIST
                 if (c, "cli") not in allowed and (CLI_ALIASES.get(c), "cli") not in allowed}
        used = {(n, k) for n, k in used if (rel, n) not in UNDECLARED_OK}
        out += [f"{where}: {rel} 用到 {name} 未宣告：在 {skill_dir.name}/deps.json 加上 {name}"
                + DEPS_HINT[kind].replace("<name>", name) for name, kind in sorted(used)]
    return out


def check_deps(pdir: Path) -> None:
    for skill_dir in sorted(p for p in pdir.glob("skills/*") if p.is_dir()):
        errors.extend(skill_dep_errors(pdir, skill_dir))


def manual_skill_errors(root: Path) -> list[str]:
    """hook 的文字是寫給 agent 的：叫 agent 用名稱叫用「只能手動叫用」的 skill，Skill 工具會拒絕。

    起因：2026-12-21 rotation.py 要 agent「執行 agent-ops:handoff」，handoff 卻帶 disable-model-invocation，
    自我輪替整個失效（agent-ops 0.68.1）。
    """
    manual = set()
    for f in sorted(root.glob("plugins/*/skills/*/SKILL.md")):
        fm = frontmatter(f) or {}
        if fm.get("disable-model-invocation", "").lower() == "true":
            manual.add(f"{f.parts[-4]}:{f.parts[-2]}")
    out = []
    for f in sorted(root.glob("plugins/*/hooks/*.py")):
        text = f.read_text(encoding="utf-8")
        for ref in sorted(manual):
            if re.search(rf"(?<![\w:-]){re.escape(ref)}(?![\w-])", text):
                out.append(f"{f.relative_to(root).as_posix()}: hook 叫 agent 用 {ref}，但它設了 disable-model-invocation"
                           "（只能使用者手動叫用）：拿掉該旗標，或改寫成請使用者打 /指令")
    return out


SH_VAR_NONASCII = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]")


def sh_var_errors(root: Path) -> list[str]:
    """shell 腳本裡 `$VAR` 緊接全形字：macOS 的 bash 3.2 會把多位元組字元當變數名的一部分，set -u 下直接中止。

    起因：2026-12-21 move-session.sh 的 `$DST（` 在 macOS 報 unbound variable，Linux CI 測不到。
    """
    out = []
    for f in sorted(root.glob("**/*.sh")):
        if {".git", ".venv", ".tmp"} & set(f.parts) or f.relative_to(root).parts[:2] == (".claude", "worktrees"):
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            code = re.split(r"(?:^|\s)#", line, maxsplit=1)[0]   # 去掉註解（含行尾註解）
            if SH_VAR_NONASCII.search(code):
                out.append(f"{f.relative_to(root).as_posix()}:{n}: 變數後緊接非 ASCII 字元，改寫成 ${{VAR}}")
    return out


def main() -> int:
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    all_plugins = {}
    for entry in market["plugins"]:
        pdir = ROOT / entry["source"]
        all_plugins[entry["name"]] = {p.name for p in pdir.glob("skills/*") if p.is_dir()} | {
            p.stem for p in pdir.glob("agents/*.md")}

    check_versions(market, readme)
    check_catalog(market, readme)
    for entry in market["plugins"]:
        pdir = ROOT / entry["source"]
        check_frontmatter(pdir)
        check_refs(pdir, all_plugins)
        check_deps(pdir)
    check_name_collisions([ROOT / e["source"] for e in market["plugins"]])
    check_leaks()
    check_shared_copies()
    errors.extend(config_key_errors(ROOT))
    errors.extend(manual_skill_errors(ROOT))
    errors.extend(sh_var_errors(ROOT))

    if errors:
        uniq = list(dict.fromkeys(errors))
        print(f"✗ {len(uniq)} 個問題：")
        for e in uniq:
            print(f"  - {e}")
        return 1
    print(f"✓ {len(market['plugins'])} 個 plugin 驗證通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
