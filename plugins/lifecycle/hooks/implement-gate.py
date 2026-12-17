#!/usr/bin/env python3
"""PreToolUse hook for the Write tool：有 lifecycle 設定的 repo，計畫檔要帶「驗收對照與回填」的最後一個 task。

superpowers 的 brainstorming → writing-plans 會自動交接，不經過 lifecycle:implement，計畫就漏掉 after.md。
原本擋 Skill 叫用、要求改走 implement，擋下後重叫即放行，實測沒有一次改走；改成檢查計畫檔本身。
起因：docs/retrospective/20261217-implement-gate-bypass/report.md。

三個條件同時成立才 deny：
  1. Write 的目標是 `docs/superpowers/plans/*.md`
  2. 該檔往上找到的 git root 有 `.plugharbor/lifecycle.yml`
  3. 內容沒有出現 `after.md`
Edit 既有計畫不檢查（接續實作的 session 不受影響）。任何解析失敗一律 fail-open。
"""
import json
import os
import re
import sys

AFTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "skills", "implement", "references", "after.md").replace("\\", "/")
PLAN = re.compile(r"/docs/superpowers/plans/[^/]+\.md$")
REASON = (
    "[implement-gate] 這個 repo 有 lifecycle 設定，計畫要有最後一個 task 做驗收對照與回填。"
    "加上這個 task 後重寫：「照 " + AFTER + " 做」，計畫開頭的 **Spec** 欄寫設計文件路徑。"
    "使用者明確不要時，在計畫寫一行「不做 after.md：<原因>」。"
)


def has_lifecycle_config(path):
    d = os.path.dirname(path)
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return os.path.isfile(os.path.join(d, ".plugharbor", "lifecycle.yml"))
        parent = os.path.dirname(d)
        if parent == d:
            return False
        d = parent


def main() -> int:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        payload = json.load(sys.stdin)
        if payload.get("tool_name") != "Write":
            return 0
        args = payload.get("tool_input") or {}
        content = args.get("content")
        if not isinstance(content, str) or "after.md" in content:
            return 0
        path = os.path.abspath(os.path.join(payload.get("cwd") or os.getcwd(), args["file_path"]))
        if not PLAN.search(path.replace("\\", "/")) or not has_lifecycle_config(path):
            return 0
    except Exception:
        return 0
    json.dump({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON,
        }
    }, sys.stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
