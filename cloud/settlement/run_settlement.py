"""cloud/settlement/run_settlement.py — the daily settlement batch job.
Owner B (orchestration only — baselines.py/streams.py/budget.py/
ledger.py are Owner A's pure functions, called here exactly as written).
Build Specification v1.0 §12.1, §12.6.

Final design (economics.yaml operator): Stream 1 is off and Stream 2 pays solar homes Rs 2 per rooftop kWh the
battery absorbed (solar_contribution_payments); the solar-hours shift's plug homes are not paid. The older rules
(Stream 1 absorption, Stream 2 discharge rebate) come back with operator.stream1 / stream2_basis.

Settles one recorded day: DR incentives and Stream 1/2 from the 'normal'
run's meter_interval + dispatch rows, backup fees from the 'outage'
run's premise_meter rows, sized against a revenue-derived payout budget
(§12.2): DR in full, Stream 1/2 from 1/365 of the year's pool that DR
leaves (eval/results/econ_year.json), written as `ledger` rows — this is what the Day 4 gate means by
"an outage day settles into ledger rows the next simulated morning."

Cold-start simplification, stated plainly rather than silently assumed:
Stream 2's ranking (§12.4 step C) needs *recent, decayed* Stream 1
participation history. This is the programme's first-ever settled day,
so there is no history to decay — this run uses the day's own Stream 1
payments as the ranking score directly, and `near_miss_streak=0`
everywhere. From the second settled day onward, a real deployment would
carry the previous day's decayed score forward; nothing here precludes
that, there's just only one day to settle yet.
"""

from __future__ import annotations

from datetime import date as date_cls

import pandas as pd

from cloud.settlement.streams import stream1_absorption_payments, stream2_discharge_rebate
from cloud.settlement.budget import compute_payout_budget, scale_claims_to_budget
from cloud.settlement.ledger import LedgerWriter, write_ledger_rows

# Prices and contract terms come from economics.yaml, the same file the
# unit economics use, so the demo ledger and the Impact page agree.
import yaml
from pathlib import Path
_ECON = yaml.safe_load(open(Path(__file__).resolve().parents[2] / "economics.yaml"))
FEED_IN_TARIFF_PAISE_PER_KWH = round(_ECON["tariffs"]["feed_in_tariff_rs_per_kwh"] * 100)
TOD_RATE_PAISE_PER_KWH = round(_ECON["tariffs"]["retail_rs_per_kwh"] * 100)
BACKUP_FEE_PAISE_PER_KWH = round(_ECON["backup"]["fee_rs_per_kwh"] * 100)
ALPHA = _ECON["operator"]["alpha"]
CAPACITY_RS_PER_KW_YEAR = _ECON["dfpo"]["payment_rs_per_kw_year"]
EVENING_ENERGY_RS_PER_KWH = _ECON["dfpo"]["evening_energy_rs_per_kwh"]
PERIOD_DAYS = 30   # days one settled day stands for when sizing the monthly pool (see settle_normal_day)
PUMP_FEE_RS_PER_MONTH = _ECON["smart_dr"]["pump_fee_rs_per_month"]
# Final design (economics.yaml operator): Stream 1 off; Stream 2 pays solar homes a flat rate per rooftop kWh the
# battery absorbed, up to the day's discharge (basis solar_contribution), as eval/economics.py counts it.
STREAM1_ON = bool(_ECON["operator"].get("stream1", True))
STREAM2_BASIS = _ECON["operator"].get("stream2_basis", "solar_contribution")
_S2_RATE = _ECON["operator"].get("stream2_rate_rs_per_kwh")
STREAM2_PAISE_PER_KWH = round(100 * (_ECON["tariffs"]["retail_rs_per_kwh"] if _S2_RATE is None else _S2_RATE))

# The pooled streams' budget is a year's, not a day's. eval/sweep.py +
# eval/economics.py size the year for the recommended design: revenue R,
# budget alpha*R, DR paid first from it. Stream 1/2 share what DR leaves,
# 1/365 of it per settled day, so one event day's AC payments can't use
# up the pool (they did when the budget was the day's own revenue: a
# Rs 0 day for every solar and battery payment). The file is the sweep's
# output and not in git; without it, fall back to a monthly pool from the day's revenue.
ECON_YEAR_PATH = Path(__file__).resolve().parents[2] / "eval" / "results" / "econ_year.json"


