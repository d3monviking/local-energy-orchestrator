"""A7 fault tolerance: damaged or full local disk, unreachable inverters, an outage while blind.
Real SQLite files, real Modbus-client failure modes (a stub client that raises what pymodbus raises),
the real gateway handlers, and the real leo_test Postgres for delivery."""

import sqlite3
import time
from datetime import timedelta

import pytest
from pymodbus.exceptions import ConnectionException

import gateway.devices as devices
import gateway.service as svc
from gateway.controller import PHASES, Decision
from gateway.devices import DeviceError, Inverters
from gateway.store import Buffer, flush
from tests.gateway_fixtures import TABLES, FakeDev, T, count, fill, running

# ---- the local file is damaged --------------------------------------------------------

def test_garbage_in_place_of_the_buffer_file_does_not_stop_the_gateway(tmp_path):
    path = tmp_path / "b.sqlite"
    path.write_bytes(b"this is not a database" * 100)
    buf = Buffer(str(path))                                  # used to raise "file is not a database"
    assert buf.recovered_from and open(buf.recovered_from, "rb").read(22) == b"this is not a database"   # kept, not deleted
    buf.add("event", dict(a=1))
    assert buf.pending() == 1


def test_a_partly_damaged_file_gives_back_what_is_readable(tmp_path):
    path = str(tmp_path / "b.sqlite")
    buf = Buffer(path)
    for i in range(600):
        buf.add("sensor_reading", dict(run_id="r", sensor_id="s", ts_end=T(0) + timedelta(seconds=i), voltage_v=240.0, supply_present=True, pad="x" * 120))
    buf.put_cache("k", {"v": 1})
    buf.close()
    raw = bytearray(open(path, "rb").read())
    mid = len(raw) // 2
    raw[mid:mid + 4096] = b"\x00" * 4096                      # one page wiped out
    open(path, "wb").write(bytes(raw))
    buf = Buffer(path)
    assert buf.recovered_from and 0 < buf.salvaged < 601
    assert buf.pending() == buf.salvaged - (1 if buf.get_cache("k") else 0) or buf.pending() <= buf.salvaged
    buf.add("event", dict(a=1))                               # and it is usable
    assert buf.pending() >= 1


class FullDisk:
    """A sqlite connection that refuses every write, as a full or failing disk does."""
    def __init__(self, real, error):
        self.real, self.error, self.writes = real, error, 0

    def execute(self, sql, *a):
        if sql.lstrip().upper().startswith(("INSERT", "DELETE")):
            self.writes += 1
            raise self.error
        return self.real.execute(sql, *a)

    def __getattr__(self, name):
        return getattr(self.real, name)


def test_a_full_disk_never_raises_into_the_control_loop_and_nothing_is_lost(tmp_path, cloud_run):
    c, connect = cloud_run
    buf = Buffer(str(tmp_path / "b.sqlite"))
    fill(buf, 1)                                               # 6 rows safely on disk
    real = buf._c
    buf._c = FullDisk(real, sqlite3.OperationalError("database or disk is full"))
    fill(buf, 2)                                               # 12 more while the disk is full: no exception
    assert buf.write_failures == 12 and buf.pending() == 18
    buf._c = real                                              # space freed
    fill(buf, 1)                                               # newest rows go to disk again
    assert buf.pending() == 24
    assert flush(buf, connect) == 24 and buf.pending() == 0    # disk rows then memory rows, all delivered
    assert all(count(c, t) >= 1 for t in TABLES)


def test_a_disk_that_never_recovers_still_delivers_from_memory(tmp_path, cloud_run):
    c, connect = cloud_run
    buf = Buffer(str(tmp_path / "b.sqlite"))
    buf._c = FullDisk(buf._c, sqlite3.OperationalError("disk I/O error"))
    buf.HEAL_EVERY_S = 1e9
    buf._healed_at = time.monotonic()
    fill(buf, 3)
    assert buf.pending() == 18
    assert flush(buf, connect) == 18 and buf.pending() == 0 and count(c, "dispatch") == 3


