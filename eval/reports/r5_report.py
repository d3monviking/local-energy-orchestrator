"""Round 5 report: appliance-based DR, rating-guard price-aware, smaller battery + DR, BESCOM acting on
escalations, AC-heavy urban on 250 kVA.  PYTHONPATH=. .venv/bin/python eval/reports/r5_report.py"""
import json
from pathlib import Path

exec(open(Path(__file__).with_name("r4_report.py")).read().split('print("\\n## 1.')[0])

ex = lambda s: Path(f"eval/results/{s}.json").exists()


def has(sid, c):
    return ex(sid) and c in json.load(open(f"eval/results/{sid}.json"))["params"]["configs"]


def app_split(sid, c):
    sw = json.load(open(f"eval/results/{sid}.json")); sc_ = sw["params"]["scale_to_year"]
    out = {"shift": 0.0, "cool": 0.0, "other": 0.0}
    for r in sw["rows"]:
        if r["config"] == c:
            for k, v in r["metrics"]["dr"].get("app_kwh", {}).items():
                out[k] += v * sc_
    return out


def line(sid, c, extra="", mods=None):
    r, dmax, opm, x, hh, ph = row(sid, c) if mods is None else row(sid, c, mods)
    Xn = X_needed(opm, ph["verified_peak_kw"])
    return (f"{c:<20} fail {x['dt_failure_rate_pct_base']:5.2f}->{x['dt_failure_rate_pct']:5.2f} | over h {x['overload_hours']:5.0f} "
            f"(base {x['overload_hours_base']:5.0f}) | over kVAh {x.get('overload_kvah', 0):6.0f} | lowV h/home {x['undervoltage_customer_hours']/hh:4.0f} "
            f"(base {x['undervoltage_customer_hours_base']/hh:4.0f}) | peak cut {ph['verified_peak_kw']:5.1f} kW | op NPV {L(opm)} L"
            f"{'' if Xn is None else f' | X {Xn:,.0f}'}{extra}")


print("\n## A. DR: flat share (old) vs appliance-based")
for reg in REG:
    sid = f"r3_{reg}_drsys"
    for c in ("dr_only", "dr_only_app", "dr_system16", "dr_system16_app", "dr_system", "dr_system_app"):
        if not has(sid, c):
            continue
        r, dmax, opm, x, hh, ph = row(sid, c)
        sm = at_max(sid, c, STD + SM)[2]
        e = ph["dr_events"]; sp = app_split(sid, c) if c.endswith("_app") else None
        print(f"{reg:<6}{c:<17} events {e:4.0f} offers {ph['dr_offers']:5.0f} accepted {ph['dr_accepted']:5.0f} "
              f"kWh {ph['dr_verified_kwh']:5.0f} ({ph['dr_verified_kwh']/e if e else 0:4.1f}/event) peak cut {ph['verified_peak_kw']:4.1f} kW | "
              f"op {L(opm)} smart meters {L(sm)}" + (f" | shift {sp['shift']:.0f} cool {sp['cool']:.0f} other {sp['other']:.0f} kWh" if sp else ""))

print("\n## B/C. Protection vs money; battery size with and without DR (operator at BESCOM max)")
for reg in REG:
    sid = f"r3_{reg}_irt"
    print(f"-- {reg}")
    for c in ("leo_60_15_nodr", "leo_60_15", "leo_60_15_app", "leo_45_15_nodr", "leo_45_15_app", "leo_30_15_app",
              "leo_60_15_cc", "leo_60_15_px", "leo_60_15_px_cc", "leo_60_15_pxg", "leo_60_15_pxg_cc", "leo_60_15_final", "leo_60_15_pxg85", "leo_60_15_pxgd", "leo_60_15_final2", "leo_45_15_pxg_app", "dr_only_app90", "leo_60_15_app90", "leo_45_15_app90",
              "leo_30_15_app90", "leo_60_15_pxg_app90", "leo_45_15_pxg_app90"):
        if has(sid, c):
            print("  " + line(sid, c))

