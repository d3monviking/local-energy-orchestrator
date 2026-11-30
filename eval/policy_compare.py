"""eval/policy_compare.py — should the battery follow the approved plan, re-solve every 15 minutes, or both?

The gateway's controller (gateway/controller.py) has three policies for how the battery relates to the day-ahead
plan the operator approves:

    plan     follow the approved schedule exactly (only the safety rules override it)
    resolve  ignore its setpoints; redo the peak-shaving calculation every 15 min on what is left of the window
    hybrid   follow the schedule, and move off it by a bounded amount only when it is no longer sound
             (load far from the forecast, or the energy left no longer matches what the plan needs)

This script runs those policies, through the same `live_decision` the gateway runs, over the 84 sampled days
(one week a month, honest held-out forecasts from eval/results/forecast_cache.pkl) with the same battery
(3 x 60 kWh / 15 kW), under forecasts made worse on purpose: biased high or low, the peak a hour early or late,
and noisy. It reports how much of the transformer's overload each policy removes, against two references:
no battery, and a plan made from the true load (perfect foresight, followed exactly), which is the most any
policy could do.

Scope: battery only (no DR), no voltage limits (the battery's power limit is the only constraint), so the result
is about energy allocation, which is what the plan-versus-live question is. Voltage rules and the pre-outage
reserve override the plan in every policy and are tested separately.

    python -m eval.policy_compare               # builds eval/results/policy_inputs.pkl on first run
    python -m eval.policy_compare --refresh
"""

from __future__ import annotations

import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import argparse
import json
import multiprocessing as mp
import pickle
import time
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

from eval.sweep import DT_H, EFF, PHASES, SOC_MAX, SOC_MIN, sampled_weeks
from gateway.controller import BlockSpec, PolicyParams, _bms_clip, live_decision
from gateway.orchestrator.planner_shave import DISCHARGE_WINDOW_IST, in_window, plan_day

CACHE = Path("eval/results/policy_inputs.pkl")
OUT = Path("eval/results/policy_compare.json")
BATTERY = (60.0, 15.0)            # kWh, kW per phase: the configuration LEO proposes

HYBRIDS = {
    "hybrid": PolicyParams(),                                                    # the controller's defaults (20%, 4 kW)
    "hybrid_mid": PolicyParams(band_pct=0.15, band_kw=3.0, energy_tol=0.15),     # sensitivity: questions the plan sooner
    "hybrid_tight": PolicyParams(band_pct=0.10, band_kw=2.0, energy_tol=0.10),
}
POLICIES = ["none", "oracle", "plan", "resolve", *HYBRIDS]

SCENARIOS = {
    "honest forecast": lambda fc, rng: fc,
    "forecast 25% low": lambda fc, rng: fc * 0.75,
    "forecast 25% high": lambda fc, rng: fc * 1.25,
    "peak 1 h early": lambda fc, rng: np.roll(fc, -4),
    "peak 1 h late": lambda fc, rng: np.roll(fc, 4),
    "noisy (20%)": lambda fc, rng: fc * np.exp(rng.normal(0.0, 0.20, fc.shape)),
}


def build_inputs() -> dict:
    """True phase loads and the cached day-ahead forecasts for the sampled days."""
    from sim.loop import build_true_load
    from world.feeder import build_feeder, load_scenario
    from world.weather import fetch_scenario_weather, to_15min

    scenario = load_scenario()
    feeder = build_feeder(scenario)
    weather = to_15min(fetch_scenario_weather(scenario))
    rng = np.random.default_rng(scenario["sim"]["seed"])
    _, _, net_load, _ = build_true_load(feeder, scenario, weather, rng, return_truth=True)
    hh = feeder.household.reset_index(drop=True)
    net = net_load[hh["bus_id"]]
    forecasts = pickle.loads(Path("eval/results/forecast_cache.pkl").read_bytes())
    weeks = sampled_weeks(scenario, None)
    days = {}
    for week in weeks:
        for d in week:
            day_ts = pd.date_range(pd.Timestamp(d, tz="UTC") + pd.Timedelta(minutes=15), periods=96, freq="15min")
            base = net.reindex(day_ts).to_numpy()
            days[d] = {
                "truth": {p: base[:, (hh["phase"] == p).to_numpy()].sum(axis=1) for p in PHASES},
                "fc": {p: np.asarray(forecasts[d][p]["p50"], dtype=float) for p in PHASES},
                "local_h": ((day_ts.hour + day_ts.minute / 60.0 + 5.5) % 24).to_numpy(),
            }
    nb = scenario["neighbourhood"]
    return {"days": days, "weeks": weeks, "rating_kw_phase": nb["transformer_kva"] / 3.0 * 0.95,
            "transformer_kva": nb["transformer_kva"]}


def load_inputs(refresh: bool = False) -> dict:
    if CACHE.exists() and not refresh:
        return pickle.loads(CACHE.read_bytes())
    t0 = time.perf_counter()
    inp = build_inputs()
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_bytes(pickle.dumps(inp))
    print(f"inputs built in {time.perf_counter() - t0:.0f}s", flush=True)
    return inp


