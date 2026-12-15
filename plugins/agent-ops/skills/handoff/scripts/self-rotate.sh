#!/bin/sh
# 換新 session：等本終端閒置（呼叫它的回合結束）後送 /clear、/reload-plugins，再送接回訊息。
# 後端：herdr TUI 或 Herdr.app 由 mux.py 判斷；mux.py 認不出終端、又在 Orca 裡時用 orca terminal（只操作自己的 pane）。
# 使用者：handoff 與 unattended 的自動駕駛換手。
# 用法（在 herdr、Herdr.app 或 Orca 的終端內由 session 背景啟動）：
#   nohup sh self-rotate.sh [接回訊息] [log] >/dev/null 2>&1 &
# /clear 後立刻送的指令會在畫面重繪時被吞掉，所以每步都確認生效、最多試 3 次。
# 閒置不能只看後端回報：有背景 shell 時，Claude Code 在回合結束後仍可能回報 working，所以另外看畫面是否停在輸入框。
# 失敗一定送訊息叫醒本終端，macOS／Linux 另發系統通知；只寫 log 的話 session 會停著沒人知道。
set -u
MSG="${1:-繼續自動駕駛}"; LOG="${2:-/dev/null}"; D="${ROTATE_DELAY:-3}"

MUX="$(dirname "$0")/../../agent-dispatch/scripts/mux.py"
PY=""; SELF=""; BACKEND=mux
notify_os() {
  _t="plugharbor 換新 session 失敗"; _b="$(printf '%s' "$1" | tr -d '"\\' | tr '\n' ' ')"
  if command -v osascript >/dev/null 2>&1; then
    osascript -e "display notification \"$_b\" with title \"$_t\" sound name \"Glass\""
  elif command -v notify-send >/dev/null 2>&1; then
    notify-send "$_t" "$_b"
  fi >/dev/null 2>&1 || :
}
# Orca 的終端指令。Git Bash 會把 /clear 這種引數轉成 Windows 路徑，所以一律 MSYS_NO_PATHCONV=1
orca_term() { _cmd="$1"; shift; MSYS_NO_PATHCONV=1 orca terminal "$_cmd" --terminal "$SELF" "$@"; }
# 解析 orca --json。screen → 畫面文字（給不出畫面就輸出空）；status → mux.py wait 同形的一行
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
# 四個後端動作：tsend 文字、twait 秒數、screen、sid
twait() {
  if [ "$BACKEND" = orca ]; then
    orca_term wait --for tui-idle --timeout-ms "$(($1 * 1000))" --json 2>>"$LOG" | "$PY" -c "$ORCA_PY" status
  else
    "$PY" "$MUX" wait "$SELF" --timeout "$1" 2>>"$LOG"
  fi
}
tsend() {
  if [ "$BACKEND" = orca ]; then
    # 停在對話框時送字等於替使用者回答：herdr 後端自己會拒絕，orca 要先查
    # 查詢出錯或 blocked 不送。停在提問對話框時 orca 也回 timeout（和回合還在跑分不出來），所以另外要畫面有輸入框
    _st="$(twait 1)"
    case "$_st" in
      '{"status": "idle"'*|'{"status": "working"'*|'{"status": "timeout"'*)
        input_box "$(screen)" || { echo "畫面不在輸入框，不送字"; return 1; }
        orca_term send --text "$1" --enter ;;
      *) echo "停在對話框或查不到狀態，不送字：$_st"; return 1 ;;
    esac
  else
    "$PY" "$MUX" send "$SELF" --text "$1"
  fi
}
sid() {
  if [ "$BACKEND" = orca ]; then  # agent-ops 的 SessionStart hook 記的
    cat "${XDG_STATE_HOME:-$HOME/.local/state}/plugharbor/orca-sessions/$SELF" 2>/dev/null
  else
    "$PY" "$MUX" session "$SELF" 2>/dev/null | grep -o '"session": *"[^"]*"' | head -1
  fi
}
screen() {
  if [ "$BACKEND" = orca ]; then
    orca_term read --screen --json 2>/dev/null | "$PY" -c "$ORCA_PY" screen
  else
    "$PY" "$MUX" read "$SELF" 2>/dev/null
  fi
}
# 叫醒本終端：停在對話框時不打字（不會替使用者回答），那時只剩系統通知
wake() {
  [ -n "$SELF" ] || return 0
  tsend "[self-rotate 腳本訊息，不是使用者] 換新 session 失敗：${1}（紀錄：${LOG}）。這不代表使用者回來了；照換新失敗的處理做完就接著做，不要停下來等。原接續句：$MSG" >>"$LOG" 2>&1 || :
}
fail() { notify_os "$1"; wake "$1"; echo "失敗：$1" >>"$LOG"; exit 1; }
[ -f "$MUX" ] || fail "找不到 mux.py"
# Windows（Git Bash）的 python3 常是 Store 假執行檔：跳過 WindowsApps 底下的，挑第一個真的跑得起來的
for _c in python3 python; do
  _p="$(command -v "$_c" 2>/dev/null)" || continue
  case "$_p" in *WindowsApps*) continue ;; esac
  "$_p" -c "" 2>/dev/null && { PY="$_p"; break; }
