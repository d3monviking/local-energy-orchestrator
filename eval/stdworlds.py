"""eval/stdworlds.py: round-7 worlds on BESCOM's standard DT ratings, stressed by the number of homes (2026-12-08).

Ratings are the ones that dominate each area (BESCOM DT stock sheet, docs/sources.md): rural 25 kVA (47% of Hosakote
division's DTs) and 63 kVA (26%), peri-urban 100 kVA (20%), urban 250 kVA (Whitefield's largest group). Homes keep
each region's calibrated appliance mix and habits; the hidden load is set from BESCOM's 12.79% T&D loss, all of it as
unbilled load (a CEILING: the true unbilled share is the loss minus technical loss), as in eval/lossfit.py.

Stress: no published homes-per-DT figure exists, so the number of homes is set from loading data. Three levels of the
year's highest 15-minute phase loading with no LEO:
  80%  - CEA asks DISCOMs to flag DTs loaded above 80% before summer; PFC's guideline loading is 75-80%
  100% - the rating
  120% - CAG's audit of a state utility found overloaded DTs at 100-124%
The loading is the sweep's measure (the most loaded phase, in kVA); `CAL` converts this script's quick estimate
(phase kW / 0.95 over the whole year, before LT losses) to it, fitted on the round-6 worlds.

Extra worlds: peri 100 kVA at 100% with 25% rooftop solar (same homes), and urban 250 kVA at 100% with heavier homes
(~200 kWh/month metered, the owner's 2-3 BHK figure) fitted by base_load_frac.

    PYTHONPATH=. .venv/bin/python -m eval.stdworlds [--calibrate]
"""
from __future__ import annotations

import argparse
import copy
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "eval" / "scenarios_r7"
# region -> (calibrated scenario, hidden-load fraction fitted to 12.79% by eval/lossfit.py)
REGION = {"rural": ("scenario_rural_calibrated_r3.yaml", 0.0175), "peri": ("scenario_calibrated_r3.yaml", 0.0195),
          "urban": ("scenario_urban_calibrated_r3.yaml", 0.0201)}
DTS = [("rural", 25), ("rural", 63), ("peri", 100), ("urban", 250)]
LEVELS = (0.80, 1.00, 1.20)
PF = 0.95
UNBILLED = 0.1279
CAL_FILE = OUT / "calibration.json"
TOL = 0.03          # accept a peak within 3 points of the level
MAX_TRIES = 8


def measure(sc: dict, sample_days: list | None = None) -> dict:
    """Year's highest phase loading (quick estimate), metered kWh per home-month, hidden share of net input."""
    from sim.loop import build_true_load
    from world.feeder import build_feeder
    from world.weather import fetch_scenario_weather, to_15min
    feeder = build_feeder(sc)
    weather = to_15min(fetch_scenario_weather(sc))
    parts: dict = {}
    tl, pv, _ = build_true_load(feeder, sc, weather, np.random.default_rng(sc["sim"]["seed"]), parts=parts)
    pv = pv.reindex(index=tl.index, columns=tl.columns).fillna(0.0)
    unrec = parts["unrecorded"]
    net = tl - pv
    hh = feeder.household
    col_phase = dict(zip(hh["id"], hh["phase"])) if "id" in hh else {}
    by_phase = {p: net[[c for c in net.columns if col_phase.get(c) == p]].sum(axis=1) for p in ("R", "Y", "B")}
    ph = np.vstack([by_phase[p].to_numpy() for p in ("R", "Y", "B")])
    kva = sc["neighbourhood"]["transformer_kva"]
    loading = ph.max(axis=0) / PF / (kva / 3.0)
    if sample_days is not None:
        days = np.array([str(t.date()) for t in net.index])
        loading = loading[np.isin(days, sample_days)]
    M = float((tl - unrec).to_numpy().sum()) * 0.25
    G = float(pv.to_numpy().sum()) * 0.25
    U = float(unrec.to_numpy().sum()) * 0.25
    n = sc["households"]["count"]
    return {"peak": float(loading.max()), "kwh_month": M / n / 12.0, "hidden_share": U / (M - G + U), "homes": n}


