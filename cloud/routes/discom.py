"""cloud/routes/discom.py — the DISCOM dashboard. Owner: Grid & DISCOM.

Transformer health, tomorrow's stress, reliability, the DFPO flexibility
report, recommendations and their workflow, impact and economics.
Contract: contracts/api_discom.md.
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, HTTPException, Response
from pydantic import BaseModel

from cloud import db, explain, webhook
from eval.thermal import aging_step

router = APIRouter()

@router.get("/api/impact")
async def impact(sweep_id: str | None = None) -> dict:
    """Reliability metrics and unit economics from the year-sampled sweep
    (eval/sweep.py + eval/economics.py), plus a per-month breakdown."""
    async with db.pool().acquire() as conn:
        row = await conn.fetchrow(
            """SELECT sweep_id, computed_at, result FROM eval_economics
               WHERE ($1::text IS NULL OR sweep_id = $1)
               ORDER BY (sweep_id = 'year') DESC, computed_at DESC LIMIT 1""", sweep_id)
        if row is None:
            raise HTTPException(404, "no sweep has been evaluated yet - run eval.sweep then eval.economics")
        monthly = await conn.fetch(
            """SELECT config, date_trunc('month', day)::date AS month,
                      avg((metrics->>'evening_peak_kw')::float) AS evening_peak_kw,
                      avg((metrics->>'peak_loading_pct')::float) AS peak_loading_pct,
                      sum((metrics->>'aging_hours')::float) AS aging_hours,
                      sum((metrics->>'battery_discharge_kwh')::float) AS discharge_kwh,
                      sum((metrics->'dr'->>'verified_kwh')::float) AS dr_kwh,
                      sum((metrics->>'cust_min_under')::float) / 60 AS undervoltage_cust_h,
                      sum((metrics->>'crit_out_min')::float) / 60 AS crit_out_h,
                      sum((metrics->>'crit_served_min')::float) / 60 AS crit_served_h,
                      max((metrics->>'temp_max_c')::float) AS temp_max_c
               FROM eval_day WHERE sweep_id = $1 GROUP BY 1, 2 ORDER BY 2, 1""", row["sweep_id"])
    result = row["result"] if isinstance(row["result"], dict) else json.loads(row["result"])
    return {"sweep_id": row["sweep_id"], "computed_at": row["computed_at"].isoformat(), **result,
            "monthly": [dict(r) | {"month": r["month"].isoformat()} for r in monthly]}


@router.get("/api/recommendations/{run_id}")
async def recommendations_for_run(run_id: str) -> list[dict]:
    """The DISCOM action queue (§8.5) and the operator's residual-gap
    view both read this — same rows, different surface."""
    async with db.pool().acquire() as conn:
        return await _recommendations(conn, run_id)


async def _recommendations(conn, run_id: str) -> list[dict]:
    rows = await conn.fetch(
        """SELECT r.rec_id, r.dt_id, r.phase, r.window_start, r.window_end, r.issue, r.severity,
                  r.residual_gap_kw, r.local_actions, r.recommended_action, r.evidence, r.status, r.status_changed_at,
                  r.raised_at, r.updated_at, d.status AS push_status, d.attempts AS push_attempts,
                  d.last_error AS push_error, d.delivered_at AS push_delivered_at
           FROM recommendation r
           LEFT JOIN LATERAL (SELECT status, attempts, last_error, delivered_at FROM webhook_delivery w
                              WHERE w.channel = 'discom' AND w.subject = r.rec_id AND w.run_id = r.run_id
                              ORDER BY w.id DESC LIMIT 1) d ON TRUE
           WHERE r.run_id = $1 ORDER BY r.window_start""",
        run_id,
    )
    return [
        {
            "rec_id": r["rec_id"], "dt_id": r["dt_id"], "phase": r["phase"],
            "window": [r["window_start"].isoformat(), r["window_end"].isoformat()],
            "issue": r["issue"], "severity": r["severity"], "residual_gap_kw": r["residual_gap_kw"],
            "local_actions": _j(r["local_actions"]) if not isinstance(r["local_actions"], str) else json.loads(r["local_actions"]),
            "recommended_action": r["recommended_action"],
            "evidence": json.loads(r["evidence"]) if isinstance(r["evidence"], str) else r["evidence"], "status": r["status"],
            "status_changed_at": r["status_changed_at"].isoformat() if r["status_changed_at"] else None,
            "raised_at": r["raised_at"].isoformat() if r["raised_at"] else None,
            "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
            # the push to the DISCOM's own system (None: nothing is configured to be pushed, or it predates the queue)
            "push": None if r["push_status"] is None else {
                "status": r["push_status"], "attempts": r["push_attempts"], "last_error": r["push_error"],
                "delivered_at": r["push_delivered_at"].isoformat() if r["push_delivered_at"] else None},
        }
        for r in rows
    ]


RECOMMENDATION_NEXT_STATUS = {"open": "acknowledged", "acknowledged": "dispatched", "dispatched": "resolved"}


@router.post("/api/recommendations/{run_id}/{rec_id}/advance")
async def advance_recommendation(run_id: str, rec_id: str) -> dict:
    """Moves a recommendation to its next state in the fixed sequence
    open -> acknowledged -> dispatched -> resolved (§8.5's action queue
    — "the only place LEO's control boundary becomes visible")."""
    async with db.pool().acquire() as conn:
        row = await conn.fetchrow(
            "SELECT status FROM recommendation WHERE run_id = $1 AND rec_id = $2", run_id, rec_id
        )
        if row is None:
            raise HTTPException(404, f"no recommendation {rec_id!r} for run_id {run_id!r}")
        next_status = RECOMMENDATION_NEXT_STATUS.get(row["status"])
        if next_status is None:
            raise HTTPException(400, f"recommendation {rec_id!r} is already {row['status']!r}")
        async with conn.transaction():
            await conn.execute(
                "UPDATE recommendation SET status = $3, status_changed_at = now() WHERE run_id = $1 AND rec_id = $2",
                run_id, rec_id, next_status,
            )
            recs = await _recommendations(conn, run_id)
            await webhook.enqueue_recommendation_async(conn, "recommendation.status_changed", run_id,
                                                       next(r for r in recs if r["rec_id"] == rec_id))
    return {"rec_id": rec_id, "status": next_status}


# ---------------------------------------------------------------- planned cuts (load shedding)

class SheddingNotice(BaseModel):
    start: datetime
    end: datetime
    reason: str = ""
    notice_ts: datetime | None = None          # when it was issued; default: now (required if the system runs on simulated time)
    source: str = "discom_api"
    entered_by: str | None = None


def _notice_json(r) -> dict:
    def t(x):
        return x.isoformat() if x else None
    return {"id": r["id"], "dt_id": r["dt_id"], "notice_ts": t(r["notice_ts"]), "start": t(r["start_ts"]), "end": t(r["end_ts"]),
            "reason": r["reason"], "source": r["source"], "entered_by": r["entered_by"], "created_at": t(r["created_at"]),
            "cancelled_at": t(r["cancelled_at"]),
            # has the gateway confirmed it holds the notice (and, if cancelled, the cancellation)?
            "gateway": {"id": r["gateway_id"], "acked_at": t(r["acked_at"]), "cancel_acked_at": t(r["cancel_acked_at"])}}


@router.post("/api/discom/notices/load-shedding")
async def post_shedding_notice(n: SheddingNotice) -> dict:
    """A DISCOM load-shedding schedule for this transformer. Stored here; the gateway pulls it (it need not be reachable
    from here, and a gateway that is offline when this is posted picks it up when its link returns) and acknowledges it,
    which `gateway.acked_at` shows. The gateway then raises its reserve ahead of the cut (docs/live_mode.md)."""
    for name, v in (("start", n.start), ("end", n.end), ("notice_ts", n.notice_ts)):
        if v is not None and v.tzinfo is None:
            raise HTTPException(422, f"{name} needs a time zone, e.g. 2026-04-27T14:00:00+05:30")
    if n.end <= n.start:
        raise HTTPException(422, "end must be after start")
    if n.source not in ("discom_api", "operator"):
        raise HTTPException(422, "source must be 'discom_api' or 'operator'")
    if n.notice_ts is None:
        if os.environ.get("LEO_TIME", "mqtt") != "system":
            raise HTTPException(422, "notice_ts is required: this system runs on simulated time")
        n.notice_ts = datetime.now(timezone.utc)
    async with db.pool().acquire() as conn:
        dt_id = await conn.fetchval("SELECT dt_id FROM neighbourhood ORDER BY id LIMIT 1")
        if dt_id is None:
            raise HTTPException(409, "no neighbourhood is registered")
        row = await conn.fetchrow(
            """INSERT INTO shedding_notice (dt_id, notice_ts, start_ts, end_ts, reason, source, entered_by)
               VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING *""",
            dt_id, n.notice_ts, n.start, n.end, n.reason, n.source, n.entered_by)
    return _notice_json(row)


@router.get("/api/discom/notices")
async def list_shedding_notices(active_after: datetime | None = None) -> list[dict]:
    """Planned cuts, newest first; `active_after` keeps those ending after that time."""
    async with db.pool().acquire() as conn:
        rows = await conn.fetch("SELECT * FROM shedding_notice WHERE ($1::timestamptz IS NULL OR end_ts > $1) ORDER BY id DESC LIMIT 200",
                                active_after)
    return [_notice_json(r) for r in rows]


@router.post("/api/discom/notices/{notice_id}/cancel")
async def cancel_shedding_notice(notice_id: int, cancelled_at: datetime | None = Body(None, embed=True)) -> dict:
    """The cut is off. The gateway stands its reserve down when it next looks (it confirms in `cancel_acked_at`)."""
    async with db.pool().acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE shedding_notice SET cancelled_at = COALESCE(cancelled_at, $2) WHERE id = $1 RETURNING *",
            notice_id, cancelled_at or datetime.now(timezone.utc))
    if row is None:
        raise HTTPException(404, f"no notice {notice_id}")
    return _notice_json(row)


# ---------------------------------------------------------------- line clearance (islanding lockout)

class LineClear(BaseModel):
    ref: str = ""                              # BESCOM's line-clear permit number
    requested_by: str | None = None
    reason: str = ""
    requested_at: datetime | None = None       # default: now (required if the system runs on simulated time)


def _lc_json(r) -> dict:
    def t(x):
        return x.isoformat() if x else None
    active = r["released_at"] is None
    confirmed = r["acked_at"] is not None if active else r["release_acked_at"] is not None
    return {"id": r["id"], "dt_id": r["dt_id"], "ref": r["ref"], "requested_by": r["requested_by"], "reason": r["reason"],
            "requested_at": t(r["requested_at"]), "released_at": t(r["released_at"]), "active": active,
            # LEO's confirmation: while active, that islanding is blocked; once released, that it is allowed again
            "gateway": {"id": r["gateway_id"], "acked_at": t(r["acked_at"]), "release_acked_at": t(r["release_acked_at"])},
            "islanding": ("blocked" if confirmed else "blocking (waiting for the gateway)") if active
                         else ("allowed" if confirmed else "allowing (waiting for the gateway)")}


def _now_or(v: datetime | None) -> datetime:
    if v is not None:
        if v.tzinfo is None:
            raise HTTPException(422, "times need a time zone, e.g. 2026-04-27T14:00:00+05:30")
        return v
    if os.environ.get("LEO_TIME", "mqtt") != "system":
        raise HTTPException(422, "a time is required: this system runs on simulated time")
    return datetime.now(timezone.utc)


@router.post("/api/discom/line-clear")
async def take_line_clear(lc: LineClear) -> dict:
    """BESCOM takes a line clearance on this DT's LV network. The gateway pulls it and stops islanding the network in
    outages (critical premises keep their own backup circuit) until it is returned; `islanding` says when LEO has
    confirmed. Linemen must still test and earth the line as usual: this removes the battery as a source, nothing more."""
    at = _now_or(lc.requested_at)
    async with db.pool().acquire() as conn:
        dt_id = await conn.fetchval("SELECT dt_id FROM neighbourhood ORDER BY id LIMIT 1")
        if dt_id is None:
            raise HTTPException(409, "no neighbourhood is registered")
        row = await conn.fetchrow(
            """INSERT INTO line_clear (dt_id, ref, requested_by, reason, requested_at) VALUES ($1,$2,$3,$4,$5) RETURNING *""",
            dt_id, lc.ref, lc.requested_by, lc.reason, at)
    return _lc_json(row)


@router.post("/api/discom/line-clear/{lc_id}/release")
async def release_line_clear(lc_id: int, released_at: datetime | None = Body(None, embed=True)) -> dict:
    """The line clearance is returned: LEO may island the network again once the gateway confirms."""
    at = _now_or(released_at)
    async with db.pool().acquire() as conn:
        row = await conn.fetchrow("UPDATE line_clear SET released_at = COALESCE(released_at, $2) WHERE id = $1 RETURNING *",
                                  lc_id, at)
    if row is None:
        raise HTTPException(404, f"no line clearance {lc_id}")
    return _lc_json(row)


@router.get("/api/discom/line-clear")
async def list_line_clear() -> list[dict]:
    """Line clearances, newest first."""
    async with db.pool().acquire() as conn:
        rows = await conn.fetch("SELECT * FROM line_clear ORDER BY id DESC LIMIT 50")
    return [_lc_json(r) for r in rows]


# ---------------------------------------------------------------- helpers

def _j(v):
    """asyncpg returns JSONB as text unless a codec is set."""
    return json.loads(v) if isinstance(v, str) else (v or {})


def _parse_at(at: str | None) -> datetime | None:
    if at is None:
        return None
    try:
        t = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, f"'at' must be ISO 8601, got {at!r}")
    if t.tzinfo is None:
        raise HTTPException(422, "'at' needs a timezone, e.g. 2026-04-27T14:00:00Z")
    return t


async def _require_run(conn, run_id: str):
    row = await conn.fetchrow("SELECT run_id, leo_enabled, sim_start FROM run WHERE run_id = $1", run_id)
    if row is None:
        raise HTTPException(404, f"no run {run_id!r}")
    return row


async def _busbar(conn, run_id: str, at: datetime | None) -> list[dict]:
    """Transformer loading per interval from the busbar rows: per phase,
    plus the worst phase and the three-phase mean. Dark intervals (no
    power-flow row) simply have no entry."""
    rows = await conn.fetch(
        """SELECT ts_end, phase::text AS phase, loading_pct FROM network_result
           WHERE run_id = $1 AND NOT is_forecast AND loading_pct IS NOT NULL AND loading_pct <> 'NaN'
             AND bus_id = (SELECT id FROM bus WHERE is_transformer LIMIT 1)
             AND ($2::timestamptz IS NULL OR ts_end <= $2)
           ORDER BY ts_end""", run_id, at)
    by_ts: dict = {}
    for r in rows:
        by_ts.setdefault(r["ts_end"], {})[r["phase"]] = float(r["loading_pct"])
    return [{"ts_end": ts, "by_phase": ph, "max_pct": max(ph.values()), "mean_pct": sum(ph.values()) / len(ph)}
            for ts, ph in sorted(by_ts.items())]


def _thermal(series: list[dict], ambient_c: float) -> dict:
    """Hot-spot temperature and ageing over the series (IEEE C57.91
    clause 7). k is the three-phase mean loading, since the winding
    temperature follows total kVA; hours above rating use the worst phase,
    since a single overloaded phase is what trips a fuse."""
    top_oil, hs_max, aging_h, over_h = 0.0, 0.0, 0.0, 0.0
    for p in series:
        top_oil, hs, faa = aging_step(top_oil, p["mean_pct"] / 100.0, ambient_c)
        hs_max, aging_h = max(hs_max, hs), aging_h + faa * 0.25
        if p["max_pct"] > 100.0:
            over_h += 0.25
    return {"hours_above_rating": round(over_h, 2), "hot_spot_max_c": round(hs_max, 1),
            "ageing_equivalent_hours": round(aging_h, 2)}


def _summary(series: list[dict], ambient_c: float) -> dict:
    return {"peak_loading_pct": round(max((p["max_pct"] for p in series), default=0.0), 1), **_thermal(series, ambient_c)}


# -------------------------------------------------------------- endpoints

@router.get("/api/discom/{run_id}/transformer")
async def transformer_health(run_id: str, at: str | None = None, baseline_run: str | None = None,
                             ambient_c: float | None = None) -> dict:
    """Loading per interval for this run against the same day without LEO
    (a run with leo_enabled = false and the same start, or `baseline_run`),
    hours above rating, peak, and hot-spot ageing. Ambient defaults to the
    day-ahead forecast's mean temperature, else 30 C."""
    t = _parse_at(at)
    async with db.pool().acquire() as conn:
        run = await _require_run(conn, run_id)
        kva = await conn.fetchval("SELECT transformer_kva FROM neighbourhood LIMIT 1")
        if baseline_run is None and run["leo_enabled"]:
            baseline_run = await conn.fetchval(
                "SELECT run_id FROM run WHERE NOT leo_enabled AND sim_start = $1 ORDER BY created_at DESC LIMIT 1", run["sim_start"])
        if ambient_c is None:
            src = explain.RUNS.get(run_id, {}).get("forecast_from", run_id)
            ambient_c = await conn.fetchval(
                "SELECT avg((inputs_as_of->>'temperature_c')::float) FROM forecast WHERE run_id = $1", src) or 30.0
        leo = await _busbar(conn, run_id, t)
        base = await _busbar(conn, baseline_run, t) if baseline_run else []
    base_by_ts = {p["ts_end"]: p for p in base}
    out = {
        "run_id": run_id, "baseline_run": baseline_run, "transformer_kva": kva, "ambient_c": round(float(ambient_c), 1),
        "as_of": t.isoformat() if t else None,
        "run": _summary(leo, ambient_c),
        "baseline": _summary(base, ambient_c) if base else None,
        "intervals": [{"ts_end": p["ts_end"].isoformat(), "loading_pct": round(p["max_pct"], 1),
                       "by_phase": {k: round(v, 1) for k, v in p["by_phase"].items()},
                       "baseline_loading_pct": round(base_by_ts[p["ts_end"]]["max_pct"], 1) if p["ts_end"] in base_by_ts else None}
                      for p in leo],
    }
    if base:
        r, b = out["run"], out["baseline"]
        out["avoided"] = {"hours_above_rating": round(b["hours_above_rating"] - r["hours_above_rating"], 2),
                          "peak_loading_pct": round(b["peak_loading_pct"] - r["peak_loading_pct"], 1),
                          "ageing_equivalent_hours": round(b["ageing_equivalent_hours"] - r["ageing_equivalent_hours"], 2)}
    return out


