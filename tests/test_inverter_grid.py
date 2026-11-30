"""The inverters' wired grid-present reading as a second way to know the grid has gone (gateway/controller.py)."""

from datetime import datetime, timedelta, timezone

import pandas as pd

import gateway.service as svc
from gateway.controller import INVERTER_CONFIRM, BlockSpec, Controller
from tests.gateway_fixtures import FakeDev, running

T = lambda m: datetime(2026, 4, 27, 19, tzinfo=timezone.utc) + timedelta(minutes=m)  # noqa: E731
SOC = {p: 0.8 for p in "RYB"}
SENSORS = pd.DataFrame([{"id": f"SEN-{pl}-{p}", "bus_id": f"B-{pl}-{p}", "phase": p, "placement": pl, "dev_eui": f"{pl}{p}"}
                        for p in "RYB" for pl in ("busbar", "far_end")])
PREMISES = pd.DataFrame({"household_id": ["h1", "h2"], "phase": ["R", "Y"], "priority_class": [1, 1], "max_current_a": [10.0, 10.0]})


def ctl():
    c = Controller({p: BlockSpec(p, 60, 15) for p in "RYB"}, SENSORS, PREMISES, 250.0, 6.0, {p: 2e-4 for p in "RYB"})
    c.start_day("2026-04-27", {p: [10.0] * 96 for p in "RYB"})
    return c


def kinds(out):
    return [e.kind for e in out.events]


def test_a_silent_radio_does_not_hide_a_grid_loss_the_inverters_can_see():
    c = ctl()
    assert c.on_tick(T(0), SOC).events == []
    assert c.set_inverter_grid("R", False) is False                    # one look: not believed yet (a glitch is possible)
    assert kinds(c.on_tick(T(1), SOC)) == []
    assert c.set_inverter_grid("R", False) is True and INVERTER_CONFIRM == 2   # the second in a row
    out = c.on_tick(T(2), SOC)
    assert kinds(out)[:2] == ["grid_loss", "backup_start"]
    loss = out.events[0]
    assert loss.scope == "phase:R" and loss.payload["detected_by"] == ["INV-R"]       # no sensor said a word
    assert c.mode.mode == "backup" and c.islanded_phases() == ["R"]


def test_all_three_inverters_losing_the_grid_is_an_upstream_loss():
    c = ctl()
    for _ in range(2):
        for p in "RYB":
            c.set_inverter_grid(p, False)
    out = c.on_tick(T(0), SOC)
    assert out.events[0].scope == "upstream" and out.events[0].payload["detected_by"] == ["INV-R", "INV-Y", "INV-B"]


def test_a_sensor_agreeing_with_the_inverter_makes_it_believed_at_once():
    c = ctl()
    c.set_supply("SEN-busbar-R", False)
    assert c.set_inverter_grid("R", False) is True                     # corroborated: no waiting for a second look
    out = c.on_tick(T(0), SOC)
    assert kinds(out)[0] == "grid_loss" and out.events[0].payload["detected_by"] == ["SEN-busbar-R", "INV-R"]


def test_one_glitched_reading_is_ignored():
    c = ctl()
    c.set_inverter_grid("R", False)
    c.set_inverter_grid("R", True)                                     # the next look says the grid is there
    c.set_inverter_grid("R", False)
    assert c.on_tick(T(0), SOC).events == [] and c.mode.mode == "normal"      # still not two in a row


def test_power_returning_is_seen_by_the_inverter_even_if_the_sensors_never_speak_again():
    c = ctl()
    for _ in range(2):
        c.set_inverter_grid("R", False)
    c.on_tick(T(0), SOC)
    assert c.set_inverter_grid("R", True) is True
    out = c.on_tick(T(30), SOC)
    assert kinds(out)[0] == "grid_return" and c.outage is None


def test_sensors_that_went_dark_with_the_outage_are_cleared_by_the_inverters_return_and_correct_themselves_later():
    c = ctl()
    for sid in ("SEN-busbar-R", "SEN-far_end-R"):
        c.set_supply(sid, False)                                       # they reported loss, then the radio died
    c.set_inverter_grid("R", False)
    c.on_tick(T(0), SOC)
    c.set_inverter_grid("R", True)
    assert kinds(c.on_tick(T(30), SOC))[0] == "grid_return"            # not stuck in an outage nobody can end
    c.set_supply("SEN-far_end-R", False)                               # a sensor still dark says so when it can
    assert c.supply["SEN-far_end-R"] is False


def test_an_inverter_that_says_the_grid_is_there_changes_nothing():
    c = ctl()
    for _ in range(5):
        assert c.set_inverter_grid("R", True) is False
    c.set_supply("SEN-far_end-R", False)                                # a local fault the busbar does not share
    out = c.on_tick(T(0), SOC)
    assert out.events[0].scope.startswith("local:") if out.events else True
    assert c.inv_grid["R"] is True


def test_a_checkpoint_from_before_the_inverter_signal_still_loads():
    import pickle
    c = ctl()
    for attr in ("inv_grid", "_inv_absent", "_sensors_of"):
        del c.__dict__[attr]
    back = pickle.loads(pickle.dumps(c))
    assert back.inv_grid == {p: True for p in "RYB"} and back.set_inverter_grid("R", True) is False


# ---- in the gateway: between ticks --------------------------------------------------------------------

class GridInverters(FakeDev):
    def __init__(self, present):
        super().__init__()
        self.present = present

    def read_telemetry(self, phase):
        import gateway.devices as devices
        return devices.InverterTelemetry(soc=0.8, power_kw=0.0, voltage_v=240.0, grid_present=self.present.get(phase, True),
                                         alarm_bits=0, backup_kw=0.0)


def test_the_gateway_polls_the_inverters_between_ticks_and_asks_for_a_tick_when_the_grid_goes(gw, monkeypatch):
    run = running(gw)
    run.inverters = GridInverters({"R": False})
    gw._poll_busy = True
    gw._poll_inverters()
    assert gw._event_pending is False and gw._poll_busy is False        # one look: nothing believed, no tick wanted
    gw._poll_inverters()
    assert gw._event_pending is True and run.controller.inv_grid["R"] is False      # believed after the second: tick now


def test_a_poll_that_cannot_reach_the_inverters_learns_nothing_and_does_not_raise(gw):
    run = running(gw)

    class Dead(FakeDev):
        def read_telemetry(self, p):
            raise svc.DeviceError("unreachable")

    run.inverters = Dead()
    gw._poll_inverters()
    assert gw._event_pending is False and run.controller.inv_grid == {p: True for p in "RYB"}


def test_a_control_tick_feeds_the_same_signal(gw):
    run = running(gw)
    run.inverters = GridInverters({"R": False})
    run.last_tick = T(0)
    gw._control_tick(run, T(15), 0.25)
    run.last_tick = T(15)
    gw._control_tick(run, T(30), 0.25)
    assert run.controller.mode.mode == "backup" and "R" in run.controller.islanded_phases()   # (the fixture has sensors on R only)
    kinds_ = [r["kind"] for _, t, r in gw.buffer.batch(200) if t == "event"]
    assert "grid_loss" in kinds_
