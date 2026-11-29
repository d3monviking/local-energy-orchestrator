"""A1, the plan-approval loop: the day-ahead plan is written as a draft with a
plan_drafted event, the operator's Approve (through the API) stamps it and
records plan_approved, and a day that is not approved counts as not approved.
Skips without a database (CI). Needs the schema, not a built world."""

import os
import socket
import threading
import time
from datetime import date

import pytest
import requests

from tests.conftest import drop_run, make_run

RUN = "zz_test_plan_approval"
DAY = date(2026, 4, 27)


@pytest.fixture(scope="module")
def pgdb():
    psycopg2 = pytest.importorskip("psycopg2")
    try:
        c = psycopg2.connect(
            host=os.environ.get("POSTGRES_HOST", "localhost"), port=int(os.environ.get("POSTGRES_PORT", "5432")),
            user=os.environ.get("POSTGRES_USER", "leo"), password=os.environ.get("POSTGRES_PASSWORD", "leo"),
            dbname=os.environ.get("POSTGRES_DB", "leo"), connect_timeout=2)
    except psycopg2.OperationalError:
        pytest.skip("Postgres not reachable")
    from contracts.migrate import migrate
    migrate(c, verbose=False)
    yield c
    c.close()


@pytest.fixture()
def api():
    import uvicorn

    from cloud.api import app
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            requests.get(base + "/health", timeout=0.2)
            break
        except requests.ConnectionError:
            time.sleep(0.05)
    yield base
    server.should_exit = True
    thread.join(5)          # the app's pool is global: let it close before the next test's app opens one


def _plans():
    return {p: {"planner": "shave", "reserve_floor_kwh": 9.0,
                "intervals": [{"ts_end": f"2026-04-27T00:{m:02d}:00Z", "setpoint_kw": 1.5, "mode": "normal"}
                              for m in (15, 30, 45)]}
            for p in ("R", "Y", "B")}


def _events(conn, kind):
    with conn.cursor() as cur:
        cur.execute("SELECT ts, source, payload FROM event WHERE run_id = %s AND kind::text = %s ORDER BY id", (RUN, kind))
        return cur.fetchall()


def test_draft_then_approve_through_the_api(pgdb, api):
    from sim.loop import draft_plan, plan_is_approved

    make_run(pgdb, RUN, "tests/test_plan_approval.py")
    try:
        draft_plan(pgdb, RUN, DAY, _plans())
        assert not plan_is_approved(pgdb, RUN)
        with pgdb.cursor() as cur:
            cur.execute("SELECT count(*), count(approved_at) FROM plan WHERE run_id = %s", (RUN,))
            assert cur.fetchone() == (9, 0)
        (ts, source, payload), = _events(pgdb, "plan_drafted")
        assert ts.isoformat() == "2026-04-26T14:00:00+00:00"          # 19:30 IST on D-1
        assert source == "gateway" and payload["plan_date"] == "2026-04-27"
        assert _events(pgdb, "plan_approved") == []

        r = requests.post(f"{api}/api/plan/{RUN}/approve")
        assert r.status_code == 200 and r.json()["approved_by"] == "operator-1"
        requests.post(f"{api}/api/plan/{RUN}/approve")                 # idempotent: no second event
        pgdb.rollback()
        assert plan_is_approved(pgdb, RUN)
        (ts, source, payload), = _events(pgdb, "plan_approved")
        assert ts.isoformat() == "2026-04-26T18:00:00+00:00"          # 23:30 IST on D-1
        assert source == "operator" and payload["approved_by"] == "operator-1"
    finally:
        drop_run(pgdb, RUN)


def test_an_undecided_plan_is_not_approved(pgdb):
    from sim.loop import draft_plan, plan_is_approved

    make_run(pgdb, RUN, "tests/test_plan_approval.py")
    try:
        assert not plan_is_approved(pgdb, RUN)                         # no plan at all
        draft_plan(pgdb, RUN, DAY, _plans())
        assert not plan_is_approved(pgdb, RUN)                         # drafted, nobody approved
    finally:
        drop_run(pgdb, RUN)