def annual_stream_pool_paise() -> int | None:
    """What a year's payout budget leaves for Stream 1/2 after DR, in
    paise, for the recommended design; None if the sweep hasn't been run."""
    import json
    try:
        econ = json.loads(ECON_YEAR_PATH.read_text())
        arm = next(r for r in econ["results"] if r["config"] == econ["recommended"])
    except (OSError, ValueError, StopIteration, KeyError):
        return None
    from gateway.orchestrator.design import FINAL_DESIGN
    if econ["recommended"] != FINAL_DESIGN["name"]:
        # A sweep of an older design sizes the wrong pool (its streams paid differently): use the fallback.
        print(f"{ECON_YEAR_PATH.name} is for {econ['recommended']}, not the final design {FINAL_DESIGN['name']}: ignored")
        return None
    budget_rs = float(arm["operator"]["budget"])
    dr_rs = float(arm["households"]["dr_incentives_rs"])
    return max(0, round((budget_rs - dr_rs) * 100))


def _evening_peak_kva(conn, run_id: str) -> float:
    """Transformer evening peak (16:30-23:30 IST) in kVA from the busbar rows."""
    cur = conn.cursor()
    cur.execute(
        """SELECT max(s) FROM (
             SELECT ts_end, sum(loading_pct) / 100.0 * (SELECT transformer_kva FROM neighbourhood LIMIT 1) / 3 AS s
             FROM network_result
             WHERE run_id = %s AND NOT is_forecast AND loading_pct IS NOT NULL AND loading_pct = loading_pct
               AND bus_id = (SELECT bus_id FROM network_result WHERE run_id = %s AND NOT is_forecast
                             GROUP BY bus_id ORDER BY max(loading_pct) DESC NULLS LAST LIMIT 1)
               AND ((extract(hour FROM ts_end) * 60 + extract(minute FROM ts_end) + 330) %% 1440) BETWEEN 990 AND 1410
             GROUP BY ts_end) t""", (run_id, run_id))
    v = cur.fetchone()[0]
    cur.close()
    return float(v or 0.0)


def settle_automated_dr(conn, run_id: str, plan_date: date_cls) -> tuple[pd.DataFrame, int, float]:
    """Contractual payments for automated DR: the flat AC-event payment to
    each home that took part, and the daily share of the monthly pump fee.
    Returns (ledger rows, paise, evening kWh moved/cut)."""
    cur = conn.cursor()
    # One-tap overrides from the household app (contracts/api_household.md):
    # an overridden event is not paid, and there is no penalty.
    cur.execute("SELECT household_id, event_id FROM dr_override WHERE run_id = %s", (run_id,))
    overridden = set(cur.fetchall())
    cur.execute("SELECT kind::text, payload FROM event WHERE run_id = %s AND kind IN ('dr_auto_shift','dr_auto_ac')", (run_id,))
    rows, kwh = [], 0.0
    for kind, payload in cur.fetchall():
        if kind == "dr_auto_ac":
            kwh += float(payload.get("ac_kwh", 0.0))
            for hid in payload.get("ac_homes", []):
                if (hid, "AUTO-AC") in overridden:
                    continue
                rows.append({"household_id": hid, "date": plan_date, "entry_type": "dr_incentive", "deficit_kwh": None,
                             "matched_kwh": None, "amount_paise": int(round(payload["ac_payment_rs"] * 100)),
                             "linked_event_id": "AUTO-AC", "rank_snapshot": None,
                             "period_budget_paise": 0, "payout_scaling_factor": 1.0})
        else:
            kwh += float(payload.get("pump_kwh", 0.0))
            if payload.get("kind") == "solar_shift":
                continue      # final design: the smart plug is free and the home is not paid for the shift
            for hid in payload.get("pump_homes", []):
                if (hid, "AUTO-PUMP") in overridden:
                    continue
                rows.append({"household_id": hid, "date": plan_date, "entry_type": "dr_incentive", "deficit_kwh": None,
                             "matched_kwh": 0.75, "amount_paise": int(round(PUMP_FEE_RS_PER_MONTH * 100 / 30)),
                             "linked_event_id": "AUTO-PUMP", "rank_snapshot": None,
                             "period_budget_paise": 0, "payout_scaling_factor": 1.0})
    cur.close()
    df = pd.DataFrame(rows)
    return df, int(df["amount_paise"].sum()) if len(df) else 0, kwh


