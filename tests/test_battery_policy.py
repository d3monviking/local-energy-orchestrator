"""How the battery relates to the approved plan (gateway/controller.py: plan | resolve | hybrid)."""

import numpy as np
import pytest

from gateway.controller import (DEFAULT_POLICY, POLICIES, BlockSpec, Controller, PolicyParams, day_intervals, live_decision,
                                local_hours)
from gateway.orchestrator.planner_shave import plan_day

BLOCK = BlockSpec("R", 60.0, 15.0)
DAY = day_intervals("2026-04-27")
LOCAL_H = local_hours(DAY)
EVENING = int(np.argmax(np.isclose(LOCAL_H, 19.0)))            # an interval inside the discharge window
MIDDAY = int(np.argmax(np.isclose(LOCAL_H, 12.0)))             # one inside the charge window
FC = 25.0 + 20.0 * np.exp(-((LOCAL_H - 19.5) ** 2) / 2.0)      # a forecast with an evening peak
PLAN = plan_day(FC, LOCAL_H, 60.0, 15.0, 0.5, BLOCK.soc_min, BLOCK.soc_max, BLOCK.efficiency)
SHOULDER = int(np.argmax((PLAN > 3.0) & (PLAN < 10.0) & (LOCAL_H >= 16.5)))     # discharging, but well below full power


def decide(i, *, load=None, soc=0.9, policy="hybrid", far=1.0, pre_outage=False, reserve=0.0, plan=PLAN, params=PolicyParams()):
    d, _ = live_decision(i, load_kw=FC[i] if load is None else load, busbar_v_pu=1.0, far_end_v_pu=far, soc=soc, block=BLOCK,
                         dvdp_pu_per_kw=1e-6, v_limit_pu=0.06, forecast_p50_kw=FC, bias_kw=0.0, local_hour=LOCAL_H,
                         pre_outage=pre_outage, reserve_soc=reserve, plan_kw=plan, policy=policy, params=params)
    return d


def test_the_default_is_a_known_policy():
    assert DEFAULT_POLICY in POLICIES and set(POLICIES) == {"plan", "resolve", "hybrid"}


def test_plan_policy_executes_the_approved_setpoint_exactly_even_if_the_load_is_far_off():
    assert PLAN[EVENING] > 0
    for load in (FC[EVENING], FC[EVENING] * 2.0, 1.0):
        d = decide(EVENING, load=load, policy="plan")
        assert d.setpoint_kw == pytest.approx(PLAN[EVENING]) and d.rule is None
    d = decide(MIDDAY, policy="plan", soc=0.5)
    assert d.setpoint_kw == pytest.approx(PLAN[MIDDAY]) and PLAN[MIDDAY] < 0       # the planned charge


def test_hybrid_follows_the_plan_while_the_load_matches_the_forecast():
    d = decide(EVENING, load=FC[EVENING] * 1.05)                     # within the band
    assert d.setpoint_kw == pytest.approx(PLAN[EVENING]) and d.rule is None


def test_hybrid_moves_off_the_plan_when_the_load_is_far_from_the_forecast_but_by_a_bounded_amount():
    d = decide(SHOULDER, load=FC[SHOULDER] * 1.8)
    assert d.rule == "forecast_miss"
    assert abs(d.setpoint_kw - PLAN[SHOULDER]) <= 0.5 * BLOCK.power_kw + 1e-9   # never more than half the block's power off
    assert d.setpoint_kw != pytest.approx(PLAN[SHOULDER])


def test_hybrid_reports_a_deviation_only_when_the_setpoint_really_moved():
    # plan already at the power limit and the re-solve would not exceed it: nothing to report
    i = int(np.argmax(PLAN))
    assert PLAN[i] == pytest.approx(15.0)
    d = decide(i, load=FC[i] * 1.8)
    assert d.setpoint_kw == pytest.approx(15.0) and d.rule is None


def test_hybrid_notices_when_the_energy_left_no_longer_matches_the_plan():
    d = decide(SHOULDER, soc=0.40)                                   # the pack is much emptier than the plan assumed
    assert d.rule == "energy_adjust"
    assert abs(d.setpoint_kw - PLAN[SHOULDER]) <= 0.5 * BLOCK.power_kw + 1e-9


def test_resolve_policy_ignores_the_plan_as_before():
    with_plan = decide(EVENING, load=FC[EVENING] * 1.3, policy="resolve")
    without = decide(EVENING, load=FC[EVENING] * 1.3, policy="resolve", plan=None)
    assert with_plan.setpoint_kw == pytest.approx(without.setpoint_kw)


def test_without_a_plan_every_policy_falls_back_to_the_resolve():
    base = decide(EVENING, policy="resolve", plan=None)
    for pol in ("plan", "hybrid"):
        assert decide(EVENING, policy=pol, plan=None).setpoint_kw == pytest.approx(base.setpoint_kw)


def test_safety_rules_override_the_plan_in_every_policy():
    for pol in ("plan", "hybrid"):
        # far-end overvoltage: charge to absorb, whatever the plan says
        d = decide(EVENING, policy=pol, far=1.08, soc=0.5)
        assert d.rule == "overvoltage" and d.setpoint_kw < 0
        # a notice is in force and the pack is below the reserve: top up first
        d = decide(EVENING, policy=pol, pre_outage=True, reserve=0.8, soc=0.5)
        assert d.rule == "pre_outage_reserve" and d.setpoint_kw < 0


def test_the_pack_limits_still_cap_a_planned_setpoint():
    d = decide(EVENING, soc=BLOCK.soc_min, policy="plan")             # empty: the plan asks for power the pack cannot give
    assert d.setpoint_kw == pytest.approx(0.0)


def test_the_controller_carries_the_plan_and_policy_into_every_decision():
    import pandas as pd
    sensors = pd.DataFrame({"id": ["a"], "phase": ["R"], "placement": ["busbar"], "bus_id": ["b"]})
    premises = pd.DataFrame({"household_id": ["h"], "phase": ["R"], "priority_class": [1], "max_current_a": [10.0]})
    ctl = Controller({p: BlockSpec(p, 60, 15) for p in "RYB"}, sensors, premises, 250.0, 6.0, {p: 2e-4 for p in "RYB"},
                     policy="plan")
    ctl.start_day("2026-04-27", {p: FC for p in "RYB"}, plan_kw={p: PLAN for p in "RYB"})
    out = ctl.decide(EVENING, load_kw={p: FC[EVENING] * 3 for p in "RYB"}, busbar_v_pu={p: 1.0 for p in "RYB"},
                     far_end_v_pu={p: 1.0 for p in "RYB"}, soc={p: 0.9 for p in "RYB"})
    assert all(out[p].setpoint_kw == pytest.approx(PLAN[EVENING]) for p in "RYB")
    with pytest.raises(ValueError):
        Controller({}, sensors, premises, 250.0, 6.0, {}, policy="nonsense")
