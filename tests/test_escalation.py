"""cloud/escalation.py: what the DISCOM is told, and when. Real leo_test database; the model runs are stubbed
(their results are rows: plan_residual, event, sensor_reading)."""

import json
from datetime import datetime, timedelta, timezone

import pytest

import cloud.escalation as esc
from cloud.recommendations import episodes
from tests.conftest import drop_run, open_leo_test

RUN = "live-2099-01-02"
T0 = datetime(2099, 1, 2, 13, 0, tzinfo=timezone.utc)
Q = lambda n: T0 + timedelta(minutes=15 * n)  # noqa: E731


@pytest.fixture
def conn(monkeypatch):
    c, _ = open_leo_test()
    drop_run(c, RUN)
    with c.cursor() as cur:
        cur.execute("DELETE FROM webhook_delivery")
        cur.execute("DELETE FROM recommendation WHERE run_id = %s", (RUN,))
        cur.execute("DELETE FROM sensor WHERE id LIKE 'SEN-FAREND-%'")
        cur.execute("DELETE FROM bus WHERE id = 'zz-esc-root'")
        cur.execute("DELETE FROM neighbourhood WHERE id = 'zzesc'")
        cur.execute("INSERT INTO neighbourhood (id,name,dt_id,centroid_lat,centroid_lon,transformer_kva) VALUES ('zzesc','zz','DT-ZZ',0,0,100)")
        cur.execute("INSERT INTO bus (id,neighbourhood_id,lat,lon,is_transformer) VALUES ('zz-esc-root','zzesc',0,0,TRUE)")
        for ph in "RYB":
            cur.execute("INSERT INTO sensor (id,bus_id,phase,placement,dev_eui) VALUES (%s,'zz-esc-root',%s,'far_end',%s)",
                        (f"SEN-FAREND-{ph}", ph, f"zzesc{ph}"))
        cur.execute("INSERT INTO run (run_id,scenario,leo_enabled,seed,sim_start,sim_end) VALUES (%s,'live',TRUE,0,%s,%s)",
                    (RUN, datetime(2099, 1, 2, tzinfo=timezone.utc), datetime(2099, 1, 3, tzinfo=timezone.utc)))
    c.commit()
    monkeypatch.setattr(esc, "site", lambda _c: ("DT-ZZ", 250.0, 6.0))
    monkeypatch.setenv("LEO_WEBHOOK_URL", "http://127.0.0.1:9/hook")
    yield c
    drop_run(c, RUN)
    with c.cursor() as cur:
        cur.execute("DELETE FROM webhook_delivery")
        cur.execute("DELETE FROM recommendation WHERE run_id = %s", (RUN,))
        cur.execute("DELETE FROM sensor WHERE id LIKE 'SEN-FAREND-%'")
        cur.execute("DELETE FROM bus WHERE id = 'zz-esc-root'")
        cur.execute("DELETE FROM neighbourhood WHERE id = 'zzesc'")
    c.commit()
    c.close()


def event(c, ts, kind, scope="upstream", payload=None):
    with c.cursor() as cur:
        cur.execute("INSERT INTO event (run_id,ts,kind,scope,source,payload) VALUES (%s,%s,%s,%s,'gateway',%s)",
                    (RUN, ts, kind, scope, json.dumps(payload or {})))
    c.commit()


def recs(c):
    with c.cursor() as cur:
        cur.execute("""SELECT rec_id, issue, phase::text, window_start, window_end, severity::text, status::text, evidence,
                              raised_at, updated_at FROM recommendation WHERE run_id = %s ORDER BY rec_id""", (RUN,))
        out = cur.fetchall()
    c.rollback()
    return out


def pushes(c):
    with c.cursor() as cur:
        cur.execute("SELECT event, subject, status FROM webhook_delivery ORDER BY id")
        out = cur.fetchall()
    c.rollback()
    return out


def far_end(c, phase, readings):
    """readings: [(interval number, volts, supply_present)]"""
    with c.cursor() as cur:
        for n, v, ok in readings:
            cur.execute("INSERT INTO sensor_reading (run_id,sensor_id,ts_end,voltage_v,supply_present,provenance) "
                        "VALUES (%s,%s,%s,%s,%s,'measured')", (RUN, f"SEN-FAREND-{phase}", Q(n), v, ok))
    c.commit()


# ---- outages, as they happen -------------------------------------------------------------------------

