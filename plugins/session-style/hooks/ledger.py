"""量測檔 stops.jsonl 的共用寫入（ask-question-guard、stop-ledger 共用）。

位置：$CLAUDE_CONFIG_DIR/feedback-loop/stops.jsonl，沒設就 ~/.claude/feedback-loop/stops.jsonl（本機，不進 repo）。
超過 5 MB 時改名成 stops.1.jsonl（只留一代）再重寫。寫入失敗一律吞掉（fail-open）。
"""
import json
import os
import time

MAX_BYTES = 5 * 1024 * 1024


def ledger_path() -> str:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(base, "feedback-loop", "stops.jsonl")


def append(event: dict) -> None:
    try:
        path = ledger_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > MAX_BYTES:
            os.replace(path, os.path.join(os.path.dirname(path), "stops.1.jsonl"))
        rec = dict(event)
        rec.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass
