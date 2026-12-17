#!/usr/bin/env bash
# context-size-reminder hook 驗證。
# HOME 一律導到暫存目錄，絕不碰真的 ~/.claude/context-reminder。
set -euo pipefail
PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fail() { echo "FAIL: $1"; exit 1; }

PY=""
for c in python3 python; do
  if "$c" -c "" >/dev/null 2>&1; then PY="$c"; break; fi
done
[ -n "$PY" ] || fail "找不到可執行的 python"

HOOK="$PLUGIN_DIR/hooks/context-size-reminder.py"
H="$TMP/home"; mkdir -p "$H"; T="$TMP/t.jsonl"
# Git Bash：路徑寫進 JSON 給原生 python 讀，要用 C:/ 寫法（MSYS 不會轉換 stdin 內容）
TJ="$T"; case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) TJ="$(cygpath -m "$T")" ;; esac
# 寫一筆主鏈 assistant（context＝cache_read），外加一筆更晚的 sidechain 大 context 當干擾
turn() {
  "$PY" -c 'import json,sys
n=int(sys.argv[1])
print(json.dumps({"type":"assistant","message":{"usage":{"input_tokens":2,"cache_read_input_tokens":n,"cache_creation_input_tokens":0}}}))
print(json.dumps({"type":"assistant","isSidechain":True,"message":{"usage":{"input_tokens":2,"cache_read_input_tokens":900000}}}))' "$1" >> "$T"
}
run() { printf '{"session_id":"s1","transcript_path":"%s","hook_event_name":"Stop"}' "$TJ" | HOME="$H" USERPROFILE="$H" "$PY" "$HOOK"; }

turn 120000; [ -z "$(run)" ] || fail "120K 不該提醒（也不該被 sidechain 900K 誤觸）"
turn 240000; [ -z "$(run)" ] || fail "240K 未達 250K 門檻不該提醒"
turn 260000; OUT="$(run)"; echo "$OUT" | grep -q '"systemMessage"' || fail "260K 應提醒"
echo "$OUT" | grep -q '260K' || fail "訊息應帶 260K：$OUT"
turn 320000; [ -z "$(run)" ] || fail "自動壓縮（約 367K）前只提醒一次，320K 不重複"
turn 366000; [ -z "$(run)" ] || fail "366K 仍在同一輪，不重複提醒"
turn 150000; [ -z "$(run)" ] || fail "壓縮後掉回門檻下不提醒"
turn 270000; [ -n "$(run)" ] || fail "壓縮後再長回 270K 應重新提醒"
OUT="$(echo 'not json' | HOME="$H" USERPROFILE="$H" "$PY" "$HOOK")"; RC=$?
[ "$RC" = 0 ] && [ -z "$OUT" ] || fail "壞輸入應靜默 exit 0"
OUT="$(printf '{"session_id":"s2","transcript_path":"%s/none.jsonl"}' "$TMP" | HOME="$H" USERPROFILE="$H" "$PY" "$HOOK")"
[ -z "$OUT" ] || fail "transcript 不存在應靜默"

# /handoff 建議只在找得到 agent-ops 的 handoff skill 時才出現（session-style 可單獨安裝）
runp() { printf '{"session_id":"%s","transcript_path":"%s","hook_event_name":"Stop"}' "$1" "$TJ" | CLAUDE_PLUGIN_ROOT="$2" HOME="$H" USERPROFILE="$H" "$PY" "$HOOK"; }
turn 500000
PL="$TMP/plugins"; mkdir -p "$PL/session-style"
OUT="$(runp s3 "$PL/session-style")"; echo "$OUT" | grep -q 'systemMessage' || fail "500K 應提醒：$OUT"
if echo "$OUT" | grep -q '/handoff'; then fail "沒有 agent-ops handoff 不該建議 /handoff：$OUT"; fi
mkdir -p "$PL/agent-ops/skills/handoff"; echo "# handoff" > "$PL/agent-ops/skills/handoff/SKILL.md"
OUT="$(runp s4 "$PL/session-style")"; echo "$OUT" | grep -q '/handoff' || fail "有 agent-ops handoff 應建議 /handoff：$OUT"

echo '{"type":"event_msg","payload":{"type":"token_count","info":{"last_token_usage":{"input_tokens":210000,"cached_input_tokens":209000},"total_token_usage":{"input_tokens":900000},"model_context_window":258400}}}' > "$T"
OUT="$(runp cx "$PL/session-style")"
echo "$OUT" | grep -q '210K' || fail "Codex 應依視窗提前提示，不能重算快取"
[ -z "$(runp cx "$PL/session-style")" ] || fail "不應重複提醒"
echo '{"type":"token_usage_record","payload":{"usage":{"input_tokens":12000},"thread_token_usage":{"input_tokens":800000}}}' >> "$T"
[ -z "$(runp cx2 "$PL/session-style")" ] || fail "不能拿累計用量判斷"
echo '{"type":"token_usage_record","payload":{"usage":{"input_tokens":212000}}}' >> "$T"
OUT="$(runp mixed "$PL/session-style")"
echo "$OUT" | grep -q '212K' || fail "最新用量須沿用前一筆視窗資訊"
echo '{"type":"compacted"}' >> "$T"
echo '{"type":"token_usage_record","payload":{"usage":{"input_tokens":260000}}}' >> "$T"
OUT="$(runp cx3 "$PL/session-style")"
echo "$OUT" | grep -q '260K' || fail "新版用量紀錄"
# 壓縮與用量門檻共用待辦；等候結束或下一輪再提醒，完成後停止。
pending() {
  printf '{"hook_event_name":"%s","session_id":"%s"}' "$1" "$2" |
    HOME="$H" USERPROFILE="$H" CLAUDE_PLUGIN_ROOT="$PL/session-style" "$PY" "$PLUGIN_DIR/hooks/$3.py"
}
OUT="$(pending UserPromptSubmit cx rotation)"
echo "$OUT" | grep -q 'UserPromptSubmit' || fail "用量待辦未保留"
[ -z "$(pending UserPromptSubmit other rotation)" ] || fail "待辦跨對話"
pending SessionStart compact1 compact-context >/dev/null
OUT="$(pending PostToolUse compact1 rotation)"
echo "$OUT" | grep -q 'PostToolUse' || fail "等候後未重查"
HOME="$H" USERPROFILE="$H" "$PY" "$PLUGIN_DIR/hooks/rotation.py" done compact1
[ -z "$(pending UserPromptSubmit compact1 rotation)" ] || fail "完成後還在提醒"
echo "PASS: context-reminder"
