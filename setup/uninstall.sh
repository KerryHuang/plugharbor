#!/usr/bin/env bash
# user 層移除。Claude 檔案按對照表與內容判斷，adapter 副本與 Codex hook 按 manifest 核對。
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$REPO_DIR/setup/lib.sh"
TARGET="$HOME/.claude"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$TARGET/backups/plugharbor-uninstall-$STAMP"
# 含改名前的舊名：pull 後沒跑 install.sh 就解除安裝時，裝著的還是舊名
OLD_NAMES="$(ph_rename_pairs | awk '{print $1}')"
PLUGINS="$(ph_all_plugins; printf '%s\n' $OLD_NAMES)"
FAILS=0
run() {
  echo "RUN:  $*"
  if "$@"; then :; else echo "FAIL: $*"; FAILS=$((FAILS + 1)); fi
}

remove_if_same() {  # $1=repo 來源  $2=目標相對路徑
  local src="$1" dst="$TARGET/$2"
  if [ -f "$dst" ] && cmp -s "$src" "$dst"; then
    rm "$dst"; echo "移除: $2"
  elif [ -f "$dst" ]; then
    echo "保留: $2（內容與 repo 不同，可能被使用者修改）"
  fi
}

remove_dir_items() {  # $1=repo 來源目錄  $2=目標相對目錄
  local src="$1" rel="$2" f
  [ -d "$src" ] || return 0
  while IFS= read -r f; do
    remove_if_same "$src/$f" "$rel/$f"
  done < <(cd "$src" && find . -type f ! -name '*.pyc' ! -path './__pycache__/*' | sed 's|^\./||')
  while IFS= read -r f; do
    rmdir "$TARGET/$rel/$f" 2>/dev/null || true
  done < <(cd "$src" && find . -mindepth 1 -depth -type d | sed 's|^\./||')
  rmdir "$TARGET/$rel" 2>/dev/null || true
}

echo "移除 plugharbor ← ${HOME}（備份與使用者改過的檔案不動）"

# 先核對 Codex hook，歸屬不清就停在任何移除之前，避免留下找不到腳本的指令。
if [ -f "$HOME/.codex/hooks.json" ]; then
  if [ -z "$PY" ]; then echo "FAIL: 缺少 Python，無法核對 .codex/hooks.json，未移除"; exit 1; fi
  PYTHONUTF8=1 "$PY" - "$HOME" "$BACKUP" <<'PYEOF'
import hashlib, json, shutil, sys
from pathlib import Path

codex = Path(sys.argv[1]) / ".codex"
backup = Path(sys.argv[2]) / "codex"
path = codex / "hooks.json"
manifest = codex / "plugharbor-manifest.json"
if path.is_symlink() or manifest.is_symlink():
    sys.exit("FAIL: .codex/hooks.json 或安裝紀錄為 symlink，未移除")
state = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
records = state.get("codexHooks", {})
original = path.read_bytes()
data = json.loads(original.decode("utf-8"))
groups = data.get("hooks", {})
support = (codex / "support" / "plugharbor").as_posix() + "/"
references = [support, support.replace("'", "'\\''")]
references.extend(home + "/.codex/support/plugharbor/" for home in ("~", "$HOME", "${HOME}", "%USERPROFILE%"))
touched = False
conflicts = set()
for event, entries in list(groups.items()):
    matches = []
    for group in entries:
        meta = {k: v for k, v in group.items() if k != "hooks"}
        for handler in group["hooks"]:
            command = handler.get("command", "")
            if not any(root in command or root in command.replace("\\", "/") for root in references):
                continue
            if records.get(event) == dict(meta, handler=handler):
                matches.append((group, handler))
            else:
                conflicts.add(event)
    if len(matches) > 1:
        conflicts.add(event)
    elif matches:
        group, handler = matches[0]
        group["hooks"].remove(handler)
        if not group["hooks"]:
            entries.remove(group)
        if not entries:
            del groups[event]
        touched = True
if conflicts:
    sys.exit("FAIL: .codex/hooks.json " + "、".join(sorted(conflicts)) +
             " 缺少安裝紀錄、內容已變更或有重複項目。已保留設定和腳本，未執行移除。")
if touched and path.read_bytes() != original:
    sys.exit("FAIL: .codex/hooks.json 已變動，未移除")
