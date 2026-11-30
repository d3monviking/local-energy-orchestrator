"""cloud/ops.py: the alarm for a gateway that has gone quiet, and the heartbeat that prevents it. Real leo_test database."""

import socket
import threading
import time
from datetime import datetime, timezone

import pytest
import requests

import cloud.ops as ops
import gateway.service as svc
from cloud import db as cloud_db
from tests.conftest import open_leo_test

NOW = datetime(2026, 4, 27, 19, 0, tzinfo=timezone.utc)
ARGS: dict = {}


@pytest.fixture
def conn(monkeypatch):
    c, args = open_leo_test()
    ARGS.update(args)
    with c.cursor() as cur:
        cur.execute("DELETE FROM gateway_heartbeat")
        cur.execute("DELETE FROM ops_alarm")
        cur.execute("DELETE FROM webhook_delivery")
    c.commit()
    monkeypatch.setenv("LEO_OPS_WEBHOOK_URL", "http://127.0.0.1:9/ops")
    yield c
    with c.cursor() as cur:
        cur.execute("DELETE FROM gateway_heartbeat")
        cur.execute("DELETE FROM ops_alarm")
        cur.execute("DELETE FROM webhook_delivery")
    c.commit()
    c.close()


def beat(c, gid="gw-01", ago_s=0.0):
    with c.cursor() as cur:
        cur.execute("""INSERT INTO gateway_heartbeat (gateway_id, ts, received_at, run_id, mode, rows_waiting, halted)
                       VALUES (%s,%s, now() - make_interval(secs => %s),'live-x','normal',3,FALSE)
                       ON CONFLICT (gateway_id) DO UPDATE SET received_at = EXCLUDED.received_at""", (gid, NOW, ago_s))
    c.commit()


def alarms(c):
    with c.cursor() as cur:
        cur.execute("SELECT subject, raised_at, cleared_at, detail FROM ops_alarm ORDER BY id")
        out = cur.fetchall()
    c.rollback()
    return out


def pushes(c):
    with c.cursor() as cur:
        cur.execute("SELECT channel, event, subject, status FROM webhook_delivery ORDER BY id")
        out = cur.fetchall()
    c.rollback()
    return out


def test_a_gateway_that_keeps_reporting_raises_nothing(conn):
    beat(conn, ago_s=20)
    assert ops.check_gateways(conn, NOW) == [] and alarms(conn) == []


def test_silence_raises_one_alarm_with_what_was_known_and_tells_the_operator(conn):
    beat(conn, ago_s=400)
    out = ops.check_gateways(conn, NOW)
    assert out and out[0].startswith("ALARM: gateway gw-01")
    ((subject, raised_at, cleared_at, detail),) = alarms(conn)
    assert subject == "gw-01" and raised_at == NOW and cleared_at is None
    assert detail["last_run"] == "live-x" and detail["rows_waiting_then"] == 3 and detail["silent_for_s"] >= 400
    assert "link" in detail["meaning"]                                              # it does not claim to know which
    assert pushes(conn) == [("ops", "alarm.raised", "gateway:gw-01", "pending")]
    assert ops.check_gateways(conn, NOW) == [] and len(alarms(conn)) == 1             # raised once, not every second
    assert len(pushes(conn)) == 1


def test_the_alarm_clears_when_the_gateway_is_heard_again_and_that_is_said_too(conn):
    beat(conn, ago_s=400)
    ops.check_gateways(conn, NOW)
    beat(conn, ago_s=1)
    out = ops.check_gateways(conn, NOW.replace(minute=7))
    assert out == ["alarm cleared: gateway gw-01 is back"]
    ((_, _, cleared_at, _),) = alarms(conn)
    assert cleared_at == NOW.replace(minute=7)
    assert [p[1] for p in pushes(conn)] == ["alarm.raised", "alarm.cleared"]
    assert ops.check_gateways(conn, NOW) == []


