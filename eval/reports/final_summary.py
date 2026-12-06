"""Final-design figures for the demo (DISCOM Impact page): web/public/final_design.json.

PYTHONPATH=. .venv/bin/python eval/reports/final_summary.py
Needs eval/results/r3_{rural,peri,urban}_irtpv2.json (local sweeps). The settings are the ones every figure in
docs/results_r5.md J.5-J.9 uses: STD (one 50 kW Deye inverter, 10-yr battery, O&M 2% + 0.5%, upgrade deferral counted),
DFPO Rs 2,000/kW-yr, BESCOM paying its maximum fee for the operator NPV and IRR.
"""
import json
from pathlib import Path

exec(open("eval/reports/r5_report.py").read().split(chr(10) + "print(\"\\n## A.")[0])

M = STD + [("dfpo", "payment_rs_per_kw_year", 2000), ("dfpo", "penalty_rs_per_kw_year", 2000)]
NOLOSS = [("kerc", "transmission_loss_pct", 0), ("kerc", "distribution_loss_upstream_pct", 0)]
FINAL = "leo_60_15_pxgd_sun_nc"
UPTAKE = [("leo_60_15_pxgd_sun_nc_ss00", 0), ("leo_60_15_pxgd_sun_nc_ss05", 5), ("leo_60_15_pxgd_sun_nc_ss15", 15),
          (FINAL, 30), ("leo_60_15_pxgd_sun_nc_ss50", 50)]
NAMES = {"rural": "Rural · 63 kVA · 100 homes", "peri": "Peri-urban · 100 kVA · 150 homes", "urban": "Urban · 100 kVA · 150 homes"}
R = lambda x, n=0: None if x is None else round(float(x), n)


def irr(sid, c, fee):
    f = lambda q: ev(sid, c, M + [("finance", "discount_rate", q)], fee)["operator"]["npv"]
    return solve(lambda q: -f(q), 0.001, 0.8) if f(0.001) > 0 else None


def keep(sid, c, hurdle):
    """BESCOM's NPV when it pays the fee that gives the operator exactly `hurdle`."""
    e = solve(lambda x: ev(sid, c, M + [("finance", "discount_rate", hurdle)], x)["operator"]["npv"], 0.0, 100.0)
    return (ev(sid, c, M, e)["discom"]["npv"], e) if e is not None else (None, None)


out = {"design": {
    "config": FINAL,
    "battery": "60 kWh + 15 kW per phase (180 kWh per DT), one 50 kW inverter",
    "control": "day-ahead plan on IEX prices with the rating guard on ordinary days; night charging when the night is cheaper",
    "solar_shift": "enrolled homes' evening pump / washer / EV load runs in a 2-h midday slot (Rs 1,050 plug, no payment to the home)",
    "solar_homes": "Rs 2 per rooftop kWh the battery absorbs, on top of BESCOM net metering",
    "backup": "critical premises powered through load-shedding, for a fee",
}, "settings": {
    "horizon_years": 10, "discount_rate": 0.10, "dfpo_rs_per_kw_year": 2000, "battery_rs_per_kwh": 5000,
    "inverter": "Deye 50 kW, Rs 4.76 L", "battery_life_years": 10, "operator_figures_at": "BESCOM's maximum fee (BESCOM NPV 0)",
    "simulated_days": 84, "note": "12 sampled weeks scaled to a year; today's ~1% rooftop solar",
}, "regions": {}}

