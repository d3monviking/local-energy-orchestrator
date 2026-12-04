"""Overnight report: runs 1-5 of docs/run_queue.md. Prints markdown-ish tables."""
exec(open("eval/reports/r3report.py").read().split("for reg in REG:")[0])
OM = [("opex", "maintenance_pct_of_capex", 2.0), ("opex", "insurance_pct_of_capex", 0.5)]
NI = [("capex", "install_commissioning_pct", 0)]
DF = [("discom", "count_deferral", True)]
STD = DEYE + LIFE10 + OM + DF
SM = [("capex", "sensors_concentrator_rs", 0), ("capex", "busbar_ct_rs", 0), ("capex", "edge_gateway_rs", 0),
      ("opex", "technician_rs_per_month", 0), ("opex", "sim_data_rs_per_dt_month", 0)]   # smart meters verify DR
S2C = [("operator", "stream2_basis", "solar_contribution")]
TARGET = {"rural": 7.63, "peri": 6.55, "urban": 2.42}
HH = {}
PV1 = sum(1 / 1.1 ** t for t in range(1, 11))
ex = lambda s: Path(f"eval/results/{s}.json").exists()


def row(sid, c, mods=STD):
    sw, phys, base, nb, sc = prep(sid)
    r, dmax, opm = at_max(sid, c, mods)
    x = r["reliability"]; hh = sc["households"]["count"]
    return r, dmax, opm, x, hh, phys[c]


def X_needed(opm, kw, tgt=5e5):
    return None if opm is None or kw <= 0 else max(0.0, (tgt - opm) / (PV1 * 0.8 * kw))


print("\n## 1. Overload share of failures")
print("share | design | thermal failure %/yr (base -> LEO) | + non-overload (unchanged) | total base -> LEO | hours over rating | low-V h/home | op NPV @BESCOM max | X for +5 L")
for reg in REG:
    for sh, sid in ((30, f"ov30_{reg}"), (50, f"ov50_{reg}"), (100, f"r3_{reg}")):
        if not ex(sid):
            print(f"{reg} {sh}%: not run"); continue
        add = (1 - sh / 100) * TARGET[reg]
        for c in ("leo_60_15", "leo_60_15_px"):
            r, dmax, opm, x, hh, ph = row(sid, c)
            fb, fl = x["dt_failure_rate_pct_base"], x["dt_failure_rate_pct"]
            Xn = X_needed(opm, ph["verified_peak_kw"])
            print(f"{reg:<6}{sh:>4}% {c:<14} {fb:5.2f} -> {fl:5.2f} | +{add:4.2f} | {fb+add:5.2f} -> {fl+add:5.2f} | "
                  f"{x['overload_hours_base']:5.0f} -> {x['overload_hours']:5.0f} | {x['undervoltage_customer_hours_base']/hh:4.0f} -> "
                  f"{x['undervoltage_customer_hours']/hh:4.0f} | {L(opm)} | {'' if Xn is None else f'Rs {Xn:,.0f}/kW-yr'}")

print("\n## 2. DR on system-peak evenings (per year)")
print("design | events | offers | accepted | verified kWh | mean kW cut/event | incentive Rs | verified peak kW | op NPV @max | op NPV @max, smart meters")
for reg in REG:
    sid = f"r3_{reg}_drsys"
    if not ex(sid) or "dr_system" not in json.load(open(f"eval/results/{sid}.json"))["params"]["configs"]:
        print(f"{reg}: not run"); continue
    sc_ = json.load(open(f"eval/results/{sid}.json"))["params"]["scale_to_year"]
    for c in ("dr_only", "dr_system", "dr_system_paid", "leo_60_15", "leo_60_15_drsys", "leo_60_15_drsys_paid"):
        r, dmax, opm, x, hh, ph = row(sid, c)
        sm = at_max(sid, c, STD + SM)[2] if prep(sid)[0]["params"]["configs"][c]["battery"] is None else None
        ev_ = ph["dr_events"]
        print(f"{reg:<6}{c:<22} {ev_:5.0f} {ph['dr_offers']:6.0f} {ph['dr_accepted']:6.0f} {ph['dr_verified_kwh']:7.0f} "
              f"{(ph['dr_reduction_kw_sum']/ev_ if ev_ else 0):5.1f} {ph['dr_incentive_rs']:7.0f} {ph['verified_peak_kw']:5.1f} {L(opm)} {L(sm)}")

