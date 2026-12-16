"""塔台看板的唯讀資料來源。"""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Callable

import tower

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "team/scripts"))
try:
    import teamlib
except ImportError as exc:
    teamlib, TEAMLIB_ERROR = None, str(exc)
else:
    TEAMLIB_ERROR = ""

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
                        "terminal": terminal["terminal"],
                        **{key: terminal.get(key) for key in ("pane", "status", "app", "name")},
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
    # 失敗時沿用舊 detail 且不更新記錄的 status，下輪重試
    code, output, _ = run(["hc", "get", terminal])
    if code:
        return cache.get(terminal)
    try:
        data = json.loads(output)
        detail = {key: data[key] for key in ("cwd", "title", "status_ms")}
    except (ValueError, TypeError, KeyError):
        return cache.get(terminal)
    cache[terminal] = detail
    cache[status_key] = status
    return detail


def default_state_root() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")


def session_map(state_root: Path | None = None) -> dict[str, str]:
    root = default_state_root() if state_root is None else state_root
    sessions = {}
    for path in (root / "plugharbor/hc-sessions").glob("*"):
        if path.name.startswith("."):
            continue
        try:
            if path.is_file():
                sessions[path.name] = path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            print(f"board: 略過讀不了的 session 檔 {path.name}: {exc}", file=sys.stderr)
    return sessions


def plan_progress(worktree: Path, now: float) -> dict | None:
    candidates = list((worktree / "docs/superpowers/plans").glob("*.md"))
    if not candidates:
        return None
    latest = max(candidates, key=lambda path: (path.stat().st_mtime, path.name))
    if now - latest.stat().st_mtime > PLAN_WINDOW_S:
        return None
    checks = []
    fence = ""  # 目前所在程式碼圍欄的開頭反引號；圍欄內的勾選框是範例，不算進度
    for line in latest.read_text(encoding="utf-8").splitlines():
        marker = re.match(r"^\s*(`{3,})([^`]*)$", line)
        if fence:
            if marker and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = ""
            continue
        if marker:
            fence = marker[1]
            continue
        match = re.match(r"^\s*- \[( |x|X)\]", line)
        if match:
            text = line[match.end():].replace("**", "").strip()
            text = re.sub(r"：\s+", "：", text)
            checks.append((match[1] != " ", text))
    if not checks:
        return None
    return {"done": sum(done for done, _ in checks), "total": len(checks),
            "next": next((text for done, text in checks if not done), ""), "plan": latest.name}


def _cards(team_state: Path | None, now: datetime, errors: list[str]) -> list[dict]:
    if teamlib is None:
        errors.append(f"工作卡讀不到：teamlib 載入失敗（{TEAMLIB_ERROR}）")
        return []
    state = teamlib.state_dir() if team_state is None else team_state
    cards = []
    try:
        for card in teamlib.load_all(state):
            try:
                cards.append({
                    **{key: card.get(key) for key in ("id", "repo", "title", "holder",
                                                      "blocked_reason", "updated")},
                    "state": teamlib.effective_state(card, now),
                    "inbox": teamlib.inbox_count(card.get("body", "")),
                })
            except Exception as exc:  # 單張壞卡不拖垮整份快照
                errors.append(f"工作卡 {card.get('id')} 讀取失敗：{exc}")
    except OSError as exc:
        errors.append(f"工作卡讀不到：{exc}")
    return cards


def _flights(tdir: str, now: datetime) -> list[dict]:
    flights = []
    for flight in tower.load_flights(tdir):
        state, collisions = flight["state"], set()
        if state == "flying" and tower.is_lost(flight, now):
            state = "lost"
        if state == "flying":
            for hit in tower.compute_overlaps(tdir, flight):
                if hit["kind"] == "path":
                    collisions.update(hit["detail"])
        flights.append({**flight, "state": state, "collisions": sorted(collisions)})
    return flights


def collect_local(repo_paths: list[str], now: datetime, team_state: Path | None = None,
                  state_root: Path | None = None) -> dict:
    """本機快照（即 `--snapshot` 的內容）；單一來源壞掉記進 errors，其餘照常回。"""
    errors: list[str] = []
    cards = _cards(team_state, now, errors)
    repos, paths, worktrees = {}, {}, set()
    card_repos = [card["repo"] for card in cards if card["state"] != "done"]
    for path in dict.fromkeys([*repo_paths, *card_repos]):
        try:
            # 不存在的路徑不可交給 locate：它會往上找到別的 repo
            if not path or not os.path.isdir(path):
                continue
            found = tower.locate(path)
            if found is None:
                continue
            worktree, _, tdir, branch = found
            key = str(tdir)
            paths[path] = {"repo": key, "worktree": worktree, "branch": branch}
            worktrees.add(worktree)
            if key not in repos:
                root = tdir.parent.parent  # common git dir 的上一層＝主 worktree
                repos[key] = {"root": str(root), "name": root.name, "flights": []}
                repos[key]["flights"] = _flights(key, now)
                worktrees.update(f["worktree"] for f in repos[key]["flights"])
        except Exception as exc:  # 單一 repo 壞掉不拖垮整份快照
            errors.append(f"{path} 讀取失敗：{exc}")

    progress = {}
    # 相對或空的 worktree 會被解讀成目前目錄，略過
    for worktree in sorted(w for w in worktrees if isinstance(w, str) and os.path.isabs(w)):
        try:
            found_progress = plan_progress(Path(worktree), now.timestamp())
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{worktree} 的計畫檔讀取失敗：{exc}")
            continue
        if found_progress:
            progress[worktree] = found_progress

    try:
        sessions = session_map(state_root)
    except OSError as exc:
        errors.append(f"session 對照讀取失敗：{exc}")
        sessions = {}
    return {"schema": 1, "repos": repos, "paths": paths, "cards": cards,
            "sessions": sessions, "progress": progress, "errors": errors}