for reg in REG:
    sid = f"r3_{reg}_irtpv2"
    sw, phys = prep(sid)[:2]
    r0, dmax, opm = at_max(sid, FINAL, M)
    r = ev(sid, FINAL, M, dmax)
    rel, o, d, h, rn, k = r["reliability"], r["operator"], r0["discom"], r["households"], r["renewables"], r["kerc_tests"]
    no_loss = ev(sid, FINAL, M + NOLOSS)["discom"]["power_purchase_saved"]
    k12, fee12 = keep(sid, FINAL, 0.12)
    k14, fee14 = keep(sid, FINAL, 0.14)
    i = irr(sid, FINAL, dmax)
    up = []
    for c, pct in UPTAKE:
        if c not in sw["params"]["configs"]:
            continue
        _, dm, om = at_max(sid, c, M)
        rr = ev(sid, c, M, dm); kk, _ = keep(sid, c, 0.12); ii = irr(sid, c, dm)
        up.append({"uptake_pct": pct, "plugs": phys[c].get("solar_shift_homes", 0), "kwh_moved_per_year": R(phys[c].get("dr_solar_shift_kwh", 0)),
                   "dt_failure_pct": R(rr["reliability"]["dt_failure_rate_pct"], 2), "operator_npv_rs": R(om),
                   "operator_irr_pct": R(ii and 100 * ii, 1), "bescom_keeps_at_12pct_rs": R(kk)})
    out["regions"][reg] = {
        "name": NAMES[reg],
        "reliability": {
            "dt_failure_pct_per_year": {"no_leo": R(rel["dt_failure_rate_pct_base"], 2), "leo": R(rel["dt_failure_rate_pct"], 2)},
            "evening_peak_kw_mean": {"no_leo": R(rel["evening_peak_kw_mean_base"], 1), "leo": R(rel["evening_peak_kw_mean"], 1)},
            "evening_peak_kw_max": {"no_leo": R(rel["evening_peak_kw_max_base"], 1), "leo": R(rel["evening_peak_kw_max"], 1)},
            "overload_kvah_per_year": {"no_leo": R(rel["overload_kvah_base"]), "leo": R(rel["overload_kvah"])},
            "undervoltage_customer_hours_per_year": {"no_leo": R(rel["undervoltage_customer_hours_base"]), "leo": R(rel["undervoltage_customer_hours"])},
            "dt_life_years": {"no_leo": R(rel["dt_life_years_base"], 1), "leo": R(rel["dt_life_years"], 1)},
            "upgrade_deferred_years": R(rel["dt_augmentation_deferral_years"], 1),
            "critical_premise_availability_pct": R(rel["critical_premise_availability_pct"], 1),
            "verified_peak_cut_kw": R(phys[FINAL]["verified_peak_kw"], 1),
            "dt_and_lt_losses_kwh_per_year": {"no_leo": R(rel["loss_kwh_base"]), "leo": R(rel["loss_kwh"])},
        },
        "operator": {
            "capex_rs": {kk_: R(v) for kk_, v in o["capex"].items()}, "capex_total_rs": R(o["capex_total"]),
            "revenue_per_year_rs": {kk_: R(v) for kk_, v in o["revenue"].items()}, "revenue_total_per_year_rs": R(o["revenue_total"]),
            "opex_per_year_rs": R(o["opex_total"]), "paid_to_solar_homes_per_year_rs": R(o["payouts"]),
            "net_cash_per_year_rs": R(o["net_cash_per_year"]), "npv_rs": R(opm), "irr_pct": R(i and 100 * i, 1),
            "payback_years": R(o["payback_years"], 1), "cost_per_household_month_rs": R(o["cost_per_household_month"]),
        },
        "bescom": {
            "power_purchase_saved_per_year_rs": R(d["power_purchase_saved"]),
            "of_which_upstream_losses_avoided_per_year_rs": R(d["power_purchase_saved"] - no_loss),
            "dfpo_penalty_avoided_per_year_rs": R(d["dfpo_penalty_avoided"]),
            "dt_failures_avoided_per_year_rs": R(d["dt_failures_avoided"]),
            "upgrade_deferral_pv_rs": R(rel["dt_deferral_pv_rs"]),
            "max_fee_rs_per_evening_kwh": R(dmax, 2),
            "keeps_npv_if_operator_needs_12pct_rs": R(k12), "fee_for_12pct_rs_per_kwh": R(fee12, 2),
            "keeps_npv_if_operator_needs_14pct_rs": R(k14), "fee_for_14pct_rs_per_kwh": R(fee14, 2),
            "kerc_trc_ratio": R(k["trc_bc_ratio"], 2),
        },
        "households": {
            "upfront_cost_rs": 0, "monthly_charge_rs": 0, "tariff_change": "none",
            "solar_homes_paid_per_year_rs": R(h["payouts_total_rs"]),
            "critical_premises_backup_fees_per_year_rs": R(h["backup_fees_paid_rs"]),
            "plug_homes": "free Rs 1,050 plug, no cash",
        },
        "renewables": {
            "battery_charge_in_solar_hours_share": R(rn["battery_charge_solar_hours_share"], 2),
            "evening_gap_share_of_daily_draw": {"no_leo": R(rn["evening_gap_share_of_daily_draw_base"], 2), "leo": R(rn["evening_gap_share_of_daily_draw"], 2)},
            "rooftop_solar_kept_local_kwh_per_year": R(rn["rooftop_solar_kept_local_kwh"]),
            "flexible_load_moved_to_solar_hours_kwh_per_year": R(rn["flexible_load_moved_to_solar_hours_kwh"]),
        },
        "plug_uptake_sensitivity": up,
    }

rg = out["regions"].values()
lo = lambda f: min(f(x) for x in rg); hi = lambda f: max(f(x) for x in rg)
per_k = lambda f: [R(lo(f) * 1000 / 1e7, 1), R(hi(f) * 1000 / 1e7, 1)]   # Rs per DT -> Rs crore per 1,000 DTs
pk = lambda x: x["reliability"]["verified_peak_cut_kw"]
out["scale_per_1000_dts"] = {
    "investment_cr": per_k(lambda x: x["operator"]["capex_total_rs"]),
    "power_purchase_saved_cr_per_year": per_k(lambda x: x["bescom"]["power_purchase_saved_per_year_rs"]),
    "upstream_losses_avoided_cr_per_year": per_k(lambda x: x["bescom"]["of_which_upstream_losses_avoided_per_year_rs"]),
    "bescom_keeps_10yr_npv_cr_at_12pct": per_k(lambda x: x["bescom"]["keeps_npv_if_operator_needs_12pct_rs"]),
    "peak_cut_mw": [R(lo(pk), 0), R(hi(pk), 0)],
    "not_counted_avoided_new_capacity_cr_per_year": [R(lo(pk) * 1000 * 1780 / 1e7, 1), R(hi(pk) * 1000 * 3480 / 1e7, 1)],
    "notes": "1 crore = 100 lakh. Avoided new capacity at the 2025-26 2-h BESS tender range Rs 1,780-3,480/kW-yr; not in any figure "
             "above, overlaps the DFPO payment, and assumes DT peaks coincide with the system peak. BESCOM's fixed capacity charges "
             "(Rs 10,718 Cr, existing contracts) are not reduced.",
}
Path("web/public").mkdir(parents=True, exist_ok=True)
Path("web/public/final_design.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
print("wrote web/public/final_design.json")
