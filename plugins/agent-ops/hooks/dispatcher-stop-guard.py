#!/usr/bin/env python3
"""Stop hook（派工者端）：自己用 hc 開的 pane worker 已做完、沒關、本回合最後一則回覆也沒提到時，擋一次。

dispatch-stop-guard.py 管 worker 端；這支管派工者端。事故：派工者讓做完的 worker 留在原地，
只寫進交接檔，/clear 後沒人再提它。
只在 HC_TERMINAL_ID 有設（herdr）時作用：`hc ls --json` 裡 parent 等於本終端、state 為 live、
status 為 done 或 idle 的 worker，address 與 name 都沒出現在最後一則回覆就擋。
stop_hook_active 為 true 放行（避免無限迴圈）；fail-open：hc 不存在、逾時、解析失敗、任何例外都放行。
"""
import json
import os
import shutil
import subprocess
import sys

IDLE_STATUSES = ("done", "idle")


def last_reply(payload: dict) -> str:
    text = payload.get("last_assistant_message")
    if isinstance(text, str):
        return text
    path = payload.get("transcript_path")
    if not path or not os.path.exists(path):
        return ""
    last = ""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = rec.get("message") if isinstance(rec, dict) else None
            if isinstance(msg, dict) and msg.get("role") == "assistant" and isinstance(msg.get("content"), list):
                texts = [b.get("text", "") for b in msg["content"] if isinstance(b, dict) and b.get("type") == "text"]
                if texts:
                    last = "\n".join(texts)
    return last


def idle_children(me: str) -> list:
    hc = shutil.which("hc")
    if not hc:
        return []
    p = subprocess.run([hc, "ls", "--json"], capture_output=True, timeout=8)
    if p.returncode != 0:
        return []
    data = json.loads(p.stdout.decode("utf-8", "replace"))
    return [t for t in data.get("terminals", [])
            if t.get("parent") == me and t.get("state") == "live" and t.get("status") in IDLE_STATUSES]


def main() -> None:
    me = os.environ.get("HC_TERMINAL_ID")
    if not me:
        return
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return
    if payload.get("stop_hook_active"):
        return
    kids = idle_children(me)
    if not kids:
        return
    reply = last_reply(payload)
    missed = [t for t in kids if t["address"] not in reply and not (t.get("name") and t["name"] in reply)]
    if not missed:
        return
    lines = "、".join(f"{t['address']}（{t.get('name') or '未命名'}，{t['status']}）" for t in missed)
    reason = (f"你開的 worker pane 已停下來、還活著，本回合回覆沒提到：{lines}。"
              "不要只寫進交接檔：關它前先比對它 transcript 最後一則 user 訊息時間，晚於結果檔就不能關。"
              "能關就關（hc close）；不能關就用 AskUserQuestion 交給使用者（關掉，或使用者自己去回答）；"
              "進度回報要列出這些 pane。處理完再結束。")
    # Windows 的 stdout 預設 cp950，Claude Code 以 UTF-8 讀，中文 reason 會變亂碼
    sys.stdout.buffer.write(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # fail-open：hook 壞掉不能卡住派工者
        print(f"[dispatcher-stop-guard] {e}", file=sys.stderr)
    sys.exit(0)
