#!/usr/bin/env python3
"""docs/feature.md 的行尾票號（清單項與節標題的 ` #n`）必須是本 repo 存在的 issue、不是 PR，且不重複。

自己預編的票號遲早撞上 PR 或另一張票。起因：docs/retrospective/20261217-implement-gate-bypass/report.md。
用 `gh` 取全部 issue；取不到、取回空的或清單沒有任何票號都算失敗。
"""
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TICKET = re.compile(r"^(?:##+ |\s*- \[.\] ).* #(\d+)$")


def tickets(text):
    return [int(m.group(1)) for line in text.splitlines() if (m := TICKET.match(line.rstrip()))]


def problems(numbers, issues):
    """issues：{號碼: 是否為 PR}。"""
    if not numbers or not issues:
        return ["清單票號或 GitHub issue 清單是空的，無法比對"]
    out = []
    for n, count in sorted(collections.Counter(numbers).items()):
        if n not in issues:
            out.append(f"#{n} 不存在：先 create，行尾只寫回傳的號碼")
        elif issues[n]:
            out.append(f"#{n} 是 PR 不是 issue：先 create，行尾只寫回傳的號碼")
        if count > 1:
            out.append(f"#{n} 在清單出現 {count} 次")
    return out


def fetch_issues():
    # {owner}/{repo} 由 gh 依目前 repo 代入；issues API 會一併回 PR
    out = subprocess.run(
        ["gh", "api", "--paginate", "repos/{owner}/{repo}/issues?state=all&per_page=100",
         "--jq", ".[] | [.number, has(\"pull_request\")] | @json"],
        cwd=ROOT, check=True, capture_output=True, encoding="utf-8").stdout
    return dict(json.loads(line) for line in out.splitlines())


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    numbers = tickets((ROOT / "docs" / "feature.md").read_text(encoding="utf-8"))
    found = problems(numbers, fetch_issues())
    for p in found:
        print(p)
    print(f"行尾票號 {len(numbers)} 個，問題 {len(found)} 項")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
