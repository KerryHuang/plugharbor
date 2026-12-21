#!/bin/sh
# 搬 Claude Code 對話到另一個專案目錄：等本回合結束 → /exit → 原樣複製 jsonl 與 <sid>/ → 同一個 pane cd 過去 claude --resume。
# 後端與閒置判斷沿用 self-rotate.sh（herdr／Herdr.app 由 mux.py，Orca 用 orca terminal）。只支援 Claude Code。
# 用法（在 herdr、Herdr.app 或 Orca 的終端內由 session 背景啟動；cwd 要是對話目前所在目錄）：
#   nohup sh move-session.sh <目標目錄> [log] >/dev/null 2>&1 &
# 失敗一律先通知、不動 A 的原檔；已 /exit 之後失敗，通知內附手動接回的指令。信任對話框不替使用者回答。
set -u
TARGET="${1:-}"; LOG="${2:-/dev/null}"; D="${ROTATE_DELAY:-3}"
MUX="$(dirname "$0")/../../agent-dispatch/scripts/mux.py"
PY=""; SELF=""; BACKEND=mux
CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
notify_os() {
  _t="plugharbor 搬 session 失敗"; _b="$(printf '%s' "$1" | tr -d '"\\' | tr '\n' ' ')"
  if command -v osascript >/dev/null 2>&1; then
    osascript -e "display notification \"$_b\" with title \"$_t\" sound name \"Glass\""
  elif command -v notify-send >/dev/null 2>&1; then
    notify-send "$_t" "$_b"
  elif command -v powershell.exe >/dev/null 2>&1; then
    ROTATE_TITLE="$_t" ROTATE_REASON="$_b" powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -Command '
      Add-Type -AssemblyName System.Windows.Forms
      Add-Type -AssemblyName System.Drawing
      $icon = New-Object System.Windows.Forms.NotifyIcon
      try {
        $icon.Icon = [System.Drawing.SystemIcons]::Warning
        $icon.Visible = $true
        $icon.ShowBalloonTip(5000, $env:ROTATE_TITLE, $env:ROTATE_REASON, "Warning")
        Start-Sleep -Seconds 5
      } finally { $icon.Dispose() }
    '
  fi >/dev/null 2>&1 || :
}
fail() { echo "失敗：$1" >>"$LOG"; notify_os "$1"; exit 1; }
[ -n "$TARGET" ] || fail "沒給目標目錄"
[ -f "$MUX" ] || fail "找不到 mux.py"
for _c in python3 python; do
  _p="$(command -v "$_c" 2>/dev/null)" || continue
  case "$_p" in *WindowsApps*) continue ;; esac
  "$_p" -c "" 2>/dev/null && { PY="$_p"; break; }
done
[ -n "$PY" ] || for _c in python3 python; do
  "$_c" -c "" 2>/dev/null && { PY="$(command -v "$_c")"; break; }
done
[ -n "$PY" ] || fail "找不到可用的 python"
SELF="$("$PY" "$MUX" env 2>/dev/null | grep -o '"self": *"[^"]*"' | head -1 | sed 's/.*: *"//; s/"$//')"
if [ -z "$SELF" ] && [ -n "${ORCA_TERMINAL_HANDLE:-}" ] && command -v orca >/dev/null 2>&1; then
  BACKEND=orca; SELF="$ORCA_TERMINAL_HANDLE"
fi
[ -n "$SELF" ] || fail "不在 herdr、Herdr.app 或 Orca 的終端內"

orca_term() { _cmd="$1"; shift; MSYS_NO_PATHCONV=1 orca terminal "$_cmd" --terminal "$SELF" "$@"; }
ORCA_PY='
import json, sys
try:
    d = json.loads(sys.stdin.buffer.read().decode("utf-8"))
except ValueError:
    d = {}
r = d.get("result") or {}
if sys.argv[1] == "screen":
    t = r.get("terminal") or {}
    out = "\n".join(t.get("tail") or []) if t.get("source") != "screen-unavailable" else ""
elif d.get("ok"):
    w = r.get("wait") or {}
    out = json.dumps({"status": "idle" if w.get("satisfied") else "blocked" if w.get("blockedReason") else "working"})
else:
    code = (d.get("error") or {}).get("code", "no_output")
    out = json.dumps({"status": "timeout"} if code == "timeout" else {"error": code})
sys.stdout.buffer.write((out + "\n").encode("utf-8"))
'
twait() {
  if [ "$BACKEND" = orca ]; then
    orca_term wait --for tui-idle --timeout-ms "$(($1 * 1000))" --json 2>>"$LOG" | "$PY" -c "$ORCA_PY" status
  else
    "$PY" "$MUX" wait "$SELF" --timeout "$1" 2>>"$LOG"
  fi
}
screen() {
  if [ "$BACKEND" = orca ]; then
    orca_term read --screen --json 2>/dev/null | "$PY" -c "$ORCA_PY" screen
  else
    "$PY" "$MUX" read "$SELF" 2>/dev/null
  fi
}
input_box() {
  printf '%s' "$1" | perl -Mutf8 -CSD -0777 -ne '@p = split /^─{4}[^\n]*\n(?=❯(?!\h*\d+\.))/m; exit(@p > 1 && $p[-1] =~ /\n─{4}/ ? 0 : 1)'
}
# 只在畫面是 Claude Code 輸入框時送（/exit）；退出後的 shell 沒有輸入框，另用 shell_send
tsend() {
  if [ "$BACKEND" = orca ]; then
    input_box "$(screen)" || { echo "畫面不在輸入框，不送字"; return 1; }
    orca_term send --text "$1" --enter
  else
    "$PY" "$MUX" send "$SELF" --text "$1"
  fi
}
shell_send() {
  if [ "$BACKEND" = orca ]; then orca_term send --text "$1" --enter; else "$PY" "$MUX" send "$SELF" --text "$1"; fi
}
sid() {
  if [ "$BACKEND" = orca ]; then
    cat "${XDG_STATE_HOME:-$HOME/.local/state}/plugharbor/orca-sessions/$SELF" 2>/dev/null
  else
    "$PY" "$MUX" session "$SELF" 2>/dev/null | grep -o '"session": *"[^"]*"' | head -1 | sed 's/.*: *"//; s/"$//'
  fi
}
IDLE_TIMEOUT="${ROTATE_IDLE_TIMEOUT:-1800}"; CHECK="${ROTATE_CHECK:-60}"; SETTLE="${ROTATE_SETTLE:-10}"
screen_idle() {
  _s="$(screen)"
  input_box "$_s" && ! printf '%s' "$_s" | perl -Mutf8 -CSD -0777 -ne '@p = split /^─{4}[^\n]*\n(?=❯(?!\h*\d+\.))/m; exit($p[-1] =~ /esc to interrupt/ ? 0 : 1)' || return 1
  for _ in 1 2; do sleep "$SETTLE"; [ "$(screen)" = "$_s" ] || return 1; done
}
wait_idle() {
  _end=$(($(date +%s) + $1)); _err=0
  while :; do
    _t=$((_end - $(date +%s))); [ "$_t" -le "$CHECK" ] || _t=$CHECK; [ "$_t" -ge 1 ] || _t=1
    _o="$(twait "$_t")"; echo "$_o" >>"$LOG"
    case "$_o" in
      '{"status": "idle"'*|'{"status": "done"'*) return 0 ;;
      '{"status": "working"'*|'{"status": "timeout"'*)
        _err=0; screen_idle && { echo "畫面停在輸入框，視為閒置" >>"$LOG"; return 0; } ;;
      '{"error"'*) _err=$((_err + 1)); [ "$_err" -lt 3 ] || return 1 ;;
    esac
    [ "$(date +%s)" -lt "$_end" ] || return 1
    sleep "$D"
  done
}

