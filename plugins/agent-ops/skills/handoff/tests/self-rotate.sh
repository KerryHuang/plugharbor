#!/usr/bin/env bash
# self-rotate.sh 行為測試：herdr、hc、orca 三種後端各跑同一組情境（Windows 只跑 orca）。
# stub 模擬 /clear 換 session id、/clear 後第一個指令被吞掉；PATH 只含 stub、python 與系統目錄，不碰真的 hc／herdr／orca。
set -euo pipefail
unset CODEX_THREAD_ID CODEX_SESSION_ID CLAUDECODE ROTATE_CLI
PY=; for c in python3 python; do "$c" -c "" 2>/dev/null && { PY="$(command -v "$c")"; break; }; done  # Windows 的 python3 可能是 Store 空殼，要實跑
PYDIR="$(dirname "$PY")"
# 假的 hc core 要 AF_UNIX socket（Windows 的 python 沒有），herdr stub 也要靠 shebang 執行：Windows 只跑 orca
BACKENDS="herdr hc orca"
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) BACKENDS=orca ;; esac
HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../scripts/self-rotate.sh"
TMP="$(mktemp -d)"
trap 'kill "${CPID:-}" 2>/dev/null || true; rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/state/plugharbor/hc-sessions" "$TMP/state/plugharbor/orca-sessions"
# 共用的「畫面／session」模擬：STUB_MODE = swallow（預設，/clear 後吞一個指令）｜fold（長句折行）｜wrapword（第一個空白就折行：不可斷的長路徑整段排到下一行）｜noclear（/clear 無效）
# ｜blank（/clear 沒換 id，但之後讀 session id 暫時回空）
# ｜bgshell（回合結束但後端一直回 working，畫面停在輸入框）｜busy（回合進行中）｜anim（畫面一直在變）｜blocked（停在對話框）｜empty（讀不到畫面）｜noscreen（orca 只給得出累積輸出）
cat > "$TMP/lib.sh" <<'LIB'
S="$STUB_DIR"; M="${STUB_MODE:-swallow}"
deliver() {
  echo "$1" >> "$S/sent"
  [ "$M" = noclear ] && return 0
  # nostate：0.58.0 以前開的 session，要先 /reload-plugins 載入新 hook，/clear 才記得到 id；nohook：怎樣都記不到
  if [ "$M" = nohook ] || [ "$M" = nostate ]; then
    if [ "$1" = /clear ]; then
      : > "$S/screen"; [ "$M" = nostate ] && grep -qx /reload-plugins "$S/sent" && echo s1 > "$SIDFILE"
    elif [ "$1" = /reload-plugins ]; then echo "Reloaded: 5 plugins" >> "$S/screen"
    else echo "❯ $1" >> "$S/screen"; fi
    return 0
  fi
  if [ "$M" = codex ] || [ "$M" = noid ] || [ "$M" = unchanged ]; then
    if [ "$1" = /clear ]; then
      [ "$M" != unchanged ] && printf '  >_ OpenAI Codex\n  Local  ctrl+x b cycle\n' > "$S/screen"
    else
      [ "$M" = noid ] || echo s1 > "$SIDFILE"; echo "› $1" >> "$S/screen"
    fi
    return 0
  fi
  if [ "$M" = blank ]; then [ "$1" = /clear ] && { touch "$S/blank"; rm -f "$SIDFILE"; }; return 0; fi
  if [ "$1" = /clear ]; then
    : > "$S/screen"
    # slowid：/clear 已生效，但 SessionStart hook 晚 1 秒才記下新 id（issue 145 的誤報情境）
    if [ "$M" = slowid ]; then ( sleep 1; echo s1 > "$SIDFILE" ) >/dev/null 2>&1 &
    else echo s1 > "$SIDFILE"; fi
    [ "$M" = swallow ] && touch "$S/swallow"
    return 0
  fi
  if [ -e "$S/swallow" ]; then rm "$S/swallow"; return 0; fi   # 重繪中，吞掉
  [ "$1" = /reload-plugins ] && echo "Reloaded: 5 plugins" >> "$S/screen"
  case "$M" in
    fold) printf '%s\n' "$1" | fold -b -w 30 >> "$S/screen" ;;
    wrapword) printf '❯ %s\n  %s\n' "${1%% *}" "${1#* }" >> "$S/screen" ;;
    *) echo "❯ $1" >> "$S/screen" ;;
  esac
}
# bgshell／busy／anim 的畫面＝已送出的內容＋Claude Code 輸入框與底列
show() {
  [ "$M" = empty ] && return 0
  cat "$S/screen" 2>/dev/null || true
  case "$M" in
    unchanged) printf '› Ask a follow-up question\n  GPT-6 · test\n  ← for agents · ? for shortcuts\n' ;;
    codex|noid) printf '› Ask Codex to do anything\r\n\r\n  GPT-6 · test\r\n  ← for agents · ? for shortcuts\r\n' ;;
    draft) printf '› 尚未送出的文字\n  GPT-6 · test\n  ← for agents · ? for shortcuts\n' ;;
    worktree) printf 'Where should the new conversation run?\n› 1. Use current Git worktree\n  enter select · esc back\n' ;;
    disconnected) printf '› Explain this codebase\n  gpt-6 · 80%% context left\nPS C:> exit\n' ;;
    bgshell|noscreen) printf '────────\n❯ \n────────\n  auto mode on · 1 shell · ↓ to manage\n' ;;
    busy) printf '────────\n❯ \n────────\n  auto mode on · 1 shell · esc to interrupt\n' ;;
    anim) echo x >> "$S/tick"; printf '✻ %s\n────────\n❯ \n────────\n  auto mode on\n' "$(wc -l < "$S/tick")" ;;
    blocked) printf '────────\n Do you want to proceed?\n ❯ 1. Yes\n' ;;
  esac
}
LIB
cat > "$TMP/bin/herdr" <<'STUB'
#!/usr/bin/env bash
. "$STUB_DIR/lib.sh"
echo "herdr $*" >> "$S/calls"
case "$1 $2" in
  "agent wait") case "$M" in
      bgshell|busy|anim|empty) echo '{"error":{"code":"timeout"}}' >&2; exit 1 ;;
      blocked) echo '{"agent_status":"blocked"}' ;;
      *) echo '{"agent_status":"idle"}' ;;
    esac ;;
  "agent get")  if [ -e "$S/blank" ]; then echo '{}'; else echo "{\"agent_session\":{\"value\":\"$(cat "$SIDFILE" 2>/dev/null || echo s0)\"}}"; fi ;;
  "agent read") show ;;
  "agent prompt") deliver "$4" ;;
