"""A7: a gateway that restarts mid-day, a sensor whose clock is wrong, and a plan that is
withdrawn after the day has started. Real gateway code and the real leo_test database;
only the physical devices (Modbus) are stubs."""

import json
import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

import gateway.service as svc
from gateway.controller import BlockSpec, Controller
from gateway.ingest import IngestError, Ingestor
from tests.conftest import drop_run, open_leo_test

D = date(2026, 4, 27)
D0 = datetime(2026, 4, 27, tzinfo=timezone.utc)
T = lambda h, m=0: D0 + timedelta(hours=h, minutes=m)  # noqa: E731
SENSORS = pd.DataFrame([
    {"id": "SEN-BUSBAR-R", "bus_id": "B0", "phase": "R", "placement": "busbar", "dev_eui": "aaaa"},
    {"id": "SEN-FAREND-R", "bus_id": "B9", "phase": "R", "placement": "far_end", "dev_eui": "bbbb"}])
PREMISES = pd.DataFrame({"household_id": ["h1"], "phase": ["R"], "priority_class": [1], "max_current_a": [10.0]})


class FakeDev:
    def __init__(self, *a, **k):
        self.idled, self.commands = [], []

    def idle(self, p):
        self.idled.append(p)

    def command(self, p, kw, wd):
        self.commands.append((p, kw))

    def close(self):
        pass


@pytest.fixture
def gw(tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "BUFFER_PATH", str(tmp_path / "b.sqlite"))
    monkeypatch.setattr(svc, "Inverters", FakeDev)
    monkeypatch.setattr(svc, "PremiseMeters", FakeDev)
    return svc.Gateway()


class Reg:   # the bits of a Registry that resume needs
    unit_by_phase, meter_unit_by_household = {"R": 1, "Y": 2, "B": 3}, {"h1": 1}
    sensors = SENSORS


def running(gw):
    ctl = Controller({p: BlockSpec(p, 60, 15) for p in "RYB"}, SENSORS, PREMISES, 250.0, 6.0, {p: 2e-4 for p in "RYB"})
    ctl.start_day(D, {p: [10.0] * 96 for p in "RYB"})
    gw.buffer.put_cache("start:k", {"registry": Reg(), "cached_at": time.time()})
    gw.ingestor = Ingestor(SENSORS)
    gw.run = svc.Run(run_id="r", plan_date=D, control=True, day_start=T(0), day_end=T(24), registry=Reg(),
                     controller=ctl, plan_kw={p: [1.0] * 96 for p in "RYB"}, plan_run_id="r", start_key="start:k")
    gw.run.inverters, gw.run.meters = FakeDev(), FakeDev()
    return gw.run


def up(eui, ts, supply=True):
    return f"leo/sensor/{eui}/up", json.dumps({"devEUI": eui, "fCnt": 1, "object": {
        "interval_s": 900, "batch_end": ts.isoformat(), "voltages_v": [240.0], "supply_present": supply}}).encode()


# ---- restart mid-day -----------------------------------------------------------------

def test_a_restarted_gateway_resumes_the_day_from_its_checkpoint(gw):
    run = running(gw)
    gw._on_uplink(*up("bbbb", T(19, 30)))
    gw._on_event("leo/sensor/aaaa/event", json.dumps({"devEUI": "aaaa", "fCnt": 1, "object": {
        "event": "power_fail", "ts": T(19, 40).isoformat(), "last_voltage_v": 238.0}}).encode())
    run.last_tick, run.soc, run.pending = T(19, 45), {"R": 0.61, "Y": 0.6, "B": 0.62}, {"R": (3.0, None)}
    gw._checkpoint(run)

    out = gw._simulate_restart()                         # memory wiped, disk kept
    assert out["resumed"] and out["last_tick"] == T(19, 45).isoformat()
    r = gw.run
    assert r is not run and r.run_id == "r" and r.last_tick == T(19, 45) and r.soc["R"] == 0.61
    assert r.controller.supply["SEN-BUSBAR-R"] is False   # it still knows the phase went down at 19:40
    assert r.inverters is not run.inverters               # reconnected to the devices
    assert gw.ingestor.last_seen["SEN-FAREND-R"] == T(19, 30)
    gw._on_uplink(*up("bbbb", T(19, 30)))                 # a repeat of what it saw before the crash is still dropped
    assert gw.ingestor.rejected["duplicate_or_stale"] == 1
    assert r.supply_clock.accept("SEN-BUSBAR-R", T(19, 40)) and not r.supply_clock.accept("SEN-BUSBAR-R", T(19, 0))


def test_no_resume_without_a_fresh_checkpoint(gw):
    assert gw._resume() == {"resumed": False, "why": "no checkpoint"}
    run = running(gw)
    gw._checkpoint(run)
    st = gw.buffer.get_cache("checkpoint")
    st["saved_at"] -= 7 * 3600                            # saved 7 h ago
    gw.buffer.put_cache("checkpoint", st)
    gw.run = None
    assert not gw._resume()["resumed"] and gw.run is None and gw.buffer.get_cache("checkpoint") is None


def test_stopping_a_run_clears_its_checkpoint(gw):
    run = running(gw)
    gw._checkpoint(run)
    gw._stop_run()
    assert gw.buffer.get_cache("checkpoint") is None and gw._resume()["resumed"] is False


