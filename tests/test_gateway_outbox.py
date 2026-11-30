"""A7: the gateway records locally and delivers to the cloud when it can
(gateway/store.py). Real SQLite buffer, real Postgres (the leo_test database)."""

import threading
import time
from datetime import timedelta

import psycopg2

from gateway.store import Buffer, Uplink, flush
from tests.gateway_fixtures import RUN, T0, TABLES, count, fill



def test_rows_survive_a_gateway_restart_and_arrive_in_order(tmp_path, cloud_run):
    c, connect = cloud_run
    path = str(tmp_path / "buf.sqlite")
    buf = Buffer(path)
    fill(buf)
    buf.close()                                    # the gateway process dies with rows unsent
    buf = Buffer(path)
    assert buf.pending() == 24 and [r[0] for r in buf.batch(100)] == sorted(r[0] for r in buf.batch(100))
    assert flush(buf, connect) == 24 and buf.pending() == 0
    assert all(count(c, t) == 4 for t in TABLES)


def test_resending_after_a_crash_never_duplicates(tmp_path, cloud_run):
    """The cloud commits, then the gateway dies before deleting the rows: the next
    attempt sends them again, and the cloud must end up with exactly one of each."""
    c, connect = cloud_run
    buf = Buffer(str(tmp_path / "buf.sqlite"))
    fill(buf)
    rows = buf.batch(100)
    flush(buf, connect)
    for _, tbl, row in rows:                       # what the retry would send
        buf.add(tbl, row)
    assert flush(buf, connect) == 24
    assert all(count(c, t) == 4 for t in TABLES)


def test_link_down_queues_then_catches_up_in_order(tmp_path, cloud_run):
    c, connect = cloud_run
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


def test_real_connection_failure_backs_off_and_recovers(tmp_path, cloud_run):
    c, connect = cloud_run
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


def test_a_row_the_cloud_rejects_does_not_block_the_rest(tmp_path, cloud_run):
    c, connect = cloud_run
    buf = Buffer(str(tmp_path / "buf.sqlite"))
    fill(buf, 1)
    buf.add("dispatch", dict(run_id=RUN, block_id="NO-SUCH-BLOCK", ts_end=T0, setpoint_kw=1, actual_kw=1,
                             soc_after=0.5, mode="idle", rule_triggered=None))
    fill(buf, 1)
    flush(buf, connect)
    assert buf.pending() == 0 and buf.dead_count() == 1 and count(c, "dispatch") == 1


def test_background_uplink_thread_drains(tmp_path, cloud_run):
    c, connect = cloud_run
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


def test_threads_can_write_while_flushing(tmp_path, cloud_run):
    c, connect = cloud_run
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