def base_scenario(region: str, kva: float) -> dict:
    src, frac = REGION[region]
    sc = yaml.safe_load(open(ROOT / src))
    sc["households"]["unrecorded_load_frac"] = frac
    sc["neighbourhood"]["transformer_kva"] = kva
    return sc


def calibrate() -> dict:
    """Quick estimate vs the sweep's peak loading on the round-6 own-DT worlds (same sampled days)."""
    out = {}
    for region in REGION:
        sw = json.load(open(ROOT / "eval" / "results" / f"lc_{region}.json"))
        days = sorted({r["day"] for r in sw["rows"]})
        sim_peak = max(r["metrics"]["peak_loading_pct"] for r in sw["rows"] if r["config"] == "baseline") / 100.0
        sc = yaml.safe_load(open(ROOT / "eval" / "scenarios_r3" / f"lc_{region}.yaml"))
        est = measure(sc, days)["peak"]
        out[region] = sim_peak / est
        print(f"calibration {region}: sweep {sim_peak:.3f} / estimate {est:.3f} = {out[region]:.3f}", flush=True)
    CAL_FILE.parent.mkdir(parents=True, exist_ok=True)
    CAL_FILE.write_text(json.dumps(out, indent=1))
    return out


def search(sc: dict, level: float, cal: float, n: int) -> dict:
    """Homes so that the calibrated year's peak loading is within TOL of `level`. Adding homes redraws every home's
    appliances, so the peak is not smooth in the count: bracket the level, interpolate between the nearest counts
    below and above it, and keep the closest count actually measured."""
    sc = copy.deepcopy(sc)
    tried: dict = {}
    for _ in range(MAX_TRIES):
        if n in tried:
            break
        sc["households"]["count"] = n
        m = measure(sc)
        tried[n] = (m["peak"] * cal, m)
        if abs(tried[n][0] - level) <= TOL:
            break
        lo = [(k, v[0]) for k, v in tried.items() if v[0] < level]
        hi = [(k, v[0]) for k, v in tried.items() if v[0] > level]
        if lo and hi:
            (n1, p1), (n2, p2) = max(lo, key=lambda t: t[1]), min(hi, key=lambda t: t[1])
            n_new = round(n1 + (level - p1) * (n2 - n1) / (p2 - p1)) if p2 != p1 else (n1 + n2) // 2
            if n_new in tried:     # nothing new between them: try the midpoint
                n_new = (n1 + n2) // 2
        else:
            n_new = round(n * level / tried[n][0])
        n = max(5, n_new)
    best = min(tried, key=lambda k: abs(tried[k][0] - level))
    return {"homes": best, "peak": tried[best][0], "m": tried[best][1],
            "log": sorted((k, round(v[0], 3)) for k, v in tried.items())}


def fit_homes(args: tuple) -> dict:
    region, kva, level, cal = args
    sc = base_scenario(region, kva)
    r = search(sc, level, cal, max(10, round(sc["households"]["count"] * kva / sc_kva(region) * level)))
    return {"region": region, "kva": kva, "level": level, "homes": r["homes"], "peak": r["peak"], "log": r["log"],
            "kwh_month": r["m"]["kwh_month"], "hidden_share": r["m"]["hidden_share"]}


def sc_kva(region: str) -> float:
    return yaml.safe_load(open(ROOT / REGION[region][0]))["neighbourhood"]["transformer_kva"]