done
# WindowsApps 下也可能是真的（Python Install Manager 的別名）：前面沒挑到就試跑它們
[ -n "$PY" ] || for _c in python3 python; do
  "$_c" -c "" 2>/dev/null && { PY="$(command -v "$_c")"; break; }
done
[ -n "$PY" ] || fail "找不到可用的 python"

SELF="$("$PY" "$MUX" env 2>/dev/null | grep -o '"self": *"[^"]*"' | head -1 | sed 's/.*: *"//; s/"$//')"
if [ -z "$SELF" ] && [ -n "${ORCA_TERMINAL_HANDLE:-}" ] && command -v orca >/dev/null 2>&1; then
  BACKEND=orca; SELF="$ORCA_TERMINAL_HANDLE"
fi
[ -n "$SELF" ] || { echo "不在 herdr、Herdr.app 或 Orca 的終端內" >&2; fail "不在 herdr、Herdr.app 或 Orca 的終端內"; }
# 畫面上有 Claude Code 的輸入框（對話框的 ❯ 後面是編號選項，不算）
input_box() {
  printf '%s' "$1" | perl -Mutf8 -CSD -0777 -ne '@p = split /^─{4}[^\n]*\n(?=❯(?!\h*\d+\.))/m; exit(@p > 1 && $p[-1] =~ /\n─{4}/ ? 0 : 1)'
}
# 畫面停在 Claude Code 的輸入框：最後一個輸入框下方沒有「esc to interrupt」，且隔 SETTLE 秒讀三次完全相同
# （回合進行中的轉圈與秒數一直在變）
screen_idle() {
  _s="$(screen)"
  input_box "$_s" && ! printf '%s' "$_s" | perl -Mutf8 -CSD -0777 -ne '@p = split /^─{4}[^\n]*\n(?=❯(?!\h*\d+\.))/m; exit($p[-1] =~ /esc to interrupt/ ? 0 : 1)' || return 1
  for _ in 1 2; do sleep "$SETTLE"; [ "$(screen)" = "$_s" ] || return 1; done
}
# 等閒置 $1 秒：後端回 idle／done，或回 working（含逾時）但畫面停在輸入框。每 CHECK 秒看一次
IDLE_TIMEOUT="${ROTATE_IDLE_TIMEOUT:-1800}"; CHECK="${ROTATE_CHECK:-60}"; SETTLE="${ROTATE_SETTLE:-10}"
wait_idle() {
  _end=$(($(date +%s) + $1)); _err=0
  while :; do
    _t=$((_end - $(date +%s))); [ "$_t" -le "$CHECK" ] || _t=$CHECK; [ "$_t" -ge 1 ] || _t=1
    _o="$(twait "$_t")"; echo "$_o" >>"$LOG"
    case "$_o" in
      '{"status": "idle"'*|'{"status": "done"'*) return 0 ;;
      '{"status": "working"'*|'{"status": "timeout"'*)
        _err=0; screen_idle && { echo "畫面停在輸入框，視為閒置" >>"$LOG"; return 0; } ;;
      '{"error"'*) _err=$((_err + 1)); [ "$_err" -lt 3 ] || return 1 ;;  # core 沒跑之類：不必耗到逾時
    esac
    [ "$(date +%s)" -lt "$_end" ] || return 1
    sleep "$D"  # wait 可能立刻回來（有訊息打斷、blocked），不空轉
  done
}

# 送出 $1，直到 $2（檢查指令）成立
send() {
  for _ in 1 2 3; do
    sleep "$D"; tsend "$1" >>"$LOG" 2>&1
    sleep "$D"; eval "$2" && return 0
  done
  fail "$1"
}

sleep "$D"
wait_idle "$IDLE_TIMEOUT" || fail "等不到閒置"
OLD="$(sid)"
# Orca 沒有狀態檔＝session 比記 id 的 hook 早開：/clear 不重載 plugin，先 /reload-plugins 換上新 hook，
# 之後以「狀態檔出現」認定清掉了（handle 是本終端獨有的）
if [ "$BACKEND" = orca ] && [ -z "$OLD" ]; then
  send /reload-plugins 'screen | grep -q Reloaded'
  wait_idle 60 || :
fi
# /clear 會換 session id；畫面上可能還留著上一輪的 /clear，不拿畫面判斷。讀不到（空）不算換了
send /clear 'S="$(sid)"; [ -n "$S" ] && [ "$S" != "$OLD" ]'
send /reload-plugins 'screen | grep -q Reloaded'
wait_idle 60 || :
# 長句在畫面上會折行（連第一個字後面都可能折：不可斷的長路徑整段換到下一行），
# 所以畫面與訊息都去掉空白、換行再比對前 10 個字（perl 按字元處理，不切壞中文）
HEAD="$(perl -CSA -e '($s = $ARGV[0]) =~ s/\s+//g; print substr($s, 0, 10)' "$MSG")"
send "$MSG" 'screen | perl -CS -0777 -pe "s/\\s+//g" | grep -qF -- "$HEAD"'
echo 完成 >>"$LOG"
