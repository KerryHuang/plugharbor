"""harbor-bot 的前置檢查：Orca automation 依 exit code 決定要不要叫醒 agent。

exit 0：有 findings，叫醒 agent。exit 3：沒有 findings（印 NO_FINDINGS），跳過。
腳本本身崩潰一律當成有 finding（precheck-error，exit 0），不能靜默跳過。

用法：python3 scripts/bot/precheck.py --mode weekly|monthly --out <path> [--repo <path>]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
import urllib.request
from collections.abc import Callable
from datetime import datetime
from functools import partial
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

Finding = dict  # 鍵：id、kind、severity（high|medium|low）、detail、autofix

EXIT_FINDINGS = 0
EXIT_NO_FINDINGS = 3

CLIS = ("claude", "codex", "agy", "pi", "herdr", "orca")
SKILLS_URL = "https://skills.sh/api/search?q=claude%20code%20plugin"
TOP = 30
PARTIAL = "__partial__"  # default_fetch 用這個 key 回報「有一個來源失敗」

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


def check_lock(repo: Path, run=subprocess.run) -> list[Finding]:
    lock = repo / "harvest-lock.json"
    if not lock.exists():
        return []
    text = lock.read_text(encoding="utf-8").strip()
    if not text or json.loads(text) in ([], {}):
        return []
    harvest = repo / "plugins" / "research" / "skills" / "plugin-harvest" / "scripts" / "harvest.py"
    result = run(
        [sys.executable, str(harvest), "lock", "check", "harvest-lock.json"],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode == 0:
        return []
    if result.returncode != 3:
        raise RuntimeError(f"harvest.py lock check exit {result.returncode}: {result.stderr.strip()}")
    findings, unreachable = [], []
    for line in filter(None, map(str.strip, result.stdout.splitlines())):
        status, _, rest = line.partition(" ")
        if status.startswith("SAME") or status == "PINNED":
            continue
        if status == "UNREACHABLE":
            unreachable.append(line)
        else:  # UPDATED、LICENSE-CHANGED；不認得的行也當變動，交給 agent 看
            key = rest.split(" ")[0]
            findings.append(finding("lock-changed", "medium", line, key=key))
    if unreachable or not findings:
        detail = "\n".join(unreachable) or "harvest.py lock check exit 3，但沒有可辨識的變動行"
        findings.append(finding("precheck-error", "high", detail, key="lock"))
    return findings


def default_probe(name: str, run=subprocess.run, which=shutil.which) -> str | None:
    """回傳 --version 的第一行；沒裝回 None。裝了卻問不到版本就丟例外。"""
    path = which(name)
    if path is None:
        return None
    result = run([path, "--version"], capture_output=True, text=True,
                 encoding="utf-8", errors="replace", timeout=60)
    lines = result.stdout.strip().splitlines()
    if result.returncode != 0 or not lines:
        raise RuntimeError(f"{name} --version exit {result.returncode}，沒有版本輸出")
    return lines[0].strip()


def load_snapshot(path: Path) -> dict:
    """只有檔案不存在才算首次執行；內容壞掉就丟例外，原檔留著不覆寫。"""
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"快照不是 JSON 物件：{path.name}")
    return data


def save_snapshot(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check_cli_versions(state: Path, probe: Callable[[str], str | None] = default_probe) -> list[Finding]:
    snapshot = state / "cli-versions.json"
    old = load_snapshot(snapshot)
    findings, current = [], {}
    for name in CLIS:
        try:
            version = probe(name)
        except Exception as e:  # 一個 CLI 壞掉不擋其他的；基準保留舊值
            findings.append(finding("precheck-error", "high", f"{name}: {e}", key=f"cli:{name}"))
            current[name] = old.get(name)
            continue
        current[name] = None if version is None else redact(version)
        if old.get(name) and current[name] and old[name] != current[name]:
            detail = f"{name}: {old[name]} -> {current[name]}"
            findings.append(finding("cli-upgraded", "low", detail, key=name))
    save_snapshot(snapshot, current)
    return findings


def default_fetch(urlopen=urllib.request.urlopen, run=subprocess.run) -> list[dict]:
    """skills.sh 與 GitHub 各取前 30 名。單邊失敗附一筆 __partial__，兩邊都失敗才丟例外。"""

    def skills_sh():
        with urlopen(SKILLS_URL, timeout=20) as response:
            skills = json.load(response)["skills"]
        # API 依相關性排序，排行要自己按安裝數排
        skills = sorted(skills, key=lambda s: s["installs"], reverse=True)
        return [{"key": s["id"], "source": "skills.sh", "score": s["installs"]} for s in skills]

    def github():
        result = run(
            ["gh", "search", "repos", "claude code plugin", "--sort", "stars",
             "--limit", str(TOP), "--json", "fullName,stargazersCount"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if result.returncode != 0:
            raise RuntimeError(f"gh search exit {result.returncode}: {result.stderr.strip()}")
        return [{"key": r["fullName"], "source": "github", "score": r["stargazersCount"]}
                for r in json.loads(result.stdout)]

    rows, errors = [], {}
    for source, fetch_source in (("skills.sh", skills_sh), ("github", github)):
        try:
            found = fetch_source()[:TOP]
            if not found:
                raise RuntimeError("查回 0 筆")
            rows.extend(found)
        except Exception as e:
            errors[source] = f"{source}: {e}"
    if not rows:
        raise RuntimeError("；".join(errors.values()))
    return rows + [{"key": PARTIAL, "source": s, "score": 0, "error": e} for s, e in errors.items()]


def check_external(state: Path, fetch: Callable[[], list[dict]] = default_fetch) -> list[Finding]:
    rows = fetch()
    findings = [finding("precheck-error", "low", f"外部排行只查到一邊：{r.get('error', r['source'])}",
                        key=f"external:{r['source']}")
                for r in rows if r["key"] == PARTIAL]
    current = {r["key"]: r["source"] for r in rows if r["key"] != PARTIAL}
    if not current:
        raise RuntimeError("外部排行查回 0 筆")
    snapshot = state / "external-rank.json"
    old = load_snapshot(snapshot)
    # 基準裡還沒出現過的來源（首次執行，或先前一直失敗）只建基準，不算新進榜
    baselined = set(old.values())
    for key, source in current.items():
        if key not in old and source in baselined:
            findings.append(finding("external-new", "low", f"{key}（{source}）", key=key))
    # 失敗那邊的舊 key 要留著，否則下次全變新進榜；成功那邊完全以本輪為準
    failed = {r["source"] for r in rows if r["key"] == PARTIAL}
    current = {**{k: s for k, s in old.items() if s in failed}, **current}
    save_snapshot(snapshot, dict(sorted(current.items())))
    return findings


def check_pending(state: Path) -> list[Finding]:
    """上一輪沒處理完的項目（agent 維護的 pending.json）要能叫醒 agent；cli-upgraded 等月健檢。"""
    path = state / "pending.json"
    if not path.exists():
        return []
    items = json.loads(path.read_text(encoding="utf-8"))
    keys = ("id", "kind", "detail", "first_seen")
    if not isinstance(items, list) or not all(
            isinstance(i, dict) and all(isinstance(i.get(k), str) for k in keys) for i in items):
        raise ValueError(f"{path.name} 要是物件陣列，每項有字串欄位 {'、'.join(keys)}")
    ids = [i["id"] for i in items if i["kind"] != "cli-upgraded"]
    if not ids:
        return []
    return [finding("pending", "medium", f"待處理：{', '.join(ids)}")]


def build_checks(mode: str, repo: Path) -> list[Callable[[], list[Finding]]]:
    state = repo / "docs" / "bot" / "state"
    return [
        partial(check_validate, repo),
        partial(check_ci, run=partial(subprocess.run, cwd=repo)),
        partial(check_monthly_due, mode),
        partial(check_lock, repo),
        partial(check_cli_versions, state),
        partial(check_external, state),
        partial(check_pending, state),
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
