"""cloud/scheduler.py: what the cloud's clock-driven jobs do and when, against the real leo_test database.
The heavy forecasting itself is stubbed (it is the same code the recording uses); what is tested is the schedule,
the idempotence, the approval rule and the live approval stamp."""

import socket
import threading
import time
from datetime import date, datetime, timezone

import pandas as pd
import pytest
import requests

import cloud.scheduler as sched
from cloud import db as cloud_db
from tests.conftest import drop_run, open_leo_test

P = lambda d, h, m=0: pd.Timestamp(datetime(2026, 4, d, h, m, tzinfo=timezone.utc))  # noqa: E731
DAY, RUN = date(2026, 4, 27), "live-2026-04-27"


@pytest.fixture
def conn():
    c, _ = open_leo_test()
    for r in (RUN, "live-2026-04-26", "live-2026-04-28"):
        drop_run(c, r)
    yield c
    for r in (RUN, "live-2026-04-26", "live-2026-04-28"):
        drop_run(c, r)
    c.close()


def fake_job(conn, calls):
    def run(c, plan_date, now, world):
        calls.append((plan_date, now))
        rid = f"live-{plan_date.isoformat()}"
        with c.cursor() as cur:
            cur.execute("INSERT INTO run (run_id,scenario,leo_enabled,seed,sim_start,sim_end) VALUES (%s,'live',TRUE,0,%s,%s)",
                        (rid, datetime.combine(plan_date, datetime.min.time(), tzinfo=timezone.utc),
                         datetime.combine(plan_date, datetime.max.time(), tzinfo=timezone.utc)))
            for ph in "RYB":
                cur.execute("INSERT INTO plan (run_id,plan_date,phase,ts_end,setpoint_kw,mode,planner,reserve_kwh) "
                            "VALUES (%s,%s,%s,%s,1,'normal','shave',0)",
                            (rid, plan_date, ph, datetime.combine(plan_date, datetime.min.time(), tzinfo=timezone.utc)))
        c.commit()
        return {"run_id": rid}
    return run


@pytest.fixture
def scheduler(conn, monkeypatch):
    calls, approved, alerted = [], [], []
    monkeypatch.setattr(sched, "run_day_ahead", fake_job(conn, calls))
    monkeypatch.setattr(sched.alerts, "dispatch_alerts", lambda c, rid: alerted.append(rid) or 0)
    monkeypatch.setattr(sched, "ALERTS_EVERY_S", 0.0)
    monkeypatch.setattr(sched, "RETRY_S", 1000.0)
    monkeypatch.setattr(sched, "AUTO_APPROVE", False)
    s = sched.Scheduler(None, conn_factory=lambda: conn, world_factory=lambda: object(), approve=approved.append)
    s.calls, s.approved, s.alerted = calls, approved, alerted
    return s


def test_the_day_whose_plan_is_due():
    assert sched.due_day(P(26, 14)) == DAY                 # 19:30 IST the evening before: tomorrow's plan
    assert sched.due_day(P(26, 13, 59)) == date(2026, 4, 26)
    assert sched.due_day(P(26, 23, 59)) == DAY
    assert sched.due_day(P(27, 0, 30)) == DAY               # a plan that was missed is still due after midnight
    assert sched.due_day(P(27, 14)) == date(2026, 4, 28)


def test_the_day_ahead_job_runs_once_when_due_and_not_again(scheduler):
    scheduler.step(P(26, 14))
    assert [c[0] for c in scheduler.calls] == [DAY] and scheduler.calls[0][1] == P(26, 14)
    scheduler.step(P(26, 15))
    scheduler.step(P(26, 20))
    assert len(scheduler.calls) == 1                         # idempotent: the day has its plan


def test_a_missed_plan_is_made_late_rather_than_never(scheduler):
    scheduler.step(P(27, 1, 15))
    assert [c[0] for c in scheduler.calls] == [DAY]