print("\n## D. BESCOM acts on LEO's escalations (phases rebalanced; no tap change on <=100 kVA)")
for reg in REG:
    sid, ref = f"r3_{reg}_fix", f"r3_{reg}_irt"
    if not ex(sid):
        print(f"{reg}: not run"); continue
    sw, phys, base, nb, sc = prep(sid); hh = sc["households"]["count"]
    r0 = ev(ref, "leo_60_15", STD)["reliability"]; r1 = ev(sid, "leo_60_15", STD)["reliability"]
    print(f"-- {reg}: no LEO, as is: fail {r0['dt_failure_rate_pct_base']:.2f}% over h {r0['overload_hours_base']:.0f} lowV h/home "
          f"{r0['undervoltage_customer_hours_base']/hh:.0f} | no LEO, BESCOM fixed: fail {r1['dt_failure_rate_pct_base']:.2f}% over h "
          f"{r1['overload_hours_base']:.0f} lowV h/home {r1['undervoltage_customer_hours_base']/hh:.0f} "
          f"highV h/home {phys['baseline']['cust_min_over']/60/hh:.0f} (as is {prep(ref)[1]['baseline']['cust_min_over']/60/hh:.0f})")
    for c in ("dr_only_app", "leo_60_15", "leo_60_15_px", "leo_60_15_pxg", "leo_60_15_pxg_cc", "leo_60_15_final"):
        if has(sid, c):
            print("  " + line(sid, c, f" | highV h/home {phys[c]['cust_min_over']/60/hh:.0f}"))

print("\n## E. AC-heavy urban (50% AC, 250 kVA)")
sid = "r3_urban_ac50k250"
if ex(sid):
    for c in ("dr_only_app", "dr_system_app", "smart_only", "leo_60_15", "leo_60_15_px"):
        if has(sid, c):
            r, dmax, opm, x, hh, ph = row(sid, c)
            sp = app_split(sid, c) if c.endswith("_app") else None
            print("  " + line(sid, c) + (f" | DR kWh {ph['dr_verified_kwh']:.0f} (shift {sp['shift']:.0f} cool {sp['cool']:.0f})" if sp else ""))

print("\n## F. Urban with e-scooter charging (0.75 kW x 3 h) instead of 3.3 kW x 1 h car charging")
sid = "r3_urban_ev2w"
if ex(sid):
    for c in ("dr_only_app", "dr_system_app", "leo_60_15", "leo_60_15_px", "leo_60_15_pxg"):
        if has(sid, c):
            print("  " + line(sid, c))

print("\n## G. Small village: 25 kVA, 40 homes, 8 kW hybrid inverter at Rs 1,20,750 (one per phase)")
sid = "r3_village25"
VIL = STD + [("capex", "inverter_rs_per_unit", 120750), ("capex", "inverter_unit_max_kw", 8)]
if ex(sid):
    for c in ("dr_only_app90", "leo_16_6", "leo_16_6_cc", "leo_24_6", "leo_24_6_cc", "leo_24_6_px", "leo_24_6_px_cc", "leo_24_6_pxg", "leo_24_6_pxg_cc", "leo_24_6_pxg_app90"):
        if has(sid, c):
            alt = at_max(sid, c, STD)[2]
            print("  " + line(sid, c, f" | at the 15 kW inverter price {L(alt)} L", mods=VIL))

print("\n## H. Second weather/load seed (seed 7, same scenarios): are the rankings stable?")
for reg in REG:
    sid, ref = f"r3_{reg}_s2", f"r3_{reg}_irt"
    if not ex(sid):
        print(f"{reg}: not run"); continue
    print(f"-- {reg}")
    for c in ("dr_only_app90", "leo_60_15", "leo_60_15_px", "leo_60_15_pxg", "leo_60_15_final", "leo_60_15_pxg85", "leo_60_15_pxgd", "leo_60_15_final2"):
        if has(sid, c):
            ref_np = L(at_max(ref, c, STD)[2]) if has(ref, c) else "  -  "
            print("  " + line(sid, c, f" | seed 1 op NPV {ref_np} L"))
