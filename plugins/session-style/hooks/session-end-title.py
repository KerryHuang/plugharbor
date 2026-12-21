#!/usr/bin/env python3
"""SessionEnd hook：session 結束時依最後一回合，在名稱加上或拿掉狀態後綴。

- 最後一回合含「可以收工」（回合結尾規則的 ✅ 完工）→ 「<名稱>（已完成）」
- 最後一回合有行首「已交接：」（agent-ops:handoff 的回報句）→ 「<名稱>（已交接）」
- 都沒有 → 拿掉舊後綴（已完成的 session 被接回、沒收工就結束）

Stop hook 不能改名（2026-12-21 在 2.1.353 實測，Stop 輸出的 sessionTitle 被忽略），UserPromptSubmit 要等下一次送出、
時機不對，所以在 SessionEnd 往 transcript 追加一筆 custom-title 紀錄；`--resume` 時 Claude Code 會讀到。
這是 transcript 內部格式，升級可能失效，手動 e2e 見 tests/session-end-title.sh 檔尾說明。
只加減後綴、不改名稱本體；名稱不變不寫；任何錯誤一律安靜結束。
"""
import json
import re
import sys

SUFFIX_RE = re.compile(r"\s*[（(](已完成|已交接)[）)]\s*$")
DONE_MARK = "可以收工"
HANDOFF_RE = re.compile(r"^[ \t>*\-\d.、「`]*已交接：", re.M)  # 容許清單編號、引號、反引號


def scan(path):
    """回傳 (目前名稱, 最後一回合 assistant 文字)。名稱：最後一筆 custom-title，沒有取最後一筆 ai-title。"""
    custom = ai = ""
    turn = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            kind = rec.get("type")
            if kind == "custom-title" and rec.get("customTitle"):
                custom = rec["customTitle"]
            elif kind == "ai-title" and rec.get("aiTitle"):
                ai = rec["aiTitle"]
            elif rec.get("isSidechain"):
                continue
            elif kind == "user" and is_prompt(rec):
                turn = []
            elif kind == "assistant":
                content = (rec.get("message") or {}).get("content")
                if isinstance(content, list):
                    turn += [b.get("text", "") for b in content
                             if isinstance(b, dict) and b.get("type") == "text"]
    return (custom or ai).strip(), "\n".join(turn)


def is_prompt(rec):
    """真正由使用者送出的 prompt：排除 tool_result 與 task-notification 等系統訊息。"""
    if rec.get("promptSource") == "system":
        return False
    content = (rec.get("message") or {}).get("content")
    return isinstance(content, str) or (
        isinstance(content, list)
        and any(isinstance(b, dict) and b.get("type") != "tool_result" for b in content)
    )


def new_title(current, turn):
    base = SUFFIX_RE.sub("", current).strip()
    if not base:
        return ""
    if DONE_MARK in turn:
        return base + "（已完成）"
    if HANDOFF_RE.search(turn):
        return base + "（已交接）"
    return base


def main():
    try:
        data = json.load(sys.stdin)
        path, sid = data["transcript_path"], data["session_id"]
        current, turn = scan(path)
        title = new_title(current, turn) if current else ""
        if not title or title == current:
            return
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "custom-title", "customTitle": title, "sessionId": sid},
                                ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — SessionEnd 不能擋使用者離開
        return


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    main()
