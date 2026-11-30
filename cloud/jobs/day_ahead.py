"""cloud/jobs/day_ahead.py — the day-ahead job: forecast tomorrow, draft the battery plan.

Runs at 19:30 IST (14:00 UTC) the evening before (cloud/scheduler.py). It writes the day's run, the forecast it
was based on and the plan as a DRAFT with a `plan_drafted` event; it never approves. The operator approves in
the console (about 23:30 IST), and the gateway then executes it. It is safe to run twice: a day that already has
a plan is left alone.

The data comes from a provider object (sim/world_inputs.py for the simulated world; see there for what a real one
supplies). Everything else is the code the demo's recording script uses (gateway/forecast/run.py, and the writers
in cloud/day_ahead_store.py).
"""

from __future__ import annotations

import logging
from datetime import date as date_cls, timedelta

import pandas as pd

from cloud.day_ahead_store import draft_plan, persist_forecast, persist_residual
from gateway.forecast.run import run_day_ahead_plan

log = logging.getLogger("leo.day_ahead")


def run_id_for(day: date_cls) -> str:
    return f"live-{day.isoformat()}"


def has_plan(conn, run_id: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM plan WHERE run_id = %s", (run_id,))
        return cur.fetchone()[0] > 0


def expected_soc_at_day_start(conn, plan_date: date_cls, now: pd.Timestamp) -> float:
    """What the batteries should hold when `plan_date` begins, for the plan's starting point.

    The job runs at 19:30 IST, in the middle of the evening discharge, so the charge the gateway last reported is
    not what the next day starts with: today's plan still has the rest of the peak to deliver. This takes the last
    reported charge of each block and subtracts what today's plan has left to discharge (never below the block's
    floor). With no history it assumes half full."""
    today = run_id_for(plan_date - timedelta(days=1))
    with conn.cursor() as cur:
        cur.execute("""SELECT DISTINCT ON (block_id) replace(block_id, 'BATT-', ''), soc FROM battery_telemetry
                       WHERE run_id LIKE 'live-%%' ORDER BY block_id, ts DESC""")
        soc = dict(cur.fetchall())
        cur.execute("SELECT phase::text, capacity_kwh, efficiency, soc_min, soc_max FROM battery_block")
        blocks = {r[0]: r[1:] for r in cur.fetchall()}
        cur.execute("""SELECT phase::text, sum(setpoint_kw) * 0.25 FROM plan
                       WHERE run_id = %s AND ts_end > %s AND setpoint_kw > 0 GROUP BY phase""",
                    (today, now.to_pydatetime()))
        left = dict(cur.fetchall())
    conn.rollback()
    ends = []
    for phase, s in soc.items():
        if phase not in blocks:
            continue
        cap, eff, lo, hi = blocks[phase]
        ends.append(min(max(s - float(left.get(phase, 0.0)) / (cap * eff), lo), hi))
    return float(sum(ends) / len(ends)) if ends else 0.5


def run_day_ahead(conn, plan_date: date_cls, now: pd.Timestamp, world) -> dict | None:
    """Plan `plan_date`. Returns a summary, or None if it already has a plan."""
    run_id = run_id_for(plan_date)
    if has_plan(conn, run_id):
        return None
    nb = world.scenario["neighbourhood"]
    start = pd.Timestamp(plan_date, tz="UTC")
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO run (run_id, scenario, leo_enabled, seed, sim_start, sim_end, notes)
                       VALUES (%s,'live',TRUE,0,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    (run_id, start.to_pydatetime(), (start + timedelta(days=1)).to_pydatetime(),
                     f"a live day, planned by the day-ahead job at {now.isoformat()}"))
    conn.commit()
    artifacts: dict = {}
    soc0 = expected_soc_at_day_start(conn, plan_date, now)
    plans = run_day_ahead_plan(
        world.feeder, world.scenario["battery_blocks"], world.inputs, plan_date, now, run_id=run_id,
        v_limit_pct=nb["v_limit_pct"], nominal_v_ln=nb["nominal_v_ln"], transformer_kva=nb["transformer_kva"],
        gross_load_history_by_phase=world.gross_history, static_features_by_phase=world.static_features,
        holidays_set=world.holidays_set, festivals_set=set(), initial_soc_frac=soc0, artifacts=artifacts)
    persist_forecast(conn, run_id, artifacts, nb["dt_id"])
    persist_residual(conn, run_id, artifacts)
    draft_plan(conn, run_id, plan_date, plans, drafted_at=now)
    log.info("planned %s: draft written (batteries expected at %.0f%% when the day starts)", run_id, 100 * soc0)
    return {"run_id": run_id, "plan_date": plan_date.isoformat(), "initial_soc": soc0, "phases": sorted(plans)}
