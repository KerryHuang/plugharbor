#!/usr/bin/env python3
"""票務工具層 CLI。寫入命令須附 --approval <核准檔絕對路徑>，否則印出授權預覽，退出碼 7。

用法：
  python3 ticket_backend.py stage <stage>   （讀目前目錄的 .plugharbor/lifecycle.yml，輸出 JSON）
    缺設定或階段不合法：退出碼 2，stderr 一行說明。
  python3 ticket_backend.py project-option <stage>   （有設 ticket.project 時印看板對照 JSON，沒設印 null）
  python3 ticket_backend.py kind <k>[,<k>]   （item、segment、idea、chore → {"labels_add": [...]}）
  python3 ticket_backend.py area <值> [--id <票號>]   （欄位模式回看板欄位與選項；label 模式回 labels_add／labels_remove；退回 label 時多 degraded）
    --id：label 模式改讀那張票，labels_remove 是票上其他所有 area:*；讀不到退出碼 3。
  python3 ticket_backend.py next [--n 3]    （接下來可做的段 → {"segments", "complete", "notes"}）
  python3 ticket_backend.py planning-read [--id <票號>]   （每張票的 {"id","kind","area","rank","blockedBy"}；沒設看板時多 degraded）
    next、planning-read 讀不完整或 gh 失敗：退出碼 3，stdout 帶 "complete": false。--issues-json／--board-json 給檔案就不打 gh（測試或離線用）。
  python3 ticket_backend.py rank-move <票號> [--after <票號>]   （段在看板上排到 --after 那段後面，沒給就移到最前；不在看板會先加入 → {"ok", "added"}）
    1 寫入失敗或讀回不符；3 讀不完整（訊息會寫明寫入是否已送出）；2 設定或參數錯。
    kind、area、next、planning-read、rank-move 只支援 github、gitea 且要有 ticket.planning；否則退出碼 2。
    gitea 的 --issues-json／--board-json 不支援（直接打 API，要 GITEA_TOKEN）。
  python3 ticket_backend.py board-sync <票號>   （gitea：把票移到現在階段對應的看板欄，已在就不動 → {"ok", "column", "moved"}；沒設 ticket.project 印 null）
    1 寫入失敗或讀回不符；3 讀不完整；2 設定或參數錯（github 改用 project-option）。
  python3 ticket_backend.py github-write <請求.json>   （建票、留言、關票，格式見 ../references/writes.md）
    3 讀不完整或結果待核對；4 外洩檢查命中；5 缺少非空 denylist；2 設定或參數錯。
  python3 ticket_backend.py leak <檔案>     （依序用 $LEAK_DENYLIST、~/.config/plugharbor/leak-denylist、目前目錄 repo 的 .leak-denylist 掃內文）
    0 無命中；4 有命中（stdout 每行 `L<行號> <命中>`）；5 找不到 denylist。
"""
from __future__ import annotations  # 本機可能是 Python 3.9

import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / "scripts")]
from config import ConfigMissing, DependencyMissing, load_config, require  # noqa: E402
import gitea_planning  # noqa: E402
import writes  # noqa: E402
from github_planning import (GhError, Incomplete, check_board, check_issues, check_snapshots,  # noqa: E402
                             fetch_board, fetch_issues, fetch_labels, rank_move, read_snapshot)
from planning import (LIMIT, area_plan, kind_labels, load_planning,  # noqa: E402
                      next_segments, other_areas, planning_view, reject_boards)

STAGES = ("backlog", "todo", "in-progress", "in-review", "done", "canceled")
CLOSING = {"done": "completed", "canceled": "not planned"}
ASSET_DIR = ".github/ticket-assets"


