#!/usr/bin/env bash
# move-session.sh 行為測試：用假的 orca 模擬 /exit 退到 shell、cd＋resume 回到輸入框。不碰真的 orca／~/.claude。
set -uo pipefail
unset CODEX_THREAD_ID CLAUDECODE ROTATE_CLI HERDR_ENV HERDR_PANE_ID HC_TERMINAL_ID
PY=; for c in python3 python; do "$c" -c "" 2>/dev/null && { PY="$(command -v "$c")"; break; }; done
HERE="$(cd "$(dirname "$0")" && pwd)"; SCRIPT="$HERE/../scripts/move-session.sh"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/a" "$TMP/b" "$TMP/state/plugharbor/orca-sessions" "$TMP/cfg/projects"
BOX=$'────────\n❯ \n────────'
cat > "$TMP/bin/orca" <<'STUB'
#!/usr/bin/env bash
S="$STUB_DIR"; M="${STUB_MODE:-ok}"
echo "orca $*" >> "$S/calls"
BOX=$'────────\n❯ \n────────'
case "$2" in
  read) printf '%s\n' "$(cat "$S/screen")" | "$STUB_PY" -c 'import json,sys; print(json.dumps({"ok": True, "result": {"terminal": {"tail": sys.stdin.buffer.read().decode("utf-8").splitlines(), "source": "screen"}}}))' ;;
  wait) echo '{"ok":true,"result":{"wait":{"satisfied":true}}}' ;;
  send) echo "$6" >> "$S/sent"
    case "$6" in
      /exit) [ "$M" = noexit ] || printf 'Resume with: claude --resume x\nPS C:\\> ' > "$S/screen" ;;
      cd*) case "$M" in trust) printf 'Do you trust the files in this folder?\n❯ 1. Yes\n' > "$S/screen" ;; hang) ;; *) printf '%s\n' "$BOX" > "$S/screen" ;; esac ;;
    esac ;;
esac
STUB
for c in osascript notify-send; do printf '#!/bin/sh\necho "$*" >> "%s/notified"\n' "$TMP" > "$TMP/bin/$c"; chmod +x "$TMP/bin/$c"; done
chmod +x "$TMP/bin/orca"
FROM="$(cd "$TMP/a" && { pwd -W 2>/dev/null || pwd; })"; TO="$(cd "$TMP/b" && { pwd -W 2>/dev/null || pwd; })"
enc() { printf '%s' "$1" | sed 's/[^A-Za-z0-9]/-/g'; }
SRC="$TMP/cfg/projects/$(enc "$FROM")"; DST="$TMP/cfg/projects/$(enc "$TO")"
fail=0; check() { if [ "$2" -eq 0 ]; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
run() { # run MODE 目標
  local mode="$1" target="$2"
  rm -rf "$TMP/sent" "$TMP/calls" "$TMP/notified" "$TMP/log" "$DST"
  mkdir -p "$SRC/sid1/subagents"; echo '{"cwd":"a"}' > "$SRC/sid1.jsonl"; echo x > "$SRC/sid1/subagents/t.jsonl"
  printf '%s\n' "$BOX" > "$TMP/screen"; echo sid1 > "$TMP/state/plugharbor/orca-sessions/term_t1"
  (cd "$TMP/a" && env PATH="$TMP/bin:$(dirname "$PY"):/usr/bin:/bin" STUB_DIR="$TMP" STUB_MODE="$mode" STUB_PY="$PY" \
    ORCA_TERMINAL_HANDLE=term_t1 XDG_STATE_HOME="$TMP/state" CLAUDE_CONFIG_DIR="$TMP/cfg" \
    ROTATE_DELAY=0 ROTATE_IDLE_TIMEOUT=3 ROTATE_CHECK=1 ROTATE_SETTLE=0 sh "$SCRIPT" "$target" "$TMP/log") 2>/dev/null
}
run ok "$TMP/b"
check "正常：log 最後一行是完成" "$([ "$(tail -1 "$TMP/log")" = 完成 ]; echo $?)"
check "正常：jsonl 與 sid 資料夾都複製過去" "$(cmp -s "$SRC/sid1.jsonl" "$DST/sid1.jsonl" && [ -f "$DST/sid1/subagents/t.jsonl" ]; echo $?)"
check "正常：A 的原檔保留" "$([ -f "$SRC/sid1.jsonl" ]; echo $?)"
check "正常：先 /exit 再 cd＋resume" "$([ "$(sed -n 1p "$TMP/sent")" = /exit ] && sed -n 2p "$TMP/sent" | grep -q "claude --resume sid1"; echo $?)"
check "正常：不發通知" "$([ ! -e "$TMP/notified" ]; echo $?)"
run ok "$TMP/nonexist"
check "目標不存在：不送字、通知" "$([ ! -e "$TMP/sent" ] && [ -s "$TMP/notified" ]; echo $?)"
mkdir -p "$DST"; echo old > "$DST/sid1.jsonl"
(cd "$TMP/a" && env PATH="$TMP/bin:$(dirname "$PY"):/usr/bin:/bin" STUB_DIR="$TMP" STUB_PY="$PY" ORCA_TERMINAL_HANDLE=term_t1 XDG_STATE_HOME="$TMP/state" CLAUDE_CONFIG_DIR="$TMP/cfg" ROTATE_DELAY=0 ROTATE_IDLE_TIMEOUT=3 ROTATE_CHECK=1 ROTATE_SETTLE=0 sh "$SCRIPT" "$TMP/b" "$TMP/log") 2>/dev/null
check "目標已有同名檔：不覆蓋、不送 /exit" "$([ "$(cat "$DST/sid1.jsonl")" = old ] && [ ! -e "$TMP/sent" ]; echo $?)"
run noexit "$TMP/b"
check "/exit 沒生效：不複製、記失敗" "$([ ! -e "$DST/sid1.jsonl" ] && grep -q '^失敗：' "$TMP/log"; echo $?)"
run trust "$TMP/b"
check "信任對話框：只送一次 cd、不替使用者回答、發通知" "$([ "$(grep -c '^cd' "$TMP/sent")" -eq 1 ] && [ "$(wc -l < "$TMP/sent")" -eq 2 ] && [ -s "$TMP/notified" ]; echo $?)"
run hang "$TMP/b"
check "接回後沒出現輸入框：記失敗並附手動指令" "$(grep -q '^失敗：' "$TMP/log" && grep -q '手動接回' "$TMP/log"; echo $?)"
exit $fail