esac
STUB
cat > "$TMP/bin/hc" <<'STUB'
#!/usr/bin/env bash
. "$STUB_DIR/lib.sh"
echo "hc $*" >> "$S/calls"
case "$1" in
  get)  echo '{"address":"t3","state":"live","status":"idle"}' ;;
  wait) case "$M" in
      bgshell|busy|anim|empty) echo '{"ended":false,"reason":"timeout","status":"working"}' ;;
      blocked) echo '{"wait":{"ended":true,"status":"blocked"}}' ;;
      *) echo '{"wait":{"ended":true,"status":"idle"}}' ;;
    esac ;;
  read) show ;;
  send) echo "[${HC_TERMINAL_ID-}]" >> "$S/sendenv"; deliver "$5"; echo '{"ok":true}' ;;
esac
STUB
cat > "$TMP/bin/orca" <<'STUB'
#!/usr/bin/env bash
. "$STUB_DIR/lib.sh"
echo "orca $*" >> "$S/calls"
echo "${MSYS_NO_PATHCONV-unset}" >> "$S/pathconv"
case "$2" in
  show) echo '{"ok":true,"result":{"terminal":{"connected":true}}}' ;;
  read) src=screen; [ "$M" = noscreen ] && src=screen-unavailable
    # 真的畫面：沒有對話框時底部是輸入框
    { show; case "$M" in codex|unchanged|noid|draft|worktree|disconnected|bgshell|busy|anim|blocked|empty|noscreen) ;; *) printf '────────\n❯ \n────────\n' ;; esac; } | "$STUB_PY" -c 'import json,sys; print(json.dumps({"ok": True, "result": {"terminal": {"tail": sys.stdin.buffer.read().decode("utf-8").splitlines(), "source": sys.argv[1]}}}))' "$src" ;;
  send) deliver "$6" ;;
  wait) if [ "$M" = flaky ]; then  # 第一次正常回 idle，之後都回錯誤
      [ -e "$S/waited" ] && { echo '{"ok":false,"error":{"code":"runtime_unavailable"}}'; exit 1; }
      touch "$S/waited"
    fi
    case "$M" in
      # 2026-12-15 實測（Orca 1.4.310）：停在 AskUserQuestion 或啟動對話框時，wait 回的是 timeout，不是 blocked
      bgshell|busy|anim|empty|noscreen|blocked) echo '{"ok":false,"error":{"code":"timeout"}}'; exit 1 ;;
      *) echo '{"ok":true,"result":{"wait":{"satisfied":true}}}' ;;
    esac ;;