def solar_contribution_payments(absorbed: pd.DataFrame, discharge_kwh: float, paise_per_kwh: int) -> pd.DataFrame:
    """Stream 2 on the solar contribution: each solar home's absorbed rooftop kWh (stream1_absorption_payments'
    matching), paid at `paise_per_kwh`, all homes scaled down together if the day's absorbed kWh exceed what the
    battery discharged (eval/economics.py: min(discharge, absorbed)). One ledger row per home and day."""
    if not len(absorbed):
        return absorbed
    per_hh = absorbed.groupby("household_id").agg(matched_kwh=("matched_kwh", "sum"), date=("date", "first")).reset_index()
    total = float(per_hh["matched_kwh"].sum())
    scale = min(1.0, discharge_kwh / total) if total > 0 else 0.0
    per_hh["matched_kwh"] = per_hh["matched_kwh"] * scale
    per_hh["amount_paise"] = (per_hh["matched_kwh"] * paise_per_kwh).round().astype(int)
    per_hh = per_hh[per_hh["amount_paise"] > 0]
    return per_hh.assign(entry_type="absorption_payment", deficit_kwh=None, linked_event_id="STREAM2-SOLAR",
                         rank_snapshot=None)[["household_id", "date", "entry_type", "deficit_kwh", "matched_kwh",
                                              "amount_paise", "linked_event_id", "rank_snapshot"]]


def db_connect():
    from cloud.db import sync_connect   # DATABASE_URL (hosted) or the POSTGRES_* variables
    return sync_connect()


def _clear_existing_ledger(conn, run_ids: list[str]) -> None:
    cur = conn.cursor()
    for run_id in run_ids:
        cur.execute("DELETE FROM ledger WHERE run_id = %s", (run_id,))
        cur.execute("DELETE FROM period_revenue WHERE run_id = %s", (run_id,))
    conn.commit()
    cur.close()


def _load_export_df(conn, run_id: str, feeder_phase_by_hhid: dict[str, str]) -> pd.DataFrame:
    df = pd.read_sql(
        "SELECT household_id, ts_end, export_kwh FROM meter_interval WHERE run_id = %s", conn, params=(run_id,)
    )
    df["phase"] = df["household_id"].map(feeder_phase_by_hhid)
    return df


def _load_deficit_kwh(conn, run_id: str) -> pd.Series:
    df = pd.read_sql(
        "SELECT household_id, sum(import_kwh) AS deficit_kwh FROM meter_interval WHERE run_id = %s GROUP BY household_id",
        conn, params=(run_id,),
    )
    return df.set_index("household_id")["deficit_kwh"]


def _load_dispatch_df(conn, run_id: str) -> pd.DataFrame:
    df = pd.read_sql(
        """SELECT b.phase, d.ts_end, d.setpoint_kw FROM dispatch d
           JOIN battery_block b ON b.id = d.block_id WHERE d.run_id = %s""",
        conn, params=(run_id,),
    )
    return df


def window_iex_rs_per_kwh(start, end, plan_date: date_cls) -> float:
    """Mean IEX DAM price (Rs/kWh) over a window's quarter-hours, the most recent year with that date
    (eval/iex_prices.py, as the planner and the sweep price days); 0 if the price table is not here."""
    from gateway.orchestrator.design import PRICE_FILE
    if not PRICE_FILE.exists():
        return 0.0
    from eval.iex_prices import latest_same_date, load
    ts = pd.date_range(pd.Timestamp(start), pd.Timestamp(end), freq="15min", inclusive="left")
    ist = ts.tz_convert("Asia/Kolkata")
    days = {d.isoformat() for d in ist.date}
    prices = latest_same_date(load(PRICE_FILE), days)
    vals = [prices[t.date().isoformat()][t.hour] for t in ist if t.date().isoformat() in prices]
    return float(sum(vals) / len(vals)) if vals else 0.0


