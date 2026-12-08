#!/usr/bin/env python3
"""印出整組 Python 套件都能 import 的直譯器：目前這支，不行再 plugin venv；都不行 exit 1。"""
import json
import subprocess
import sys
from pathlib import Path


def pick(check, candidates):
    for python in candidates:
        try:
            if subprocess.run([python, "-c", check], capture_output=True).returncode == 0:
                return python
        except OSError:
            continue
    return None


def main():
    here = Path(__file__).resolve()
    sys.path.insert(0, str(here.parents[3] / "scripts"))
    from deps_bootstrap import venv_python

    deps = json.loads((here.parents[1] / "deps.json").read_text(encoding="utf-8"))["deps"]
    check = next(d["check"] for d in deps if d["kind"] == "python")
    found = pick(check, [sys.executable, str(venv_python("doc-convert"))])
    if not found:
        print("沒有任何直譯器裝齊 PDF 轉檔套件：重跑相依檢查", file=sys.stderr)
        return 1
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(found)
    return 0


if __name__ == "__main__":
    sys.exit(main())
