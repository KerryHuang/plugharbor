#!/usr/bin/env python3
"""SessionStart（compact）hook：context 壓縮後提醒 agent 沿用使用者指示的語言與格式。
壓縮摘要與 harness 續接提示常是英文，會把回覆語言帶偏（2026-11-11 壓縮後連續多輪改用英文）。
文字規則擋不住，所以在壓縮後主動注入一次。

另比對本 session 載入的 session-style 版本與已安裝版本：plugin 只在 session 開始時載入，
長 session 拿不到之後的修正（2026-11 一個自動駕駛 session 開了 9 天，一直跑 0.13.0，漏了 8 版）。

壓縮過就提示換新的時機與做法：在 herdr、Herdr.app 或 Orca 內 session 能自己 /clear、/reload-plugins 再接回（handoff skill）。
"""
import json
import os
import sys
from pathlib import Path

MSG = ("[session-style] context 剛壓縮。回覆語言（含工具呼叫的說明文字）、回合結尾格式、提問方式一律照使用者的 CLAUDE.md 與 rules；"
       "壓縮摘要與續接提示用什麼語言，不代表要換語言。")


def version_tuple(v: str):
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return None


def find_handoff(root: Path):
    """找 agent-ops 的 handoff SKILL.md；找不到回 None（session-style 可單獨安裝）。
    repo／--plugin-dir 版面：plugins/<name> 並排；plugin 快取版面：cache/<marketplace>/<plugin>/<版本>。"""
    rel = Path("skills", "handoff", "SKILL.md")
    # 新名讀不到才回退舊名 toolkit：只更新了本 plugin、還沒重跑 install.sh 換裝的機器
    for name in ("agent-ops", "toolkit"):
        sibling = root.parent / name / rel
        if sibling.is_file():
            return sibling
        best, best_v = None, None
        try:
            versions = list((root.parent.parent / name).iterdir())
        except OSError:
            continue
        for d in versions:
            v = version_tuple(d.name)
            if v is not None and (d / rel).is_file() and (best_v is None or v > best_v):
                best, best_v = d / rel, v
        if best:
            return best
    return None


def handoff_note() -> str:
    """任務未完時換新的時機與做法；在 herdr、Herdr.app、Orca 內才能自己換。沒裝 agent-ops 的 handoff 就不提。"""
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    skill = find_handoff(Path(root)) if root else None
    if skill is None:
        return ""
    when = "\n[session-style] 任務還沒做完的話，停在沒有 subagent、背景工作、CI 等待的點時換新 session 接手："
    e = os.environ
    inside = bool(e.get("HC_TERMINAL_ID")) or (e.get("HERDR_ENV") == "1" and bool(e.get("HERDR_PANE_ID"))) or bool(e.get("ORCA_TERMINAL_HANDLE"))
    if inside:
        return (when + f"使用者在場先用 AskUserQuestion 問一次，同意或無人值守就讀 {skill} 照做"
                "（自動駕駛改照它自己的「換新 session」）。任務已完成就不換。")
    return when + "告一段落時建議使用者打 /handoff。任務已完成就不換。"


def drift_note() -> str:
    """載入版落後已安裝版就回一句提醒；讀不到或判斷不了就回空字串（fail-open）。"""
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if not root:
        return ""
    loaded = Path(root).name
    reg = Path.home() / ".claude" / "plugins" / "installed_plugins.json"
    try:
        data = json.loads(reg.read_text(encoding="utf-8"))
        name = json.loads(Path(root, ".claude-plugin", "plugin.json").read_text(encoding="utf-8"))["name"]
        entries = data.get("plugins", {}).get(name + "@" + Path(root).parent.parent.name, [])
        installed = entries[0]["version"]
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return ""
    a, b = version_tuple(loaded), version_tuple(installed)
    if a is None or b is None or a >= b:
        return ""
    return (f"\n[session-style] 本 session 載入的 {name} 是 {loaded}，已安裝的是 {installed}：plugin 只在 session 開始時載入，"
            "之後的修正這個 session 拿不到。")


def main():
    note = handoff_note()
    if note:
        try:
            from rotation import defer
            defer(json.load(sys.stdin)["session_id"])
        except (OSError, KeyError, TypeError, ValueError):
            pass  # 舊版或測試沒有 session id 時仍送出原提醒。
    out = json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                             "additionalContext": MSG + drift_note() + note}},
                     ensure_ascii=False)
    sys.stdout.buffer.write(out.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
