"""Live mode: the gateway keeps its own time and runs its own days (gateway/clock.py, GATEWAY_AUTO_DAY).
A fake clock drives everything: no sleeping, no real network."""

import time
from datetime import date, datetime, timedelta, timezone

import pytest

import gateway.service as svc
from gateway.clock import SystemClock, floor_boundary

U = lambda h, m=0, s=0, d=27: datetime(2026, 4, d, h, m, s, tzinfo=timezone.utc)  # noqa: E731


def make_clock(**kw):
    ticks = []
    state = {"event": False, "c9": False}
    clock = SystemClock(ticks.append, grace_s=30, c9_period_s=60, needs_c9=lambda: state["c9"],
                        event_pending=lambda: state["event"], clear_event=lambda: state.update(event=False), **kw)
    return clock, ticks, state


def test_floor_boundary():
    assert floor_boundary(U(12, 14, 59)) == U(12, 0) and floor_boundary(U(12, 15)) == U(12, 15)


def test_a_boundary_tick_comes_once_after_the_wait_with_the_boundary_as_its_time():
    clock, ticks, _ = make_clock()
    for now in (U(12, 7, 10), U(12, 14, 59), U(12, 15, 0), U(12, 15, 29)):
        clock.step(now)
    assert ticks == []                                    # nothing for a boundary that passed before we started, and not yet due
    clock.step(U(12, 15, 30))
    clock.step(U(12, 15, 31))
    clock.step(U(12, 29, 59))
    assert ticks == [U(12, 15)]                           # exactly once, stamped with the boundary, not with 12:15:30
    clock.step(U(12, 30, 31))
    assert ticks == [U(12, 15), U(12, 30)]


def test_starting_just_after_a_boundary_still_acts_on_it_when_its_wait_is_over():
    clock, ticks, _ = make_clock()
    clock.step(U(12, 0, 5))
    clock.step(U(12, 0, 35))
    assert ticks == [U(12, 0)]


def test_a_sensor_event_gets_a_tick_at_once_except_just_after_a_boundary():
    clock, ticks, state = make_clock()
    clock.step(U(12, 5, 0))
    state["event"] = True
    clock.step(U(12, 5, 2))
    assert ticks == [U(12, 5, 2)] and state["event"] is False        # acted on in the same second it was seen
    clock.step(U(12, 14, 50))
    clock.step(U(12, 15, 5))                                         # the boundary's wait is on
    state["event"] = True
    clock.step(U(12, 15, 10))
    assert ticks == [U(12, 5, 2)]                                    # held back, or time would run backwards
    clock.step(U(12, 15, 31))
    assert ticks[1:] == [U(12, 15), U(12, 15, 31)]                   # the boundary first, then the event, in order
    assert ticks == sorted(ticks)


def test_time_never_goes_backwards_in_what_the_clock_emits():
    clock, ticks, state = make_clock()
    t = U(12, 0, 40)
    for k in range(3600):
        state["event"] = k % 97 == 0
        state["c9"] = k % 3 == 0
        clock.step(t + timedelta(seconds=k))
    assert ticks == sorted(ticks) and len(set(ticks)) == len(ticks)


def test_the_outage_logic_runs_every_minute_outside_normal_mode_and_not_in_normal_mode():
    clock, ticks, state = make_clock()
    clock.step(U(12, 5, 0))
    for s in range(1, 200):
        clock.step(U(12, 5, 0) + timedelta(seconds=s))
    assert ticks == []                                               # normal mode: nothing between boundaries
    state["c9"] = True
    for s in range(200, 400):
        clock.step(U(12, 5, 0) + timedelta(seconds=s))
    assert len(ticks) == 4 and all((b - a).total_seconds() >= 60 for a, b in zip(ticks, ticks[1:]))


def test_a_box_that_was_suspended_for_hours_emits_one_tick_not_a_replay():
    clock, ticks, _ = make_clock()
    clock.step(U(12, 0, 40))
    clock.step(U(12, 15, 31))
    clock.step(U(15, 0, 45))
    assert ticks == [U(12, 15), U(15, 0)]


# ---- the day starts itself -----------------------------------------------------------------

