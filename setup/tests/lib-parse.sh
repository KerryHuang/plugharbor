#!/usr/bin/env bash
# lib.sh 的版號解析：輸出很長、SIGPIPE 被忽略（git 執行 hook 時就是如此）時，上游 printf 不得報 Broken pipe。
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../lib.sh
. "$REPO_DIR/setup/lib.sh"
fail() { echo "FAIL: $1"; exit 1; }

codex_out="agent-ops@plugharbor  installed, enabled  0.70.0  /x"
agy_out="- agent-ops (enabled, 0.70.0)"
for i in $(seq 1 3000); do
  codex_out="$codex_out"$'\n'"filler$i@other  installed, enabled  1.0.0  /y"
  agy_out="$agy_out"$'\n'"- filler$i (enabled, 1.0.0)"
done

trap '' PIPE
got=$( { printf '%s\n' "$codex_out" | ph_codex_ver agent-ops; } 2>"${TMPDIR:-/tmp}/lib-parse.err" )
[ "$got" = "0.70.0" ] || fail "ph_codex_ver 應為 0.70.0：$got"
[ ! -s "${TMPDIR:-/tmp}/lib-parse.err" ] || fail "ph_codex_ver 上游不得報錯：$(cat "${TMPDIR:-/tmp}/lib-parse.err")"
got=$( { printf '%s\n' "$agy_out" | ph_agy_ver agent-ops; } 2>"${TMPDIR:-/tmp}/lib-parse.err" )
[ "$got" = "0.70.0" ] || fail "ph_agy_ver 應為 0.70.0：$got"
[ ! -s "${TMPDIR:-/tmp}/lib-parse.err" ] || fail "ph_agy_ver 上游不得報錯：$(cat "${TMPDIR:-/tmp}/lib-parse.err")"
got=$(printf '%s\n' "x@plugharbor  not installed  1.0.0" | ph_codex_ver x)
[ -z "$got" ] || fail "not installed 應為空：$got"
rm -f "${TMPDIR:-/tmp}/lib-parse.err"
echo "PASS: lib.sh 版號解析（3 項）"
