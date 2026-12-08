#!/bin/sh
# area_queue.py：依 area 列未完成項目與進行中批次。gh 用 AREA_QUEUE_GH 指到假腳本。
set -u
S="$(cd "$(dirname "$0")/.." && pwd)/scripts/area_queue.py"
PY=; for c in python3 python; do "$c" -c "" 2>/dev/null && { PY="$(command -v "$c")"; break; }; done  # Windows 的 python3 可能是 Store 空殼，要實跑
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
FAIL=0
ok() { echo "ok - $1"; }
no() { echo "FAIL - $1"; FAIL=1; }
has() { case "$2" in *"$3"*) ok "$1" ;; *) no "$1：$2" ;; esac; }
hasnt() { case "$2" in *"$3"*) no "$1：$2" ;; *) ok "$1" ;; esac; }
command -v cygpath >/dev/null 2>&1 && T="$(cygpath -m "$T")"
cat > "$T/items.json" <<'J'
[{"number":1,"title":"匯出漏欄位","labels":[{"name":"area:export"},{"name":"bug"}]},
 {"number":2,"title":"匯出編碼","labels":[{"name":"area:export"}]},
 {"number":3,"title":"清單排序","labels":[{"name":"area:list"}]},
 {"number":4,"title":"清單分頁","labels":[{"name":"area:list"}]},
 {"number":5,"title":"登入逾時","labels":[{"name":"area:auth"}]},
 {"number":6,"title":"沒標籤","labels":[]}]
J
cat > "$T/gh.py" <<'P'
import os, sys
here = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(here, "gh.args"), "a", encoding="utf-8").write(" ".join(sys.argv[1:]) + "\n")
if os.environ.get("GH_FAIL"):
    sys.stderr.write("auth required\n"); sys.exit(4)
sys.stdout.buffer.write(open(os.path.join(here, "items.json"), "rb").read())
P
export AREA_QUEUE_GH="$T/gh.py"
cat > "$T/plan.md" <<'L'
模式＝自動駕駛
- 12-05 批次｜b1｜area:export｜未送審｜#1
- 12-05 批次｜b2｜area:list｜未送審｜#3
- 12-05 批次｜b2｜area:list｜審查中｜#3
- 12-05 批次｜b0｜area:auth｜已合併｜#9
L
out="$("$PY" "$S" --ledger "$T/plan.md" --repo o/r)"; rc=$?
[ $rc = 0 ] && ok "exit 0" || no "exit $rc"
has "查未關閉的票" "$(cat "$T/gh.args")" 'issue list --state open'
has "--repo 傳給 gh" "$(cat "$T/gh.args")" '--repo o/r'
has "未送審批次：併進去" "$out" '#2 匯出編碼 → 併進 b1'
has "審查中批次：排下一批" "$out" '#4 清單分頁 → 排進 area:list 的下一批'
has "沒有批次：自成一批" "$out" '#5 登入逾時 → 自成一批'
has "批次以最後一行狀態為準" "$out" 'b2（審查中）：#3'
hasnt "已合併批次不列" "$out" 'b0'
has "沒標 area 的要列出" "$out" '#6 沒標籤'
printf '[{"number":7,"title":"佇列項","labels":["area:x"]}]' > "$T/q.json"
has "--items 讀佇列檔，不叫 gh" "$("$PY" "$S" --items "$T/q.json")" '#7 佇列項 → 自成一批'
GH_FAIL=1 "$PY" "$S" >/dev/null 2>"$T/err"; [ $? != 0 ] && ok "gh 失敗不當成沒有項目" || no "gh 失敗不當成沒有項目"
has "附 gh 的錯誤" "$(cat "$T/err")" 'auth required'
"$PY" "$S" --ledger "$T/nope.md" >/dev/null 2>&1; [ $? != 0 ] && ok "帳本不存在要失敗" || no "帳本不存在要失敗"
echo 'not json' > "$T/q.json"; "$PY" "$S" --items "$T/q.json" >/dev/null 2>&1; [ $? != 0 ] && ok "壞 JSON 要失敗" || no "壞 JSON 要失敗"
for bad in '{}' '""' '[{"number":1,"title":"x","labels":"area:x"}]' '[1]'; do
  echo "$bad" > "$T/q.json"; "$PY" "$S" --items "$T/q.json" >/dev/null 2>&1; [ $? = 2 ] && ok "結構錯要失敗：$bad" || no "結構錯要失敗：$bad"
done
echo '[]' > "$T/q.json"; "$PY" "$S" --items "$T/q.json" >/dev/null && ok "空清單是合法的沒有項目" || no "空清單是合法的沒有項目"
printf '批次|b8|area:x|審查中|#1\n' > "$T/half.md"
"$PY" "$S" --items "$T/q.json" --ledger "$T/half.md" >/dev/null 2>&1; [ $? = 2 ] && ok "半形分隔的批次行要失敗" || no "半形分隔的批次行要失敗"
echo '- 批次｜b9｜export｜送審了' >> "$T/plan.md"
"$PY" "$S" --ledger "$T/plan.md" >/dev/null 2>"$T/err"; [ $? != 0 ] && ok "批次行格式錯要失敗" || no "批次行格式錯要失敗"
has "指出是哪一行" "$(cat "$T/err")" 'b9'
exit $FAIL
