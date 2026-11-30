"""Shared fixtures for the gateway tests, loaded as a pytest plugin from conftest.py."""

import json
import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import psycopg2
import pytest

import gateway.service as svc
from gateway.controller import BlockSpec, Controller
from gateway.devices import MeterReading
from gateway.ingest import Ingestor
from tests.conftest import drop_run, open_leo_test

RUN = "zz_test_outbox"
T0 = datetime(2026, 4, 27, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def cloud():
    c, args = open_leo_test()
    with c.cursor() as cur:
        drop_run(c, RUN)
        cur.execute("DELETE FROM battery_block WHERE id = 'ZZ-B'")
        cur.execute("DELETE FROM sensor WHERE id = 'zz-s'")
        cur.execute("DELETE FROM household WHERE id = 'zz-ob-h'")
        cur.execute("DELETE FROM bus WHERE id = 'zz-ob-root'")
        cur.execute("DELETE FROM neighbourhood WHERE id = 'zzob'")
        cur.execute("INSERT INTO neighbourhood (id,name,dt_id,centroid_lat,centroid_lon,transformer_kva) VALUES ('zzob','zz','DT-ZZOB',0,0,100)")
        cur.execute("INSERT INTO bus (id,neighbourhood_id,lat,lon,is_transformer) VALUES ('zz-ob-root','zzob',0,0,TRUE)")
        cur.execute("INSERT INTO household (id,bus_id,phase,sanctioned_load_kw) VALUES ('zz-ob-h','zz-ob-root','R',3)")
        cur.execute("INSERT INTO sensor (id,bus_id,phase,placement,dev_eui) VALUES ('zz-s','zz-ob-root','R','busbar','zzeui')")
        cur.execute("INSERT INTO battery_block (id,phase,unit_id,capacity_kwh,power_kw) VALUES ('ZZ-B','R',91,60,15) ON CONFLICT DO NOTHING")
    c.commit()
    yield c, args
    drop_run(c, RUN)
    with c.cursor() as cur:
        cur.execute("DELETE FROM battery_block WHERE id = 'ZZ-B'")
        cur.execute("DELETE FROM sensor WHERE id = 'zz-s'")
        cur.execute("DELETE FROM household WHERE id = 'zz-ob-h'")
        cur.execute("DELETE FROM bus WHERE id = 'zz-ob-root'")
        cur.execute("DELETE FROM neighbourhood WHERE id = 'zzob'")
    c.commit()
    c.close()


@pytest.fixture
def cloud_run(cloud):
    c, args = cloud
    drop_run(c, RUN)
    with c.cursor() as cur:
        cur.execute("INSERT INTO run (run_id,scenario,leo_enabled,seed,sim_start,sim_end) VALUES (%s,'t',TRUE,0,%s,%s)",
                    (RUN, T0, T0 + timedelta(days=1)))
    c.commit()
    return c, (lambda: psycopg2.connect(dbname="leo_test", **args))


def count(c, table):
    c.rollback()
    with c.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {table} WHERE run_id = %s", (RUN,))
        return cur.fetchone()[0]


def fill(buf, n=4):
    """n intervals of everything the gateway records."""
    for i in range(n):
        ts = T0 + timedelta(minutes=15 * i)
        buf.add("sensor_reading", dict(run_id=RUN, sensor_id="zz-s", ts_end=ts, voltage_v=238.0, supply_present=True))
        buf.add("battery_telemetry", dict(run_id=RUN, block_id="ZZ-B", ts=ts, soc=0.8, power_kw=10.0, voltage_v=240.0,
                                          grid_present=True, alarm_bits=0))
        buf.add("dispatch", dict(run_id=RUN, block_id="ZZ-B", ts_end=ts, setpoint_kw=10.0, actual_kw=9.9, soc_after=0.79,
                                 mode="normal", rule_triggered=None))
        buf.add("premise_meter", dict(run_id=RUN, household_id="zz-ob-h", ts_end=ts, backup_kwh=0.1, current_a=2.0, limit_active=False))
        buf.add("mode_transition", dict(run_id=RUN, ts=ts, from_mode="idle", to_mode="normal", owner="C7", reason="t"))
        buf.add("event", dict(run_id=RUN, ts=ts, kind="power_fail", scope="phase:R", source="sensor",
                              payload=json.dumps({"sensor_id": "zz-s", "last_voltage_v": 0})))


TABLES = ("sensor_reading", "battery_telemetry", "dispatch", "premise_meter", "mode_transition", "event")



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

    def set_limit(self, household, amps):
        pass

    def read_meter(self, household):
        return MeterReading(backup_kwh=0.0, current_a=0.0, limit_active=False)


@pytest.fixture
def gw(tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "BUFFER_PATH", str(tmp_path / "b.sqlite"))
    monkeypatch.setattr(svc, "Inverters", FakeDev)
    monkeypatch.setattr(svc, "PremiseMeters", FakeDev)
    return svc.Gateway()


class Reg:   # the bits of a Registry that resume needs
    unit_by_phase, meter_unit_by_household = {"R": 1, "Y": 2, "B": 3}, {"h1": 1}
    sensors, premises, nominal_v_ln = SENSORS, PREMISES, 250.0
    dt_id = "zzn"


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

