"""Round 6 report: loss-consistent worlds (eval/lossfit.py). Settings as eval/reports/final_summary.py (STD, DFPO
Rs 2,000/kW-yr, operator figures at BESCOM's maximum fee).

    PYTHONPATH=. .venv/bin/python eval/reports/r6_report.py

Failures: the thermal model's own rate for this DT (no longer fitted to the division), plus the failures overload
does not cause, at the division rate x (1 - overload share), unchanged by LEO. Overload share 9% (IJERT failure
analysis: overloading 30 of 348) and 35% (adding insulation failures, 92 of 348, as heat-driven).
"""
import json
from pathlib import Path

exec(open("eval/reports/r5_report.py").read().split(chr(10) + "print(\"\\n## A.")[0])

M = STD + [("dfpo", "payment_rs_per_kw_year", 2000), ("dfpo", "penalty_rs_per_kw_year", 2000)]
FLEET = {"rural": 7.63, "peri": 6.55, "urban": 2.42}      # BESCOM DT failure rate %/yr (docs/sources.md)
SHARES = (0.09, 0.35)
FINAL = "leo_60_15_pxgd_sun_nc"
L = lambda x: "    -" if x is None else f"{x / 1e5:5.2f} L"


def irr(sid, c, fee):
    f = lambda q: ev(sid, c, M + [("finance", "discount_rate", q)], fee)["operator"]["npv"]
    return solve(lambda q: -f(q), 0.001, 0.8) if f(0.001) > 0 else None


def keep(sid, c, hurdle):
    e = solve(lambda x: ev(sid, c, M + [("finance", "discount_rate", hurdle)], x)["operator"]["npv"], 0.0, 100.0)
    return (ev(sid, c, M, e)["discom"]["npv"], e) if e is not None else (None, None)


print("world | config | kVA | peak load % rating (no LEO -> LEO) | overload kVAh/yr | thermal fail %/yr | total @9% / @35% "
      "overload share | DT life yrs | op NPV @max | IRR | BESCOM keeps @12% (fee) | outage h/home: total, essential-supplied")
for reg in ("peri", "urban", "rural"):
    for tag in ("", "_L100", "_L115", "_L130", "_pv25"):
        sid = f"lc_{reg}{tag}"
        if not Path(f"eval/results/{sid}.json").exists():
            print(f"{sid}: not run"); continue
        sw, phys, base, nb, sc = prep(sid)
        hh = sc["households"]["count"]
        kva = sc["neighbourhood"]["transformer_kva"]
        for c in [x for x in sw["params"]["configs"] if x != "baseline"]:
            r0, dmax, opm = at_max(sid, c, M)
            r = ev(sid, c, M, dmax) if dmax is not None else r0
            x = r["reliability"]
            k12, fee12 = keep(sid, c, 0.12)
            i = irr(sid, c, dmax) if dmax is not None else None
            fb, fl = x["dt_failure_rate_pct_base"], x["dt_failure_rate_pct"]
            tot = " / ".join(f"{fb + FLEET[reg] * (1 - s):4.2f}->{fl + FLEET[reg] * (1 - s):4.2f}" for s in SHARES)
            print(f"{sid:<14} {c:<30} {kva:6.1f} | {base['peak_loading_max']:4.0f} -> {phys[c]['peak_loading_max']:4.0f} | "
                  f"{x['overload_kvah_base']:6.0f} -> {x['overload_kvah']:6.0f} | {fb:5.2f} -> {fl:5.2f} | {tot} | "
                  f"{x['dt_life_years_base'] or 0:5.1f} -> {x['dt_life_years'] or 0:5.1f} | {L(opm)} | "
                  f"{'  -  ' if i is None else f'{100 * i:4.1f}%'} | {L(k12)} ({'-' if fee12 is None else f'Rs {fee12:.2f}'}) | "
                  f"{x['customer_outage_hours_base'] / hh:5.1f}, {x['customer_outage_hours_with_essential_supply'] / hh:5.1f}")
