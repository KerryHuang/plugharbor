#!/usr/bin/env bash
# session-end-title hook：結束時依最後一回合加減「（已完成）」「（已交接）」後綴（設計文件 AC-01～AC-07、AC-09～AC-12）。
# 只寫暫存目錄的合成 transcript。
#
# AC-08（Claude Code 讀得到補寫的名稱）要真的跑模型，不在 CI；升級 Claude Code 後手動驗：
#   在空目錄 `claude -p --settings <只掛本 hook 的 SessionEnd>` 跑一回合，回覆含「可以收工」，
#   再 `--resume <該 session>` 跑一回合並另掛 UserPromptSubmit hook 記下 stdin，`session_title` 結尾應為「（已完成）」。
set -euo pipefail
PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fail() { echo "FAIL: $1"; exit 1; }

PY=""
for c in python3 python; do
  if "$c" -c "" >/dev/null 2>&1; then PY="$c"; break; fi
done
[ -n "$PY" ] || fail "找不到可執行的 python"

HOOK="$PLUGIN_DIR/hooks/session-end-title.py"
T="$TMP/t.jsonl"

# 依序寫入 transcript：u=使用者 prompt、s=系統訊息（promptSource=system）、r=tool_result、a=assistant 文字、
# ai=ai-title、ct=custom-title（使用者或 Claude Code 寫的）、hk=本 hook 寫的 custom-title
transcript() {
  "$PY" - "$T" "$@" <<'PYEOF'
import json, sys
out, items = sys.argv[1], sys.argv[2:]
with open(out, "w", encoding="utf-8") as fh:
    for it in items:
        kind, text = it.split(":", 1)
        if kind == "ai":
            rec = {"type": "ai-title", "aiTitle": text, "sessionId": "s1"}
        elif kind == "ct":
            rec = {"type": "custom-title", "customTitle": text, "sessionId": "s1"}
        elif kind == "hk":
            rec = {"type": "custom-title", "customTitle": text, "sessionId": "s1", "source": "session-end-title"}
        elif kind == "u":
            rec = {"type": "user", "message": {"content": text}}
        elif kind == "s":
            rec = {"type": "user", "promptSource": "system", "message": {"content": text}}
        elif kind == "r":
            rec = {"type": "user", "message": {"content": [{"type": "tool_result", "content": text}]}}
        elif kind.startswith("m"):  # m<id>=帶 message.id 的 assistant 文字（同 id 是同一則訊息拆成多筆）
            rec = {"type": "assistant", "message": {"id": kind[1:], "content": [{"type": "text", "text": text}]}}
        else:
            rec = {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
PYEOF
}
run() {
  "$PY" -c 'import json,sys; print(json.dumps({"session_id":"s1","transcript_path":sys.argv[1],"hook_event_name":"SessionEnd","reason":"other"}))' "$T" \
    | "$PY" "$HOOK"
}
last_title() { "$PY" -c 'import json,sys; r=json.loads(open(sys.argv[1],encoding="utf-8").read().splitlines()[-1]); print(r.get("customTitle","") if r.get("type")=="custom-title" else "")' "$T"; }
lines() { wc -l < "$T" | tr -d ' '; }

DONE='✅ 完工：測試全過。可以收工。'

# AC-01 收工後結束加已完成（結尾在 tool_result 之後的文字）
transcript "ai:看板說明與外觀" "u:改看板" "a:先讀" "r:ok" "a:$DONE"
run
[ "$(last_title)" = "看板說明與外觀（已完成）" ] || fail "AC-01 未加已完成"

# AC-02 交接後結束加已交接
transcript "ct:hc-tower" "u:/handoff" "a:已交接：/tmp/x/handoff.md，這一回合結束後自動清空並接回"
run
[ "$(last_title)" = "hc-tower（已交接）" ] || fail "AC-02 未加已交接"

# 手動交接的編號清單寫法也認
transcript "ct:hc-tower" "u:/handoff" "a:回報三行：
1. 已交接：/tmp/x/handoff.md
2. 建議動作：/rename hc-tower → /clear"
run
[ "$(last_title)" = "hc-tower（已交接）" ] || fail "編號清單的已交接未認"

# 句中提到「已交接：」不算
transcript "ct:hc-tower" "u:說明" "a:回報時會寫已交接：路徑"
run
[ "$(last_title)" = "" ] || fail "句中的已交接被誤判"

# AC-03 接回後沒收工就結束 → 拿掉後綴
transcript "ai:看板說明與外觀" "hk:看板說明與外觀（已完成）" "u:再改顏色" "a:改好了，要再看一次嗎？"
run
[ "$(last_title)" = "看板說明與外觀" ] || fail "AC-03 未拿掉後綴"

# AC-04 custom-title 優先於較新的 ai-title
transcript "ai:自動標題" "ct:手取名稱" "ai:較新的自動標題" "u:繼續" "a:$DONE"
run
[ "$(last_title)" = "手取名稱（已完成）" ] || fail "AC-04 未以 custom-title 為本體"

# AC-05 名稱不變就不寫
transcript "ct:看板說明與外觀（已完成）" "u:收尾" "a:$DONE"
before="$(lines)"; run
[ "$(lines)" = "$before" ] || fail "AC-05 名稱相同仍寫入"

# AC-06 沒有任何標題就不寫
transcript "u:hi" "a:$DONE"
before="$(lines)"; run || fail "AC-06 exit code 非 0"
[ "$(lines)" = "$before" ] || fail "AC-06 無標題仍寫入"

# AC-07 系統訊息不算回合邊界
transcript "ai:看板" "u:做完它" "a:$DONE" "s:<task-notification>done</task-notification>" "a:背景工作也結束了。"
run
[ "$(last_title)" = "看板（已完成）" ] || fail "AC-07 系統訊息被當成回合邊界"

# 只是一則新 prompt、還沒有回覆就結束：不算收工
transcript "ai:看板" "u:做完它" "a:$DONE" "u:等等還有一件事"
run
[ "$(last_title)" = "" ] || fail "新 prompt 後沒回覆仍標已完成"

# AC-09 使用者自己取的名稱帶後綴字樣，不剝（全形、半形都一樣）
for name in "資料移轉（已完成）" "資料移轉(已完成)"; do
  transcript "ct:$name" "u:問一下歷史" "a:那是 11 月的事。"
  before="$(lines)"; run
  [ "$(lines)" = "$before" ] || fail "AC-09 剝掉了使用者名稱的後綴：$name"
done
transcript "ct:資料移轉(已完成)" "u:收尾" "a:$DONE"
before="$(lines)"; run
[ "$(lines)" = "$before" ] || fail "AC-09 使用者已帶同義後綴仍重複加"

# AC-10 引用、否定、問句、程式碼區塊不算
for reply in "目前還不能說『可以收工』，仍在等 CI。" "還沒驗完，不能說可以收工。" "這樣可以收工嗎？" \
             "規則寫明說「可以收工」。" "目前無法確認可以收工，仍在等 CI。" "✅ 測試過了，但還不能說可以收工。" "✅ 請勿宣告可以收工。" "> 已交接：/tmp/example/handoff.md" '範例：
```
已交接：/tmp/x.md
✅ 可以收工
```'; do
  transcript "ai:看板" "u:討論" "a:$reply"
  before="$(lines)"; run
  [ "$(lines)" = "$before" ] || fail "AC-10 誤判：$reply"
done

# AC-11 以最後一則回覆為準：較早的收工句被後面的等待蓋過
transcript "ai:看板" "u:部署" "a:這部分可以收工了。" "r:deploy failed" "a:⏳ 等外部：部署失敗，等你處理權限。"
before="$(lines)"; run
[ "$(lines)" = "$before" ] || fail "AC-11 較早的收工句蓋過最後狀態"
transcript "hk:看板（已完成）" "u:再部署" "a:這部分可以收工了。" "r:deploy failed" "a:⏳ 等外部：部署失敗。"
run
[ "$(last_title)" = "看板" ] || fail "AC-11 未拿掉過時的已完成"

# AC-11 系統通知後的回覆帶狀態標記就以它為準；沒有標記才沿用前一段
transcript "hk:看板（已完成）" "u:部署" "a:$DONE" "s:<task-notification>deploy failed</task-notification>" "a:⏳ 等外部：部署失敗，等待處理權限。"
run
[ "$(last_title)" = "看板" ] || fail "AC-11 系統通知後的等待狀態被舊收工蓋過"

# 收工宣告的其他寫法：整行只有「可以收工」、markdown 粗體的 ✅ 行
for reply in "全部改完、測試通過。
可以收工。" "**✅ 完工**：三項驗收都過，可以收工。"; do
  transcript "ai:看板" "u:做完它" "a:$reply"
  run
  [ "$(last_title)" = "看板（已完成）" ] || fail "收工宣告未認：$reply"
done

# 同一則訊息拆成多筆紀錄：合併判斷；不同訊息以最後一則為準
transcript "ai:看板" "u:做完它" "m1:驗收結果如下。" "m1:✅ 完工，可以收工。"
run
[ "$(last_title)" = "看板（已完成）" ] || fail "同一則訊息拆多筆未合併"
transcript "ai:看板" "u:做完它" "m1:✅ 完工，可以收工。" "m2:另外還有一件事要你決定。"
before="$(lines)"; run
[ "$(lines)" = "$before" ] || fail "不同訊息仍沿用較早的收工"

# AC-09 歸屬：Claude Code 接回時原樣重寫同名（沒有 source）仍算本 hook 的，接回沒收工要拿掉
transcript "ai:看板" "hk:看板（已完成）" "ct:看板（已完成）" "u:再改" "a:改好了。"
run
[ "$(last_title)" = "看板" ] || fail "Claude Code 重寫同名後失去歸屬"

# AC-09 歸屬：使用者名稱帶後綴字樣 → 交接加後綴 → 接回沒標記還原 → 再一輪也不吃掉使用者的字
transcript "ct:資料移轉（已完成）" "u:/handoff" "a:已交接：/tmp/x.md"
run
[ "$(last_title)" = "資料移轉（已完成）（已交接）" ] || fail "使用者名稱加交接後綴失敗"
"$PY" - "$T" <<'PYEOF'
import json, sys
with open(sys.argv[1], "a", encoding="utf-8") as fh:
    for rec in ({"type": "user", "message": {"content": "繼續"}},
                {"type": "assistant", "message": {"content": [{"type": "text", "text": "好。"}]}}):
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
PYEOF
run
[ "$(last_title)" = "資料移轉（已完成）" ] || fail "接回後未還原使用者名稱"
before="$(lines)"; run
[ "$(lines)" = "$before" ] || fail "還原後再一輪吃掉使用者的後綴"

# AC-12 檔尾不完整（沒換行）就不寫
transcript "ai:看板" "u:做完它" "a:$DONE"
printf '{"type":"assistant","message"' >> "$T"
size="$(wc -c < "$T")"; run
[ "$(wc -c < "$T")" = "$size" ] || fail "AC-12 檔尾不完整仍寫入"

# 寫入的紀錄帶 source，下次才認得歸屬
transcript "ai:看板" "u:做完它" "a:$DONE"
run
"$PY" -c 'import json,sys; r=json.loads(open(sys.argv[1],encoding="utf-8").read().splitlines()[-1]); sys.exit(0 if r.get("source")=="session-end-title" else 1)' "$T" || fail "寫入紀錄缺 source"

# 壞輸入安靜結束
echo 'not json' | "$PY" "$HOOK" || fail "壞輸入 exit 非 0"

echo "PASS: session-end-title"
