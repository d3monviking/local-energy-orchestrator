"""eval/economics.py — unit economics from a simulation sweep.

Physical quantities come from eval/sweep.py (kWh shifted, grid import by
hour, transformer ageing, backup minutes, DR offers and payouts). Prices
and costs come from economics.yaml. This file only multiplies the two, so
updating a price never needs a re-run of the simulation:

    python -m eval.economics --sweep-id year

Three ledgers, each against the no-LEO baseline:

  operator   revenue (DFPO flexibility payments, energy settlement on its
             own connection, backup fees) minus household payouts (alpha x
             revenue, Architecture §12.2), opex and capital.
  DISCOM     change in power purchase cost (hour-by-hour grid import x
             hourly price, so round-trip losses, DR rebound and network
             losses are all inside it), avoided DFPO penalty, transformer
             failures avoided by slower ageing, minus what it pays the
             operator and retail revenue lost to DR.
  households payouts received, backup supply for critical premises, and
             outage hours avoided.

Results go to eval/results/econ_<sweep>.json and the eval_economics table
for the web app.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np
import psycopg2.extras
import yaml

HERE = Path(__file__).resolve().parent


def load_assumptions() -> dict:
    return yaml.safe_load(open(HERE.parent / "economics.yaml"))


def annual_physical(sweep: dict, prices: dict[str, list[float]] | None = None,
                    evening: tuple[int, int] = (18, 23)) -> dict[str, dict]:
    """Per configuration: annualised sums and 24-hour profiles.

    With `prices` ({ISO date: 24 hourly Rs/kWh}, eval/iex_prices.load), each
    simulated day's grid import is also priced at that day's IEX prices and
    kept as two sums: evening hours (`evening`, IST) and all other hours.
    """
    scale = sweep["params"]["scale_to_year"]
    eve = np.array([evening[0] <= h < evening[1] for h in range(24)])
    if prices is not None:
        missing = sorted({r["day"] for r in sweep["rows"]} - set(prices))
        if missing:
            raise ValueError(f"no IEX prices for {len(missing)} simulated days, e.g. {missing[:3]}; "
                             f"add the months to arch/iex_prices/ and run python -m eval.iex_prices")
    out: dict[str, dict] = {}
    for r in sweep["rows"]:
        m, c = r["metrics"], r["config"]
        a = out.setdefault(c, {"days": 0, "peak_loading": [], "evening_peak_kw": [], "ep_by_day": {},
                               "dr_offered_rs": {}, "dr_reduction_kw_sum": 0.0,
                               **{k: np.zeros(24) for k in ("import_h", "charge_h", "discharge_h")}})
        a["days"] += 1
        a["peak_loading"].append(m["peak_loading_pct"])
        a["evening_peak_kw"].append(m["evening_peak_kw"])
        a["ep_by_day"][r["day"]] = m["evening_peak_kw"]
        for k, v in m["dr"].get("offered_rs", {}).items():
            a["dr_offered_rs"][k] = a["dr_offered_rs"].get(k, 0.0) + v * scale
        a["dr_reduction_kw_sum"] += m["dr"].get("reduction_kw", 0.0)
        a["import_h"] += np.array(m["import_kwh_by_hour"]) * scale
        if prices is not None:
            cost = np.array(m["import_kwh_by_hour"]) * np.array(prices[r["day"]]) * scale
            a["import_cost_eve"] = a.get("import_cost_eve", 0.0) + float(cost[eve].sum())
            a["import_cost_oth"] = a.get("import_cost_oth", 0.0) + float(cost[~eve].sum())
        a["charge_h"] += np.array(m["charge_kwh_by_hour"]) * scale
        a["discharge_h"] += np.array(m["discharge_kwh_by_hour"]) * scale
        for k in ("overload_hours", "overload_kvah", "aging_hours", "loss_kwh", "cust_min_under", "cust_min_over",
                  "trips", "trip_cust_min", "outage_cust_min", "shed_cust_min", "crit_out_min", "crit_served_min",
                  "backup_kwh", "absorbed_export_kwh", "export_kwh", "energy_served_kwh"):
            a[k] = a.get(k, 0.0) + m[k] * scale
        for k in ("island_cust_min", "island_kwh"):          # islanded essential supply (configs with island_kw_home)
            a[k] = a.get(k, 0.0) + m.get(k, 0.0) * scale
        for k in ("offers", "accepted", "verified_kwh", "incentive_rs", "rebound_kwh", "events",
                  "pump_shift_kwh", "solar_shift_kwh", "geyser_shift_kwh", "ac_curtail_kwh", "ac_paid_rs", "precool_kwh", "ac_rebound_kwh", "ac_events",
                  "ac_participants"):
            a["dr_" + k] = a.get("dr_" + k, 0.0) + m["dr"].get(k, 0.0) * scale
    for a in out.values():
        pl, ep = a.pop("peak_loading"), a.pop("evening_peak_kw")
        a["peak_loading_mean"], a["peak_loading_max"] = float(np.mean(pl)), float(np.max(pl))
        a["evening_peak_kw_mean"], a["evening_peak_kw_max"] = float(np.mean(ep)), float(np.max(ep))
    return out


def _hours(lo_hi: list[int]) -> np.ndarray:
    lo, hi = lo_hi
    return np.array([lo <= h < hi for h in range(24)])


def capex_breakdown(cfg: dict, n_backup: int, A: dict, n_smart: tuple = (0, 0)) -> dict:
    """Capital per DT. Cluster-shared items are divided by the cluster size."""
    c, om = A["capex"], A["operating_model"]
    items = {"sensors_and_gateways": c["sensors_concentrator_rs"] + 3 * c["busbar_ct_rs"] + c["edge_gateway_rs"]}
    if cfg.get("smart") or cfg.get("smart_ac"):
        sdc = A.get("smart_dr", {})
        items["smart_relays_controllers"] = (n_smart[0] * sdc.get("pump_relay_rs", 0)
                                             + n_smart[1] * sdc.get("ac_controller_rs", 0))
    if cfg.get("solar_shift"):
        # One 16 A smart plug / timer per enrolled home (same researched device price as the pump relay).
        items["solar_shift_plugs"] = n_smart[2] * A.get("smart_dr", {}).get("pump_relay_rs", 0) if len(n_smart) > 2 else 0.0
    if cfg["battery"]:
        cap_kwh, power_kw = cfg["battery"]
        items["battery_packs"] = 3 * cap_kwh * c["battery_rs_per_kwh"]
        items["inverters"] = 3 * int(np.ceil(power_kw / c["inverter_unit_max_kw"])) * c["inverter_rs_per_unit"]
        items["backup_circuit"] = n_backup * c["backup_circuit_per_premise_rs"]
        if cfg.get("island_kw_home"):
            table = {int(k): float(v) for k, v in (c.get("island_switch_rs_by_amps") or {}).items()}
            amps = A["neighbourhood"]["transformer_kva"] * 1000.0 / (3 ** 0.5 * 415.0)     # DT full-load current
            fits = [a for a in sorted(table) if a >= amps]
            items["island_switch"] = table[fits[0]] if fits else (max(table.values()) if table else c.get("island_switch_rs", 0.0))
    hardware = sum(items.values())
    items["installation"] = hardware * c["install_commissioning_pct"] / 100.0
    items["registration_setup"] = c["registration_setup_rs"] / om["dts_per_operator"]
    return items


def evaluate(cfg_name: str, cfg: dict, phys: dict, base: dict, A: dict, n_backup: int,
             energy_rate: float | None = None, alpha: float | None = None) -> dict:
    t, d, o, b = A["tariffs"], A["discom"], A["opex"], A["battery"]
    pay = A["dfpo"]["payment_rs_per_kw_year"]
    e_rate = A["dfpo"]["evening_energy_rs_per_kwh"] if energy_rate is None else energy_rate
    alpha = A["operator"]["alpha"] if alpha is None else alpha
    hh_n = A["neighbourhood"]["households"]
    peak, solar = _hours(t["peak_hours_ist"]), _hours(t["solar_hours_ist"])
    evening = np.array([16 <= h < 24 for h in range(24)])

    # Tariff the operator's own connection sees, hour by hour.
    retail_h = t["retail_rs_per_kwh"] * (1 + peak * t["tod_peak_surcharge_pct"] / 100 - solar * t["tod_solar_rebate_pct"] / 100)
    # DISCOM's marginal purchase price, hour by hour (fallback when no IEX
    # day-by-day prices are loaded). evening_price_scale scales the evening
    # price in both paths (sensitivity and threshold).
    eps = d.get("evening_price_scale", 1.0)
    purchase_h = np.where(peak, eps * d["peak_purchase_rs_per_kwh"], np.where(solar, d["solar_hours_purchase_rs_per_kwh"],
                                                                               d["avg_purchase_rs_per_kwh"]))

    discharge_kwh = float(phys["discharge_h"].sum())
    charge_kwh = float(phys["charge_h"].sum())
    # Verified evening reduction the energy part of the contract pays for:
    # battery evening discharge + SMS DR + AC events (net of pre-cooling
    # and rebound) + pump load moved out of the evening.
    dr_evening_kwh = (phys["dr_verified_kwh"] - phys["dr_rebound_kwh"] + phys["dr_ac_curtail_kwh"]
                      - phys["dr_precool_kwh"] - phys["dr_ac_rebound_kwh"] + phys["dr_pump_shift_kwh"]
                      + (phys.get("dr_solar_shift_kwh", 0.0) if A.get("renewables", {}).get("daily_shift_paid_as_dfpo_energy") else 0.0))
    flex_kwh = float(phys["discharge_h"][evening].sum()) + max(0.0, dr_evening_kwh)
    sdc = A.get("smart_dr", {})
    n_pumps, n_acs = (phys.get("smart_pumps", 0), phys.get("smart_acs", 0)) if cfg.get("smart") else (0, 0)
    if cfg.get("smart_ac") and not cfg.get("smart"):
        n_acs = phys.get("smart_acs", 0)
    n_sun = phys.get("solar_shift_homes", 0) if cfg.get("solar_shift") else 0
    dr_paid = phys["dr_incentive_rs"] + phys["dr_ac_paid_rs"] + n_pumps * 12 * sdc.get("pump_fee_rs_per_month", 0)

    # ---- Operator
    capex = capex_breakdown(cfg, n_backup, A, (n_pumps, n_acs, n_sun))
    capex_total = sum(capex.values())
    battery_capex = capex.get("battery_packs", 0.0)
    # DFPO is capacity: verified kW cut at the peak instance (run() measures
    # it on the most stressed days), paid per kW-year.
    verified_kw = phys["verified_peak_kw"]
    # Retail ToD buy/sell on the operator's connection has no KERC basis (no
    # solar-hour rebate, no credit for discharge into the network). Under the
    # aggregator contract the battery charges on the DISCOM's programme energy,
    # which the DISCOM's power-purchase line already carries. Scenarios without
    # a `contract` section keep the old behaviour.
    settle = A.get("contract", {}).get("settlement", "retail_tod")
    revenue = {
        "dfpo_capacity": verified_kw * pay,
        "evening_energy": flex_kwh * e_rate,
        "energy_settlement": (float(phys["discharge_h"] @ retail_h - phys["charge_h"] @ retail_h)
                              if settle == "retail_tod" else 0.0),
        "backup_fees": (phys["backup_kwh"] * A["backup"]["fee_rs_per_kwh"]
                        + (n_backup * 12 * A["backup"]["subscription_rs_per_premise_month"] if cfg["battery"] else 0.0)),
    }
    revenue_total = sum(revenue.values())
    # Stream 1 (payment for rooftop export the battery absorbs) is off by default since 2026-12-05: with Stream 2 on the
    # solar contribution it paid the same kWh twice (Rs 5.47 + Rs 8). operator.stream1: true restores it.
    stream1 = (phys["absorbed_export_kwh"] * (t["feed_in_tariff_rs_per_kwh"] + t["retail_rs_per_kwh"]) / 2.0
               if A["operator"].get("stream1", True) else 0.0)
    # Stream 2: rebate on discharge. basis 'solar_contribution' (default, owner's decision 2026-12-04): only up to
    # the rooftop export the battery absorbed (homes are rebated for what they put in); 'discharge': all discharge.
    s2_kwh = (min(discharge_kwh, float(phys["absorbed_export_kwh"]))
              if A["operator"].get("stream2_basis", "solar_contribution") == "solar_contribution" else discharge_kwh)
    # Rate per absorbed kWh: operator.stream2_rate_rs_per_kwh, or retail if unset (the old rule).
    s2_rate = A["operator"].get("stream2_rate_rs_per_kwh")
    stream2 = s2_kwh * (t["retail_rs_per_kwh"] if s2_rate is None else s2_rate)
    # DR payments are contractual and paid first; alpha x revenue caps the
    # total, and Streams 1-2 share whatever the DR payments leave of it.
    claims = dr_paid + stream1 + stream2
    budget = max(0.0, alpha * revenue_total)
    payouts = max(dr_paid, min(claims, budget))
    n_dt = A["operating_model"]["dts_per_operator"]
    opex = {
        "technician": 12 * o["technician_rs_per_month"] / n_dt,
        "cloud_connectivity": 12 * (o["cloud_connectivity_rs_per_month"] / n_dt + o["sim_data_rs_per_dt_month"]),
        "sms": o["sms_rs_per_message"] * (phys["dr_offers"] + o["alerts_per_household_per_year"] * hh_n),
        "insurance": capex_total * o["insurance_pct_of_capex"] / 100.0,
        "maintenance": capex_total * o["maintenance_pct_of_capex"] / 100.0,
        "mv_agency": o["mv_agency_rs_per_year"] / n_dt,
    }
    opex_total = sum(opex.values())
    usable_kwh = 3 * cfg["battery"][0] * b["usable_fraction"] if cfg["battery"] else 0.0
    efc_per_year = (discharge_kwh + phys["backup_kwh"]) / usable_kwh if usable_kwh else 0.0
    battery_life = min(b["calendar_life_years"], b["cycle_life_efc"] / efc_per_year) if efc_per_year else None
    net_cash = revenue_total - payouts - opex_total

    r, n = A["finance"]["discount_rate"], A["finance"]["horizon_years"]
    grant = capex_total * A["finance"].get("capital_grant_pct", 0) / 100.0
    # Year-by-year: the DISCOM's payments (and so the household share) rise
    # with the contract's indexation; opex rises with cost escalation. Both
    # default to 0, which reproduces the earlier flat cash flows.
    ic = A.get("contract", {}).get("indexation_pct", 0) / 100.0
    eo = A["finance"].get("opex_escalation_pct", 0) / 100.0

    def pv(x: float, g: float) -> float:
        """Present value of x in year 1, growing g a year, over the horizon."""
        return float(sum(x * (1 + g) ** (t - 1) / (1 + r) ** t for t in range(1, n + 1)))

    # Capital flows: up-front capex, battery replacements, residual value.
    asset = [-(capex_total - grant)] + [0.0] * n
    if battery_life:
        k = 1
        while k * battery_life < n:
            asset[int(np.ceil(k * battery_life))] -= battery_capex
            k += 1
        # Straight-line residual value of the pack set still in service at
        # the horizon (a replacement bought in year 7 has years left at 10).
        bought = int(np.ceil((k - 1) * battery_life)) if k > 1 else 0
        asset[n] += battery_capex * max(0.0, 1 - (n - bought) / battery_life)
    asset_pv = float(sum(f / (1 + r) ** y for y, f in enumerate(asset)))
    npv = asset_pv + pv(revenue_total - payouts, ic) - pv(opex_total, eo)
    payback = (capex_total - grant) / net_cash if net_cash > 0 else None

    # ---- DISCOM (vs baseline)
    # Upstream losses (KERC DF/DSM Regs 2026, Ch. II gross-up). Import is measured at the DT's 11 kV
    # side, so only losses above it are added. Losses go as I^2, so a kW changed at the evening peak
    # changes losses by twice the average loss fraction (d(kI^2)/dI = 2kI); kerc.loss_basis
    # 'marginal' (default) applies that to the evening window and the average to other hours,
    # 'average' applies the average everywhere.
    kc = A.get("kerc", {})
    tl = kc.get("transmission_loss_pct", 0) / 100.0
    dl = kc.get("distribution_loss_upstream_pct", 0) / 100.0
    gross_up = 1.0 / ((1 - tl) * (1 - dl))
    gross_up_eve = 1.0 / ((1 - 2 * tl) * (1 - 2 * dl)) if kc.get("loss_basis", "marginal") == "marginal" else gross_up
    if "import_cost_eve" in phys and "import_cost_eve" in base:
        # Each simulated day priced at that day's IEX day-ahead prices.
        d_purchase = (gross_up_eve * eps * (phys["import_cost_eve"] - base["import_cost_eve"])
                      + gross_up * (phys["import_cost_oth"] - base["import_cost_oth"]))   # + = costs more, at the bus bar
    else:
        pk_ = np.zeros(24, bool); pk_[slice(*A["tariffs"]["peak_hours_ist"])] = True
        dh = (phys["import_h"] - base["import_h"]) * purchase_h
        d_purchase = float(gross_up_eve * dh[pk_].sum() + gross_up * dh[~pk_].sum())
    dr_net_kwh = (phys["dr_verified_kwh"] - phys["dr_rebound_kwh"] + phys["dr_ac_curtail_kwh"]
                  - phys["dr_precool_kwh"] - phys["dr_ac_rebound_kwh"])  # pump shifts move energy, don't remove it
    failures_base = base["aging_hours"] / d["dt_normal_life_hours"]
    failures = phys["aging_hours"] / d["dt_normal_life_hours"]
    # Transformer: deferral of augmentation if LEO keeps the average evening
    # peak inside the rating; otherwise, failures avoided by slower ageing.
    rating_kw = A["neighbourhood"]["transformer_kva"] * A["neighbourhood"]["power_factor"]
    r_, n_ = A["finance"]["discount_rate"], A["finance"]["horizon_years"]
    crf = r_ / (1 - (1 + r_) ** -n_)
    deferral_years = 0.0
    if base["evening_peak_kw_mean"] > rating_kw >= phys["evening_peak_kw_mean"] > 0:
        deferral_years = float(np.log(rating_kw / phys["evening_peak_kw_mean"])
                               / np.log(1 + d["load_growth_pct_per_year"] / 100.0))
    # The DISCOM-side transformer saving is failures avoided: BESCOM lost
    # 38,288 DTs (7.96%) in FY 2023-24, 29% to overload (research) - it
    # replaces failed units rather than augmenting ahead. Augmentation
    # deferral is reported as a metric, not added (it is the alternative
    # baseline, never both).
    dt_line = {"dt_failures_avoided": (failures_base - failures) * d["dt_replacement_rs"]}
    # (Upstream-loss gross-up: see the power-purchase block above.)
    eb = kc.get("benefit_escalation_pct", 0) / 100.0
    discom = {
        "power_purchase_saved": -d_purchase,
        "dfpo_penalty_avoided": verified_kw * A["dfpo"]["penalty_rs_per_kw_year"],
        **dt_line,
        "paid_to_operator_capacity": -revenue["dfpo_capacity"],
        "paid_to_operator_energy": -revenue["evening_energy"],
        "energy_settlement_with_operator": -revenue["energy_settlement"],
        "retail_revenue_lost_to_dr": -dr_net_kwh * t["retail_rs_per_kwh"],
    }
    discom_net = sum(discom.values())                     # year 1
    # Over the horizon: benefits escalate at KERC's rate; what the DISCOM pays
    # the operator rises with the contract's indexation.
    pay_keys = ("paid_to_operator_capacity", "paid_to_operator_energy", "energy_settlement_with_operator")
    discom_npv = sum(pv(v, ic if k_ in pay_keys else eb) for k_, v in discom.items())
    # Optional (discom.count_deferral): credit the deferred augmentation instead of the
    # failures avoided, whichever is larger - never both (they are alternative baselines).
    # PV of pushing a capex of dt_augmentation_rs out by deferral_years.
    aug_rs = d.get("dt_augmentation_rs_by_kva", {}).get(int(round(A["neighbourhood"]["transformer_kva"])), d["dt_augmentation_rs"])
    deferral_pv = aug_rs * (1 - (1 + r_) ** -deferral_years) if deferral_years else 0.0
    dt_swap = 0.0
    if d.get("count_deferral") and deferral_pv > pv(discom["dt_failures_avoided"], eb):
        dt_swap = deferral_pv - pv(discom["dt_failures_avoided"], eb)
        discom_npv += dt_swap
    # Highest energy fee at which the DISCOM's NPV is still >= 0 (the DISCOM's
    # NPV falls linearly in the fee).
    discom_max_rate = e_rate + discom_npv / (flex_kwh * pv(1.0, ic)) if flex_kwh > 0 else None
    # KERC's main hurdle test (TRC, reg. 6): total resource costs against
    # avoided power purchase and avoided distribution costs. Payments between
    # DISCOM, operator and households are transfers and drop out, and so does
    # the DFPO incentive/penalty, which is not among KERC's listed benefits.
    trc_purchase = discom["power_purchase_saved"]          # at IEX prices, if no KERC default given
    ac = kc.get("avoided_cost_rs_per_kwh")
    if ac is not None and "import_cost_oth" in phys and "import_cost_oth" in base:
        pk = slice(*A["tariffs"]["peak_hours_ist"])
        eve_cut = float(base["import_h"][pk].sum() - phys["import_h"][pk].sum())
        trc_purchase = gross_up_eve * eve_cut * ac + gross_up * (base["import_cost_oth"] - phys["import_cost_oth"])
    trc_iex = pv(discom["power_purchase_saved"] + discom["dt_failures_avoided"], eb) + dt_swap
    trc_stack = pv(trc_purchase + discom["dt_failures_avoided"], eb) + dt_swap
    trc_val = kc.get("trc_valuation", "stack")
    trc_benefits, trc_alt = (trc_iex, trc_stack) if trc_val == "iex" else (trc_stack, trc_iex)
    trc_costs = -asset_pv + pv(opex_total, eo)
    kerc_tests = {"gross_up": gross_up, "gross_up_eve": gross_up_eve, "trc_benefits_pv": trc_benefits, "trc_costs_pv": trc_costs,
                  "trc_npv": trc_benefits - trc_costs,
                  "trc_bc_ratio": trc_benefits / trc_costs if trc_costs > 0 else None,
                  "avoided_cost_rs_per_kwh": ac,
                  "trc_valuation": trc_val,
                  "trc_bc_ratio_alt": trc_alt / trc_costs if trc_costs > 0 else None}

    # ---- Households and reliability
    avg_load_kw = base["energy_served_kwh"] / 8760.0
    dt_outage_h_avoided = (failures_base - failures) * d["dt_failure_repair_hours"]
    reliability = {
        "critical_premise_availability_pct": 100 * phys["crit_served_min"] / phys["crit_out_min"] if phys["crit_out_min"] else None,
        "critical_premise_outage_hours_base": base["crit_out_min"] / 60.0,
        "critical_premise_outage_hours_served": phys["crit_served_min"] / 60.0,
        # Every customer's outage hours (upstream faults, load shedding, fuse trips), and how many of them the islanded
        # essential supply covered (0 unless the config islands): the problem statement's "outage hours" measure.
        "customer_outage_hours_base": (base["outage_cust_min"] + base["trip_cust_min"]) / 60.0,
        "customer_outage_hours": (phys["outage_cust_min"] + phys["trip_cust_min"]) / 60.0,
        "customer_outage_hours_with_essential_supply": phys.get("island_cust_min", 0.0) / 60.0,
        "island_kwh": phys.get("island_kwh", 0.0),
        "dt_life_years_base": d["dt_normal_life_hours"] / base["aging_hours"] / 1.0 if base["aging_hours"] else None,
        "dt_life_years": d["dt_normal_life_hours"] / phys["aging_hours"] if phys["aging_hours"] else None,
        "dt_failure_customer_hours_avoided": dt_outage_h_avoided * hh_n,
        "dt_augmentation_deferral_years": deferral_years, "dt_deferral_pv_rs": deferral_pv, "dt_deferral_counted_rs": dt_swap,
        "dt_failure_rate_pct_base": 100 * failures_base, "dt_failure_rate_pct": 100 * failures,
        "dt_failure_outage_value_rs": dt_outage_h_avoided * avg_load_kw * d["value_of_lost_load_rs_per_kwh"],
        "undervoltage_customer_hours_base": base["cust_min_under"] / 60.0,
        "undervoltage_customer_hours": phys["cust_min_under"] / 60.0,
        "overvoltage_customer_hours_base": base["cust_min_over"] / 60.0,
        "overvoltage_customer_hours": phys["cust_min_over"] / 60.0,
        "overload_hours_base": base["overload_hours"], "overload_hours": phys["overload_hours"],
        "overload_kvah_base": base["overload_kvah"], "overload_kvah": phys["overload_kvah"],
        "evening_peak_kw_mean_base": base["evening_peak_kw_mean"], "evening_peak_kw_mean": phys["evening_peak_kw_mean"],
        "evening_peak_kw_max_base": base["evening_peak_kw_max"], "evening_peak_kw_max": phys["evening_peak_kw_max"],
        "loss_kwh_base": base["loss_kwh"], "loss_kwh": phys["loss_kwh"],
        "trips_base": base["trips"], "trips": phys["trips"],
        "solar_absorbed_kwh": phys["absorbed_export_kwh"], "solar_export_kwh": phys["export_kwh"],
    }
    # Who gets what: DR payments go to participants; Streams 1-2 (what is
    # left of the alpha budget) to everyone by the pooling rules.
    streams_rs = max(0.0, payouts - dr_paid)
    tod_gain = (t["domestic_tod_solar_saving_pct"] + t["domestic_tod_peak_surcharge_pct"]) / 100.0
    per_pump_kwh = phys["dr_pump_shift_kwh"] / n_pumps if n_pumps else 0.0
    per_household = {
        "pump_home_fee_rs": 12 * sdc.get("pump_fee_rs_per_month", 0) if n_pumps else 0.0,
        "pump_home_tod_saving_rs": per_pump_kwh * t["domestic_rs_per_kwh"] * tod_gain if n_pumps else 0.0,
        "ac_home_event_pay_rs": phys["dr_ac_paid_rs"] / n_acs if n_acs else 0.0,
        "sms_dr_rs_per_household": phys["dr_incentive_rs"] / hh_n,
        "streams_rs_per_household": streams_rs / hh_n,
        "n_pump_homes": n_pumps, "n_ac_homes": n_acs,
    }
    households = {
        "per_household": per_household,
        "payouts_total_rs": payouts,
        "payout_per_household_rs": payouts / hh_n,
        "dr_incentives_rs": dr_paid,
        "dr_avg_payment_per_paid_accept_rs": None,
        "backup_fees_paid_rs": revenue["backup_fees"],
        "upfront_cost_rs": 0.0,
    }

    return {
        "config": cfg_name, "label": cfg["label"],
        "physical": {"flex_kwh": flex_kwh, "verified_peak_kw": verified_kw, "dr_evening_kwh": dr_evening_kwh,
                     "pump_shift_kwh": phys["dr_pump_shift_kwh"], "ac_curtail_kwh": phys["dr_ac_curtail_kwh"],
                     "ac_events": phys["dr_ac_events"], "ac_paid_rs": phys["dr_ac_paid_rs"],
                     "ac_participations": phys["dr_ac_participants"], "smart_pumps": n_pumps, "smart_acs": n_acs,
                     "dr_paid_rs": dr_paid,
                     "dr_offered_rs": phys["dr_offered_rs"], "dr_incentive_rs": phys["dr_incentive_rs"], "battery_discharge_kwh": discharge_kwh, "battery_charge_kwh": charge_kwh,
                     "dr_verified_kwh": phys["dr_verified_kwh"], "dr_rebound_kwh": phys["dr_rebound_kwh"],
                     "dr_offers": phys["dr_offers"], "dr_accepted": phys["dr_accepted"], "dr_events": phys["dr_events"],
                     "backup_kwh": phys["backup_kwh"], "efc_per_year": efc_per_year, "battery_life_years": battery_life},
        "operator": {"capex": capex, "capex_total": capex_total, "revenue": revenue, "revenue_total": revenue_total,
                     "claims": claims, "budget": budget, "payouts": payouts, "opex": opex, "opex_total": opex_total,
                     "net_cash_per_year": net_cash, "npv": npv, "payback_years": payback, "alpha": alpha,
                     "cost_per_household_month": (capex_total / A["finance"]["horizon_years"] + opex_total) / hh_n / 12},
        "discom": {**discom, "net": discom_net, "max_rate_rs_per_kwh": discom_max_rate,
                   "gross_saving": sum(v for k, v in discom.items() if not k.startswith("paid_to") and v > 0),
                   "npv": discom_npv},
        # Payments between operator and DISCOM cancel here: if this is
        # negative, no DFPO rate can make both sides whole.
        "system_npv": npv + discom_npv,
        "kerc_tests": kerc_tests,
        "households": households, "reliability": reliability,
        "renewables": renewables_report(phys, base, A),
    }


def renewables_report(phys: dict, base: dict, A: dict) -> dict:
    """What LEO does for renewable intermittency, in kWh a year per DT (the problem statement's measure): midday
    renewable-hours energy carried into the evening gap, flexible load moved into the solar hours, local rooftop
    solar kept on the LT network, and the change in the DT's grid draw by period against no LEO.
    Hours are IST, clock hours [lo, hi). Grid solar hours: KPTCL SLDC load-wind-solar profile, solar ~09-15 IST
    (owner's research). Evening gap: KERC ToD peak 18-22 IST, when solar has gone and demand peaks."""
    R = A.get("renewables", {})
    sol, eve = _hours(R.get("grid_solar_hours_ist", [9, 15])), _hours(R.get("evening_gap_hours_ist", [18, 22]))
    imp, imp0 = phys["import_h"], base["import_h"]
    charge_sol = float(phys["charge_h"][sol].sum())
    dis_eve = float(phys["discharge_h"][eve].sum())
    from eval.sweep import EFF
    rte = EFF * EFF   # one-way efficiency each direction
    shifted = float(phys.get("dr_solar_shift_kwh", 0.0) + phys.get("dr_pump_shift_kwh", 0.0) + phys.get("dr_geyser_shift_kwh", 0.0))
    return {
        "battery_charge_solar_hours_kwh": charge_sol,
        "battery_charge_solar_hours_share": charge_sol / float(phys["charge_h"].sum()) if phys["charge_h"].sum() > 0 else 0.0,
        "battery_discharge_evening_gap_kwh": dis_eve,
        # Solar-hours energy delivered in the evening gap (bounded by both ends; round trip lost on the way).
        "solar_hours_energy_into_evening_kwh": min(charge_sol * rte, dis_eve),
        "rooftop_solar_kept_local_kwh": float(phys["absorbed_export_kwh"]),
        "flexible_load_moved_to_solar_hours_kwh": shifted,
        "grid_draw_evening_gap_kwh_base": float(imp0[eve].sum()), "grid_draw_evening_gap_kwh": float(imp[eve].sum()),
        "grid_draw_solar_hours_kwh_base": float(imp0[sol].sum()), "grid_draw_solar_hours_kwh": float(imp[sol].sum()),
        "evening_gap_share_of_daily_draw_base": float(imp0[eve].sum() / imp0.sum()) if imp0.sum() else 0.0,
        "evening_gap_share_of_daily_draw": float(imp[eve].sum() / imp.sum()) if imp.sum() else 0.0,
    }


def _solve(f, lo: float, hi: float) -> float | None:
    """Root of an increasing function on [lo, hi], or None."""
    if f(lo) > 0 or f(hi) < 0:
        return None
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if f(mid) < 0 else (lo, mid)
    return 0.5 * (lo + hi)


def run(sweep_id: str) -> dict:
    sweep = json.load(open(HERE / "results" / f"{sweep_id}.json"))
    A = load_assumptions()
    price_file = A["discom"].get("price_file")
    prices = None
    if price_file:
        from eval.iex_prices import load as load_prices
        prices = load_prices(HERE.parent / price_file)
    if prices is not None and A["discom"].get("price_year", "same_day") == "latest":
        from eval.iex_prices import latest_same_date
        sim_days = {r["day"] for r in sweep["rows"]}
        used = {d: max(k for k in prices if k[5:] == d[5:]) for d in sim_days if any(k[5:] == d[5:] for k in prices)}
        prices = latest_same_date(prices, sim_days)
        A["discom"]["price_dates_used"] = sorted(set(used.values()))
    phys = annual_physical(sweep, prices, tuple(A["tariffs"]["peak_hours_ist"]))
    if prices is not None:
        # The evening price the results quote: simple mean of the evening
        # hours over the simulated days (what evening_price_scale multiplies).
        lo_, hi_ = A["tariffs"]["peak_hours_ist"]
        A["discom"]["peak_purchase_rs_per_kwh"] = float(np.mean(
            [prices[day][h] for day in {r["day"] for r in sweep["rows"]} for h in range(lo_, hi_)]))
        A["discom"]["price_source"] = (f"{price_file}: each simulated day at the latest year's IEX DAM prices for the same date"
                                       if A["discom"].get("price_year") == "latest"
                                       else f"{price_file}: each simulated day at its own IEX DAM prices")
    configs = sweep["params"]["configs"]
    n_backup = len(sweep["params"]["backup_premises"])
    from eval.sweep import smart_enrolment, solar_shift_count
    from world.feeder import load_scenario
    sp = sweep["params"].get("scenario_path")
    n_pumps, n_acs = smart_enrolment(load_scenario(Path(sp)) if sp else None)
    if sweep["params"].get("transformer_kva"):
        A["neighbourhood"]["transformer_kva"] = sweep["params"]["transformer_kva"]
    if sp:
        A["neighbourhood"]["households"] = int(load_scenario(Path(sp))["households"]["count"])
    for name in phys:
        phys[name]["smart_pumps"], phys[name]["smart_acs"] = n_pumps, n_acs
        if configs.get(name, {}).get("solar_shift"):
            phys[name]["solar_shift_homes"] = solar_shift_count(load_scenario(Path(sp)) if sp else None,
                                                                geyser=bool(configs[name].get("geyser_shift")),
                                                                share=configs[name].get("solar_shift_share"))
    base = phys["baseline"]
    # Verified kW: the cut in the DT's evening peak on the most stressed
    # days of the year (top share of sampled days by baseline peak) - the
    # days a single peak-instance DFPO measurement would fall on.
    days = sorted(base["ep_by_day"], key=lambda dd: -base["ep_by_day"][dd])
    top = days[:max(1, round(len(days) * A["dfpo"]["verification_top_day_share"]))]
    for name in phys:
        phys[name]["verified_peak_kw"] = max(0.0, float(np.mean(
            [base["ep_by_day"][dd] - phys[name]["ep_by_day"].get(dd, base["ep_by_day"][dd]) for dd in top])))
    results = []
    for name, cfg in configs.items():
        if name == "baseline":
            continue
        res = evaluate(name, cfg, phys[name], base, A, n_backup)
        # Lowest DFPO rate at which the operator's 10-year NPV is >= 0.
        res["operator"]["break_even_rate_rs_per_kwh"] = _solve(
            lambda x: evaluate(name, cfg, phys[name], base, A, n_backup, energy_rate=x)["operator"]["npv"], 0.0, 100.0)
        # Highest household share that still pays back within the target.
        # The deal zone: paid the most the DISCOM can afford, what battery
        # price / capital grant makes the operator whole over 10 years?
        dmax = res["discom"]["max_rate_rs_per_kwh"]
        if cfg["battery"] and dmax:
            def at(sec, key, val):
                A2 = json.loads(json.dumps(A)); A2[sec][key] = val
                return evaluate(name, cfg, phys[name], base, A2, n_backup, energy_rate=dmax)["operator"]["npv"]
            res["operator"]["max_battery_price_at_discom_max_rate"] = _solve(
                lambda x: -at("capex", "battery_rs_per_kwh", x), 0.0, 50000.0)
            res["operator"]["grant_pct_needed_at_discom_max_rate"] = _solve(
                lambda g: at("finance", "capital_grant_pct", g), 0.0, 100.0)
            # Hardware cost targets: paid the DISCOM's maximum, what battery price (Rs/kWh) or
            # inverter price (Rs per unit) gives the operator the target NPV (finance.npv_target_rs)?
            tgt = A["finance"].get("npv_target_rs", 500000)
            res["operator"]["npv_target_rs"] = tgt
            res["operator"]["battery_price_for_target_npv"] = _solve(
                lambda x: tgt - at("capex", "battery_rs_per_kwh", x), 0.0, 50000.0)
            res["operator"]["inverter_price_for_target_npv"] = _solve(
                lambda x: tgt - at("capex", "inverter_rs_per_unit", x), 0.0, 2000000.0)
            res["operator"]["npv_at_discom_max_rate"] = evaluate(name, cfg, phys[name], base, A, n_backup,
                                                                 energy_rate=dmax)["operator"]["npv"]
        # Household share alpha is a transfer: every rupee of DFPO revenue
        # sends alpha to households, raising the rate the operator needs.
        # The highest alpha at which the operator still breaks even when
        # paid the DISCOM's maximum = the most households can get while a
        # deal exists.
        if dmax:
            res["operator"]["max_alpha_for_deal"] = _solve(
                lambda a: -evaluate(name, cfg, phys[name], base, A, n_backup, energy_rate=dmax,
                                    alpha=a)["operator"]["npv"], 0.0, 0.95)
        # What each uncertain price must be for the whole arrangement to be
        # worth doing (system NPV = 0), one at a time - the targets the
        # price research has to clear.
        def sys_at(sec, key, val):
            A2 = json.loads(json.dumps(A)); A2[sec][key] = val
            return evaluate(name, cfg, phys[name], base, A2, n_backup)["system_npv"]
        th = {"dfpo_penalty_rs_per_kw_year": _solve(lambda x: sys_at("dfpo", "penalty_rs_per_kw_year", x), 0.0, 200000.0),
              # Reported as an evening price: the scale on the evening prices
              # at which the arrangement breaks even, times their mean.
              "peak_purchase_rs_per_kwh": (lambda s_: s_ * A["discom"]["peak_purchase_rs_per_kwh"] if s_ is not None else None)(
                  _solve(lambda x: sys_at("discom", "evening_price_scale", x), 0.0, 20.0)),
              "om_insurance_pct_of_capex": None}
        if cfg["battery"]:
            th["battery_rs_per_kwh"] = _solve(lambda x: -sys_at("capex", "battery_rs_per_kwh", x), 0.0, 50000.0)
            # Price per inverter unit (economics.yaml capex.inverter_rs_per_unit).
            th["inverter_rs_per_unit"] = _solve(lambda x: -sys_at("capex", "inverter_rs_per_unit", x), 0.0, 2000000.0)
            th["om_insurance_pct_of_capex"] = _solve(
                lambda x: -sys_at("opex", "maintenance_pct_of_capex", x), -1.5, 20.0)
            if th["om_insurance_pct_of_capex"] is not None:
                th["om_insurance_pct_of_capex"] += A["opex"]["insurance_pct_of_capex"]
        res["system_thresholds"] = th
        target = A["finance"]["target_payback_years"]
        res["operator"]["max_alpha_for_target_payback"] = _solve(
            lambda a: -(evaluate(name, cfg, phys[name], base, A, n_backup, alpha=a)["operator"]["payback_years"] or 1e9) + target,
            0.0, 0.95)
        results.append(res)

    viable = [r for r in results if r["operator"]["npv"] > 0 and r["discom"]["net"] > 0]
    best = max(viable or results, key=lambda r: r["system_npv"])
    for res in results:
        res["sensitivity"] = sensitivity(res["config"], configs[res["config"]], phys[res["config"]], base, A, n_backup)

    out = {"sweep_id": sweep_id, "assumptions": A, "scenario_name": sweep["params"].get("scenario_name"),
           "appliance_shares": sweep["params"].get("appliance_shares"),
           "assumptions_yaml": (HERE.parent / "economics.yaml").read_text(), "scale_to_year": sweep["params"]["scale_to_year"],
           "weeks": sweep["params"]["weeks"], "backup_premises": sweep["params"]["backup_premises"],
           "recommended": best["config"],
           "recommended_storage": max((r for r in results if configs[r["config"]]["battery"]),
                                      key=lambda r: r["system_npv"], default=best)["config"], "viable": [r["config"] for r in viable], "results": results,
           "baseline": {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in base.items()}}
    json.dump(out, open(HERE / "results" / f"econ_{sweep_id}.json", "w"), indent=1, default=float)
    return out


def sensitivity(name, cfg, phys, base, A, n_backup) -> list[dict]:
    sens = []
    for label, kw in [("Energy rate -30%", {"dfpo": {"evening_energy_rs_per_kwh": 0.7}}),
                      ("Energy rate +30%", {"dfpo": {"evening_energy_rs_per_kwh": 1.3}}),
                      ("Battery price -30%", {"capex": {"battery_rs_per_kwh": 0.7}}),
                      ("Battery price +30%", {"capex": {"battery_rs_per_kwh": 1.3}}),
                      ("Cycle life -30%", {"battery": {"cycle_life_efc": 0.7}}),
                      ("Cycle life +30%", {"battery": {"cycle_life_efc": 1.3}}),
                      ("Peak power price -30%", {"discom": {"evening_price_scale": 0.7}}),
                      ("DFPO penalty -50%", {"dfpo": {"penalty_rs_per_kw_year": 0.5}}),
                      ("Cluster of 5 DTs, not 20", {"operating_model": {"dts_per_operator": 0.25}}),
                      ("30% capital grant", {"finance": {"capital_grant_pct": ("set", 30.0)}}),
                      ("Contract indexed 5%/yr", {"contract": {"indexation_pct": ("set", 5.0)}}),
                      ("Household share 0.5", {"operator": {"alpha": 0.5 / A["operator"]["alpha"]}})]:
        A2 = json.loads(json.dumps(A))
        for sec, kv in kw.items():
            for k, f in kv.items():
                # ("set", v) sets an absolute value; a number scales the current one.
                A2.setdefault(sec, {})[k] = f[1] if isinstance(f, tuple) else A2[sec].get(k, 1.0) * f
        r2 = evaluate(name, cfg, phys, base, A2, n_backup)
        sens.append({"case": label, "operator_npv": r2["operator"]["npv"], "discom_net": r2["discom"]["net"],
                     "payback_years": r2["operator"]["payback_years"]})
    return sens


def persist(out: dict) -> None:
    from sim.loop import db_connect
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS eval_economics (
        sweep_id TEXT PRIMARY KEY, computed_at TIMESTAMPTZ NOT NULL DEFAULT now(), result JSONB NOT NULL)""")
    cur.execute("""INSERT INTO eval_economics (sweep_id, result) VALUES (%s, %s)
                   ON CONFLICT (sweep_id) DO UPDATE SET result = EXCLUDED.result, computed_at = now()""",
                (out["sweep_id"], psycopg2.extras.Json(json.loads(json.dumps(out, default=float)))))
    conn.commit()
    conn.close()


def _fmt(x) -> str:
    if x is None:
        return "—"
    return f"{x/1e5:,.2f} L" if abs(x) >= 1e5 else f"{x:,.0f}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweep-id", required=True)
    ap.add_argument("--no-db", action="store_true")
    args = ap.parse_args()
    out = run(args.sweep_id)
    if not args.no_db:
        persist(out)
    for r in out["results"]:
        o, dsc, rel, ph = r["operator"], r["discom"], r["reliability"], r["physical"]
        print(f"\n== {r['config']} ({r['label']}) ==")
        print(f"  verified peak cut {ph['verified_peak_kw']:.1f} kW; DR offers {ph['dr_offered_rs']}, paid Rs {ph['dr_incentive_rs']:,.0f}/yr; flex {ph['flex_kwh']:,.0f} kWh/yr (battery {ph['battery_discharge_kwh']:,.0f}, DR {ph['dr_verified_kwh']:,.0f}); "
              f"battery life {ph['battery_life_years'] and round(ph['battery_life_years'],1)} yr at {ph['efc_per_year']:.0f} cycles/yr")
        print(f"  operator: capex {_fmt(o['capex_total'])}, revenue {_fmt(o['revenue_total'])} "
              f"({', '.join(f'{k} {_fmt(v)}' for k,v in o['revenue'].items())}), payouts {_fmt(o['payouts'])}, "
              f"opex {_fmt(o['opex_total'])} -> net {_fmt(o['net_cash_per_year'])}/yr, payback "
              f"{o['payback_years'] and round(o['payback_years'],1)} yr, NPV {_fmt(o['npv'])}, "
              f"break-even energy Rs {o['break_even_rate_rs_per_kwh'] and round(o['break_even_rate_rs_per_kwh'],2)}/kWh, "
              f"max alpha {o['max_alpha_for_target_payback'] and round(o['max_alpha_for_target_payback'],2)}")
        if "max_battery_price_at_discom_max_rate" in o:
            print(f"  deal zone: paid DISCOM's max, operator NPV {_fmt(o['npv_at_discom_max_rate'])}; viable if battery <= Rs "
                  f"{o['max_battery_price_at_discom_max_rate'] and round(o['max_battery_price_at_discom_max_rate'])}/kWh "
                  f"or capital grant >= {o['grant_pct_needed_at_discom_max_rate'] and round(o['grant_pct_needed_at_discom_max_rate'])}%")
        print(f"  DISCOM: net {_fmt(dsc['net'])}/yr ({', '.join(f'{k} {_fmt(v)}' for k,v in dsc.items() if k not in ('net','max_rate_rs_per_kwh','npv','gross_saving'))}); "
              f"max energy rate Rs {dsc['max_rate_rs_per_kwh'] and round(dsc['max_rate_rs_per_kwh'],2)}/kWh; gross saving {_fmt(dsc['gross_saving'])}")
        print(f"  reliability: critical availability {rel['critical_premise_availability_pct'] and round(rel['critical_premise_availability_pct'])}%, "
              f"DT life {rel['dt_life_years_base'] and round(rel['dt_life_years_base'],1)} -> {rel['dt_life_years'] and round(rel['dt_life_years'],1)} yr, "
              f"DT-failure customer-hours avoided {rel['dt_failure_customer_hours_avoided']:,.0f}/yr, "
              f"evening peak {rel['evening_peak_kw_mean_base']:.0f} -> {rel['evening_peak_kw_mean']:.0f} kW, "
              f"undervoltage cust-h {rel['undervoltage_customer_hours_base']:,.0f} -> {rel['undervoltage_customer_hours']:,.0f}")
        print(f"  max household share for a deal: {o.get('max_alpha_for_deal')}")
        kt = r["kerc_tests"]
        print(f"  KERC TRC test: benefits {_fmt(kt['trc_benefits_pv'])}, costs {_fmt(kt['trc_costs_pv'])}, NPV {_fmt(kt['trc_npv'])} "
              f"(loss gross-up x{kt['gross_up']:.3f}, evening x{kt['gross_up_eve']:.3f}); DISCOM NPV {_fmt(r['discom']['npv'])}")
        print(f"  system NPV (operator + DISCOM, payments cancel): {_fmt(r['system_npv'])}; worth doing if (one at a time): "
              + ", ".join(f"{k} {'>=' if k in ('dfpo_penalty_rs_per_kw_year','peak_purchase_rs_per_kwh') else '<='} {round(v,1)}"
                          for k, v in r["system_thresholds"].items() if v is not None))
        print(f"  households: payouts {_fmt(r['households']['payouts_total_rs'])}/yr = Rs {r['households']['payout_per_household_rs']:,.0f}/household/yr")
    print(f"\nrecommended: {out['recommended']} (viable for operator AND DISCOM: {out['viable']})")
    for s in next(r for r in out["results"] if r["config"] == out["recommended"])["sensitivity"]:
        print(f"  {s['case']:<24} operator NPV {_fmt(s['operator_npv'])}, DISCOM net {_fmt(s['discom_net'])}/yr")
