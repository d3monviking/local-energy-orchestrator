"""cloud/escalation.py — telling the DISCOM what it needs to know, when it needs to know it.

Three things the DISCOM must hear, each from a different moment (run by cloud/scheduler.py; every function is safe to
repeat and leaves what it already said alone):

  predicted   when the operator approves tomorrow's plan: the day-ahead model was run again with the planned battery
              dispatch applied (gateway/forecast/run.py: residual_after_plan); any voltage still out of limits for an hour
              or more is a recommendation, raised hours ahead (evidence.basis = "predicted").
  outage      the moment the gateway records an unplanned grid loss (an `event` row from the sensors or the inverters):
              the scope-and-crew card, updated when power returns. A planned cut is the DISCOM's own and is not reported
              back to it (evidence.basis = "event").
  measured    what the far-end sensors actually read: an hour or more out of limits, whatever the battery was doing
              (evidence.basis = "measured"). If a predicted recommendation already covers it, that one is updated with the
              confirmation instead of a second card being raised.

A recommendation is stored and its push to the DISCOM's system is queued in the same transaction (cloud/webhook.py), so it
cannot be raised without being announced, and the announcement is retried until it lands. The dashboard is the source of
truth either way.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

import psycopg2.extras

from cloud import webhook
from cloud.recommendations import RecommendationDraft, STEP, outage_drafts, voltage_drafts, write_recommendations

log = logging.getLogger("leo.escalation")


def _row_as_dict(row: tuple) -> dict:
    rec_id, dt_id, phase, ws, we, issue, sev, gap, actions, action, evidence, status = row
    ev = evidence if isinstance(evidence, dict) else json.loads(evidence)
    return {"rec_id": rec_id, "dt_id": dt_id, "phase": phase, "window": [ws.isoformat(), we.isoformat()], "issue": issue,
            "severity": sev, "residual_gap_kw": gap, "local_actions": actions if isinstance(actions, list) else json.loads(actions),
            "recommended_action": action, "evidence": ev, "status": status}


_COLS = "rec_id, dt_id, phase::text, window_start, window_end, issue, severity::text, residual_gap_kw, local_actions, recommended_action, evidence, status::text"


def _existing(conn, run_id: str, draft: RecommendationDraft) -> tuple | None:
    """The recommendation this draft is a new picture of, if any."""
    with conn.cursor() as cur:
        if draft.issue == "outage":
            cur.execute(f"SELECT {_COLS} FROM recommendation WHERE run_id = %s AND issue = 'outage' AND evidence->>'outage_start' = %s",
                        (run_id, draft.evidence["outage_start"]))
        else:
            cur.execute(f"""SELECT {_COLS} FROM recommendation WHERE run_id = %s AND phase::text = %s AND issue = %s
                            AND window_start <= %s AND window_end >= %s ORDER BY rec_id LIMIT 1""",
                        (run_id, draft.phase, draft.issue, draft.window_end + STEP, draft.window_start - STEP))
        return cur.fetchone()


def upsert(conn, run_id: str, draft: RecommendationDraft, now: datetime) -> str:
    """Raise `draft`, or bring the recommendation it describes up to date. Returns "created", "updated" (the DISCOM was
    told) or "unchanged". Commits."""
    row = _existing(conn, run_id, draft)
    if row is None:
        write_recommendations(conn, [draft], run_id, raised_at=now)
        return "created"
    cur_rec = _row_as_dict(row)
    old_start, old_end = row[3], row[4]                      # as instants: comparing text would trip over time-zone spelling
    ev = dict(cur_rec["evidence"])
    new_ev = dict(draft.evidence)
    material = False
    if draft.issue == "outage":
        material = bool(ev.get("ongoing")) and not new_ev.get("ongoing")            # power is back: the card is complete
        ev.update({k: new_ev[k] for k in ("ongoing", "n_premises_on_backup", "backup_total_kw", "detected_by") if k in new_ev})
    elif ev.get("basis") == "predicted" and new_ev.get("basis") == "measured":
        if "confirmed_by_measurement" not in ev:
            ev["confirmed_by_measurement"] = {k: new_ev[k] for k in ("worst_voltage_v", "deviation_v", "hours_out_of_limits")}
            ev["confirmed_by_measurement"]["first_seen"] = draft.window_start.isoformat()
            material = True                                                          # the DISCOM learns the prediction came true
    else:
        ev.update({k: new_ev[k] for k in ("hours_out_of_limits", "worst_voltage_v", "deviation_v") if k in new_ev})
    severity = draft.severity if _rank(draft.severity) > _rank(cur_rec["severity"]) else cur_rec["severity"]
    material = material or severity != cur_rec["severity"]
    window_end = max(draft.window_end, old_end)
    window_start = min(draft.window_start, old_start)
    if not material and window_end == old_end and window_start == old_start and ev == cur_rec["evidence"]:
        return "unchanged"
    ev["last_seen"] = now.isoformat() if material else cur_rec["evidence"].get("last_seen", now.isoformat())
    with conn.cursor() as cur:
        cur.execute("""UPDATE recommendation SET window_start = %s, window_end = %s, severity = %s, evidence = %s, updated_at = %s
                       WHERE run_id = %s AND rec_id = %s""",
                    (window_start, window_end, severity, psycopg2.extras.Json(ev), now, run_id, cur_rec["rec_id"]))
        if material:        # a window creeping along while a problem continues is not news; a new fact is
            webhook.enqueue_recommendation(cur, "recommendation.updated", run_id, {
                **cur_rec, "window": [window_start.isoformat(), window_end.isoformat()], "severity": severity, "evidence": ev})
    conn.commit()
    return "updated" if material else "unchanged"


def _rank(sev: str) -> int:
    return {"low": 0, "medium": 1, "high": 2}[sev]


def site(conn) -> tuple[str, float, float]:
    with conn.cursor() as cur:
        cur.execute("SELECT dt_id, nominal_v_ln, v_limit_pct FROM neighbourhood ORDER BY id LIMIT 1")
        row = cur.fetchone()
    conn.rollback()
    if row is None:
        raise LookupError("no neighbourhood registered")
    return row[0], float(row[1]), float(row[2])


def escalate_outages(conn, run_id: str, now: datetime) -> list[tuple[str, str]]:
    """Unplanned outages in the run's events, raised the moment they are recorded and completed when power returns."""
    dt_id, _, _ = site(conn)
    out = []
    for d in outage_drafts(conn, run_id, dt_id, now=now):
        out.append((d.evidence["outage_start"], upsert(conn, run_id, d, now)))
    return out


