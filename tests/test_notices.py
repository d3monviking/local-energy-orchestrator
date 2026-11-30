"""Planned cuts from the DISCOM: posted to the cloud, pulled by the gateway, acknowledged, cancelled. The API, the gateway's
side and the round trip, against the real leo_test database."""

import socket
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
import requests

import gateway.service as svc
from cloud import db as cloud_db
from gateway.store import flush
from tests.conftest import open_leo_test
from tests.gateway_fixtures import T, running

ARGS: dict = {}          # connection arguments of the leo_test database, set by the conn fixture
D = lambda h, m=0: datetime(2026, 4, 27, h, m, tzinfo=timezone.utc)  # noqa: E731


@pytest.fixture
def conn():
    c, args = open_leo_test()
    with c.cursor() as cur:
        cur.execute("DELETE FROM shedding_notice")
        cur.execute("DELETE FROM neighbourhood WHERE id = 'zzn'")
        cur.execute("INSERT INTO neighbourhood (id,name,dt_id,centroid_lat,centroid_lon,transformer_kva) VALUES ('zzn','zz','DT-ZZN',0,0,100)")
    c.commit()
    ARGS.update(args)
    yield c
    with c.cursor() as cur:
        cur.execute("DELETE FROM shedding_notice")
        cur.execute("DELETE FROM neighbourhood WHERE id = 'zzn'")
    c.commit()
    c.close()


def post(c, start, end, notice_ts=None, cancelled=None, acked=None):
    with c.cursor() as cur:
        cur.execute("""INSERT INTO shedding_notice (dt_id,notice_ts,start_ts,end_ts,reason,source,cancelled_at,acked_at)
                       VALUES ('DT-ZZN',%s,%s,%s,'short of power','discom_api',%s,%s) RETURNING id""",
                    (notice_ts or start - timedelta(hours=2), start, end, cancelled, acked))
        nid = cur.fetchone()[0]
    c.commit()
    return nid


@pytest.fixture
def live_gw(gw, conn, monkeypatch):
    run = running(gw)
    run.last_tick = T(18)
    monkeypatch.setattr(svc, "CLOCK", "mqtt")
    monkeypatch.setattr(svc, "db_connect", lambda: __import__("psycopg2").connect(dbname="leo_test", **ARGS))
    gw.jobs_run = []

    def drain():
        while not gw.jobs.empty():
            fn, a, _ = gw.jobs.get_nowait()
            fn(*a)
    gw.drain = drain
    yield gw, run
    if gw._watch_conn is not None:
        gw._watch_conn.close()


def outbox(gw, kind=None):
    return [(t, r) for _, t, r in gw.buffer.batch(500) if kind is None or t == kind]


# ---- the gateway pulls and applies ------------------------------------------------------------------------

def test_a_posted_cut_is_pulled_applied_and_acknowledged(live_gw, conn):
    gw, run = live_gw
    nid = post(conn, D(20), D(22))
    gw._watch_notices()
    gw.drain()
    assert run.controller.notice is not None and run.controller.mode.mode == "pre_outage" and nid in run.notice_ids
    kinds = [r["kind"] for t, r in outbox(gw, "event")]
    assert kinds == ["load_shedding_notice"]                                        # households are told once
    (ack,) = outbox(gw, "notice_ack")
    assert ack[1]["id"] == nid and ack[1]["gateway_id"] == svc.GATEWAY_ID
    # the acknowledgement reaches the cloud, where the DISCOM can see it
    flush(gw.buffer, lambda: __import__("psycopg2").connect(dbname="leo_test", **ARGS))
    with conn.cursor() as cur:
        cur.execute("SELECT gateway_id, acked_at FROM shedding_notice WHERE id = %s", (nid,))
        assert cur.fetchone() == (svc.GATEWAY_ID, T(18))
    conn.rollback()


def test_a_notice_is_applied_once_not_every_few_seconds(live_gw, conn):
    gw, run = live_gw
    post(conn, D(20), D(22))
    gw._watch_notices()
    gw.drain()
    gw._watch_notices()
    assert gw.jobs.empty()
    assert len(outbox(gw, "notice_ack")) == 1


def test_a_cut_that_is_already_over_is_ignored_and_one_in_progress_is_still_applied(live_gw, conn):
    gw, run = live_gw
    post(conn, D(10), D(12))                                                        # ended before the gateway's clock (18:00)
    gw._watch_notices()
    assert gw.jobs.empty()
    live = post(conn, D(17), D(19))                                                 # under way: the reserve is still the right thing
    gw._watch_notices()
    gw.drain()
    assert live in run.notice_ids