esac
STUB
# 通知指令一律用假的：測試不跳真的桌面通知
for c in osascript notify-send; do
  printf '#!/bin/sh\necho "$*" >> "%s/notified"\n' "$TMP" > "$TMP/bin/$c"
done
chmod +x "$TMP/bin/herdr" "$TMP/bin/hc" "$TMP/bin/orca" "$TMP/bin/osascript" "$TMP/bin/notify-send"

if [ "$BACKENDS" != orca ]; then
# core 在跑：真的 listening socket（mux.py 以 connect 成功判斷）
"$PY" -c 'import socket,sys;s=socket.socket(socket.AF_UNIX);s.bind(sys.argv[1]);s.listen(8)
while True: s.accept()[0].close()' "$TMP/core.sock" &
CPID=$!; disown
for _ in 1 2 3 4 5 6 7 8 9 10; do [ -S "$TMP/core.sock" ] && break; sleep 0.2; done
fi

fail=0
check() { if [ "$2" -eq 0 ]; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }

# rot BACKEND MODE 訊息 → 以對應後端的環境執行 self-rotate.sh
BASEPATH="$TMP/bin:$PYDIR:/usr/bin:/bin"
rot() {
  local backend="$1" mode="$2"; shift 2
  rm -f "$TMP/sent" "$TMP/log" "$TMP/calls" "$TMP/sendenv" "$TMP/swallow" "$TMP/blank" "$TMP/tick" "$TMP/notified" "$TMP/pathconv" "$TMP/waited"
  echo "❯ /clear" > "$TMP/screen"
  local vars=()
  case "$backend" in
    hc) SIDFILE="$TMP/state/plugharbor/hc-sessions/t3"; vars=(HC_TERMINAL_ID=t3 MUX_CORE_SOCKET="${CORE:-$TMP/core.sock}") ;;
    herdr) SIDFILE="$TMP/sid"; vars=(HERDR_ENV=1 HERDR_PANE_ID=wX:p1) ;;
    orca) SIDFILE="$TMP/state/plugharbor/orca-sessions/term_t1"; vars=(ORCA_TERMINAL_HANDLE=term_t1) ;;
  esac
  env -u HERDR_ENV -u HERDR_PANE_ID -u HC_TERMINAL_ID -u ORCA_TERMINAL_HANDLE -u MSYS_NO_PATHCONV \
    PATH="$BASEPATH" STUB_DIR="$TMP" STUB_MODE="$mode" STUB_PY="$PY" SIDFILE="$SIDFILE" XDG_STATE_HOME="$TMP/state" "${vars[@]}" \
    ROTATE_DELAY=0 ROTATE_IDLE_TIMEOUT=2 ROTATE_CHECK=1 ROTATE_SETTLE=0 ROTATE_SID_WAIT="${SIDWAIT:-0}" sh "$SCRIPT" "$@"
}
reset_sid() {
  case "$1" in
    hc) echo s0 > "$TMP/state/plugharbor/hc-sessions/t3" ;;
    orca) echo s0 > "$TMP/state/plugharbor/orca-sessions/term_t1" ;;
    *) echo s0 > "$TMP/sid" ;;
  esac
}

