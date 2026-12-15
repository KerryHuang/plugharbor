#!/usr/bin/env python3
"""Stop hook：被 agent-dispatch 派出的 worker 沒寫結果檔就想結束時擋下來。

只在環境變數 AGENT_DISPATCH_RESULT 有設（bg.mjs 與 herdr pane 會設），或本分頁是 team 在 Orca 喚醒的
（wake/by-pane 紀錄）時作用，一般 session 不受影響。
AGENT_DISPATCH_INTERACTIVE=1 表示 worker 可能停下來等人（herdr pane）：提示改成「還沒做完就別寫檔」，
免得等人回答時寫出「待決」的結果檔被當成完成。
stop_hook_active 為 true 代表已經擋過一次，放行避免無限迴圈。fail-open：任何例外都放行。
"""
import json
import os
import sys
from pathlib import Path


def orca_wake_result() -> str:
    """team 在 Orca 喚醒的分頁帶不進環境變數：收尾訊號檔路徑記在 wake/by-pane。"""
    if not os.environ.get("ORCA_TERMINAL_HANDLE"):
        return ""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "team" / "scripts"))
    import teamlib
    return teamlib.pane_record().get("done") or ""


def waiting_to_be_woken(payload: dict, interactive: bool) -> bool:
    """回合結束只是在等背景工作叫醒它，不是忘了寫結果檔。

    互動 pane 任何背景任務或排程都會叫醒；`claude -p` 回覆完就砍掉背景 shell／monitor、排程也不再觸發。
    """
    tasks = payload.get("background_tasks") or []
    if interactive:
        return bool(tasks or payload.get("session_crons"))
    return any(t.get("type") not in ("shell", "monitor") for t in tasks)


def main() -> None:
    result = os.environ.get("AGENT_DISPATCH_RESULT")
    woken = "" if result else orca_wake_result()
    result = result or woken
    if not result:
        return
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return
    if payload.get("stop_hook_active") or os.path.exists(result):
        return
    interactive = bool(woken) or os.environ.get("AGENT_DISPATCH_INTERACTIVE") == "1"
    if waiting_to_be_woken(payload, interactive):
        return
    if interactive:
        reason = (f"你是被派出的 worker，結果檔 {result} 還沒寫。任務做完了：寫結果檔，再照 prompt 回報派工者。"
                  "任務還沒做完（在等人回答，或照指示先停）：不要寫結果檔，直接再結束一次。")
    else:
        reason = f"你是被派出的 worker，結果檔 {result} 還沒寫。寫完結果檔（完成／失敗／待決、做了什麼、要清的路徑）再結束。"
    # Windows 的 stdout 預設 cp950，Claude Code 以 UTF-8 讀，中文 reason 會變亂碼
    sys.stdout.buffer.write(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # fail-open：hook 壞掉不能卡住 worker
        print(f"[dispatch-stop-guard] {e}", file=sys.stderr)
    sys.exit(0)