@router.get("/api/discom/{run_id}/tomorrow")
async def tomorrow(run_id: str) -> dict:
    """What the day-ahead forecast expects for this run's day, with
    reasons. Same data as the operator console's predicted events."""
    async with db.pool().acquire() as conn:
        await _require_run(conn, run_id)
        events = await explain.predicted_events(conn, run_id)
        kva = await conn.fetchval("SELECT transformer_kva FROM neighbourhood LIMIT 1")
    return {"run_id": run_id, "transformer_kva": kva, "events": events,
            "worst_severity": next((s for s in ("high", "medium", "low") if any(e.get("severity") == s for e in events)), "none")}


@router.get("/api/discom/{run_id}/reliability")
async def reliability(run_id: str) -> dict:
    """Outages in the run: when, why, how much of the network, critical
    premises kept on backup (premise-minutes), and the restoration order."""
    async with db.pool().acquire() as conn:
        run = await _require_run(conn, run_id)
        ev = await conn.fetch(
            """SELECT ts, kind::text AS kind, scope, source, payload FROM event
               WHERE run_id = $1 AND kind::text IN ('grid_loss','backup_start','restore','grid_return','backup_end',
                                                     'load_shedding_notice','island_start','island_end','island_blocked')
               ORDER BY ts, id""", run_id)
        crit = {r["id"]: r["critical_class"] for r in await conn.fetch(
            "SELECT id, critical_class::text AS critical_class FROM household WHERE is_critical")}
        meter = await conn.fetch(
            "SELECT household_id, count(*) AS n FROM premise_meter WHERE run_id = $1 AND backup_kwh > 0 GROUP BY 1", run_id)
    served_min = {r["household_id"]: r["n"] * 15 for r in meter}
    losses = [e for e in ev if e["kind"] == "grid_loss"]
    outages = []
    for i, loss in enumerate(losses):
        nxt = losses[i + 1]["ts"] if i + 1 < len(losses) else run["sim_start"] + timedelta(days=2)
        inside = [e for e in ev if loss["ts"] <= e["ts"] < nxt]
        back = next((e for e in inside if e["kind"] == "grid_return"), None)
        bstart = next((e for e in inside if e["kind"] == "backup_start"), None)
        pay = _j(loss["payload"])
        premises = _j(bstart["payload"]).get("premises", []) if bstart else []
        i_start = next((e for e in inside if e["kind"] == "island_start"), None)
        i_end = next((e for e in inside if e["kind"] == "island_end"), None)
        i_blocked = next((e for e in inside if e["kind"] == "island_blocked"), None)
        dur = round((back["ts"] - loss["ts"]).total_seconds() / 60) if back else None
        mins = lambda hid: min(served_min.get(hid, 0), dur) if dur is not None else served_min.get(hid, 0)  # noqa: E731
        outages.append({
            "start": loss["ts"].isoformat(), "end": back["ts"].isoformat() if back else None,
            "duration_min": dur,
            "cause": pay.get("cause"), "planned": pay.get("cause") == "load_shedding", "scope": loss["scope"],
            "detected_by": pay.get("detected_by", []),
            "premises_on_backup": len(premises),
            "critical_premises_on_backup": [{"household_id": p["household_id"], "class": crit[p["household_id"]],
                                             "minutes_served": mins(p["household_id"])}
                                            for p in premises if p["household_id"] in crit],
            "critical_premise_minutes_served": sum(mins(p["household_id"]) for p in premises if p["household_id"] in crit),
            "restoration": [{"ts": e["ts"].isoformat(), "batch": _j(e["payload"]).get("batch"),
                             "n_premises": len(_j(e["payload"]).get("household_ids", []))}
                            for e in inside if e["kind"] == "restore"],
            # Community islanding: every other home on an essential supply (smart meter held to cap_w)
            "essential_supply": None if not (i_start or i_blocked) else {
                "islanded": i_start is not None,
                "blocked_by_line_clear": i_blocked is not None,
                "homes": _j((i_start or i_blocked)["payload"]).get("homes"),
                "cap_w": _j(i_start["payload"]).get("cap_w") if i_start else None,
                # what each phase's homes were actually held to at the start (less than cap_w if the batteries were low)
                "limit_w_by_phase": _j(i_start["payload"]).get("limit_w_by_phase") if i_start else None,
                "start": i_start["ts"].isoformat() if i_start else None,
                "end": i_end["ts"].isoformat() if i_end else None,
                "end_reason": _j(i_end["payload"]).get("reason") if i_end else None,
                "customer_hours": _j(i_end["payload"]).get("customer_hours") if i_end else None,
                "energy_kwh": _j(i_end["payload"]).get("energy_kwh") if i_end else None,
            },
        })
    return {"run_id": run_id, "n_outages": len(outages),
            "customer_minutes_note": "premise-minutes are backup-metered 15-minute intervals with energy delivered, capped at the outage length",
            "notices": [{"ts": e["ts"].isoformat(), **_j(e["payload"])} for e in ev if e["kind"] == "load_shedding_notice"],
            "outages": outages}


