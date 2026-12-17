#!/usr/bin/env python3
"""Stop hook：主 session 的 context 超過門檻時，提醒使用者換題先 /clear。

每輪重送整份 context，長 session 換題不清會每輪重讀前一件事（2026-10-21 /usage：
「Start fresh when you switch tasks」佔近 24h 用量 62%）。只用 systemMessage 給人看，
不進 Claude 的 context；不擋停止。超過 THRESHOLD 後每多長 STEP 才再提醒一次。
換題建議主要由 agent 在主題轉換時提（使用者 CLAUDE.md 的回合結尾規則），這裡補「同一件事做太久」的提醒。
門檻須低於自動壓縮點（autoCompactWindow 400K 實際約 367K 觸發）；0.9.3 設 400K 時永遠到不了。
STEP 夠大，壓縮前只提醒一次；壓縮後掉回門檻下會重置。
任何例外吞掉、exit 0（hook fail-open：提醒失效不該擋住停止）。
"""
import json
import os
import sys
from pathlib import Path

THRESHOLD = 250_000
STEP = 150_000
TAIL_BYTES = 512 * 1024


def version_tuple(v):
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return None


def find_handoff(root: Path):
    """agent-ops 的 handoff SKILL.md；找不到回 None（session-style 可單獨安裝）。與 compact-context.py 同一份判斷。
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


def last_context(transcript):
    """transcript 尾端最後一筆主鏈 assistant 的 context 大小（input＋cache）。"""
    with open(transcript, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - TAIL_BYTES))
        lines = f.read().decode("utf-8", "ignore").splitlines()
    latest = None
    for line in reversed(lines):
        if '"usage"' not in line and '"token_count"' not in line and '"compacted"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        kind = d.get("type")
        if kind == "compacted":
            return latest or 0, THRESHOLD, True
        if kind == "assistant" and not d.get("isSidechain"):
            u = (d.get("message") or {}).get("usage") or {}
            if "input_tokens" in u:
                return (u["input_tokens"] + u.get("cache_read_input_tokens", 0)
                        + u.get("cache_creation_input_tokens", 0)), THRESHOLD, False
        payload = d.get("payload") or {}
        if not isinstance(payload, dict):
            continue
        # Codex 的 input_tokens 已含快取。只看最新請求，不用整個 thread 的累計。
        if kind == "event_msg" and payload.get("type") == "token_count":
            info = payload.get("info") or {}
            usage = info.get("last_token_usage") or {}
            window = info.get("model_context_window")
        elif kind == "token_usage_record":
            usage, window = payload.get("usage") or {}, None
        else:
            continue
        count = usage.get("input_tokens")
        if latest is None and type(count) is int and count >= 0:
            latest = count
        if latest is not None and type(window) is int and window > 1:
            return latest, min(THRESHOLD, window * 4 // 5), True
    return (latest, THRESHOLD, True) if latest is not None else None


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    payload = json.load(sys.stdin)
    sid = payload.get("session_id") or ""
    transcript = payload.get("transcript_path") or ""
    from rotation import marker, defer
    if not sid or not os.path.isfile(transcript):
        return
    result = last_context(transcript)
    if result is None:
        return
    ctx, limit, codex = result
    state = marker(sid).with_suffix("")
    if ctx < limit:
        state.unlink(missing_ok=True)   # compact 後掉回門檻下，再長上來要重新提醒
        return
    bucket = (ctx - limit) // STEP
    try:
        last = int(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = -1
    if bucket <= last:
        return
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(str(bucket), encoding="utf-8")
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    available = root and find_handoff(Path(root))
    if available:
        defer(sid)
    cont = ("先跑 /handoff 落交接檔再 /clear" if available
            else "先把進度與待辦寫進檔案再 /clear")
    msg = ("context %dK：每輪都會整份重送。要換主題就先 /rename 再 /clear"
           "（之後可 /resume 找回）；同一件事還要接續，%s。") % (ctx // 1000, cont)
    if codex:
        msg = f"context {ctx // 1000}K：換題可用 /clear。任務未完時先寫交接檔，再確認是否換新。"
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"systemMessage": msg}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