def write(name: str, sc: dict, note: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # Backup premises name home ids of the region's own world; on a DT with fewer homes they are mapped onto this
    # DT's homes in proportion (old id x homes / the region's homes).
    n, prem = sc["households"]["count"], sc.get("backup_circuit", {}).get("premises", [])
    ids = [int(p["household_id"].split("-")[1]) for p in prem]
    if ids and max(ids) >= n:
        base = 100 if max(ids) < 100 else 150
        for p, i in zip(prem, ids):
            p["household_id"] = f"HH-{min(n - 1, i * n // base):03d}"
    head = (f"# {name}: generated by eval/stdworlds.py (round 7). {note}\n"
            f"# Hidden load: unrecorded_load_frac fitted so {UNBILLED:.2%} of the DT's net input is unbilled (BESCOM Hoskote T&D\n"
            f"# loss, all of it as unbilled load: a ceiling).\n")
    (OUT / f"{name}.yaml").write_text(head + yaml.safe_dump(sc, sort_keys=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibrate", action="store_true", help="refit the estimate-to-sweep factors first")
    ap.add_argument("--procs", type=int, default=3)
    a = ap.parse_args()
    cal = calibrate() if a.calibrate or not CAL_FILE.exists() else json.loads(CAL_FILE.read_text())
    jobs = [(r, k, L, cal[r]) for r, k in DTS for L in LEVELS]
    with ProcessPoolExecutor(a.procs) as ex:
        res = list(ex.map(fit_homes, jobs))
    summary = []
    for r in res:
        name = f"r7_{r['region']}{r['kva']}_L{round(100 * r['level'])}"
        sc = base_scenario(r["region"], r["kva"])
        sc["households"]["count"] = r["homes"]
        write(name, sc, f"{r['kva']} kVA, {r['homes']} homes: year's peak loading ~{100 * r['level']:.0f}% of rating with no LEO "
                        f"(fitted {100 * r['peak']:.0f}%).")
        summary.append({"world": name, **r})
        print(f"{name}: {r['homes']} homes, peak ~{100 * r['peak']:.0f}%, {r['kwh_month']:.0f} kWh/home-month metered, "
              f"hidden {100 * r['hidden_share']:.1f}%  (fit {r['log']})", flush=True)
    # 25% rooftop solar on peri 100 kVA at 100%: the same homes.
    p100 = next(r for r in res if r["region"] == "peri" and r["level"] == 1.0)
    sc = base_scenario("peri", 100)
    sc["households"]["count"] = p100["homes"]
    sc["households"]["shares"]["has_pv"] = 0.25
    write("r7_peri100_L100_pv25", sc, f"100 kVA, {p100['homes']} homes (the L100 world) with 25% rooftop solar.")
    # Heavier urban homes (~200 kWh/month metered) on 250 kVA, refitted to 100%.
    u = base_scenario("urban", 250)
    lo, hi = list(u["households"]["base_load_frac"])
    u100 = next(r for r in res if r["region"] == "urban" and r["level"] == 1.0)
    u["households"]["count"] = u100["homes"]
    k = 1.0
    for _ in range(4):
        u["households"]["base_load_frac"] = [round(lo * k, 4), round(hi * k, 4)]
        m = measure(u)
        if abs(m["kwh_month"] - 200) < 8:
            break
        k *= 1 + (200 - m["kwh_month"]) / max(m["kwh_month"], 1) * 3     # base load is a part of the total
        k = max(k, 1.0)
    r_h = search(u, 1.0, cal["urban"], u["households"]["count"])
    n, pk, m = r_h["homes"], r_h["peak"], r_h["m"]
    u["households"]["count"] = n
    write("r7_urban250h_L100", u, f"250 kVA, {n} heavier homes (~{m['kwh_month']:.0f} kWh/month metered), peak ~{100 * pk:.0f}%.")
    summary.append({"world": "r7_urban250h_L100", "homes": n, "peak": pk, "kwh_month": m["kwh_month"],
                    "base_load_frac": u["households"]["base_load_frac"]})
    print(f"r7_urban250h_L100: {n} homes, {m['kwh_month']:.0f} kWh/home-month, peak ~{100 * pk:.0f}%", flush=True)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1, default=float))


if __name__ == "__main__":
    main()