def test_an_unplanned_outage_is_raised_the_moment_it_is_recorded_and_completed_when_power_returns(conn):
    event(conn, Q(0), "grid_loss", payload={"cause": "upstream_fault", "detected_by": ["SEN-BUSBAR-R", "INV-R"]})
    assert esc.escalate_outages(conn, RUN, Q(0) + timedelta(minutes=2)) == [(Q(0).isoformat(), "created")]
    (r,) = recs(conn)
    assert r[1] == "outage" and r[3] == Q(0) and r[4] == Q(0) + timedelta(minutes=2)
    assert r[7]["ongoing"] is True and r[7]["detected_by"] == ["SEN-BUSBAR-R", "INV-R"] and r[7]["basis"] == "event"
    assert r[8] == Q(0) + timedelta(minutes=2)                                 # raised two minutes in, not after the day
    assert pushes(conn) == [("recommendation.created", r[0], "pending")]

    assert esc.escalate_outages(conn, RUN, Q(0) + timedelta(minutes=30))[0][1] == "unchanged"
    assert recs(conn)[0][4] == Q(0) + timedelta(minutes=30)                    # the window keeps up quietly ...
    assert len(pushes(conn)) == 1                                              # ... without a message every few seconds

    event(conn, Q(6), "grid_return")
    assert esc.escalate_outages(conn, RUN, Q(7))[0][1] == "updated"
    (r,) = recs(conn)
    assert r[4] == Q(6) and r[7]["ongoing"] is False                           # power is back: the card is complete
    assert [p[0] for p in pushes(conn)] == ["recommendation.created", "recommendation.updated"]
    assert esc.escalate_outages(conn, RUN, Q(8))[0][1] == "unchanged"           # and that is said once
    assert len(pushes(conn)) == 2


def test_a_planned_cut_is_not_reported_back_to_the_discom_that_scheduled_it(conn):
    event(conn, Q(0), "grid_loss", payload={"cause": "load_shedding"})
    assert esc.escalate_outages(conn, RUN, Q(1)) == [] and recs(conn) == [] and pushes(conn) == []


def test_two_outages_in_a_day_are_two_cards(conn):
    event(conn, Q(0), "grid_loss", payload={"cause": "upstream_fault"})
    event(conn, Q(2), "grid_return")
    event(conn, Q(10), "grid_loss", scope="phase:R", payload={"cause": "phase_fault"})
    out = esc.escalate_outages(conn, RUN, Q(11))
    assert [o[1] for o in out] == ["created", "created"] and len(recs(conn)) == 2
    assert sorted(r[7]["ongoing"] for r in recs(conn)) == [False, True]


def test_with_no_url_configured_nothing_is_queued_but_the_card_is_still_raised(conn, monkeypatch):
    monkeypatch.delenv("LEO_WEBHOOK_URL")
    event(conn, Q(0), "grid_loss", payload={"cause": "upstream_fault"})
    esc.escalate_outages(conn, RUN, Q(1))
    assert len(recs(conn)) == 1 and pushes(conn) == []


# ---- voltage the sensors read ---------------------------------------------------------------------------

def test_an_hour_of_undervoltage_at_the_far_end_is_raised_and_less_is_not(conn):
    far_end(conn, "R", [(n, 232.0, True) for n in range(3)])                   # 45 minutes: not yet
    assert esc.escalate_measured(conn, RUN, Q(3)) == [] and recs(conn) == []
    far_end(conn, "R", [(3, 231.0, True)])                                     # the fourth interval
    assert esc.escalate_measured(conn, RUN, Q(4)) == [("R:forecast_undervoltage", "created")]
    (r,) = recs(conn)
    assert r[1] == "forecast_undervoltage" and r[2] == "R" and r[7]["basis"] == "measured" and r[7]["worst_voltage_v"] == 231.0
    assert r[5] == "medium" and r[8] == Q(4)                                   # 19 V below nominal: medium; raised when seen


def test_a_missing_reading_or_two_does_not_split_an_episode_and_a_dark_sensor_is_not_a_voltage_problem(conn):
    far_end(conn, "Y", [(0, 232.0, True), (1, 232.0, True), (3, 232.0, True), (4, 232.0, True)])   # interval 2 never arrived
    assert esc.escalate_measured(conn, RUN, Q(5)) == [("Y:forecast_undervoltage", "created")]
    far_end(conn, "B", [(n, 0.0, False) for n in range(8)])                    # no supply at all: that is an outage, not low voltage
    assert esc.escalate_measured(conn, RUN, Q(9)) == [("Y:forecast_undervoltage", "unchanged")]


