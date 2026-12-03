"""gateway/orchestrator/planner_irt.py: price-and-rating day-ahead plan with an IRT reference.

After Huang et al., arXiv:2510.02985 (Architecture §9.1, ref [3]): storage is scheduled against
reference signals instead of trusting one forecast. Here, per phase and per day:

    minimise   sum_t price_t (c_t - d_t) dt                        energy bought minus energy displaced (IEX, Rs/kWh)
             + wear * sum_t (c_t + d_t) dt                         battery wear per kWh through the pack
             + w_over * sum_t o_t dt + w_over2 * sum_t o_t^2 dt     load above the transformer rating (protection first)
             + w_knee * sum_t k_t^2 dt                              load above 75% of it (flattening, with a margin)
             + mu * sum_t (cap * (s_t - ref_t))^2                  deviation from the IRT reference SoC trajectory
             + w_peak * max_{t in evening} (load_t + c_t - d_t)     optional: capacity value of the evening peak (DFPO days)
    subject to s_{t+1} = s_t + (eff c_t - d_t / eff) dt / cap,  soc_min <= s <= soc_max,
               0 <= c_t, d_t <= power,  d_t <= load_t (no backfeed),  o_t >= load_t + c_t - d_t - limit, o_t >= 0,
               k_t >= load_t + c_t - d_t - 0.75 limit, k_t >= 0.

The overload terms are priced well above any IEX spread, so the rating is protected before any
arbitrage, and the quadratic part spreads discharge across the peak (flattens it) instead of
dumping it into the dearest hour. The reference trajectory is a similarity blend
(orchestrator/irt.py) of perfect-foresight solves of the same program on past days (no reference
term there): `build_library`.

Not the paper's double auction: a household's rooftop export does not respond to price.
"""
from __future__ import annotations

import cvxpy as cp
import numpy as np
import pandas as pd

DT_H = 0.25
WEAR_RS_PER_KWH = 0.7       # each of charge and discharge: ~Rs 1.4 per kWh cycled (Rs 5,000/kWh pack over ~3,500 cycles)
OVER_RS_PER_KWH = 30.0      # linear overload penalty, above any IEX evening price (max ~Rs 10-12)
OVER2_RS_PER_KW2H = 2.0     # quadratic overload penalty: flattens the residual peak
MU_RS_PER_KWH2 = 0.005      # reference-deviation weight: 10 kWh off the reference all day ~ Rs 48
KNEE_FRAC = 0.75            # flattening starts at this share of the limit: a margin for forecast error, as plain shaving keeps
KNEE_RS_PER_KW2H = 1.0      # quadratic weight on draw above the knee: spends stored energy on the highest loads first


def solve_day(load_kw: np.ndarray, price_rs_kwh: np.ndarray, cap: float, power: float, soc0: float,
              soc_min: float, soc_max: float, eff: float, limit_kw: float,
              ref_soc: np.ndarray | None = None, soc_end: float | None = None,
              peak_rs_per_kw: float = 0.0, peak_mask: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(setpoints kW, + = discharge; SoC fraction at the end of each interval) for one phase-day."""
    n = len(load_kw)
    L = pd.Series(np.asarray(load_kw, float)).interpolate().bfill().ffill().to_numpy()   # forecast gaps
    if not np.isfinite(L).all():
        return np.zeros(n), np.full(n, soc0)
    price_rs_kwh = pd.Series(np.asarray(price_rs_kwh, float)).interpolate().bfill().ffill().to_numpy()
    c, d, o = cp.Variable(n, nonneg=True), cp.Variable(n, nonneg=True), cp.Variable(n, nonneg=True)
    k = cp.Variable(n, nonneg=True)
    s = cp.Variable(n + 1)
    cons = [s[0] == soc0, s[1:] == s[:-1] + (eff * c - d / eff) * DT_H / cap,
            s >= soc_min, s <= soc_max, c <= power, d <= np.clip(L, 0, power), o >= L + c - d - limit_kw, k >= L + c - d - KNEE_FRAC * limit_kw]
    if soc_end is not None:
        cons.append(s[n] >= min(soc_end, soc_max))
    obj = (cp.sum(cp.multiply(price_rs_kwh, c - d)) * DT_H + WEAR_RS_PER_KWH * cp.sum(c + d) * DT_H
           + OVER_RS_PER_KWH * cp.sum(o) * DT_H + OVER2_RS_PER_KW2H * cp.sum_squares(o) * DT_H
           + KNEE_RS_PER_KW2H * cp.sum_squares(k) * DT_H)
    if peak_rs_per_kw > 0 and peak_mask is not None and np.any(peak_mask):
        # Capacity value: the day's evening peak draw is what DFPO verification measures on stressed days.
        obj = obj + peak_rs_per_kw * cp.max((L + c - d)[np.where(peak_mask)[0]])
    if ref_soc is not None:
        obj = obj + MU_RS_PER_KWH2 * cp.sum_squares(cap * (s[1:] - ref_soc))
    prob = cp.Problem(cp.Minimize(obj), cons)
    try:
        prob.solve(solver=cp.CLARABEL)
    except cp.SolverError:
        prob.solve(solver=cp.OSQP, max_iter=20000)
    if c.value is None:
        return np.zeros(n), np.full(n, soc0)
    sp = np.asarray(d.value - c.value).ravel()
    sp[np.abs(sp) < 1e-3] = 0.0
    return sp, np.asarray(s.value[1:]).ravel()


def build_library(phase_load: dict[str, dict[str, np.ndarray]], prices: dict[str, np.ndarray], cap: float,
                  power: float, soc_min: float, soc_max: float, eff: float, limit_kw: float) -> pd.DataFrame:
    """Perfect-foresight trajectories: per date and phase, the program above on the true load and
    prices, starting and ending at mid-SoC (so no day borrows from the next). Long table:
    date, phase, interval, soc_frac."""
    mid = (soc_min + soc_max) / 2.0
    rows = []
    for ph, by_date in phase_load.items():
        for day, L in by_date.items():
            if day not in prices:
                continue
            _, soc = solve_day(L, prices[day], cap, power, mid, soc_min, soc_max, eff, limit_kw, soc_end=mid)
            rows += [(day, ph, i, float(v)) for i, v in enumerate(soc)]
    return pd.DataFrame(rows, columns=["date", "phase", "interval", "soc_frac"])