def simulate(inp: dict, policy: str, scenario: str) -> dict:
    cap, power = BATTERY
    block = BlockSpec("R", cap, power, SOC_MIN, SOC_MAX, EFF)
    rating = inp["rating_kw_phase"]
    distort = SCENARIOS[scenario]
    days = []
    for wk, week in enumerate(inp["weeks"]):
        soc = {p: 0.5 for p in PHASES}
        for d in week:
            D = inp["days"][d]
            local_h = D["local_h"]
            net = {p: D["truth"][p].copy() for p in PHASES}
            dev = 0
            if policy != "none":
                rng = np.random.default_rng(zlib.crc32(f"{d}|{scenario}".encode()))
                fc = {p: distort(D["fc"][p], rng) for p in PHASES}
                if policy == "oracle":
                    plan_src, pol, params = D["truth"], "plan", PolicyParams()
                elif policy in ("plan", "resolve"):
                    plan_src, pol, params = fc, policy, PolicyParams()
                else:
                    plan_src, pol, params = fc, "hybrid", HYBRIDS[policy]
                plan = {p: plan_day(plan_src[p], local_h, cap, power, soc[p], SOC_MIN, SOC_MAX, EFF) for p in PHASES}
                bias = {p: 0.0 for p in PHASES}
                for i in range(96):
                    for p in PHASES:
                        dec, bias[p] = live_decision(
                            i, load_kw=float(D["truth"][p][i]), busbar_v_pu=1.0, far_end_v_pu=1.0, soc=soc[p],
                            block=block, dvdp_pu_per_kw=1e-6, v_limit_pu=0.06, forecast_p50_kw=fc[p], bias_kw=bias[p],
                            local_hour=local_h, pre_outage=False, reserve_soc=0.0, plan_kw=plan[p], policy=pol,
                            params=params)
                        sp = _bms_clip(dec.setpoint_kw, soc[p], block)       # the pack's own limits (world side)
                        soc[p] -= sp * DT_H / EFF / cap if sp > 0 else sp * DT_H * EFF / cap
                        net[p][i] -= sp
                        dev += dec.rule is not None and dec.rule in ("forecast_miss", "energy_adjust")
            evening = in_window(local_h, DISCHARGE_WINDOW_IST)
            total = sum(net[p] for p in PHASES)
            days.append({
                "day": str(d),
                "excess_kwh": float(sum(np.clip(net[p] - rating, 0, None).sum() for p in PHASES) * DT_H),
                "peak_kw": float(total[evening].max()),
                "stranded_kwh": float(sum((soc[p] - SOC_MIN) * cap * EFF for p in PHASES)) if policy != "none" else 0.0,
                "deviations": int(dev),
            })
    return {"policy": policy, "scenario": scenario, "days": days}


def _task(args):
    inp, policy, scenario = args
    return simulate(inp, policy, scenario)


def summarise(results: list[dict]) -> dict:
    by = {(r["policy"], r["scenario"]): r["days"] for r in results}
    out = {}
    for scenario in SCENARIOS:
        base = by[("none", scenario)]
        stressed = [k for k, d in enumerate(base) if d["excess_kwh"] > 0.5]
        base_exc = sum(base[k]["excess_kwh"] for k in stressed)
        base_peak = np.mean([base[k]["peak_kw"] for k in stressed])
        for policy in POLICIES:
            days = by[(policy, scenario)]
            exc = sum(days[k]["excess_kwh"] for k in stressed)
            out[(policy, scenario)] = {
                "stressed_days": len(stressed),
                "overload_removed_pct": round(100 * (1 - exc / base_exc), 1) if base_exc else 0.0,
                "peak_kw_cut": round(base_peak - np.mean([days[k]["peak_kw"] for k in stressed]), 1),
                "stranded_kwh_midnight": round(float(np.mean([d["stranded_kwh"] for d in days])), 1),
                "deviations_per_day": round(float(np.mean([d["deviations"] for d in days])), 1),
            }
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--refresh", action="store_true", help="rebuild eval/results/policy_inputs.pkl")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = ap.parse_args()
    inp = load_inputs(args.refresh)
    tasks = [(inp, p, s) for s in SCENARIOS for p in POLICIES]
    t0 = time.perf_counter()
    with mp.get_context("fork").Pool(args.workers) as pool:
        results = pool.map(_task, tasks, chunksize=1)
    print(f"{len(tasks)} runs in {time.perf_counter() - t0:.0f}s\n")
    summ = summarise(results)

    stressed = next(iter(summ.values()))["stressed_days"]
    names = list(SCENARIOS)
    w = 17
    pw = 14

    def table(title: str, key: str, fmt: str) -> None:
        print(f"{title}\n{'':<14}" + "".join(f"{n:>{w}}" for n in names))
        for p in POLICIES:
            if p == "none":
                continue
            print(f"{p:<14}" + "".join(f"{summ[(p, n)][key]:>{w}{fmt}}" for n in names))
        print()

    print(f"{stressed} stressed days of 84 (transformer over its rating with no battery); 3 x {BATTERY[0]:.0f} kWh / {BATTERY[1]:.0f} kW\n")
    table("Share of the overload energy removed, % (higher is better; 'oracle' = perfect foresight = the ceiling)", "overload_removed_pct", ".1f")
    table("Evening peak cut, kW (higher is better)", "peak_kw_cut", ".1f")
    table("Energy left in the batteries at the end of the evening, kWh (lower = nothing stranded)", "stranded_kwh_midnight", ".1f")
    table("Times a day the plan was questioned (hybrid only)", "deviations_per_day", ".1f")
    OUT.write_text(json.dumps({f"{p}|{s}": v for (p, s), v in summ.items()}, indent=1))
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
