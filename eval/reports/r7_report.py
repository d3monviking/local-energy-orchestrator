"""Round 7 report: standard DT ratings stressed by homes (eval/stdworlds.py), battery sized to the DT.

    PYTHONPATH=. .venv/bin/python eval/reports/r7_report.py > eval/logs/r7_report.txt

Settings as eval/reports/final_summary.py (STD: 10-yr battery, O&M 2% + 0.5%, deferral counted; DFPO Rs 2,000/kW-yr;
operator figures at BESCOM's maximum fee; "BESCOM keeps" at the fee giving the operator 12%). Inverters by DT:
25 kVA one small 8 kW hybrid per phase (Rs 1,20,750); 63-250 kVA Deye 50 kW units (Rs 4.76 L each, 50/3 kW per phase).

Failures: thermal (this DT, from the model) + the failures overload does not cause, at the division rate x
(1 - overload share), unchanged by LEO; overload share 9% (IJERT: 30 of 348) and 35% (adding insulation failures).
Islanding during a failed DT's 24-h replacement: the block runs the LV network at the essential supply until it is
empty (report-time; failures are not simulated as events).
"""
import json
from pathlib import Path

exec(open("eval/reports/r5_report.py").read().split(chr(10) + "print(\"\\n## A.")[0])

DFPO = [("dfpo", "payment_rs_per_kw_year", 2000), ("dfpo", "penalty_rs_per_kw_year", 2000)]
DEYE_UNIT = [("capex", "inverter_rs_per_unit", 476060 / 3), ("capex", "inverter_unit_max_kw", 50 / 3)]
SMALL_UNIT = [("capex", "inverter_rs_per_unit", 120750), ("capex", "inverter_unit_max_kw", 8)]
FLEET = {"rural": 7.63, "peri": 6.55, "urban": 2.42}      # BESCOM DT failure rate %/yr by division (docs/sources.md)
SHARES = (0.09, 0.35)
VOLL = 40.0                                                # economics.yaml value_of_lost_load_rs_per_kwh (societal)
L = lambda x: "     -" if x is None else f"{x / 1e5:6.2f} L"
WORLDS = sorted(p.stem for p in Path("eval/results").glob("r7_*.json"))


def mods(kva):
    return [m for m in STD if m[1] not in ("inverter_rs_per_unit", "inverter_unit_max_kw")] + DFPO + \
        (SMALL_UNIT if kva <= 25 else DEYE_UNIT)


def irr(sid, c, M, fee):
    f = lambda q: ev(sid, c, M + [("finance", "discount_rate", q)], fee)["operator"]["npv"]
    return solve(lambda q: -f(q), 0.001, 0.8) if f(0.001) > 0 else None


def keep(sid, c, M, hurdle=0.12):
    e = solve(lambda x: ev(sid, c, M + [("finance", "discount_rate", hurdle)], x)["operator"]["npv"], 0.0, 100.0)
    return (ev(sid, c, M, e)["discom"]["npv"], e) if e is not None else (None, None)


def region_of(sid):
    return next(r for r in FLEET if f"_{r}" in sid)