# ---- a sensor whose clock is wrong ---------------------------------------------------

def test_a_sensor_clock_running_ahead_is_rejected_and_cannot_silence_it(gw):
    run = running(gw)
    run.last_tick = T(12)
    with pytest.raises(IngestError) as e:
        gw._on_uplink(*up("aaaa", T(12) + timedelta(days=3)))        # three days ahead
    assert e.value.reason == "future_timestamp"
    gw._on_uplink(*up("aaaa", T(12, 15)))                            # the next correct reading still counts
    assert gw.ingestor.latest["SEN-BUSBAR-R"].batch_end == T(12, 15)
    with pytest.raises(IngestError):
        gw._on_event("leo/sensor/aaaa/event", json.dumps({"devEUI": "aaaa", "fCnt": 2, "object": {
            "event": "power_fail", "ts": (T(12) + timedelta(hours=5)).isoformat(), "last_voltage_v": 1.0}}).encode())
    assert gw.ingestor.rejected["future_timestamp"] == 2


# ---- a plan withdrawn after the day started ------------------------------------------

def test_withdrawn_plan_halts_the_batteries_and_the_record_says_so(gw):
    run = running(gw)
    run.last_tick = T(18)
    gw._set_halted("r", True)
    assert run.halted and run.inverters.idled == ["R", "Y", "B"]
    gw._set_halted("r", True)                                         # repeated check: nothing more happens
    assert len([1 for _, t, _ in gw.buffer.batch(50) if t == "mode_transition"]) == 1
    gw._set_halted("r", False)
    rows = [r for _, t, r in gw.buffer.batch(50) if t == "mode_transition"]
    assert [(r["from_mode"], r["to_mode"]) for r in rows] == [("normal", "idle"), ("idle", "normal")]
    assert "withdrawn" in rows[0]["reason"] and not run.halted


def test_a_halted_phase_on_backup_keeps_its_island_up(gw):
    run = running(gw)
    run.last_tick = T(19, 40)
    run.controller.outage = svc.Controller.__init__.__globals__["_Outage"](T(19, 40), "upstream", "x", False, ["R"], None)
    gw._set_halted("r", True)
    assert run.inverters.idled == ["Y", "B"]


def test_watch_plan_follows_the_operator_decision(gw, monkeypatch):
    conn, args = open_leo_test()
    try:
        drop_run(conn, "zz_watch")
        with conn.cursor() as cur:
            cur.execute("INSERT INTO run (run_id,scenario,leo_enabled,seed,sim_start,sim_end) VALUES ('zz_watch','t',TRUE,0,%s,%s)",
                        (T(0), T(24)))
            for p in "RYB":
                for i in range(1, 97):
                    cur.execute("INSERT INTO plan (run_id,plan_date,phase,ts_end,setpoint_kw,mode,planner,reserve_kwh,approved_at,approved_by)"
                                " VALUES ('zz_watch',%s,%s,%s,1,'normal','rules',0,now(),'op')", (D, p, T(0) + timedelta(minutes=15 * i)))
        conn.commit()
        assert svc.plan_is_approved(conn, "zz_watch", D) is True
        assert svc.plan_is_approved(conn, "no-such-run", D) is False

        monkeypatch.setattr(svc, "db_connect", lambda: __import__("psycopg2").connect(dbname="leo_test", **args))
        run = running(gw)
        run.plan_run_id, run.last_tick = "zz_watch", T(18)
        gw._watch_plan()
        assert gw.jobs.empty() and not run.halted                      # still approved: nothing to do
        with conn.cursor() as cur:                                       # the operator withdraws it
            cur.execute("UPDATE plan SET approved_at = NULL, approved_by = NULL WHERE run_id = 'zz_watch'")
        conn.commit()
        gw._watch_plan()
        fn, a, _ = gw.jobs.get_nowait()
        fn(*a)
        assert run.halted and run.inverters.idled == ["R", "Y", "B"]
        gw._watch_plan()                                                 # already halted: no second job
        assert gw.jobs.empty()
        with conn.cursor() as cur:                                       # approved again
            cur.execute("UPDATE plan SET approved_at = now(), approved_by = 'op' WHERE run_id = 'zz_watch'")
        conn.commit()
        gw._watch_plan()
        fn, a, _ = gw.jobs.get_nowait()
        fn(*a)
        assert not run.halted
    finally:
        drop_run(conn, "zz_watch")
        conn.close()
        if gw._watch_conn is not None:
            gw._watch_conn.close()


# ---- a cached plan that is too old to trust ------------------------------------------

def test_a_stale_cached_plan_is_refused_offline(gw):
    key = f"start:r:{D}:None:None:True"
    gw.buffer.put_cache(key, {"registry": Reg(), "cached_at": time.time() - 72 * 3600})
    gw.uplink.set_link(False)
    with pytest.raises(svc.CloudUnavailable, match="72 h old"):
        gw._start_run("r", D, None, None, True)
    gw.buffer.put_cache(key, {"registry": Reg(), "cached_at": time.time() - 3600})     # an hour old is fine to check
    with pytest.raises(Exception) as e:                                                 # (no real plan in the fake bundle)
        gw._start_run("r", D, None, None, True)
    assert "old" not in str(e.value)
