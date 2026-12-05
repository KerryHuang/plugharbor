#!/bin/sh
# autopilot hook：實際經 hooks.json 的啟動殼（run-py.sh）餵事件。狀態、mux、通知全導到暫存目錄。
set -u
HOOKS="$(cd "$(dirname "$0")/.." && pwd)"
PY="$(command -v python3 || command -v python)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export HOME="$T/home" USERPROFILE="$T/home" AUTOPILOT_STATE_DIR="$T/state" AUTOPILOT_CHECK=0.2
export AUTOPILOT_MUX="$T/mux.py" AUTOPILOT_NOTIFY="$T/notify.py" LOGF="$T/calls"
cat > "$T/mux.py" <<'P'
import os, sys
if sys.argv[1] == "env": print('{"backend":"herdr","self":"p1"}')
else:
    open(os.environ["LOGF"], "a", encoding="utf-8").write("mux " + " ".join(sys.argv[1:3]) + "\n"); print("{}")
P
cat > "$T/notify.py" <<'P'
import os, sys
open(os.environ["LOGF"], "a", encoding="utf-8").write("notify " + sys.argv[1] + "\n")
P
FAIL=0
ok() { echo "ok - $1"; }
no() { echo "FAIL - $1"; FAIL=1; }
has() { case "$2" in *"$3"*) ok "$1" ;; *) no "$1：$2" ;; esac; }
empty() { [ -z "$2" ] && ok "$1" || no "$1：$2"; }

mkdir -p "$T/proj/.tmp/a" "$T/proj/.plugharbor"
usage() { printf '{"message":{"usage":{"input_tokens":1,"cache_read_input_tokens":%s}}}\n' "$1" > "$T/tr.jsonl"; }
ev() { # event sid 其他 JSON 欄位
  printf '{"hook_event_name":"%s","session_id":"%s","cwd":"%s","transcript_path":"%s"%s}' \
    "$1" "$2" "$T/proj" "$T/tr.jsonl" "${3:+,$3}" | sh "$HOOKS/run-py.sh" autopilot.py
}
commit='"tool_name":"Bash","tool_input":{"command":"git -C /x commit -m y"}'

usage 250000
empty "一般 session 超過門檻不注入" "$(ev PostToolUse s0 "$commit")"
ev Stop s0 >/dev/null; [ ! -e "$T/state/s0.json" ] && ok "一般 session 不留狀態" || no "一般 session 不留狀態"

ev UserPromptSubmit s1 '"prompt":"繼續自動駕駛"' >/dev/null
has "超過門檻的 commit 注入換手" "$(ev PostToolUse s1 "$commit")" '"additionalContext"'
empty "非 commit 指令不注入" "$(ev PostToolUse s1 '"tool_name":"Bash","tool_input":{"command":"git log --grep commit"}')"
empty "subagent 的 commit 不注入" "$(ev PostToolUse s1 "$commit,\"agent_id\":\"a\"")"
empty "引號裡的 git commit 不算" "$(ev PostToolUse s1 '"tool_name":"Bash","tool_input":{"command":"echo \"git commit\""}')"
has "--git-dir 帶路徑也認得" "$(ev PostToolUse s1 '"tool_name":"Bash","tool_input":{"command":"git --git-dir /r/.git commit -m x"}')" '"additionalContext"'
usage 100000
empty "低於門檻不注入" "$(ev PostToolUse s1 "$commit")"
ev PreCompact s1 '"trigger":"auto"' >/dev/null
has "自動壓縮後一律視為超過" "$(ev PostToolUse s1 "$commit")" '自動壓縮'

echo '{"ctx_limit":50000}' > "$T/proj/.plugharbor/autopilot.json"
printf '模式＝自動駕駛\n' > "$T/proj/.tmp/a/plan.md"
ev PostToolUse s2 '"tool_name":"Bash","tool_input":{"command":"cat .tmp/a/plan.md"}' >/dev/null
[ ! -e "$T/state/s2.json" ] && ok "只讀帳本不啟用" || no "只讀帳本不啟用"
ev PostToolUse s2 '"tool_name":"Write","tool_input":{"file_path":".tmp/a/plan.md"}' >/dev/null
has "寫帳本即啟用，專案設定覆寫門檻" "$(ev PostToolUse s2 "$commit")" '50000'
ev UserPromptSubmit s2 '"prompt":"暫停"' >/dev/null
empty "暫停後停用" "$(ev PostToolUse s2 "$commit")"
ev PostToolUse s2 '"tool_name":"Write","tool_input":{"file_path":".tmp/a/plan.md"}' >/dev/null
empty "暫停後寫帳本不重新啟用" "$(ev PostToolUse s2 "$commit")"

