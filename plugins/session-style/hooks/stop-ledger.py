#!/usr/bin/env python3
"""Stop hook：失敗收手擋一次（B）＋每回合量測紀錄（C），同一支，擋不擋的判斷直接寫進同一筆紀錄。

起因：使用者 2026-12-21 指示非決策問題不該阻擋開發（設計見 docs/superpowers/specs/2026-12-21-agent-self-unblock-design.md）。
B：本回合（最後一則真正使用者 prompt 之後、不含 sidechain）最後一次「測試或 build 類」Bash／PowerShell 指令失敗
（tool_result is_error），就擋一次，叫它修到綠燈或寫明失敗原因；stop_hook_active 為真（已擋過）放行。
「最後一次」就是之後沒有任何清單內指令成功。已知盲區：管線吞掉失敗碼、經 Skill／subagent 跑的測試看不到。
C：每次 Stop 追加一筆 turn 事件到 feedback-loop/stops.jsonl（寫入與輪替見 ledger.py）。
無人值守 worker 一樣適用。所有錯誤 fail-open。
"""
import json
import os
import re
import shlex
import sys

import ledger

TAIL_BYTES = 4 * 1024 * 1024
STATUS = ("✅", "⏳", "❓", "💬")
OPS = {"&&", ";", "|", "||", "&", "|&"}
SHELLS = {"bash", "sh", "zsh"}
PYTHONS = {"python", "python3", "py"}
# 之後有漏的往這裡補：(第 1 個 token, 第 2 個 token 須在的集合；None 表示不限)
SUBCMDS = [
    ("npm", {"test", "run"}), ("go", {"test"}), ("cargo", {"test", "build"}),
    ("dotnet", {"test", "build"}), ("make", {"test"}),
]
BLOCK_REASON = ("最後一次測試／build 失敗就要結束回合：先修到綠燈再收工；"
                "同一問題已連修 3 次仍失敗，就停下，寫明失敗原因、已排除的假設與卡在哪。")


def read_rows(path):
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - TAIL_BYTES))
        data = f.read().decode("utf-8", "replace")
    rows = []
    for line in data.splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            rows.append(rec)
    return rows


def blocks(row):
    content = (row.get("message") or {}).get("content")
    return [c for c in content if isinstance(c, dict)] if isinstance(content, list) else []


def is_tool_result(row):
    return any(b.get("type") == "tool_result" for b in blocks(row))


def result_text(block):
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(x.get("text", "") for x in c if isinstance(x, dict))
    return ""


def _segments(command):
    return _scan(command)[0]


def partly_unread(command):
    """指令有沒看完的部分（heredoc 之後、引號沒收尾）：裡面可能藏著測試，成功時當作可能已修。"""
    return _scan(command)[1]


