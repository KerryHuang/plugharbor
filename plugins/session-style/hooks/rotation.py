"""跨 hook 保存待輪替狀態。hook 不替使用者同意，也不直接操作終端。"""
import json
import re
import sys
from pathlib import Path


def marker(sid: str) -> Path:
    if not isinstance(sid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", sid):
        raise ValueError("session id 無效")
    return Path.home() / ".claude" / "context-reminder" / (sid + ".pending")


def defer(sid: str) -> None:
    path = marker(sid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "done":
        marker(sys.argv[2]).unlink(missing_ok=True)
        return
    data = json.load(sys.stdin)
    sid = data["session_id"]
    event = data["hook_event_name"]
    if event not in ("UserPromptSubmit", "PostToolUse") or not marker(sid).is_file():
        return
    note = (f"[session-style] {sid} 仍待輪替。檢查背景工作、子代理及 CI，未結束保留待辦。"
            "任務未完且已就緒，使用者在場先問一次，已同意或無人值守才執行 agent-ops:handoff。"
            f"完工、拒絕或已安排交接後執行 python \"{Path(__file__).resolve()}\" done {sid}。")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": note}}))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError):
        if len(sys.argv) > 1:
            raise