@pytest.fixture
def live(gw, monkeypatch):
    monkeypatch.setattr(svc, "AUTO_DAY_RETRY_S", 0.0)
    calls = []
    outcome = {"control": True, "cloud": True}

    def fake_start(run_id, plan_date, plan_run_id, forecast_run_id, control, require_run=True):
        calls.append((run_id, plan_date, plan_run_id, forecast_run_id, control, require_run))
        if control and not outcome["control"]:
            raise svc.PlanNotApproved("the plan has not been approved")
        if not outcome["cloud"]:
            raise svc.CloudUnavailable("no cloud")
        gw.run = svc.Run(run_id=run_id, plan_date=plan_date, control=control, day_start=datetime.combine(plan_date, datetime.min.time(), tzinfo=timezone.utc),
                         day_end=datetime.combine(plan_date, datetime.min.time(), tzinfo=timezone.utc) + timedelta(days=1), registry=None)
        return {"approved_by": "op"}

    monkeypatch.setattr(gw, "_start_run", fake_start)
    gw.ticks = []
    monkeypatch.setattr(gw, "_process_tick", gw.ticks.append)
    gw.stopped = []
    monkeypatch.setattr(gw, "_stop_run", lambda drain=True: (gw.stopped.append(drain), setattr(gw, "run", None)))
    return gw, calls, outcome


@pytest.fixture(autouse=True)
def no_swallowed_errors(caplog):
    """_auto_day logs an exception and carries on (it must never kill the gateway): a test must not pass over one."""
    yield
    assert not [r for r in caplog.records if "automatic day handling failed" in r.getMessage()]


def test_the_gateway_starts_the_days_run_by_itself_under_control_when_the_plan_is_approved(live):
    gw, calls, _ = live
    gw._auto_day(U(0, 0, 40))
    assert gw.ticks == [U(0, 0)]                      # and the day's first interval gets its decision
    assert calls == [("live-2026-04-27", date(2026, 4, 27), "live-2026-04-27", "live-2026-04-27", True, False)]
    assert gw.run.control
    rows = [(t, r) for _, t, r in gw.buffer.batch(10)]
    assert rows[0][0] == "run" and rows[0][1]["run_id"] == "live-2026-04-27" and rows[0][1]["scenario"] == "live"   # it registers its own day


def test_with_no_approved_plan_the_day_runs_in_shadow_mode_and_upgrades_when_one_is_approved(live):
    gw, calls, outcome = live
    outcome["control"] = False
    gw._auto_day(U(0, 0, 40))
    assert [c[4] for c in calls] == [True, False] and not gw.run.control          # tried control, fell back to recording only
    n = len(calls)
    gw._auto_day(U(3, 0, 0))
    assert [c[4] for c in calls[n:]] == [True] and not gw.run.control               # still not approved: keeps trying, stays shadow
    outcome["control"] = True
    gw._auto_day(U(5, 0, 0))
    assert gw.run.control                                                          # picked the plan up mid-day
    n = len(calls)
    gw._auto_day(U(6, 0, 0))
    assert len(calls) == n                                                         # under control: nothing more to do
    assert sum(1 for _, t, _ in gw.buffer.batch(50) if t == "run") == 1             # the day was registered once


def test_a_day_started_late_does_not_replay_a_first_interval_it_missed(live):
    gw, _, _ = live
    gw._auto_day(U(9, 40, 0))                                   # the gateway came up in the morning
    assert gw.run is not None and gw.ticks == []


def test_in_mqtt_mode_the_clock_services_ticks_start_the_day(gw, monkeypatch):
    monkeypatch.setattr(svc, "AUTO_DAY", True)
    monkeypatch.setattr(svc, "CLOCK", "mqtt")
    seen = []
    monkeypatch.setattr(gw, "_auto_day", seen.append)
    gw._handle_tick(U(0, 15))
    assert seen == [U(0, 15), U(0, 15)]               # before it (to start a day) and after it (a closing tick rolls over)


def test_a_retry_is_not_blocked_by_time_that_went_backwards(live, monkeypatch):
    gw, calls, outcome = live
    monkeypatch.setattr(svc, "AUTO_DAY_RETRY_S", 60.0)
    outcome["control"] = False
    gw._auto_day(U(0, 0, 10, d=28))                       # a shadow day starts at a later time ...
    n = len(calls)
    gw._auto_day(U(0, 0, 20, d=28))
    assert len(calls) == n                                # ... a retry 10 s later is too soon, as it should be
    gw.run = None
    gw._auto_day(U(14, 0, 0, d=26))                       # but the clock is now two days earlier (simulation reset, clock step)
    assert len(calls) > n


def test_a_clock_that_steps_back_past_the_running_day_does_not_strand_the_gateway(live):
    gw, calls, _ = live
    gw._auto_day(U(8, 0, 0, d=28))                                                  # a box that booted with a wrong date: it runs 04-28
    assert gw.run.plan_date == date(2026, 4, 28)
    calls.clear()
    gw._auto_day(U(14, 0, 0, d=26))                                                 # the clock is corrected, two days earlier
    assert gw.stopped[-1] is False and calls[0][0] == "live-2026-04-26" and gw.run.plan_date == date(2026, 4, 26)


def test_a_day_that_cannot_start_at_all_keeps_trying_without_raising(live):
    gw, calls, outcome = live
    outcome["control"] = False
    outcome["cloud"] = False
    gw._auto_day(U(0, 0, 40))
    gw._auto_day(U(0, 5, 0))
    assert gw.run is None and len(calls) == 4                                       # (control, shadow) twice


