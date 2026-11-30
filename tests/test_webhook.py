"""cloud/webhook.py: the push to the DISCOM's system survives a down receiver, a restart and a repeat, in order.
Real leo_test database, a real HTTP receiver."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from cloud import webhook
from tests.conftest import open_leo_test


@pytest.fixture
def conn():
    c, _ = open_leo_test()
    with c.cursor() as cur:
        cur.execute("DELETE FROM webhook_delivery")
    c.commit()
    yield c
    with c.cursor() as cur:
        cur.execute("DELETE FROM webhook_delivery")
    c.commit()
    c.close()


class Receiver:
    def __init__(self):
        self.got, self.fail = [], 0
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.got.append((body, self.headers.get("Idempotency-Key")))
                code = 503 if outer.fail > 0 else 204
                outer.fail -= 1 if outer.fail > 0 else 0
                if code != 204:
                    outer.got.pop()
                self.send_response(code)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}/hook"


@pytest.fixture
def rx(monkeypatch):
    r = Receiver()
    monkeypatch.setenv("LEO_WEBHOOK_URL", r.url)
    monkeypatch.delenv("LEO_WEBHOOK_SECRET", raising=False)
    yield r
    r.srv.shutdown()


def queue(conn, subject, key, event="recommendation.created"):
    with conn.cursor() as cur:
        ok = webhook.enqueue(cur, "discom", event, "r", subject, key, {"event": event, "n": key})
    conn.commit()
    return ok


def due_now(conn):
    with conn.cursor() as cur:
        cur.execute("UPDATE webhook_delivery SET next_attempt_at = now() WHERE status = 'pending'")
    conn.commit()


def rows(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT idempotency_key, status, attempts FROM webhook_delivery ORDER BY id")
        return cur.fetchall()


def test_a_queued_message_is_delivered_once_with_a_stable_key(conn, rx):
    assert queue(conn, "R1", "k1")
    assert webhook.deliver_due(conn)["delivered"] == 1
    assert webhook.deliver_due(conn)["delivered"] == 0                          # not sent again
    body, key = rx.got[0]
    assert key == "k1" and body["delivery_id"] > 0 and body["attempt"] == 1 and body["n"] == "k1" and "sent_at" in body
    assert rows(conn) == [("k1", "delivered", 1)]


def test_the_same_message_queued_twice_is_one_message(conn, rx):
    assert queue(conn, "R1", "k1") is True
    assert queue(conn, "R1", "k1") is False
    assert len(rows(conn)) == 1


def test_a_down_receiver_means_a_retry_later_not_a_loss(conn, rx):
    rx.fail = 2
    queue(conn, "R1", "k1")
    assert webhook.deliver_due(conn) == {"delivered": 0, "retry": 1, "failed": 0}
    assert webhook.deliver_due(conn)["delivered"] == 0                          # backing off: not tried again at once
    due_now(conn)
    assert webhook.deliver_due(conn)["retry"] == 1                              # the second failure
    due_now(conn)
    assert webhook.deliver_due(conn)["delivered"] == 1                          # then through
    assert rows(conn) == [("k1", "delivered", 3)] and rx.got[0][0]["attempt"] == 3


def test_the_wait_between_attempts_grows_and_is_capped(conn, rx):
    rx.fail = 99
    queue(conn, "R1", "k1")
    waits = []
    for _ in range(9):
        webhook.deliver_due(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT extract(epoch FROM next_attempt_at - now()) FROM webhook_delivery")
            waits.append(round(cur.fetchone()[0]))
        due_now(conn)
    conn.rollback()
    assert waits[0] in range(28, 31) and waits[1] in range(58, 61) and waits[2] in range(118, 121)     # 30 s, 60 s, 120 s
    assert max(waits) <= 3600 and waits[-1] in range(3598, 3601)                                      # capped at an hour


def test_it_keeps_trying_for_days_then_marks_the_message_failed_but_keeps_it(conn, rx, monkeypatch):
    rx.fail = 99
    queue(conn, "R1", "k1")
    with conn.cursor() as cur:
        cur.execute("UPDATE webhook_delivery SET created_at = now() - interval '71 hours'")
    conn.commit()
    assert webhook.deliver_due(conn)["retry"] == 1                              # 71 h in: still trying
    with conn.cursor() as cur:
        cur.execute("UPDATE webhook_delivery SET created_at = now() - interval '73 hours', next_attempt_at = now()")
    conn.commit()
    assert webhook.deliver_due(conn)["failed"] == 1                             # past 72 h: given up
    assert rows(conn)[0][1] == "failed"
    due_now(conn)
    assert webhook.deliver_due(conn) == {"delivered": 0, "retry": 0, "failed": 0}   # and not retried again
    with conn.cursor() as cur:
        cur.execute("SELECT last_error FROM webhook_delivery")
        assert "503" in cur.fetchone()[0]                                        # the reason is kept


def test_changes_to_one_recommendation_arrive_in_order_even_across_a_retry(conn, rx):
    rx.fail = 1
    queue(conn, "R1", "k-created", "recommendation.created")
    queue(conn, "R1", "k-status", "recommendation.status_changed")
    queue(conn, "R2", "k-other", "recommendation.created")
    out = webhook.deliver_due(conn)
    assert out == {"delivered": 1, "retry": 1, "failed": 0}                     # R1's first fails; R1's second must wait; R2 goes
    assert [k for _, k in rx.got] == ["k-other"]
    due_now(conn)
    webhook.deliver_due(conn)
    due_now(conn)
    webhook.deliver_due(conn)
    assert [k for _, k in rx.got] == ["k-other", "k-created", "k-status"]


def test_a_message_is_not_lost_if_the_sender_dies_mid_send(conn, rx):
    queue(conn, "R1", "k1")
    with conn.cursor() as cur:                                                  # a worker took it (lease) and then died
        cur.execute("UPDATE webhook_delivery SET next_attempt_at = now() + interval '60 seconds'")
    conn.commit()
    assert webhook.deliver_due(conn)["delivered"] == 0                          # leased: another worker leaves it alone
    with conn.cursor() as cur:
        cur.execute("UPDATE webhook_delivery SET next_attempt_at = now() - interval '1 second'")   # the lease ran out
    conn.commit()
    assert webhook.deliver_due(conn)["delivered"] == 1                          # picked up: at-least-once


def test_nothing_is_queued_for_a_channel_with_no_url(conn, monkeypatch):
    monkeypatch.delenv("LEO_WEBHOOK_URL", raising=False)
    assert queue(conn, "R1", "k1") is False and rows(conn) == []


def test_the_dashboard_can_see_each_recommendations_delivery(conn, rx):
    queue(conn, "R1", "k1")
    webhook.deliver_due(conn)
    queue(conn, "R2", "k2")
    st = webhook.status_of(conn, ["R1", "R2", "R3"])
    assert st["R1"]["status"] == "delivered" and st["R2"]["status"] == "pending" and "R3" not in st
