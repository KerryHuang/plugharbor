#!/usr/bin/env bash
# stop-ledger hook 行為驗證（AC-04～08、13、14）：測試失敗收手擋一次、量測紀錄、輪替。
# HOME（與 USERPROFILE）導到暫存目錄，不碰真的 ~/.claude。
set -euo pipefail
PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fail() { echo "FAIL: $1"; exit 1; }
PY=""
for c in python3 python; do
  if "$c" -c "" >/dev/null 2>&1; then PY="$c"; break; fi
done
[ -n "$PY" ] || fail "找不到可執行的 python"
export HOME="$TMP/home" USERPROFILE="$TMP/home"; mkdir -p "$HOME"; unset CLAUDE_CONFIG_DIR
HOOK="$PLUGIN_DIR/hooks/stop-ledger.py"
T="$TMP/t.jsonl"
LEDGER="$HOME/.claude/feedback-loop/stops.jsonl"

# 依序寫入 transcript：u=使用者 prompt；a=assistant 文字；
# b:<id>:<指令>=Bash 呼叫；ok:<id>／err:<id>=該呼叫的 tool_result；
# q:<id>:<question>=AskUserQuestion；hk:<id>:<內容>=被 PreToolUse 擋下的 tool_result；sb=Stop 被擋附件
transcript() {
  "$PY" - "$T" "$@" <<'PYEOF'
import json, sys
out, items = sys.argv[1], sys.argv[2:]
def asst(block): return {"type": "assistant", "message": {"content": [block]}}
def res(i, err, text=""): return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": text, "is_error": err}]}}
with open(out, "w", encoding="utf-8") as fh:
    for it in items:
        k, _, rest = it.partition(":")
        if k == "u": rec = {"type": "user", "message": {"content": rest}}
        elif k == "a": rec = asst({"type": "text", "text": rest})
        elif k == "b":
            i, _, cmd = rest.partition(":")
            rec = asst({"type": "tool_use", "name": "Bash", "id": i, "input": {"command": cmd}})
        elif k == "ps":
            i, _, cmd = rest.partition(":")
            rec = asst({"type": "tool_use", "name": "PowerShell", "id": i, "input": {"command": cmd}})
        elif k == "sys": rec = {"type": "user", "promptSource": "system", "message": {"content": rest}}
        elif k == "meta": rec = {"type": "user", "isMeta": True, "message": {"content": rest}}
        elif k == "side":  # sidechain 的 Bash 呼叫與失敗結果（subagent 內部）
            i, _, cmd = rest.partition(":")
            rec = asst({"type": "tool_use", "name": "Bash", "id": i, "input": {"command": cmd}}); rec["isSidechain"] = True
        elif k == "sideerr":
            rec = res(rest, True, "Exit code 1"); rec["isSidechain"] = True
        elif k == "q":
            i, _, q = rest.partition(":")
            rec = asst({"type": "tool_use", "name": "AskUserQuestion", "id": i, "input": {"questions": [{"question": q}]}})
        elif k == "ok": rec = res(rest, False, "ok")
        elif k == "err": rec = res(rest, True, "Exit code 1\nFAILED")
        elif k == "hk":
            i, _, text = rest.partition(":")
            rec = res(i, True, text)
        elif k == "sb": rec = {"type": "attachment", "attachment": {"type": "hook_blocking_error", "hookEvent": "Stop"}}
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
PYEOF
}
run() { # $1=stop_hook_active(true/false)
  "$PY" -c 'import json,sys; print(json.dumps({"session_id":"s1","cwd":"/x","transcript_path":sys.argv[1],"stop_hook_active":sys.argv[2]=="true"}))' "$T" "$1" | "$PY" "$HOOK"
}
blocked() { echo "$1" | grep -q '"decision": "block"'; }