async def _flex_rows(conn, run_id: str) -> list[dict]:
    kva = await conn.fetchval("SELECT transformer_kva FROM neighbourhood LIMIT 1")
    events = await conn.fetch(
        "SELECT id, phase::text AS phase, window_start, window_end, target_kw, v_paise_kwh FROM dr_event WHERE run_id = $1 ORDER BY window_start", run_id)
    run = await conn.fetchrow("SELECT sim_start FROM run WHERE run_id = $1", run_id)
    base_run = await conn.fetchval("SELECT run_id FROM run WHERE NOT leo_enabled AND sim_start = $1 LIMIT 1", run["sim_start"])
    out = []
    for e in events:
        hours = (e["window_end"] - e["window_start"]).total_seconds() / 3600
        o = await conn.fetchrow(
            """SELECT count(*) FILTER (WHERE NOT is_holdout AND sent_at IS NOT NULL) AS n_offered,
                      count(*) FILTER (WHERE is_holdout) AS n_holdout,
                      count(*) FILTER (WHERE replied AND NOT is_holdout) AS n_accepted,
                      coalesce(sum(verified_kwh) FILTER (WHERE replied AND NOT is_holdout), 0) AS verified_kwh
               FROM dr_offer WHERE run_id = $1 AND event_id = $2""", run_id, e["id"])
        # Holdout comparison: mean metered import per home in the window,
        # offered homes vs the randomly withheld ones (same phase, same time).
        m = await conn.fetchrow(
            """SELECT avg(w.kwh) FILTER (WHERE NOT o.is_holdout) AS offered_kwh, avg(w.kwh) FILTER (WHERE o.is_holdout) AS holdout_kwh
               FROM dr_offer o JOIN (SELECT household_id, sum(import_kwh) AS kwh FROM meter_interval
                                     WHERE run_id = $1 AND ts_end > $3 AND ts_end <= $4 GROUP BY 1) w USING (household_id)
               WHERE o.run_id = $1 AND o.event_id = $2""", run_id, e["id"], e["window_start"], e["window_end"])
        peak = None
        if base_run:
            a = {p["ts_end"]: p for p in await _busbar(conn, run_id, e["window_end"])}
            b = {p["ts_end"]: p for p in await _busbar(conn, base_run, e["window_end"])}
            inwin = [t for t in b if e["window_start"] < t <= e["window_end"] and t in a]
            if inwin:
                t_peak = max(inwin, key=lambda t: sum(b[t]["by_phase"].values()))
                f = kva / 300.0   # loading_pct is per phase against kva/3
                peak = {"ts_end": t_peak.isoformat(),
                        "baseline_kw": round(sum(b[t_peak]["by_phase"].values()) * f, 1),
                        "with_leo_kw": round(sum(a[t_peak]["by_phase"].values()) * f, 1)}
                peak["verified_reduction_kw"] = round(peak["baseline_kw"] - peak["with_leo_kw"], 1)
        n_off, n_hold = o["n_offered"], o["n_holdout"]
        out.append({
            "event_id": e["id"], "phase": e["phase"], "window_start": e["window_start"].isoformat(),
            "window_end": e["window_end"].isoformat(), "target_kw": e["target_kw"],
            "value_rs_per_kwh": e["v_paise_kwh"] / 100.0,
            "n_offered": n_off, "n_holdout": n_hold, "n_accepted": o["n_accepted"],
            "sms_verified_kwh": round(o["verified_kwh"], 3), "sms_verified_kw": round(o["verified_kwh"] / hours, 3),
            "holdout_comparison": {"offered_mean_kwh": m["offered_kwh"], "holdout_mean_kwh": m["holdout_kwh"],
                                   "note": "indicative: a few homes, one window; the contractual figure is the baseline method below"} if m and m["holdout_kwh"] is not None else None,
            "transformer_peak": peak,
        })
    return out


