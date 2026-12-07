"""gateway/orchestrator/design.py — the final LEO design's day-ahead rules, for the cloud planner and the gateway.

The same rules eval/sweep.py runs as config `leo_60_15_pxgd_sun_nc_cc` / `r7_final` (docs/results_r5.md J.5-J.9,
docs/results_r6.md R6.2):

- price-aware: the shave/fill targets are tilted by the day's IEX day-ahead prices (PRICE_K kW per Rs/kWh), so
  the block charges in the cheapest midday quarter-hours and discharges in the dearest evening ones;
- rating guard on ordinary days: the price tilt never lets a phase rise above its rating; on a forecast peak day
  (evening peak in the top PEAK_DAY_PCT of days) the block plain-shaves the peak instead, no prices, no guard;
- charge cap (round 6): charging never lifts a phase above its rating, every day, peak days included (the plan holds
  it on the forecast, the gateway on the measured load). Without it, on a forecast peak day the guard is off and
  midday charging on a DT whose midday load is near its rating was itself the overload;
- night charging: when the coming night's cheapest IEX hours (00:00-05:30 IST, which close the UTC day) beat the
  next midday's, the block buys there what tomorrow's rooftop export will not give it free, never lifting a phase
  above its rating;
- the solar-hours shift of enrolled homes' pump / washer / EV load is world-side (sim/loop.py automated_dr):
  smart plugs, not the battery;
- night_headroom (an option BESCOM can turn on for a named stressed DT, off by default): what midday cannot take
  under the charge cap is charged at night whatever the price. Best for the transformer, but it buys night power at
  near-evening IEX prices, so it costs money (docs/results_r6.md R6.2).
"""

from __future__ import annotations

from datetime import date as date_type, timedelta
from pathlib import Path

import numpy as np

# Round 7 (docs/results_r7.md): charging held to 90% of the rating (a cap AT the rating still overloaded DTs whose summer
# afternoon is near it: the load runs above the forecast), and what midday cannot take is charged at night. On an
# ordinary DT midday has room and this changes nothing (peri 100 kVA: 18.4% -> 18.2% IRR); on a 116% DT overload -68%.
FINAL_DESIGN = {"name": "r7_fix", "price_k": 10.0, "rating_guard": True, "guard_offpeak": True,
                "night_charge": True, "charge_cap": 0.9, "night_headroom": True,
                # Outages: island the LV network, every home held to 150 W (docs/results_r6.md R6.4; r7 report).
                "island_kw_home": 0.15}
PEAK_DAY_PCT = 20.0          # eval/sweep.py PEAK_DAY_PCT
RATING_PF = 0.95             # kW per kVA of the per-phase rating, as everywhere in LEO
EVENING_IDX = range(43, 72)  # the sweep's evening-peak intervals (16:30-23:30 IST interval ends)
NIGHT_END_IST = 5.5
DT_H = 0.25
PRICE_FILE = Path(__file__).resolve().parents[2] / "eval" / "data" / "iex_dam_hourly.csv"


def load_prices(plan_date: date_type) -> dict[str, list[float]]:
    """{ISO date: 24 hourly IEX DAM prices, Rs/kWh} for the plan date and the next, from the most recent year with
    that month and day (eval/iex_prices.py, as the sweep prices them). Empty if the price table is not here."""
    if not PRICE_FILE.exists():
        return {}
    from eval.iex_prices import latest_same_date, load
    days = {plan_date.isoformat(), (plan_date + timedelta(days=1)).isoformat()}
    return latest_same_date(load(PRICE_FILE), days)


def peak_day_threshold_kw(gross_load_history_by_phase: dict) -> float | None:
    """Evening peak (kW, all phases) above which a day counts as a peak day: the PEAK_DAY_PCT top share of the
    history's days. The sweep ranks forecast evening peaks; the cloud has the metered history instead."""
    import pandas as pd
    tot = None
    for h in gross_load_history_by_phase.values():
        s = pd.Series(h["gross_kw"].to_numpy(), index=pd.DatetimeIndex(h["ts_end"]))
        tot = s if tot is None else tot.add(s, fill_value=0.0)
    if tot is None or tot.empty:
        return None
    ist = tot.index + pd.Timedelta(hours=5, minutes=30)
    eve = tot[(ist.hour >= 17) & (ist.hour < 23)]
    daily = eve.groupby((eve.index + pd.Timedelta(hours=5, minutes=30)).date).max()
    return float(np.percentile(daily.to_numpy(), 100 - PEAK_DAY_PCT)) if len(daily) else None


