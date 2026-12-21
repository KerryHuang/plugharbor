#!/usr/bin/env bash
set -eu
dir="$(dirname "$0")"
tmp="$(mktemp -d)"
trap 'rc=$?; rm -rf "$tmp"; exit "$rc"' EXIT
[[ -f "$dir/../scripts/login.sh" ]] || exit 1
source "$dir/../scripts/login.sh" || exit 1
printf '%s\r\n' 'live-drive-username: "a b"  ' "live-drive-password: ' p q '  " > "$tmp/cfg"
load_login "$tmp/cfg"
[[ $LIVE_DRIVE_USERNAME == 'a b' && $LIVE_DRIVE_PASSWORD == ' p q ' ]]
echo 'live-drive-password: duplicate' >> "$tmp/cfg"
if load_login "$tmp/cfg"; then exit 1; fi
printf '%s\n' 'live-drive-username: u' 'live-drive-password: p' 'live-drive-password:' > "$tmp/cfg"
if load_login "$tmp/cfg"; then exit 1; fi
: > "$tmp/cfg"
if load_login "$tmp/cfg"; then exit 1; fi
# 掃漏仍走 load_login，回放由產生器在本機注入環境，不再另跑裸指令。
[[ $(grep -c '^load_login ' "$dir/../SKILL.md") == 1 ]]
grep -q 'emit_spec.py .*--secrets .*--replay' "$dir/../SKILL.md"
if grep -Eq 'exec -- playwright test|npx playwright test|CLAUDE[.]local[.]md' "$dir/../SKILL.md"; then exit 1; fi
