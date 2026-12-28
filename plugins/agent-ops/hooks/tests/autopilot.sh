#!/bin/sh
# autopilot hook：實際經 hooks.json 的啟動殼（run-py.sh）餵事件。狀態、mux、通知全導到暫存目錄。
set -u
HOOKS="$(cd "$(dirname "$0")/.." && pwd)"
PY=; for c in python3 python; do "$c" -c "" 2>/dev/null && { PY="$(command -v "$c")"; break; }; done  # Windows 的 python3 可能是 Store 空殼，要實跑
T="$(mktemp -d)"; LIVE=; trap '[ -n "$LIVE" ] && { kill "$LIVE" && wait "$LIVE"; } 2>/dev/null; rm -rf "$T"' EXIT
# Git Bash：寫進 JSON 與環境變數的路徑要是 Windows 原生 python 讀得到的形式；放進 PATH 的要保持 POSIX
U="$T"; command -v cygpath >/dev/null 2>&1 && T="$(cygpath -m "$T")"
export HOME="$T/home" USERPROFILE="$T/home" AUTOPILOT_STATE_DIR="$T/state" AUTOPILOT_CHECK=0.2
unset ORCA_TERMINAL_HANDLE
export AUTOPILOT_MUX="$T/mux.py" AUTOPILOT_NOTIFY="$T/notify.py" LOGF="$T/calls"
cat > "$T/mux.py" <<'P'
import os, sys
if sys.argv[1] == "env": print('{"backend":"none","self":null}' if os.environ.get("MUX_NONE") else '{"backend":"herdr","self":"p1"}')
elif sys.argv[1] == "wait":
    import json, time, glob
    time.sleep(float(os.environ.get("PANE_SLEEP", "0")))
    if os.environ.get("PANE_PAUSE"):  # 查詢期間使用者暫停
        for f in glob.glob(os.path.join(os.environ["AUTOPILOT_STATE_DIR"], "*.json")):
            st = json.load(open(f)); st["paused"] = True; json.dump(st, open(f, "w"))
    print('{"status":"%s"}' % os.environ.get("PANE_STATUS", "idle"))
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
i=0; for c in 'cat .tmp/a/plan.md 2>/dev/null' 'head -5 .tmp/a/plan.md > /tmp/out.txt' 'cat .tmp/a/plan.md 2>&1 | tee /tmp/out.txt' 'L=.tmp/a/plan.md; cat $L >/dev/null' 'echo x >> .tmp/b/plan.md; cat .tmp/a/plan.md'; do
  i=$((i+1)); ev PostToolUse "ro$i" "\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"$c\"}" >/dev/null
  [ ! -e "$T/state/ro$i.json" ] && ok "只讀帳本、寫到別處不啟用：$c" || no "只讀帳本、寫到別處不啟用：$c"
done
i=0; for c in 'echo x >> .tmp/a/plan.md' 'echo x >>.tmp/a/plan.md 2>/dev/null' "echo x >> '.tmp/a/plan.md'" 'echo x | tee -a .tmp/a/plan.md' "sed -i 's|a|b|' .tmp/a/plan.md" 'L=.tmp/a/plan.md; echo x >> $L' 'D=.tmp/a; echo x >> ${D}/plan.md' 'cat >> .tmp/a/plan.md <<E\nx\nE'; do
  i=$((i+1)); ev PostToolUse "wr$i" "\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"$c\"}" >/dev/null
  [ -e "$T/state/wr$i.json" ] && ok "用指令寫帳本會啟用：$c" || no "用指令寫帳本會啟用：$c"
done
ev PostToolUse s2 '"tool_name":"Write","tool_input":{"file_path":".tmp/a/plan.md"}' >/dev/null
has "寫帳本即啟用，專案設定覆寫門檻" "$(ev PostToolUse s2 "$commit")" '50000'
ev UserPromptSubmit s2 '"prompt":"暫停"' >/dev/null
empty "暫停後停用" "$(ev PostToolUse s2 "$commit")"
ev PostToolUse s2 '"tool_name":"Write","tool_input":{"file_path":".tmp/a/plan.md"}' >/dev/null
empty "暫停後寫帳本不重新啟用" "$(ev PostToolUse s2 "$commit")"

