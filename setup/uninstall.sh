#!/usr/bin/env bash
# 預設只處理具名的隔離套件。舊版宿主整合僅在明確指定 --legacy 時使用。
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$REPO_DIR/setup/lib.sh"
[ "${1:-}" = --legacy ] || ph_portable remove "$@"
shift
TARGET="$HOME/.claude"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$TARGET/backups/plugharbor-uninstall-$STAMP-$$"
# 含改名前的舊名：pull 後沒跑 install.sh 就解除安裝時，裝著的還是舊名
OLD_NAMES="$(ph_rename_pairs | awk '{print $1}')"
PLUGINS="$(ph_all_plugins; printf '%s\n' $OLD_NAMES)"
# 交給 Windows 原生 python 的路徑先轉換：家目錄含單引號時 Git Bash 不會自動轉換
NHOME="$(ph_native_path "$HOME")"; NBACKUP="$(ph_native_path "$BACKUP")"
FAILS=0
run() {
  echo "RUN:  $*"
  if "$@"; then :; else echo "FAIL: $*"; FAILS=$((FAILS + 1)); fi
}

[ -n "$PY" ] || { echo "FAIL: 找不到 Python 3，無法核對安裝紀錄，未移除"; exit 1; }
echo "移除 plugharbor ← ${HOME}（備份與使用者改過的檔案不動）"

PYTHONUTF8=1 "$PY" "$REPO_DIR/setup/lib/claude_home.py" verify "$NHOME" "$NBACKUP" 0 0

# 先核對 Codex hook，歸屬不清就停在任何移除之前，避免留下找不到腳本的指令。
if [ -f "$HOME/.codex/hooks.json" ]; then
  PYTHONUTF8=1 "$PY" - "$NHOME" "$NBACKUP" <<'PYEOF'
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

# 先清掉有紀錄的設定，再移除未被修改且沒有其他設定引用的腳本。
PYTHONUTF8=1 "$PY" "$REPO_DIR/setup/lib/claude_home.py" remove "$NHOME" "$NBACKUP" 0 0

# ---------- adapter 副本（~/.codex/plugharbor-manifest.json） ----------
PYTHONUTF8=1 "$PY" - "$NHOME" <<'PYEOF' || FAILS=$((FAILS + 1))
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
echo "完成。Codex hook 有變動時請在 Codex 執行 /hooks。"