# AC-04 最後一次測試失敗就收手 → 擋
transcript "u:修 bug" "b:t1:python3 -m pytest -q" "err:t1" "a:測試失敗，請你看一下。"
OUT="$(run false)"; blocked "$OUT" || fail "AC-04 沒擋"
echo "$OUT" | grep -q "先修到綠燈" || fail "AC-04 理由沒有「先修到綠燈」"
# AC-05 失敗後修好
transcript "u:修 bug" "b:t1:python3 -m pytest -q" "err:t1" "b:t2:python3 -m pytest -q" "ok:t2" "a:✅ 完工"
OUT="$(run false)"; [ -z "$OUT" ] || fail "AC-05 修好後不該擋：$OUT"
# 先 a 失敗再 b 通過也放行
transcript "u:x" "b:t1:pytest tests/a" "err:t1" "b:t2:pytest tests/b" "ok:t2" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "不同測試通過也該放行：$OUT"
# AC-06 已擋過一次
transcript "u:修 bug" "b:t1:python3 -m pytest -q" "err:t1" "a:測試失敗"
OUT="$(run true)"; [ -z "$OUT" ] || fail "AC-06 stop_hook_active 不該再擋：$OUT"
# AC-07 非測試指令失敗
transcript "u:x" "b:t1:ls /nope" "err:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "AC-07 非測試指令不該擋：$OUT"
# AC-13 指令比對不誤中
transcript "u:x" "b:t1:grep pytest notes.md" "err:t1" 'b:t2:git commit -m "fix pytest"' "err:t2" 'b:t3:git commit -m "a && pytest"' "err:t3" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "AC-13 誤中：$OUT"
# 必修 1：引號內的運算子不切段；heredoc 內容不是指令
transcript "u:x" "b:t1:grep '&&' pytest" "err:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "引號內 && 不該切段：$OUT"
transcript "u:x" 'b:t1:grep "a; pytest" f.txt' "err:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "引號內 ; 不該切段：$OUT"
transcript "u:x" "$(printf 'b:t1:cat <<EOF > notes.md\npytest\nEOF\nfalse')" "err:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "heredoc 內容不該當指令：$OUT"
transcript "u:x" "b:t1:grep 'unterminated && pytest" "err:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "解析不了的指令應放行：$OUT"
transcript "u:x" 'b:t1:echo "a" && pytest -q' "err:t1" "a:done"
OUT="$(run false)"; blocked "$OUT" || fail "引號外 && 後的 pytest 應擋"
transcript "u:x" "$(printf 'b:t1:pytest -q <<EOF\nx\nEOF')" "err:t1" "a:done"
OUT="$(run false)"; blocked "$OUT" || fail "heredoc 指令本身是 pytest 應擋"
# 必修 2：node --test 只認 node 自己的選項位置
# 第二輪複審三個反例：多個 heredoc、註解內的分隔符、node 的 -- 選項終止符
transcript "u:x" "$(printf 'b:t1:cat <<A <<B\nB\npytest\nA\ntext\nB\nfalse')" "err:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "多個 heredoc 的內容不該算：$OUT"
transcript "u:x" "b:t1:grep needle /missing # ; pytest" "err:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "註解內的 pytest 不該算：$OUT"
transcript "u:x" "b:t1:node -- --test" "err:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "-- 之後的 --test 不該算：$OUT"
transcript "u:x" "b:t1:echo 'a#b' ; pytest" "err:t1" "a:done"
OUT="$(run false)"; blocked "$OUT" || fail "引號內的 # 不是註解，pytest 應擋"
# 第三輪核對反例：heredoc 後面成功的測試看不到時，要清掉先前的失敗
transcript "u:x" "b:t1:pytest -q" "err:t1" "$(printf 'b:t2:cat <<EOF\n說明\nEOF\npytest -q')" "ok:t2" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "heredoc 後成功的測試被略過、舊失敗殘留：$OUT"
transcript "u:x" "b:t1:node cli.js --test" "err:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "script 的 --test 參數不該算：$OUT"
transcript "u:x" "b:t1:node --test tests/" "err:t1" "a:done"
OUT="$(run false)"; blocked "$OUT" || fail "node --test 應擋"
transcript "u:x" "b:t1:node --no-warnings --test tests/" "err:t1" "a:done"
OUT="$(run false)"; blocked "$OUT" || fail "node 其他選項後的 --test 應擋"
# 建議項：PowerShell 工具、promptSource=system、sidechain
transcript "u:x" "ps:t1:dotnet test" "err:t1" "a:done"
OUT="$(run false)"; blocked "$OUT" || fail "PowerShell 工具的測試失敗應擋"
transcript "u:x" "b:t1:pytest" "err:t1" "sys:系統提示" "a:done"
OUT="$(run false)"; blocked "$OUT" || fail "promptSource=system 不該切斷回合"
transcript "u:x" "side:t1:pytest" "sideerr:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "sidechain 的失敗不該算：$OUT"
# 量測路徑不可寫（父層是一般檔案）：照常擋、照常放行
: > "$TMP/notdir"
transcript "u:x" "b:t1:pytest" "err:t1" "a:done"
OUT="$(CLAUDE_CONFIG_DIR="$TMP/notdir" run false)"; blocked "$OUT" || fail "路徑不可寫時應照常擋"
transcript "u:x" "a:done"
OUT="$(CLAUDE_CONFIG_DIR="$TMP/notdir" run false)"; [ -z "$OUT" ] || fail "路徑不可寫時應照常放行"
# 其他清單指令與切段：cd && 前綴、env 前綴、tests 底下的 .sh、validate.py、管線吞碼不擋
for CMD in "cd /a && pytest -q" "CI=1 npm run build" "bash plugins/x/hooks/tests/foo.sh" "python3 tools/validate.py" "node --test" "go test ./..." "cargo build" "python3 -m unittest discover"; do
  transcript "u:x" "b:t1:$CMD" "err:t1" "a:done"
  OUT="$(run false)"; blocked "$OUT" || fail "清單指令沒擋：$CMD"
