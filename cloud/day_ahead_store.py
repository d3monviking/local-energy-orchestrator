"""cloud/day_ahead_store.py — what the day-ahead job writes: the forecast it was based on, and the plan, as a draft.

Shared by the live job (cloud/jobs/day_ahead.py) and the demo's recording script (sim/loop.py), so a plan is
written the same way whichever started it. Nothing here approves a plan: that is the operator's decision
(POST /api/plan/{run_id}/approve), and the gateway executes only an approved plan.
"""

from __future__ import annotations

from datetime import date as date_cls

import pandas as pd
import psycopg2
import psycopg2.extras


def draft_plan(conn, run_id: str, plan_date: date_cls, plans: dict, drafted_at: pd.Timestamp | None = None) -> None:
    """Write the day-ahead plan unapproved, and the plan_drafted event (stamped `drafted_at`: by default 19:30 IST on
    D-1, the time the day-ahead job runs; a live job passes the time it actually ran)."""
    cur = conn.cursor()
    for phase, plan in plans.items():
        for iv in plan["intervals"]:
            cur.execute(
                """INSERT INTO plan (run_id, plan_date, phase, ts_end, setpoint_kw, mode,
                       planner, reserve_kwh, approved_at, approved_by, price_shift_kw, limit_kw, charge_limit_kw)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,%s,%s,%s)""",
                (run_id, plan_date, phase, iv["ts_end"], iv["setpoint_kw"], iv["mode"],
                 plan["planner"], plan["reserve_floor_kwh"], iv.get("price_shift_kw"), plan.get("limit_kw"),
                 iv.get("charge_limit_kw")),
            )
    if drafted_at is None:
        drafted_at = pd.Timestamp(plan_date, tz="UTC") - pd.Timedelta(hours=10)   # 19:30 IST on D-1
    cur.execute(
        "INSERT INTO event (run_id, ts, kind, scope, source, payload) VALUES (%s,%s,'plan_drafted','all','gateway',%s)",
        (run_id, drafted_at.to_pydatetime(), psycopg2.extras.Json({"plan_date": plan_date.isoformat(), "run_id": run_id,
                                                     "controls": {p: pl.get("controls") for p, pl in plans.items()}})),
    )
    conn.commit()
    cur.close()


def persist_residual(conn, run_id: str, artifacts: dict) -> None:
    """What the planned battery dispatch leaves out of limits (gateway/forecast/run.py: residual_after_plan)."""
    from psycopg2.extras import execute_values

    rows = artifacts.get("residual") or []
    if not rows:
        return
    cur = conn.cursor()
    cur.execute("DELETE FROM plan_residual WHERE run_id = %s", (run_id,))
    execute_values(cur, "INSERT INTO plan_residual (run_id, ts_end, phase, min_v, max_v, violation) VALUES %s", [
        (run_id, r["ts_end"].to_pydatetime(), r["phase"], r["min_v"], r["max_v"], r["violation"]) for r in rows])
    conn.commit()
    cur.close()


def persist_forecast(conn, run_id: str, artifacts: dict, dt_id: str) -> None:
    """Write what the day-ahead plan was based on (§9.5's C5/C6 outputs):
    P10/P50/P90 net load per phase with its weather inputs -> `forecast`;
    safe charge/discharge limits -> `phase_limit`; predicted per-bus
    voltage and loading -> `network_result` with is_forecast = TRUE.
    These used to be computed and thrown away, which left the operator
    console nothing to explain a plan with."""
    from psycopg2.extras import execute_values

    run_time = artifacts["run_time"].to_pydatetime()
    cur = conn.cursor()
    cur.execute("DELETE FROM forecast WHERE run_id = %s", (run_id,))
    execute_values(cur, """INSERT INTO forecast (run_id, model, model_version, dt_id, phase, ts_end, run_time,
                           p10_kw, p50_kw, p90_kw, inputs_as_of) VALUES %s""", [
        (run_id, "net_load", "lgbm_q+pvlib_v1", dt_id, r["phase"], r["ts_end"].to_pydatetime(), run_time,
         r["p10_kw"], r["p50_kw"], r["p90_kw"],
         psycopg2.extras.Json({"temperature_c": r["temperature_c"], "ghi_w_m2": r["ghi_w_m2"],
                               "issued_at": run_time.isoformat()}))
        for r in artifacts["intervals"]
    ])
    execute_values(cur, """INSERT INTO phase_limit (run_id, ts_end, phase, max_charge_kw, max_discharge_kw, binding_bus_id)
                           VALUES %s ON CONFLICT DO NOTHING""", [
        (run_id, r["ts_end"].to_pydatetime(), r["phase"], r["max_charge_kw"], r["max_discharge_kw"], None)
        for r in artifacts["intervals"]
    ])
    execute_values(cur, """INSERT INTO network_result (run_id, ts_end, bus_id, phase, voltage_v, loading_pct,
                           violation, is_forecast) VALUES %s ON CONFLICT DO NOTHING""", [
        (run_id, r["ts_end"].to_pydatetime(), r["bus_id"], r["phase"], float(r["voltage_v"]),
         None if r["loading_pct"] is None or pd.isna(r["loading_pct"]) else float(r["loading_pct"]),
         r["violation"], True)
        for r in artifacts["predicted"]
    ], page_size=5000)
    conn.commit()
    cur.close()
