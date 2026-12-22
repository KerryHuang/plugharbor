#!/usr/bin/env python3
"""雙軌對帳：repo 的功能清單與 todo（為準）對 GitHub Issues（與看板）。

用法：
  python3 reconcile.py --repo <owner/repo> [--feature docs/feature.md] [--todo docs/todo.md]
                       [--exclude-label test] [--log <jsonl>]
                       [--issues-json F] [--parents-json F] [--board-json F]
  python3 reconcile.py --repo <owner/repo> --board-only [--exclude-label test] [--log <jsonl>]
                       [--issues-json F] [--board-json F]
  --board-only：有 ticket.planning 的專案用。不讀任何 md（--feature／--todo／--parents-json 不用），只比票與看板；
    支援 github、gitea（gitea 不支援 --issues-json／--board-json）。--board-json 是 github_planning.fetch_board 的輸出形狀，與 md 模式的 {票號: 欄位值} 不同。
    退出碼：0 差異 0；1 有差異；2 設定或參數錯；3 查詢不完整（gh 失敗、0 張票、截斷）；6 缺 PyYAML。
  --issues-json／--parents-json／--board-json 給了就不打 gh（測試或離線用）。
  parent 預設取 issue 的原生 parent 欄位，--parents-json 可覆寫（內文慣例的 repo 用）；沒設 ticket.project 且沒給 --board-json 時不比對看板。
退出碼：0 差異 0；1 有差異；3 查詢可能截斷（結果不可用）。
比對規則見 ticket-ops 的 SKILL.md「對帳」與 plugin 根的 references/feature-checklist.md「同步票」。
"""
import argparse
import datetime
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
LIMIT = 1000
STAGES = ("backlog", "todo", "in-progress", "in-review", "done", "canceled")
CLOSED = ("done", "canceled")