def test_a_continuing_sag_updates_the_same_card_and_only_a_worse_one_is_news(conn):
    far_end(conn, "R", [(n, 232.0, True) for n in range(4)])
    esc.escalate_measured(conn, RUN, Q(4))
    far_end(conn, "R", [(n, 232.0, True) for n in range(4, 8)])
    assert esc.escalate_measured(conn, RUN, Q(8))[0][1] == "unchanged"
    (r,) = recs(conn)
    assert r[4] == Q(7) and r[7]["hours_out_of_limits"] == 2.0 and len(pushes(conn)) == 1
    far_end(conn, "R", [(n, 220.0, True) for n in range(8, 12)])               # now 30 V below nominal
    assert esc.escalate_measured(conn, RUN, Q(12))[0][1] == "updated"
    assert recs(conn)[0][5] == "high" and [p[0] for p in pushes(conn)][-1] == "recommendation.updated"


# ---- what the approved plan leaves out of limits ------------------------------------------------------------

def plan(c, approved):
    with c.cursor() as cur:
        for ph in "RYB":
            cur.execute("INSERT INTO plan (run_id,plan_date,phase,ts_end,setpoint_kw,mode,planner,reserve_kwh,approved_at,approved_by) "
                        "VALUES (%s,'2099-01-02',%s,%s,1,'normal','shave',0,%s,%s)",
                        (RUN, ph, Q(0), Q(-10) if approved else None, "op-1" if approved else None))
    c.commit()


def residual(c, phase, intervals, low=232.0):
    with c.cursor() as cur:
        for n in intervals:
            cur.execute("INSERT INTO plan_residual (run_id,ts_end,phase,min_v,max_v,violation) VALUES (%s,%s,%s,%s,%s,TRUE)",
                        (RUN, Q(n), phase, low, 250.0))
    c.commit()


def test_nothing_is_said_until_the_plan_is_approved_then_what_it_leaves_is_raised_once_with_hours_of_notice(conn):
    plan(conn, approved=False)
    residual(conn, "Y", range(8, 14))                                          # 1.5 h of undervoltage the battery plan leaves
    assert esc.escalate_predicted(conn, RUN, Q(-8)) == []                      # a draft is not yet a commitment
    with conn.cursor() as cur:
        cur.execute("UPDATE plan SET approved_at = %s, approved_by = 'op-1' WHERE run_id = %s", (Q(-8), RUN))
    conn.commit()
    assert esc.escalate_predicted(conn, RUN, Q(-8)) == [("Y:forecast_undervoltage", "created")]
    (r,) = recs(conn)
    assert r[7]["basis"] == "predicted" and r[7]["plan_approved_by"] == "op-1" and r[7]["dr_not_counted"] is True
    assert r[3] == Q(7) and r[8] == Q(-8)                                       # raised two hours before the problem starts
    assert esc.escalate_predicted(conn, RUN, Q(-7)) == [] and len(recs(conn)) == 1       # once


def test_a_day_with_nothing_left_over_says_nothing_and_does_not_look_again(conn):
    plan(conn, approved=True)
    with conn.cursor() as cur:
        cur.execute("INSERT INTO plan_residual (run_id,ts_end,phase,min_v,max_v,violation) VALUES (%s,%s,'R',245,250,FALSE)", (RUN, Q(8)))
    conn.commit()
    assert esc.escalate_predicted(conn, RUN, Q(-8)) == [] and recs(conn) == []
    with conn.cursor() as cur:
        cur.execute("SELECT predicted_escalated_at FROM run WHERE run_id = %s", (RUN,))
        assert cur.fetchone()[0] == Q(-8)
    conn.rollback()


def test_when_the_prediction_comes_true_the_same_card_is_updated_not_a_second_one_raised(conn):
    plan(conn, approved=True)
    residual(conn, "R", range(8, 14))
    esc.escalate_predicted(conn, RUN, Q(-8))
    far_end(conn, "R", [(n, 231.0, True) for n in range(8, 12)])
    assert esc.escalate_measured(conn, RUN, Q(12)) == [("R:forecast_undervoltage", "updated")]
    (r,) = recs(conn)
    assert len(recs(conn)) == 1 and r[7]["basis"] == "predicted"
    assert r[7]["confirmed_by_measurement"]["worst_voltage_v"] == 231.0           # and the DISCOM is told it happened
    assert [p[0] for p in pushes(conn)] == ["recommendation.created", "recommendation.updated"]
    assert esc.escalate_measured(conn, RUN, Q(13))[0][1] == "unchanged"


def test_episodes():
    t = lambda *ns: [Q(n) for n in ns]  # noqa: E731
    assert episodes(t(0, 1, 2, 3)) == [t(0, 1, 2, 3)]
    assert episodes(t(0, 1, 2)) == []                                           # 45 min
    assert episodes(t(0, 1, 3, 4)) == [t(0, 1, 3, 4)]                           # one reading lost: still one episode
    assert episodes(t(0, 1, 2, 3, 10, 11, 12, 13)) == [t(0, 1, 2, 3), t(10, 11, 12, 13)]   # a quiet hour in between: two
