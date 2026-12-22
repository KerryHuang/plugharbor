"""`ticket.planning` 的設定解讀、kind／area 轉換、段與下一段的判定（不做 I/O）。"""
from __future__ import annotations  # 本機可能是 Python 3.9：`str | None` 不能在執行期求值

import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from config import HINT, ConfigMissing, require  # noqa: E402
from reconcile import LIMIT, gh_stage, labels_of, stage_labels  # noqa: E402

KINDS = ("item", "segment", "idea", "chore")
AREA_PREFIX = "area:"
# references/github.md 的退路寫法，整行比對（網頁編輯的內文是 CRLF）
BODY_RELATION = re.compile(r"^(parent|blocked-by): #([0-9]+)\r?$", re.M)
AREA_MODES = ("field", "label", "area-path")
RANK_MODES = ("native", "marker")


@dataclass(frozen=True)
class Planning:
    kinds: dict[str, str]      # kind → 平台上的 label
    areas: tuple[str, ...]
    area_mode: str | None      # "field"｜"label"｜"area-path"
    area_field: str | None
    rank_mode: str | None      # "native"｜"marker"


def _mapping(value, key: str) -> dict:
    if value is None or value == "":
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{key} 必須是 key: value 的對應，不是 {value!r}")
    return value


def _mode(section: dict, key: str, valid: tuple[str, ...]):
    mode = section.get("mode")
    if mode not in (None, "", *valid):
        raise ValueError(f"未知的 {key} {mode!r}，合法值：{', '.join(valid)}")
    return mode


def reject_boards(cfg: dict) -> None:
    ticket = cfg.get("ticket") or {}
    if ticket.get("tool") != "gitea" and "boards" in (ticket.get("project") or {}):
        raise ValueError("ticket.project.boards 只支援 gitea")


def _area_values(areas) -> list[str]:
    if areas is None or areas == "":
        return []
    if not isinstance(areas, list) or not all(isinstance(a, str) for a in areas):
        raise ValueError(f"ticket.planning.areas 必須是字串清單，不是 {areas!r}")
    return areas


def boards_of(cfg: dict) -> list[tuple[str | None, int]] | None:
    """→ [(領域, 看板號)]，照設定順序；單一看板的領域是 None，沒設 ticket.project 回 None。"""
    project = (cfg.get("ticket") or {}).get("project")
    if not project:
        return None
    if "boards" not in project:
        return [(None, require(cfg, "ticket.project.number"))]
    key, boards = "ticket.project.boards", project["boards"]
    if "number" in project:
        raise ValueError(f"{key} 與 ticket.project.number 只能設一個")
    if not isinstance(boards, list) or not boards or not all(
            isinstance(b, dict) and isinstance(b.get("area"), str) and type(b.get("number")) is int for b in boards):
        raise ValueError(f"{key} 必須是非空清單，每項有 area（字串）與 number（整數）")
    pairs = [(b["area"], b["number"]) for b in boards]
    if any(len(set(column)) != len(pairs) for column in zip(*pairs)):
        raise ValueError(f"{key} 的 area 與 number 都不能重複")
    areas = _area_values(require(cfg, "ticket.planning.areas"))
    if {a for a, _ in pairs} != set(areas):
        raise ValueError(f"{key} 的領域要和 ticket.planning.areas 相同："
                         f"{'、'.join(a for a, _ in pairs)} ≠ {'、'.join(areas)}")
    return pairs


def load_planning(cfg: dict) -> Planning:
    reject_boards(cfg)
    raw = _mapping(require(cfg, "ticket.planning"), "ticket.planning")
    kinds = _mapping(raw.get("kinds"), "ticket.planning.kinds")
    for k, label in kinds.items():
        if k not in KINDS:
            raise ValueError(f"ticket.planning.kinds 有未知的 kind {k!r}，合法值：{', '.join(KINDS)}")
        if label is not None and not isinstance(label, str):
            raise ValueError(f"ticket.planning.kinds.{k} 必須是字串，不是 {label!r}")
    areas = _area_values(raw.get("areas"))
    if "boards" in ((cfg["ticket"].get("project")) or {}):
        boards_of(cfg)  # 領域與看板對不起來時，還沒讀票就要報錯
    area = _mapping(raw.get("area"), "ticket.planning.area")
    rank = _mapping(raw.get("rank"), "ticket.planning.rank")
    area_mode = _mode(area, "ticket.planning.area.mode", AREA_MODES)
    if area_mode == "field":  # 讀取端缺欄位名會把設定缺漏當成「票沒有 area」
        require(cfg, "ticket.planning.area.field")
    return Planning(
        kinds={k: kinds.get(k) or k for k in KINDS},
        areas=tuple(areas),
        area_mode=area_mode,
        area_field=area.get("field"),
        rank_mode=_mode(rank, "ticket.planning.rank.mode", RANK_MODES),
    )


