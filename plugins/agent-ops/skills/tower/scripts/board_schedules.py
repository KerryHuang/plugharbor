"""看板「排程」分頁的資料來源：本機 launchd（com.plugharbor.*）、Orca automations 與 hc 常駐服務。唯讀。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import plistlib
import re
import sys
import threading
from xml.parsers.expat import ExpatError
import time
from typing import Callable

Runner = Callable[[list[str]], tuple[int, str, str]]
GRACE = timedelta(minutes=15)
LABEL_PREFIX = "com.plugharbor."
WEEKDAY_NAMES = {0: "日", 1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六"}
SCAN_DAYS = 366


def _entries(plist: dict) -> list[dict]:
    raw = plist.get("StartCalendarInterval")
    if raw is None:
        return []
    return raw if isinstance(raw, list) else [raw]


def _wildcard(entries: list[dict]) -> bool:
    return any("Hour" not in e or "Minute" not in e for e in entries)


def describe_rule(plist: dict) -> str:
    entries = _entries(plist)
    if entries:
        if _wildcard(entries):
            return "原始設定：" + "；".join(", ".join(f"{k}={v}" for k, v in e.items()) for e in entries)
        groups: dict[tuple, set[int]] = {}
        for e in entries:
            key = (e["Hour"], e["Minute"], e.get("Month"), e.get("Day"))
            days = groups.setdefault(key, set())
            if "Weekday" in e:
                days.add(e["Weekday"] % 7)
            else:
                days.update(range(7))
        parts = []
        for (hour, minute, month, day), days in groups.items():
            clock = f"{hour:02d}:{minute:02d}"
            if day is not None:
                prefix = f"{month} 月 {day} 日" if month is not None else f"每月 {day} 日"
            elif days == set(range(7)):
                prefix = "每天"
            elif days == {1, 2, 3, 4, 5}:
                prefix = "平日"
            else:
                prefix = "、".join("週" + WEEKDAY_NAMES[d] for d in sorted(days, key=lambda d: (d == 0, d)))
            parts.append(f"{prefix} {clock}")
        return "；".join(parts)
    interval = plist.get("StartInterval")
    if interval:
        if interval % 3600 == 0:
            return f"每 {interval // 3600} 小時"
        if interval % 60 == 0:
            return f"每 {interval // 60} 分鐘"
        return f"每 {interval} 秒"
    return "非排程"


def _matches(entry: dict, day: date) -> bool:
    if "Month" in entry and entry["Month"] != day.month:
        return False
    if "Day" in entry and entry["Day"] != day.day:
        return False
    if "Weekday" in entry and entry["Weekday"] % 7 != day.isoweekday() % 7:
        return False
    return True


def next_and_prev(plist: dict, now: datetime) -> tuple[datetime | None, datetime | None]:
    entries = _entries(plist)
    if not entries or _wildcard(entries):
        return None, None
    nxt = prev = None
    today = now.date()
    for offset in range(-SCAN_DAYS, SCAN_DAYS + 1):
        day = today + timedelta(days=offset)
        for e in entries:
            if not _matches(e, day):
                continue
            # 以系統本地時區規則給每天各自的 offset（夏令時間切換日前後不同）
            when = datetime(day.year, day.month, day.day, e["Hour"], e["Minute"]).astimezone()
            if when > now:
                nxt = when if nxt is None else min(nxt, when)
            else:
                prev = when if prev is None else max(prev, when)
    return nxt, prev


def parse_launchctl(code: int, out: str) -> dict:
    if code != 0:
        return {"loaded": False, "running": False, "exit_code": None, "runs": None}
    state = re.search(r"^\s*state = (.+)$", out, re.M)  # 第一個（頂層）state
    exit_code = re.search(r"^\s*last exit code = (-?\d+)\s*$", out, re.M)
    runs = re.search(r"^\s*runs = (\d+)\s*$", out, re.M)
    return {"loaded": True, "running": bool(state) and state.group(1).strip() == "running",
            "exit_code": int(exit_code.group(1)) if exit_code else None,
            "runs": int(runs.group(1)) if runs else None}


def _repo_of(path: str | None) -> str | None:
    if not path:
        return None
    for folder in [Path(path), *Path(path).parents]:
        if (folder / ".git").exists():
            return str(folder)
    return None


def _last_run(plist: dict) -> float | None:
    """只認有內容的 stdout log 的 mtime：工作沒輸出時 launchd 不會動到 log 檔，mtime 不代表上次執行。"""
    path = plist.get("StandardOutPath")
    if not path:
        return None
    try:
        info = Path(path).stat()
    except OSError:
        return None
    return info.st_mtime if info.st_size > 0 else None


def _copy_target(plist: dict, file: Path) -> str:
    for key in ("StandardOutPath", "StandardErrorPath"):
        if plist.get(key) and Path(plist[key]).exists():
            return plist[key]
    return str(file)


def _state(status: dict, plist: dict, prev: datetime | None, last: datetime | None, now: datetime) -> str:
    if not status["loaded"]:
        return "unloaded"
    if status["running"]:
        return "running"
    if status["exit_code"]:
        return "failed"
    if last is not None:
        interval = plist.get("StartInterval")
        if prev is not None and last < prev:  # prev＝已超過寬限的最近一次應執行時刻
            return "overdue"
        if not _entries(plist) and interval and now - last > timedelta(seconds=interval) + GRACE:
            return "overdue"
    return "ok"


def launchd_items(run: Runner, now: datetime, agents_dir: Path | None = None,
                  platform: str = sys.platform, uid: int | None = None) -> tuple[dict, list[dict]]:
    if platform != "darwin":
        return {"source": "launchd", "status": "unsupported", "message": "此平台不支援"}, []
    agents_dir = agents_dir or Path.home() / "Library/LaunchAgents"
    uid = os.getuid() if uid is None else uid
    items, broken = [], []
    for file in sorted(agents_dir.glob(LABEL_PREFIX + "*.plist")):
        try:
            plist = plistlib.loads(file.read_bytes())
        except (OSError, plistlib.InvalidFileException, ValueError, ExpatError) as exc:
            broken.append(f"{file.name}（{exc}）")
            continue
        label = plist.get("Label") or file.stem
        code, out, _ = run(["launchctl", "print", f"gui/{uid}/{label}"])
        status = parse_launchctl(code, out)
        nxt, _ = next_and_prev(plist, now)
        _, prev = next_and_prev(plist, now - GRACE)
        mtime = _last_run(plist)
        last = datetime.fromtimestamp(mtime, now.tzinfo) if mtime is not None else None
        items.append({
            "source": "launchd", "id": label, "name": label, "rule": describe_rule(plist),
            "next_run": nxt.isoformat() if nxt else None,
            "last_run": last.isoformat() if last else None,
            "exit_code": status["exit_code"],
            "state": _state(status, plist, prev, last, now),
            "repo": _repo_of(plist.get("WorkingDirectory")) or _repo_of(plist.get("StandardOutPath")
                                                                       or plist.get("StandardErrorPath")),
            "copy": _copy_target(plist, file),
        })
    message = "讀不到：" + "、".join(broken) if broken else ""
    return {"source": "launchd", "status": "ok", "message": message}, items


def sort_items(items: list[dict]) -> list[dict]:
    rank = {"failed": 0, "overdue": 1}
    return sorted(items, key=lambda i: (rank.get(i["state"], 2), i.get("next_run") is None,
                                        datetime.fromisoformat(i["next_run"]) if i.get("next_run") else 0))


# ── Orca automations ─────────────────────────────────────────────
ORCA_INTERVAL_S = 30
ORCA_LIST = ["orca", "automations", "list", "--json"]
ORCA_RUNS = ["orca", "automations", "runs", "--limit", "50", "--json"]
ORCA_FAILED = {"failed", "error", "timed_out"}
ORCA_RUNNING = {"pending", "queued", "dispatched", "running"}
RRULE_DAYS = {"SU": 0, "MO": 1, "TU": 2, "WE": 3, "TH": 4, "FR": 5, "SA": 6}
_ORCA_LOCK = threading.Lock()


def describe_rrule(rrule: str) -> str:
    """常見的 Orca 規則轉白話；看不懂的照原字串。"""
    parts = dict(p.split("=", 1) for p in rrule.split(";") if "=" in p)
    freq, interval = parts.get("FREQ"), int(parts.get("INTERVAL", "1") or 1)
    clock = None
    if parts.get("BYHOUR", "").isdigit() and parts.get("BYMINUTE", "").isdigit():
        clock = f"{int(parts['BYHOUR']):02d}:{int(parts['BYMINUTE']):02d}"
    if freq == "HOURLY" and set(parts) <= {"FREQ", "INTERVAL"}:
        return f"每 {interval} 小時"
    if clock and interval == 1 and set(parts) <= {"FREQ", "INTERVAL", "BYHOUR", "BYMINUTE", "BYDAY"}:
        if freq == "DAILY" and "BYDAY" not in parts:
            return f"每天 {clock}"
        if freq == "WEEKLY" and "BYDAY" in parts:
            days = [RRULE_DAYS.get(d) for d in parts["BYDAY"].split(",")]
            if None not in days:
                return describe_rule({"StartCalendarInterval": [
                    {"Weekday": d, "Hour": int(clock[:2]), "Minute": int(clock[3:])} for d in days]})
    return rrule


def _ms_iso(ms) -> str | None:
    if not isinstance(ms, (int, float)):
        return None
    return datetime.fromtimestamp(ms / 1000, timezone.utc).astimezone().isoformat()


def _orca_json(run: Runner, argv: list[str]) -> tuple[dict | None, str, str]:
    """回 (result, status, message)；status 為 ok／unavailable／not_installed。"""
    code, out, err = run(argv)
    if code == 127:
        return None, "not_installed", "未安裝 Orca"
    try:
        reply = json.loads(out)
    except ValueError:
        reason = err.strip() or out.strip()[:80] or f"exit {code}"
        return None, "unavailable", f"Orca 讀不到（{reason}）" if code else "Orca 輸出解析不了"
    if not reply.get("ok"):
        error = reply.get("error") or {}
        if error.get("code") == "runtime_unavailable":
            return None, "unavailable", "Orca 未連線"
        return None, "unavailable", f"Orca 讀不到（{error.get('message') or error.get('code') or f'exit {code}'}）"
    return reply.get("result") or {}, "ok", ""


def orca_fetch(run: Runner) -> dict:
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result, status, message = _orca_json(run, ORCA_LIST)
    if result is None:
        return {"source": "orca", "status": status, "message": message, "fetched_at": fetched_at, "items": []}
    runs_result, _, _ = _orca_json(run, ORCA_RUNS)
    latest: dict[str, dict] = {}
    for r in (runs_result or {}).get("runs") or []:
        aid, started = r.get("automationId"), r.get("startedAt") or r.get("createdAt") or 0
        if aid and started >= (latest.get(aid, {}).get("startedAt") or latest.get(aid, {}).get("createdAt") or -1):
            latest[aid] = r
    items = []
    for a in result.get("automations") or []:
        last = latest.get(a.get("id"))
        if not a.get("enabled", True):
            state = "unloaded"
        elif last and (last.get("error") or last.get("status") in ORCA_FAILED):
            state = "failed"
        elif last and last.get("status") in ORCA_RUNNING:
            state = "running"
        else:
            state = "ok"
        items.append({
            "source": "orca", "id": a.get("id"), "name": a.get("name") or a.get("id"),
            "rule": describe_rrule(a.get("rrule") or ""), "next_run": _ms_iso(a.get("nextRunAt")),
            "last_run": _ms_iso((last or {}).get("startedAt") or (last or {}).get("createdAt")),
            "exit_code": None, "state": state, "repo": (a.get("runContext") or {}).get("path"),
            "copy": f"orca automations show {a.get('id')}",
        })
    return {"source": "orca", "status": "ok", "message": "", "fetched_at": fetched_at, "items": items}


def read_orca(store: dict, key: str = "orca") -> dict | None:
    with _ORCA_LOCK:
        return store.get(key)


class _StorePoller(threading.Thread):
    """背景每 interval 秒呼叫 fetch(run)，整份換進 store[key]；看板請求只讀 store，不等外部指令。"""
    key = label = ""
    fetch: Callable[[Runner], dict]

    def __init__(self, run: Runner, store: dict, interval: float, tick: float = 0.5):
        super().__init__(daemon=True)
        self.run_command, self.store, self.interval, self.tick = run, store, interval, tick
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        last = None
        while not self._halt.is_set():
            if last is None or time.monotonic() - last >= self.interval:
                last = time.monotonic()
                try:
                    result = type(self).fetch(self.run_command)
                except Exception as exc:  # 執行緒不可死：記成讀不到，下一輪再試
                    result = {"source": self.key, "status": "unavailable", "message": f"{self.label} 讀不到（{exc}）",
                              "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": []}
                with _ORCA_LOCK:
                    self.store[self.key] = result
            self._halt.wait(self.tick)


class OrcaPoller(_StorePoller):
    key, label, fetch = "orca", "Orca", orca_fetch

    def __init__(self, run: Runner, store: dict, interval: float = ORCA_INTERVAL_S, tick: float = 0.5):
        super().__init__(run, store, interval, tick)


# ── hc 常駐服務 ──────────────────────────────────────────────────
HC_LS = ["hc", "ls", "--all", "--json"]
HC_WINDOW = timedelta(hours=24)
HC_AGENTS = {"claude-code", "claude", "codex", "agy", "pi", "gemini"}
HC_INTERVAL_S = 5
_HC_FINISHED: dict[str, int] = {}  # address → finished_ms；結束後不再變，成功讀到才快取


def _agent_name(agent: str | None) -> str:
    base = re.split(r"[\\/]", agent or "")[-1].lower()
    return re.sub(r"\.(exe|cmd|ps1)$", "", base)


def _finished_ms(run: Runner, address: str, cache: dict) -> int | None:
    if address in cache:
        return cache[address]
    code, out, _ = run(["hc", "get", address, "--json"])
    if code:
        return None
    try:
        value = json.loads(out).get("finished_ms")
    except (ValueError, AttributeError):
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    try:  # 轉不成時間的值當成未知，不快取、下輪重試
        datetime.fromtimestamp(value / 1000, timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    cache[address] = value
    return value


def _hc_state(term: dict) -> str:
    if term.get("state") == "live":
        return "running"
    if term.get("reason") == "killed":
        return "stopped"
    return "ok" if term.get("exit_code") == 0 else "failed"


def hc_items(run: Runner, now: datetime, finished_cache: dict | None = None,
             *, registered: set[tuple[str, str]] | None = None) -> tuple[dict, list[dict]]:
    """本機 hc 看得到的所有機器上，有名字、非 agent 的終端；結束超過 24 小時的不列，同機器同名只留最新。"""
    cache = _HC_FINISHED if finished_cache is None else finished_cache
    code, out, err = run(HC_LS)
    if code == 127:
        return {"source": "hc", "status": "not_installed", "message": "未安裝 hc"}, []
    try:  # 格式：{"terminals": [...], "machines": [...], "hidden_finished": N}
        terms = json.loads(out).get("terminals") if not code else None
    except (ValueError, AttributeError):
        terms = None
    if not isinstance(terms, list):
        reason = f"exit {code}" if code else "輸出格式不符"
        return {"source": "hc", "status": "unavailable", "message": f"hc 讀不到（{reason}）"}, []

    best: dict[tuple[str, str], tuple[tuple, dict]] = {}
    for term in terms:
        name, address = term.get("name"), term.get("address") or ""
        if not name or _agent_name(term.get("agent")) in HC_AGENTS:
            continue
        machine = address.split("/", 1)[0] if "/" in address else "本機"
        if registered is not None and (machine, name) not in registered:
            continue
        live = term.get("state") == "live"
        finished = None if live else _finished_ms(run, address, cache)
        last = datetime.fromtimestamp(finished / 1000, now.tzinfo) if finished is not None else None
        if last is not None and now - last > HC_WINDOW:
            continue
        item = {
            "source": "hc", "id": address, "name": name, "machine": machine, "rule": "常駐",
            "next_run": None, "last_run": last.isoformat() if last else None,
            "exit_code": term.get("exit_code"), "state": _hc_state(term),
            "repo": term.get("cwd"), "copy": f"hc read {address}",
        }
        # 優先序：live > 時間未知（視為最新）> finished_ms 大者
        rank = (live, finished is None, finished or 0)
        key = (machine, name)
        if key not in best or rank > best[key][0]:
            best[key] = (rank, item)
    return {"source": "hc", "status": "ok", "message": ""}, [item for _, item in best.values()]


def hc_fetch(run: Runner) -> dict:
    now = datetime.now().astimezone()
    path = os.environ.get("TOWER_HC_SERVICES")
    try:
        if not path:
            raise ValueError("未指定 --hc-services")
        entries = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(entries, list) or not entries:
            raise ValueError("服務清單格式錯誤或空白")
        services = {}
        for row in entries:
            machine, name = row.get("machine", "本機"), row["name"]
            if (not all(isinstance(v, str) and v.strip() for v in (machine, name))
                    or not isinstance(row["enabled"], bool) or (machine, name) in services):
                raise ValueError("服務名稱重複或欄位無效")
            services[machine, name] = row["enabled"]
    except (OSError, ValueError, AttributeError, TypeError, KeyError) as exc:
        return {"source": "hc", "status": "unavailable", "message": f"hc 服務清單讀不到（{exc}）",
                "fetched_at": now.isoformat(timespec="seconds"), "items": []}
    enabled = {key for key, active in services.items() if active}
    source, items = hc_items(run, now, registered=enabled)
    if source["status"] == "ok":
        found = {(i["machine"], i["name"]) for i in items}
        for item in items:
            if item["state"] == "ok":  # 常駐服務即使正常退出也不在執行
                item["state"] = "stopped"
        for machine, name in sorted(enabled - found):
            items.append({"source": "hc", "id": f"{machine}/{name}", "name": name, "machine": machine,
                          "rule": "常駐", "state": "stopped", "next_run": None, "last_run": None,
                          "exit_code": None, "repo": None, "copy": None})
    return {**source, "fetched_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"), "items": items}


class HcPoller(_StorePoller):
    """hc 的 get 可能碰到離線的遠端而等到逾時，所以放背景，請求只讀 store["hc"]。"""
    key, label, fetch = "hc", "hc", hc_fetch

    def __init__(self, run: Runner, store: dict, interval: float = HC_INTERVAL_S, tick: float = 0.5):
        super().__init__(run, store, interval, tick)
