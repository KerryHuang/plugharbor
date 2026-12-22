#!/usr/bin/env bash
# 僅在拋棄式 HOME 和專案測試。所有宿主 CLI 均換成會報錯的替身。
set -euo pipefail
cd "$(dirname "$0")/../.."
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home" PLUGHARBOR_ROOT="$TMP/data"
export PYTHONPYCACHEPREFIX="$HOME/python-cache"
unset PLUGHARBOR_PLUGINS PYTHONDONTWRITEBYTECODE
project="$TMP/project"; mkdir -p "$HOME/.claude" "$TMP/bin" "$project/.agents/skills"
printf '%s\n' 'original' > "$HOME/.claude/CLAUDE.md"
printf '%s\n' 'foreign' > "$project/.agents/skills/note"
git init -q "$project"
for c in claude codex pi agy herdr; do
  printf '%s\n' '#!/bin/sh' 'touch "$HOME/cli-was-called"; exit 89' > "$TMP/bin/$c"
  chmod +x "$TMP/bin/$c"
done
export PATH="$TMP/bin:$PATH"
snapshot() { (cd "$1" && find . -print | LC_ALL=C sort | while IFS= read -r f; do
  if [ -L "$f" ]; then readlink "$f"; elif [ -f "$f" ]; then cksum "$f"; else echo "$f"; fi
done); }
reject() { if "$@" > "$TMP/log" 2>&1; then echo "意外成功 $*"; exit 1; fi; }
before="$(snapshot "$HOME")"; clean="$(snapshot "$project")"
reject bash setup/install.sh
reject bash setup/install.sh ../plugins/tickets
reject bash setup/install.sh tickets no-such-plugin
test ! -e "$PLUGHARBOR_ROOT"
bash setup/install.sh tickets
p="$PLUGHARBOR_ROOT/tickets"
test ! -e "$PYTHONPYCACHEPREFIX" || { echo '偵測 Python 時在 HOME 留下快取'; exit 1; }
python3 -B "$p/scripts/ensure-deps.py" ticket-ops --check --json
test ! -e "$PYTHONPYCACHEPREFIX" || { echo '檢查相依時在 HOME 留下快取'; exit 1; }
test -f "$p/ph.py"; test ! -e "$p/hooks/hooks.json"
test ! -e "$PLUGHARBOR_ROOT/lifecycle"
python3 -B "$p/ph.py" show ticket-ops > "$TMP/entry"
grep -q 'ticket_backend.py' "$TMP/entry"
reject python3 -B "$p/ph.py" show ../other
first="$(snapshot "$p")"
bash setup/install.sh tickets
bash setup/install.sh --check tickets
test "$first" = "$(snapshot "$p")"
# 手改、新檔、symlink 和外部同名目錄都不能覆蓋或刪除。
cp "$p/README.md" "$TMP/original"
echo manual >> "$p/README.md"
reject bash setup/install.sh tickets
reject bash setup/uninstall.sh tickets
grep -q manual "$p/README.md"
cp "$TMP/original" "$p/README.md"
echo foreign > "$p/other"
reject bash setup/uninstall.sh tickets
mv "$p/other" "$TMP/other"
if ln -s "$HOME/.claude/CLAUDE.md" "$p/symlink" 2>/dev/null; then
  reject bash setup/uninstall.sh tickets
  unlink "$p/symlink"
fi
mkdir "$PLUGHARBOR_ROOT/browser"
reject bash setup/install.sh browser
reject bash setup/uninstall.sh browser
# 兩次 rename 之間中斷，移回可驗證的版本後再重試。
mv "$p" "$PLUGHARBOR_ROOT/.tickets.previous"
bash setup/install.sh tickets
test "$first" = "$(snapshot "$p")"
bash setup/install-project.sh "$project" lifecycle
bash setup/install-project.sh --check "$project" lifecycle
bash setup/uninstall.sh --project "$project" lifecycle
test "$first" = "$(snapshot "$p")"
bash setup/uninstall.sh tickets
bash setup/uninstall.sh tickets
test ! -e "$p"
test "$before" = "$(snapshot "$HOME")"
test "$clean" = "$(snapshot "$project")"
# 空目錄也要區分安裝器建立和原有目錄。工作樹內不得當作存放區。
reject bash setup/install.sh --root "$project/.cache" tickets
test ! -d "$project/.cache"
mkdir "$TMP/kept"
bash setup/install.sh --root "$TMP/kept" tickets
bash setup/uninstall.sh --root "$TMP/kept" tickets
test -d "$TMP/kept"
unset PLUGHARBOR_ROOT
bash setup/install.sh --host codex tickets
bash setup/install.sh --host claude tickets
bash setup/install.sh --host claude --check tickets
bash setup/uninstall.sh tickets
test "$before" = "$(snapshot "$HOME")"
echo 'PASS: portable'
