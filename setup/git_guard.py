#!/usr/bin/env python3
"""只為指定的專案或 session 產生一條 PreToolUse 設定。沒有啟用時不註冊。"""
import argparse
import json
from pathlib import Path
import re
import runpy
import shlex
import sys


def preview(args):
    command = [sys.executable, "-B", str(Path(__file__).resolve()), "--host", args.host]
    if args.project:
        command.extend(["--project", str(args.project)])
    if args.session:
        command.extend(["--session", args.session])
    handler = {"type": "command", "command": shlex.join(command)}
    if args.host == "agy":
        return {"plugharbor-git": {"PreToolUse": [{"matcher": "run_command", "hooks": [handler]}]}}
    return {"hooks": {"PreToolUse": [{"matcher": "^Bash$", "hooks": [handler]}]}}


def in_scope(data, args):
    sid = data.get("conversationId" if args.host == "agy" else "session_id")
    if args.session and sid == args.session:
        return True
    if not args.project:
        if not sid:
            raise ValueError("缺少 session ID")
        return False
    if not data.get("cwd") or not Path(data["cwd"]).is_absolute():
        raise ValueError("缺少 cwd")
    cwd = Path(data["cwd"]).resolve(strict=True)
    for directory in (cwd, *cwd.parents):
        if directory == args.project:
            return True
        if (directory / ".git").exists():
            break
    return False


def inspect(data, args):
    if not in_scope(data, args):
        return None
    root = Path(__file__).resolve().parent
    guard = runpy.run_path(str(root / "hooks/guard.py"))
    tool, values = guard["normalize"](data)
    if tool != "Bash":
        return None
    command = values.get("command")
    if not isinstance(command, str) or not command.strip():
        raise ValueError("缺少 shell 指令")
    rules = [guard["_parse"](root / "guards" / (name + ".md"))
             for name in ("git-add-all", "git-destructive")]
    if not all(rules):
        raise ValueError("防護規則不完整")
    decision = guard["decide"](data, rules)
    if decision:
        return decision["permissionDecisionReason"]
    if re.search(r"(?:^|[;&|])\s*git\s+push\b[^;&|\n]*\s(?:--delete\b|-d\b|[+:]\S)", command):
        return "刪除遠端分支或強制更新前需人工確認"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, choices=["claude", "codex", "agy"])
    parser.add_argument("--project", type=Path)
    parser.add_argument("--session")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if not (args.project or args.session):
        parser.error("須指定專案或 session")
    if args.project:
        if not args.project.is_absolute() or not args.project.is_dir() or args.project.resolve().parent == args.project.resolve():
            parser.error("請明確指定有效的專案絕對路徑")
        args.project = args.project.resolve()
    if args.preview:
        print(json.dumps(preview(args), ensure_ascii=False))
        print("僅預覽，尚未啟用。限定指定專案或 session。僅檢查直接 Git shell 指令，"
              "不含別名、其他工具或未信任事件。需核准時拒絕。", file=sys.stderr)
        return
    try:
        reason = inspect(json.load(sys.stdin), args)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, re.error) as error:
        reason = f"無法確認 Git 防護條件，停止本次工具呼叫（{type(error).__name__}）"
    if reason:
        if args.host == "agy":
            print(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False))
        else:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                  "permissionDecision": "deny", "permissionDecisionReason": reason}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