def kind_labels(p: Planning, kinds: list[str]) -> list[str]:
    """要掛的 label。只有 item 時不掛：沒有任何 kind label 的票就是 item。"""
    unknown = [k for k in kinds if k not in KINDS]
    if unknown:
        raise ValueError(f"未知 kind {unknown[0]!r}，合法值：{', '.join(KINDS)}")
    if "segment" in kinds and "chore" in kinds:
        raise ValueError("kind segment 與 chore 互斥")
    if set(kinds) == {"item"}:
        return []
    return [p.kinds[k] for k in KINDS if k in kinds]


def kinds_of(p: Planning, labels: set[str]) -> list[str]:
    return [k for k in KINDS if p.kinds[k] in labels] or ["item"]


def area_plan(cfg: dict, p: Planning, value: str) -> dict:
    if not p.areas:
        raise ConfigMissing("ticket.planning.areas", HINT.format(key="ticket.planning.areas"))
    if value not in p.areas:
        raise ValueError(f"未知 area {value!r}，合法值：{', '.join(p.areas)}")
    mode = require(cfg, "ticket.planning.area.mode")
    degraded = None
    if mode == "field":
        field = p.area_field
        if (cfg.get("ticket") or {}).get("project"):
            return {"mode": "field", "owner": require(cfg, "ticket.project.owner"),
                    "number": require(cfg, "ticket.project.number"), "field": field, "option": value}
        degraded = f"沒設 ticket.project，area 欄位 {field} 改用 {AREA_PREFIX}<值> label"
    elif mode != "label":
        raise ValueError(f"不支援 ticket.planning.area.mode {mode!r}（GitHub 可用 field、label；Gitea 只有 label）")
    result = {"mode": "label", "labels_add": [AREA_PREFIX + value],
              "labels_remove": [AREA_PREFIX + a for a in p.areas if a != value]}
    if degraded:
        result["degraded"] = degraded
    return result


def other_areas(labels: set[str], value: str) -> list[str]:
    """票上除了 value 以外的 area label，含已經不在 areas 裡的舊值。"""
    return sorted(x for x in labels if x.startswith(AREA_PREFIX) and x != AREA_PREFIX + value)


def area_of(p: Planning, labels: set[str], field_value: str | None) -> str | None:
    """field 模式沒有欄位值時看 label（沒設 Project 時寫的就是 label）。
    掛了兩個 area label 時取 areas 裡排前面的。"""
    if p.area_mode is None:
        return None
    if p.area_mode != "label" and field_value:
        return field_value
    return next((a for a in p.areas if AREA_PREFIX + a in labels), None)


def repo_of(ref: dict) -> str | None:
    """parent／blockedBy 節點所屬的 owner/repo；票號跨 repo 會撞號，只能看 url。"""
    url = ref.get("url")
    parts = url.split("/") if isinstance(url, str) else []
    return "/".join(parts[-4:-2]) if len(parts) >= 7 and parts[-2] == "issues" else None


def blockers_of(issue: dict, repo: str) -> list[dict] | None:
    """[{"id", "open"}]；清單截斷、達上限或形狀不符回 None（不知道有沒有被擋，不能當成沒有）。"""
    data = issue.get("blockedBy")
    if not isinstance(data, dict):
        return None
    nodes, total = data.get("nodes"), data.get("totalCount")
    if not isinstance(nodes, list) or type(total) is not int or total != len(nodes) or total >= LIMIT:
        return None
    out = []
    for b in nodes:
        if not isinstance(b, dict) or type(b.get("number")) is not int or b.get("state") not in ("OPEN", "CLOSED"):
            return None
        owner = repo_of(b)
        if owner is None:
            return None
        same = owner.lower() == repo.lower()
        out.append({"id": b["number"] if same else f"{owner}#{b['number']}", "open": b["state"] == "OPEN"})
    return out


def body_refs(issue: dict, relation: str) -> list[int]:
    """內文記的 parent／blocked-by 票號（本 repo），去重。"""
    found = BODY_RELATION.findall(issue["body"] or "")
    return list(dict.fromkeys(int(n) for name, n in found if name == relation))


def body_note(used: list[str]) -> list[str]:
    return [f"降級：用了內文記的關係：{'、'.join(used)}"] if used else []


