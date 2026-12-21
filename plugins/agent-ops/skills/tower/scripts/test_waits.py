import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import waits as w
from waits import T

NOW = datetime(2026, 12, 21, 18, 30, tzinfo=timezone.utc)
CID = "demo--ci"


class WaitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        card = T.blank_card(CID, "/test", "CI", NOW)
        card["holder"] = {"sid": "owner"}
        T.save_card(self.root, card)
        self.plan = w.Plan("night-1", CID, "owner", T.iso(NOW), T.iso(NOW + timedelta(hours=1)),
                           ["full", "reports"], "核對報告")

    def start(self):
        w.register(self.root, self.plan, NOW)
        self.assertEqual(T.load_card(self.root, CID)["holder"]["sid"], "owner")
        w.tick(self.root, NOW)
        self.assertIsNone(T.load_card(self.root, CID)["holder"])

    def row(self):
        return w.load(self.root)["jobs"]["night-1"]

    def evidence(self, **changes):
        data = dict(key="night-1", run="123", started=T.iso(NOW), checks={"full": True, "reports": True})
        data.update(changes)
        path = self.root / "evidence/night-1.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_no_ack_keeps_card(self):
        w.register(self.root, self.plan, NOW)
        w.tick(self.root, NOW + timedelta(minutes=1))
        self.assertEqual(self.row()["phase"], "rejected")
        self.assertEqual(T.load_card(self.root, CID)["holder"]["sid"], "owner")

    def test_publish_cannot_replace_or_use_later_run(self):
        self.start()
        data = dict(key="night-1", run="r1", checks={"full": True, "reports": True}, started=T.iso(NOW))
        later = NOW + timedelta(days=1)
        for change in [dict(checks={}), dict(checks={"full": True}), dict(started=T.iso(later))]:
            with self.assertRaises(ValueError):
                w.publish(self.root, {**data, **change}, later)
        w.publish(self.root, data, later)
        w.publish(self.root, data, later)
        with self.assertRaises(ValueError):
            w.publish(self.root, {**data, "run": "r2"}, later)
        w.tick(self.root, NOW + timedelta(minutes=1))
        self.assertEqual(self.row()["phase"], "passed")

    def test_timeout_rejects_even_if_an_old_tick_resumes(self):
        w.register(self.root, self.plan, NOW)
        self.assertFalse(w.confirm(self.root, self.plan.key, NOW + w.ACK))
        w.tick(self.root, NOW)
        self.assertEqual(self.row()["phase"], "rejected")
        self.assertEqual(T.load_card(self.root, CID)["holder"]["sid"], "owner")

    def test_timeout_recovers_interrupted_release_only_with_marker(self):
        w.register(self.root, self.plan, NOW)
        with patch.object(w, "finish_accept", side_effect=OSError):
            w.tick(self.root, NOW)
        self.assertTrue(w.confirm(self.root, self.plan.key, NOW + w.ACK))
        self.assertEqual(self.row()["phase"], "watching")

    def test_rejection_expires(self):
        w.register(self.root, self.plan, NOW)
        w.tick(self.root, NOW + w.ACK)
        self.assertFalse(w.snapshot(self.root, NOW + timedelta(days=2), []))

    @patch.object(w, "wake")
    def test_slow_wake_does_not_release_later_registration(self, wake):
        self.start()
        self.evidence(checks={"reports": False})
        other = "demo--other"
        card = T.blank_card(other, "/test", "Other", NOW)
        card["holder"] = {"sid": "owner"}
        T.save_card(self.root, card)
        self.plan.key, self.plan.card = "other", other
        w.register(self.root, self.plan, NOW)
        clock = [NOW]

        def slow(*args):
            clock[0] += timedelta(seconds=90)
            rows = w.snapshot(self.root, clock[0], [])
            self.assertNotEqual(rows[0]["detail"], "服務心跳逾時")
            return {"action": "limit", "reason": "cooldown"}

        wake.side_effect = slow
        with patch.object(T, "now_utc", side_effect=lambda: clock[0]):
            w.tick(self.root)
        self.assertEqual(w.load(self.root)["jobs"]["other"]["phase"], "rejected")
        self.assertEqual(T.load_card(self.root, other)["holder"]["sid"], "owner")

    @patch.object(w, "wake", return_value={})
    def test_only_matching_failed_reservation_can_retry(self, wake):
        self.start()
        self.evidence(checks={"reports": False})
        w.tick(self.root, NOW)
        attempt = self.row()["attempt"]
        for wid, key, token in [("1", "other", attempt), ("2", self.plan.key, "old")]:
            T.ledger_append(self.root, dict(action="wake", to=CID, wid=wid, wait_key=key, attempt=token), now=NOW)
            T.ledger_append(self.root, dict(action="spawned", wid=wid, pane="t9", mux="hc"), now=NOW)
        with patch.object(w, "alive", return_value=False):
            w.tick(self.root, NOW + w.RETRY)
        self.assertEqual(wake.call_count, 1)
        T.ledger_append(self.root, dict(action="wake", to=CID, wid="3", wait_key=self.plan.key,
                                        attempt=attempt), now=NOW)
        w.tick(self.root, NOW + 2 * w.RETRY)
        self.assertEqual(wake.call_count, 1)
        T.ledger_append(self.root, dict(action="wake_failed", wid="3"), now=NOW)
        w.tick(self.root, NOW + 3 * w.RETRY)
        self.assertEqual(wake.call_count, 2)

    def test_wrong_owner(self):
        self.plan.sid = "someone"
        with self.assertRaises(ValueError):
            w.register(self.root, self.plan, NOW)

    def test_incomplete_or_stale_is_not_success(self):
        self.start()
        for change in [dict(checks={}), dict(checks={"full": True}), dict(checks={"full": 1, "reports": True}),
                       dict(key="another"), dict(started=T.iso(NOW-timedelta(days=1))), dict(run=None)]:
            self.evidence(**change)
            w.tick(self.root, NOW + timedelta(minutes=2))
            self.assertEqual(self.row()["phase"], "watching")
        self.evidence()
        w.tick(self.root, NOW + timedelta(hours=2))
        self.assertEqual(self.row()["phase"], "passed")

    @patch.object(w, "wake", return_value={"action": "wake", "pane": "t5", "prompt_sent": True})
    def test_failure_and_restart(self, wake):
        self.start()
        self.evidence(checks={"reports": False})
        w.tick(self.root, NOW + timedelta(minutes=1))
        w.tick(self.root, NOW + timedelta(minutes=5))
        self.assertEqual(wake.call_count, 1)
        self.assertEqual(T.inbox_count(T.load_card(self.root, CID)["body"]), 1)

    @patch.object(w, "wake", return_value={"action": "limit", "reason": "cooldown"})
    def test_timeout_retry_does_not_duplicate(self, wake):
        self.start()
        w.tick(self.root, NOW + timedelta(minutes=59))
        wake.assert_not_called()
        for minutes in (60, 70):
            w.tick(self.root, NOW + timedelta(minutes=minutes))
        self.assertEqual(wake.call_count, 2)
        self.assertEqual(T.inbox_count(T.load_card(self.root, CID)["body"]), 1)
        self.assertFalse(w.load(self.root)["outbox"])

    @patch.object(w, "wake", return_value={"action": "wake", "pane": "t9", "prompt_sent": True})
    @patch.object(w, "alive")
    def test_only_confirmed_exit_allows_retry(self, alive, wake):
        self.start()
        self.evidence(checks={"full": False})
        w.tick(self.root, NOW + timedelta(minutes=1))
        T.ledger_append(self.root, dict(action="wake", to=CID, wid="1", wait_key=self.plan.key,
                                       attempt=self.row()["attempt"]), now=NOW)
        T.ledger_append(self.root, dict(action="spawned", wid="1", pane="t9", mux="hc"), now=NOW)
        for minute, status, count in [(5, True, 1), (10, None, 1), (15, False, 2)]:
            alive.return_value = status
            w.tick(self.root, NOW + timedelta(minutes=minute))
            self.assertEqual(wake.call_count, count)

    @patch.object(w.notify, "send")
    def test_digest_0900_once_and_retry(self, send):
        self.start()
        self.evidence()
        morning = NOW + timedelta(hours=6, minutes=30)
        w.tick(self.root, morning - timedelta(seconds=1))
        send.assert_not_called()
        send.side_effect = OSError("offline")
        w.tick(self.root, morning)
        errors = []
        rows = w.snapshot(self.root, morning, errors)
        self.assertTrue(errors)
        self.assertFalse(rows[0]["active"])
        send.side_effect = None
        w.tick(self.root, morning + timedelta(minutes=5))
        w.tick(self.root, morning + timedelta(days=1))
        self.assertEqual(send.call_count, 2)
        self.assertEqual(send.call_args.args[0]["channel"], "mail")
        self.assertFalse(w.load(self.root)["outbox"])

    @patch.object(w.notify, "send")
    @patch.object(w, "wake", return_value={"action": "limit", "reason": "cooldown"})
    def test_only_urgent_decision_sends_both(self, wake, send):
        self.start()
        w.tick(self.root, NOW + timedelta(hours=1))
        card = T.load_card(self.root, CID)
        card.update(status="active", holder={"sid": "helper"})
        T.save_card(self.root, card)
        now = NOW + timedelta(hours=2)
        with self.assertRaises(ValueError):
            w.report(self.root, "night-1", "owner", "ok", now)
        w.report(self.root, "night-1", "helper", "一般裁決", now, True)
        w.tick(self.root, now)
        send.assert_not_called()
        for _ in range(2):
            w.report(self.root, "night-1", "helper", "需授權以免誤期", now, True, True)
            w.tick(self.root, now)
        self.assertEqual([c.args[0]["channel"] for c in send.call_args_list], ["mail", "push"])
        w.report(self.root, "night-1", "helper", "已驗證 run 2", now)
        self.assertEqual(self.row()["phase"], "resolved")

    def test_service_disconnected_and_race(self):
        w.register(self.root, self.plan, NOW)
        card = T.load_card(self.root, CID)
        card["holder"] = {"sid": "other"}
        T.save_card(self.root, card)
        w.tick(self.root, NOW)
        self.assertEqual(self.row()["phase"], "rejected")
        self.assertEqual(T.load_card(self.root, CID)["holder"]["sid"], "other")

    def test_distinct_urgent_messages_stay_queued(self):
        db = w.load(self.root)
        job = dict(key="k", card=CID)
        for reason in ["first", "second", "second"]:
            w.notify.urgent(db, job, reason)
        self.assertEqual(len(db["outbox"]), 4)
        self.assertEqual({m["body"] for m in db["outbox"].values()}, {CID + " · first", CID + " · second"})

    def test_static_notify_endpoints(self):
        config = dict(TOWER_SMTP_HOST="example.invalid", TOWER_MAIL_FROM="from@example.com",
                      TOWER_MAIL_TO="to@example.com", TOWER_PUSH_URL="https://example.invalid")
        with patch.dict(w.notify.os.environ, config), patch.object(
                w.notify.smtplib, "SMTP_SSL") as smtp, patch.object(w.notify.request, "build_opener") as opener:
            client = smtp.return_value.__enter__.return_value
            client.send_message.return_value = {}
            w.notify.send(dict(channel="mail", subject="摘要", body="結果"))
            self.assertEqual(client.send_message.call_args.args[0]["Subject"], "摘要")
            sender = opener.return_value.open
            sender.return_value.__enter__.return_value.status = 204
            w.notify.send(dict(channel="push", subject="急件", body="裁決"))
            self.assertEqual(json.loads(sender.call_args.args[0].data)["message"], "裁決")


if __name__ == "__main__":
    unittest.main()