has "壞輸入：不攔截但看得到" "$(echo 'not json' | sh "$HOOKS/run-py.sh" autopilot.py; echo "rc=$?")" 'systemMessage'
has "壞輸入：exit 0" "$(echo 'not json' | sh "$HOOKS/run-py.sh" autopilot.py >/dev/null; echo "rc=$?")" 'rc=0'
mkdir -p "$T/bad"; printf '#!/bin/sh\nexit 1\n' > "$T/bad/python3"; cp "$T/bad/python3" "$T/bad/python"; chmod +x "$T/bad/"*
has "直譯器起不來：exit 0" "$(echo '{}' | PATH="$U/bad:/usr/bin:/bin" MSYSTEM= /bin/sh "$HOOKS/run-py.sh" autopilot.py; echo "rc=$?")" 'rc=0'

# 看門狗
echo '{"idle_minutes":0.01,"max_wakes":1}' > "$T/proj/.plugharbor/autopilot.json"
waitfor() { i=0; while [ $i -lt 50 ]; do grep -q "$1" "$LOGF" 2>/dev/null && return 0; sleep 0.2; i=$((i+1)); done; return 1; }
# 清 LOGF 前先等前一案的看門狗發完最後通知（到上限那則）並結束；Windows 起程序慢，那則會落進下一案的紀錄（#82）
drain() { waitfor "不再喚醒" || no "前一案的看門狗沒結束"; }
rm -f "$T/state/"*.json "$LOGF"
ev UserPromptSubmit w1 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w1 >/dev/null
waitfor "mux send p1" && ok "閒置超過 N 分鐘會喚醒 pane" || no "閒置超過 N 分鐘會喚醒 pane"
waitfor "notify" && ok "同時發系統通知" || no "同時發系統通知"
drain; : > "$LOGF"; ev UserPromptSubmit w1 '"prompt":"[autopilot 看門狗訊息，不是使用者] 繼續自動駕駛"' >/dev/null; ev Stop w1 >/dev/null
waitfor "不再喚醒" && ok "到上限只通知" || no "到上限只通知"
grep -q "mux send" "$LOGF" && no "到上限不再打字" || ok "到上限不再打字"

# 背景回報與跨 session 訊息：不歸零喚醒次數（開頭字樣取自真實 hook 輸入）
for p in '<task-notification>\\n<task-id>b1</task-id>' '<cross-session-message from=x>\\n繼續自動駕駛\\n</cross-session-message>'; do
  : > "$LOGF"; ev UserPromptSubmit w1 "\"prompt\":\"$p\"" >/dev/null; ev Stop w1 >/dev/null
  waitfor "不再喚醒" && ! grep -q "mux send" "$LOGF" && ok "背景回報不歸零：${p%%[\\ >]*}" || no "背景回報不歸零：${p}：$(cat "$LOGF")"
done
: > "$LOGF"; ev PostToolUse w1 "$commit" >/dev/null; ev Stop w1 >/dev/null
waitfor "mux send p1" && ok "commit 有進展才歸零" || no "commit 有進展才歸零"
drain; : > "$LOGF"; ev UserPromptSubmit w1 '"prompt":"看一下進度"' >/dev/null; ev Stop w1 >/dev/null
waitfor "mux send p1" && ok "使用者打字歸零" || no "使用者打字歸零"
drain

# 帳本最後一行寫了「模式結束」：沒有事要做，不再喚醒（idle 0.6 秒，等 3 秒）
: > "$LOGF"; rm -f "$T/state/"*.json
printf '模式＝自動駕駛\n- 模式結束：roadmap 全部完成\n' > "$T/proj/.tmp/a/plan.md"
ev UserPromptSubmit w7 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w7 >/dev/null
sleep 3; [ ! -s "$LOGF" ] && ok "模式結束不喚醒也不通知" || no "模式結束不喚醒也不通知：$(cat "$LOGF")"
printf '模式＝自動駕駛\n- 模式結束\n- 使用者追加一段\n' > "$T/proj/.tmp/a/plan.md"
ev Stop w7 >/dev/null
waitfor "mux send p1" && ok "結束後又有新紀錄照常喚醒" || no "結束後又有新紀錄照常喚醒"
drain
printf '模式＝自動駕駛\n' > "$T/proj/.tmp/a/plan.md"