done
transcript "u:x" "b:t1:pytest | tail" "ok:t1" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "管線吞碼（is_error 為假）不該擋"
# 上一回合的失敗不算：最後一則 prompt 之後才算
transcript "u:舊" "b:t1:pytest" "err:t1" "a:x" "u:新" "a:done"
OUT="$(run false)"; [ -z "$OUT" ] || fail "舊回合失敗不該算"

# AC-08 量測紀錄
rm -rf "$HOME/.claude"
transcript "u:做事" "q:q1:版面要不要縮小？要你決定：版面變小" "ok:q1" "b:g1:git add -A" "hk:g1:PreToolUse:Bash hook error: git-add-all：請逐檔 add" "sb" "a:⏳ 等外部：等 CI"
OUT="$(run false)"; [ -z "$OUT" ] || fail "AC-08 不該有輸出：$OUT"
"$PY" - "$LEDGER" <<'PYEOF' || fail "AC-08 量測紀錄不對"
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
assert len(rows) == 1, rows
r = rows[0]
assert r["event"] == "turn" and r["status"] == "⏳", r
assert r["ask_count"] == 1 and r["asks"][0]["kind"] == "decide" and r["asks"][0]["reason"] == "版面變小", r
assert r["pretooluse_blocks"] == 1 and r["pretooluse_blockers"] == ["git-add-all"], r
assert r["stop_blocks"] == 1 and r["fail_stop"] == "none" and r["stop_hook_active"] is False, r
PYEOF
# 失敗被擋時 fail_stop 記 blocked，再收一次記 released
rm -rf "$HOME/.claude"
transcript "u:x" "b:t1:pytest" "err:t1" "a:壞了"
run false >/dev/null; run true >/dev/null
"$PY" - "$LEDGER" <<'PYEOF' || fail "fail_stop 紀錄不對"
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
assert [r["fail_stop"] for r in rows] == ["blocked", "released"], rows
PYEOF
# 真實順序：擋下後 Claude Code 寫入 isMeta 的 Stop hook 回饋，它不切斷回合，再收一次仍記 released
rm -rf "$HOME/.claude"
transcript "u:x" "b:t1:pytest" "err:t1" "a:壞了"
run false >/dev/null
transcript "u:x" "b:t1:pytest" "err:t1" "a:壞了" "meta:Stop hook feedback: 先修到綠燈" "a:❌ 失敗：沒裝 pytest，卡在環境。"
OUT="$(run true)"; [ -z "$OUT" ] || fail "已擋過一次仍擋：$OUT"
"$PY" - "$LEDGER" <<'PYEOF' || fail "isMeta 回饋切斷回合，未記 released"
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
assert [r["fail_stop"] for r in rows] == ["blocked", "released"], rows
PYEOF
# 被 PreToolUse 擋下的提問不算成功送出
rm -rf "$HOME/.claude"
transcript "u:x" "q:q1:題目要你決定：x" "hk:q1:PreToolUse:AskUserQuestion hook error: ask-question-guard：太短" "a:done"
run false >/dev/null
"$PY" - "$LEDGER" <<'PYEOF' || fail "被擋的提問不該算成功送出"
import json, sys
r = json.loads(open(sys.argv[1], encoding="utf-8").readline())
assert r["ask_count"] == 0 and r["pretooluse_blockers"] == ["ask-question-guard"], r
PYEOF