def settle_dr_incentives(conn, run_id: str, plan_date: date_cls) -> tuple[pd.DataFrame, int]:
    """Contractual DR incentive: the verified kWh at the event window's IEX price, or the flat offer if more; paid
    first from the budget (§12.2), not scaled down here."""
    df = pd.read_sql(
        """SELECT o.household_id, o.level, o.verified_kwh, e.id AS event_id, e.v_paise_kwh,
                  e.window_start, e.window_end
           FROM dr_offer o JOIN dr_event e ON e.run_id = o.run_id AND e.id = o.event_id
           WHERE o.run_id = %s AND o.replied AND o.verified_kwh IS NOT NULL""",
        conn, params=(run_id,),
    )
    rows = []
    for _, r in df.iterrows():
        # What the home saved BESCOM: its verified kWh at the IEX day-ahead price of the event window (the power BESCOM
        # did not buy then), or the flat offer it accepted if that is more. A Rs 0 ask still pays the saving
        # (BYPL's pilot paid Rs 1/kWh; TPDDL BDR Rs 50-100 an event).
        kwh = float(r["verified_kwh"] or 0)
        saved_paise = kwh * 100 * window_iex_rs_per_kwh(r["window_start"], r["window_end"], plan_date)
        amount_paise = round(max(r["level"] * 100, saved_paise)) if kwh > 0 else 0
        if amount_paise <= 0:
            continue
        rows.append({
            "household_id": r["household_id"], "date": plan_date, "entry_type": "dr_incentive",
            "deficit_kwh": None, "matched_kwh": r["verified_kwh"], "amount_paise": int(amount_paise),
            "linked_event_id": r["event_id"], "rank_snapshot": None,
            "period_budget_paise": 0, "payout_scaling_factor": 1.0,
        })
    incentives_df = pd.DataFrame(rows)
    total_paise = int(incentives_df["amount_paise"].sum()) if len(incentives_df) else 0
    return incentives_df, total_paise


