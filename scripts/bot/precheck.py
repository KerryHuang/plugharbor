"""harbor-bot 的前置檢查：Orca automation 依 exit code 決定要不要叫醒 agent。

exit 0：有 findings，叫醒 agent。exit 3：沒有 findings（印 NO_FINDINGS），跳過。
腳本本身崩潰一律當成有 finding（precheck-error，exit 0），不能靜默跳過。

用法：python3 scripts/bot/precheck.py --mode weekly|monthly --out <path> [--repo <path>]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import traceback
from collections.abc import Callable
from datetime import datetime
from functools import partial
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

Finding = dict  # 鍵：id、kind、severity（high|medium|low）、detail、autofix

EXIT_FINDINGS = 0
EXIT_NO_FINDINGS = 3

EMAIL = re.compile(r"[\w.+%-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")


def redact(text: str) -> str:
    """公開 repo 的輸出不得含個人路徑與 email：家目錄換成 ~，email 換成 <email>。"""
    home = Path.home()
    if home.parent != home:  # 家目錄是根目錄時不換，否則每個斜線都中
        # OSError 的訊息是 repr 過的路徑，反斜線會成對出現
        pattern = r"[\\/]+".join(map(re.escape, re.split(r"[\\/]", str(home))))
        text = re.sub(pattern + r"(?![\w-])", "~", text, flags=re.IGNORECASE)
    return EMAIL.sub("<email>", text)


def finding(kind: str, severity: str, detail: str, autofix: bool = False, key: str = "") -> Finding:
    fid = f"{kind}:{key}" if key else kind
    return {"id": fid, "kind": kind, "severity": severity, "detail": redact(detail), "autofix": autofix}


def check_validate(repo: Path, run=subprocess.run) -> list[Finding]:
    result = run(
        [sys.executable, str(repo / "scripts" / "ci" / "validate.py")],
        cwd=repo,
        env={**os.environ, "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode == 0:
        return []
    # validate.py 自己崩潰時 stdout 是空的，改取 stderr
    output = result.stdout.strip() or result.stderr.strip()
    return [finding("validate-fail", "high", "\n".join(output.splitlines()[-20:]), autofix=True)]


def check_ci(run=subprocess.run) -> list[Finding]:
    result = run(
        ["gh", "run", "list", "--branch", "main", "--workflow", "validate.yml",
         "--limit", "1", "--json", "conclusion"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(f"gh run list exit {result.returncode}: {result.stderr.strip()}")
    runs = json.loads(result.stdout)
    if not runs:
        raise RuntimeError("gh run list 查無 validate.yml 在 main 的執行紀錄")
    if runs[0]["conclusion"] != "failure":
        return []
    return [finding("ci-red", "high", "main 最近一次 validate.yml 執行失敗")]


def check_monthly_due(mode: str) -> list[Finding]:
    if mode != "monthly":
        return []
    return [finding("monthly-healthcheck", "medium", "每月健檢到期")]


def build_checks(mode: str, repo: Path) -> list[Callable[[], list[Finding]]]:
    return [
        partial(check_validate, repo),
        partial(check_ci, run=partial(subprocess.run, cwd=repo)),
        partial(check_monthly_due, mode),
    ]


def run_checks(mode: str, checks: list[Callable[[], list[Finding]]]) -> list[Finding]:
    findings = []
    for check in checks:
        try:
            # 持久化邊界：check 直接回傳的 dict 沒經過 finding()，這裡再遮蔽一次
            findings.extend([{**f, "detail": redact(f["detail"])} for f in check()])
        except Exception as e:
            name = getattr(getattr(check, "func", check), "__name__", repr(check))
            findings.append(finding("precheck-error", "high", f"{name}: {e}", key=f"{mode}:{name}"))
    return findings


class RedactingParser(argparse.ArgumentParser):
    def error(self, message):
        super().error(redact(message))


def main(argv: list[str]) -> int:
    parser = RedactingParser(description="harbor-bot 前置檢查")
    parser.add_argument("--mode", required=True, choices=["weekly", "monthly"])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)

    findings = run_checks(args.mode, build_checks(args.mode, args.repo.resolve()))
    report = {
        "mode": args.mode,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "findings": findings,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not findings:
        print("NO_FINDINGS")
        return EXIT_NO_FINDINGS
    return EXIT_FINDINGS


def cli(argv: list[str]) -> int:
    try:
        return main(argv)
    except Exception as e:
        # 連結果檔都寫不出來時，至少把 finding 印出來並叫醒 agent
        print(redact(traceback.format_exc()), file=sys.stderr, end="")
        print(json.dumps(finding("precheck-error", "high", f"precheck: {e}"), ensure_ascii=False))
        return EXIT_FINDINGS


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