def _scan(command):
    """只對引號外的真正運算子（&& || | ; & 與換行）切段，每段回傳 token 清單。

    heredoc（<<）只看指令那一行，之後的內容全部略過（多個 heredoc、分隔字判斷都不必做，寧可漏擋）；
    引號外以 # 起頭的 token 到行尾是註解；引號沒收尾、解析不了就當不是測試指令（放行）。
    """
    segs, buf = [], []
    quote = None
    i, n = 0, len(command)
    heredoc = False  # 本行有 heredoc：本行結束後其餘內容全部略過
    truncated = False
    while i < n:
        ch = command[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                buf.append(command[i + 1])
                i += 1
            elif ch == quote:
                quote = None
        elif ch == "\\" and i + 1 < n:
            buf.append(ch + command[i + 1])
            i += 1
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
        elif command.startswith("<<<", i):
            buf.append("<<<")
            i += 2
        elif command.startswith("<<", i):
            heredoc = True
            m = re.match(r"<<-?\s*(?:'[^']*'|\"[^\"]*\"|\S+)", command[i:])
            i += (m.end() if m else 2) - 1
        elif ch == "#" and (not buf or buf[-1] in " \t"):
            j = command.find("\n", i)  # 註解到行尾
            if j < 0:
                break
            i = j
            continue
        elif ch in ";&|\n":
            if i + 1 < n and ch in "&|" and command[i + 1] == ch:
                i += 1
            segs.append("".join(buf))
            buf = []
            if ch == "\n" and heredoc:
                buf = None
                if i + 1 < n:
                    truncated = True
                break
        else:
            buf.append(ch)
        i += 1
    if quote:
        return [], True
    if buf is not None:
        segs.append("".join(buf))
    out = []
    for text in segs:
        try:
            toks = shlex.split(text)
        except ValueError:
            continue
        if toks:
            out.append(toks)
    return out, truncated


def _head(seg):
    """略過 cd …、環境變數設定後的指令 token 清單。"""
    i = 0
    while i < len(seg) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", seg[i]):
        i += 1
    if i < len(seg) and seg[i] == "cd":
        return []
    return seg[i:]


def is_test_cmd(command):
    for seg in _segments(command or ""):
        h = _head(seg)
        if not h:
            continue
        cmd = os.path.basename(h[0])
        if cmd in ("pytest", "py.test"):
            return True
        if cmd in PYTHONS:
            rest = h[1:]
            if "-m" in rest[:3]:
                k = rest.index("-m")
                if k + 1 < len(rest) and rest[k + 1] in ("pytest", "unittest"):
                    return True
            if rest and os.path.basename(rest[0]) == "validate.py":
                return True
            continue
        if cmd == "node":
            for t in h[1:]:
                if t == "--test":
                    return True
                if t == "--" or not t.startswith("-"):
                    break  # 選項終止符或 script 路徑之後的參數都不是 node 自己的
            continue
        if cmd == "validate.py":
            return True
        for name, subs in SUBCMDS:
            if cmd == name and len(h) > 1 and h[1] in subs:
                if name == "npm" and h[1] == "run":
                    if len(h) > 2 and h[2] in ("test", "build"):
                        return True
                    continue
                return True
        script = h[1] if cmd in SHELLS and len(h) > 1 else (h[0] if cmd.endswith(".sh") else "")
        if script.endswith(".sh") and "/tests/" in script.replace("\\", "/"):
            return True
    return False


def analyze(rows, payload):
    starts = [j for j, r in enumerate(rows)
              if r.get("type") == "user" and not r.get("isSidechain") and not is_tool_result(r)
              and r.get("promptSource") != "system" and not r.get("isMeta")]  # isMeta：Stop hook 回饋等系統注入
    turn = [r for r in (rows[starts[-1] + 1:] if starts else rows) if not r.get("isSidechain")]
    uses, results, order = {}, {}, []
    guards, stop_blocks, texts = [], 0, []
    for r in turn:
        t = r.get("type")
        if t == "assistant":
            for b in blocks(r):
                if b.get("type") == "tool_use":
                    uses[b.get("id")] = b
                    order.append(b.get("id"))
                elif b.get("type") == "text":
                    texts.append(b.get("text", ""))
        elif t == "user":
            for b in blocks(r):
                if b.get("type") != "tool_result":
                    continue
                results[b.get("tool_use_id")] = b
                m = re.match(r"\s*PreToolUse:[^\s]+ hook error:\s*([^：:\n]*)", result_text(b)) if b.get("is_error") else None
                if m:
                    guards.append(m.group(1).strip())
        elif t == "attachment":
            a = r.get("attachment") or {}
            if a.get("type") == "hook_blocking_error" and a.get("hookEvent") == "Stop":
                stop_blocks += 1
    asks = []
    last_test_error = False
    for uid in order:
        u = uses[uid]
        res = results.get(uid)
        err = bool(res and res.get("is_error"))
        if u.get("name") == "AskUserQuestion" and res and not err:
            for q in (u.get("input") or {}).get("questions") or []:
                text = (q.get("question") or "") if isinstance(q, dict) else ""
                kind, reason = ledger.parse_marker(text)
                asks.append({"kind": kind, "reason": reason, "question": "".join(text.split())[:80]})
        elif u.get("name") in ("Bash", "PowerShell"):
            cmd = (u.get("input") or {}).get("command")
            if is_test_cmd(cmd):
                last_test_error = err
            elif not err and partly_unread(cmd or ""):
                last_test_error = False  # 沒看完的成功指令可能含測試：寧可漏擋
    last = payload.get("last_assistant_message") or (texts[-1] if texts else "")
    found = [(last.find(s), s) for s in STATUS if s in last]
    status = min(found)[1] if found else ""
    return {"status": status, "asks": asks, "guards": guards, "stop_blocks": stop_blocks,
            "test_failed": last_test_error}


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    payload = json.loads(sys.stdin.read() or "{}")
    path = payload.get("transcript_path")
    if not path or not os.path.exists(path):
        return
    info = analyze(read_rows(path), payload)
    active = bool(payload.get("stop_hook_active"))
    fail_stop = "none"
    if info["test_failed"]:
        fail_stop = "released" if active else "blocked"
    ledger.append({
        "event": "turn", "cwd": payload.get("cwd") or os.getcwd(), "session_id": payload.get("session_id"),
        "stop_hook_active": active, "status": info["status"],
        "asks": info["asks"], "ask_count": len(info["asks"]),
        "pretooluse_blocks": len(info["guards"]), "pretooluse_blockers": info["guards"],
        "stop_blocks": info["stop_blocks"], "fail_stop": fail_stop,
    })
    if fail_stop == "blocked":
        sys.stdout.buffer.write(json.dumps({"decision": "block", "reason": BLOCK_REASON}, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # fail-open
        print(f"[stop-ledger] {e}", file=sys.stderr)
    sys.exit(0)