for B in $BACKENDS; do
  echo "== 後端：$B =="
  # 情境 1：上一輪的 /clear 還留在畫面上，仍要等 session id 換了才算清掉
  reset_sid $B; rot $B swallow 繼續自動駕駛 "$TMP/log" || true
  check "$B 最後一行是完成" "$([ "$(tail -1 "$TMP/log")" = 完成 ]; echo $?)"
  check "$B 被吞掉的 /reload-plugins 有重送" "$([ "$(grep -c '^/reload-plugins$' "$TMP/sent")" -eq 2 ]; echo $?)"
  check "$B 接回訊息送到" "$(grep -qF '❯ 繼續自動駕駛' "$TMP/screen"; echo $?)"
  if [ $B = hc ]; then
    check "hc send 的環境沒有 HC_TERMINAL_ID" "$([ -s "$TMP/sendenv" ] && ! grep -qv '^\[\]$' "$TMP/sendenv"; echo $?)"
  fi

  # 情境 1b：長接回句在畫面上折行，仍只送一次
  LONG="讀 /a/很長的路徑/handoff.md，從「下一步」接著做；完工時照檔末刪掉它。"
  reset_sid $B; rot $B fold "$LONG" "$TMP/log" || true
  check "$B 折行的長句只送一次" "$([ "$(grep -cF '讀 /a/' "$TMP/sent")" -eq 1 ] && [ "$(tail -1 "$TMP/log")" = 完成 ]; echo $?)"

  # 情境 1c：第一個字後面就折行（路徑沒有空白、整段換到下一行），仍只送一次
  reset_sid $B; rot $B wrapword "$LONG" "$TMP/log" || true
  check "$B 首字後折行的長句只送一次" "$([ "$(grep -cF '讀 /a/' "$TMP/sent")" -eq 1 ] && [ "$(tail -1 "$TMP/log")" = 完成 ]; echo $?)"

  # 情境 2：不在 herdr／Herdr.app／Orca 內就不跑
  if env -u HERDR_ENV -u HERDR_PANE_ID -u HC_TERMINAL_ID -u ORCA_TERMINAL_HANDLE PATH="$BASEPATH" sh "$SCRIPT" 2>/dev/null; then r=1; else r=0; fi
  check "$B 沒有終端身分就退出" "$r"

  # 情境 3：/clear 一直沒生效 → 記失敗、不送後續
  reset_sid $B; rot $B noclear x "$TMP/log" || true
  check "$B /clear 失敗就停" "$(! grep -q reload "$TMP/sent"; echo $?)"
  check "$B log 記失敗" "$(grep -q '失敗：/clear' "$TMP/log"; echo $?)"

  # 情境 3b：session id 暫時讀不到（空字串）不算 /clear 成功
  reset_sid $B; rot $B blank x "$TMP/log" || true
  check "$B sid 讀空不算 /clear 成功" "$(! grep -q reload "$TMP/sent"; echo $?)"
  check "$B sid 讀空時 log 記失敗" "$(grep -q '失敗：/clear' "$TMP/log"; echo $?)"

  # 情境 3b2（issue 145）：/clear 已生效但新 session id 晚幾秒才記下 → 要等 id，不誤報失敗、/clear 只送一次
  reset_sid $B; SIDWAIT=5 rot $B slowid 繼續自動駕駛 "$TMP/log" || true
  check "$B id 晚到不誤報 /clear 失敗" "$([ "$(tail -1 "$TMP/log")" = 完成 ] && ! grep -q '失敗：/clear' "$TMP/log"; echo $?)"
  check "$B id 晚到時 /clear 只送一次" "$([ "$(grep -cx /clear "$TMP/sent")" -eq 1 ]; echo $?)"
  check "$B id 晚到不發失敗通知" "$([ ! -e "$TMP/notified" ]; echo $?)"

  # 情境 3c：背景 shell 還在跑，後端一直回 working，但畫面停在輸入框 → 照樣換新
  reset_sid $B; rot $B bgshell 繼續自動駕駛 "$TMP/log" || true
  check "$B 後端回 working、畫面停在輸入框時完成換新" "$([ "$(tail -1 "$TMP/log")" = 完成 ] && grep -qx /clear "$TMP/sent"; echo $?)"
  check "$B 換新成功不發通知" "$([ ! -e "$TMP/notified" ]; echo $?)"

  # 情境 3d～3g：回合進行中／畫面一直在變／停在對話框／讀不到畫面 → 不送 /clear，通知並喚醒本終端
  for m in busy anim blocked empty; do
    reset_sid $B; rot $B $m 繼續自動駕駛 "$TMP/log" || true
    check "$B $m 不送 /clear" "$(! grep -qx /clear "$TMP/sent" 2>/dev/null; echo $?)"
    check "$B $m log 最後一行記失敗" "$(tail -1 "$TMP/log" | grep -q '^失敗：等不到閒置'; echo $?)"
    check "$B $m 發系統通知" "$([ -s "$TMP/notified" ]; echo $?)"
    if [ "$B $m" = "orca blocked" ] || [ "$B $m" = "orca empty" ]; then
      # Orca 不會替我們擋對話框，讀不到畫面就分不出有沒有：一個字都不能送
      check "orca $m 完全不送字" "$([ ! -e "$TMP/sent" ]; echo $?)"
    else
      check "$B $m 送喚醒訊息（附接回句）" "$(grep '^\[self-rotate' "$TMP/sent" 2>/dev/null | grep -q 繼續自動駕駛; echo $?)"
    fi
  done