# subagent 在跑：交回時會有新回合，不靠看門狗喚醒（idle 0.6 秒，等 3 秒）
: > "$LOGF"; rm -f "$T/state/"*.json
ev UserPromptSubmit w8 '"prompt":"繼續自動駕駛"' >/dev/null
ev Stop w8 '"stop_hook_active":true,"background_tasks":[{"type":"subagent","id":"a1","status":"running"}]' >/dev/null
sleep 3; [ ! -s "$LOGF" ] && ok "subagent 在跑：不喚醒" || no "subagent 在跑：不喚醒：$(cat "$LOGF")"
ev Stop w8 '"stop_hook_active":true,"background_tasks":[{"type":"shell","id":"b1","status":"running"},{"type":"subagent","id":"a1","status":"completed"}]' >/dev/null
waitfor "mux send p1" && ok "只剩 shell 或已完成的 subagent：照常喚醒" || no "只剩 shell 或已完成的 subagent：照常喚醒"
drain

# 以下要在看門狗到期前送完取消事件：Windows 每個事件起程序要數百毫秒，idle 放寬到 3 秒
echo '{"idle_minutes":0.05,"max_wakes":1}' > "$T/proj/.plugharbor/autopilot.json"
: > "$LOGF"; rm -f "$T/state/"*.json
ev UserPromptSubmit w2 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w2 >/dev/null
ev UserPromptSubmit w2 '"prompt":"看一下進度"' >/dev/null
sleep 5; [ ! -s "$LOGF" ] && ok "有動靜就解除" || no "有動靜就解除：$(cat "$LOGF")"

ev Stop w2 >/dev/null; ev SessionEnd w2 '"reason":"clear"' >/dev/null
sleep 0.1; ev UserPromptSubmit w3 '"prompt":"繼續自動駕駛"' >/dev/null
sleep 5; [ ! -s "$LOGF" ] && [ ! -e "$T/state/w2.json" ] && ok "換新成功：舊看門狗收掉" || no "換新成功：舊看門狗收掉：$(cat "$LOGF")"

rm -f "$T/state/"*.json; : > "$LOGF"
ev UserPromptSubmit w4 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w4 >/dev/null; ev SessionEnd w4 '"reason":"clear"' >/dev/null
waitfor "mux send p1" && ok "換新沒接上：喚醒" || no "換新沒接上：喚醒"
drain; [ ! -e "$T/state/w4.json" ] && ok "放棄喚醒後不留 /clear 前的狀態" || no "放棄喚醒後不留 /clear 前的狀態"

