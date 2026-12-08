#!/bin/sh
# 換新 session：等本終端閒置（呼叫它的回合結束）後送 /clear、/reload-plugins，再送接回訊息。
# 後端（herdr TUI 或 Herdr.app）由 mux.py 判斷，這裡不分。
# 副本：workspace/skills/unattended/scripts/self-rotate.sh 與 agent-ops/skills/handoff/scripts/self-rotate.sh 必須一致（兩個 plugin 各自能單獨安裝）。
# 用法（在 herdr 或 Herdr.app 的終端內由 session 背景啟動）：
#   nohup sh self-rotate.sh [接回訊息] [log] >/dev/null 2>&1 &
# /clear 後立刻送的指令會在畫面重繪時被吞掉，所以每步都確認生效、最多試 3 次。
# 閒置不能只看後端回報：有背景 shell 時，Claude Code 在回合結束後仍可能回報 working，所以另外看畫面是否停在輸入框。
# 失敗一定送訊息叫醒本終端，macOS／Linux 另發系統通知；只寫 log 的話 session 會停著沒人知道。
set -u
MSG="${1:-繼續自動駕駛}"; LOG="${2:-/dev/null}"; D="${ROTATE_DELAY:-3}"

# mux.py：先找同目錄複本（workspace），再找 agent-ops 的 agent-dispatch
MUX="$(dirname "$0")/mux.py"
[ -f "$MUX" ] || MUX="$(dirname "$0")/../../agent-dispatch/scripts/mux.py"
PY=""; SELF=""
notify_os() {
  _t="plugharbor 換新 session 失敗"; _b="$(printf '%s' "$1" | tr -d '"\\' | tr '\n' ' ')"
  if command -v osascript >/dev/null 2>&1; then
    osascript -e "display notification \"$_b\" with title \"$_t\" sound name \"Glass\""
  elif command -v notify-send >/dev/null 2>&1; then
    notify-send "$_t" "$_b"
  fi >/dev/null 2>&1 || :
}
# 叫醒本終端：停在對話框時後端會拒絕打字（不會替使用者回答），那時只剩系統通知
wake() {
  [ -n "$SELF" ] || return 0
  "$PY" "$MUX" send "$SELF" --text "[self-rotate 腳本訊息，不是使用者] 換新 session 失敗：${1}（紀錄：${LOG}）。這不代表使用者回來了；照換新失敗的處理做完就接著做，不要停下來等。原接續句：$MSG" >>"$LOG" 2>&1 || :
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
[ -n "$SELF" ] || { echo "不在 herdr 或 Herdr.app 的終端內" >&2; fail "不在 herdr 或 Herdr.app 的終端內"; }

sid() { "$PY" "$MUX" session "$SELF" 2>/dev/null | grep -o '"session": *"[^"]*"' | head -1; }
screen() { "$PY" "$MUX" read "$SELF" 2>/dev/null; }
# 畫面停在 Claude Code 的輸入框：最後一個輸入框下方沒有「esc to interrupt」，且隔 SETTLE 秒讀三次完全相同
# （回合進行中的轉圈與秒數一直在變；對話框的 ❯ 後面是編號選項，不算輸入框）
screen_idle() {
  _s="$(screen)"
  printf '%s' "$_s" | perl -Mutf8 -CSD -0777 -ne '@p = split /^─{4}[^\n]*\n(?=❯(?!\h*\d+\.))/m; exit(@p > 1 && $p[-1] =~ /\n─{4}/ && $p[-1] !~ /esc to interrupt/ ? 0 : 1)' || return 1
  for _ in 1 2; do sleep "$SETTLE"; [ "$(screen)" = "$_s" ] || return 1; done
}
# 等閒置 $1 秒：後端回 idle／done，或回 working（含逾時）但畫面停在輸入框。每 CHECK 秒看一次
IDLE_TIMEOUT="${ROTATE_IDLE_TIMEOUT:-1800}"; CHECK="${ROTATE_CHECK:-60}"; SETTLE="${ROTATE_SETTLE:-10}"
wait_idle() {
  _end=$(($(date +%s) + $1)); _err=0
  while :; do
    _t=$((_end - $(date +%s))); [ "$_t" -le "$CHECK" ] || _t=$CHECK; [ "$_t" -ge 1 ] || _t=1
    _o="$("$PY" "$MUX" wait "$SELF" --timeout "$_t" 2>>"$LOG")"; echo "$_o" >>"$LOG"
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
    sleep "$D"; "$PY" "$MUX" send "$SELF" --text "$1" >>"$LOG" 2>&1
    sleep "$D"; eval "$2" && return 0
  done
  fail "$1"
}

sleep "$D"
wait_idle "$IDLE_TIMEOUT" || fail "等不到閒置"
OLD="$(sid)"
# /clear 會換 session id；畫面上可能還留著上一輪的 /clear，不拿畫面判斷。讀不到（空）不算換了
send /clear 'S="$(sid)"; [ -n "$S" ] && [ "$S" != "$OLD" ]'
send /reload-plugins 'screen | grep -q Reloaded'
wait_idle 60 || :
# 長句在畫面上會折行（連第一個字後面都可能折：不可斷的長路徑整段換到下一行），
# 所以畫面與訊息都去掉空白、換行再比對前 10 個字（perl 按字元處理，不切壞中文）
HEAD="$(perl -CSA -e '($s = $ARGV[0]) =~ s/\s+//g; print substr($s, 0, 10)' "$MSG")"
send "$MSG" 'screen | perl -CS -0777 -pe "s/\\s+//g" | grep -qF -- "$HEAD"'
echo 完成 >>"$LOG"
