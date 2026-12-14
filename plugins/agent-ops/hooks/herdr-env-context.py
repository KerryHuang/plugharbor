#!/usr/bin/env python3
"""SessionStart hook：在 herdr 內就告訴 agent，免得它為了確認能否開 pane 多跑一次檢查、還講給使用者聽。

另把 session_id 記到 hc／Orca 終端的狀態檔（換新 session 靠它偵測 /clear 完成）。
不在 herdr 內時不輸出；沒有這支 hook 的 CLI 仍照 dispatch 規則自行檢查。
在 herdr 內＝HC_TERMINAL_ID 非空（Herdr.app），或 HERDR_ENV=1 且 HERDR_PANE_ID 非空（herdr TUI）。
"""
import json
import os
import sys

MSG = ("[agent-ops] 本 session 在 herdr 內，不必再檢查能否開 pane，也不必向使用者提這件事。"
       "這只代表「能開」；該不該開仍照派工判準，長任務照判準表開 pane。")


# (終端代號的環境變數, 狀態目錄下的子目錄)：hc 供 mux.py session 讀，Orca 供 self-rotate.sh 讀
SESSION_STORES = (("HC_TERMINAL_ID", "hc-sessions"), ("ORCA_TERMINAL_HANDLE", "orca-sessions"))


def record_session_id():
    """把 hook 輸入的 session_id 記到 <子目錄>/<終端代號>。任何失敗都略過。"""
    stores = []
    for var, sub in SESSION_STORES:
        term = os.environ.get(var, "")
        if term and "/" not in term and "\\" not in term and not term.startswith("."):
            stores.append((sub, term))
    if not stores:
        return
    try:
        sid = json.loads(sys.stdin.buffer.read().decode("utf-8")).get("session_id")
        if not isinstance(sid, str) or not sid.strip():
            return
        base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
        for sub, term in stores:
            d = os.path.join(base, "plugharbor", sub)
            os.makedirs(d, exist_ok=True)
            final = os.path.join(d, term)
            tmp = f"{final}.{os.getpid()}.tmp"  # 先寫暫存檔再換名：讀的人不會看到寫一半的空檔
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(sid.strip() + "\n")
            os.replace(tmp, final)
    except Exception:
        pass


def in_herdr():
    """與 mux.detect_backend != "none" 一致（hook 不呼叫 mux.py，各自內嵌；test_mux_parity.py 對照）。"""
    e = os.environ
    return bool(e.get("HC_TERMINAL_ID")) or (e.get("HERDR_ENV") == "1" and bool(e.get("HERDR_PANE_ID")))


def main():
    record_session_id()
    if not in_herdr():
        return 0
    out = json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": MSG}},
                     ensure_ascii=False)
    sys.stdout.buffer.write(out.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
