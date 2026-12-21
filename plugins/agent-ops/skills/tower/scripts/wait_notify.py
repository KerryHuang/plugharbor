"""台灣時間每日摘要及緊急通知。傳送端只從服務程序的環境取得設定。"""
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import json
import os
import smtplib
import ssl
from urllib import request

TAIPEI = timezone(timedelta(hours=8))


def digest(db, now):
    local = now.astimezone(TAIPEI)
    cutoff = local.replace(hour=9, minute=0, second=0, microsecond=0)
    if local < cutoff:
        cutoff -= timedelta(days=1)
    day = cutoff.date().isoformat()
    if day == db.get("digest"):
        return
    due = [e for e in db["events"] if datetime.fromisoformat(e[0]) <= cutoff]
    db["events"] = [e for e in db["events"] if datetime.fromisoformat(e[0]) > cutoff]
    db["digest"] = day
    if due:
        lines = [datetime.fromisoformat(ts).astimezone(TAIPEI).strftime("%m/%d %H:%M ") + text
                 for ts, text in due]
        db["outbox"][day] = dict(channel="mail", subject=f"塔台等外部 · {day}", body="\n".join(lines))


def urgent(db, job, reason):
    if job.get("urgent") == reason:
        return
    job["urgent"] = reason
    job["urgent_seq"] = job.get("urgent_seq", 0) + 1
    for channel in ("mail", "push"):
        db["outbox"][f"{job['key']}/{job['urgent_seq']}/{channel}"] = dict(
            channel=channel, subject="塔台 · 緊急裁決", body=f"{job['card']} · {reason}")


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def send(message):
    env = os.environ
    if message["channel"] == "push":
        url = env["TOWER_PUSH_URL"]
        if not url.startswith("https://"):
            raise ValueError("推播只允許 HTTPS")
        data = json.dumps({"title": message["subject"], "message": message["body"]}).encode()
        req = request.Request(url, data, {"Content-Type": "application/json"})
        if env.get("TOWER_PUSH_TOKEN"):
            req.add_header("Authorization", "Bearer " + env["TOWER_PUSH_TOKEN"])
        with request.build_opener(NoRedirect).open(req, timeout=10) as response:
            if not 200 <= response.status < 300:
                raise OSError("推播失敗")
        return
    msg = EmailMessage()
    msg["From"], msg["To"] = env["TOWER_MAIL_FROM"], env["TOWER_MAIL_TO"]
    msg["Subject"] = message["subject"]
    msg.set_content(message["body"])
    with smtplib.SMTP_SSL(env["TOWER_SMTP_HOST"], int(env.get("TOWER_SMTP_PORT", "465")),
                          timeout=10, context=ssl.create_default_context()) as client:
        if env.get("TOWER_SMTP_USER"):
            client.login(env["TOWER_SMTP_USER"], env["TOWER_SMTP_PASSWORD"])
        if client.send_message(msg):
            raise OSError("有收件者未接受")
