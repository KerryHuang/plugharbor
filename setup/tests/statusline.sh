#!/usr/bin/env bash
# statusline 的 context 顯示驗證。HOME 導到暫存目錄，不碰真的 ~/.claude。
set -euo pipefail
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fail() { echo "FAIL: $1"; exit 1; }

H="$TMP/home"; mkdir -p "$H/.claude"
echo '{"autoCompactWindow": 400000}' > "$H/.claude/settings.json"
SL="$REPO_DIR/setup/config/statusline.sh"

# autoCompactWindow 400K、210K → 進度條約半滿＋顯示 210K
OUT="$(cd "$TMP" && echo '{"model":{"display_name":"Opus"},"context_window":{"total_input_tokens":210000,"context_window_size":1000000,"used_percentage":21}}' | HOME="$H" bash "$SL")"
echo "$OUT" | grep -q '52% 210K' || fail "statusline 應顯示 52% 210K（對 400K compact 點）：$OUT"
echo "$OUT" | grep -q '███' || fail "statusline 應有進度條（210K／400K 約半滿）：$OUT"
OUT="$(cd "$TMP" && echo '{"model":{"display_name":"Opus"}}' | HOME="$H" bash "$SL")"
echo "$OUT" | grep -q '0K' || fail "缺 context_window 應顯示 0K：$OUT"

# effort 等級接在模型名稱後；缺欄位只顯示模型
OUT="$(cd "$TMP" && echo '{"effort":{"level":"high"},"model":{"display_name":"Opus"}}' | HOME="$H" bash "$SL" | sed -n 1p)"
echo "$OUT" | grep -q 'Opus.*high' || fail "模型後應顯示 effort high：$OUT"
OUT="$(cd "$TMP" && echo '{"model":{"display_name":"Opus"}}' | HOME="$H" bash "$SL" | sed -n 1p)"
echo "$OUT" | grep -qE 'Opus.\[0m$' || fail "缺 effort 應只顯示模型：$OUT"

# 額度檔（ai-usage-bar 讀取）：每個 session 一檔，只在確定有新的 API 回應時更新
UD="$H/.ai-usage-bar/claude"; UF="$UD/s1.json"
sl() { (cd "$TMP" && echo "$1" | HOME="$H" bash "$SL"); }
IN='{"session_id":"s1","model":{"display_name":"Opus"},"cost":{"total_api_duration_ms":100},"rate_limits":{"five_hour":{"used_percentage":7.5,"resets_at":1798420040}}}'
IN2="${IN/:100\}/:101\}}"
sl "$IN" >/dev/null
grep -q '"read_at":0,"api_ms":100,"five_hour":null,"seven_day":null' "$UF" 2>/dev/null || fail "第一次看到的 session 只記基準，額度可能是舊的"
sl "$IN" >/dev/null
grep -q '"read_at":0,' "$UF" || fail "api_ms 沒變不應更新"
sl "$IN2" >/dev/null
grep -qE '"read_at":[1-9][0-9]+,"api_ms":101,"five_hour":\{"used_percentage":7.5,"resets_at":1798420040\},"seven_day":null' "$UF" || fail "有新的 API 回應應寫出額度：$(cat "$UF")"
sl '{"session_id":"s1","model":{"display_name":"Opus"},"cost":{"total_api_duration_ms":102}}' >/dev/null
grep -q '"api_ms":101,' "$UF" || fail "沒有 rate_limits 不應蓋掉額度"
sl '{"session_id":"s2","model":{"display_name":"Opus"},"cost":{"total_api_duration_ms":0}}' >/dev/null
sl "${IN/\"s1\"/\"s2\"}" >/dev/null
grep -q '"api_ms":100,"five_hour":{' "$UD/s2.json" || fail "新 session 的第一次回應就應寫出額度"
sl "${IN/\"s1\"/\"../evil\"}" >/dev/null
[ ! -e "$H/.ai-usage-bar/evil.json" ] || fail "session_id 含路徑字元不應寫檔"
rm -rf "$H/.ai-usage-bar"; : > "$H/.ai-usage-bar"
OUT="$(sl "$IN" 2>&1)"
echo "$OUT" | grep -q 'Opus' || fail "寫檔失敗不應影響輸出"
echo "$OUT" | grep -qi 'mkdir\|No such\|Not a dir' && fail "寫檔失敗不應印錯誤：$OUT"

echo "PASS: statusline（11 項）"