has "壞輸入：不攔截但看得到" "$(echo 'not json' | sh "$HOOKS/run-py.sh" autopilot.py; echo "rc=$?")" 'systemMessage'
has "壞輸入：exit 0" "$(echo 'not json' | sh "$HOOKS/run-py.sh" autopilot.py >/dev/null; echo "rc=$?")" 'rc=0'
mkdir -p "$T/bad"; printf '#!/bin/sh\nexit 1\n' > "$T/bad/python3"; cp "$T/bad/python3" "$T/bad/python"; chmod +x "$T/bad/"*
has "直譯器起不來：exit 0" "$(echo '{}' | PATH="$T/bad:/usr/bin:/bin" MSYSTEM= /bin/sh "$HOOKS/run-py.sh" autopilot.py; echo "rc=$?")" 'rc=0'

# 看門狗
echo '{"idle_minutes":0.01,"max_wakes":1}' > "$T/proj/.plugharbor/autopilot.json"
waitfor() { i=0; while [ $i -lt 50 ]; do grep -q "$1" "$LOGF" 2>/dev/null && return 0; sleep 0.2; i=$((i+1)); done; return 1; }
rm -f "$T/state/"*.json "$LOGF"
ev UserPromptSubmit w1 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w1 >/dev/null
waitfor "mux send p1" && ok "閒置超過 N 分鐘會喚醒 pane" || no "閒置超過 N 分鐘會喚醒 pane"
waitfor "notify" && ok "同時發系統通知" || no "同時發系統通知"
: > "$LOGF"; ev UserPromptSubmit w1 '"prompt":"[autopilot 看門狗訊息，不是使用者] 繼續自動駕駛"' >/dev/null; ev Stop w1 >/dev/null
waitfor "不再喚醒" && ok "到上限只通知" || no "到上限只通知"
grep -q "mux send" "$LOGF" && no "到上限不再打字" || ok "到上限不再打字"

: > "$LOGF"; rm -f "$T/state/"*.json
ev UserPromptSubmit w2 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w2 >/dev/null
ev UserPromptSubmit w2 '"prompt":"看一下進度"' >/dev/null
sleep 2; [ ! -s "$LOGF" ] && ok "有動靜就解除" || no "有動靜就解除：$(cat "$LOGF")"

ev Stop w2 >/dev/null; ev SessionEnd w2 '"reason":"clear"' >/dev/null
sleep 0.1; ev UserPromptSubmit w3 '"prompt":"繼續自動駕駛"' >/dev/null
sleep 2; [ ! -s "$LOGF" ] && [ ! -e "$T/state/w2.json" ] && ok "換新成功：舊看門狗收掉" || no "換新成功：舊看門狗收掉：$(cat "$LOGF")"

rm -f "$T/state/"*.json; : > "$LOGF"
ev UserPromptSubmit w4 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w4 >/dev/null; ev SessionEnd w4 '"reason":"clear"' >/dev/null
waitfor "mux send p1" && ok "換新沒接上：喚醒" || no "換新沒接上：喚醒"

rm -f "$T/state/"*.json; : > "$LOGF"
ev UserPromptSubmit w5 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w5 >/dev/null; ev SessionEnd w5 '"reason":"prompt_input_exit"' >/dev/null
sleep 2; [ ! -s "$LOGF" ] && ok "結束 session 不喚醒" || no "結束 session 不喚醒"
rm -f "$T/state/"*.json; : > "$LOGF"
ev UserPromptSubmit w6 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w6 >/dev/null; ev SessionEnd w6 '"reason":"clear"' >/dev/null
ev UserPromptSubmit w7 '"prompt":"暫停"' >/dev/null
sleep 2; [ ! -s "$LOGF" ] && ok "/clear 後暫停：前代看門狗撤掉" || no "/clear 後暫停：前代看門狗撤掉：$(cat "$LOGF")"
rm -f "$T/state/"*.json
mkdir -p "$T/state/lock"; touch -t 202001010000 "$T/state/lock"
ev UserPromptSubmit l1 '"prompt":"繼續自動駕駛"' >/dev/null; [ -e "$T/state/l1.json" ] && ok "殘留的舊鎖會清掉" || no "殘留的舊鎖會清掉"
mkdir -p "$T/state/lock"
has "拿不到鎖：不硬闖且看得到" "$(ev UserPromptSubmit l2 '"prompt":"繼續自動駕駛"')" 'TimeoutError'
[ ! -e "$T/state/l2.json" ] && [ -d "$T/state/lock" ] && ok "不寫 state、不拆別人的鎖" || no "不寫 state、不拆別人的鎖"
rmdir "$T/state/lock"
exit $FAIL