for sid in WORLDS:
    sw, phys, base, nb, sc = prep(sid)
    reg, kva, hh = region_of(sid), sc["neighbourhood"]["transformer_kva"], sc["households"]["count"]
    M = mods(kva)
    print(f"\n### {sid}: {kva:g} kVA, {hh} homes, rooftop solar {100 * sc['households']['shares']['has_pv']:.1f}%, "
          f"peak loading with no LEO {base['peak_loading_max']:.0f}%")
    print("config | battery/phase | peak % | overload kVAh/yr | thermal fail %/yr | total fail @9% / @35% | DT life yrs | "
          "op NPV @max | IRR | BESCOM keeps @12% (fee) | outage h/home: all, essential-supplied")
    for c in [x for x in sw["params"]["configs"] if x != "baseline"]:
        r0, dmax, opm = at_max(sid, c, M)
        r = ev(sid, c, M, dmax) if dmax is not None else r0
        x = r["reliability"]
        k12, fee12 = keep(sid, c, M)
        i = irr(sid, c, M, dmax) if dmax is not None else None
        fb, fl = x["dt_failure_rate_pct_base"], x["dt_failure_rate_pct"]
        tot = " / ".join(f"{fb + FLEET[reg] * (1 - s):4.2f}->{fl + FLEET[reg] * (1 - s):4.2f}" for s in SHARES)
        bat = sw["params"]["configs"][c]["battery"]
        print(f"{c:<14} {bat[0]:5.1f} kWh {bat[1]:5.2f} kW | {base['peak_loading_max']:4.0f}->{phys[c]['peak_loading_max']:4.0f} | "
              f"{x['overload_kvah_base']:6.0f}->{x['overload_kvah']:6.0f} | {fb:5.2f}->{fl:5.2f} | {tot} | "
              f"{x['dt_life_years_base'] or 0:7.1f}->{x['dt_life_years'] or 0:7.1f} | {L(opm)} | "
              f"{'  -  ' if i is None else f'{100 * i:4.1f}%'} | {L(k12)} ({'-' if fee12 is None else f'Rs {fee12:.2f}'}) | "
              f"{x['customer_outage_hours_base'] / hh:5.1f}, {x['customer_outage_hours_with_essential_supply'] / hh:5.1f}")

    # ---- Savings ledger for the final design and the final design + islanding (per year unless marked)
    for c in ("r7_final", "r7_final_isl"):
        if c not in sw["params"]["configs"]:
            continue
        r0, dmax, opm = at_max(sid, c, M)
        k12, fee12 = keep(sid, c, M)
        r = ev(sid, c, M, fee12 if fee12 is not None else dmax)       # the ledger at the 12%-operator fee
        d, o, h, x, p = r["discom"], r["operator"], r["households"], r["reliability"], r["physical"]
        ph = h["per_household"]
        fail_avoided = [(x["dt_failure_rate_pct_base"] - x["dt_failure_rate_pct"]) / 100.0]
        isl_h = x["customer_outage_hours_with_essential_supply"]
        # Failed-DT wait (24 h): the block (usable energy) runs the essential supply; kW per home from the sim's islanding.
        usable = 3 * sw["params"]["configs"][c]["battery"][0] * 0.8
        kw_home = (x["island_kwh"] / isl_h) if isl_h else 0.15 * 0.5
        fail_rate = (x["dt_failure_rate_pct"] + FLEET[reg] * (1 - SHARES[0])) / 100.0
        dtf_h_home = fail_rate * 24.0
        dtf_cov_home = fail_rate * min(24.0, usable / (hh * kw_home)) if c.endswith("isl") else 0.0
        fee_txt = "-" if fee12 is None else f"Rs {fee12:.2f}/kWh"
        print(f"  ledger {c} (BESCOM pays the evening fee {fee_txt}, operator earns 12%):")
        print(f"    BESCOM/yr: power purchase saved Rs {d['power_purchase_saved']:,.0f}; DFPO penalty avoided Rs "
              f"{d['dfpo_penalty_avoided']:,.0f} (paid on as capacity); DT failures avoided Rs {d.get('dt_failures_avoided', 0):,.0f}; "
              f"fee to operator Rs {-d['paid_to_operator_energy']:,.0f}; net Rs {d['net']:,.0f}/yr; NPV {L(d['npv'])}; "
              f"upgrade deferred {x['dt_augmentation_deferral_years'] or 0:.1f} yrs (counted Rs {x['dt_deferral_counted_rs']:,.0f}); "
              f"LT losses {x['loss_kwh_base']:,.0f} -> {x['loss_kwh']:,.0f} kWh")
        print(f"    Households/yr: Rs 0 paid by any home; solar homes Rs {h['payouts_total_rs']:,.0f} (Rs 2/kWh stored); SMS DR "
              f"Rs {h['dr_incentives_rs']:,.0f}; pump homes' ToD saving Rs {ph['pump_home_tod_saving_rs']:,.0f} each; critical "
              f"premises pay backup fees Rs {h['backup_fees_paid_rs']:,.0f}")
        print(f"    Outages per home/yr: grid outages {x['customer_outage_hours_base'] / hh:.1f} h, essential supply on "
              f"{isl_h / hh:.1f} h ({x['island_kwh']:,.0f} kWh, Rs {x['island_kwh'] * VOLL:,.0f} at VoLL Rs {VOLL:.0f}/kWh); failed-DT "
              f"wait {dtf_h_home:.2f} h, essential supply on {dtf_cov_home:.2f} h")
        print(f"    Operator: capex Rs {o['capex_total']:,.0f} (" + ", ".join(f"{k} {v:,.0f}" for k, v in o["capex"].items() if v) +
              f"); NPV at BESCOM's max fee {L(opm)}")
        print(f"    Network: evening peak mean {x['evening_peak_kw_mean_base']:.0f} -> {x['evening_peak_kw_mean']:.0f} kW, max "
              f"{x['evening_peak_kw_max_base']:.0f} -> {x['evening_peak_kw_max']:.0f}; undervoltage {x['undervoltage_customer_hours_base']:,.0f} "
              f"-> {x['undervoltage_customer_hours']:,.0f} cust-h; overvoltage {x['overvoltage_customer_hours_base']:,.0f} -> "
              f"{x['overvoltage_customer_hours']:,.0f} cust-h; rooftop solar kept local {x['solar_absorbed_kwh']:,.0f} kWh")
        if c.endswith("isl"):
            # Break-even switch price: the operator still earns 12% with islanding at BESCOM's max fee for it.
            f = lambda s: ev(sid, c, M + [("finance", "discount_rate", 0.12), ("capex", "island_switch_rs_by_amps", {}),
                                          ("capex", "island_switch_rs", s)], dmax)["operator"]["npv"]
            be = solve(lambda s: -f(s), 0.0, 5e6) if dmax is not None and f(0.0) > 0 else None
            print(f"    Islanding switch: Rs {o['capex'].get('island_switch', 0):,.0f} in capex (Socomec ATyS R 4P, sized to the DT); break-even (operator at 12%) "
                  f"{'none: islanding does not reach 12% even with a free switch' if be is None else f'Rs {be:,.0f}'}")