# ---- 先驗證，/exit 之前不通過就一個字都不送 ----
enc() { printf '%s' "$1" | sed 's/[^A-Za-z0-9]/-/g'; }   # Claude Code 的專案目錄編碼：非英數字元都換成 -
FROM="$(pwd -W 2>/dev/null || pwd)"
TO="$(cd "$TARGET" 2>/dev/null && { pwd -W 2>/dev/null || pwd; })" || fail "目標目錄不存在：$TARGET"
case "$TO" in *"'"*) fail "目標路徑含單引號，無法安全組指令" ;; esac
[ "$FROM" != "$TO" ] || fail "目標就是目前目錄"
SID="$(sid)"; [ -n "$SID" ] || fail "讀不到本 session id（SessionStart hook 沒記到）"
SRC="$CFG/projects/$(enc "$FROM")"; DST="$CFG/projects/$(enc "$TO")"
[ -f "$SRC/$SID.jsonl" ] || fail "找不到對話檔：$SRC/$SID.jsonl"
[ ! -e "$DST/$SID.jsonl" ] && [ ! -e "$DST/$SID" ] || fail "目標已有同名對話檔，不覆蓋：$DST/$SID.jsonl"
RESUME="cd '$TO'; claude --resume $SID"
manual() { echo "手動接回：把 $SRC/$SID.jsonl 與 $SRC/$SID 複製到 $DST/ 後執行 $RESUME" >>"$LOG"; }

sleep "$D"
wait_idle "$IDLE_TIMEOUT" || fail "等不到閒置"
[ "$(sid)" = "$SID" ] || fail "等待期間 session 已改變"
for _ in 1 2 3; do
  sleep "$D"; tsend /exit >>"$LOG" 2>&1
  for _ in 1 2 3 4 5 6 7 8 9 10; do sleep "$D"; _s="$(screen)"; [ -n "$_s" ] && ! input_box "$_s" && break 2; done
done
_s="$(screen)"; { [ -n "$_s" ] && ! input_box "$_s"; } || fail "/exit 後畫面仍是 Claude Code 輸入框"
sleep "$D"   # 讓最後的訊息落檔

# ---- 複製（不改內容、不覆蓋；失敗就清掉半成品，A 的原檔不動） ----
mkdir -p "$DST" || { manual; fail "建不了 $DST"; }
cp -p "$SRC/$SID.jsonl" "$DST/$SID.jsonl" && cmp -s "$SRC/$SID.jsonl" "$DST/$SID.jsonl" \
  && { [ ! -d "$SRC/$SID" ] || cp -rp "$SRC/$SID" "$DST/$SID"; } \
  || { rm -rf "$DST/$SID.jsonl" "$DST/$SID"; manual; fail "複製對話檔失敗"; }
echo "已複製到 ${DST}（A 的原檔保留）" >>"$LOG"

# ---- 同一個 pane 接回 ----
shell_send "$RESUME" >>"$LOG" 2>&1 || { manual; fail "送不出接回指令（已複製完成）"; }
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  sleep "$D"; _s="$(screen)"
  if input_box "$_s"; then echo 完成 >>"$LOG"; exit 0; fi
  # 目標目錄還沒信任：停下讓使用者自己按，不替他回答
  if printf '%s' "$_s" | grep -qiE 'trust (the files|this folder)|Do you trust'; then
    echo "停在信任對話框，請使用者自己回答" >>"$LOG"; notify_os "搬家完成，但 $TO 還沒信任，請到終端回答信任對話框"; exit 0
  fi
done
manual; fail "沒看到接回後的輸入框（已複製完成）"