if touched and data == {"hooks": {}} and state.get("createdHooksHash") == hashlib.sha256(original).hexdigest():
    path.unlink()
    print("移除: .codex/hooks.json（安裝時新建且未變更）")
elif touched:
    backup.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup / "hooks.json")
    with path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"移除: .codex/hooks.json 的 plugharbor 條目（原檔備份在 {backup}/hooks.json）")
PYEOF
fi

# ---------- 各 CLI 的 plugin ----------
if command -v claude >/dev/null 2>&1; then
  out="$(claude plugin list --json 2>/dev/null | tr -d '\r')" || out=""
  for p in $PLUGINS; do
    [ -z "$(printf '%s\n' "$out" | ph_claude_ver "$p")" ] || run claude plugin uninstall "$p@plugharbor" --scope user
  done
  out="$(claude plugin marketplace list --json 2>/dev/null | tr -d '\r')" || out=""
  if printf '%s\n' "$out" | ph_claude_has_marketplace; then run claude plugin marketplace remove plugharbor; fi
fi
if command -v codex >/dev/null 2>&1; then
  out="$(ph_codex_list)" || exit 1
  for p in $PLUGINS; do
    [ -z "$(printf '%s\n' "$out" | ph_codex_ver "$p")" ] || run codex plugin remove "$p@plugharbor"
  done
  # marketplace 移除舊名後 plugin list 就不列它，但 config.toml 的登記還在
  codex_cfg="${CODEX_HOME:-$HOME/.codex}/config.toml"
  for p in $OLD_NAMES; do
    if [ -z "$(printf '%s\n' "$out" | ph_codex_ver "$p")" ] && [ -f "$codex_cfg" ] && grep -qF "[plugins.\"$p@plugharbor\"]" "$codex_cfg"; then
      run codex plugin remove "$p@plugharbor"
    fi
  done
  if printf '%s\n' "$out" | ph_codex_has_marketplace; then run codex plugin marketplace remove plugharbor; fi
fi
if command -v agy >/dev/null 2>&1; then
  out="$(agy plugin list 2>/dev/null | tr -d '\r')" || out=""
  for p in $PLUGINS; do
    [ -z "$(printf '%s\n' "$out" | ph_agy_ver "$p")" ] || run agy plugin uninstall "$p"
  done
fi
if command -v herdr >/dev/null 2>&1; then
  out="$(herdr plugin list 2>/dev/null | tr -d '\r')" || out=""
  if printf '%s\n' "$out" | grep '^- plugharbor\.sidebar ' >/dev/null; then run herdr plugin unlink plugharbor.sidebar; fi
fi

# ---------- ~/.claude 的檔案 ----------
while IFS='|' read -r from to kind; do
  [ -n "$from" ] || continue
  if [ "$kind" = "dir" ]; then remove_dir_items "$REPO_DIR/$from" "$to"; else remove_if_same "$REPO_DIR/$from" "$to"; fi
done <<< "$PH_HOME_ENTRIES
$PH_ENTRIES"
if [ -f "$PH_HOME_MARKER" ]; then rm "$PH_HOME_MARKER"; echo "移除: ${PH_HOME_MARKER}"; rmdir "$(dirname "$PH_HOME_MARKER")" 2>/dev/null || true; fi
rmdir "$TARGET/hooks" 2>/dev/null || true

if [ -z "$PY" ]; then
  echo "WARN: 找不到能執行的 python，settings.json 的 herdr-parent-tag hook、adapter 副本、pi packages 未清理"
  [ "$FAILS" -eq 0 ] || exit 1
  exit 0
fi

# ---------- settings.json：hook 檔已移除就拿掉指向它的條目（PreToolUse 跑到不存在的腳本會擋下 Bash） ----------
if [ ! -e "$TARGET/hooks/herdr-parent-tag.py" ] && [ -f "$TARGET/settings.json" ]; then
  PYTHONUTF8=1 "$PY" - "$TARGET/settings.json" "$BACKUP" <<'PYEOF' || FAILS=$((FAILS + 1))
import json, os, re, shutil, sys
path, backup = sys.argv[1], sys.argv[2]
HOME = os.path.expanduser("~")
OURS = re.compile(r"(?:~|\$HOME|\$\{HOME\}|" + re.escape(HOME) + r"|" + re.escape(HOME.replace("\\", "/")) + r")"
                  r"[/\\]+\.claude[/\\]+hooks[/\\]+herdr-parent-tag\.py(?![\w.])")
