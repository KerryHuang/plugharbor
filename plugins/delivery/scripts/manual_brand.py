# -*- coding: utf-8 -*-
"""手冊封面的品牌文字：--brand 優先，其次設定 manual-brand，都沒有就是空字串（不寫任何品牌）。"""
import os
import subprocess
import sys
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "config.py"


def resolve_brand(cli_brand):
    if cli_brand is not None:
        return cli_brand.strip()
    # Windows 子程序預設 cp950 輸出，父程序以 UTF-8 讀會解碼失敗（stderr 變 None）：兩端都指定 UTF-8
    r = subprocess.run([sys.executable, str(CONFIG), "get", "manual-brand"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    # 退出碼 2 含缺檔、缺鍵（沒設定，不是錯誤）與格式錯誤（config.py 訊息含「格式錯誤」，要中止）
    if r.returncode == 2 and "格式錯誤" not in r.stderr:
        return ""
    if r.returncode != 0:  # 6 沒裝 PyYAML、3 舊檔名等：不能當成沒設定而靜默寫出沒有品牌的手冊
        sys.exit(r.stderr.strip() or "讀取 manual-brand 失敗（config.py 退出碼 %d）" % r.returncode)
    value = r.stdout.strip()
    return "" if value[:1] in "{[" else value  # manual-brand 只收字串
