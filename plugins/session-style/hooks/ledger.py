"""量測檔 stops.jsonl 的共用寫入與題目標記解析（ask-question-guard、stop-ledger 共用）。

位置：$CLAUDE_CONFIG_DIR/feedback-loop/stops.jsonl，沒設就 ~/.claude/feedback-loop/stops.jsonl（本機，不進 repo）。
超過 5 MB 時改名成 stops.1.jsonl（只留一代）再重寫。檢查大小、輪替、追加在同一把鎖（stops.lock，不隨輪替更換）
的臨界區內；取鎖最多等 1 秒，取不到就放棄寫入。寫入失敗一律吞掉（fail-open）。
"""
import json
import os
import re
import time

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt
except ImportError:
    msvcrt = None

MAX_BYTES = 5 * 1024 * 1024
LOCK_WAIT = 1.0


def ledger_path() -> str:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(base, "feedback-loop", "stops.jsonl")


def _try_lock(fh) -> bool:
    try:
        if fcntl:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif msvcrt:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False


def _unlock(fh) -> None:
    try:
        if fcntl:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        elif msvcrt:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass


def append(event: dict) -> None:
    try:
        path = ledger_path()
        d = os.path.dirname(path)
        os.makedirs(d, exist_ok=True)
        rec = dict(event)
        rec.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        with open(os.path.join(d, "stops.lock"), "a+b") as lock:
            deadline = time.time() + LOCK_WAIT
            while not _try_lock(lock):
                if time.time() >= deadline:
                    return  # 取不到鎖：放棄這筆，不卡住 hook
                time.sleep(0.02)
            try:
                if os.path.exists(path) and os.path.getsize(path) > MAX_BYTES:
                    os.replace(path, os.path.join(d, "stops.1.jsonl"))
                with open(path, "a", encoding="utf-8") as f:
                    f.write(line)
            finally:
                _unlock(lock)
    except Exception:
        pass


# ---- 題目標記解析 ----
LABELS = (("要你決定", "decide"), ("只有你知道", "know"))
MIN_REASON = 4
_PAIRS = {"「": "」", "『": "』", "“": "”"}
_TOGGLES = ('"', "`")


def _quoted_flags(text: str) -> list:
    """每個字元是否落在引號（「」『』“”""`）內。"""
    flags, close = [], None
    for ch in text:
        if close is None:
            if ch in _PAIRS:
                close = _PAIRS[ch]
            elif ch in _TOGGLES:
                close = ch
            flags.append(close is not None)
        else:
            flags.append(True)
            if ch == close:
                close = None
    return flags


def parse_marker(text: str):
    """回傳 (kind, reason)：kind 為 decide／know／none。標記要在引號外，且後面理由去掉空白標點至少 4 字。"""
    text = text or ""
    flags = _quoted_flags(text)
    for label, kind in LABELS:
        for m in re.finditer(label + r"[：:]", text):
            if flags[m.start()]:
                continue
            reason = text[m.end():].strip()
            if len(re.sub(r"[\W_]+", "", reason)) >= MIN_REASON:
                return kind, reason[:200]
    return "none", ""