def all_blockers(issue: dict, repo: str, by_number: dict) -> tuple[list | None, list[str], str | None]:
    """原生 blockedBy 加內文行 → (清單, 內文補上的關係, 不完整的原因)；有原因時清單是 None。"""
    n = issue["number"]
    blockers = blockers_of(issue, repo)
    if blockers is None:
        return None, [], f"#{n} 的 blocker 清單不完整"
    native = {b["id"] for b in blockers}
    extra = [r for r in body_refs(issue, "blocked-by") if r not in native]
    unknown = [f"#{r}" for r in extra if r not in by_number]
    if unknown:
        return None, [], f"#{n} 內文的 blocked-by 指到查不到狀態的票 {'、'.join(unknown)}"
    blockers += [{"id": r, "open": by_number[r]["state"] == "OPEN"} for r in extra]
    return blockers, [f"#{n} blocked-by #{r}" for r in extra], None


def children_of(children: list[dict], repo: str, by_number: dict) -> tuple[dict, list, list[str]]:
    """→ ({父票號: [子票]}, 內文補上的 (子, 父), 不完整的原因)。原生 sub-issue 加內文行。"""
    out, from_body, problems = {}, [], []
    for i in children:
        native = None
        if (parent := i["parent"]) and repo_of(parent).lower() == repo.lower():
            native = parent["number"]
            out.setdefault(native, []).append(i)
        for r in body_refs(i, "parent"):
            if r == native:
                continue
            if r not in by_number:
                problems.append(f"#{i['number']} 內文的 parent 指到查不到狀態的票 #{r}")
            else:
                out.setdefault(r, []).append(i)
                from_body.append((i["number"], r))
    return out, from_body, problems


def segment_ranks(p: Planning, issues: list[dict], board: dict | None) -> dict[int, int]:
    """{段票號: 在看板順序裡的 1 起算序號}，只數段（含已關的）。"""
    segments = {i["number"] for i in issues if "segment" in kinds_of(p, labels_of(i))}
    ordered = [x["number"] for x in (board or {}).get("items", []) if x["number"] in segments]
    return {n: rank for rank, n in enumerate(ordered, 1)}


def next_segments(p: Planning, repo: str, issues: list[dict], board: dict | None, n: int = 3) -> dict:
    """接下來可做的段：開著、沒有開著的 blocker，照看板順序。board=None 表示沒設看板。"""
    notes, problems = [], []
    segments = [i for i in issues if "segment" in kinds_of(p, labels_of(i))]
    opened = [i for i in segments if i["state"] == "OPEN"]
    if not issues:
        problems.append("repo 查回 0 張票")
    elif len(issues) >= LIMIT:
        problems.append(f"票可能截斷（取得 {len(issues)} 張，已達上限 {LIMIT}）")
    elif not segments:
        problems.append(f"整個 repo 沒有任何段票（label {p.kinds['segment']!r}，多半是設定錯）")
    if board is None:
        notes.append("降級：沒設 ticket.project，順序是票號不是排序")
    elif opened and not any(x["number"] is not None for x in board["items"]):
        problems.append("有開著的段，但看板讀回 0 張本 repo 的票")
    ranks = segment_ranks(p, issues, board)

    by_number = {i["number"]: i for i in issues}
    children, from_body, unknown = children_of(issues, repo, by_number)
    problems += unknown
    open_ids = {s["number"] for s in opened}
    used = [f"#{c} parent #{parent}" for c, parent in from_body if parent in open_ids]

    ready = []
    for s in sorted(opened, key=lambda s: (ranks.get(s["number"], float("inf")), s["number"])):
        blockers, extra, problem = all_blockers(s, repo, by_number)
        used += extra
        if problem:
            problems.append(problem)
        elif not any(b["open"] for b in blockers):
            ready.append({"id": s["number"], "title": s["title"], "rank": ranks.get(s["number"]),
                          "children": [{"id": c["number"], "title": c["title"], "stage": gh_stage(c)}
                                       for c in sorted(children.get(s["number"], []), key=lambda c: c["number"])],
                          "blockers": blockers})
    unranked = [f"#{s['id']}" for s in ready if s["rank"] is None]
    if board is not None and unranked:
        notes.append(f"沒上看板的段排在最後、依票號：{'、'.join(unranked)}")
    return {"segments": ready[:n], "complete": not problems, "notes": problems + notes + body_note(used)}


def planning_view(p: Planning, repo: str, issues: list[dict], board: dict | None) -> tuple[list, list]:
    """每張票的規劃欄位（給 query／get 併入），以及讓結果不完整的原因。"""
    ranks = segment_ranks(p, issues, board)
    fields = {x["number"]: x["area"] for x in (board or {}).get("items", []) if x["number"] is not None}
    by_number = {i["number"]: i for i in issues}
    tickets, problems = [], []
    for i in sorted(issues, key=lambda i: i["number"]):
        n, labels = i["number"], labels_of(i)
        blockers, extra, problem = all_blockers(i, repo, by_number)
        if problem:
            problems.append(problem)
        ticket = {"id": n, "kind": kinds_of(p, labels), "area": area_of(p, labels, fields.get(n)),
                  "rank": ranks.get(n), "blockedBy": blockers}
        degraded = ["沒設 ticket.project，沒有 rank，area 只看 label"] if board is None else []
        if extra:
            degraded.append(f"用了內文記的關係：{'、'.join(extra)}")
        if degraded:
            ticket["degraded"] = "；".join(degraded)
        tickets.append(ticket)
    return tickets, problems


