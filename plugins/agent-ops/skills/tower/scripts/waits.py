"""等外部。卡與等待共用 team 鎖，網路與派工只在鎖外執行。"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json
import secrets
from pathlib import Path
import subprocess
import sys
import time

TEAM = Path(__file__).resolve().parents[2] / "team/scripts"
sys.path.insert(0, str(TEAM))
import teamlib as T  # noqa: E402
import wait_notify as notify  # noqa: E402

POLL = timedelta(seconds=15)
ACK = timedelta(seconds=45)
RETRY = timedelta(minutes=2)
WAKE_TIMEOUT = 240
FINAL = {"passed", "resolved", "rejected"}
LABELS = dict(pending="等待接管", rejected="接管失敗", watching="監看中", passed="驗證通過",
              queued="待派工", dispatch="核對派工", agent="Agent 處理中", unknown="接手待確認",
              decision="待裁決", resolved="已處理")


@dataclass
class Plan:
    key: str
    card: str
    sid: str
    start: str
    deadline: str
    checks: list[str]
    action: str


def instant(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("時間需要時區")
    return dt


def load(root):
    try:
        db = json.loads((root / "waits.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return dict(jobs={}, events=[], outbox={}, heartbeat=None)
    if not (isinstance(db["jobs"], dict) and isinstance(db["events"], list)
            and isinstance(db["outbox"], dict) and "heartbeat" in db):
        raise ValueError("等待資料格式錯誤")
    return db


def save(root, db):
    T._atomic_write(root / "waits.json", json.dumps(db, ensure_ascii=False))


def change(db, job, now, phase, detail):
    entry = f"{job['card']} / {job['key']} · {LABELS[phase]} · {detail}"
    if (job.get("phase"), job.get("detail")) != (phase, detail):
        db["events"].append([T.iso(now), entry])
    job.update(phase=phase, detail=detail, updated=T.iso(now))
    job["next"] = None if phase in FINAL else T.iso(now + RETRY)


def register(root: Path, plan: Plan, now: datetime):
    if not T.SLUG_RE.fullmatch(plan.key) or not plan.sid or not plan.checks or not all(
            T.SLUG_RE.fullmatch(c) for c in plan.checks) or len(set(plan.checks)) != len(plan.checks):
        raise ValueError("需要唯一識別碼及不重複的檢查項目")
    if not plan.action.strip() or len(plan.action.splitlines()) != 1:
        raise ValueError("後續動作限一行")
    start, end = instant(plan.start), instant(plan.deadline)
    if end <= max(start, now):
        raise ValueError("最晚接手時間必須晚於開始及現在")
    with T.Lock(root):
        db = load(root)
        card = T.load_card(root, plan.card)
        if not owned(card, plan.sid):
            raise ValueError("只有持卡者能登記")
        if plan.key in db["jobs"] or any(j["card"] == plan.card and j["phase"] not in FINAL
                                         for j in db["jobs"].values()):
            raise ValueError("等待代號重複或這張卡已登記")
        job = db["jobs"][plan.key] = asdict(plan)
        job.update(created=T.iso(now), owner=T.holder_label(card["holder"]))
        change(db, job, now, "pending", "尚未釋放工作卡")
        job["next"] = T.iso(now + ACK)
        save(root, db)


def owned(card, sid):
    return card["status"] in ("active", "blocked") and (card.get("holder") or {}).get("sid") == sid


def accept(root, db, job, now):
    card = T.load_card(root, job["card"])
    if now >= instant(job["created"]) + ACK or not owned(card, job["sid"]):
        change(db, job, now, "rejected", "逾時或持卡者已變更，未釋放")
        return
    # 先持久化承諾。中斷後以卡上記號辨識已釋放的狀況。
    job["accepted"] = T.iso(now)
    save(root, db)
    marker = f"[wait:{job['key']}]"
    card["body"] = T.section_set(card["body"], "進度", f"{marker} 塔台監看至 {job['deadline']}",
                                 append=True, now=now)
    card.update(previous=card["holder"], holder=None, status="vacant", blocked_reason="",
                updated=T.iso(now), lease_until="")
    T.save_card(root, card)
    finish_accept(root, db, job, now)


def finish_accept(root, db, job, now):
    T.held_remove(root, job["sid"], job["card"])
    T.rebuild_roster(root)
    job["owner"] = "塔台服務"
    change(db, job, now, "watching", "等待驗證結果")
    job["next"] = T.iso(max(now, instant(job["start"])))


def confirm(root, key, now):
    """登記端逾時時與服務序列化，避免回報失敗後才放卡。"""
    with T.Lock(root):
        db = load(root)
        job = db["jobs"][key]
        if job["phase"] == "pending":
            if released(root, job):
                finish_accept(root, db, job, now)
            else:
                change(db, job, now, "rejected", "登記端逾時，未釋放")
            save(root, db)
        return job["phase"] != "rejected"


def released(root, job):
    return job.get("accepted") and f"[wait:{job['key']}]" in T.load_card(root, job["card"])["body"]


def validate_evidence(data, job, now):
    if data["key"] != job["key"] or not isinstance(data["run"], str) or not data["run"].strip():
        raise ValueError("批次或 run 不符")
    if not instant(job["start"]) <= instant(data["started"]) <= min(now, instant(job["deadline"])):
        raise ValueError("不是預定時段的執行紀錄")
    checks = data["checks"]
    if not isinstance(checks, dict) or not checks or not all(type(v) is bool for v in checks.values()):
        raise ValueError("檢查結果需為非空的布林值映射")
    return checks


def publish(root, data, now):
    with T.Lock(root):
        job = load(root)["jobs"][data["key"]]
        checks = validate_evidence(data, job, now)
        if job["phase"] not in ("pending", "watching") or set(checks) != set(job["checks"]):
            raise ValueError("等待已結束或項目不符")
        path = root / "evidence" / (job["key"] + ".json")
        if path.exists() and json.loads(path.read_text(encoding="utf-8")) != data:
            raise ValueError("不可覆蓋另一份結果")
        T._atomic_write(path, json.dumps(data))


def check(root, job, now):
    """只接受指定批次、指定時段、完整的布林通過證據。"""
    path = root / "evidence" / (job["key"] + ".json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        checks = validate_evidence(data, job, now)
        failed = [c for c in job["checks"] if checks.get(c) is False]
        if failed:
            return False, "未通過 " + ", ".join(failed)
        if all(checks.get(c) is True for c in job["checks"]):
            return True, "run " + data["run"]
        return None, "檢查項目尚未全數通過"
    except FileNotFoundError:
        return None, "等待驗證結果"
    except (ValueError, TypeError, KeyError, OSError):
        return None, "證據格式、時間或批次不符"


def wake(root, job):
    result = subprocess.run([sys.executable, str(TEAM / "team.py"), "wake", job["card"],
                             "--wait-key", job["key"], "--attempt", job["attempt"]], cwd=root, timeout=WAKE_TIMEOUT,
                            capture_output=True, text=True, encoding="utf-8")
    data = json.loads(result.stdout)
    if result.returncode or not isinstance(data, dict):
        raise RuntimeError("喚醒未確認")
    return data


def alive(pane, mux):
    if not pane or mux != "hc":
        return None
    # 只接受成功列出的本機清單；無法連線、空清單都不能證明已退出。
    try:
        r = subprocess.run(["hc", "ls", "--json"], capture_output=True, text=True,
                           encoding="utf-8", timeout=5, check=True)
        rows = json.loads(r.stdout)["terminals"]
        if not rows or not all(row.get("address") and row.get("state") in ("live", "exited") for row in rows):
            return None
        return any(row["address"] == pane and row["state"] == "live" for row in rows)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        return None


def reconcile(root, db, job, now):
    card = T.load_card(root, job["card"])
    held = card["holder"]
    marker = f"[wait-task:{job['key']}]"
    inbox = T.section_get(card["body"], "收件匣")
    if not any(marker in line and T.INBOX_OPEN.match(line) for line in inbox.splitlines()):
        change(db, job, now, "unknown", "缺少處理回報，暫停重派")
        return
    if held and (card["status"] != "active" or not held.get("pane") or T.effective_state(card, now) == "active"
                 or alive(held["pane"], held.get("mux")) is not False):
        job["owner"] = T.holder_label(held)
        change(db, job, now, "agent", "卡片已認領，等候回報")
        return
    if held:
        T.held_remove(root, held["sid"], card["id"])
        card.update(previous=held, holder=None, status="vacant", lease_until="", updated=T.iso(now))
        T.save_card(root, card)
        T.rebuild_roster(root)
        job["phase"] = "queued"
    if card["status"] != "vacant":
        change(db, job, now, "unknown", "卡片非空缺，待核對")
        return
    rows = T.ledger_read(root, instant(job["created"]))
    reservations = [r for r in rows if r.get("action") == "wake" and r.get("to") == job["card"]
                    and job.get("attempt") and r.get("attempt") == job["attempt"]
                    and r.get("wait_key") == job["key"]]
    if reservations:
        last = reservations[-1]
        spawn = next((r for r in reversed(rows) if r.get("action") == "spawned"
                      and r.get("wid") == last["wid"]), None)
        if spawn:
            job["owner"] = spawn["pane"]
            running = alive(spawn["pane"], spawn["mux"])
            if running is not False:
                change(db, job, now, "agent" if running else "unknown",
                       "原終端仍在" if running else "無法確認原終端已退出")
                return
        elif not any(r.get("action") == "wake_failed" and r.get("wid") == last["wid"] for r in rows):
            change(db, job, now, "unknown", "有派工預約但缺少終端紀錄，暫停重派")
            return
    elif job["phase"] not in ("queued", "dispatch"):
        change(db, job, now, "unknown", "派工結果不明，暫停重派")
        return
    job["owner"] = "塔台服務"
    job["attempt"] = secrets.token_hex(12)
    change(db, job, now, "dispatch", "核對派工")
    return True


def advance(root, db, job, now):
    phase = job["phase"]
    if phase in FINAL or phase == "decision":
        return
    if phase == "pending":
        if released(root, job):
            finish_accept(root, db, job, now)
        else:
            accept(root, db, job, now)
        phase = job["phase"]
        if phase == "rejected":
            return
    if phase == "watching":
        if now < instant(job["start"]):
            return
        passed, note = check(root, job, now)
        if passed:
            change(db, job, now, "passed", note)
            return
        deadline = instant(job["deadline"])
        if passed is None and now < deadline:
            change(db, job, now, "watching", note)
            job["next"] = T.iso(min(now + POLL, deadline))
            return
        reason = note if passed is False else "逾時，" + note
        card = T.load_card(root, job["card"])
        marker = f"[wait-task:{job['key']}]"
        if marker not in card["body"]:
            if card["status"] == "done":
                raise ValueError("已結案的卡不能交辦")
            msg = (f"- [ ] {marker} {reason}。{job['action']}。完成後用 "
                   f'python "{Path(__file__).resolve()}" resolve {job["key"]} --result "處理證據" 再釋放卡；'
                   "需人裁決改用 decide，僅等到台灣 09:00 會誤期或擴大損失才加 --urgent。")
            card["body"] = T.section_set(card["body"], "收件匣", msg, append=True, now=now)
            card["updated"] = T.iso(now)
            T.save_card(root, card)
            T.rebuild_roster(root)
        job["reason"] = reason
        change(db, job, now, "queued", reason)
    elif now < instant(job["next"]):
        return
    return reconcile(root, db, job, now)


def report(root, key, sid, result, now, decision=False, urgent=False):
    if not result.strip() or len(result.splitlines()) != 1 or (urgent and not decision):
        raise ValueError("需要一行結果，只有裁決事項可標為緊急")
    with T.Lock(root):
        db = load(root)
        job = db["jobs"][key]
        if job["phase"] not in {"queued", "agent", "dispatch", "unknown", "decision"}:
            raise ValueError("尚未派工或已完成")
        card = T.load_card(root, job["card"])
        if not owned(card, sid):
            raise ValueError("只有持卡者能回報")
        job["owner"] = T.holder_label(card["holder"])
        change(db, job, now, "decision" if decision else "resolved", result)
        job["next"] = None
        if urgent:
            notify.urgent(db, job, result)
        save(root, db)


def tick(root, now=None):
    clock = T.now_utc if now is None else lambda fixed=now: fixed
    with T.Lock(root):
        db = load(root)
        db["heartbeat"] = T.iso(clock())
        keys = [k for k, j in db["jobs"].items() if j["phase"] not in FINAL]
        save(root, db)
    for key in keys:
        with T.Lock(root):
            db = load(root)
            job = db["jobs"][key]
            now = clock()
            db["heartbeat"] = T.iso(now)
            try:
                dispatch = advance(root, db, job, now)
                job.pop("error", None)
            except (T.TeamError, OSError, ValueError, KeyError, TypeError) as exc:
                job["error"] = str(exc)
                dispatch = False
            save(root, db)
        if dispatch:
            try:
                response = wake(root, job)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                response = {}
            with T.Lock(root):
                db = load(root)
                job = db["jobs"][key]
                if job["phase"] != "dispatch":
                    continue
                now = clock()
                db["heartbeat"] = T.iso(now)
                if response.get("action") in ("limit", "untrusted"):
                    change(db, job, now, "queued", response["reason"])
                elif response.get("prompt_sent") and response.get("pane"):
                    job["owner"] = response["pane"]
                    change(db, job, now, "agent", "等待 Agent 回報")
                else:
                    change(db, job, now, "unknown", "喚醒未確認，暫停重派")
                save(root, db)
    with T.Lock(root):
        db = load(root)
        now = clock()
        db["heartbeat"] = T.iso(now)
        notify.digest(db, now)
        save(root, db)
        pending = list(db["outbox"].items())
    for ident, message in pending:
        if message.get("retry") and now < instant(message["retry"]):
            continue
        try:
            notify.send(message)
        except Exception as exc:  # 不記錄含憑證的 URL、SMTP 回應或郵件
            message.update(error=type(exc).__name__, retry=T.iso(now + timedelta(minutes=5)))
        else:
            message = None
        with T.Lock(root):
            db = load(root)
            if message is None:
                del db["outbox"][ident]
            else:
                db["outbox"][ident] = message
            save(root, db)


def snapshot(root, now, errors):
    db = load(root)
    if db["outbox"]:
        errors.append(f"等外部：{len(db['outbox'])} 則通知尚未送達")
    window = ACK
    if any(j["phase"] == "dispatch" for j in db["jobs"].values()):
        window += timedelta(seconds=WAKE_TIMEOUT)
    stale = not db["heartbeat"] or now - instant(db["heartbeat"]) > window
    rows = []
    for j in db["jobs"].values():
        phase = j["phase"]
        if phase in FINAL and now - instant(j["updated"]) > timedelta(days=1):
            continue
        fault = j.get("error")
        if phase == "pending" and now >= instant(j["created"]) + ACK:
            phase = "rejected"
        elif stale and phase not in FINAL:
            fault = "服務心跳逾時"
        rows.append(dict(card=j["card"], key=j["key"], status=LABELS[phase], owner=j["owner"],
                         checks=", ".join(j["checks"]), action=j["action"], next=j["next"],
                         deadline=j["deadline"], detail=fault or j["detail"], reason=j.get("reason", ""),
                         active=phase not in ("passed", "resolved"),
                         alert=bool(fault or phase in ("queued", "unknown", "decision", "rejected", "agent"))))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve")
    sub.add_parser("list")
    sub.add_parser("publish", help="從 stdin 接受一份完整驗證 JSON")
    for cmd in ("register", "resolve", "decide"):
        a = sub.add_parser(cmd)
        a.add_argument("key")
        a.add_argument("--sid")
        if cmd == "register":
            for field in ("card", "start", "deadline", "action"):
                a.add_argument("--" + field, required=True)
            a.add_argument("--checks", nargs="+", required=True)
        else:
            a.add_argument("--result", required=True)
            if cmd == "decide":
                a.add_argument("--urgent", action="store_true", help="須人介入且等到下次彙整會誤期或擴大損失")
    args = p.parse_args()
    root = T.state_dir()
    if args.cmd == "serve":
        with T.Lock(root / "wait-service", timeout=0):
            while True:
                try:
                    tick(root)
                except (T.TeamError, OSError, ValueError, KeyError, TypeError) as exc:
                    print(f"等待服務本輪失敗，稍後重試：{exc}", file=sys.stderr, flush=True)
                time.sleep(POLL.total_seconds())
    if args.cmd == "publish":
        publish(root, json.loads(sys.stdin.buffer.read().decode("utf-8")), T.now_utc())
        return
    if args.cmd == "list":
        errors = []
        rows = snapshot(root, T.now_utc(), errors)
        print(json.dumps(dict(waits=rows, errors=errors), ensure_ascii=False))
        return
    sid = T.me(sid=args.sid)["sid"]
    if args.cmd == "register":
        plan = Plan(args.key, args.card, sid, args.start, args.deadline, args.checks, args.action)
        register(root, plan, T.now_utc())
        for _ in range(46):
            job = load(root)["jobs"][args.key]
            if job["phase"] == "rejected":
                break
            if job["phase"] != "pending":
                print("已接管並釋放工作卡", args.key)
                return
            time.sleep(1)
        if not confirm(root, args.key, T.now_utc()):
            raise SystemExit("未確認接管，請保留工作卡並核對 waits.py list")
        print("已接管並釋放工作卡", args.key)
        return
    report(root, args.key, sid, args.result, T.now_utc(), args.cmd == "decide", getattr(args, "urgent", False))


if __name__ == "__main__":
    try:
        main()
    except (T.TeamError, OSError, ValueError, KeyError) as exc:
        raise SystemExit(str(exc))