rm -f "$T/state/"*.json; : > "$LOGF"
ev UserPromptSubmit w5 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w5 >/dev/null; ev SessionEnd w5 '"reason":"prompt_input_exit"' >/dev/null
sleep 5; [ ! -s "$LOGF" ] && ok "結束 session 不喚醒" || no "結束 session 不喚醒：$(cat "$LOGF")"
rm -f "$T/state/"*.json; : > "$LOGF"
ev UserPromptSubmit w6 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w6 >/dev/null; ev SessionEnd w6 '"reason":"clear"' >/dev/null
ev UserPromptSubmit w7 '"prompt":"暫停"' >/dev/null
sleep 5; [ ! -s "$LOGF" ] && ok "/clear 後暫停：前代看門狗撤掉" || no "/clear 後暫停：前代看門狗撤掉：$(cat "$LOGF")"
# /clear 後使用者在同一終端做別的事：前代看門狗撤掉，不會喚醒、也不會把新對話登記成自動駕駛
rm -f "$T/state/"*.json; : > "$LOGF"
ev UserPromptSubmit w9 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w9 >/dev/null; ev SessionEnd w9 '"reason":"clear"' >/dev/null
ev UserPromptSubmit n1 '"prompt":"讀 handoff.md，接著做"' >/dev/null
sleep 5; [ ! -s "$LOGF" ] && [ ! -e "$T/state/w9.json" ] && [ ! -e "$T/state/n1.json" ] && ok "/clear 後改做別的事：前代看門狗撤掉" || no "/clear 後改做別的事：前代看門狗撤掉：$(cat "$LOGF")"
# /resume 回到 /clear 過的對話：又活了，不得當成前代撤掉
rm -f "$T/state/"*.json; : > "$LOGF"
ev UserPromptSubmit w11 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w11 >/dev/null; ev SessionEnd w11 '"reason":"clear"' >/dev/null
ev UserPromptSubmit w11 '"prompt":"看一下進度"' >/dev/null; ev UserPromptSubmit n3 '"prompt":"回答一個問題"' >/dev/null
[ -e "$T/state/w11.json" ] && ok "resume 回來的對話不被撤" || no "resume 回來的對話不被撤"
# 沒 /clear 過的 session 還活著（例如同終端裡另起的 claude -p），不得撤它的看門狗
rm -f "$T/state/"*.json; : > "$LOGF"
ev UserPromptSubmit w10 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop w10 >/dev/null
ev UserPromptSubmit n2 '"prompt":"回答一個問題"' >/dev/null
[ -e "$T/state/w10.json" ] && waitfor "mux send p1" && ok "同終端的另一個對話不撤還活著的看門狗" || no "同終端的另一個對話不撤還活著的看門狗"
drain
rm -f "$T/state/"*.json
mkdir -p "$T/state/lock"; touch -t 202001010000 "$T/state/lock"
ev UserPromptSubmit l1 '"prompt":"繼續自動駕駛"' >/dev/null; [ -e "$T/state/l1.json" ] && ok "殘留的舊鎖會清掉" || no "殘留的舊鎖會清掉"
mkdir -p "$T/state/lock"
has "拿不到鎖：不硬闖且看得到" "$(ev UserPromptSubmit l2 '"prompt":"繼續自動駕駛"')" 'TimeoutError'
[ ! -e "$T/state/l2.json" ] && [ -d "$T/state/lock" ] && ok "不寫 state、不拆別人的鎖" || no "不寫 state、不拆別人的鎖"
rmdir "$T/state/lock"
# 不閒置：有 worker 在跑時，帳本最後一行不合格就擋下結束回合
rm -f "$T/state/"*.json "$T/proj/.plugharbor/autopilot.json"
rm -rf "$T/proj/.tmp"; L="$T/proj/.tmp/a"; mkdir -p "$L/bg/w-r1"
# status.json 的 pid 要是 python 看得到的（Git Bash 的 $$ 不是 Windows pid）
"$PY" -c 'import os,time; print(os.getpid(), flush=True); time.sleep(120)' > "$T/live.pid" & LIVE=$!
i=0; while [ ! -s "$T/live.pid" ] && [ $i -lt 50 ]; do sleep 0.1; i=$((i+1)); done; ALIVE="$(tr -d '\r\n' < "$T/live.pid")"
bgst() { printf '{"state":"%s","pid":%s,"startedAt":"2099-01-01T00:00:00Z"}\n' "$1" "$2" > "$L/bg/w-r1/status.json"; }
ledger() { printf '模式＝自動駕駛\n%s\n' "$1" > "$L/plan.md"; }
stop() { OUT="$(ev Stop g1 "\"stop_hook_active\":${ACTIVE:-false},\"background_tasks\":${TASKS:-[]}" 2>"$T/err")"; RC=$?; ERR="$(cat "$T/err")"; }
blocks() { stop; [ $RC = 2 ] && case "$ERR" in *先挑空檔*) ok "$1" ;; *) no "$1：$ERR" ;; esac || no "$1：rc=$RC $OUT $ERR"; }
passes() { stop; [ $RC = 0 ] && ok "$1" || no "$1：rc=$RC $ERR"; }
warns() { stop; [ $RC = 0 ] && has "$1" "$OUT" 'systemMessage' || no "$1：rc=$RC $ERR"; }
ledger '- 派 worker w-r1'
ev UserPromptSubmit g1 '"prompt":"繼續自動駕駛"' >/dev/null
bgst running "$ALIVE"
blocks "背景 worker 在跑、帳本沒有空檔紀錄：擋下"
ACTIVE=true; export ACTIVE; passes "stop_hook_active：放行"; unset ACTIVE
bgst done $$; passes "worker 全部交回（只剩等 CI）：放行"
bgst running 99999999; passes "監督程序已死的 running 不算：放行"
bgst done $$
TASKS='[{"type":"subagent","status":"running","id":"a"}]'; export TASKS; blocks "Agent subagent 在跑：擋下"; unset TASKS
TASKS='[{"type":"shell","status":"running","id":"b","command":"ci-wait"}]'; export TASKS; passes "只有背景 shell（等 CI／閘門）：放行"; unset TASKS
ev PostToolUse g1 '"tool_name":"Bash","tool_input":{"command":"python3 mux.py spawn --name w"},"tool_response":{"stdout":"{\"id\": \"p9\", \"visible\": true}"}' >/dev/null
PANE_STATUS=working; export PANE_STATUS; blocks "pane worker 工作中：擋下"; unset PANE_STATUS
PANE_STATUS=timeout; export PANE_STATUS; blocks "pane worker 等待逾時（仍在做）：擋下"; unset PANE_STATUS
PANE_STATUS=idle; export PANE_STATUS; passes "pane worker 閒置：放行"; unset PANE_STATUS
bgst running "$ALIVE"
ledger '- 12-05 20:00 等待工作｜abc123｜阻塞｜缺 s2 的設計 spec'
passes "寫明具體阻塞：放行"
ledger '等待工作｜abc123｜問使用者｜匯出上限要幾筆'
passes "在等使用者回答：放行"
ledger '等待工作｜abc123｜選定｜寫 s3 驗收案例｜唯讀｜產出=cases.md'
blocks "選定任務但產出檔不存在：擋下"
echo x > "$L/cases.md"; touch -t 202001010000 "$L/cases.md"
blocks "選定任務但本回合沒動過：擋下"
touch "$L/cases.md"; passes "選定任務且本回合動過：放行"
ledger '等待工作｜abc123｜選定｜x｜唯讀｜產出=plan.md'
blocks "拿帳本自己當產出：擋下"
bgst done $$
PANE_STATUS=error; export PANE_STATUS; warns "pane 狀態查詢失敗：放行並提示"; unset PANE_STATUS
echo '{"state":"running"}' > "$L/bg/w-r1/status.json"
warns "running 卻沒有 pid：放行並提示"
bgst done $$
for p in p10 p11 p12; do ev PostToolUse g1 "\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"mux.py spawn\"},\"tool_response\":{\"stdout\":\"{\\\"id\\\": \\\"$p\\\", \\\"visible\\\": true}\"}" >/dev/null; done
began=$(date +%s); PANE_SLEEP=30; export PANE_SLEEP; warns "後端卡住：在 hook 逾時內放行並提示"; unset PANE_SLEEP
[ $(($(date +%s) - began)) -lt 13 ] && ok "總等待低於 hook 逾時" || no "總等待低於 hook 逾時：$(($(date +%s) - began)) 秒"
bgst running "$ALIVE"
PANE_PAUSE=1; export PANE_PAUSE; passes "查詢期間被暫停：不擋"; unset PANE_PAUSE
ev UserPromptSubmit g1 '"prompt":"繼續自動駕駛"' >/dev/null
ledger '等待工作｜abc123｜阻塞｜'
blocks "格式漂移（阻塞原因空白）：擋一次"
has "格式漂移的訊息附正確格式" "$ERR" '格式認不得'
ledger '- 等待工作＝s2eb1-impl｜選定任務＝無'
blocks "格式漂移（舊寫法）：擋一次"
ACTIVE=true; export ACTIVE; passes "格式漂移＋stop_hook_active：放行"; unset ACTIVE
for line in '等待工作｜abc123｜阻塞｜缺 spec' '等待工作｜abc123｜問使用者｜上限幾筆'; do
  ledger "$line"; touch -t 202001010000 "$L/plan.md"
  blocks "上一回合留下的行不放行：$line"
  touch "$L/plan.md"; passes "本回合寫的行放行：$line"