def load_checklist():
    p = Path(__file__).resolve().parents[3] / "scripts" / "feature_checklist.py"
    spec = importlib.util.spec_from_file_location("feature_checklist", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def labels_of(i):
    return {x["name"] for x in i.get("labels", [])}


def gh_stage(i):
    if i["state"] != "OPEN":
        return "done" if i.get("stateReason") == "COMPLETED" else "canceled"
    st = stage_labels(i)
    return st[0] if st else None


def stage_labels(i):
    return sorted(x[6:] for x in labels_of(i) if x.startswith("stage:"))


def parents_from_issues(issues):
    """gh issue list --json …,parent 的原生 parent 欄位 → {票號: 父票號或 None}；沒有任何一筆帶 parent 欄位回 None。"""
    if not any("parent" in i for i in issues):
        return None
    return {i["number"]: (i.get("parent") or {}).get("number") for i in issues}


def same_stage(expected, actual):
    return actual == expected or (expected == "in-progress" and actual == "in-review")


def reconcile(items, todos, issues, board=None, parents=None, options=None, exclude_label="test"):
    by_num = {i["number"]: i for i in issues}
    diffs = []

    def diff(kind, ref, detail):
        diffs.append({"kind": kind, "ref": ref, "detail": detail})

    counts = {"feature": {s: [0, 0] for s in STAGES if s != "in-review"},
              "parent": {"open": [0, 0], "closed": [0, 0]}, "todo": {"open": [0, 0], "closed": [0, 0]}}
    referenced = set()

    def check_ref(n, name):
        if n not in by_num:
            diff("missing_issue", f"#{n}", f"{name}：票不存在（號碼可能是 PR 或打錯）")
            return None
        return by_num[n]

    # feature 子票
    for it in items:
        name = it["name"]
        if it["stage"] == "unclassified":
            diff("unclassified", name, "沒帶 🚧／📋／💡，先補標記")
            continue
        counts["feature"][it["stage"]][0] += 1
        if it["ticket"] is None:
            diff("missing_ticket", name, "清單項目沒有行尾 #n")
            continue
        referenced.add(it["ticket"])
        i = check_ref(it["ticket"], name)
        if i is None:
            continue
        act = gh_stage(i)
        multi = i["state"] == "OPEN" and len(stage_labels(i)) > 1
        if multi:
            diff("stage", f"#{it['ticket']}", f"{name}：票同時掛多個 stage label {stage_labels(i)}")
        if act in counts["feature"] or act == "in-review":
            counts["feature"]["in-progress" if act == "in-review" else act][1] += 1
        if not multi and not same_stage(it["stage"], act):
            diff("stage", f"#{it['ticket']}", f"{name}：清單 {it['stage']}、票 {act}")
        if parents is not None and parents.get(it["ticket"]) != it["section_ticket"]:
            diff("parent", f"#{it['ticket']}",
                 f"{name}：所在節的票 #{it['section_ticket']}、票的 parent #{parents.get(it['ticket'])}")

    # 父票：節內有未關子票就該開著
    sections = {}
    for it in items:
        if it["stage"] != "unclassified":
            sections.setdefault((it["section"], it["section_ticket"]), []).append(it["stage"])
    for (sec, n), stages in sections.items():
        if all(s == "canceled" for s in stages) and n is None:
            continue  # 集中放「不做」的節不開父票
        if n is None:
            diff("missing_ticket", sec or "(無節)", "節標題沒有行尾 #n")
            continue
        referenced.add(n)
        want = "closed" if all(s in CLOSED for s in stages) else "open"
        counts["parent"][want][0] += 1
        i = check_ref(n, f"節「{sec}」")
        if i is None:
            continue
        got = "open" if i["state"] == "OPEN" else "closed"
        counts["parent"][got][1] += 1
        if got != want:
            diff("stage", f"#{n}", f"節「{sec}」的父票應為 {want}、實際 {got}")

    # todo 票
    for t in todos:
        counts["todo"]["open"][0] += 1
        if t["ticket"] is None:
            diff("missing_ticket", t["text"], "todo 行沒有行尾 #n")
            continue
        referenced.add(t["ticket"])
        i = check_ref(t["ticket"], t["text"])
        if i is None:
            continue
        counts["todo"]["open" if i["state"] == "OPEN" else "closed"][1] += 1
        if i["state"] != "OPEN":
            diff("stage", f"#{t['ticket']}", f"{t['text']}：todo 還在、票已關")
        if "todo" not in labels_of(i):
            diff("stage", f"#{t['ticket']}", f"{t['text']}：票缺 todo label")

    # 沒被引用的票
    excluded = {"test": 0, "todo_closed": 0, "triage": 0, "closed_unreferenced": 0}
    for i in issues:
        n, labs = i["number"], labels_of(i)
        if i.get("title", "").startswith("[測試]") or exclude_label in labs:
            excluded["test"] += 1
            continue
        if n in referenced:
            continue
        if i["state"] != "OPEN":
            excluded["todo_closed" if "todo" in labs else "closed_unreferenced"] += 1
        elif "triage" in labs or gh_stage(i) is None:
            excluded["triage"] += 1
        else:
            diff("orphan", f"#{n}", f"{i.get('title', '')}：開著、有 stage label，卻沒被清單或 todo 引用")

    # 看板
    if board is not None and options:
        for n in sorted(referenced):
            if n not in by_num:
                continue
            want = options.get(gh_stage(by_num[n]) or "")
            if board.get(n) != want:
                diff("board", f"#{n}", f"看板 Status {board.get(n)!r}、依 label／開關應為 {want!r}")

    return {"counts": counts, "diffs": diffs, "excluded": excluded, "diff_total": len(diffs)}


def gh_json(args):
    # 避免 planning 與 reconcile 在模組載入時互相匯入。
    from github_planning import GhError, gh_json as read
    try:
        return read(args)
    except GhError as e:
        print(f"查詢不完整：{e}", file=sys.stderr)
        raise SystemExit(3) from e


def load_project_cfg():
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
        from config import load_config  # noqa: E402
        return (load_config(Path.cwd(), "ticket.states").get("ticket") or {}).get("project")
    except Exception as e:  # 沒設定就不比對看板，但要說出來
        print(f"讀不到 ticket.project（{e}），不比對看板", file=sys.stderr)
        return None


def board_from_items(data, repo, field):
    """gh project item-list 的 JSON → {issue 號: 欄位值}；只收本 repo 的 Issue（看板可能跨 repo、含 PR 與草稿）。"""
    key = field[:1].lower() + field[1:]
    return {c["number"]: it.get(key) for it in data.get("items", [])
            if (c := it.get("content") or {}).get("type") == "Issue" and c.get("repository") == repo}


def other_repo_issues(data, repo):
    """看板上別的 repo 的 Issue 數 {repo: 張數}；設計是一個 repo 一個看板，有就要提醒。"""
    out = {}
    for it in data.get("items", []):
        c = it.get("content") or {}
        if c.get("type") == "Issue" and c.get("repository") not in (None, repo):
            out[c["repository"]] = out.get(c["repository"], 0) + 1
    return out


def fetch_board(proj, repo):
    """回傳 (本 repo 的 {issue 號: 欄位值}, 別的 repo 的 {repo: 張數})。"""
    data = gh_json(["project", "item-list", str(proj["number"]), "--owner", proj["owner"],
                    "--format", "json", "--limit", str(LIMIT)])
    return board_from_items(data, repo, proj.get("field", "Status")), other_repo_issues(data, repo)


def render(r, repo, notes):
    out = [f"# 對帳 {repo}（{datetime.date.today().isoformat()}）", ""]
    for group, rows in r["counts"].items():
        out.append(f"{group}：" + "、".join(f"{k} {a}/{b}" for k, (a, b) in rows.items()) + "（repo/GitHub）")
    out.append("不計入：" + "、".join(f"{k} {v}" for k, v in r["excluded"].items()))
    out += notes + [""]
    out += [f"- [{d['kind']}] {d['ref']} {d['detail']}" for d in r["diffs"]] or ["（無逐項差異）"]
    out += ["", f"差異 {r['diff_total']}"]
    return "\n".join(out)


def board_only(a):
    """--board-only：任何讀取失敗都回 3，不能和「有差異」的 1 混在一起（所以不用上面會 SystemExit 的 gh_json）。"""
    # 放這裡 import：planning 反過來 import 本檔
    import planning
    import gitea_planning
    from config import ConfigMissing, DependencyMissing, load_config, require
    from github_planning import (GhError, Incomplete, check_board, check_issues, check_snapshots,
                                 fetch_board, fetch_issues, read_snapshot)

    try:
        cfg = load_config(Path.cwd(), "ticket.planning")
        tool = require(cfg, "ticket.tool")
        if tool not in ("github", "gitea"):
            raise ValueError(f"{tool} 尚未實作規劃操作")
        gitea = tool == "gitea"
        if gitea and (a.issues_json or a.board_json):
            raise ValueError("gitea 不支援 --issues-json／--board-json")
        if gitea and a.repo.lower() != require(cfg, "ticket.repo").lower():
            raise ValueError(f"gitea 的 --repo 要和 ticket.repo 相同（{cfg['ticket']['repo']}）")
        p = planning.load_planning(cfg)
        proj = cfg["ticket"].get("project")
        if proj and not gitea:
            proj = {**proj, "owner": require(cfg, "ticket.project.owner"),
                    "number": require(cfg, "ticket.project.number")}
        options = (proj or {}).get("options")
        if proj and (not options or not isinstance(options, dict)):
            raise ValueError("ticket.project.options 沒設或不是對照表，無法比對看板階段")
        if gitea:
            run = gitea_planning.connect(cfg)
            issues = gitea_planning.fetch_issues(cfg, run, blockers=False)
        else:
            check_snapshots(proj, a.issues_json, a.board_json)
            issues = check_issues(read_snapshot(a.issues_json)) if a.issues_json else fetch_issues(a.repo)
        if not issues or len(issues) >= LIMIT:
            raise Incomplete(f"查回 {len(issues)} 張票（0 張或達上限 {LIMIT} 都不算完整）")
        board = None
        if a.board_json:
            board = check_board(read_snapshot(a.board_json))
            if not all("status" in x for x in board["items"]):
                raise GhError("看板資料缺 status")
        elif proj:
            board = gitea_planning.fetch_board(cfg, run) if gitea else fetch_board(proj, a.repo, None)
        boards = dict(gitea_planning.boards_of(cfg)) if gitea and "boards" in (proj or {}) else None
        r = planning.board_diffs(p, a.repo, issues, board, options, a.exclude_label, boards)
        if r["problems"]:
            raise Incomplete("；".join(r["problems"]))
        out = [f"# 對帳 {a.repo}（board-only，{datetime.date.today().isoformat()}）", "",
               "不計入：" + "、".join(f"{k} {v}" for k, v in r["excluded"].items())]
        if board is None:
            out.append("降級：沒設 ticket.project，未比對看板（階段、item 是否上看板）")
        elif not proj:
            out.append("降級：沒設 ticket.project，未比對看板階段")
        out += r["notes"] + [""]
        out += [f"- [{d['kind']}] {d['ref']} {d['detail']}" for d in r["diffs"]] or ["（無逐項差異）"]
        print("\n".join(out + ["", f"差異 {r['diff_total']}"]))
        if a.log:
            with a.log.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"date": datetime.date.today().isoformat(), "repo": a.repo, "mode": "board-only",
                                    "diff_total": r["diff_total"]}, ensure_ascii=False) + "\n")
    except (Incomplete, GhError) as e:
        print(f"query 完整性：不完整（{e}），不對帳")
        return 3
    except ConfigMissing as e:
        print(e.hint, file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(e, file=sys.stderr)
        return 2
    except DependencyMissing as e:
        print(e.hint, file=sys.stderr)
        return 6
    return 1 if r["diff_total"] else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--feature", type=Path, default=Path("docs/feature.md"))
    ap.add_argument("--todo", type=Path, default=Path("docs/todo.md"))
    ap.add_argument("--exclude-label", default="test")
    ap.add_argument("--log", type=Path)
    ap.add_argument("--issues-json", type=Path)
    ap.add_argument("--parents-json", type=Path)
    ap.add_argument("--board-json", type=Path)
    ap.add_argument("--board-only", action="store_true")
    a = ap.parse_args(argv)
    if a.board_only:
        return board_only(a)
    from github_planning import Incomplete, check_snapshots
    proj = load_project_cfg()
    try:
        check_snapshots(proj, a.issues_json, a.board_json, a.parents_json)
        return compare_lists(a, proj)
    except Incomplete as e:
        print(f"query 完整性：不完整（{e}），不對帳")
        return 3


def compare_lists(a, proj):
    from github_planning import Incomplete, read_snapshot as read
    fc = load_checklist()
    items = fc.tickets(a.feature.read_text(encoding="utf-8"))
    todos = fc.todo_items(a.todo.read_text(encoding="utf-8")) if a.todo.is_file() else []
    issues = read(a.issues_json) if a.issues_json else gh_json(
        ["issue", "list", "--repo", a.repo, "--state", "all", "--limit", str(LIMIT),
         "--json", "number,state,stateReason,labels,title,parent"])
    notes = []
    if (not isinstance(issues, list) or not issues or
            not all(isinstance(i, dict) and type(i.get("number")) is int for i in issues) or
            len({i["number"] for i in issues}) != len(issues)):
        raise Incomplete("查無票或票號缺漏、重複")
    if len(issues) >= LIMIT:
        print(f"query 完整性：可能截斷（取得 {len(issues)} 筆，已達上限），不對帳")
        return 3
    parents = ({int(k): v for k, v in read(a.parents_json).items()} if a.parents_json
               else parents_from_issues(issues))
    if parents is None:
        notes.append("未比對 parent（issue 沒有 parent 欄位，也沒給 --parents-json）")
    board, others = None, {}
    if a.board_json:
        board = {int(k): v for k, v in read(a.board_json).items()}
    elif proj:
        board, others = fetch_board(proj, a.repo)
    if others:
        notes.append(f"⚠️ 看板 #{proj['number']} 上有別的 repo 的票（一個 repo 應一個看板，不計入差異）："
                     + "、".join(f"{k} {v} 張" for k, v in sorted(others.items())))
    options = (proj or {}).get("options")
    if board is not None and not options:
        notes.append("未比對看板（缺 ticket.project.options）")
    elif board is None:
        notes.append("未比對看板（沒設 ticket.project）")
    r = reconcile(items, todos, issues, board=board, parents=parents,
                  options=options, exclude_label=a.exclude_label)
    print(render(r, a.repo, notes))
    if a.log:
        with a.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"date": datetime.date.today().isoformat(), "repo": a.repo,
                                "counts": r["counts"], "diff_total": r["diff_total"]}, ensure_ascii=False) + "\n")
    return 1 if r["diff_total"] else 0


if __name__ == "__main__":
    sys.exit(main())
