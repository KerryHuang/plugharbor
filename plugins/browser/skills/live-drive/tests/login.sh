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
[[ $(grep -c 'load_login' "$dir/../SKILL.md") == 2 ]]
