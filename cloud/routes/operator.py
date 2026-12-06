"""cloud/routes/operator.py — the operator console. Owner: Grid & DISCOM.

Forecast and explanations, the day-ahead plan and its approval, dispatch,
sensor readings and the backup circuit.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

from functools import lru_cache

from fastapi import APIRouter, Body, HTTPException

from cloud import db, explain
from eval import iex_prices

router = APIRouter()

@router.get("/api/forecast/{run_id}")
async def forecast_for_run(run_id: str) -> dict:
    """The saved day-ahead forecast this run's plan was built from."""
    async with db.pool().acquire() as conn:
        return await explain.forecast(conn, run_id)


@router.get("/api/predicted_events/{run_id}")
async def predicted_events_for_run(run_id: str) -> list[dict]:
    """Events the forecast predicted (with reasons) next to what happened."""
    async with db.pool().acquire() as conn:
        return await explain.predicted_events(conn, run_id)


@router.get("/api/action_log/{run_id}")
async def action_log_for_run(run_id: str) -> list[dict]:
    """Every decision/action in time order, each with its reason."""
    async with db.pool().acquire() as conn:
        return await explain.action_log(conn, run_id)


@router.get("/api/plan/{run_id}")
async def plan_for_run(run_id: str) -> dict:
    """The draft/approved battery plan (§8.3's Plan review screen):
    per-phase setpoint_kw by interval, plus the reserve floor and who
    approved it."""
    async with db.pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT phase, ts_end, setpoint_kw, mode, planner, reserve_kwh, approved_at, approved_by,
                      price_shift_kw, limit_kw, charge_limit_kw
               FROM plan WHERE run_id = $1 ORDER BY phase, ts_end""",
            run_id,
        )
        drafted = await conn.fetchval(
            "SELECT payload FROM event WHERE run_id = $1 AND kind = 'plan_drafted' ORDER BY ts DESC LIMIT 1", run_id)
        await _ensure_decision_table(conn)
        decisions = await conn.fetch(
            "SELECT decision, decided_by, reason, decided_at FROM plan_decision WHERE run_id = $1 ORDER BY id", run_id)
    by_phase: dict[str, dict] = {}
    for r in rows:
        p = by_phase.setdefault(r["phase"], {
            "phase": r["phase"], "planner": r["planner"], "reserve_kwh": r["reserve_kwh"],
            "approved_at": r["approved_at"].isoformat() if r["approved_at"] else None,
            "approved_by": r["approved_by"], "limit_kw": r["limit_kw"], "intervals": [],
        })
        p["intervals"].append({
            "ts_end": r["ts_end"].isoformat(), "setpoint_kw": r["setpoint_kw"], "mode": r["mode"],
            "price_shift_kw": r["price_shift_kw"], "charge_limit_kw": r["charge_limit_kw"],
        })
    approved = bool(rows) and rows[0]["approved_at"] is not None
    last = decisions[-1]["decision"] if decisions else None
    status = "approved" if approved else "rejected" if last == "rejected" else "pending"
    history = [{"decision": d["decision"], "by": d["decided_by"], "reason": d["reason"],
                "at": d["decided_at"].isoformat()} for d in decisions]
    # The final design's day controls (gateway/orchestrator/design.py), as the day-ahead job drafted them: design name,
    # peak_day (plain shave) or not, notes, the day's IEX price per interval (Rs/kWh, null if prices were not used),
    # the peak-day threshold and the forecast evening peak. Same for every phase but the night charge.
    ctl = (json.loads(drafted) if isinstance(drafted, str) else drafted or {}).get("controls") or {}
    first = next(iter(ctl.values()), None) or {}
    controls = {k: first.get(k) for k in ("design", "peak_day", "notes", "prices_rs_per_kwh", "peak_day_kw",
                                          "forecast_evening_peak_kw")} if first else None
    if controls is not None:
        controls["night_charge_kwh"] = {ph: (c or {}).get("night_charge_kwh") for ph, c in ctl.items()}
        # Peak days plan without prices; the console still draws the IEX curve, marked as not used. The curve is each
        # interval's own market price (the night after midnight IST is the next date's, which night charging buys at).
        controls["prices_used"] = controls["prices_rs_per_kwh"] is not None
        if rows:
            controls["prices_rs_per_kwh"] = _interval_prices([r["ts_end"] for r in rows if r["phase"] == rows[0]["phase"]])
    return {"run_id": run_id, "status": status, "decisions": history, "controls": controls,
            "phases": list(by_phase.values())}


def _interval_prices(ts_ends) -> list | None:
    """IEX DAM Rs/kWh for each 15-min interval (by its start hour, IST), most recent year with that date."""
    from datetime import timedelta
    from gateway.orchestrator.design import PRICE_FILE
    if not PRICE_FILE.exists():
        return None
    from eval.iex_prices import latest_same_date, load
    starts = [t - timedelta(minutes=15) + timedelta(hours=5, minutes=30) for t in ts_ends]
    prices = latest_same_date(load(PRICE_FILE), {t.date().isoformat() for t in starts})
    return [prices[t.date().isoformat()][t.hour] if t.date().isoformat() in prices else None for t in starts]


async def _ensure_decision_table(conn) -> None:
    await conn.execute("""CREATE TABLE IF NOT EXISTS plan_decision (
        id BIGSERIAL PRIMARY KEY, run_id TEXT NOT NULL REFERENCES run(run_id),
        decision TEXT NOT NULL CHECK (decision IN ('approved', 'rejected', 'withdrawn')),
        decided_by TEXT NOT NULL, reason TEXT, decided_at TIMESTAMPTZ NOT NULL DEFAULT now())""")


async def _record_decision(conn, run_id: str, decision: str, by: str, reason: str | None = None) -> None:
    await _ensure_decision_table(conn)
    await conn.execute("INSERT INTO plan_decision (run_id, decision, decided_by, reason) VALUES ($1, $2, $3, $4)",
                       run_id, decision, by, reason)


async def _record_plan_approved(conn, run_id: str, ts, approved_by: str) -> None:
    """The `plan_approved` event (contracts/events.md C-1): the approval trail
    on the timeline. Operator-only; households are not alerted."""
    plan_date = await conn.fetchval("SELECT min(plan_date) FROM plan WHERE run_id = $1", run_id)
    await conn.execute(
        """INSERT INTO event (run_id, ts, kind, scope, source, payload)
           VALUES ($1, $2, 'plan_approved', 'all', 'operator', $3::jsonb)""",
        run_id, ts, json.dumps({"plan_date": plan_date.isoformat() if plan_date else None,
                                "approved_by": approved_by}))


@router.post("/api/plan/{run_id}/{phase}/approve")
async def approve_plan_endpoint(run_id: str, phase: str, approved_by: str = "operator-1") -> dict:
    """The Approve button (§8.3): "the single most important interaction
    in the demo... a human is accountable for what the operator's
    equipment does." Idempotent — intervals already approved (every
    plan sim/loop.py writes is pre-approved, matching the locked
    pre-recorded-video decision) are left as they were.
    """
    async with db.pool().acquire() as conn:
        done = await conn.execute(
            """UPDATE plan SET approved_at = now(), approved_by = $3
               WHERE run_id = $1 AND phase = $2 AND approved_at IS NULL""",
            run_id, phase, approved_by,
        )
        if done != "UPDATE 0" and not await conn.fetchval(
                "SELECT 1 FROM plan WHERE run_id = $1 AND approved_at IS NULL LIMIT 1", run_id):
            # The last phase just got approved: the whole plan is.
            await _record_plan_approved(conn, run_id, await conn.fetchval("SELECT now()"), approved_by)
        row = await conn.fetchrow(
            "SELECT approved_at, approved_by FROM plan WHERE run_id = $1 AND phase = $2 LIMIT 1",
            run_id, phase,
        )
    if row is None:
        raise HTTPException(404, f"no plan for run_id={run_id!r} phase={phase!r}")
    return {"run_id": run_id, "phase": phase, "approved_at": row["approved_at"].isoformat(),
            "approved_by": row["approved_by"]}


@router.post("/api/plan/{run_id}/approve")
async def approve_whole_plan(run_id: str, approved_by: str = "operator-1") -> dict:
    """Approve all three phases in one decision (the Plan review screen's
    single Approve). The approval is stamped at the run's own 23:30 IST
    slot on D-1, not wall-clock now(), so replaying a recorded day keeps
    "plan approved" and "DR offers sent" in the right place on the timeline."""
    async with db.pool().acquire() as conn:
        sim_start = await conn.fetchval("SELECT sim_start FROM run WHERE run_id = $1", run_id)
        if sim_start is None:
            raise HTTPException(404, f"no run {run_id!r}")
        # A recorded day is approved at its own 23:30 IST slot on D-1 (so a replay keeps "plan approved" in the right
        # place on the timeline). A live day, with LEO_TIME=system, is approved when the operator actually clicks.
        live_now = os.environ.get("LEO_TIME", "mqtt") == "system" and await conn.fetchval(
            "SELECT scenario = 'live' FROM run WHERE run_id = $1", run_id)
        stamp = datetime.now(timezone.utc) if live_now else sim_start - timedelta(hours=6)
        done = await conn.execute(
            "UPDATE plan SET approved_at = $2, approved_by = $3 WHERE run_id = $1 AND approved_at IS NULL",
            run_id, stamp, approved_by,
        )
        if done != "UPDATE 0":
            await _record_plan_approved(conn, run_id, stamp, approved_by)
        await _record_decision(conn, run_id, "approved", approved_by)
        row = await conn.fetchrow(
            "SELECT min(approved_at) AS approved_at, max(approved_by) AS approved_by FROM plan WHERE run_id = $1", run_id)
    return {"run_id": run_id, "approved_at": row["approved_at"].isoformat() if row["approved_at"] else None,
            "approved_by": row["approved_by"]}


@router.post("/api/plan/{run_id}/withdraw")
async def withdraw_plan(run_id: str, by: str = "operator-1") -> dict:
    """Withdraw approval (undo, or reset the demo). Nothing reaches the
    batteries from an unapproved plan."""
    async with db.pool().acquire() as conn:
        await conn.execute("UPDATE plan SET approved_at = NULL, approved_by = NULL WHERE run_id = $1", run_id)
        await _record_decision(conn, run_id, "withdrawn", by)
    return {"run_id": run_id, "status": "pending"}


@router.post("/api/plan/{run_id}/reject")
async def reject_plan(run_id: str, reason: str = Body(..., embed=True), by: str = "operator-1") -> dict:
    """Reject the plan, with the operator's reason. The batteries get no
    schedule from it and no DR messages go out; the reason is kept with
    the decision so the plan can be revisited."""
    reason = reason.strip()
    if not reason:
        raise HTTPException(422, "a reason is required to reject a plan")
    async with db.pool().acquire() as conn:
        if await conn.fetchval("SELECT 1 FROM plan WHERE run_id = $1 LIMIT 1", run_id) is None:
            raise HTTPException(404, f"no plan for run {run_id!r}")
        await conn.execute("UPDATE plan SET approved_at = NULL, approved_by = NULL WHERE run_id = $1", run_id)
        await _record_decision(conn, run_id, "rejected", by, reason)
    return {"run_id": run_id, "status": "rejected", "reason": reason}


@router.get("/api/ops/alarms")
async def ops_alarms(open_only: bool = True, limit: int = 50) -> list[dict]:
    """Alarms for the operator: a gateway that has stopped reporting. Newest first."""
    async with db.pool().acquire() as conn:
        rows = await conn.fetch("""SELECT id, kind, subject, raised_at, cleared_at, detail FROM ops_alarm
                                   WHERE ($1::boolean IS FALSE OR cleared_at IS NULL) ORDER BY id DESC LIMIT $2""", open_only, limit)
    return [{"id": r["id"], "kind": r["kind"], "subject": r["subject"], "raised_at": r["raised_at"].isoformat(),
             "cleared_at": r["cleared_at"].isoformat() if r["cleared_at"] else None,
             "detail": json.loads(r["detail"]) if isinstance(r["detail"], str) else r["detail"]} for r in rows]


@router.get("/api/ops/gateways")
async def ops_gateways() -> list[dict]:
    """Each gateway's last sign of life, with how long ago it arrived (on the database's clock)."""
    async with db.pool().acquire() as conn:
        rows = await conn.fetch("""SELECT gateway_id, ts, run_id, mode, rows_waiting, halted, detail,
                                          extract(epoch FROM now() - received_at) AS silent_s FROM gateway_heartbeat ORDER BY gateway_id""")
    return [{"gateway_id": r["gateway_id"], "ts": r["ts"].isoformat(), "run_id": r["run_id"], "mode": r["mode"],
             "rows_waiting": r["rows_waiting"], "halted": r["halted"], "silent_s": round(float(r["silent_s"]), 1),
             "detail": json.loads(r["detail"]) if isinstance(r["detail"], str) else r["detail"]} for r in rows]


@router.get("/api/dispatch/{run_id}")
async def dispatch_for_run(run_id: str) -> list[dict]:
    """Live operations view (§8.3): SoC across the three blocks, mode,
    live-rule triggers, over the day."""
    async with db.pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT block_id, ts_end, setpoint_kw, actual_kw, soc_after, mode, rule_triggered
               FROM dispatch WHERE run_id = $1 ORDER BY block_id, ts_end""",
            run_id,
        )
    return [dict(r) | {"ts_end": r["ts_end"].isoformat()} for r in rows]