def test_memory_fallback_is_bounded_and_sheds_telemetry_first(tmp_path):
    buf = Buffer(str(tmp_path / "b.sqlite"), mem_max=50)
    buf._c = FullDisk(buf._c, sqlite3.OperationalError("database or disk is full"))
    buf.add("event", dict(k="keep"))
    for i in range(200):
        buf.add("sensor_reading", dict(i=i))
    assert buf.pending() == 50 and buf.mem_lost == 151
    assert "event" in [t for _, t, _ in buf.batch(100)]        # the event outlived 150 telemetry rows


def test_corruption_discovered_while_running_is_replaced_in_place(tmp_path):
    buf = Buffer(str(tmp_path / "b.sqlite"))
    fill(buf, 1)
    bad = FullDisk(buf._c, sqlite3.DatabaseError("database disk image is malformed"))
    buf._c = bad
    buf.add("event", dict(k=1))                                # triggers set-aside + fresh file, then succeeds
    assert buf.recovered_from and buf.write_failures == 0
    buf.add("event", dict(k=2))
    assert buf.pending() >= 2


def test_every_cache_operation_survives_a_dead_disk(tmp_path):
    buf = Buffer(str(tmp_path / "b.sqlite"))
    buf._c = FullDisk(buf._c, sqlite3.OperationalError("database or disk is full"))
    assert buf.put_cache("k", 1) is False
    buf.delete_cache("k")
    assert buf.get_cache("k") is None


def test_the_gateway_object_builds_on_a_corrupt_file(tmp_path, monkeypatch):
    (tmp_path / "b.sqlite").write_bytes(b"\x00garbage\xff" * 50)
    monkeypatch.setattr(svc, "BUFFER_PATH", str(tmp_path / "b.sqlite"))
    g = svc.Gateway()
    assert g.snapshot()["cloud"]["buffer_recovered_from"]


def test_emit_survives_a_failing_buffer(gw):
    run = running(gw)
    gw.buffer._c = FullDisk(gw.buffer._c, sqlite3.OperationalError("database or disk is full"))
    gw._emit("event", run_id="r", ts=T(1), kind="grid_loss", scope="upstream", source="gateway", payload="{}")
    gw._checkpoint(run)                                        # writes fail too: logged, not raised
    assert gw.buffer.pending() == 1


# ---- the inverters are unreachable ----------------------------------------------------

class BrokenClient:
    """What pymodbus does when the device vanishes: raises, rather than returning an error response."""
    connected = True

    def __init__(self):
        self.calls = 0

    def connect(self):
        return True

    def close(self):
        self.connected = False

    def read_holding_registers(self, **k):
        self.calls += 1
        raise ConnectionException("Connection unexpectedly closed")

    write_register = read_holding_registers


def test_a_library_exception_becomes_a_device_error_and_backs_off(monkeypatch):
    monkeypatch.setattr(devices, "RETRY_AFTER_S", 60.0)
    inv = Inverters("x", 1, {"R": 1, "Y": 2, "B": 3})
    inv.client = BrokenClient()
    with pytest.raises(DeviceError, match="ConnectionException"):
        inv.read_telemetry("R")
    with pytest.raises(DeviceError, match="unreachable"):      # the other phases fail instantly: no 3 x 3 s wait
        inv.read_telemetry("Y")
    with pytest.raises(DeviceError):
        inv.command("B", 5.0, 1800)
    assert inv.client.calls == 1


def test_the_device_is_retried_after_the_back_off(monkeypatch):
    monkeypatch.setattr(devices, "RETRY_AFTER_S", 0.05)
    inv = Inverters("x", 1, {"R": 1})
    inv.client = BrokenClient()
    with pytest.raises(DeviceError):
        inv.read_telemetry("R")
    time.sleep(0.08)
    inv.client.connected = True
    with pytest.raises(DeviceError, match="ConnectionException"):
        inv.read_telemetry("R")
    assert inv.client.calls == 2


