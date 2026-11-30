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

from cloud.day_ahead_store import draft_plan, persist_forecast
from gateway.forecast.run import run_day_ahead_plan

log = logging.getLogger("leo.day_ahead")


def run_id_for(day: date_cls) -> str:
    return f"live-{day.isoformat()}"


def has_plan(conn, run_id: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM plan WHERE run_id = %s", (run_id,))
        return cur.fetchone()[0] > 0


def latest_soc(conn) -> float:
    """The batteries' state of charge as the gateway last reported it, for the plan's starting point."""
    with conn.cursor() as cur:
        cur.execute("""SELECT avg(soc) FROM (SELECT DISTINCT ON (block_id) soc FROM battery_telemetry
                       WHERE run_id LIKE 'live-%%' ORDER BY block_id, ts DESC) t""")
        v = cur.fetchone()[0]
    conn.rollback()
    return 0.5 if v is None else float(min(max(v, 0.15), 0.90))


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
    soc0 = latest_soc(conn)
    plans = run_day_ahead_plan(
        world.feeder, world.scenario["battery_blocks"], world.inputs, plan_date, now, run_id=run_id,
        v_limit_pct=nb["v_limit_pct"], nominal_v_ln=nb["nominal_v_ln"], transformer_kva=nb["transformer_kva"],
        gross_load_history_by_phase=world.gross_history, static_features_by_phase=world.static_features,
        holidays_set=world.holidays_set, festivals_set=set(), initial_soc_frac=soc0, artifacts=artifacts)
    persist_forecast(conn, run_id, artifacts, nb["dt_id"])
    draft_plan(conn, run_id, plan_date, plans, drafted_at=now)
    log.info("planned %s: draft written (batteries assumed at %.0f%%)", run_id, 100 * soc0)
    return {"run_id": run_id, "plan_date": plan_date.isoformat(), "initial_soc": soc0, "phases": sorted(plans)}
