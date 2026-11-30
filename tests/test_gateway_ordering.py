"""A7: late, duplicated and out-of-order reports, and a full local buffer.
The real gateway handlers are fed MQTT-style payloads; only the controller is a stub."""

import json
from datetime import datetime, timedelta, timezone

import pandas as pd

import gateway.service as svc
from gateway.ingest import Ingestor, SupplyClock
from gateway.store import Buffer

SENSORS = pd.DataFrame([{"id": "SEN-BUSBAR-R", "bus_id": "B0", "phase": "R", "placement": "busbar", "dev_eui": "aaaa"}])
D0 = datetime(2026, 4, 27, tzinfo=timezone.utc)
T = lambda h, m=0: D0 + timedelta(hours=h, minutes=m)  # noqa: E731


def test_supply_clock_newest_wins_equal_accepted():
    c = SupplyClock()
    assert c.accept("s", T(19, 40)) and c.accept("s", T(21, 10)) and c.accept("s", T(21, 10))
    assert not c.accept("s", T(19, 40)) and c.stale == 1
    assert c.accept("other", T(1))                     # per sensor


class StubController:
    def __init__(self):
        self.supply = {}

    def set_supply(self, sensor_id, present):
        self.supply[sensor_id] = present


def gateway(tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "BUFFER_PATH", str(tmp_path / "b.sqlite"))
    g = svc.Gateway()
    g.ingestor = Ingestor(SENSORS)
    g.run = svc.Run(run_id="r", plan_date=D0.date(), control=True, day_start=D0, day_end=D0 + timedelta(days=1),
                    registry=None, controller=StubController())
    return g


def event(kind, ts):
    return "leo/sensor/aaaa/event", json.dumps({"devEUI": "aaaa", "fCnt": 1, "object": {
        "event": kind, "ts": ts.isoformat(), "last_voltage_v": 0 if kind == "power_fail" else None}}).encode()


def uplink(ts, supply):
    return "leo/sensor/aaaa/up", json.dumps({"devEUI": "aaaa", "fCnt": 1, "object": {
        "interval_s": 900, "batch_end": ts.isoformat(), "voltages_v": [240.0], "supply_present": supply,
        "active_power_kw": 5.0}}).encode()


def test_a_late_power_fail_does_not_undo_a_newer_restore(tmp_path, monkeypatch):
    g = gateway(tmp_path, monkeypatch)
    g._on_event(*event("power_fail", T(19, 40)))
    g._on_event(*event("power_restore", T(21, 10)))
    assert g.run.controller.supply["SEN-BUSBAR-R"] is True
    g._on_event(*event("power_fail", T(19, 40)))        # the 19:40 fail arrives again, late
    assert g.run.controller.supply["SEN-BUSBAR-R"] is True and g.run.supply_clock.stale == 1
    # it still happened, so it is still on the record (the cloud skips the exact repeat)
    assert g.buffer.pending() == 2


def test_a_late_uplink_does_not_undo_a_newer_event(tmp_path, monkeypatch):
    g = gateway(tmp_path, monkeypatch)
    g._on_event(*event("power_fail", T(19, 40)))
    g._on_uplink(*uplink(T(19, 30), True))              # a batch from before the fail, delivered late
    assert g.run.controller.supply["SEN-BUSBAR-R"] is False
    g._on_uplink(*uplink(T(19, 45), False))
    assert g.run.controller.supply["SEN-BUSBAR-R"] is False
    g._on_event(*event("power_restore", T(21, 10)))
    assert g.run.controller.supply["SEN-BUSBAR-R"] is True


def test_event_and_uplink_at_the_same_instant_both_apply(tmp_path, monkeypatch):
    g = gateway(tmp_path, monkeypatch)
    g._on_uplink(*uplink(T(19, 30), True))
    g._on_event(*event("power_fail", T(19, 30)))
    assert g.run.controller.supply["SEN-BUSBAR-R"] is False


def test_full_buffer_sheds_old_telemetry_never_events_or_dispatch(tmp_path):
    buf = Buffer(str(tmp_path / "b.sqlite"), max_rows=1000)
    buf.add("event", dict(run_id="r", ts=T(1), kind="grid_loss", scope="upstream", source="gateway", payload="{}"))
    buf.add("dispatch", dict(run_id="r", block_id="B", ts_end=T(1), setpoint_kw=1, actual_kw=1, soc_after=.5, mode="normal", rule_triggered=None))
    for i in range(2000):
        buf.add("sensor_reading", dict(run_id="r", sensor_id="s", ts_end=T(1) + timedelta(seconds=i), voltage_v=240, supply_present=True))
    assert buf.dropped > 0 and buf.pending() <= 1000 + 500
    tables = [t for _, t, _ in buf.batch(5000)]
    assert tables.count("event") == 1 and tables.count("dispatch") == 1
    newest = [r["ts_end"] for _, t, r in buf.batch(5000) if t == "sensor_reading"]
    assert newest[-1] == (T(1) + timedelta(seconds=1999)).isoformat()      # the newest telemetry survived
