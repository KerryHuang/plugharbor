#!/usr/bin/env python3
"""塔台心跳與改動追蹤（PreToolUse／UserPromptSubmit／PostToolUse／Stop 共用，依 stdin 的 hook_event_name 分流）。

- PreToolUse／UserPromptSubmit：只更新此 worktree 航班的 beat（純檔案操作，不開 git 子程序）。
  航班登記的 session 與本 session 不同時不更新也不記改動（代管航班除外）。
- PostToolUse（Edit|Write|MultiEdit）：把 tool_input.file_path 記進 touched；該檔首次記錄且與他班
  （活的）航班重疊時，輸出一行 additionalContext 提醒。
- Stop：同 PreToolUse 只更新心跳，不輸出。
- Session 團隊（skills/team）：續約這個 session 持有的工作卡（5 分鐘內續過就不寫）；發現卡已被別人接手，
  輸出一行提示（Stop 不輸出）。與塔台各自 try，不在 repo、沒有航班也照跑。
fail-open：任何例外、非 git repo、此 worktree 沒有航班，一律 exit 0 無輸出。
"""
import json
import os
import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"
sys.path.insert(0, str(SKILLS / "tower" / "scripts"))
sys.path.insert(0, str(SKILLS / "team" / "scripts"))


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stderr = open(os.devnull, "w")
    payload = json.load(sys.stdin)
    msgs = []
    for part in (tower_part, team_part):
        try:
            msg = part(payload)
        except Exception as e:
            msg = None
            if part is team_part:
                _log_team_error(e)
        if msg:
            msgs.append(msg)
    event = payload.get("hook_event_name")
    if msgs and event in ("PreToolUse", "UserPromptSubmit", "PostToolUse"):
        out = json.dumps({"hookSpecificOutput": {"hookEventName": event,
                                                 "additionalContext": "；".join(msgs)}},
                         ensure_ascii=False)
        sys.stdout.buffer.write(out.encode("utf-8"))


def tower_part(payload):
    import tower
    cwd = payload.get("cwd") or os.getcwd()
    loc = tower.locate(cwd)
    if loc is None:
        return None
    root, _gitdir, tdir, _branch = loc
    flight = tower.find_flight(tdir, root)
    if flight is None or not _mine(flight, payload):
        return None
    msg = rel = None
    if payload.get("hook_event_name") == "PostToolUse":
        msg, rel = touch(tower, payload, cwd, root, tdir, flight)
    # 寫入前重讀：航班已被 release／landed 就不寫，免得復活或改回 flying
    with tower._flights_lock(tdir):
        try:
            fresh = json.loads((Path(tdir) / "flights" / f"{flight['id']}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(fresh, dict) or fresh.get("state") != "flying":
            return None
        if rel and rel not in fresh.setdefault("touched", []):
            fresh["touched"].append(rel)
        fresh["beat"] = tower.now_iso()
        tower.save_flight(tdir, fresh)
    return msg


def _mine(flight, payload):
    """同 worktree 的別個 session 不替航班續心跳，否則死掉的 session 留下的航班永遠不會 lost。
    代管航班（subagent）與任一邊沒有 session id 時照舊放行。"""
    if flight.get("proxy"):
        return True
    owner, me = flight.get("session"), payload.get("session_id")
    return not (owner and me) or owner == me


def team_part(payload):
    import teamlib
    state = teamlib.state_dir()
    if not (state / "held").is_dir():
        return None
    notify = payload.get("hook_event_name") != "Stop"  # Stop 不能輸出，被接手的提示留給下一個事件
    res = teamlib.beat(state, teamlib.me(payload=payload), teamlib.now_utc(), notify=notify)
    return "；".join(
        f"卡 {x['id']} 已由 {x['by']} 接手，停止寫入此卡的範圍，有事用 team deliver 交給它" if x["by"] else
        f"卡 {x['id']} 已被別人釋放或結案，停止寫入此卡的範圍；要繼續先 team card claim"
        for x in res["lost"]) or None


def _log_team_error(exc):
    try:
        import teamlib
        teamlib.log_hook_error(exc, "tower-track")
    except Exception:
        pass


def touch(tower, payload, cwd, root, tdir, flight):
    path = (payload.get("tool_input") or {}).get("file_path")
    if not path:
        return None, None
    full = os.path.realpath(os.path.join(cwd, path))
    try:
        rel = Path(full).relative_to(root).as_posix()
    except ValueError:
        return None, None
    if rel in flight.get("touched", []):
        return None, None
    probe = {"paths": [], "touched": [rel], "work": {}}
    hits = tower.overlaps(probe, tower._live_others(tdir, flight), tower.shared_globs(root))
    if not hits:
        return None, rel
    who = "、".join(f"{h['flight']}（{h['goal']}{'；卡 ' + h['card'] if h.get('card') else ''}）"
                   for h in hits)
    return f"塔台：{rel} 也在航班 {who} 的範圍內，小心撞改；用 tower radar 看詳情。", rel


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
