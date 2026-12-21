#!/usr/bin/env python3
"""PreToolUse hook for AskUserQuestion（user 層）：題目不自明就退回重寫。

使用者常只看得到對話框、看不到前文；曾出現只寫「要選 A 還是 B」、選項沒說明的題目，
答不出來只能回頭問（見 shared/communication.md「提問」）。本 hook 擋三件事：
question 太短、選項 description 太短、沒有任何選項標「（推薦）」（預設值類標「（預設）」也算，
同 lifecycle／sdlc preludes）。門檻只是最低線，寫夠長不代表自明。解析不到 stdin 時 fail-open。

另要求每題 question 帶「要你決定：」（使用者看得到或感覺得到的取捨、需授權的操作）或「只有你知道：」
（只有使用者能提供的資訊）標記，否則擋下並寫一筆 ask-denied 到量測檔：非決策題自己決定、查得到的自己查
（使用者 2026-12-21：非決策問題不該阻擋開發）。無人值守 worker 先判，不被要求補標記。
"""
import json
import os
import sys

import ledger

MIN_QUESTION = 40
MIN_DESCRIPTION = 15
MARK = "（推薦）"
MARKS = (MARK, "（預設）")
REASON_MARKS = ("要你決定：", "只有你知道：", "要你決定:", "只有你知道:")
NO_MARK = ("沒有「要你決定：」或「只有你知道：」標記：技術題（介面、測試、派工、效能內部做法、版號、要不要繼續做）"
           "自己決定，把選擇與理由寫進回報；查得到的（檔案、設定、log）自己查；"
           "真是決策題或資訊題，就在 question 補上標記再問——「要你決定：」後接使用者看得到或感覺得到的取捨或需授權的操作，"
           "「只有你知道：」後接只有使用者能提供的資訊")


def unmarked(questions) -> list:
    return [(i, q) for i, q in enumerate(questions, 1)
            if isinstance(q, dict) and not any(m in (q.get("question") or "") for m in REASON_MARKS)]


def problems(questions) -> list:
    out = []
    for i, q in enumerate(questions, 1):
        if not isinstance(q, dict):
            continue
        text = "".join((q.get("question") or "").split())
        if len(text) < MIN_QUESTION:
            out.append("第 %d 題 question 只有 %d 字（至少 %d）：補上背景——發現了什麼、要決定什麼、選錯會怎樣"
                       % (i, len(text), MIN_QUESTION))
        options = [o for o in q.get("options") or [] if isinstance(o, dict)]
        for o in options:
            desc = "".join((o.get("description") or "").split())
            if len(desc) < MIN_DESCRIPTION:
                out.append("第 %d 題選項「%s」的 description 太短（至少 %d 字）：寫選了之後會發生什麼、代價是什麼"
                           % (i, o.get("label") or "", MIN_DESCRIPTION))
        if options and not any(m in (o.get("label") or "") for o in options for m in MARKS):
            out.append("第 %d 題沒有選項標「%s」：推薦選項放第一個、label 結尾標「%s」、description 寫理由"
                       % (i, MARK, MARK))
    return out


# 無人值守派出的 worker（agent-dispatch 在 pane 帶 AGENT_DISPATCH_UNATTENDED=1）沒人會回答提問，
# 問了就卡住（2026-11-08 主控曾臨時寫腳本自動按 Enter）。擋下並叫它照推薦做、記待確認。
UNATTENDED = ("ask-question-guard：你是無人值守派出的 worker，沒人會回答提問。不要問：照你標「（推薦）」的選項做，"
              "把題目、你的選擇與理由寫進結果檔的「主控裁決待確認」一節，再繼續。"
              "不可逆或破壞性操作（force push、刪分支或資料、reset --hard）不要做，寫進結果檔的「待決」後停下。")


def deny(reason: str) -> None:
    json.dump({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }, sys.stdout, ensure_ascii=False)


def main() -> int:
    # Windows 預設編碼不是 UTF-8：中文 payload 解碼失敗會被下面吞掉、guard 靜默失效
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        payload = json.load(sys.stdin)
        if payload.get("tool_name") != "AskUserQuestion":
            return 0
        if os.environ.get("AGENT_DISPATCH_UNATTENDED") == "1":
            deny(UNATTENDED)
            return 0
        questions = payload["tool_input"]["questions"]
        found = problems(questions) if isinstance(questions, list) else []
        missing = unmarked(questions) if isinstance(questions, list) else []
        for i, q in missing:
            found.append("第 %d 題%s" % (i, NO_MARK))
            ledger.append({"event": "ask-denied", "cwd": payload.get("cwd") or os.getcwd(),
                           "session_id": payload.get("session_id"),
                           "question": "".join((q.get("question") or "").split())[:80]})
    except Exception:
        return 0
    if found:
        deny("ask-question-guard：使用者可能只看得到對話框，題目要能單獨看懂。請修正後重問：\n- " + "\n- ".join(found))
    return 0


if __name__ == "__main__":
    sys.exit(main())
