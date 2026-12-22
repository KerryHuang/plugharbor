#!/usr/bin/env bash
# post-merge hook 驗證：暫存 repo 放假 install.sh，檢查 exit 0／3／其他的輸出，以及真的 git merge 會觸發。
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fail() { echo "FAIL: $1"; exit 1; }

R="$TMP/r"; mkdir -p "$R/setup" "$R/scripts/hooks"
cp "$REPO_DIR/scripts/hooks/post-merge" "$R/scripts/hooks/post-merge"
git -C "$R" init -q -b main
git -C "$R" config user.email t@example.com; git -C "$R" config user.name t
git -C "$R" config core.hooksPath scripts/hooks
fake() { printf '%s\n' "echo \"$1\"" "exit $2" > "$R/setup/install.sh"; }
run() { (cd "$R" && sh scripts/hooks/post-merge 2>&1) ; }

fake "OK" 0
OUT="$(run)" && rc=0 || rc=$?
[ "$rc" -eq 0 ] && [ -z "$OUT" ] || fail "exit 0 應靜默且 exit 0：rc=$rc $OUT"

fake "DIFF: rules/dispatch.md" 3
OUT="$(run)" && rc=0 || rc=$?
[ "$rc" -eq 0 ] || fail "exit 3 hook 不得擋 pull：rc=$rc"
echo "$OUT" | grep -q 'DIFF: rules/dispatch.md' || fail "應印出差異：$OUT"
echo "$OUT" | grep -q 'bash setup/install.sh' || fail "應印修正指令：$OUT"

fake "FAIL: boom" 1
OUT="$(run)" && rc=0 || rc=$?
[ "$rc" -eq 0 ] || fail "install.sh 失敗 hook 仍須 exit 0：rc=$rc"
echo "$OUT" | grep -q 'FAIL: boom' || fail "應印出 install.sh 輸出：$OUT"
echo "$OUT" | grep -q 'exit 1' || fail "應註明 exit code：$OUT"

# 真的 git merge 觸發（fast-forward 也會觸發 post-merge）
fake "DIFF: x" 3
git -C "$R" add setup/install.sh scripts/hooks/post-merge; git -C "$R" commit -qm base
git -C "$R" checkout -qb side; echo a > "$R/a"; git -C "$R" add a; git -C "$R" commit -qm side
git -C "$R" checkout -q main
OUT="$(git -C "$R" merge side 2>&1)"
echo "$OUT" | grep -q 'DIFF: x' || fail "git merge 後應觸發 hook：$OUT"

echo "PASS: post-merge hook（5 項）"