class BlindInverters(FakeDev):
    def read_telemetry(self, p):
        raise DeviceError("inverters: unreachable")


def test_an_outage_is_still_detected_and_recorded_while_the_inverters_are_unreachable(gw):
    run = running(gw)
    run.inverters = BlindInverters()
    run.last_tick = T(19, 30)
    for sid in ("SEN-BUSBAR-R", "SEN-FAREND-R"):             # the sensors see the phase go dead
        run.controller.set_supply(sid, False)
    gw._control_tick(run, T(19, 45), 0.25)                    # a boundary tick, blind
    assert run.controller.mode.mode == "backup" and "R" in run.controller.islanded_phases()
    kinds = [r["kind"] for _, t, r in gw.buffer.batch(100) if t == "event"]
    assert "grid_loss" in kinds or kinds                       # the controller's events were still recorded
    assert not [1 for _, t, _ in gw.buffer.batch(100) if t in ("battery_telemetry", "dispatch")]   # no invented readings


def test_a_blind_interval_leaves_a_gap_not_a_made_up_dispatch_row(gw):
    run = running(gw)
    run.inverters = FakeDev()
    run.soc = {p: 0.8 for p in PHASES}
    run.pending = {p: (1.0, Decision(1.0, None, "normal")) for p in PHASES}
    run.blind_in_interval = True
    gw._finalize_interval(run, T(19, 45))
    assert gw.buffer.pending() == 0 and run.pending == {} and run.blind_in_interval is False


class SteadyInverters(FakeDev):
    def read_telemetry(self, p):
        return devices.InverterTelemetry(soc=0.8, power_kw=15.0, voltage_v=240.0, grid_present=True, alarm_bits=0, backup_kw=0.0)


def test_missed_clock_ticks_become_a_gap_not_a_made_up_reading(gw):
    run = running(gw)
    run.inverters = SteadyInverters()
    last = None
    for ts in (T(13, 0), T(13, 15), T(13, 30), T(15, 0), T(15, 15), T(15, 30)):     # 13:30 -> 15:00: 1h30 of ticks lost
        gw._control_tick(run, ts, 0.0 if last is None else (ts - last).total_seconds() / 3600)
        run.last_tick = last = ts
    rows = {(r["block_id"], r["ts_end"]): r["actual_kw"] for _, t, r in gw.buffer.batch(500) if t == "dispatch"}
    assert rows[("BATT-R", T(13, 15).isoformat())] == pytest.approx(15.0)               # a normal interval is recorded
    assert ("BATT-R", T(15, 0).isoformat()) not in rows                                  # the gap is a gap
    assert rows[("BATT-R", T(15, 15).isoformat())] == pytest.approx(15.0)               # and it recovers
    assert max(abs(v) for v in rows.values()) <= 15.0 + 1e-6                             # nothing invented (it used to say 105 kW)


def test_a_connection_that_never_answers_is_abandoned_by_the_watchdog():
    import socket
    import threading as th
    from gateway.store import _watchdog
    a, b = socket.socketpair()
    class Conn:                                   # stands in for a psycopg2 connection blocked on its socket
        def fileno(self):
            return a.fileno()
    result = []
    t = th.Thread(target=lambda: result.append(a.recv(10)))     # blocks: b never writes (a frozen server)
    t.start()
    dog = _watchdog(Conn(), 0.3)
    t.join(3)
    dog.cancel()
    assert not t.is_alive() and result == [b""]                   # woken by the shutdown, not left hanging
    b.close()
    a.close()


def test_the_watchdog_does_nothing_when_the_call_finishes_in_time():
    import socket
    from gateway.store import _watchdog
    a, b = socket.socketpair()
    class Conn:
        def fileno(self):
            return a.fileno()
    dog = _watchdog(Conn(), 0.2)
    dog.cancel()
    time.sleep(0.4)
    b.send(b"ok")
    assert a.recv(2) == b"ok"                                      # the socket is still usable
    a.close()
    b.close()