# AC-14 超過 5 MB 輪替
rm -rf "$HOME/.claude"; mkdir -p "$(dirname "$LEDGER")"
"$PY" -c 'open(__import__("sys").argv[1],"w").write("x"*(5*1024*1024+10))' "$LEDGER"
transcript "u:x" "a:done"
run false >/dev/null
[ -f "$(dirname "$LEDGER")/stops.1.jsonl" ] || fail "AC-14 沒有 stops.1.jsonl"
[ "$(( $(wc -l < "$LEDGER") ))" = 1 ] || fail "AC-14 新檔不是只有一筆"
# 必修 3：輪替後舊代內容完整；鎖被佔用時照常放行、不寫入
[ "$(head -c 3 "$(dirname "$LEDGER")/stops.1.jsonl")" = "xxx" ] || fail "舊代內容不完整"
[ "$(wc -c < "$(dirname "$LEDGER")/stops.1.jsonl" | tr -d ' ')" = "$((5*1024*1024+10))" ] || fail "舊代大小不對"
if "$PY" -c "import fcntl" 2>/dev/null; then
  rm -rf "$HOME/.claude"; mkdir -p "$(dirname "$LEDGER")"
  "$PY" -c '
import fcntl, sys, time
f = open(sys.argv[1], "a+b"); fcntl.flock(f, fcntl.LOCK_EX); print("locked", flush=True); time.sleep(4)' "$(dirname "$LEDGER")/stops.lock" > "$TMP/locked" &
  HOLDER=$!
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do [ -s "$TMP/locked" ] && break; sleep 0.1; done
  transcript "u:x" "b:t1:pytest" "err:t1" "a:done"
  OUT="$(run false)"; blocked "$OUT" || fail "鎖被佔用時仍應照常擋"
  [ ! -s "$LEDGER" ] || fail "鎖被佔用時不該寫入"
  wait "$HOLDER" || true
fi
# 壞輸入 fail-open
OUT="$(echo 'not json' | "$PY" "$HOOK" 2>/dev/null)"; [ -z "$OUT" ] || fail "壞 stdin 不該輸出"
# CLAUDE_CONFIG_DIR 優先
transcript "u:x" "a:done"
CLAUDE_CONFIG_DIR="$TMP/cfg" run false >/dev/null
[ -f "$TMP/cfg/feedback-loop/stops.jsonl" ] || fail "CLAUDE_CONFIG_DIR 沒生效"

echo "PASS: stop-ledger"
