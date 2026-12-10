"""`ticket.planning` 的設定解讀與 kind／area 轉換（只做轉換，不做 I/O）。"""
from __future__ import annotations  # 本機可能是 Python 3.9：`str | None` 不能在執行期求值

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from config import HINT, ConfigMissing, require  # noqa: E402

KINDS = ("item", "segment", "idea", "chore")
AREA_PREFIX = "area:"


@dataclass(frozen=True)
class Planning:
    kinds: dict[str, str]      # kind → 平台上的 label
    areas: tuple[str, ...]
    area_mode: str | None      # "field"｜"label"｜"area-path"
    area_field: str | None
    rank_mode: str | None      # "native"｜"marker"


def load_planning(cfg: dict) -> Planning:
    raw = require(cfg, "ticket.planning")
    kinds = raw.get("kinds") or {}
    area = raw.get("area") or {}
    return Planning(
        kinds={k: kinds.get(k) or k for k in KINDS},
        areas=tuple(raw.get("areas") or ()),
        area_mode=area.get("mode"),
        area_field=area.get("field"),
        rank_mode=(raw.get("rank") or {}).get("mode"),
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
