"""cloud/ops.py — is the gateway alive? The one question nothing was asking.

The gateway writes a heartbeat row to the cloud every minute it can reach it (gateway/service.py: _send_heartbeat). This
raises an alarm when that stops and clears it when it resumes (cloud/scheduler.py runs it every second):

  * Silence is measured on the cloud database's own clock (when the row last arrived), in real seconds, in both real and
    simulated time: a heartbeat is a real-world sign of life, and a simulation running fast must not look like a dead box.
  * The cloud cannot tell a dead gateway, a gateway without power and a gateway whose internet link is down apart: all
    look the same from here. The alarm says so. If only the link is down, control carries on locally (docs/live_mode.md).
  * An alarm is raised and cleared once, shown in the operator console (GET /api/ops/alarms), and queued for the operator's
    own channel (LEO_OPS_WEBHOOK_URL) through the same durable queue as the DISCOM's.
"""

from __future__ import annotations

import json
import os
from datetime import datetime

import psycopg2.extras

from cloud import webhook

KIND = "gateway_silent"
SILENT_AFTER_S = float(os.environ.get("LEO_GATEWAY_SILENT_S", "180"))


def _alarm_body(event: str, alarm_id: int, subject: str, raised_at: datetime, detail: dict, cleared_at: datetime | None = None) -> dict:
    return {"event": event, "alarm": {"id": alarm_id, "kind": KIND, "subject": subject, "raised_at": raised_at.isoformat(),
                                      "cleared_at": cleared_at.isoformat() if cleared_at else None, "detail": detail}}


def check_gateways(conn, now: datetime) -> list[str]:
    """Raise an alarm for each gateway that has gone quiet, clear it for each that has come back. `now` is the time the
    system runs on (stamped on the alarm); the silence itself is measured on the database's clock. Commits."""
    did = []
    with conn.cursor() as cur:
        cur.execute("""SELECT gateway_id, ts, received_at, extract(epoch FROM now() - received_at), run_id, mode, rows_waiting, halted
                       FROM gateway_heartbeat""")
        beats = cur.fetchall()
        cur.execute("SELECT id, subject, raised_at, detail FROM ops_alarm WHERE kind = %s AND cleared_at IS NULL", (KIND,))
        open_alarms = {r[1]: r for r in cur.fetchall()}
    for gid, ts, received_at, silent_s, run_id, mode, waiting, halted in beats:
        is_open = gid in open_alarms
        if silent_s > SILENT_AFTER_S and not is_open:
            detail = {"silent_for_s": round(float(silent_s)), "last_heartbeat": ts.isoformat(), "last_run": run_id, "last_mode": mode,
                      "rows_waiting_then": waiting, "halted_then": halted,
                      "meaning": "no sign of life from the gateway: the gateway, its power or its internet link is down. "
                                 "If only the link is down, control continues locally and the data catches up when it returns."}
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO ops_alarm (kind, subject, raised_at, detail) VALUES (%s,%s,%s,%s)
                               ON CONFLICT DO NOTHING RETURNING id""", (KIND, gid, now, psycopg2.extras.Json(detail)))
                row = cur.fetchone()
                if row:
                    webhook.enqueue(cur, "ops", "alarm.raised", None, f"gateway:{gid}", f"alarm:{row[0]}:raised",
                                    _alarm_body("alarm.raised", row[0], gid, now, detail))
            conn.commit()
            if row:
                did.append(f"ALARM: gateway {gid} silent for {round(float(silent_s))} s")
        elif silent_s <= SILENT_AFTER_S and is_open:
            alarm_id, _, raised_at, detail = open_alarms[gid]
            with conn.cursor() as cur:
                cur.execute("UPDATE ops_alarm SET cleared_at = %s WHERE id = %s AND cleared_at IS NULL", (now, alarm_id))
                if cur.rowcount:
                    d = detail if isinstance(detail, dict) else json.loads(detail)
                    webhook.enqueue(cur, "ops", "alarm.cleared", None, f"gateway:{gid}", f"alarm:{alarm_id}:cleared",
                                    _alarm_body("alarm.cleared", alarm_id, gid, raised_at, d, cleared_at=now))
            conn.commit()
            did.append(f"alarm cleared: gateway {gid} is back")
    conn.rollback()
    return did