try:
    cur = json.load(open(path, encoding="utf-8"))
except ValueError as e:
    print(f"FAIL: settings.json 不是合法 JSON，未清理：{e}"); sys.exit(1)
hooks = cur.get("hooks") if isinstance(cur.get("hooks"), dict) else {}
mine = lambda h: isinstance(h, dict) and bool(OURS.search(h.get("command") or ""))
touched = False
for event in list(hooks):
    groups = hooks[event] if isinstance(hooks[event], list) else []
    new, here = [], False
    for g in groups:
        hs = g.get("hooks", []) if isinstance(g, dict) else []
        left = [h for h in hs if not mine(h)]
        if len(left) == len(hs):
            new.append(g)
        else:
            here = True
            if left:
                new.append(dict(g, hooks=left))
    touched = touched or here
    if here:
        if new:
            hooks[event] = new
        else:
            del hooks[event]
if touched:
    os.makedirs(backup, exist_ok=True)
    shutil.copy2(path, os.path.join(backup, "settings.json"))
    open(path, "w", encoding="utf-8", newline="\n").write(json.dumps(cur, ensure_ascii=False, indent=2) + "\n")
    print(f"移除: settings.json 的 herdr-parent-tag hook（原檔備份在 {backup}/settings.json）")
PYEOF
fi

# ---------- adapter 副本（~/.codex/plugharbor-manifest.json） ----------
PYTHONUTF8=1 "$PY" - "$HOME" <<'PYEOF' || FAILS=$((FAILS + 1))
import hashlib, json, os, sys
home = sys.argv[1]
mpath = os.path.join(home, ".codex", "plugharbor-manifest.json")
if os.path.exists(mpath):
    state = json.load(open(mpath, encoding="utf-8"))
    for rel, digest in (state.get("files") or {}).items():
        target = os.path.join(home, *rel.split("/"))
        if not os.path.isfile(target):
            continue
        if hashlib.sha256(open(target, "rb").read()).hexdigest() != digest:
            print(f"保留: {rel}（內容已被修改）"); continue
        os.remove(target); print(f"移除: {rel}")
        d = os.path.dirname(target)
        while os.path.normpath(d) != os.path.normpath(home) and d.startswith(home):
            try: os.rmdir(d)
            except OSError: break
            d = os.path.dirname(d)
    os.remove(mpath); print("移除: .codex/plugharbor-manifest.json")
PYEOF

# ---------- pi packages 裡指向 plugharbor plugin 的項目 ----------
PI_SETTINGS="$HOME/.pi/agent/settings.json"
if [ -f "$PI_SETTINGS" ]; then
  for p in $PLUGINS; do ph_native_path "$REPO_DIR/plugins/$p"; done | PYTHONUTF8=1 "$PY" -c '
import json, os, shutil, sys
path, backup = sys.argv[1], sys.argv[2]; start = os.path.dirname(path)
cur = json.load(open(path, encoding="utf-8"))
def norm(x): return os.path.normcase(os.path.normpath(x))
ours = {norm(l.strip()) for l in sys.stdin if l.strip()}
pkgs = cur.get("packages", [])
keep = [x for x in pkgs if not (isinstance(x, str) and norm(os.path.join(start, x)) in ours)]
if len(keep) != len(pkgs):
    os.makedirs(os.path.join(backup, "pi"), exist_ok=True)
    shutil.copy2(path, os.path.join(backup, "pi", "settings.json"))
    cur["packages"] = keep
    open(path, "w", encoding="utf-8", newline="\n").write(json.dumps(cur, ensure_ascii=False, indent=2) + "\n")
    print(f"移除: ~/.pi/agent/settings.json 的 {len(pkgs) - len(keep)} 個 plugharbor package")
' "$(ph_native_path "$PI_SETTINGS")" "$(ph_native_path "$BACKUP")" || FAILS=$((FAILS + 1))
fi

if [ "$FAILS" -gt 0 ]; then echo "完成，但有 $FAILS 個步驟失敗（見上方 FAIL）"; exit 1; fi
echo "完成。settings.json 的 statusLine 與其他設定保留；Codex hook 有變動時請在 Codex 執行 /hooks。"