def board_diffs(p: Planning, repo: str, issues: list[dict], board: dict | None, options: dict | None,
                exclude_label: str = "test", boards: dict[str, int] | None = None) -> dict:
    """reconcile --board-only 的檢查（不讀 md）。board=None 表示沒設看板；options 是階段 → 看板欄位值。
    boards 是領域 → 看板號，只有設了多個看板才給：多檢查票是否剛好在自己領域的看板上。
    problems 非空代表資料不完整，diffs 不可用；options 缺用得到的階段就 raise ValueError。"""
    diffs, excluded, kept = [], {"test": 0, "triage": 0}, []
    for i in sorted(issues, key=lambda i: i["number"]):
        labels = labels_of(i)
        if i["title"].startswith("[測試]") or exclude_label in labels:
            excluded["test"] += 1
        elif i["state"] == "OPEN" and ("triage" in labels or gh_stage(i) is None):
            excluded["triage"] += 1
        else:
            kept.append(i)

    def diff(kind, i, detail):
        diffs.append({"kind": kind, "ref": f"#{i['number']}", "detail": f"{i['title']}：{detail}"})

    status = {x["number"]: x["status"] for x in (board or {}).get("items", []) if x["number"] is not None}
    on_boards = {}  # 票號 → {看板號: 欄位}
    for x in (board or {}).get("items", []) if boards else []:
        on_boards.setdefault(x["number"], {})[x["project"]] = x["status"]
    by_number = {i["number"]: i for i in issues}
    children, from_body, problems = children_of(kept, repo, by_number)
    open_children = {parent: [f"#{c['number']}" for c in kids if c["state"] == "OPEN"]
                     for parent, kids in children.items()}
    segments = {i["number"] for i in kept if "segment" in kinds_of(p, labels_of(i))}
    used = [f"#{c} parent #{parent}" for c, parent in from_body if parent in segments]

    for i in kept:
        n, labels = i["number"], labels_of(i)
        kinds = kinds_of(p, labels)
        if "segment" in kinds and "chore" in kinds:
            diff("kind", i, "同時是 segment 與 chore（互斥）")
        areas = sorted(x for x in labels if x.startswith(AREA_PREFIX))
        if len(areas) > 1:
            diff("area", i, f"掛了多個 area label {areas}")
        if "segment" in kinds and i["state"] != "OPEN" and open_children.get(n):
            diff("segment_closed", i, f"段已關，子票 {'、'.join(open_children[n])} 還開著")
        if board is None:
            continue
        if boards:
            want_board = boards.get(areas[0][len(AREA_PREFIX):]) if len(areas) == 1 else None
            here = on_boards.get(n, {})
            # 票與看板是先後讀的，中間可能有人在搬：兩邊看到的都算
            closed = {x["id"] for x in i["projects"] if x["closed"]}
            attached = sorted(({x["id"] for x in i["projects"]} | set(here)) - closed)
            if want_board is None and len(areas) < 2 and i["state"] == "OPEN":
                diff("area", i, f"area label {areas or '沒掛'} 對不到看板")
            if len(attached) > 1:
                diff("board_duplicate", i, f"同時在看板 {'、'.join(map(str, attached))}")
            elif want_board and here and want_board not in here:
                diff("board_area", i, f"在看板 {'、'.join(map(str, here))}，依領域應在看板 {want_board}")
            if want_board in here:
                status[n] = here[want_board]
        if n not in status:
            if i["state"] == "OPEN" and (boards or "item" in kinds):
                diff("missing_on_board", i, f"開著的{'票' if boards else ' item '}不在看板上")
        elif options:
            want = options.get(gh_stage(i))
            if i["state"] == "OPEN" and len(stage_labels(i)) > 1:
                diff("board", i, f"同時掛多個 stage label {stage_labels(i)}")
            elif not want:
                raise ValueError(f"ticket.project.options 缺階段 {gh_stage(i)}，無法比對看板")
            elif status[n] != want:
                diff("board", i, f"看板 Status {status[n]!r}、依 label／開關應為 {want!r}")
    return {"diffs": diffs, "excluded": excluded, "diff_total": len(diffs),
            "notes": body_note(used), "problems": problems}
