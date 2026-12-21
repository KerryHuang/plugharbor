#!/usr/bin/env bash
# ask-question-guard hook 的行為驗證：題目太短、選項沒說明、沒標（推薦）要擋；合格的放行；壞輸入 fail-open。
set -euo pipefail
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home" USERPROFILE="$TMP/home"; mkdir -p "$HOME"; unset CLAUDE_CONFIG_DIR
PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
fail() { echo "FAIL: $1"; exit 1; }

PY=""
for c in python3 python; do
  if "$c" -c "" >/dev/null 2>&1; then PY="$c"; break; fi
done
[ -n "$PY" ] || fail "找不到可執行的 python"
GUARD="$PLUGIN_DIR/hooks/ask-question-guard.py"

# $1=question  $2=第一個選項 label  $3=第一個選項 description
payload() {
  "$PY" -c '
import json, sys
q, l1, d1 = sys.argv[1:4]
print(json.dumps({"tool_name": "AskUserQuestion", "tool_input": {"questions": [{
  "question": q, "header": "測試", "multiSelect": False,
  "options": [{"label": l1, "description": d1},
              {"label": "維持現狀", "description": "不改任何東西，問題會繼續發生，之後還要再處理一次。"}]}]}},
  ensure_ascii=False))' "$1" "$2" "$3"
}
GOOD_Q="存檔格式從 v1 改成 v2 後，舊裝置上的進度要怎麼處理？選錯的話小孩的金幣和關卡進度可能會被清掉。要你決定：舊進度可能被清掉，屬於使用者感覺得到的取捨。"
GOOD_D="開機時自動把 v1 轉成 v2，舊進度全部保留；要多寫一段轉換程式和測試。"
denied() { echo "$1" | grep -q '"permissionDecision": "deny"'; }

# 1) 合格：放行、不輸出
OUT="$(payload "$GOOD_Q" "自動轉換舊檔（推薦）" "$GOOD_D" | "$PY" "$GUARD")"
[ -z "$OUT" ] || fail "合格題目不該被擋：$OUT"

# 2) 題目太短
OUT="$(payload "要選 A 還是 B？" "自動轉換舊檔（推薦）" "$GOOD_D" | "$PY" "$GUARD")"
denied "$OUT" || fail "短題目沒被擋"
echo "$OUT" | grep -q "question" || fail "退回訊息沒指出 question 太短"

# 3) 選項沒說明
OUT="$(payload "$GOOD_Q" "自動轉換舊檔（推薦）" "" | "$PY" "$GUARD")"
denied "$OUT" || fail "空 description 沒被擋"
echo "$OUT" | grep -q "自動轉換舊檔" || fail "退回訊息沒指出是哪個選項"

# 4) 沒標（推薦）；（建議）與 Recommended 都不算
for L in "自動轉換舊檔" "自動轉換舊檔（建議）" "自動轉換舊檔 (Recommended)"; do
  OUT="$(payload "$GOOD_Q" "$L" "$GOOD_D" | "$PY" "$GUARD")"
  denied "$OUT" || fail "沒標（推薦）沒被擋：$L"
done

# 5) 預設值類標「（預設）」也算（lifecycle／sdlc 的 preludes 規定）
OUT="$(payload "$GOOD_Q" "自動轉換舊檔（預設）" "$GOOD_D" | "$PY" "$GUARD")"
[ -z "$OUT" ] || fail "標（預設）不該被擋：$OUT"

# 6) 其他工具、壞 stdin：fail-open
OUT="$(echo '{"tool_name":"Bash","tool_input":{"command":"ls"}}' | "$PY" "$GUARD")"
[ -z "$OUT" ] || fail "非 AskUserQuestion 不該輸出"
for BAD in '[]' '{"tool_name":"AskUserQuestion","tool_input":{"questions":"x"}}' '{"tool_name":"AskUserQuestion","tool_input":{"questions":["x",{"question":"這一題的題目寫得夠長，發現了什麼、要決定的事情，以及選錯之後會造成的後果，全部都有交代清楚了。要你決定：測試用理由","options":["a"]}]}}'; do
  OUT="$(echo "$BAD" | "$PY" "$GUARD" 2>&1)" || fail "怪結構應 fail-open（exit 0）：$BAD"
  [ -z "$OUT" ] || fail "怪結構不該輸出：$BAD → $OUT"
done
OUT="$(echo 'not json' | "$PY" "$GUARD")"; RC=$?
[ "$RC" = 0 ] && [ -z "$OUT" ] || fail "壞 stdin 應 fail-open"

# 7) 無人值守 worker（AGENT_DISPATCH_UNATTENDED=1）：合格的題目也擋，叫它照推薦做並記待確認
OUT="$(payload "$GOOD_Q" "自動轉換舊檔（推薦）" "$GOOD_D" | AGENT_DISPATCH_UNATTENDED=1 "$PY" "$GUARD")"
denied "$OUT" || fail "無人值守 worker 的提問沒被擋"
echo "$OUT" | grep -q "（推薦）" || fail "無人值守退回訊息沒叫它照推薦做"
echo "$OUT" | grep -q "主控裁決待確認" || fail "無人值守退回訊息沒叫它記進結果檔"
OUT="$(payload "$GOOD_Q" "自動轉換舊檔（推薦）" "$GOOD_D" | AGENT_DISPATCH_UNATTENDED=0 "$PY" "$GUARD")"
[ -z "$OUT" ] || fail "AGENT_DISPATCH_UNATTENDED=0 不該擋：$OUT"

