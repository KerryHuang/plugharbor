"""`ticket.planning` 的設定解讀、kind／area 轉換、段與下一段的判定（不做 I/O）。"""
from __future__ import annotations  # 本機可能是 Python 3.9：`str | None` 不能在執行期求值

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from config import HINT, ConfigMissing, require  # noqa: E402
from reconcile import LIMIT, gh_stage, labels_of, stage_labels  # noqa: E402

KINDS = ("item", "segment", "idea", "chore")
AREA_PREFIX = "area:"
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


def load_planning(cfg: dict) -> Planning:
    raw = _mapping(require(cfg, "ticket.planning"), "ticket.planning")
    kinds = _mapping(raw.get("kinds"), "ticket.planning.kinds")
    for k, label in kinds.items():
        if k not in KINDS:
            raise ValueError(f"ticket.planning.kinds 有未知的 kind {k!r}，合法值：{', '.join(KINDS)}")
        if label is not None and not isinstance(label, str):
            raise ValueError(f"ticket.planning.kinds.{k} 必須是字串，不是 {label!r}")
    areas = raw.get("areas")
    if areas is None or areas == "":
        areas = []
    if not isinstance(areas, list) or not all(isinstance(a, str) for a in areas):
        raise ValueError(f"ticket.planning.areas 必須是字串清單，不是 {areas!r}")
    area = _mapping(raw.get("area"), "ticket.planning.area")
    rank = _mapping(raw.get("rank"), "ticket.planning.rank")
    return Planning(
        kinds={k: kinds.get(k) or k for k in KINDS},
        areas=tuple(areas),
        area_mode=_mode(area, "ticket.planning.area.mode", AREA_MODES),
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
        field = require(cfg, "ticket.planning.area.field")
        if (cfg.get("ticket") or {}).get("project"):
            return {"mode": "field", "owner": require(cfg, "ticket.project.owner"),
                    "number": require(cfg, "ticket.project.number"), "field": field, "option": value}
        degraded = f"沒設 ticket.project，area 欄位 {field} 改用 {AREA_PREFIX}<值> label"
    elif mode != "label":
        raise ValueError(f"GitHub 不支援 ticket.planning.area.mode {mode!r}（可用 field、label）")
    result = {"mode": "label", "labels_add": [AREA_PREFIX + value],
              "labels_remove": [AREA_PREFIX + a for a in p.areas if a != value]}
    if degraded:
        result["degraded"] = degraded
    return result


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

    children = {}
    for i in issues:
        if (parent := i["parent"]) and repo_of(parent).lower() == repo.lower():
            children.setdefault(parent["number"], []).append(i)

    ready = []
    for s in sorted(opened, key=lambda s: (ranks.get(s["number"], float("inf")), s["number"])):
        blockers = blockers_of(s, repo)
        if blockers is None:
            problems.append(f"#{s['number']} 的 blocker 清單不完整")
        elif not any(b["open"] for b in blockers):
            ready.append({"id": s["number"], "title": s["title"], "rank": ranks.get(s["number"]),
                          "children": [{"id": c["number"], "title": c["title"], "stage": gh_stage(c)}
                                       for c in sorted(children.get(s["number"], []), key=lambda c: c["number"])],
                          "blockers": blockers})
    unranked = [f"#{s['id']}" for s in ready if s["rank"] is None]
    if board is not None and unranked:
        notes.append(f"沒上看板的段排在最後、依票號：{'、'.join(unranked)}")
    return {"segments": ready[:n], "complete": not problems, "notes": problems + notes}


def planning_view(p: Planning, repo: str, issues: list[dict], board: dict | None) -> tuple[list, list]:
    """每張票的規劃欄位（給 query／get 併入），以及讓結果不完整的原因。"""
    ranks = segment_ranks(p, issues, board)
    fields = {x["number"]: x["area"] for x in (board or {}).get("items", []) if x["number"] is not None}
    tickets, problems = [], []
    for i in sorted(issues, key=lambda i: i["number"]):
        n, labels = i["number"], labels_of(i)
        blockers = blockers_of(i, repo)
        if blockers is None:
            problems.append(f"#{n} 的 blocker 清單不完整")
        ticket = {"id": n, "kind": kinds_of(p, labels), "area": area_of(p, labels, fields.get(n)),
                  "rank": ranks.get(n), "blockedBy": blockers}
        if board is None:
            ticket["degraded"] = "沒設 ticket.project，沒有 rank，area 只看 label"
        tickets.append(ticket)
    return tickets, problems


def board_diffs(p: Planning, repo: str, issues: list[dict], board: dict | None, options: dict | None,
                exclude_label: str = "test") -> dict:
    """reconcile --board-only 的檢查（不讀 md）。board=None 表示沒設看板；options 是階段 → 看板欄位值。"""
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
    open_children = {}
    for i in kept:
        if i["state"] == "OPEN" and (parent := i["parent"]) and repo_of(parent).lower() == repo.lower():
            open_children.setdefault(parent["number"], []).append(f"#{i['number']}")

    for i in kept:
        n, labels = i["number"], labels_of(i)
        kinds = kinds_of(p, labels)
        if "segment" in kinds and "chore" in kinds:
            diff("kind", i, "同時是 segment 與 chore（互斥）")
        areas = sorted(x for x in labels if x.startswith(AREA_PREFIX))
        if len(areas) > 1:
            diff("area", i, f"掛了多個 area label {areas}")
        if "segment" in kinds and i["state"] != "OPEN" and n in open_children:
            diff("segment_closed", i, f"段已關，子票 {'、'.join(open_children[n])} 還開著")
        if board is None:
            continue
        if n not in status:
            if i["state"] == "OPEN" and "item" in kinds:
                diff("missing_on_board", i, "開著的 item 不在看板上")
        elif options:
            want = options.get(gh_stage(i))
            if i["state"] == "OPEN" and len(stage_labels(i)) > 1:
                diff("board", i, f"同時掛多個 stage label {stage_labels(i)}")
            elif want is None:
                diff("board", i, f"ticket.project.options 缺階段 {gh_stage(i)}，無法比對看板")
            elif status[n] != want:
                diff("board", i, f"看板 Status {status[n]!r}、依 label／開關應為 {want!r}")
    return {"diffs": diffs, "excluded": excluded, "diff_total": len(diffs)}
