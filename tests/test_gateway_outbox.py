"""A7: the gateway records locally and delivers to the cloud when it can
(gateway/store.py). Real SQLite buffer, real Postgres (the leo_test database)."""

import json
import threading
import time
from datetime import datetime, timedelta, timezone

import psycopg2
import pytest

from gateway.store import Buffer, Uplink, flush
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
def run(cloud):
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


def test_rows_survive_a_gateway_restart_and_arrive_in_order(tmp_path, run):
    c, connect = run
    path = str(tmp_path / "buf.sqlite")
    buf = Buffer(path)
    fill(buf)
    buf.close()                                    # the gateway process dies with rows unsent
    buf = Buffer(path)
    assert buf.pending() == 24 and [r[0] for r in buf.batch(100)] == sorted(r[0] for r in buf.batch(100))
    assert flush(buf, connect) == 24 and buf.pending() == 0
    assert all(count(c, t) == 4 for t in TABLES)


def test_resending_after_a_crash_never_duplicates(tmp_path, run):
    """The cloud commits, then the gateway dies before deleting the rows: the next
    attempt sends them again, and the cloud must end up with exactly one of each."""
    c, connect = run
    buf = Buffer(str(tmp_path / "buf.sqlite"))
    fill(buf)
    rows = buf.batch(100)
    flush(buf, connect)
    for _, tbl, row in rows:                       # what the retry would send
        buf.add(tbl, row)
    assert flush(buf, connect) == 24
    assert all(count(c, t) == 4 for t in TABLES)


def test_link_down_queues_then_catches_up_in_order(tmp_path, run):
    c, connect = run
    buf = Buffer(str(tmp_path / "buf.sqlite"))
    up = Uplink(buf, connect)
    up.set_link(False)
    fill(buf, 2)
    up.try_once()
    assert buf.pending() == 12 and count(c, "dispatch") == 0 and up.delivered == 0
    fill(buf, 4)                                    # keeps recording while cut
    up.try_once()
    assert buf.pending() == 36
    up.set_link(True)
    up.try_once()
    assert buf.pending() == 0 and up.delivered == 36 and up.last_error is None
    assert count(c, "dispatch") == 4                # the repeated intervals collapsed, nothing lost


def test_real_connection_failure_backs_off_and_recovers(tmp_path, run):
    c, connect = run
    buf = Buffer(str(tmp_path / "buf.sqlite"))
    state = {"down": True}

    def flaky():
        if state["down"]:
            raise psycopg2.OperationalError("could not connect to server")
        return connect()

    up = Uplink(buf, flaky)
    fill(buf, 2)
    up.try_once()
    assert buf.pending() == 12 and "could not connect" in up.last_error and not up.connected()
    state["down"] = False
    up.set_link(True)                               # resets the back-off
    up.try_once()
    assert buf.pending() == 0 and up.connected() and count(c, "event") == 2


def test_a_row_the_cloud_rejects_does_not_block_the_rest(tmp_path, run):
    c, connect = run
    buf = Buffer(str(tmp_path / "buf.sqlite"))
    fill(buf, 1)
    buf.add("dispatch", dict(run_id=RUN, block_id="NO-SUCH-BLOCK", ts_end=T0, setpoint_kw=1, actual_kw=1,
                             soc_after=0.5, mode="idle", rule_triggered=None))
    fill(buf, 1)
    flush(buf, connect)
    assert buf.pending() == 0 and buf.dead_count() == 1 and count(c, "dispatch") == 1


def test_background_uplink_thread_drains(tmp_path, run):
    c, connect = run
    buf = Buffer(str(tmp_path / "buf.sqlite"))
    up = Uplink(buf, connect)
    up.start()
    try:
        fill(buf, 3)
        up.wake.set()
        assert up.drain(10)
        assert count(c, "battery_telemetry") == 3
        up.set_link(False)
        fill(buf, 3)
        assert not up.drain(0.5)                    # cut: nothing leaves
    finally:
        up.stop()
        up.join(3)


def test_cached_start_bundle_round_trips(tmp_path):
    buf = Buffer(str(tmp_path / "buf.sqlite"))
    assert buf.get_cache("k") is None
    buf.put_cache("k", {"plan_rows": [("R", T0, 5.0, T0, "op")], "n": 1})
    assert Buffer(str(tmp_path / "buf.sqlite")).get_cache("k")["plan_rows"][0][2] == 5.0


def test_threads_can_write_while_flushing(tmp_path, run):
    c, connect = run
    buf = Buffer(str(tmp_path / "buf.sqlite"))
    up = Uplink(buf, connect)
    up.start()
    stop = threading.Event()

    def writer():
        i = 0
        while not stop.is_set() and i < 200:
            buf.add("battery_telemetry", dict(run_id=RUN, block_id="ZZ-B", ts=T0 + timedelta(seconds=i), soc=0.5,
                                              power_kw=0, voltage_v=240, grid_present=True, alarm_bits=0))
            i += 1
            time.sleep(0.002)
    t = threading.Thread(target=writer)
    t.start()
    t.join()
    try:
        assert up.drain(10) and count(c, "battery_telemetry") == 200
    finally:
        up.stop()
        up.join(3)