def settle_normal_day(conn, plan_date: date_cls, feeder_phase_by_hhid: dict[str, str]) -> dict:
    run_id = "normal"
    incentives_df, dr_incentives_paise = settle_dr_incentives(conn, run_id, plan_date)
    auto_df, auto_paise, auto_kwh = settle_automated_dr(conn, run_id, plan_date)
    print(f"automated DR: {len(auto_df)} payments, {auto_paise} paise, {auto_kwh:.1f} kWh moved/cut")
    sms_verified_kwh = float(incentives_df["matched_kwh"].sum()) if len(incentives_df) else 0.0
    if len(auto_df):
        incentives_df = pd.concat([incentives_df, auto_df], ignore_index=True)
        dr_incentives_paise += auto_paise
    print(f"DR incentives: {len(incentives_df)} households, {dr_incentives_paise} paise")

    export_df = _load_export_df(conn, run_id, feeder_phase_by_hhid)
    dispatch_df = _load_dispatch_df(conn, run_id)
    discharge_only_kwh = max(0.0, dispatch_df[dispatch_df["setpoint_kw"] > 0]["setpoint_kw"].sum() * 0.25)
    # The rooftop export the battery absorbed, matched to each exporting home pro rata in every charging interval.
    absorbed = stream1_absorption_payments(dispatch_df, export_df, FEED_IN_TARIFF_PAISE_PER_KWH, TOD_RATE_PAISE_PER_KWH)
    if STREAM1_ON:
        stream1 = absorbed
    else:
        stream1 = absorbed.iloc[0:0]
    stream1_total_by_hh = stream1.groupby("household_id")["amount_paise"].sum() if len(stream1) else pd.Series(dtype=float)
    print(f"Stream 1 (absorption at the FiT/retail mean): {'on' if STREAM1_ON else 'off (economics.yaml operator.stream1)'}, "
          f"{len(stream1)} entries, {int(stream1['amount_paise'].sum()) if len(stream1) else 0} paise")

    if STREAM2_BASIS == "solar_contribution":
        stream2 = solar_contribution_payments(absorbed, discharge_only_kwh, STREAM2_PAISE_PER_KWH)
        absorbed_kwh = float(absorbed["matched_kwh"].sum()) if len(absorbed) else 0.0
        print(f"Stream 2 (solar contribution, Rs {STREAM2_PAISE_PER_KWH / 100:.2f}/kWh): {stream2['household_id'].nunique() if len(stream2) else 0} "
              f"solar homes, {float(stream2['matched_kwh'].sum()) if len(stream2) else 0:.2f} kWh paid of {absorbed_kwh:.2f} absorbed, "
              f"{int(stream2['amount_paise'].sum()) if len(stream2) else 0} paise; battery discharged {discharge_only_kwh:.2f} kWh")
    else:
        deficit_kwh = _load_deficit_kwh(conn, run_id)
        near_miss_streak = pd.Series(0, index=deficit_kwh.index)
        stream2 = stream2_discharge_rebate(
            plan_date, deficit_kwh, stream1_total_by_hh, near_miss_streak,
            battery_daily_discharge_kwh=discharge_only_kwh, pool_rate_paise_per_kwh=TOD_RATE_PAISE_PER_KWH,
        )
        print(f"Stream 2 (discharge rebate): {len(stream2)} households reached, "
              f"{int(stream2['amount_paise'].sum()) if len(stream2) else 0} paise, "
              f"battery discharged {discharge_only_kwh:.2f}kWh today")

    # Revenue this day actually earned: the verified flexibility DELIVERED
    # TO THE GRID — the battery's own discharge, which is what the DISCOM
    # actually bought under DFPO — plus whatever DR additionally verified.
    # Basing this on DR-verified kWh alone was a real bug: a single day
    # where every incentivised household happened to decline (confirmed:
    # an otherwise-normal day with 4 real DR offers, 0 accepted, purely by
    # chance) zeroed the revenue, which zeroed the budget, which then
    # zeroed Stream 1/2 too — even though the battery had genuinely
    # charged and discharged that day regardless of DR's outcome. The
    # battery's own delivered flexibility is the primary, always-present
    # revenue basis; DR verified kWh adds to it rather than being the
    # only source of it.
    # Two-part contract (economics.yaml): capacity for the verified evening
    # peak cut vs the no-LEO baseline (one day's share of the annual rate),
    # plus the evening-energy payment for battery discharge and DR.
    peak_cut_kw = max(0.0, _evening_peak_kva(conn, "baseline") - _evening_peak_kva(conn, run_id)) * 0.95
    evening_kwh = discharge_only_kwh + sms_verified_kwh + auto_kwh
    capacity_paise = round(peak_cut_kw * CAPACITY_RS_PER_KW_YEAR / 365 * 100)
    energy_paise = round(evening_kwh * EVENING_ENERGY_RS_PER_KWH * 100)
    dfpo_paise = capacity_paise + energy_paise
    print(f"contract: {peak_cut_kw:.1f} kW peak cut -> capacity {capacity_paise}p, "
          f"{evening_kwh:.1f} evening kWh -> energy {energy_paise}p")
    monthly_revenue_paise = dfpo_paise  # the day's own revenue, kept for period_revenue and the fallback

    # The final design's Stream 2 is a fixed Rs 2 per stored rooftop kWh, priced into the operator's costs (the NPV
    # counts it in full): it is a contract rate, paid in full and never scaled by the payout pool. Only the older
    # pooled streams (Stream 1, the discharge rebate) share the pool.
    fixed_rate = STREAM2_BASIS == "solar_contribution"
    pooled = [stream1] if fixed_rate else [stream1, stream2]
    claims = pd.concat(pooled, ignore_index=True) if any(len(x) for x in pooled) else pd.DataFrame(
        columns=["household_id", "date", "entry_type", "amount_paise"]
    )
    annual_pool = annual_stream_pool_paise()
    if annual_pool is not None:
        # DR is paid in full (contractual) and already counted in the
        # annual pool, so the day's share goes to Stream 1/2 alone.
        budget_paise = round(annual_pool / 365)
        scaled_claims, scaling_factor = scale_claims_to_budget(claims, 0, budget_paise)
        print(f"Stream 1/2 budget: 1/365 of the annual pool {annual_pool}p = {budget_paise}p, scaling_factor={scaling_factor:.3f}")
    else:
        # Fallback pool: a settled day stands for a typical day of a month, so the pool is that month's
        # (one day's revenue x PERIOD_DAYS); a day-sized pool let one event day's incentives scale
        # every other payment to 0%.
        budget_paise = compute_payout_budget(dfpo_paise * PERIOD_DAYS, alpha=ALPHA)
        scaled_claims, scaling_factor = scale_claims_to_budget(claims, dr_incentives_paise, budget_paise)
        print(f"WARNING: {ECON_YEAR_PATH} not found (run eval/sweep.py + eval/economics.py); "
              f"fallback monthly pool (one day's revenue x {PERIOD_DAYS}): budget={budget_paise}p scaling_factor={scaling_factor:.3f}")

    writer = LedgerWriter()
    if len(incentives_df):
        writer.add_dataframe(incentives_df)
    if len(scaled_claims):
        writer.add_dataframe(scaled_claims)
    if fixed_rate and len(stream2):
        writer.add_dataframe(stream2)
    ledger_df = writer.to_dataframe()
    if len(ledger_df):
        write_ledger_rows(conn, run_id, ledger_df)

    cur = conn.cursor()
    cur.execute(
        """INSERT INTO period_revenue (run_id, period_start, period_end, dfpo_paise, arbitrage_paise,
               backup_fees_paise, alpha) VALUES (%s,%s,%s,%s,0,0,%s)""",
        (run_id, plan_date, plan_date, dfpo_paise, ALPHA),
    )
    conn.commit()
    cur.close()

    return {
        "run_id": run_id, "n_ledger_rows": len(ledger_df), "dr_incentives_paise": dr_incentives_paise,
        "stream1_paise": int(stream1["amount_paise"].sum()) if len(stream1) else 0,
        "stream2_paise": int(stream2["amount_paise"].sum()) if len(stream2) else 0,
        "revenue_paise": monthly_revenue_paise, "budget_paise": budget_paise, "scaling_factor": scaling_factor,
    }