def stage_to_native(cfg: dict, stage: str) -> dict:
    name = stage.replace("_", "-")
    if name not in STAGES:
        raise ValueError(f"未知階段 {stage!r}，合法值：{', '.join(STAGES)}")
    tool = require(cfg, "ticket.tool")
    states = require(cfg, "ticket.states")
    if tool in ("linear", "jira"):
        return {"state": require(cfg, f"ticket.states.{name}")}
    if tool == "github":
        close = name in CLOSING
        target = require(cfg, f"ticket.states.{name}")
        # done、canceled 以 closed 表示，對照值不是 label
        labels = {s: states[s] for s in STAGES if s not in CLOSING and states.get(s)}
        result = {
            "labels_add": [] if close else [target],
            "labels_remove": [v for s, v in labels.items() if s != name],
            "close": close,
        }
        if close:
            result["reason"] = CLOSING[name]
        return result
    if tool == "gitea":
        # 沒有關閉理由：done 只關閉；canceled 關閉並掛 ticket.states.canceled 對照的 label
        target = require(cfg, f"ticket.states.{name}")
        labels = {s: states[s] for s in STAGES if s != "done" and states.get(s)}
        close = name in CLOSING
        add = [] if name == "done" else [target]
        return {
            "labels_add": add,
            "labels_remove": [v for s, v in labels.items() if s != name],
            "close": close,
        }
    raise ValueError(f"不支援的 ticket.tool：{tool}（linear、github、gitea；jira 僅有設定範例）")


def project_option(cfg: dict, stage: str):
    """GitHub Projects 看板的 Status 選項名；沒設 ticket.project 回 None。"""
    name = stage.replace("_", "-")
    if name not in STAGES:
        raise ValueError(f"未知階段 {stage!r}，合法值：{', '.join(STAGES)}")
    reject_boards(cfg)
    proj = (cfg.get("ticket") or {}).get("project")
    if not proj:
        return None
    opt = (proj.get("options") or {}).get(name)
    if not opt:
        raise ValueError(f"ticket.project.options 缺階段 {name}（要對照到看板 {proj.get('field', 'Status')} 欄位的選項名）")
    return opt


def github_attach_plan(repo: str, image_path: str) -> dict:
    """GitHub 沒有官方圖片上傳 API：圖存進 repo 的 ASSET_DIR，以 markdown 連結內嵌。
    連結只有在檔案 push 到預設分支後才有效。"""
    name = Path(image_path).name.replace(" ", "-")
    location = f"{ASSET_DIR}/{name}"
    url = f"https://github.com/{repo}/blob/HEAD/{quote(location)}?raw=true"
    return {"method": "commit", "location": location, "markdown": f"![{name}]({url})"}


def _main_checkout(root: Path):
    git = root / ".git"
    if not git.is_file():
        return None
    m = re.match(r"gitdir:\s*(.+)", git.read_text(encoding="utf-8").strip())
    return Path(m.group(1)).resolve().parents[2] if m else None


DENYLIST_PLACES = "$LEAK_DENYLIST、~/.config/plugharbor/leak-denylist、repo 根目錄或主 checkout 的 .leak-denylist"


def load_denylist(root: Path):
    """依序取第一個存在的檔：環境變數 LEAK_DENYLIST 指的檔、~/.config/plugharbor/leak-denylist、
    root/.leak-denylist、主 checkout 的 .leak-denylist（worktree 裡沒有時）；都沒有回 None。
    解析規則與 plugharbor repo 的 CI 外洩檢查相同（由測試比對）。"""
    cands = [Path(os.environ["LEAK_DENYLIST"])] if os.environ.get("LEAK_DENYLIST") else []
    cands += [Path.home() / ".config" / "plugharbor" / "leak-denylist", root / ".leak-denylist"]
    if main := _main_checkout(root):
        cands.append(main / ".leak-denylist")
    f = next((c for c in cands if c.is_file()), None)
    if f is None:
        return None
    pats = []
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            pats.append(re.compile(line[6:] if line.startswith("regex:") else re.escape(line), re.I))
    return pats


def scan_leaks(text: str, patterns) -> list:
    return [(n, m.group(0)) for n, line in enumerate(text.split("\n"), 1)
            for p in patterns for m in p.finditer(line)]


def leak_main(path: str) -> int:
    pats = load_denylist(Path.cwd())
    if pats is None:
        print(f"找不到 denylist（{DENYLIST_PLACES}）", file=sys.stderr)
        return 5
    hits = scan_leaks(Path(path).read_text(encoding="utf-8"), pats)
    for n, s in hits:
        print(f"L{n} {s}")
    return 4 if hits else 0