done
ledger '- 派 worker w-r1'
echo '{bad' > "$L/bg/w-r1/status.json"
warns "壞的 status.json：放行並提示"
bgst running "$ALIVE"
has "壞的 hook 輸入：放行並提示" "$(echo '{"hook_event_name":"Stop",' | sh "$HOOKS/run-py.sh" autopilot.py; echo "rc=$?")" 'systemMessage'
rm "$L/plan.md"
TASKS='[{"type":"subagent","status":"running","id":"a"}]'; export TASKS; warns "帳本不存在：放行並提示"; unset TASKS
ledger '- 派 worker w-r1'
ev UserPromptSubmit g1 '"prompt":"暫停"' >/dev/null
passes "暫停後不擋"
ev Stop g2 '"background_tasks":[{"type":"subagent","status":"running"}]' >/dev/null && ok "一般 session 不擋" || no "一般 session 不擋"

# 接回帶帳本路徑：多份未結案帳本時，沒指定就擋下
rm -rf "$T/proj/.tmp"; rm -f "$T/state/"*.json; mkdir -p "$T/proj/.tmp/x" "$T/proj/.tmp/y"
printf '模式＝自動駕駛\n- a\n' > "$T/proj/.tmp/x/plan.md"; printf '模式＝自動駕駛\n- b\n' > "$T/proj/.tmp/y/plan.md"
ev UserPromptSubmit r1 '"prompt":"繼續自動駕駛"' >/dev/null 2>"$T/err"; RC=$?
[ $RC = 2 ] && has "兩份未結案帳本、接回沒帶路徑：擋下" "$(cat "$T/err")" '沒指定' || no "兩份未結案帳本、接回沒帶路徑：擋下：rc=$RC"
[ ! -e "$T/state/r1.json" ] && ok "被擋的接回不啟用" || no "被擋的接回不啟用"
ev UserPromptSubmit r1 '"prompt":"繼續自動駕駛 .tmp/x/plan.md"' >/dev/null 2>"$T/err"; RC=$?
[ $RC = 0 ] && grep -Eq '"ledger": "[^"]*x(/|\\\\)plan\.md"' "$T/state/r1.json" && ok "帶了路徑：放行並記住帳本" || no "帶了路徑：放行：rc=$RC $(cat "$T/err")"
ev UserPromptSubmit r2 '"prompt":"繼續自動駕駛 .tmp/none/plan.md"' >/dev/null 2>"$T/err"; RC=$?
[ $RC = 2 ] && ok "路徑不是帳本：擋下" || no "路徑不是帳本：擋下：rc=$RC"
printf '模式＝自動駕駛\n模式結束\n' > "$T/proj/.tmp/y/plan.md"
ev UserPromptSubmit r3 '"prompt":"繼續自動駕駛"' >/dev/null 2>"$T/err"; RC=$?
[ $RC = 0 ] && ok "只剩一份未結案：不帶路徑放行" || no "只剩一份未結案：放行：rc=$RC $(cat "$T/err")"

