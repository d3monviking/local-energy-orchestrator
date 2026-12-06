"""Round-3 summary: per region, design comparison, hardware price targets for +5 L, AC/PV sensitivity."""
import json, copy, sys
from pathlib import Path
import numpy as np
import eval.economics as E
from eval.sweep import smart_enrolment
from world.feeder import load_scenario
from eval.iex_prices import load as lp, latest_same_date

BASE = E.load_assumptions()
PR = lp(Path("eval/data/iex_dam_hourly.csv"))
REG = ["rural", "peri", "urban"]
NAMES = {"rural": "Rural (63 kVA, 100 homes)", "peri": "Peri-urban (100 kVA, 150 homes)", "urban": "Urban (100 kVA, 150 homes)"}
REC = "leo_60_15_smart_px"
_c = {}


def prep(sid):
    if sid in _c:
        return _c[sid]
    sw = json.load(open(f"eval/results/{sid}.json"))
    phys = E.annual_physical(sw, latest_same_date(PR, {r["day"] for r in sw["rows"]}))
    sp = sw["params"].get("scenario_path"); sc = load_scenario(Path(sp))
    n_p, n_a = smart_enrolment(sc)
    for n in phys:
        phys[n]["smart_pumps"], phys[n]["smart_acs"] = n_p, n_a
        if sw["params"]["configs"].get(n, {}).get("solar_shift"):
            from eval.sweep import solar_shift_count
            phys[n]["solar_shift_homes"] = solar_shift_count(sc, geyser=bool(sw["params"]["configs"][n].get("geyser_shift")), share=sw["params"]["configs"][n].get("solar_shift_share"))
    base = phys["baseline"]
    days = sorted(base["ep_by_day"], key=lambda d: -base["ep_by_day"][d]); top = days[:max(1, round(len(days) * 0.1))]
    for n in phys:
        phys[n]["verified_peak_kw"] = max(0.0, float(np.mean([base["ep_by_day"][d] - phys[n]["ep_by_day"].get(d, base["ep_by_day"][d]) for d in top])))
    _c[sid] = (sw, phys, base, len(sw["params"]["backup_premises"]), sc)
    return _c[sid]


def ev(sid, cfg, mods=(), fee=None):
    sw, phys, base, nb, sc = prep(sid)
    A = copy.deepcopy(BASE)
    for s, k, v in mods:
        A.setdefault(s, {})[k] = v
    A["neighbourhood"]["transformer_kva"] = sw["params"]["transformer_kva"]
    A["neighbourhood"]["households"] = sc["households"]["count"]
    # mean evening price over the simulated days, as eval.economics.run sets it
    lo, hi = A["tariffs"]["peak_hours_ist"]; P = latest_same_date(PR, {r["day"] for r in sw["rows"]})
    A["discom"]["peak_purchase_rs_per_kwh"] = float(np.mean([P[d][h] for d in P for h in range(lo, hi)]))
    return E.evaluate(cfg, sw["params"]["configs"][cfg], phys[cfg], base, A, nb, energy_rate=fee)


def solve(f, lo, hi):
    if f(lo) > 0 or f(hi) < 0:
        return None
    for _ in range(50):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if f(m) < 0 else (lo, m)
    return (lo + hi) / 2


def at_max(sid, cfg, mods=()):
    r = ev(sid, cfg, mods); dmax = r["discom"]["max_rate_rs_per_kwh"]
    return r, dmax, (ev(sid, cfg, mods, dmax)["operator"]["npv"] if dmax else None)


def batt_for(sid, cfg, mods, tgt=5e5):
    _, dmax, _ = at_max(sid, cfg, mods)
    if not dmax:
        return None
    return solve(lambda x: tgt - ev(sid, cfg, list(mods) + [("capex", "battery_rs_per_kwh", x)], dmax)["operator"]["npv"], 0, 60000)


L = lambda x: "  n/a " if x is None else f"{x/1e5:6.2f}"
DEYE = [("capex", "inverter_rs_per_unit", 476060 / 3)]
LIFE10 = [("battery", "calendar_life_years", 10), ("battery", "cycle_life_efc", 3500)]
IDX = [("contract", "indexation_pct", 5)]
HW = {"today (3 x Rs 2.75 L inverters, 7-yr battery)": [],
      "1 Deye 50 kW (Rs 4.76 L) + 10-yr battery": DEYE + LIFE10,
      "same + contract indexed 5%/yr": DEYE + LIFE10 + IDX}

