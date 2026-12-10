"""`ticket.planning` 的設定解讀與 kind／area 轉換（只做轉換，不做 I/O）。"""
from __future__ import annotations  # 本機可能是 Python 3.9：`str | None` 不能在執行期求值

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from config import HINT, ConfigMissing, require  # noqa: E402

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
