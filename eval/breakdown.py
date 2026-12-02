"""Every rupee behind a headline: capex, yearly revenue and cost, the NPV
build-up, and what the DISCOM pays and saves, from eval/results/econ_<id>.json.

    python -m eval.breakdown year_calibrated urban_calibrated ... [--config leo_60_15_smart]
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import yaml

A = yaml.safe_load(open(Path(__file__).parent.parent / "economics.yaml"))


def npv_parts(op: dict, phys: dict) -> dict:
    r, n = A["finance"]["discount_rate"], A["finance"]["horizon_years"]
    net = op["net_cash_per_year"]
    pv_cash = sum(net / (1 + r) ** y for y in range(1, n + 1))
    bat = op["capex"].get("battery_packs", 0.0)
    life = phys.get("battery_life_years")
    repl = resid = 0.0
    if life and bat:
        k = 1
        while k * life < n:
            repl += bat / (1 + r) ** math.ceil(k * life)
            k += 1
        bought = math.ceil((k - 1) * life) if k > 1 else 0
        resid = bat * max(0.0, 1 - (n - bought) / life) / (1 + r) ** n
    return {"pv_of_net_cash": pv_cash, "capex_up_front": -op["capex_total"],
            "battery_replacement_pv": -repl, "battery_residual_pv": resid}


def show(sweep_id: str, cfg: str) -> None:
    d = json.load(open(Path(__file__).parent / "results" / f"econ_{sweep_id}.json"))
    x = next(r for r in d["results"] if r["config"] == cfg)
    op, dc, ph = x["operator"], x["discom"], x["physical"]
    L = lambda v: f"{v:>12,.0f}"
    print(f"\n=== {sweep_id} / {cfg} ===")
    print("CAPEX (once)")
    for k, v in op["capex"].items(): print(f"  {k:<28}{L(v)}")
    print(f"  {'TOTAL':<28}{L(op['capex_total'])}")
    print("OPERATOR, per year")
    for k, v in op["revenue"].items(): print(f"  + {k:<26}{L(v)}")
    print(f"  = revenue                   {L(op['revenue_total'])}")
    print(f"  - payouts to households     {L(op['payouts'])}")
    for k, v in op["opex"].items():
        if v: print(f"  - {k:<26}{L(v)}")
    print(f"  = net cash per year         {L(op['net_cash_per_year'])}")
    p = npv_parts(op, ph)
    print("NPV (10 yr, 10% discount)")
    for k, v in p.items(): print(f"  {k:<28}{L(v)}")
    print(f"  {'NPV':<28}{L(sum(p.values()))}   (file says {op['npv']:,.0f})")
    print("DISCOM, per year")
    for k, v in dc.items():
        if k not in ("net", "max_rate_rs_per_kwh", "gross_saving", "npv"): print(f"  {k:<36}{L(v)}")
    print(f"  {'NET':<36}{L(dc['net'])}")
    print(f"physical: peak cut {ph['verified_peak_kw']:.1f} kW, evening flex {ph['flex_kwh']:,.0f} kWh, "
          f"battery discharge {ph['battery_discharge_kwh']:,.0f} kWh/yr, battery life {ph.get('battery_life_years')}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("sweeps", nargs="+")
    ap.add_argument("--config", nargs="+", default=["leo_60_15_smart"])
    a = ap.parse_args()
    for s in a.sweeps:
        for c in a.config:
            show(s, c)