print("\n## 4. Huang et al. reference-trajectory planner")
print("design | failure % | hours over rating | low-V h/home | evening peak % rating | BESCOM saves/yr | op NPV @max | (no install) | X for +5 L")
for reg in REG:
    sid = f"r3_{reg}_irt"
    if not ex(sid):
        print(f"{reg}: not run"); continue
    sw, phys, base, nb, sc = prep(sid)
    rating = sw["params"]["transformer_kva"] * 0.95
    for c in ("leo_60_15", "leo_60_15_px", "leo_60_15_irt", "leo_60_15_irt2"):
        r, dmax, opm, x, hh, ph = row(sid, c)
        opn = at_max(sid, c, STD + NI)[2]
        Xn = X_needed(opm, ph["verified_peak_kw"])
        print(f"{reg:<6}{c:<15} {x['dt_failure_rate_pct_base']:5.2f} -> {x['dt_failure_rate_pct']:5.2f} | {x['overload_hours']:5.0f} | "
              f"{x['undervoltage_customer_hours']/hh:4.0f} | {100*x['evening_peak_kw_mean']/rating:4.0f}% | "
              f"{r['discom']['power_purchase_saved']/1e3:5.0f}k | {L(opm)} | {L(opn)} | {'' if Xn is None else f'Rs {Xn:,.0f}'}")

print("\n## 3/5. Payout variants, battery price, smart meters (operator NPV at BESCOM max fee)")
for reg in REG:
    sid = f"r3_{reg}_irt" if ex(f"r3_{reg}_irt") else f"r3_{reg}"
    for c in ("leo_60_15", "leo_60_15_px", "leo_60_15_irt", "leo_60_15_irt2"):
        if c not in prep(sid)[1]:
            continue
        cells = []
        for lbl, m in (("alpha .2 (now)", STD), ("Stream 2 = solar put in only", STD + S2C), ("no household share", STD + [("operator", "alpha", 0.0)])):
            cells.append(f"{lbl}: {L(at_max(sid, c, m)[2])}")
        bp = []
        for p in (4200, 5000, 6000, 10000, 13600):
            bp.append(f"Rs {p:,}: {L(at_max(sid, c, STD + [('capex', 'battery_rs_per_kwh', p)])[2])}")
        print(f"{reg:<6}{c:<15} " + " | ".join(cells) + "\n" + " " * 21 + "battery price -> " + " | ".join(bp))

print("\n## 5. BESCOM-owned (battery, inverters, backup circuits on BESCOM's books; household rebate paid by BESCOM)")
r_ = 0.10
pv = lambda x, g=0.0: sum(x * (1 + g) ** (t - 1) / (1 + r_) ** t for t in range(1, 11))
for reg in REG:
    sid = f"r3_{reg}_irt" if ex(f"r3_{reg}_irt") else f"r3_{reg}"
    hh = prep(sid)[4]["households"]["count"]
    for c in ("leo_60_15", "leo_60_15_px", "leo_60_15_irt", "leo_60_15_irt2"):
        if c not in prep(sid)[1]:
            continue
        sw_ = prep(sid)[0]; r = ev(sid, c, DEYE + LIFE10 + OM); cap = r["operator"]["capex"]; o = r["operator"]["opex"]; d = r["discom"]; x = r["reliability"]
        B = (cap["battery_packs"] + cap["inverters"] + cap["backup_circuit"]) * 1.12
        O = cap["sensors_and_gateways"] * 1.12 + cap["registration_setup"]
        op_opex = o["technician"] + o["cloud_connectivity"] + o["sms"] + O * 0.025
        backup = r["operator"]["revenue"]["backup_fees"]
        rebate = r["operator"]["payouts"]
        aug = BASE["discom"].get("dt_augmentation_rs_by_kva", {}).get(int(sw_["params"]["transformer_kva"]), BASE["discom"]["dt_augmentation_rs"])
        defer = aug * (1 - (1 + r_) ** -x["dt_augmentation_deferral_years"]) if x["dt_augmentation_deferral_years"] else 0
        ben = pv(d["power_purchase_saved"] + d["dfpo_penalty_avoided"], 0.05) + pv(backup) + max(pv(d["dt_failures_avoided"], 0.05), defer)   # failures avoided OR deferral, never both
        bes = lambda F: -B + ben - pv(B * 0.025, 0.05) - pv(F) - pv(rebate)
        F0 = (O + pv(op_opex, 0.05)) / pv(1); F5 = (O + pv(op_opex, 0.05) + 5e5) / pv(1)
        print(f"{reg:<6}{c:<15} BESCOM capex {B/1e5:5.2f} L, benefits {ben/1e5:5.2f} L, household rebate {rebate/1e3:4.0f}k/yr | "
              f"op at break-even (fee {F0/1e3:3.0f}k/yr): BESCOM NPV {bes(F0)/1e5:5.2f} L | op +5 L (fee {F5/1e3:3.0f}k/yr): BESCOM {bes(F5)/1e5:5.2f} L "
              f"({max(0, -bes(F5))/pv(1)/hh/12:.0f} Rs/home/month)")