# 8) 決策題標記（AC-01～03、10～12）；HOME 已導到暫存目錄，量測檔寫在 $HOME/.claude/feedback-loop
LEDGER="$HOME/.claude/feedback-loop/stops.jsonl"
PLAIN_Q="存檔格式從 v1 改成 v2 後，舊裝置上的進度要怎麼處理？選錯的話小孩的金幣和關卡進度可能會被清掉。"
rm -f "$LEDGER"
# AC-01 缺標記被擋，理由含標記與「技術題」；AC-11 同時寫 ask-denied
OUT="$(payload "$PLAIN_Q" "自動轉換舊檔（推薦）" "$GOOD_D" | "$PY" "$GUARD")"
denied "$OUT" || fail "AC-01 缺標記沒被擋"
echo "$OUT" | grep -q "要你決定：" || fail "AC-01 理由沒提「要你決定：」"
echo "$OUT" | grep -q "技術題" || fail "AC-01 理由沒提「技術題」"
[ -f "$LEDGER" ] || fail "AC-11 沒寫量測檔"
"$PY" - "$LEDGER" "$PLAIN_Q" <<'PYEOF' || fail "AC-11 ask-denied 事件不對"
import json, sys
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
assert len(rows) == 1 and rows[0]["event"] == "ask-denied", rows
assert rows[0]["question"] == "".join(sys.argv[2].split())[:80], rows[0]
PYEOF
# AC-02 帶「要你決定：」放行；AC-10「只有你知道：」放行
OUT="$(payload "${PLAIN_Q}要你決定：多一個確認彈窗，每次送出多一步" "自動轉換舊檔（推薦）" "$GOOD_D" | "$PY" "$GUARD")"
[ -z "$OUT" ] || fail "AC-02 帶標記不該被擋：$OUT"
OUT="$(payload "這台 Windows 要用哪個帳號登入才能裝設定，設定檔裡查不到。只有你知道：這台 Windows 要用哪個帳號登入" "用公司帳號（推薦）" "$GOOD_D" | "$PY" "$GUARD")"
[ -z "$OUT" ] || fail "AC-10 資訊題標記不該被擋：$OUT"
# AC-03 格式問題與缺標記同一則 deny
OUT="$(payload "要選 A 還是 B？" "自動轉換舊檔（推薦）" "$GOOD_D" | "$PY" "$GUARD")"
echo "$OUT" | grep -q "question 只有" || fail "AC-03 沒列出格式問題"
echo "$OUT" | grep -q "要你決定：" || fail "AC-03 沒同時列出缺標記"
# 必修 4：空理由、引號內字面引用被擋；理由正常放行
for BADQ in "${PLAIN_Q}要你決定：" "${PLAIN_Q}要你決定：。 " "${PLAIN_Q}題目引用「要你決定：」這段規則" "${PLAIN_Q}說明 \`只有你知道：\` 是標記字面"; do
  OUT="$(payload "$BADQ" "自動轉換舊檔（推薦）" "$GOOD_D" | "$PY" "$GUARD")"
  denied "$OUT" || fail "空理由或引號內字面引用沒被擋：$BADQ"
done
OUT="$(payload "${PLAIN_Q}要你決定:版面變小" "自動轉換舊檔（推薦）" "$GOOD_D" | "$PY" "$GUARD")"
[ -z "$OUT" ] || fail "半形冒號加正常理由不該被擋：$OUT"
# 量測路徑不可寫：照常 deny／放行
: > "$TMP/notdir"
OUT="$(payload "$PLAIN_Q" "自動轉換舊檔（推薦）" "$GOOD_D" | CLAUDE_CONFIG_DIR="$TMP/notdir" "$PY" "$GUARD")"
denied "$OUT" || fail "路徑不可寫時缺標記仍應 deny"
OUT="$(payload "$GOOD_Q" "自動轉換舊檔（推薦）" "$GOOD_D" | CLAUDE_CONFIG_DIR="$TMP/notdir" "$PY" "$GUARD")"
[ -z "$OUT" ] || fail "路徑不可寫時合格題目仍應放行：$OUT"
# AC-12 無人值守：缺標記也只給既有訊息，不叫它補標記
BEFORE="$(wc -l < "$LEDGER")"
OUT="$(payload "$PLAIN_Q" "自動轉換舊檔（推薦）" "$GOOD_D" | AGENT_DISPATCH_UNATTENDED=1 "$PY" "$GUARD")"
denied "$OUT" || fail "AC-12 無人值守沒被擋"
echo "$OUT" | grep -q "沒人會回答提問" || fail "AC-12 不是既有無人值守訊息"
echo "$OUT" | grep -q "補上標記" && fail "AC-12 不該要求 worker 補標記"
[ "$(wc -l < "$LEDGER")" = "$BEFORE" ] || fail "AC-12 無人值守不該多寫 ask-denied"

echo "PASS: ask-question-guard"