def escalate_measured(conn, run_id: str, now: datetime) -> list[tuple[str, str]]:
    """An hour or more of far-end voltage out of limits, from the sensors' own readings."""
    dt_id, nominal, limit_pct = site(conn)
    lo, hi = nominal * (1 - limit_pct / 100), nominal * (1 + limit_pct / 100)
    with conn.cursor() as cur:
        cur.execute("""SELECT replace(sensor_id, 'SEN-FAREND-', ''), ts_end, voltage_v FROM sensor_reading
                       WHERE run_id = %s AND sensor_id LIKE 'SEN-FAREND-%%' AND supply_present AND voltage_v IS NOT NULL
                         AND (voltage_v < %s OR voltage_v > %s) ORDER BY 1, ts_end""", (run_id, lo, hi))
        rows = [(p, t, v, v) for p, t, v in cur.fetchall()]
    conn.rollback()
    out = []
    for d in voltage_drafts(conn, run_id, dt_id, nominal, rows, "measured", limit_pct):
        out.append((f"{d.phase}:{d.issue}", upsert(conn, run_id, d, now)))
    return out


def escalate_predicted(conn, run_id: str, now: datetime) -> list[tuple[str, str]]:
    """Once, when the plan is fully approved: what the plan leaves out of limits, raised hours ahead."""
    with conn.cursor() as cur:
        cur.execute("SELECT predicted_escalated_at FROM run WHERE run_id = %s", (run_id,))
        row = cur.fetchone()
        if row is None or row[0] is not None:
            conn.rollback()
            return []
        cur.execute("SELECT count(*), count(*) FILTER (WHERE approved_at IS NULL) FROM plan WHERE run_id = %s", (run_id,))
        total, unapproved = cur.fetchone()
        if total == 0 or unapproved:
            conn.rollback()
            return []
        cur.execute("SELECT count(*) FROM plan_residual WHERE run_id = %s", (run_id,))
        have = cur.fetchone()[0]
        cur.execute("""SELECT phase::text, ts_end, min_v, max_v FROM plan_residual WHERE run_id = %s AND violation
                       ORDER BY phase, ts_end""", (run_id,))
        rows = cur.fetchall()
        cur.execute("SELECT min(approved_by), min(approved_at) FROM plan WHERE run_id = %s", (run_id,))
        approved_by, approved_at = cur.fetchone()
    conn.rollback()
    if not have:
        return []                       # planned before residuals were kept: nothing to say, and nothing to wait for
    dt_id, nominal, limit_pct = site(conn)
    out = []
    for d in voltage_drafts(conn, run_id, dt_id, nominal, rows, "predicted", limit_pct):
        d.evidence.update({"after": "the planned battery dispatch", "dr_not_counted": True,
                           "plan_approved_by": approved_by, "plan_approved_at": approved_at.isoformat() if approved_at else None})
        out.append((f"{d.phase}:{d.issue}", upsert(conn, run_id, d, now)))
    with conn.cursor() as cur:
        cur.execute("UPDATE run SET predicted_escalated_at = %s WHERE run_id = %s", (now, run_id))
    conn.commit()
    return out