def test_a_failing_job_is_retried_later_not_every_second(scheduler, conn, monkeypatch):
    attempts = []

    def boom(c, d, n, w):
        attempts.append(n)
        raise RuntimeError("no weather service")

    monkeypatch.setattr(sched, "run_day_ahead", boom)
    scheduler.step(P(26, 14))
    scheduler.step(P(26, 14, 1))
    assert len(attempts) == 1                                # throttled
    monkeypatch.setattr(sched, "RETRY_S", 0.0)
    scheduler.step(P(26, 14, 2))
    assert len(attempts) == 2                                # and tried again once the wait is over


def test_nothing_approves_a_plan_unless_the_demo_auto_approve_is_on(scheduler, conn):
    scheduler.step(P(26, 14))
    scheduler.step(P(26, 19))
    assert scheduler.approved == []                          # a human's decision, by default


def test_auto_approve_waits_for_the_approval_slot_and_does_it_once(scheduler, conn, monkeypatch):
    monkeypatch.setattr(sched, "AUTO_APPROVE", True)
    scheduler.step(P(26, 14))
    scheduler.step(P(26, 17, 59))
    assert scheduler.approved == []                          # before 23:30 IST
    scheduler.step(P(26, 18))
    assert scheduler.approved == [RUN]
    with conn.cursor() as cur:                               # the API would now have stamped it; pretend it did
        cur.execute("UPDATE plan SET approved_at = now(), approved_by = 'op' WHERE run_id = %s", (RUN,))
    conn.commit()
    scheduler.step(P(26, 19))
    assert scheduler.approved == [RUN]                       # not again


def test_alerts_are_dispatched_only_for_runs_that_exist(scheduler, conn):
    scheduler.step(P(26, 14))                                # the plan for 04-27 is drafted; nothing has happened yet
    assert scheduler.alerted == []                           # no run today (04-26) or yesterday to alert about
    scheduler.step(P(27, 5))                                 # the day is under way
    assert scheduler.alerted == [RUN]                        # only the run that exists (yesterday's does not)


def test_household_alerts_are_off_the_escalation_path(scheduler, conn):
    """Texting a hundred homes is slow; telling the DISCOM must not wait for it (run_forever sends alerts on their own thread)."""
    scheduler.step(P(26, 14))
    scheduler.step(P(27, 5), with_alerts=False)
    assert scheduler.alerted == []                           # the step that escalates does not send household alerts
    scheduler.step(P(27, 5))
    assert scheduler.alerted == [RUN]                        # ... the alert pass does


# ---- a live day's approval is stamped with the real time -----------------------------------

@pytest.fixture
def api(conn, monkeypatch):
    import uvicorn
    from cloud.api import app
    _, args = open_leo_test()
    monkeypatch.setattr(cloud_db, "DB_DSN", "postgresql://{user}:{password}@{host}:{port}/leo_test".format(**args))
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
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)


def test_a_live_days_approval_is_stamped_now_in_system_time_and_at_the_slot_otherwise(api, scheduler, conn, monkeypatch):
    scheduler.step(P(26, 14))
    monkeypatch.setenv("LEO_TIME", "system")
    assert requests.post(f"{api}/api/plan/{RUN}/approve").status_code == 200
    with conn.cursor() as cur:
        cur.execute("SELECT approved_at FROM plan WHERE run_id = %s LIMIT 1", (RUN,))
        stamped = cur.fetchone()[0]
    conn.rollback()
    assert abs((datetime.now(timezone.utc) - stamped).total_seconds()) < 30      # when the operator clicked

    requests.post(f"{api}/api/plan/{RUN}/withdraw")
    monkeypatch.setenv("LEO_TIME", "mqtt")                                       # simulated time: the 23:30 IST slot
    requests.post(f"{api}/api/plan/{RUN}/approve")
    with conn.cursor() as cur:
        cur.execute("SELECT approved_at FROM plan WHERE run_id = %s LIMIT 1", (RUN,))
        slot = cur.fetchone()[0]
    conn.rollback()
    assert slot == datetime(2026, 4, 26, 18, 0, tzinfo=timezone.utc)
