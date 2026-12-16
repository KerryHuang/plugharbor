"""塔台看板的唯讀資料來源。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Callable

Runner = Callable[[list[str]], tuple[int, str, str]]
HERDR_LS = ["herdr-app", "ls"]
PLAN_WINDOW_S = 12 * 3600


def run(argv: list[str], timeout: float = 10) -> tuple[int, str, str]:
    executable = shutil.which(argv[0])
    if executable is None:
        fallback = Path.home() / ".local/bin" / argv[0]
        if not fallback.is_file():
            return 127, "", f"command not found: {argv[0]}"
        executable = str(fallback)
    try:
        result = subprocess.run([executable, *argv[1:]], capture_output=True,
                                encoding="utf-8", errors="replace", timeout=timeout)
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except OSError as exc:
        return 127, "", str(exc)


def herdr_terminals(run: Runner) -> list[dict] | None:
    code, output, _ = run(HERDR_LS)
    if code:
        return None
    try:
        data = json.loads(output)
        rows = []
        for space in data["spaces"]:
            for tab in space["tabs"]:
                for terminal in tab["terminals"]:
                    rows.append({
                        "machine": space.get("machine"), "space": space["name"],
                        "tab_title": tab["name"], "tab_terminals": len(tab["terminals"]),
                        **{key: terminal[key] for key in ("terminal", "pane", "status", "app", "name")},
                        "subs": terminal.get("sub_agents", []),
                    })
        return rows
    except (ValueError, TypeError, KeyError):
        return None


def terminal_detail(run: Runner, terminal: str, cache: dict, status: str = "") -> dict | None:
    # tuple 鍵保存狀態，terminal 字串鍵維持公開的 detail dict。
    status_key = ("status", terminal)
    if terminal in cache and cache.get(status_key) == status:
        return cache[terminal]
    code, output, _ = run(["hc", "get", terminal])
    if code:
        return None
    try:
        data = json.loads(output)
        detail = {key: data[key] for key in ("cwd", "title", "status_ms")}
    except (ValueError, TypeError, KeyError):
        return None
    cache[terminal] = detail
    cache[status_key] = status
    return detail


def default_state_root() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")


def session_map(state_root: Path | None = None) -> dict[str, str]:
    root = default_state_root() if state_root is None else state_root
    return {path.name: path.read_text(encoding="utf-8").strip()
            for path in (root / "plugharbor/hc-sessions").glob("*") if path.is_file()}


def plan_progress(worktree: Path, now: float) -> dict | None:
    candidates = list((worktree / "docs/superpowers/plans").glob("*.md"))
    if not candidates:
        return None
    latest = max(candidates, key=lambda path: (path.stat().st_mtime, path.name))
    if now - latest.stat().st_mtime > PLAN_WINDOW_S:
        return None
    checks = []
    for line in latest.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*- \[( |x|X)\]", line)
        if match:
            text = line[match.end():].replace("**", "").strip()
            text = re.sub(r"：\s+", "：", text)
            checks.append((match[1] != " ", text))
    if not checks:
        return None
    return {"done": sum(done for done, _ in checks), "total": len(checks),
            "next": next((text for done, text in checks if not done), ""), "plan": latest.name}