for reg in REG:
    sid = f"r3_{reg}"
    if not Path(f"eval/results/{sid}.json").exists():
        print(f"\n### {NAMES[reg]}: not run"); continue
    sw, phys, base, nb, sc = prep(sid)
    print(f"\n### {NAMES[reg]}")
    print(f"{'design':<22}{'BESCOM saves/yr':>16}{'peak cut kW':>12}{'DT failure %/yr':>17}{'op NPV @Rs5':>12}{'BESCOM max':>11}{'op NPV @max':>12}{'system NPV':>11}{'TRC':>6}{'TRC@5.56':>9}")
    for cfg in sw["params"]["configs"]:
        if cfg == "baseline":
            continue
        r, dmax, opm = at_max(sid, cfg); rel = r["reliability"]; k = r["kerc_tests"]
        print(f"{cfg:<22}{r['discom']['power_purchase_saved']/1e3:14.0f}k{phys[cfg]['verified_peak_kw']:12.1f}"
              f"{rel['dt_failure_rate_pct_base']:8.2f} ->{rel['dt_failure_rate_pct']:5.2f}{L(r['operator']['npv']):>12}"
              f"{(dmax or 0):11.2f}{L(opm):>12}{L(r['system_npv']):>11}{k['trc_bc_ratio']:6.2f}{k['trc_bc_ratio_alt']:9.2f}")
    print(f"\n  Hardware targets, {REC}, operator paid BESCOM's maximum fee:")
    for lbl, m in HW.items():
        r, dmax, opm = at_max(sid, REC, m)
        b5 = batt_for(sid, REC, m); b0 = batt_for(sid, REC, m, 0.0)
        inv = solve(lambda x: 5e5 - ev(sid, REC, list(m) + [("capex", "inverter_rs_per_unit", x)], dmax)["operator"]["npv"], 0, 2e6) if dmax else None
        print(f"    {lbl:<48} op NPV at Rs 5,000/kWh battery {L(opm)} L | battery for NPV 0: "
              f"{'none' if b0 is None else f'Rs {b0:,.0f}/kWh'} | for +5 L: {'none' if b5 is None else f'Rs {b5:,.0f}/kWh'}"
              f" | inverter total for +5 L at Rs 5,000/kWh: {'none' if inv is None else f'Rs {3*inv/1e5:.2f} L'} | TRC {r['kerc_tests']['trc_bc_ratio']:.2f}")
    # AC enrolment
    rows = []
    for tag, share in (("", sc["smart_dr"]["ac_controller_share"]), ("_ac10", .10), ("_ac25", .25), ("_ac75", .75)):
        s2 = sid + tag
        if not Path(f"eval/results/{s2}.json").exists():
            continue
        out = []
        for cfg in ("smart_only", REC):
            r, dmax, opm = at_max(s2, cfg); out.append((r, dmax, opm))
        rows.append((share, out, batt_for(s2, REC, DEYE + LIFE10), prep(s2)[1][REC]["dr_ac_curtail_kwh"] if "dr_ac_curtail_kwh" in prep(s2)[1][REC] else None))
    if rows:
        print(f"\n  AC enrolment (share of AC owners with a controller); AC owners {sc['households']['shares']['has_ac']:.0%} of homes:")
        for share, out, b5, curt in sorted(rows, key=lambda x: x[0]):
            (r1, d1, o1), (r2, d2, o2) = out
            print(f"    {share:4.0%}: smart-only system NPV {L(r1['system_npv'])} L, op NPV at BESCOM max {L(o1)} L | "
                  f"recommended system NPV {L(r2['system_npv'])} L, op NPV at max {L(o2)} L | battery for +5 L (Deye, 10 yr): "
                  f"{'none' if b5 is None else f'Rs {b5:,.0f}/kWh'}")
    # PV
    rows = []
    for tag, share in (("", sc["households"]["shares"]["has_pv"]), ("_pv10", .10), ("_pv25", .25)):
        s2 = sid + tag
        if not Path(f"eval/results/{s2}.json").exists():
            continue
        r, dmax, opm = at_max(s2, REC); rel = r["reliability"]
        rows.append((share, r, opm, rel, batt_for(s2, REC, DEYE + LIFE10)))
    if rows:
        print("\n  Rooftop solar share (new world each; baseline failure rate shifts too):")
        for share, r, opm, rel, b5 in rows:
            print(f"    {share:5.1%}: baseline failure {rel['dt_failure_rate_pct_base']:.2f}% -> {rel['dt_failure_rate_pct']:.2f}% | "
                  f"system NPV {L(r['system_npv'])} L, op NPV at BESCOM max {L(opm)} L | solar absorbed {rel['solar_absorbed_kwh']/1e3:.0f} MWh/yr | "
                  f"battery for +5 L (Deye, 10 yr): {'none' if b5 is None else f'Rs {b5:,.0f}/kWh'}")