done

reset_sid orca; CODEX_THREAD_ID=s0 rot orca codex 接續測試 "$TMP/log" || true
check "Codex 只送一次新對話與接續句" "$([ "$(cat "$TMP/sent")" = "$(printf '/clear\n接續測試')" ] && [ "$(tail -1 "$TMP/log")" = 完成 ]; echo $?)"
reset_sid orca; CODEX_THREAD_ID=s0 rot orca unchanged 接續測試 "$TMP/log" || true
check "Codex 未換畫面不重送" "$([ "$(cat "$TMP/sent")" = /clear ]; echo $?)"
reset_sid orca; CODEX_THREAD_ID=s0 rot orca noid 接續測試 "$TMP/log" || true
check "Codex 接續句只送一次且舊 id 不算成功" "$([ "$(grep -cx 接續測試 "$TMP/sent")" = 1 ] && grep -q '失敗：未確認新 session id' "$TMP/log"; echo $?)"
for m in disconnected blocked empty draft worktree; do
  reset_sid orca; CODEX_THREAD_ID=s0 rot orca "$m" 接續測試 "$TMP/log" || true
  check "Codex $m 不打字" "$([ ! -s "$TMP/sent" ]; echo $?)"
done
reset_sid orca; CODEX_THREAD_ID=other rot orca codex 接續測試 "$TMP/log" || true
check "Codex 換過對話通知失敗" "$([ -s "$TMP/notified" ]; echo $?)"
check "Codex 換過對話不打字" "$([ ! -s "$TMP/sent" ]; echo $?)"

# orca 專屬
reset_sid orca; rot orca swallow /clear後的接回句 "$TMP/log" || true
check "orca 呼叫都帶 MSYS_NO_PATHCONV=1" "$([ -s "$TMP/pathconv" ] && ! grep -qvx 1 "$TMP/pathconv"; echo $?)"

# 沒有狀態檔（session 比記 id 的 hook 早開）：先 /reload-plugins 換上新 hook，再 /clear，以「檔案出現」認定清掉了
rm -f "$TMP/state/plugharbor/orca-sessions/term_t1"; rot orca nostate 繼續自動駕駛 "$TMP/log" || true
check "沒有狀態檔也完成換新" "$([ "$(tail -1 "$TMP/log")" = 完成 ]; echo $?)"
check "沒有狀態檔時先 /reload-plugins 再 /clear" "$([ "$(head -2 "$TMP/sent" | tr '\n' ' ')" = "/reload-plugins /clear " ]; echo $?)"
check "沒有狀態檔時 /clear 只送一次" "$([ "$(grep -cx /clear "$TMP/sent")" -eq 1 ]; echo $?)"

rm -f "$TMP/state/plugharbor/orca-sessions/term_t1"; rot orca nohook x "$TMP/log" || true
check "hook 一直記不到 id 時不送接回句" "$(! grep -qx x "$TMP/sent"; echo $?)"
check "hook 一直記不到 id 時 log 記失敗" "$(grep -q '^失敗：/clear' "$TMP/log"; echo $?)"

reset_sid orca; rot orca noscreen x "$TMP/log" || true
check "screen-unavailable 不送 /clear" "$(! grep -qx /clear "$TMP/sent" 2>/dev/null; echo $?)"

reset_sid orca; rot orca flaky x "$TMP/log" || true
check "查不出是否停在對話框時完全不送字" "$([ ! -e "$TMP/sent" ]; echo $?)"

