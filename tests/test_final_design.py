"""The final design in the recorded/live path: day controls, night charging, the gateway's controls, Stream 2."""
from datetime import date

import numpy as np
import pytest
import pandas as pd

from gateway.controller import BlockSpec, Controller
from gateway.orchestrator.design import FINAL_DESIGN, day_controls, night_charge_kw

D = date(2026, 2, 11)
TS = pd.date_range(pd.Timestamp(D, tz="UTC") + pd.Timedelta(minutes=15), periods=96, freq="15min")
LH = ((TS.hour + TS.minute / 60.0 + 5.5) % 24).to_numpy()
FLAT = [5.0] * 24


def _prices(today, tomorrow):
    return {D.isoformat(): today, date(2026, 2, 12).isoformat(): tomorrow}


def test_ordinary_day_is_price_aware_with_the_guard():
    p50 = {p: np.full(96, 20.0) for p in "RYB"}
    c = day_controls(FINAL_DESIGN, p50, LH, 31.67, _prices(list(range(24)), FLAT), D, peak_day_kw=100.0)
    assert not c["peak_day"] and c["limit_kw"] == 31.67
    i = int(np.where(np.isclose(LH, 19.0))[0][0])          # interval ending 19:00 IST is the 18:00 hour
    assert np.isclose(c["price_shift_kw"][i], FINAL_DESIGN["price_k"] * 18)


def test_peak_day_is_plain_shave():
    p50 = {p: np.full(96, 40.0) for p in "RYB"}
    c = day_controls(FINAL_DESIGN, p50, LH, 31.67, _prices(FLAT, FLAT), D, peak_day_kw=100.0)
    assert c["peak_day"] and c["limit_kw"] is None and c["price_shift_kw"] is None


def test_charge_cap_holds_on_peak_days_too():
    """Round 6: the guard is off on a forecast peak day, but charging still never lifts a phase over its rating."""
    for level in (20.0, 40.0):                              # ordinary day, peak day
        p50 = {p: np.full(96, level) for p in "RYB"}
        c = day_controls(FINAL_DESIGN, p50, LH, 31.67, _prices(FLAT, FLAT), D, peak_day_kw=100.0)
        assert c["charge_limit_kw"] == pytest.approx(31.67 * 0.9)          # 90% of the rating (round 7)


def test_plan_charging_never_lifts_a_phase_over_its_rating_on_a_peak_day():
    from gateway.orchestrator.planner_shave import plan_day
    load = np.full(96, 28.0)                                # 3.67 kW of headroom under a 31.67 kW rating all day
    sp = plan_day(load, LH, 60.0, 15.0, 0.15, 0.15, 0.9, 0.92, None, None, charge_limit_kw=31.67)
    assert (load - np.minimum(sp, 0) <= 31.67 + 1e-6).all() and (sp < 0).any()


def test_night_headroom_buys_what_midday_cannot_take():
    p50 = np.full(96, 30.0)                                 # midday 1.67 kW under the cap: little room to charge there
    dear_night = [9.0] * 6 + [3.0] * 18                     # night dearer than midday: the default buys nothing
    off = night_charge_kw({**FINAL_DESIGN, "night_headroom": False}, p50, LH, 60, 15, 0.15, 0.9, 0.92, _prices(FLAT, dear_night), D, charge_limit_kw=31.67)
    on = night_charge_kw({**FINAL_DESIGN, "night_headroom": True}, p50, LH, 60, 15, 0.15, 0.9, 0.92,
                         _prices(FLAT, dear_night), D, charge_limit_kw=31.67)
    assert not (off < 0).any() and (on < 0).any()


def test_no_design_is_plain_shave():
    c = day_controls(None, {p: np.zeros(96) for p in "RYB"}, LH, 31.67, _prices(FLAT, FLAT), D, None)
    assert c["price_shift_kw"] is None and c["limit_kw"] is None


def test_night_charge_only_when_the_night_is_cheaper():
    p50 = np.full(96, 10.0)                                 # no rooftop export tomorrow: buy the whole block
    cheap_night = [2.0] * 6 + [8.0] * 18
    nc = night_charge_kw(FINAL_DESIGN, p50, LH, 60, 15, 0.15, 0.9, 0.92, _prices(FLAT, cheap_night), D)
    h0 = LH - 0.25
    assert (nc < 0).any() and (h0[nc < 0] < 5.5).all() and (np.where(nc < 0)[0] > 48).all()
    dear_night = [9.0] * 6 + [3.0] * 18
    assert not (night_charge_kw(FINAL_DESIGN, p50, LH, 60, 15, 0.15, 0.9, 0.92, _prices(FLAT, dear_night), D) < 0).any()


def test_controller_passes_the_plan_controls():
    blocks = {p: BlockSpec(p, 60.0, 15.0) for p in "RYB"}
    sensors = pd.DataFrame({"id": ["S-R"], "phase": ["R"], "placement": ["busbar"], "bus_id": ["b0"]})
    premises = pd.DataFrame(columns=["household_id", "phase", "priority_class", "max_current_a"])
    c = Controller(blocks, sensors, premises, 230.0, 6.0, {p: 0.001 for p in "RYB"}, policy="plan")
    cl = np.full(96, np.nan)
    cl[90] = 30.0
    plan = {p: np.where(np.arange(96) == 90, -15.0, 0.0) for p in "RYB"}
    c.start_day(D, {p: np.full(96, 20.0) for p in "RYB"}, plan_kw=plan, charge_limit_kw={p: cl for p in "RYB"})
    assert c._charge_limit("R", 90) == 30.0 and c._charge_limit("R", 10) is None
    d = c.decide(90, load_kw={p: 25.0 for p in "RYB"}, busbar_v_pu={p: 1.0 for p in "RYB"},
                 far_end_v_pu={p: 1.0 for p in "RYB"}, soc={p: 0.5 for p in "RYB"})
    assert np.isclose(d["R"].setpoint_kw, -5.0)             # night charge held to 30 kW - 25 kW measured


def test_stream2_pays_absorbed_solar_capped_at_discharge():
    from cloud.settlement.run_settlement import solar_contribution_payments
    absorbed = pd.DataFrame({"household_id": ["A", "A", "B"], "date": [D] * 3, "matched_kwh": [2.0, 1.0, 1.0],
                             "amount_paise": [1, 1, 1]})
    out = solar_contribution_payments(absorbed, discharge_kwh=8.0, paise_per_kwh=200)
    assert dict(zip(out["household_id"], out["amount_paise"])) == {"A": 600, "B": 200}
    out = solar_contribution_payments(absorbed, discharge_kwh=2.0, paise_per_kwh=200)
    assert np.isclose(out["matched_kwh"].sum(), 2.0) and set(out["entry_type"]) == {"absorption_payment"}


def test_dr_paid_at_the_window_iex_price():
    from cloud.settlement.run_settlement import window_iex_rs_per_kwh
    from eval.iex_prices import latest_same_date, load
    from gateway.orchestrator.design import PRICE_FILE
    d = date(2026, 4, 27)
    p = latest_same_date(load(PRICE_FILE), {d.isoformat()})[d.isoformat()]
    s = pd.Timestamp("2026-04-27 12:30", tz="UTC")             # 18:00-20:00 IST
    assert np.isclose(window_iex_rs_per_kwh(s, s + pd.Timedelta(hours=2), d), (p[18] + p[19]) / 2)