def _planning_config():
    cfg = load_config(Path.cwd(), "ticket.planning")
    tool = require(cfg, "ticket.tool")
    if tool not in ("github", "gitea"):
        raise ValueError(f"{tool} 尚未實作規劃操作")
    p = load_planning(cfg)
    if tool == "gitea" and p.area_mode not in (None, "label"):
        raise ValueError(f"Gitea 的 ticket.planning.area.mode 只能是 label，不是 {p.area_mode!r}")
    return cfg, p


def _config_error(e) -> int:
    print(e.hint if isinstance(e, ConfigMissing) else e, file=sys.stderr)
    return 3 if isinstance(e, ConfigMissing) and e.key == "(rename)" else 2


def planning_main(command: str, args: list) -> int:
    ap = argparse.ArgumentParser(prog=f"ticket_backend.py {command}")
    ap.add_argument("value")
    if command == "area":
        ap.add_argument("--id", type=int)
    try:
        a = ap.parse_args(args)
    except SystemExit as e:
        return e.code
    code = 0
    try:
        cfg, p = _planning_config()
        if command == "kind":
            result = {"labels_add": kind_labels(p, a.value.split(","))}
        else:
            result = area_plan(cfg, p, a.value)
            if a.id is not None and result["mode"] == "label":
                labels = (gitea_planning.fetch_labels(cfg, a.id, gitea_planning.connect(cfg))
                          if cfg["ticket"]["tool"] == "gitea"
                          else fetch_labels(require(cfg, "ticket.repo"), a.id))
                result["labels_remove"] = other_areas(labels, a.value)
    except GhError as e:  # 讀不到票上的 label 就不給移除清單
        result, code = {"complete": False, "notes": [str(e)]}, 3
    except (ConfigMissing, ValueError) as e:
        return _config_error(e)
    print(json.dumps(result, ensure_ascii=False))
    return code


def _project(cfg: dict) -> dict | None:
    proj = cfg["ticket"].get("project")
    if proj:
        proj = {**proj, "owner": require(cfg, "ticket.project.owner"),
                "number": require(cfg, "ticket.project.number")}
    return proj


def rank_main(args: list) -> int:
    ap = argparse.ArgumentParser(prog="ticket_backend.py rank-move")
    ap.add_argument("id", type=int)
    ap.add_argument("--after", type=int)
    ap.add_argument("--approval", type=Path)
    try:
        a = ap.parse_args(args)
    except SystemExit as e:
        return e.code
    try:
        cfg, p = _planning_config()
        if a.id <= 0 or (a.after is not None and (a.after <= 0 or a.id == a.after)):
            raise ValueError("段票號必須為正整數，且 --after 不能是自己")
        writes.authorize(cfg, {"op": "rank-move", "id": a.id, "after": a.after,
                               "project": require(cfg, "ticket.project")}, a.approval)
        if cfg["ticket"]["tool"] == "gitea":
            result = gitea_planning.rank_move(p, cfg, a.id, a.after, gitea_planning.connect(cfg))
        else:
            result = rank_move(p, _project(cfg), require(cfg, "ticket.repo"), a.id, a.after)
        code = 0
    except Incomplete as e:
        result, code = {"ok": False, "complete": False, "notes": [str(e)]}, 3
    except GhError as e:
        result, code = {"ok": False, "notes": [str(e)]}, 1
    except (ConfigMissing, ValueError) as e:
        return _config_error(e)
    print(json.dumps(result, ensure_ascii=False))
    return code


