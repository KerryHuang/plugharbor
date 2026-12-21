#!/usr/bin/env python3
"""塔台看板：本機唯讀網頁 server、快照指令與遠端輪詢（只用標準庫）。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import time
from urllib.parse import urlsplit
import webbrowser

import board_merge as m
import board_schedules as sc
import board_sources as s

REMOTE_BOARD = ".claude/plugins/marketplaces/plugharbor/plugins/agent-ops/skills/tower/scripts/board.py"
REMOTE_INTERVAL_S = 30
PAGE = Path(__file__).resolve().with_name("board.html")
# hc exec 要連到對方機器再起 python，預設的 10 秒不夠
remote_run = partial(s.run, timeout=60)
# 多個請求共用 detail 快取與 remotes，整輪組裝一次只放一個
_STATE_LOCK = threading.Lock()
EMPTY_SCHEDULES = {"sources": [], "items": [], "alert": 0}
# 只護住 remotes 與各機 entry 的記憶體讀寫（state 與輪詢端共用）；持鎖時不下指令
_REMOTES_LOCK = threading.Lock()


def parse_snapshot(stdout: str) -> dict | None:
    """從最後一個 `{` 開頭的行解析到結尾（前面可能混了警告行）。"""
    lines = stdout.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].startswith("{"):
            try:
                data = json.loads("\n".join(lines[index:]))
            except ValueError:
                return None
            return data if data.get("schema") == 1 else None
    return None


def fetch_remote(run: s.Runner, machine: str, cwds: list[str]) -> tuple[dict | None, str | None]:
    for python in ("python", "python3"):  # macOS 只有 python3
        code, output, _ = run(["hc", "exec", "--on", machine, "--", python, REMOTE_BOARD,
                               "--snapshot", "--repos", *cwds])
        if code == 124:
            return None, f"{machine} 的遠端抓取逾時"
        snap = None if code else parse_snapshot(output)
        if snap is not None:
            return snap, None
    return None, f"{machine} 的 agent-ops 版本不符或未裝"


class RemotePoller(threading.Thread):
    """背景抓遠端的終端 detail 與快照：新機器立刻抓，之後每 interval 秒；每台各用一條執行緒，互不拖累。"""

    def __init__(self, run: s.Runner, remotes: dict, interval: float = REMOTE_INTERVAL_S,
                 tick: float = 0.5, detail_run: s.Runner | None = None):
        super().__init__(daemon=True)
        self.run_command, self.remotes = run, remotes
        self.detail_run = detail_run or run
        self.interval, self.tick = interval, tick
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        while not self._halt.is_set():
            try:
                self._poll()
            except Exception as exc:  # 執行緒不可死：下一輪再試
                print(f"board: 遠端輪詢失敗：{exc}", file=sys.stderr)
            self._halt.wait(self.tick)

    def _poll(self) -> None:
        with _REMOTES_LOCK:
            items = list(self.remotes.items())
        for machine, entry in items:
            try:
                with _REMOTES_LOCK:
                    job = entry.get("job")
                    if job and (job.is_alive() or time.monotonic() - entry["started"] < self.interval):
                        continue
                    job = threading.Thread(target=self._fetch, args=(machine, entry), daemon=True)
                    entry.update(job=job, started=time.monotonic())
                job.start()
            except Exception as exc:  # 只記在該機（含開不出執行緒），下一輪再試
                with _REMOTES_LOCK:
                    entry.update(job=None, error=f"{machine} 的快照抓取失敗：{exc}")

    def _fetch(self, machine: str, entry: dict) -> None:
        try:
            # cache 的內容只有這台的抓取執行緒會碰；同一台不會同時有兩條
            with _REMOTES_LOCK:
                cache = entry.setdefault("cache", {})
                terminals = entry.get("terminals") or {}  # state 只整份換掉，不就地改
            details = {}
            for terminal, status in terminals.items():
                detail = s.terminal_detail(self.detail_run, terminal, cache, status)
                if detail:
                    details[terminal] = detail
            s.prune_details(cache, terminals)
            with _REMOTES_LOCK:
                entry["details"] = details  # 先公開，不用等下面的 hc exec
            cwds = sorted({d["cwd"] for d in details.values() if d["cwd"]})
            snap, error = fetch_remote(self.run_command, machine, cwds)
        except Exception as exc:  # 任何失敗只記在該機
            snap, error = None, f"{machine} 的快照抓取失敗：{exc}"
        with _REMOTES_LOCK:
            entry.update(snap=snap, error=error,
                         fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))


def _guard(errors: list[str], label: str, default, func, *args):
    """單一來源丟例外只記進 errors，其餘照常。"""
    try:
        return func(*args)
    except Exception as exc:
        errors.append(f"{label}失敗：{exc}")
        return default


def _column(name: str, local: bool, terminals: list[dict], snap: dict | None, fetched_at: str | None,
            error: str | None, now: datetime, errors: list[str]) -> dict:
    """一台機器的欄；快照形狀不對時退回只顯示終端。"""
    for candidate in ([snap, None] if snap else [None]):
        column = _guard(errors, f"{name} 的資料合併", None, m.build_machine,
                        name, local, terminals, candidate, fetched_at, error, now)
        if column:
            return column
    return {"name": name, "local": local, "fetched_at": fetched_at, "error": error, "projects": [],
            "card_terminals": {}}


def schedules(run: s.Runner, now: datetime, orca_store: dict | None) -> dict:
    """排程分頁：launchd 即時讀，Orca 與 hc 只讀背景輪詢放進 store 的結果（請求裡不呼叫 orca、hc）。"""
    try:  # 兩個來源各自容錯：launchd 壞了照樣列 Orca
        launchd, items = sc.launchd_items(run, now.astimezone())
    except Exception as exc:
        launchd, items = {"source": "launchd", "status": "unavailable", "message": f"launchd 讀不到（{exc}）"}, []
    orca = sc.read_orca(orca_store or {})
    if orca is None:
        orca_source = {"source": "orca", "status": "pending", "message": "讀取中", "fetched_at": None}
    else:
        orca_source = {k: v for k, v in orca.items() if k != "items"}
        items = items + list(orca.get("items") or [])
    items = [{**i, "machine": "本機"} for i in items]  # launchd、Orca 都在本機
    hc = sc.read_orca(orca_store or {}, "hc")  # 背景輪詢的結果；一支 ls 涵蓋所有機器，自帶 machine 欄
    if hc is None:
        hc_source = {"source": "hc", "status": "pending", "message": "讀取中", "fetched_at": None}
    else:
        hc_source = {k: v for k, v in hc.items() if k != "items"}
        items = items + list(hc.get("items") or [])
    items = sc.sort_items(items)
    return {"sources": [{**launchd, "fetched_at": None}, orca_source, hc_source], "items": items,
            "alert": sum(i["state"] in ("failed", "overdue") for i in items)}


def state(run: s.Runner, now: datetime, cache: dict, remotes: dict, orca_store: dict | None = None) -> dict:
    """`/api/state` 的內容。遠端只讀 remotes 現有資料（不對遠端下指令），並把目前的遠端終端登記給輪詢。"""
    with _STATE_LOCK:
        errors: list[str] = []
        codes: list[int] = []

        def listing(argv):
            result = run(argv)
            codes.append(result[0])
            return result

        terminals = _guard(errors, "Herdr 讀取", None, s.herdr_terminals, listing)
        herdr = "unavailable" if terminals is None else "ok"
        # 127＝沒裝 Herdr，是正常的降級（畫面橫幅說明），不算錯誤
        if terminals is None and codes and codes[0] != 127:
            errors.append(f"herdr-app ls 失敗（exit {codes[0]}）" if codes[0]
                          else "herdr-app ls 的輸出解析不了")

        local, groups = [], {}
        for terminal in terminals or []:
            if terminal["machine"]:  # 遠端的 hc get 會等網路，交給輪詢
                groups.setdefault(terminal["machine"], []).append(terminal)
                continue
            detail = _guard(errors, f"終端 {terminal['terminal']} 讀取", None, s.terminal_detail,
                            run, terminal["terminal"], cache, terminal.get("status") or "")
            local.append({**terminal, "detail": detail})
        if terminals is not None:
            s.prune_details(cache, {r["terminal"] for r in local})

        cwds = sorted({r["detail"]["cwd"] for r in local if r["detail"] and r["detail"]["cwd"]})
        snap = _guard(errors, "本機資料讀取", None,
                      lambda: s.collect_local([*cwds, os.getcwd()], now))
        errors += (snap or {}).get("errors", [])
        machines = [_column("本機", True, local, snap, None, None, now, errors)]
        # 工作卡合併的來源：（機器名（本機 None）, 快照 cards, 該欄的 card_terminals）
        card_sources = [(None, (snap or {}).get("cards") or [], machines[0]["card_terminals"])]

        waits = [dict(j, machine="本機") for j in (snap or {}).get("waits", [])]
        if terminals is not None:  # Herdr 暫時讀不到時保留遠端資料
            with _REMOTES_LOCK:
                for gone in set(remotes) - set(groups):
                    del remotes[gone]
        for name, rows in groups.items():
            # 每次換一份新的 dict，輪詢端迭代中的舊份不會被改到
            wanted = {r["terminal"]: r.get("status") or "" for r in rows}
            with _REMOTES_LOCK:
                entry = remotes.get(name)
                if entry is None:
                    entry = remotes[name] = {"snap": None, "error": None, "fetched_at": None}
                entry["terminals"] = wanted
                seen = dict(entry)
            details = seen.get("details") or {}
            rows = [{**r, "detail": details.get(r["terminal"])} for r in rows]
            snap = seen.get("snap")
            if seen.get("error"):
                errors.append(seen["error"])
            errors += _guard(errors, f"{name} 的錯誤清單", [],
                             lambda: [f"{name}：{e}" for e in (snap or {}).get("errors") or []])
            machines.append(_column(name, False, rows, snap, seen.get("fetched_at"), seen.get("error"),
                                    now, errors))
            waits.extend(dict(j, machine=name) for j in (snap or {}).get("waits", []) if isinstance(j, dict))
            card_sources.append((name, (snap or {}).get("cards") or [], machines[-1]["card_terminals"]))

        cards = _guard(errors, "工作卡整理", [], m.card_board, card_sources, now)
        return {"schema": 1, "generated_at": now.isoformat(timespec="seconds"), "herdr": herdr,
                "errors": errors, "machines": machines, "waits": waits,
                "cards": cards, "view": _guard(errors, "看板整理", m.EMPTY_VIEW, m.tower_view,
                                               machines, cards, now),
                "schedules": _guard(errors, "排程讀取", EMPTY_SCHEDULES, schedules, run, now, orca_store)}


class Handler(BaseHTTPRequestHandler):
    """只有唯讀的 GET；Host 不是本機名稱一律拒絕（擋 DNS rebinding）。"""

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(403)
            return False
        if self.command != "GET":
            self.send_error(405)
            return False
        return True

    def reply(self, kind: str, data: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
            try:
                page = PAGE.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                print(f"board: 讀不到 {PAGE.name}：{exc}", file=sys.stderr)
                self.send_error(500)
                return
            self.reply("text/html", page.encode("utf-8"))
            return
        if path != "/api/state":
            self.send_error(404)
            return
        now = datetime.now(timezone.utc)
        server = self.server
        try:
            body = json.dumps(state(server.run_command, now, server.cache, server.remotes, server.orca_store))
        except Exception as exc:  # 最後防線：回得出錯誤訊息，不給空白的 500
            body = json.dumps({"schema": 1, "generated_at": now.isoformat(timespec="seconds"),
                               "herdr": "unavailable", "errors": [f"看板資料組裝失敗：{exc}"],
                               "machines": [], "cards": [], "view": m.EMPTY_VIEW, "schedules": EMPTY_SCHEDULES})
        self.reply("application/json", body.encode("ascii"))

    def log_message(self, *args) -> None:
        pass  # 網頁每 3 秒輪詢，不洗版


def make_server(port: int, run: s.Runner, cache: dict, remotes: dict,
                orca_store: dict | None = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.run_command, server.cache, server.remotes = run, cache, remotes
    server.orca_store = orca_store
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="塔台看板（唯讀，只聽 127.0.0.1）")
    parser.add_argument("--port", type=int, default=0, help="預設由系統挑空的 port")
    parser.add_argument("--no-open", action="store_true", help="不要自動開瀏覽器")
    parser.add_argument("--snapshot", action="store_true", help="印本機快照 JSON 後結束（遠端呼叫用）")
    parser.add_argument("--repos", nargs="*", default=[], help="快照要讀的目錄")
    parser.add_argument("--hc-services", type=Path, help="Herdr 服務清單 services.json")
    args = parser.parse_args(argv)
    if args.hc_services:
        os.environ["TOWER_HC_SERVICES"] = str(args.hc_services)

    if args.snapshot:
        # ensure_ascii（預設）：Windows 遠端的 stdout 是 cp950
        print(json.dumps(s.collect_local(args.repos, datetime.now(timezone.utc))))
        return 0

    remotes: dict = {}
    orca_store: dict = {}
    server = make_server(args.port, s.run, {}, remotes, orca_store)
    orca = sc.OrcaPoller(s.run, orca_store)
    orca.start()
    hc = sc.HcPoller(s.run, orca_store)
    hc.start()
    poller = RemotePoller(remote_run, remotes, detail_run=s.run)
    poller.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(url, flush=True)  # 背景執行時要立刻看得到網址
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        poller.stop()
        orca.stop()
        hc.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