@router.get("/api/discom/{run_id}/flexibility")
async def flexibility(run_id: str, format: str = "json"):
    """DFPO report: per DR event, the verified reduction and how it was
    measured. `?format=csv` is the file for the verification agency."""
    async with db.pool().acquire() as conn:
        await _require_run(conn, run_id)
        rows = await _flex_rows(conn, run_id)
        auto = await conn.fetch(
            "SELECT ts, kind::text AS kind, payload FROM event WHERE run_id = $1 AND kind IN ('dr_auto_ac','dr_auto_shift') ORDER BY ts", run_id)
        battery = await conn.fetchval(
            "SELECT coalesce(sum(actual_kw) FILTER (WHERE actual_kw > 0), 0) * 0.25 FROM dispatch WHERE run_id = $1", run_id)
    if format == "csv":
        buf = io.StringIO()
        cols = ["event_id", "phase", "window_start", "window_end", "target_kw", "value_rs_per_kwh", "n_offered", "n_holdout",
                "n_accepted", "sms_verified_kwh", "sms_verified_kw", "peak_ts", "peak_baseline_kw", "peak_with_leo_kw", "peak_verified_reduction_kw"]
        w = csv.writer(buf)
        w.writerow(cols)
        for r in rows:
            p = r["transformer_peak"] or {}
            w.writerow([r[c] for c in cols[:11]] + [p.get("ts_end"), p.get("baseline_kw"), p.get("with_leo_kw"), p.get("verified_reduction_kw")])
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="dfpo_{run_id}.csv"'})
    if format != "json":
        raise HTTPException(422, "format must be json or csv")
    return {
        "run_id": run_id,
        "baseline_method": "Transformer reduction = busbar kW in the same run's no-LEO twin (same seed, same day) at the interval of the baseline's peak inside "
                           "the window. SMS reduction = per-household metered reduction against the household's own pre-event baseline. A holdout group "
                           "(random 10% never offered) gives an independent check.",
        "events": rows,
        "automated": [{"ts": a["ts"].isoformat(), "kind": a["kind"], **_j(a["payload"])} for a in auto],
        "battery_discharged_kwh": round(battery, 1),
    }


@router.get("/api/recommendations/{run_id}/export")
async def export_recommendations(run_id: str) -> list[dict]:
    """The action queue in contracts/schemas/recommendation.schema.json
    form, for the DISCOM's own systems."""
    rows = await recommendations_for_run(run_id)
    keys = ("rec_id", "dt_id", "phase", "window", "issue", "severity", "residual_gap_kw", "local_actions",
            "recommended_action", "evidence", "status")
    return [{k: r[k] for k in keys} for r in rows]