def read_main(command: str, args: list) -> int:
    """next、planning-read：唯讀；讀不完整或 gh 失敗一律退出碼 3。"""
    ap = argparse.ArgumentParser(prog=f"ticket_backend.py {command}")
    if command == "next":
        ap.add_argument("--n", type=int, default=3)
    else:
        ap.add_argument("--id", type=int)
    ap.add_argument("--issues-json", type=Path)
    ap.add_argument("--board-json", type=Path)
    try:
        a = ap.parse_args(args)
    except SystemExit as e:
        return e.code
    try:
        cfg, p = _planning_config()
        gitea = cfg["ticket"]["tool"] == "gitea"
        if gitea and (a.issues_json or a.board_json):
            raise ValueError("gitea 不支援 --issues-json／--board-json")
        if p.rank_mode == "marker":
            raise ValueError(f"{'Gitea' if gitea else 'GitHub'} 尚未支援 ticket.planning.rank.mode marker（可用 native）")
        if command == "next" and a.n < 1:
            raise ValueError("--n 要大於 0")
        repo = require(cfg, "ticket.repo")
        if gitea:
            run = gitea_planning.connect(cfg)
            issues = gitea_planning.fetch_issues(cfg, run)
            board = gitea_planning.fetch_board(cfg, run)
        else:
            proj = _project(cfg)
            check_snapshots(proj, a.issues_json, a.board_json)
            issues = check_issues(read_snapshot(a.issues_json)) if a.issues_json else fetch_issues(repo)
            board = (check_board(read_snapshot(a.board_json)) if a.board_json
                     else fetch_board(proj, repo, p.area_field if p.area_mode == "field" else None) if proj
                     else None)
        if board is not None:
            numbers = [x["number"] for x in board["items"] if x["number"] is not None]
            if len(numbers) != len(set(numbers)) or set(numbers) - {i["number"] for i in issues}:
                raise Incomplete("看板含重複或未讀到的本 repo 票號")
        if command == "next":
            if gitea:
                gitea_planning.check_segments(p, cfg, issues)
            result = next_segments(p, repo, issues, board, a.n)
            code = 0 if result["complete"] else 3
            if code:
                result["segments"] = []
        else:
            if not issues or len(issues) >= LIMIT:
                raise Incomplete(f"查回 {len(issues)} 張票（0 張或達上限 {LIMIT} 都不算完整）")
            if a.id is not None:
                wanted = [i for i in issues if i["number"] == a.id]
                if not wanted:
                    raise ValueError(f"repo 沒有票 #{a.id}")
            tickets, problems = planning_view(p, repo, issues, board)
            if a.id is not None:  # 只看這張票的問題；rank 要整批算才對
                tickets = [t for t in tickets if t["id"] == a.id]
                problems = [x for x in problems if x.startswith(f"#{a.id} ")]
            if problems:
                raise Incomplete("；".join(problems))
            result, code = tickets[0] if a.id is not None else tickets, 0
    except (Incomplete, GhError) as e:
        result = {"complete": False, "notes": [str(e)]}
        if command == "next":
            result["segments"] = []
        code = 3
    except (ConfigMissing, ValueError) as e:
        return _config_error(e)
    print(json.dumps(result, ensure_ascii=False))
    return code


def board_sync_main(args: list) -> int:
    ap = argparse.ArgumentParser(prog="ticket_backend.py board-sync")
    ap.add_argument("id", type=int)
    ap.add_argument("--approval", type=Path)
    try:
        a = ap.parse_args(args)
    except SystemExit as e:
        return e.code
    try:
        cfg = load_config(Path.cwd(), "ticket.states")
        tool = require(cfg, "ticket.tool")
        if tool != "gitea":
            raise ValueError(f"board-sync 只用於 gitea；{tool} 用 project-option 照看板步驟改")
        result, code = None, 0
        if cfg["ticket"].get("project"):
            if a.id <= 0:
                raise ValueError("票號必須為正整數")
            gitea_planning.boards_of(cfg)  # 設定錯就不必要求核准
            writes.authorize(cfg, {"op": "board-sync", "id": a.id,
                                   "project": cfg["ticket"]["project"], "states": cfg["ticket"]["states"]}, a.approval)
            result = gitea_planning.board_sync(cfg, a.id, gitea_planning.connect(cfg))
    except Incomplete as e:
        result, code = {"ok": False, "complete": False, "notes": [str(e)]}, 3
    except GhError as e:
        result, code = {"ok": False, "notes": [str(e)]}, 1
    except (ConfigMissing, ValueError) as e:
        return _config_error(e)
    print(json.dumps(result, ensure_ascii=False))
    return code


