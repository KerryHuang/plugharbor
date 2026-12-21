#!/usr/bin/env python3
"""SessionEnd hook：session 結束時依最後一則回覆，在名稱加上或拿掉狀態後綴。

- 最後一則回覆明確宣告收工（整行「可以收工」，或 ✅ 開頭、以「可以收工」作結的行）→ 「<名稱>（已完成）」
- 最後一則回覆有行首「已交接：」（agent-ops:handoff 的回報句）→ 「<名稱>（已交接）」
- 都沒有 → 拿掉本 hook 先前加的後綴（已完成的 session 被接回、沒收工就結束）

「最後一則回覆」：最後一個真正使用者 prompt 之後，最後一段 assistant 文字訊息；之後若只有系統訊息
（task-notification）觸發、沒有標記的回覆，沿用前一段的判斷。寧可漏標也不錯標：引用、否定、問句、程式碼區塊都不算。
系統訊息觸發的回覆只要帶狀態標記（✅⏳❓💬 開頭的行）就以它為準。

Stop hook 不能改名（2026-12-21 在 2.1.353 實測，Stop 輸出的 sessionTitle 被忽略），UserPromptSubmit 要等下一次送出、
時機不對，所以在 SessionEnd 往 transcript 追加一筆 custom-title；`--resume` 時 Claude Code 會讀到。
這是 transcript 內部格式，升級可能失效，手動 e2e 見 tests/session-end-title.sh 檔頭說明。
只加減本 hook 加的後綴（寫入時帶 source 欄位認歸屬），不改名稱本體；名稱不變不寫；任何錯誤一律安靜結束。
"""
import json
import re
import sys

SOURCE = "session-end-title"
SUFFIX_RE = re.compile(r"(（(已完成|已交接)）|\((已完成|已交接)\))\s*$")
MD = r"[ \t*_\-]*"  # 行首的 markdown 粗體、清單符號
# 明確宣告才算：整行只有「可以收工」，或 ✅ 開頭的行以「可以收工」作結；整行不得有否定、問句、引號
DONE_LINE_RE = re.compile(rf"^{MD}可以收工[。.!！]?{MD}$|^{MD}✅[^\n]*可以收工[。.!！]?{MD}$", re.M)
DONE_BAD_RE = re.compile(r"不|沒|未|無|別|尚|否|勿|莫|非|免|嗎|[？?「」『』“”\"`]")
STATUS_LINE_RE = re.compile(rf"^{MD}[✅⏳❓💬]", re.M)  # 回合結尾規則的四種狀態
HANDOFF_RE = re.compile(r"^[ \t]*(\d+\.[ \t]*)?已交接：", re.M)


def scan(path):
    """回傳 (目前名稱, 名稱是否本 hook 寫的, 各段最後回覆的清單 [(是否系統觸發, 文字)])。"""
    custom = ai = ""
    owned = None  # 本 hook 最後寫的名稱；之後被改成別的名稱就失去歸屬（Claude Code 原樣重寫同名不算）
    segments = []  # 最後一個真正 prompt 之後，每段（prompt 或系統訊息觸發）的最後一則 assistant 文字
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            kind = rec.get("type")
            if kind == "custom-title" and rec.get("customTitle"):
                custom = rec["customTitle"]
                if rec.get("source") == SOURCE:
                    owned = custom
                elif custom != owned:
                    owned = None
            elif kind == "ai-title" and rec.get("aiTitle"):
                ai = rec["aiTitle"]
            elif rec.get("isSidechain"):
                continue
            elif kind == "user":
                if rec.get("promptSource") == "system":
                    segments.append([True, None, ""])
                elif is_prompt(rec):
                    segments = [[False, None, ""]]
            elif kind == "assistant" and segments:
                msg = rec.get("message") or {}
                content = msg.get("content")
                if not isinstance(content, list):
                    continue
                text = "\n".join(b.get("text", "") for b in content
                                 if isinstance(b, dict) and b.get("type") == "text")
                if not text:
                    continue
                seg = segments[-1]
                if seg[1] is not None and seg[1] == msg.get("id"):
                    seg[2] += "\n" + text  # 同一則訊息拆成多筆紀錄
                else:
                    seg[1], seg[2] = msg.get("id"), text
    name = (custom or ai).strip()
    return name, bool(custom) and custom == owned, [(s[0], s[2]) for s in segments]


def is_prompt(rec):
    """真正由使用者送出的 prompt：排除 tool_result。"""
    content = (rec.get("message") or {}).get("content")
    return isinstance(content, str) or (
        isinstance(content, list)
        and any(isinstance(b, dict) and b.get("type") != "tool_result" for b in content)
    )


def plain_lines(text):
    """去掉程式碼區塊與引言行。"""
    out, fence = [], False
    for ln in text.splitlines():
        if ln.lstrip().startswith("```"):
            fence = not fence
            continue
        if not fence and not ln.lstrip().startswith(">"):
            out.append(ln)
    return "\n".join(out)


def status(text):
    text = plain_lines(text)
    if any(not DONE_BAD_RE.search(m.group(0)) for m in DONE_LINE_RE.finditer(text)):
        return "（已完成）"
    if HANDOFF_RE.search(text):
        return "（已交接）"
    return ""


def final_status(segments):
    """從最後一段往回：系統觸發、且沒有任何狀態標記的段落是中性的，沿用前一段。"""
    for by_system, text in reversed(segments):
        s = status(text)
        if s or not by_system or STATUS_LINE_RE.search(plain_lines(text)):
            return s
    return ""


def main():
    try:
        data = json.load(sys.stdin)
        path, sid = data["transcript_path"], data["session_id"]
        current, ours, segments = scan(path)
        if not current:
            return
        base = SUFFIX_RE.sub("", current).strip() if ours else current
        suffix = final_status(segments)
        have = SUFFIX_RE.search(base)  # 使用者自己帶的同義後綴（含半形）就不重複加
        title = base if (not suffix or (have and suffix.strip("（）") in have.group(0))) else base + suffix
        if not title or title == current:
            return
        with open(path, "rb") as fh:  # 檔尾不完整（沒換行）就不寫，免得黏成壞行
            fh.seek(-1, 2)
            if fh.read(1) != b"\n":
                return
        rec = {"type": "custom-title", "customTitle": title, "sessionId": sid}
        if title != base:
            rec["source"] = SOURCE  # 只有加了後綴才標歸屬；還原成本體名稱時不標，免得之後剝到使用者的字
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — SessionEnd 不能擋使用者離開（fail-open，同本 plugin 其他 hook）
        return


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    main()