def settle_outage_backup_fees(conn, plan_date: date_cls, run_id: str = "outage") -> dict:
    df = pd.read_sql(
        "SELECT household_id, sum(backup_kwh) AS backup_kwh FROM premise_meter WHERE run_id = %s GROUP BY household_id",
        conn, params=(run_id,),
    )
    writer = LedgerWriter()
    backup_fees_paise = 0
    for _, r in df.iterrows():
        amount_paise = round(r["backup_kwh"] * BACKUP_FEE_PAISE_PER_KWH)
        if amount_paise <= 0:
            continue
        writer.add(r["household_id"], plan_date, "backup_fee", amount_paise, matched_kwh=r["backup_kwh"])
        backup_fees_paise += amount_paise
    ledger_df = writer.to_dataframe()
    if len(ledger_df):
        write_ledger_rows(conn, run_id, ledger_df)

    cur = conn.cursor()
    cur.execute(
        """INSERT INTO period_revenue (run_id, period_start, period_end, dfpo_paise, arbitrage_paise,
               backup_fees_paise, alpha) VALUES (%s,%s,%s,0,0,%s,%s)""",
        (run_id, plan_date, plan_date, backup_fees_paise, ALPHA),
    )
    conn.commit()
    cur.close()
    print(f"backup fees: {len(df)} premises, {backup_fees_paise} paise")
    return {"run_id": run_id, "n_ledger_rows": len(ledger_df), "backup_fees_paise": backup_fees_paise}


if __name__ == "__main__":
    import argparse

    from world.feeder import build_feeder, load_scenario

    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-date", default="2026-04-27")
    args = parser.parse_args()
    plan_date = date_cls.fromisoformat(args.plan_date)

    scenario = load_scenario()
    feeder = build_feeder(scenario)
    feeder_phase_by_hhid = dict(zip(feeder.household["id"], feeder.household["phase"]))

    conn = db_connect()
    with conn.cursor() as cur:   # the recorded outage days that exist (a demo world may record only one of them)
        cur.execute("SELECT run_id FROM run WHERE run_id IN ('outage', 'load_shedding') ORDER BY run_id DESC")
        outage_runs = [r[0] for r in cur.fetchall()]
    _clear_existing_ledger(conn, ["normal", *outage_runs])

    print("=== settling 'normal' (DR incentives, Stream 1, Stream 2) ===")
    normal_summary = settle_normal_day(conn, plan_date, feeder_phase_by_hhid)
    print(normal_summary)

    for rid in outage_runs:
        print(f"\n=== settling '{rid}' (backup fees) ===")
        print(settle_outage_backup_fees(conn, plan_date, rid))

    conn.close()