def github_write_main(args: list) -> int:
    ap = argparse.ArgumentParser(prog="ticket_backend.py github-write")
    ap.add_argument("request", type=Path)
    ap.add_argument("--approval", type=Path)
    try:
        a = ap.parse_args(args)
    except SystemExit as e:
        return e.code
    try:
        cfg = load_config(Path.cwd())
        if require(cfg, "ticket.tool") != "github":
            raise ValueError("github-write 只用於 github")
        req = json.loads(a.request.read_text(encoding="utf-8"))
        writes.validate_request(req)
        approval = writes.authorize(cfg, req, a.approval)
        if req["op"] != "close":
            patterns = load_denylist(Path.cwd())
            if not patterns:
                print('{"ok":false,"error":"缺少非空 denylist"}')
                return 5
            if scan_leaks("\n".join([req.get("title", ""), req["body"], *req.get("labels", [])]), patterns):
                print('{"ok":false,"error":"外洩檢查命中，未送出"}')
                return 4
        result = writes.github_write(cfg["ticket"]["repo"], req, approval)
    except (ConfigMissing, ValueError, OSError, re.error) as e:
        return _config_error(e)
    except (Incomplete, GhError) as e:
        print(json.dumps({"ok": False, "uncertain": approval.sent.exists(), "notes": [str(e)]}, ensure_ascii=False))
        return 3
    print(json.dumps({"ok": True, "id": result.id, "written": result.written}))
    return 0


def main(argv):
    try:
        return _main(argv)
    except writes.Denied as e:
        print(json.dumps({"ok": False, "approval": e.args[0]}, ensure_ascii=False))
        return 7


def _main(argv):
    if len(argv) >= 2 and argv[1] == "github-write":
        return github_write_main(argv[2:])
    if len(argv) >= 2 and argv[1] == "board-sync":
        return board_sync_main(argv[2:])
    if len(argv) >= 2 and argv[1] in ("next", "planning-read"):
        return read_main(argv[1], argv[2:])
    if len(argv) >= 2 and argv[1] == "rank-move":
        return rank_main(argv[2:])
    if len(argv) == 3 and argv[1] == "leak":
        return leak_main(argv[2])
    if len(argv) >= 2 and argv[1] in ("kind", "area"):
        return planning_main(argv[1], argv[2:])
    if len(argv) != 3 or argv[1] not in ("stage", "project-option"):
        print("用法：ticket_backend.py stage <stage>｜project-option <stage>｜kind <k>[,<k>]｜area <值> [--id n]｜next [--n 3]｜planning-read [--id n]｜rank-move <id> [--after id]｜board-sync <id>｜github-write <請求.json>｜leak <檔案>。寫入須加 --approval <核准檔絕對路徑>。", file=sys.stderr)
        return 2
    if argv[1] == "project-option":
        try:
            cfg = load_config(Path.cwd(), "ticket.states")
            if (cfg.get("ticket") or {}).get("tool") == "gitea":
                raise ValueError("gitea 的看板用 board-sync <票號>")
            opt = project_option(cfg, argv[2])
        except (ConfigMissing, ValueError) as e:
            print(e.hint if isinstance(e, ConfigMissing) else e, file=sys.stderr)
            return 3 if isinstance(e, ConfigMissing) and e.key == "(rename)" else 2
        proj = cfg["ticket"].get("project") or {}
        print(json.dumps(opt and {"owner": proj["owner"], "number": proj["number"],
                                  "field": proj.get("field", "Status"), "option": opt}, ensure_ascii=False))
        return 0
    try:
        print(json.dumps(stage_to_native(load_config(Path.cwd(), "ticket.states"), argv[2]), ensure_ascii=False))
    except (ConfigMissing, ValueError) as e:
        print(e.hint if isinstance(e, ConfigMissing) else e, file=sys.stderr)
        return 3 if isinstance(e, ConfigMissing) and e.key == "(rename)" else 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except DependencyMissing as e:  # 沒裝 PyYAML（#78）；leak 用不到設定，照常能跑
        print(e.hint, file=sys.stderr)
        sys.exit(6)