# mux 後端優先：Orca 裡跑 herdr 時不碰 orca
reset_sid herdr; rm -f "$TMP/calls"
env -u HC_TERMINAL_ID PATH="$BASEPATH" STUB_DIR="$TMP" STUB_MODE=swallow SIDFILE="$TMP/sid" HERDR_ENV=1 HERDR_PANE_ID=wX:p1 \
  ORCA_TERMINAL_HANDLE=term_t1 ROTATE_DELAY=0 ROTATE_IDLE_TIMEOUT=1 ROTATE_CHECK=1 ROTATE_SETTLE=0 sh "$SCRIPT" x "$TMP/log" 2>/dev/null || true
check "herdr 後端時不呼叫 orca" "$(! grep -q '^orca ' "$TMP/calls" 2>/dev/null; echo $?)"

# 情境 4：hc 的 core 沒跑 → 不得呼叫任何 hc
if [ "$BACKENDS" != orca ]; then
  reset_sid hc; CORE="$TMP/nosock" rot hc swallow x "$TMP/log" || true
  check "core 沒跑時不呼叫 hc" "$(! grep -q '^hc ' "$TMP/calls" 2>/dev/null; echo $?)"
  check "core 沒跑時 log 記失敗" "$(grep -q '^失敗：' "$TMP/log"; echo $?)"
  check "core 沒跑時仍發系統通知" "$([ -s "$TMP/notified" ]; echo $?)"
fi

# 啟動前確認找得到自己的終端（2026-12-22：Codex 沿用已關閉終端的 ID，回報已交接後腳本才失敗）。
# 用獨立的假 mux，三個平台都跑得到 mux 後端。
mkdir -p "$TMP/handoff/scripts" "$TMP/agent-dispatch/scripts"
cp "$SCRIPT" "$TMP/handoff/scripts/"
cat > "$TMP/agent-dispatch/scripts/mux.py" <<'PY'
import json, os, sys
from pathlib import Path
calls = Path(__file__).with_name("calls")
cmd = sys.argv[1]
with calls.open("a", encoding="utf-8") as f: f.write(cmd + "\n")
if cmd == "env": print(json.dumps({"backend": "hc", "self": "t1"}))
if cmd == "alive": print(json.dumps({"alive": os.environ["CASE"] == "live"}))
if cmd == "session": print(json.dumps({"session": "s-mine"}))
PY
pre() {  # CASE 參數…
  rm -f "$TMP/agent-dispatch/scripts/calls" "$TMP/notified" "$TMP/pre.log"
  local c="$1"; shift
  CASE="$c" PATH="$BASEPATH" ROTATE_DELAY=0 ROTATE_IDLE_TIMEOUT=2 sh "$TMP/handoff/scripts/self-rotate.sh" "$@" 2>"$TMP/pre.err"
}
calls() { grep -cx "$1" "$TMP/agent-dispatch/scripts/calls" || true; }
if pre live --check; then r=0; else r=1; fi
check "--check 找得到終端回 0 且不送字" "$([ $r = 0 ] && [ "$(calls send)" = 0 ] && [ "$(calls wait)" = 0 ]; echo $?)"
if pre stale --check; then r=1; else r=0; fi
check "--check 找不到終端回非 0、印原因、不送字不通知" "$([ $r = 0 ] && grep -q '找不到自己的終端' "$TMP/pre.err" && [ "$(calls send)" = 0 ] && [ ! -e "$TMP/notified" ]; echo $?)"
if CODEX_THREAD_ID=s-mine pre live --check; then r=0; else r=1; fi
check "--check Codex session 相符回 0" "$r"
if CODEX_THREAD_ID=s-other pre live --check; then r=1; else r=0; fi
check "--check 終端屬於別的 Codex session 回非 0、不送字" "$([ $r = 0 ] && grep -q '原 session id 不符' "$TMP/pre.err" && [ "$(calls send)" = 0 ]; echo $?)"
pre stale 接續 "$TMP/pre.log" || true
check "找不到終端時不等閒置、不回報完成" "$([ "$(calls wait)" = 0 ] && tail -1 "$TMP/pre.log" | grep -q '^失敗：找不到自己的終端'; echo $?)"
if command -v osascript >/dev/null 2>&1; then
  check "找不到終端時發系統通知" "$([ -s "$TMP/notified" ]; echo $?)"
fi

exit $fail