@router.get("/api/sensor_readings/{run_id}")
async def sensor_readings_for_run(run_id: str) -> list[dict]:
    """Per-phase voltage traces (§8.3's live operations view)."""
    async with db.pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT sensor_id, ts_end, voltage_v, supply_present FROM sensor_reading
               WHERE run_id = $1 ORDER BY sensor_id, ts_end""",
            run_id,
        )
    return [dict(r) | {"ts_end": r["ts_end"].isoformat()} for r in rows]


@router.get("/api/backup_households/{run_id}")
async def backup_households_for_run(run_id: str) -> list[dict]:
    """Households actually served backup power during this run — the
    map's "households on the backup circuit are visually distinct"
    requirement (§8.2), for the outage run's event replay. Returns
    bus_id alongside household_id since that's what the map indexes by.
    """
    async with db.pool().acquire() as conn:
        rows = await conn.fetch(
            """SELECT DISTINCT pm.household_id, h.bus_id FROM premise_meter pm
               JOIN household h ON h.id = pm.household_id WHERE pm.run_id = $1""",
            run_id,
        )
    return [dict(r) for r in rows]


# Same classes and limits as gateway/outage.py (the allocator that ran in the sim).
BACKUP_PRIORITY = {"health": 1, "water": 2, "livelihood": 3, "education": 3}
BACKUP_LIMIT_A = {1: 16.0, 2: 10.0, 3: 6.0}


@router.get("/api/backup_premises/{run_id}")
async def backup_premises(run_id: str) -> list[dict]:
    """Critical premises on the backup circuit, in priority order, with the
    backup power each actually drew per interval — the console's backup panel."""
    async with db.pool().acquire() as conn:
        nominal = await conn.fetchval("SELECT nominal_v_ln FROM neighbourhood LIMIT 1") or 250.0
        prem = await conn.fetch("SELECT id, phase::text AS phase, critical_class FROM household WHERE is_critical")
        rows = await conn.fetch(
            "SELECT household_id, ts_end, backup_kwh, current_a, limit_active FROM premise_meter WHERE run_id = $1 ORDER BY ts_end",
            run_id,
        )
    by_id: dict[str, list] = {}
    for r in rows:
        by_id.setdefault(r["household_id"], []).append({
            "ts_end": r["ts_end"].isoformat(), "kw": round(r["backup_kwh"] * 4, 2),
            "current_a": r["current_a"], "limit_active": r["limit_active"],
        })
    out = []
    for p in prem:
        pr = BACKUP_PRIORITY.get(p["critical_class"])
        if pr is None:
            continue
        out.append({"household_id": p["id"], "phase": p["phase"], "critical_class": p["critical_class"],
                    "priority": pr, "limit_a": BACKUP_LIMIT_A[pr], "limit_kw": BACKUP_LIMIT_A[pr] * nominal / 1000,
                    "intervals": by_id.get(p["id"], [])})
    return sorted(out, key=lambda x: (x["priority"], x["household_id"]))


@lru_cache(maxsize=1)
def _iex_prices() -> dict[str, list[float]]:
    return iex_prices.load()


@router.get("/api/prices/{date}")
async def day_ahead_prices(date: str) -> dict:
    """IEX day-ahead market prices for one date, hour by hour in Rs/kWh
    (eval/data/iex_dam_hourly.csv, the prices the day-ahead plan and the
    economics use). 404 when the date is not in the file."""
    hours = _iex_prices().get(date)
    if hours is None:
        raise HTTPException(404, f"no IEX day-ahead prices for {date}")
    return {"date": date, "source": "IEX day-ahead market, hourly mean of 15-minute MCPs",
            "unit": "Rs/kWh", "hours": [{"hour_ist": h, "rs_per_kwh": round(v, 3)} for h, v in enumerate(hours)]}
