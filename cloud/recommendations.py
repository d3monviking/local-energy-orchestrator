"""cloud/recommendations.py — residual gaps and outages to structured,
evidence-backed DISCOM recommendations. Owner B. Build Specification
v1.0 §4.4, System Architecture v3.0 §13 (C13).

Reads what LEO's own closed loop (sim/loop.py) already recorded —
network_result for what the battery+DR plan did and didn't close,
event/premise_meter for an outage's scope and who's on backup — and
turns anything LEO cannot resolve locally into the fixed vocabulary
contracts/schemas/recommendation.schema.json defines. Generates nothing
from live computation: every recommendation here is evidenced by rows a
recorded run already wrote.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import psycopg2.extras

from cloud import webhook

# Table from System Architecture v3.0 §13 (C13).
ACTION_BY_ISSUE = {
    "forecast_overload": "rebalance_phase_load",
    "forecast_undervoltage": "tap_change_raise",  # §13: "Evening undervoltage -> raise tap"
    "forecast_overvoltage": "review_inverter_voltage_settings",
    "recurring_phase_imbalance": "rebalance_phase_load",
    "transformer_near_rating": "upgrade_planning",
    "outage": "flisr_scope",
    "dt_energy_loss": "loss_inspection",      # cloud/energy_audit.py
}

# A phase violating more than this share of a day's intervals, even
# after the battery+DR plan ran, is "recurring" rather than a one-off —
# the threshold that turns a residual gap into a DISCOM-facing
# recommendation rather than something LEO just quietly absorbed less of.
RESIDUAL_MIN_INTERVALS = 4  # an hour or more out of limits with LEO running
V_LIMIT_PCT = 6.0  # neighbourhood.v_limit_pct


@dataclass
class RecommendationDraft:
    rec_id: str
    dt_id: str
    phase: str | None
    window_start: datetime
    window_end: datetime
    issue: str
    severity: str
    residual_gap_kw: float | None
    local_actions: list[str]
    recommended_action: str
    evidence: dict


def _next_rec_id(conn, window_start: datetime) -> str:
    cur = conn.cursor()
    date_str = window_start.strftime("%Y-%m-%d")
    cur.execute("SELECT count(*) FROM recommendation WHERE rec_id LIKE %s", (f"R-{date_str}-%",))
    n = cur.fetchone()[0]
    cur.close()
    return f"R-{date_str}-{n + 1:03d}"


STEP = timedelta(minutes=15)


def episodes(times: list[datetime], min_len: int = RESIDUAL_MIN_INTERVALS, max_gap_steps: int = 2) -> list[list[datetime]]:
    """Runs of interval times that belong together, each at least `min_len` long. A missing interval or two inside a run
    (a lost sensor message) does not split it; a longer silence does. Replaces one window per day per phase: a morning
    problem and an evening problem are two recommendations, not one that spans the day."""
    out: list[list[datetime]] = []
    for t in sorted(times):
        if out and t - out[-1][-1] <= STEP * max_gap_steps:
            out[-1].append(t)
        else:
            out.append([t])
    return [e for e in out if len(e) >= min_len]


def voltage_drafts(conn, run_id: str, dt_id: str, nominal_v_ln: float, rows: list[tuple], basis: str,
                   v_limit_pct: float = V_LIMIT_PCT) -> list[RecommendationDraft]:
    """Sustained voltage that the battery and DR could not close, as DISCOM recommendations.

    `rows` are (phase, ts_end, lowest_v, highest_v) for the intervals with a bus out of limits. `basis` says where the
    picture comes from: "measured" (what the sensors or the world recorded) or "predicted" (the day-ahead model with the
    planned battery dispatch applied). One recommendation per phase, direction and episode of at least an hour: a sag
    needs a tap raised, a swell a tap lowered, and the two are different cards."""
    floor = nominal_v_ln * (1 - v_limit_pct / 100)
    ceiling = nominal_v_ln * (1 + v_limit_pct / 100)
    drafts: list[RecommendationDraft] = []
    seq = 0
    for phase in ("R", "Y", "B"):
        for issue, test, worst_of in (
            ("forecast_undervoltage", lambda r: r[2] < floor, lambda rs: min(r[2] for r in rs)),
            ("forecast_overvoltage", lambda r: r[3] > ceiling, lambda rs: max(r[3] for r in rs)),
        ):
            hits = {r[1]: r for r in rows if r[0] == phase and test(r)}
            for ep in episodes(list(hits)):
                rs = [hits[t] for t in ep]
                worst = worst_of(rs)
                gap_v = abs(worst - nominal_v_ln)
                severity = "high" if gap_v > 25 else ("medium" if gap_v > 18 else "low")
                base = _next_rec_id(conn, ep[0])
                rec_id = f"{base[:-3]}{int(base[-3:]) + seq:03d}"
                seq += 1
                drafts.append(RecommendationDraft(
                    rec_id=rec_id, dt_id=dt_id, phase=phase, window_start=ep[0] - STEP, window_end=ep[-1],
                    issue=issue, severity=severity, residual_gap_kw=None,
                    local_actions=["battery_dispatch", "dr_offers", "live_voltage_rule"],
                    recommended_action=ACTION_BY_ISSUE[issue],
                    evidence={"basis": basis, "hours_out_of_limits": len(ep) / 4, "worst_voltage_v": round(worst, 1),
                              "deviation_v": round(gap_v, 1), "nominal_v_ln": nominal_v_ln, "run_id": run_id},
                ))
    return drafts


def recommend_residual_violations(conn, run_id: str, dt_id: str, nominal_v_ln: float) -> list[RecommendationDraft]:
    """A phase still out of limits for an hour or more in the LEO-on run has a gap the battery+DR plan couldn't close
    locally: the "residual goes to the recommendation engine" step (§14 escalation). Reads the recorded per-bus voltages
    (the simulated world's power flow); the live check on what the sensors measured is cloud/escalation.py.

    Measured in TIME (intervals where any bus on the phase is out of limits), not as a share of bus x interval readings:
    the latter dilutes a 5-hour evening sag on the far end of a phase into a small percentage because the near-end buses
    stay fine, and stopped escalating real problems once violations became evening-only."""
    cur = conn.cursor()
    cur.execute(
        """SELECT phase::text, ts_end, min(voltage_v) AS min_v, max(voltage_v) AS max_v
           FROM network_result WHERE run_id = %s AND NOT is_forecast
           GROUP BY phase, ts_end HAVING bool_or(violation) ORDER BY phase, ts_end""",
        (run_id,),
    )
    rows = cur.fetchall()
    cur.close()
    return voltage_drafts(conn, run_id, dt_id, nominal_v_ln, rows, "measured")


def outage_drafts(conn, run_id: str, dt_id: str, now: datetime | None = None) -> list[RecommendationDraft]:
    """The DISCOM's scope-and-crew-dispatch card (Build Spec v1.0 §7.6: "RE->>DIS: action card, dashboard + SMS/email")
    for every unplanned outage in the run's events. An outage still going has `ongoing` in its evidence and its window
    runs to `now`. A planned cut (load shedding) is the DISCOM's own doing and is not escalated back to it."""
    cur = conn.cursor()
    cur.execute(
        "SELECT ts, kind, scope, payload FROM event WHERE run_id = %s AND kind IN ('grid_loss','grid_return','backup_start') ORDER BY ts",
        (run_id,),
    )
    rows = cur.fetchall()
    if not rows:
        cur.close()
        return []
    cur.execute(
        """SELECT h.id, h.critical_class FROM household h JOIN premise_backup pb ON pb.household_id = h.id""")
    critical_premises = [{"household_id": r[0], "critical_class": r[1]} for r in cur.fetchall()]
    cur.close()

    drafts, seq = [], 0
    for loss in (r for r in rows if r[1] == "grid_loss"):
        payload = loss[3] if isinstance(loss[3], dict) else (json.loads(loss[3]) if loss[3] else {})
        if payload.get("cause") == "load_shedding":
            continue
        back = next((r for r in rows if r[1] == "grid_return" and r[0] > loss[0]), None)
        end = back[0] if back else None
        backup = next((r for r in rows if r[1] == "backup_start" and r[0] >= loss[0] and (end is None or r[0] <= end)), None)
        bp = (backup[3] if isinstance(backup[3], dict) else json.loads(backup[3])) if backup and backup[3] else {}
        start = loss[0] if loss[0].tzinfo else loss[0].replace(tzinfo=timezone.utc)
        base = _next_rec_id(conn, start)
        rec_id = f"{base[:-3]}{int(base[-3:]) + seq:03d}"
        seq += 1
        drafts.append(RecommendationDraft(
            rec_id=rec_id, dt_id=dt_id, phase=None, window_start=loss[0],
            window_end=end if end else max(now or loss[0], loss[0]),
            issue="outage", severity="high", residual_gap_kw=None,
            local_actions=["backup_circuit_energised"], recommended_action=ACTION_BY_ISSUE["outage"],
            evidence={
                "basis": "event", "outage_start": loss[0].isoformat(), "ongoing": end is None,
                "scope": loss[2], "cause": payload.get("cause"), "detected_by": payload.get("detected_by", []),
                "n_premises_on_backup": bp.get("n_premises", 0), "backup_total_kw": bp.get("total_kw", 0),
                "critical_premises": critical_premises, "run_id": run_id,
            },
        ))
    return drafts


def recommend_outage_scope(conn, run_id: str, dt_id: str) -> list[RecommendationDraft]:
    return outage_drafts(conn, run_id, dt_id)


def draft_as_dict(d: RecommendationDraft, status: str = "open") -> dict:
    """A recommendation in the contract's shape (contracts/schemas/recommendation.schema.json)."""
    return {"rec_id": d.rec_id, "dt_id": d.dt_id, "phase": d.phase,
            "window": [d.window_start.isoformat(), d.window_end.isoformat()], "issue": d.issue,
            "severity": d.severity, "residual_gap_kw": d.residual_gap_kw, "local_actions": d.local_actions,
            "recommended_action": d.recommended_action, "evidence": d.evidence, "status": status}


def write_recommendations(conn, drafts: list[RecommendationDraft], run_id: str, raised_at: datetime | None = None) -> int:
    """Store new recommendations (`raised_at`: when LEO raised them, in the clock the system runs on; the recording
    script leaves it empty). Each is queued for the DISCOM's webhook in the same transaction, so it cannot be stored
    without being announced, nor announced without being stored."""
    cur = conn.cursor()
    n = 0
    for d in drafts:
        cur.execute(
            """INSERT INTO recommendation (run_id, rec_id, dt_id, phase, window_start, window_end,
                   issue, severity, residual_gap_kw, local_actions, recommended_action, evidence, status, raised_at, updated_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'open',%s,%s)
               ON CONFLICT (run_id, rec_id) DO NOTHING""",
            (run_id, d.rec_id, d.dt_id, d.phase, d.window_start, d.window_end, d.issue, d.severity,
             d.residual_gap_kw, psycopg2.extras.Json(d.local_actions), d.recommended_action,
             psycopg2.extras.Json(d.evidence), raised_at, raised_at),
        )
        if cur.rowcount:
            n += 1
            webhook.enqueue_recommendation(cur, "recommendation.created", run_id, draft_as_dict(d))
    conn.commit()
    cur.close()
    return n


if __name__ == "__main__":
    import os
    import psycopg2

    conn = psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"), port=int(os.environ.get("POSTGRES_PORT", "5432")),
        user=os.environ.get("POSTGRES_USER", "leo"), password=os.environ.get("POSTGRES_PASSWORD", "leo"),
        dbname=os.environ.get("POSTGRES_DB", "leo"),
    )
    dt_id = "DT-0417"
    _cur = conn.cursor()
    _cur.execute("SELECT nominal_v_ln FROM neighbourhood WHERE dt_id = %s", (dt_id,))
    nominal_v_ln = float(_cur.fetchone()[0])  # 250 in this scenario; a hardcoded 230 mislabelled undervoltage as overvoltage
    _cur.close()

    for run_id in ("normal", "outage", "load_shedding", "surplus", "price_day", "night_charge"):
        cur = conn.cursor()
        cur.execute("DELETE FROM recommendation WHERE run_id = %s", (run_id,))
        conn.commit()
        cur.close()

    cur = conn.cursor()
    cur.execute("SELECT run_id FROM run")
    existing = {r[0] for r in cur.fetchall()}
    cur.close()

    for run_id in ("normal", "surplus", "price_day", "night_charge"):
        if run_id not in existing:
            continue
        residual = recommend_residual_violations(conn, run_id, dt_id, nominal_v_ln)
        print(f"residual-violation recommendations from {run_id!r}: {len(residual)}")
        for d in residual:
            print(f"  {d.rec_id}: phase {d.phase}, {d.issue}, severity={d.severity}, action={d.recommended_action}")
        write_recommendations(conn, residual, run_id)

    for run_id in ("outage", "load_shedding"):
        if run_id not in existing:
            continue
        outage_recs = recommend_outage_scope(conn, run_id, dt_id)
        print(f"outage recommendations from {run_id!r}: {len(outage_recs)}")
        write_recommendations(conn, outage_recs, run_id)

    # The month of busbar CT readings and bills before the peak day (sim/loop.py record_history): LEO's phase-imbalance
    # escalation and the DT energy audit, as their scheduled jobs would have run them the morning of the peak day. The
    # cards go with the peak day's run, so the DISCOM console shows them there.
    if "history" in existing and "normal" in existing:
        from cloud import energy_audit, imbalance
        cur = conn.cursor()
        cur.execute("SELECT sim_start FROM run WHERE run_id = 'normal'")
        morning = cur.fetchone()[0]
        cur.execute("DELETE FROM energy_audit WHERE period_end <= %s", (morning.date(),))   # recomputed below
        conn.commit()
        cur.close()
        for name, fn in (("phase imbalance", imbalance.escalate_imbalance), ("energy audit", energy_audit.audit_pending)):
            for what, outcome in fn(conn, "normal", morning):
                print(f"{name}: {what} -> {outcome}")

    conn.close()
