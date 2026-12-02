"""Calibration check for a scenario: how much energy a home uses and how fast
the transformer ages with no LEO. Quick approximation of the sweep's baseline
(same thermal model, transformer loading from the summed feeder load, no
network losses), so scenario parameters can be fitted before a full sweep.

    python -m eval.calibrate_load scenario_calibrated.yaml [unrecorded_frac ...]

Prints, per unrecorded-load fraction: mean kWh/home/month (recorded load only),
evening peak as % of rating, overload hours/yr, and the modelled DT failure
rate (ageing hours / normal life, as in eval/economics.py).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import yaml

from eval.thermal import LOSS_RATIO, N_EXP, TO_RISE_R, aging_step
from sim.loop import build_true_load
from world.feeder import build_feeder, load_scenario
from world.weather import fetch_scenario_weather, to_15min

NORMAL_LIFE_H = yaml.safe_load(open(Path(__file__).parent.parent / "economics.yaml"))["discom"]["dt_normal_life_hours"]


def run(scenario_path: str, fracs: list[float]) -> list[dict]:
    sc = load_scenario(Path(scenario_path))
    feeder = build_feeder(sc)
    weather = to_15min(fetch_scenario_weather(sc))
    out = []
    for f in fracs:
        sc["households"]["unrecorded_load_frac"] = f
        true_load, _, net_load = build_true_load(feeder, sc, weather, np.random.default_rng(sc["sim"]["seed"]))
        n_h = true_load.shape[1]
        rec = build_true_load(feeder, {**sc, "households": {**sc["households"], "unrecorded_load_frac": 0.0}},
                              weather, np.random.default_rng(sc["sim"]["seed"]))[0]
        kwh_home_month = float(rec.sum().sum() * 0.25 / n_h / 12.0)
        total = net_load.sum(axis=1)                                   # kW on the whole feeder
        ph = feeder.household["phase"].to_numpy()
        per_phase = np.stack([net_load.loc[:, ph == p].sum(axis=1).to_numpy() for p in ("R", "Y", "B")])
        rating_kw_phase = sc["neighbourhood"]["transformer_kva"] / 3.0 * 0.95
        k_series = np.abs(per_phase).max(axis=0) / rating_kw_phase
        amb = weather.set_index("ts")["temperature_c"].reindex(net_load.index).ffill().bfill().to_numpy()
        top = TO_RISE_R * ((k_series[0] ** 2 * LOSS_RATIO + 1) / (LOSS_RATIO + 1)) ** N_EXP
        aging = 0.0
        for k, a in zip(k_series, amb):
            top, _, faa = aging_step(top, float(k), float(a))
            aging += faa * 0.25
        years = len(net_load) * 0.25 / 8766.0
        hours = net_load.index.tz_convert("Asia/Kolkata").hour if net_load.index.tz is not None else (net_load.index + np.timedelta64(330, "m")).hour
        eve = (hours >= 18) & (hours < 23)
        out.append({"unrecorded_frac": f, "kwh_home_month": kwh_home_month,
                    "evening_peak_pct_of_rating": 100 * float(k_series[eve].max()),
                    "overload_h_per_yr": float((k_series > 1).sum() * 0.25 / years),
                    "failure_pct_per_yr": 100 * aging / years / NORMAL_LIFE_H})
    return out


if __name__ == "__main__":
    path = sys.argv[1]
    fr = [float(x) for x in sys.argv[2:]] or [0.0]
    for r in run(path, fr):
        print({k: round(v, 3) for k, v in r.items()})


def baseline_from_sweep(sweep_json: str) -> dict:
    """The sweep's own baseline (no LEO): the number to fit against, since it
    includes network losses, unbalance and the sampled-week scaling."""
    import json
    d = json.load(open(sweep_json))
    sc = d["params"].get("scale_to_year", 52.14 / len(d["params"]["weeks"]))
    rows = [r["metrics"] for r in d["rows"] if r["config"] == "baseline"]
    return {"failure_pct_per_yr": 100 * sum(m["aging_hours"] for m in rows) * sc / NORMAL_LIFE_H,
            "overload_h_per_yr": sum(m["overload_hours"] for m in rows) * sc,
            "evening_peak_kw_mean": float(np.mean([m["evening_peak_kw"] for m in rows]))}