def test_the_day_rolls_over_after_its_closing_tick_without_waiting_for_the_cloud(live):
    gw, calls, _ = live
    gw._auto_day(U(0, 0, 40))
    calls.clear()
    gw._auto_day(U(23, 59, 50))
    assert calls == [] and gw.stopped == []                                         # not yet
    gw._auto_day(U(0, 0, 20, d=28))
    assert gw.stopped == [] and calls == []                                         # its closing tick has not been processed yet
    gw.run.last_tick = U(0, 0, d=28)                                                # ... now it has
    gw._auto_day(U(0, 0, 20, d=28))
    assert gw.stopped == [False]                                                    # stopped without draining
    assert calls[0][0] == "live-2026-04-28" and gw.run.plan_date == date(2026, 4, 28)
    assert gw.ticks[-1] == U(0, 0, d=28)                                            # the new day's first interval is not lost


def test_a_day_whose_closing_tick_never_comes_is_still_rolled_over(live):
    gw, calls, _ = live
    gw._auto_day(U(0, 0, 40))
    calls.clear()
    gw._auto_day(U(0, 0, 50, d=28))
    assert gw.stopped == []                                                         # not yet: a tick may still be on its way
    gw._auto_day(U(0, 1, 5, d=28))
    assert gw.stopped == [False] and calls[0][0] == "live-2026-04-28"


def test_tomorrows_plan_is_fetched_and_cached_once_it_is_approved(live, monkeypatch):
    gw, calls, _ = live
    fetched = []

    def fake_fetch(run_id, plan_date, plan_run_id, forecast_run_id, control, require_run=True):
        fetched.append(run_id)
        return {"registry": "r", "plan_rows": [1]}

    monkeypatch.setattr(gw, "_fetch_start", fake_fetch)
    gw._auto_day(U(17, 0, 0))                                                       # before the plan is approved: no look
    assert fetched == []
    gw._auto_day(U(18, 5, 0))
    assert fetched == ["live-2026-04-28"]
    cached = gw.buffer.get_cache("start:live-2026-04-28:2026-04-28:live-2026-04-28:live-2026-04-28:True")
    assert cached["plan_rows"] == [1] and cached["cached_at"] <= time.time()
    gw._auto_day(U(18, 6, 0))
    assert fetched == ["live-2026-04-28"]                                           # not again for ten minutes


def test_a_not_yet_approved_plan_is_not_cached_as_tomorrows(live, monkeypatch):
    gw, _, _ = live

    def refuse(*a, **k):
        raise svc.PlanNotApproved("not approved")

    monkeypatch.setattr(gw, "_fetch_start", refuse)
    gw._auto_day(U(18, 5, 0))
    assert gw.buffer.get_cache("start:live-2026-04-28:2026-04-28:live-2026-04-28:live-2026-04-28:True") is None


def test_system_mode_ignores_ticks_from_the_clock_service(gw, monkeypatch):
    monkeypatch.setattr(svc, "CLOCK", "system")
    seen = []
    monkeypatch.setattr(gw, "submit", lambda fn, *a: seen.append(fn.__name__))

    class Msg:
        topic, payload = svc.TOPIC_TICK, b"2026-04-27T12:00:00+00:00"

    gw._on_message(None, None, Msg())
    assert seen == []
    monkeypatch.setattr(svc, "CLOCK", "mqtt")
    gw._on_message(None, None, Msg())
    assert seen == ["_on_tick"]


def test_a_sensor_event_asks_the_system_clock_for_a_tick(gw, monkeypatch):
    from tests.gateway_fixtures import T, running
    monkeypatch.setattr(svc, "CLOCK", "system")
    running(gw)
    import json
    gw._on_event("leo/sensor/aaaa/event", json.dumps({"devEUI": "aaaa", "fCnt": 1, "object": {
        "event": "power_fail", "ts": T(19, 40).isoformat(), "last_voltage_v": 1.0}}).encode())
    assert gw._event_pending is True
    gw._clear_event()
    assert gw._event_pending is False


def test_the_gateway_asks_the_broker_to_queue_sensor_messages_for_it_but_not_clock_ticks():
    asked = []

    class Client:
        def subscribe(self, topics):
            asked.extend(topics)

    gw = svc.Gateway.__new__(svc.Gateway)
    gw._on_connect(Client(), None, None, 0)
    qos = dict(asked)
    assert qos[svc.TOPIC_UPLINK] == 1 and qos[svc.TOPIC_EVENT] == 1                  # a fact missed is a fact lost
    assert qos[svc.TOPIC_TICK] == 0                                                  # an old tick is worse than none