def test_cancelling_a_cut_stands_the_reserve_down(live_gw, conn):
    gw, run = live_gw
    nid = post(conn, D(20), D(22))
    gw._watch_notices()
    gw.drain()
    assert run.controller.mode.mode == "pre_outage"
    with conn.cursor() as cur:
        cur.execute("UPDATE shedding_notice SET cancelled_at = %s WHERE id = %s", (D(18, 5), nid))
    conn.commit()
    gw._watch_notices()
    gw.drain()
    assert run.controller.mode.mode == "normal" and run.controller.notice is None
    (c,) = outbox(gw, "notice_cancel_ack")
    assert c[1]["id"] == nid
    trans = [r for t, r in outbox(gw, "mode_transition")]
    assert [(r["from_mode"], r["to_mode"]) for r in trans] == [("normal", "pre_outage"), ("pre_outage", "normal")]
    assert "cancelled" in trans[-1]["reason"]
    gw._watch_notices()
    assert gw.jobs.empty()                                                          # and that is done once too


def test_a_notice_cancelled_before_the_gateway_ever_saw_it_is_not_applied(live_gw, conn):
    gw, run = live_gw
    post(conn, D(20), D(22), cancelled=D(17))
    gw._watch_notices()
    gw.drain()
    assert run.controller.notice is None and run.controller.mode.mode == "normal" and outbox(gw, "notice_ack") == []


def test_a_cut_spanning_midnight_is_picked_up_by_the_new_day_without_telling_households_twice(live_gw, conn):
    gw, run = live_gw
    post(conn, D(23), D(23) + timedelta(hours=3), acked=D(18, 1))                   # the previous day's run already announced it
    gw._watch_notices()
    gw.drain()
    assert run.controller.notice is not None and run.controller.mode.mode == "pre_outage"      # reserve raised
    assert outbox(gw, "event") == []                                                # but no second "planned cut" message


def test_the_gateway_remembers_which_notices_it_has_dealt_with_across_a_restart(live_gw, conn):
    gw, run = live_gw
    nid = post(conn, D(20), D(22))
    gw._watch_notices()
    gw.drain()
    gw._checkpoint(run)
    gw._simulate_restart()
    assert nid in gw.run.notice_ids and gw.run.controller.notice is not None
    gw._watch_notices()
    assert gw.jobs.empty()


def test_a_gateway_that_is_offline_when_the_notice_is_posted_picks_it_up_when_the_link_returns(live_gw, conn):
    gw, run = live_gw
    gw.uplink.set_link(False)
    post(conn, D(20), D(22))                                                        # posted while the gateway cannot ask
    gw._watch_notices()                                                             # (the periodic job is not run while the link is cut)
    gw.drain()
    gw.uplink.set_link(True)
    gw._watch_notices()
    gw.drain()
    assert run.controller.mode.mode == "pre_outage"


# ---- the API ------------------------------------------------------------------------------------------------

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
    yield f"http://127.0.0.1:{port}/api/discom"
    server.should_exit = True
    thread.join(5)


def test_the_api_takes_a_notice_lists_it_and_cancels_it(api, conn, monkeypatch):
    monkeypatch.setenv("LEO_TIME", "system")
    r = requests.post(f"{api}/notices/load-shedding", json={"start": "2026-04-27T20:00:00+05:30", "end": "2026-04-27T22:00:00+05:30",
                                                            "reason": "evening ramp", "entered_by": "bescom-control"})
    assert r.status_code == 200
    n = r.json()
    assert n["dt_id"] == "DT-ZZN" and n["gateway"]["acked_at"] is None and n["cancelled_at"] is None
    assert abs((datetime.fromisoformat(n["notice_ts"]) - datetime.now(timezone.utc)).total_seconds()) < 30     # stamped when posted
    assert [x["id"] for x in requests.get(f"{api}/notices").json()] == [n["id"]]
    c = requests.post(f"{api}/notices/{n['id']}/cancel", json={})
    assert c.status_code == 200 and c.json()["cancelled_at"]
    assert requests.post(f"{api}/notices/999999/cancel", json={}).status_code == 404


def test_the_api_refuses_what_it_cannot_act_on(api, monkeypatch):
    ok = {"start": "2026-04-27T20:00:00+05:30", "end": "2026-04-27T22:00:00+05:30"}
    monkeypatch.setenv("LEO_TIME", "system")
    assert requests.post(f"{api}/notices/load-shedding", json={**ok, "start": "2026-04-27T20:00:00"}).status_code == 422   # no time zone
    assert requests.post(f"{api}/notices/load-shedding", json={**ok, "end": ok["start"]}).status_code == 422                # empty
    assert requests.post(f"{api}/notices/load-shedding", json={**ok, "source": "someone"}).status_code == 422
    monkeypatch.setenv("LEO_TIME", "mqtt")                                         # simulated time: it cannot guess "now"
    assert requests.post(f"{api}/notices/load-shedding", json=ok).status_code == 422
    assert requests.post(f"{api}/notices/load-shedding", json={**ok, "notice_ts": "2026-04-27T15:00:00+05:30"}).status_code == 200