def day_controls(design: dict | None, p50_by_phase: dict[str, np.ndarray], local_hour: np.ndarray,
                 rating_kw_phase: float, prices: dict[str, list[float]], plan_date: date_type,
                 peak_day_kw: float | None) -> dict:
    """What the day's plan and the gateway's live control use: price_shift_kw (96, or None), limit_kw (the guard,
    or None), peak_day, and the reasons, for the plan record and the console."""
    out = {"design": (design or {}).get("name", "shave"), "price_shift_kw": None, "limit_kw": None, "peak_day": False,
           "prices_rs_per_kwh": None, "notes": [], "charge_limit_kw": None, "night_headroom": False}
    if not design:
        return out
    if design.get("charge_cap"):
        cc = design["charge_cap"]
        out["charge_limit_kw"] = rating_kw_phase * (1.0 if cc is True else float(cc))
    out["night_headroom"] = bool(design.get("night_headroom")) and out["charge_limit_kw"] is not None
    fc_eve = max(sum(float(p50_by_phase[p][i]) for p in p50_by_phase) for i in EVENING_IDX)
    peak_day = peak_day_kw is not None and fc_eve >= peak_day_kw
    out["peak_day"], out["forecast_evening_peak_kw"], out["peak_day_kw"] = peak_day, fc_eve, peak_day_kw
    guard = design.get("rating_guard") and not (design.get("guard_offpeak") and peak_day)
    if guard:
        out["limit_kw"] = rating_kw_phase
    hp = prices.get(plan_date.isoformat())
    if design.get("price_k") and (guard or not peak_day):
        if hp is None:
            out["notes"].append("no IEX prices for the day: plain peak shave")
        else:
            out["price_shift_kw"] = design["price_k"] * np.array([hp[int((h - 0.25) % 24)] for h in local_hour])
            out["prices_rs_per_kwh"] = [hp[int((h - 0.25) % 24)] for h in local_hour]
    if peak_day:
        out["notes"].append("forecast peak day: plain peak shave, no prices; charging still held under the rating"
                            if out["charge_limit_kw"] is not None else "forecast peak day: plain peak shave, no prices, no guard")
    return out


def night_charge_kw(design: dict | None, p50: np.ndarray, local_hour: np.ndarray, capacity_kwh: float,
                    power_kw: float, soc_min: float, soc_max: float, efficiency: float,
                    prices: dict[str, list[float]], plan_date: date_type,
                    charge_limit_kw: float | None = None) -> np.ndarray:
    """Night-charging setpoints for one phase (negative kW in the cheapest 00:00-05:30 IST quarter-hours, else 0),
    eval/sweep.py's rule: buy what tomorrow's rooftop export (today's p50 as the estimate) will not give free, only
    if the cheapest night quarter-hours beat the cheapest of the next midday, like for like."""
    out = np.zeros(len(p50))
    if not (design and design.get("night_charge")):
        return out
    hp1 = prices.get((plan_date + timedelta(days=1)).isoformat())
    h0 = local_hour - 0.25
    night = np.where(h0 < NIGHT_END_IST)[0]
    night = night[night > 48]
    if hp1 is None or not len(night):
        return out
    npx = np.array([hp1[int(h0[j])] for j in night])
    order = night[np.argsort(npx, kind="stable")]
    mid_all = np.sort(np.repeat(np.asarray(hp1[9:16], dtype=float), 4))
    solar = (h0 >= 9) & (h0 < 16)
    free_kwh = float(np.minimum(np.clip(-p50[solar], 0, None), power_kw).sum()) * DT_H
    need_kwh = max(0.0, (soc_max - soc_min) * capacity_kwh / efficiency - free_kwh)
    k = int(np.ceil(need_kwh / (power_kw * DT_H)))
    cheaper = bool(k) and np.sort(npx)[:k].mean() < mid_all[:k].mean()
    headroom = bool(design.get("night_headroom")) and charge_limit_kw is not None
    if not cheaper and k and headroom:
        # Stressed DT: only what midday cannot take under the charge cap is bought at night, price or not.
        room = float(np.clip(charge_limit_kw - p50[solar], 0, power_kw).sum()) * DT_H
        need_kwh = max(0.0, need_kwh - room)
        k = int(np.ceil(need_kwh / (power_kw * DT_H)))
    if k and (cheaper or headroom):
        out[order[:k]] = -power_kw
    return out
