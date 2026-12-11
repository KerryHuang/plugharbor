#!/usr/bin/env python3
"""SessionStart hook：Session 團隊的一行摘要（≤120 字）。

- /clear 後：同一個 pane 的新 session 自動接續持有原本的卡。
- 本 repo（比 git common dir，worktree 也算）有卡才輸出一行；沒有就無輸出，不印名冊全文。
fail-open：任何例外 exit 0 無輸出。
"""
import json
import os
import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"
sys.path.insert(0, str(SKILLS / "team" / "scripts"))
sys.path.insert(0, str(SKILLS / "tower" / "scripts"))
MAX_LEN = 120


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stderr = open(os.devnull, "w")
    import teamlib as T
    import tower
    payload = json.load(sys.stdin)
    state = T.state_dir()
    if not (state / "cards").is_dir():
        return
    now = T.now_utc()
    # 只在 /clear 後接續：pane 內直接跑的子 claude（startup）也帶同一個 pane id，不能讓它接走卡
    resumed = (T.resume_by_pane(state, T.me(payload=payload), now)
               if payload.get("source") == "clear" else [])
    cards = T.read_roster(state)["cards"]
    loc = tower.locate(payload.get("cwd") or os.getcwd())
    commons = {}

    def common(repo):
        if repo not in commons:
            lc = tower.locate(repo) if repo else None
            commons[repo] = lc[2] if lc else None
        return commons[repo]

    here = [c for c in cards if loc and common(c.get("repo")) == loc[2]]
    if not here and not resumed:
        return
    text = f"已接續持有卡 {'、'.join(resumed)}；" if resumed else ""
    if here:
        vacant = sum(T.effective_state(c, now) == "vacant" for c in here)
        inbox = sum(int(c.get("inbox") or 0) for c in here if c.get("status") != "done")
        text += (f"團隊：本 repo {len(here)} 張卡（{vacant} 張空缺可認領）、收件匣 {inbox} 件；"
                 f"全部 {len(cards)} 張，team board 看全貌")
    else:
        text += f"團隊：全部 {len(cards)} 張卡，team board 看全貌"
    if len(text) > MAX_LEN:
        text = text[:MAX_LEN - 1] + "…"
    out = json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                             "additionalContext": text}}, ensure_ascii=False)
    sys.stdout.buffer.write(out.encode("utf-8"))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        try:
            import teamlib
            teamlib.log_hook_error(e, "team-context")
        except Exception:
            pass
    sys.exit(0)
