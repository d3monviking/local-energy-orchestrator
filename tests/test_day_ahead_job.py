"""cloud/jobs/day_ahead.py against the real leo_test database: what it writes, that a day is planned once, and the
charge it assumes the batteries start the next day with. The forecasting itself (gateway/forecast/run.py) is stubbed:
it is exercised by the recording and the sweep."""

from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

import cloud.jobs.day_ahead as job
from tests.conftest import drop_run, open_leo_test

DAY = date(2026, 4, 27)
TODAY, NEXT = "live-2026-04-26", "live-2026-04-27"
NOW = pd.Timestamp(datetime(2026, 4, 26, 14, 0, tzinfo=timezone.utc))
D0 = datetime(2026, 4, 26, tzinfo=timezone.utc)


@pytest.fixture
def conn():
    c, _ = open_leo_test()
    for r in (TODAY, NEXT):
        drop_run(c, r)
    with c.cursor() as cur:
        cur.execute("DELETE FROM battery_block")
        for ph, unit in (("R", 1), ("Y", 2), ("B", 3)):
            cur.execute("INSERT INTO battery_block (id, phase, unit_id, capacity_kwh, power_kw) VALUES (%s,%s,%s,60,15)",
                        (f"BATT-{ph}", ph, unit))
        cur.execute("INSERT INTO run (run_id,scenario,leo_enabled,seed,sim_start,sim_end) VALUES (%s,'live',TRUE,0,%s,%s)",
                    (TODAY, D0, D0 + timedelta(days=1)))
    c.commit()
    yield c
    for r in (TODAY, NEXT):
        drop_run(c, r)
    with c.cursor() as cur:
        cur.execute("DELETE FROM battery_block")
    c.commit()
    c.close()


def telemetry(c, soc):
    with c.cursor() as cur:
        for ph in "RYB":
            cur.execute("INSERT INTO battery_telemetry (run_id,block_id,ts,soc,power_kw,voltage_v,grid_present,alarm_bits) "
                        "VALUES (%s,%s,%s,%s,0,240,TRUE,0)", (TODAY, f"BATT-{ph}", NOW.to_pydatetime(), soc))
    c.commit()


def todays_plan(c, discharge_kw, intervals):
    """Today's plan still has `intervals` quarter-hours to discharge at `discharge_kw` after NOW."""
    with c.cursor() as cur:
        for ph in "RYB":
            for k in range(1, intervals + 1):
                cur.execute("INSERT INTO plan (run_id,plan_date,phase,ts_end,setpoint_kw,mode,planner,reserve_kwh) "
                            "VALUES (%s,%s,%s,%s,%s,'normal','shave',0)",
                            (TODAY, date(2026, 4, 26), ph, (NOW + timedelta(minutes=15 * k)).to_pydatetime(), discharge_kw))
    c.commit()


def test_with_no_history_the_plan_assumes_half_full(conn):
    assert job.expected_soc_at_day_start(conn, DAY, NOW) == 0.5


def test_the_next_day_is_expected_to_start_after_what_todays_plan_has_left_to_discharge(conn):
    telemetry(conn, 0.60)                                    # 60% of 60 kWh now
    todays_plan(conn, 10.0, 8)                               # 8 x 10 kW x 0.25 h = 20 kWh still to come per phase
    soc = job.expected_soc_at_day_start(conn, DAY, NOW)
    assert soc == pytest.approx(0.60 - 20.0 / (60 * 0.92), abs=1e-6) and 0.15 < soc < 0.35


def test_it_never_expects_less_than_the_floor(conn):
    telemetry(conn, 0.30)
    todays_plan(conn, 15.0, 40)                              # more than the pack holds
    assert job.expected_soc_at_day_start(conn, DAY, NOW) == pytest.approx(0.15)


def test_the_job_writes_the_run_the_draft_plan_and_the_event_and_only_once(conn, monkeypatch):
    seen = {}

    def fake_plan(feeder, blocks, inputs, plan_date, run_time, run_id, **kw):
        seen["initial_soc"] = kw["initial_soc_frac"]
        seen["run_time"] = run_time
        return {ph: {"planner": "shave", "reserve_floor_kwh": 1.0, "intervals": [
            {"ts_end": datetime(2026, 4, 27, tzinfo=timezone.utc) + timedelta(minutes=15 * (k + 1)), "setpoint_kw": float(k), "mode": "normal"}
            for k in range(6)]} for ph in "RYB"}

    persisted = []
    monkeypatch.setattr(job, "run_day_ahead_plan", fake_plan)
    monkeypatch.setattr(job, "persist_forecast", lambda c, rid, art, dt: persisted.append(rid))

    class World:
        feeder = scenario_blocks = None
        scenario = {"neighbourhood": {"v_limit_pct": 6, "nominal_v_ln": 250, "transformer_kva": 100, "dt_id": "DT"},
                    "battery_blocks": []}
        inputs = gross_history = static_features = holidays_set = None

    out = job.run_day_ahead(conn, DAY, NOW, World())
    assert out["run_id"] == NEXT and out["phases"] == ["B", "R", "Y"] and seen["run_time"] == NOW and persisted == [NEXT]
    assert seen["initial_soc"] == 0.5                                        # no history yet
    with conn.cursor() as cur:
        cur.execute("SELECT scenario, leo_enabled FROM run WHERE run_id = %s", (NEXT,))
        assert cur.fetchone() == ("live", True)
        cur.execute("SELECT count(*), count(*) FILTER (WHERE approved_at IS NULL) FROM plan WHERE run_id = %s", (NEXT,))
        assert cur.fetchone() == (18, 18)                                    # all of it a DRAFT: nothing is approved here
        cur.execute("SELECT ts, kind::text, source FROM event WHERE run_id = %s", (NEXT,))
        assert cur.fetchall() == [(NOW.to_pydatetime(), "plan_drafted", "gateway")]   # stamped when it really ran
    conn.rollback()
    assert job.run_day_ahead(conn, DAY, NOW, World()) is None                # a second run changes nothing
    assert persisted == [NEXT]
