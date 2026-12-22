#!/usr/bin/env python3
"""塔台看板：本機網頁 server（讀狀態＋token 保護的動作端點）、快照指令與遠端輪詢（只用標準庫）。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from functools import partial
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import ntpath
import os
from pathlib import Path
import posixpath
import re
import secrets
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser

import board_merge as m
import board_schedules as sc
import board_sources as s

REMOTE_BOARD = ".claude/plugins/marketplaces/plugharbor/plugins/agent-ops/skills/tower/scripts/board.py"
REMOTE_INTERVAL_S = 30
REMOTE_TOWER = REMOTE_BOARD.rsplit("/", 1)[0] + "/tower.py"
PAGE = Path(__file__).resolve().with_name("board.html")
TOWER = Path(__file__).resolve().with_name("tower.py")
TOKEN_PLACEHOLDER = "__TOWER_TOKEN__"
MAX_BODY = 65536
SINGLE_HEADERS = ("Host", "Origin", "X-Tower-Token", "Content-Length")  # 重複就是歧義，一律拒絕
TERMINAL_RE = re.compile(r"^(?:(?!\.{1,2}/)[A-Za-z0-9._-]{1,64}/)?t[0-9a-z]{1,8}$")
MACHINE_RE = re.compile(r"^(?!\.{1,2}$)[A-Za-z0-9._-]{1,64}$")
KEY_WHITELIST = frozenset([*"0123456789", "up", "down", "enter", "esc", "tab"])
SCREEN_LINES = 30
# hc exec 要連到對方機器再起 python，預設的 10 秒不夠
remote_run = partial(s.run, timeout=60)
# 多個請求共用 detail 快取與 remotes，整輪組裝一次只放一個
_STATE_LOCK = threading.RLock()  # 也包住 /api/state 的發布，state() 內再取一次要可重入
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


def _first_line(*texts: str) -> str:
    for text in texts:
        for line in (text or "").splitlines():
            if line.strip():
                return line.strip()
    return ""


def pack_screen(text: str) -> list[str]:
    """行尾去空白、連續空行壓成一行，取最後 SCREEN_LINES 行。"""
    lines: list[str] = []
    for line in text.splitlines():
        line = line.rstrip()
        if line or (lines and lines[-1]):
            lines.append(line)
    return lines[-SCREEN_LINES:]


class BadRequest(Exception):
    pass


def _terminal_ok(addr: str) -> bool:
    """regex 之外，整串（含 `機器/` 前綴）不得以 `-` 開頭，免得被 hc 當成選項。"""
    return bool(TERMINAL_RE.fullmatch(addr)) and not addr.startswith("-")


def _terminal(body: dict) -> str:
    addr = body.get("terminal")
    if not isinstance(addr, str) or not _terminal_ok(addr):
        raise BadRequest("終端位址格式不符")
    return addr


def _release_one(run: s.Runner, machine: str | None, repo: str, fid: str) -> tuple[int, str, str]:
    if machine is None:
        return run([sys.executable, str(TOWER), "release-lost", "--repo", repo, "--id", fid])
    result = (127, "", "")
    for python in ("python", "python3"):  # 只有找不到直譯器（127／9009）才換 python3
        result = run(["hc", "exec", "--on", machine, "--", python, REMOTE_TOWER,
                      "release-lost", "--repo", repo, "--id", fid])
        if result[0] not in (127, 9009):
            break
    return result


class Handler(BaseHTTPRequestHandler):
    """GET 讀狀態（終端畫面需 token）；POST 動作端點需 token＋Origin；Host 不是本機名稱一律拒絕（擋 DNS rebinding）。"""

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        if ("Transfer-Encoding" in self.headers
                or any(len(self.headers.get_all(name, [])) > 1 for name in SINGLE_HEADERS)):
            self.send_error(400)
            return False
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(403)
            return False
        if self.command not in ("GET", "POST"):
            self.send_error(405)
            return False
        return True

    def end_headers(self) -> None:  # 含 send_error 的錯誤頁：一律不准被嵌入（擋 clickjacking）
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def reply(self, kind: str, data: bytes, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def reply_json(self, status: int, data: dict) -> None:
        self.reply("application/json", json.dumps(data).encode("ascii"), status)

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        path = parts.path
        if path == "/":
            try:
                page = PAGE.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                print(f"board: 讀不到 {PAGE.name}：{exc}", file=sys.stderr)
                self.send_error(500)
                return
            self.reply("text/html", page.replace(TOKEN_PLACEHOLDER, self.server.token).encode("utf-8"))
            return
        if path == "/api/screen":
            if not self.has_token():  # 同源 GET 通常不帶 Origin，只驗 token
                self.send_error(403)
                return
            self.screen(parse_qs(parts.query).get("terminal", [""])[0])
            return
        if path != "/api/state":
            self.send_error(404)
            return
        now = datetime.now(timezone.utc)
        server = self.server
        with _STATE_LOCK:  # 組裝、序列化、發布或清空同一段互斥：較早組好的舊資料不能蓋掉之後的結果
            try:
                data = state(server.run_command, now, server.cache, server.remotes, server.orca_store)
                body = json.dumps(data)
                server.snapshot = data  # 整份換掉、不就地改
            except Exception as exc:  # 最後防線：回得出錯誤訊息，不給空白的 500
                server.snapshot = None  # 沒有最新狀態就沒有授權依據，動作端點一律 409
                body = json.dumps({"schema": 1, "generated_at": now.isoformat(timespec="seconds"),
                                   "herdr": "unavailable", "errors": [f"看板資料組裝失敗：{exc}"],
                                   "machines": [], "cards": [], "view": m.EMPTY_VIEW,
                                   "schedules": EMPTY_SCHEDULES})
        self.reply("application/json", body.encode("ascii"))

    def screen(self, addr: str) -> None:
        if not _terminal_ok(addr):
            self.reply_json(400, {"error": "終端位址格式不符"})
            return
        try:
            code, stdout, stderr = self.server.run_command(["hc", "read", addr, "--json"])
            if code:
                self.reply_json(502, {"error": _first_line(stderr, stdout) or f"hc read 失敗（exit {code}）"})
                return
            text = json.loads(stdout)["text"]
            if not isinstance(text, str):
                raise ValueError("text 不是字串")
        except Exception as exc:
            self.reply_json(502, {"error": f"讀不到終端畫面：{exc}"})
            return
        self.reply_json(200, {"lines": pack_screen(text)})

    def authorized(self) -> bool:
        port = self.server.server_address[1]
        if self.headers.get("Origin") not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return False
        return self.has_token()

    def has_token(self) -> bool:
        sent = (self.headers.get("X-Tower-Token") or "").encode("utf-8")
        return hmac.compare_digest(sent, self.server.token.encode("utf-8"))

    def read_json(self) -> dict:
        length_s = self.headers.get("Content-Length") or ""
        if not (length_s.isascii() and length_s.isdigit()):  # int() 會放行 "5_0"、"+5"，不用
            raise BadRequest("Content-Length 缺少或不合法")
        # 先看位數：新版 Python 的 int() 遇超長數字字串會丟 ValueError
        length = int(length_s) if len(length_s) <= len(str(MAX_BODY)) else MAX_BODY + 1
        if length > MAX_BODY:
            self.close_connection = True  # 超長的不收，回完就斷線
            raise BadRequest("body 過大")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise BadRequest("body 比 Content-Length 短")
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):  # JSONDecodeError、UnicodeDecodeError、巢狀過深
            raise BadRequest("body 不是 JSON") from None
        if not isinstance(body, dict):
            raise BadRequest("body 必須是物件")
        return body

    def do_POST(self) -> None:
        if not self.authorized():  # 先驗身分，才讀 body、才比對路徑
            self.send_error(403)
            return
        path = urlsplit(self.path).path
        handlers = {"/api/send": self.act_send, "/api/keys": self.act_keys, "/api/release": self.act_release}
        handler = handlers.get(path)
        if handler is None:
            self.close_connection = True
            self.reply_json(404, {"error": "未知路徑"})
            return
        try:
            status, data = handler(self.read_json())
        except BadRequest as exc:
            status, data = 400, {"error": str(exc)}
        except Exception as exc:  # runner 例外：回得出訊息，不給空白的 500
            status, data = 502, {"error": f"動作失敗：{exc}"}
        self.reply_json(status, data)

    def snapshot_machines(self) -> list[dict]:
        return (self.server.snapshot or {}).get("machines", [])

    def hc_action(self, addr: str, argv: list[str]) -> tuple[int, dict]:
        if addr not in m.reply_terminals(self.snapshot_machines()):
            return 409, {"error": "這個終端目前不能回覆（看板上沒有跑 AI app 的這個終端）"}
        code, stdout, stderr = self.server.run_command(argv)
        if code:
            return 502, {"error": _first_line(stderr, stdout) or f"hc 失敗（exit {code}）"}
        return 200, {"ok": True}

    def act_send(self, body: dict) -> tuple[int, dict]:
        addr, text = _terminal(body), body.get("text")
        if not isinstance(text, str) or not 1 <= len(text) <= 4000 or "\x00" in text:
            raise BadRequest("text 需 1～4000 字且不含 NUL")
        return self.hc_action(addr, ["hc", "send", addr, "--", text])

    def act_keys(self, body: dict) -> tuple[int, dict]:
        addr, keys = _terminal(body), body.get("keys")
        if (not isinstance(keys, list) or not 1 <= len(keys) <= 10
                or not all(isinstance(k, str) and k in KEY_WHITELIST for k in keys)):
            raise BadRequest("keys 需 1～10 個白名單按鍵")
        return self.hc_action(addr, ["hc", "keys", addr, *keys])

    def act_release(self, body: dict) -> tuple[int, dict]:
        machine, repo, ids = body.get("machine"), body.get("repo"), body.get("ids")
        if machine is not None and not (isinstance(machine, str) and MACHINE_RE.fullmatch(machine)
                                        and not machine.startswith("-")):
            raise BadRequest("機器名稱格式不符")
        if (not isinstance(repo, str) or not repo or len(repo) > 4096 or "\x00" in repo
                or repo.startswith("-")
                or not (posixpath.isabs(repo) or ntpath.isabs(repo))):  # 遠端可能是 Windows 路徑
            raise BadRequest("repo 不合法（需絕對路徑）")
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 200
                or not all(isinstance(i, str) and s.tower.ID_RE.fullmatch(i) for i in ids)):
            raise BadRequest("ids 需 1～200 個航班編號")
        if self.server.snapshot is None:
            return 409, {"error": "看板沒有最新狀態，暫時不能收掉"}
        if (machine, repo) not in m.flight_sources(self.snapshot_machines()):
            raise BadRequest("看板上沒有這個機器與 repo 的航班")
        released, refused = [], []
        with self.server.release_lock:  # 一次只收一批，避免同時刪檔與寫事件互踩
            for fid in ids:
                code, _, stderr = _release_one(self.server.release_command, machine, repo, fid)
                if code == 0:
                    released.append(fid)
                elif code in (1, 3):
                    refused.append({"id": fid, "reason": _first_line(stderr) or f"exit {code}"})
                else:
                    refused.append({"id": fid, "reason": f"exit {code}"})
        return 200, {"released": released, "refused": refused}

    def log_message(self, *args) -> None:
        pass  # 網頁每 3 秒輪詢，不洗版


def make_server(port: int, run: s.Runner, cache: dict, remotes: dict,
                orca_store: dict | None = None, release_run: s.Runner | None = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.run_command, server.cache, server.remotes = run, cache, remotes
    server.orca_store = orca_store
    server.snapshot = None  # 最近一次 /api/state 的內容；送字與收掉端點據此核對目標
    server.release_command = release_run or run  # 遠端 hc exec 比本機慢，正式啟動時換成長逾時的 runner
    server.token = secrets.token_urlsafe(24)
    server.release_lock = threading.Lock()
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="塔台看板（只聽 127.0.0.1；動作端點需 token）")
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
    server = make_server(args.port, s.run, {}, remotes, orca_store, release_run=remote_run)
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