# Orca：mux.py 認不出終端時用 orca terminal 叫醒本分頁
cat > "$T/orca.py" <<'P'
import json, os, sys
a = sys.argv[1:]
blocked = os.environ.get("ORCA_BLOCKED")  # 停在對話框：實測 wait 回 timeout，只能看畫面
if a[:2] == ["terminal", "wait"]:
    print('{"ok":false,"error":{"code":"timeout"}}' if blocked else '{"ok":true,"result":{"wait":{"satisfied":true}}}')
elif a[:2] == ["terminal", "read"]:
    tail = ["────────", " ❯ 1. Yes"] if blocked else ["────────", "❯ ", "────────"]
    print(json.dumps({"ok": True, "result": {"terminal": {"source": "screen", "tail": tail}}}))
else:
    open(os.environ["LOGF"], "a", encoding="utf-8").write("orca " + " ".join(a[:4]) + "\n"); print('{"ok":true,"result":{}}')
P
export TEAM_ORCA="$T/orca.py" MUX_NONE=1 ORCA_TERMINAL_HANDLE=term_w
kill "$LIVE" 2>/dev/null; rm -rf "$T/proj/.tmp"; rm -f "$T/state/"*.json "$T/state/log.txt"; : > "$LOGF"
echo '{"idle_minutes":0.01,"max_wakes":1}' > "$T/proj/.plugharbor/autopilot.json"
ev UserPromptSubmit o1 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop o1 >/dev/null
has "Orca：pane 記成本分頁" "$(cat "$T/state/o1.json")" '"orca:term_w"'
waitfor "orca terminal send --terminal term_w" && ok "Orca：閒置喚醒本分頁" || no "Orca：閒置喚醒本分頁：$(cat "$LOGF")"
drain
rm -f "$T/state/"*.json; : > "$LOGF"
rm -f "$T/state/log.txt"; : > "$LOGF"; ORCA_BLOCKED=1; export ORCA_BLOCKED
ev UserPromptSubmit o2 '"prompt":"繼續自動駕駛"' >/dev/null; ev Stop o2 >/dev/null
i=0; while [ $i -lt 50 ] && ! grep -q "喚醒 orca:term_w" "$T/state/log.txt" 2>/dev/null; do sleep 0.2; i=$((i+1)); done
has "Orca：停在對話框有記 log" "$(cat "$T/state/log.txt")" '畫面不在輸入框'
grep -q "orca terminal send" "$LOGF" && no "Orca：停在對話框不送字" || ok "Orca：停在對話框不送字"
unset ORCA_BLOCKED TEAM_ORCA MUX_NONE ORCA_TERMINAL_HANDLE

exit $FAIL