def test_a_second_silence_later_is_a_new_alarm(conn):
    beat(conn, ago_s=400)
    ops.check_gateways(conn, NOW)
    beat(conn, ago_s=1)
    ops.check_gateways(conn, NOW)
    beat(conn, ago_s=500)
    ops.check_gateways(conn, NOW)
    assert len(alarms(conn)) == 2 and [a[2] is None for a in alarms(conn)] == [False, True]


def test_no_operator_channel_configured_still_raises_the_alarm_on_the_console(conn, monkeypatch):
    monkeypatch.delenv("LEO_OPS_WEBHOOK_URL")
    beat(conn, ago_s=400)
    ops.check_gateways(conn, NOW)
    assert len(alarms(conn)) == 1 and pushes(conn) == []


def test_each_gateway_is_judged_on_its_own(conn):
    beat(conn, "gw-01", ago_s=5)
    beat(conn, "gw-02", ago_s=900)
    ops.check_gateways(conn, NOW)
    assert [a[0] for a in alarms(conn)] == ["gw-02"]


# ---- the gateway's side --------------------------------------------------------------------------------

def test_the_gateway_reports_in_once_a_minute_and_updates_one_row(gw, conn, monkeypatch):
    from tests.gateway_fixtures import running
    running(gw)
    monkeypatch.setattr(svc, "db_connect", lambda: __import__("psycopg2").connect(dbname="leo_test", **ARGS))
    monkeypatch.setattr(svc, "CLOCK", "mqtt")
    gw.run.last_tick = NOW
    gw._send_heartbeat()
    gw._send_heartbeat()                                                             # inside the minute: nothing more
    with conn.cursor() as cur:
        cur.execute("SELECT gateway_id, ts, run_id, mode, rows_waiting, halted, detail->>'policy' FROM gateway_heartbeat")
        rows = cur.fetchall()
    conn.rollback()
    assert rows == [(svc.GATEWAY_ID, NOW, "r", "normal", 0, False, svc.BATTERY_POLICY)]
    gw._last_cloud_beat = -1e9
    gw._send_heartbeat()
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM gateway_heartbeat")
        assert cur.fetchone()[0] == 1                                                # upserted, not appended
    conn.rollback()
    gw._watch_conn.close()


def test_a_heartbeat_that_cannot_reach_the_cloud_raises_nothing_into_the_gateway(gw, monkeypatch):
    def refuse():
        raise OSError("unreachable")

    monkeypatch.setattr(svc, "db_connect", refuse)
    gw._periodic()                                                                  # the aggregator swallows it
    assert gw._last_cloud_beat < 0


# ---- the operator API ------------------------------------------------------------------------------------

@pytest.fixture
def api(conn, monkeypatch):
    import uvicorn
    from cloud.api import app
    monkeypatch.setattr(cloud_db, "DB_DSN", "postgresql://{user}:{password}@{host}:{port}/leo_test".format(**ARGS))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        try:
            requests.get(f"http://127.0.0.1:{port}/health", timeout=0.2)
            break
        except requests.ConnectionError:
            time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/api/ops"
    server.should_exit = True
    thread.join(5)


def test_the_console_can_see_the_alarms_and_each_gateways_last_sign_of_life(api, conn):
    beat(conn, "gw-01", ago_s=700)
    ops.check_gateways(conn, NOW)
    open_ = requests.get(f"{api}/alarms").json()
    assert [a["subject"] for a in open_] == ["gw-01"] and open_[0]["cleared_at"] is None and open_[0]["detail"]["last_run"] == "live-x"
    (g,) = requests.get(f"{api}/gateways").json()
    assert g["gateway_id"] == "gw-01" and g["silent_s"] >= 700 and g["rows_waiting"] == 3
    beat(conn, "gw-01", ago_s=1)
    ops.check_gateways(conn, NOW)
    assert requests.get(f"{api}/alarms").json() == []
    assert len(requests.get(f"{api}/alarms", params={"open_only": "false"}).json()) == 1
