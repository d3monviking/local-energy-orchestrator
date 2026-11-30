"""cloud/webhook.py — pushing recommendations (and operator alarms) to an outside system, without losing one.

Set LEO_WEBHOOK_URL to push recommendation changes to the DISCOM's own system (an email gateway, a ticketing system,
a chat hook); LEO_OPS_WEBHOOK_URL for operator alarms. Unset, nothing is sent. Each message is a JSON POST:

    {"event": "recommendation.created" | "recommendation.updated" | "recommendation.status_changed",
     "run_id": ..., "recommendation": {export-schema fields}, "delivery_id": 41, "attempt": 3, "sent_at": ...}

How it is made reliable (the dashboard is always the source of truth; this is the push):

  * A message is a row in `webhook_delivery`, written in the SAME database transaction as the thing it announces
    (`enqueue`), so a crash between the two cannot lose it.
  * `deliver_due` (run by cloud/scheduler.py every second) sends due rows. A failure backs off 30 s, 1 min, 2 min ... up
    to 1 h between attempts and is kept trying for LEO_WEBHOOK_GIVE_UP_H hours (default 72); then it is marked failed, not
    deleted, and shows on the dashboard.
  * One message per subject is in flight at a time and in order: a later change to a recommendation is not sent while an
    earlier one is still waiting for its retry.
  * At-least-once: a send that succeeded but whose answer was lost is sent again. Every message carries a stable
    `Idempotency-Key` header (and `delivery_id`, which only grows) so the receiver can drop a repeat or an old one.
  * With LEO_WEBHOOK_SECRET set the body is signed: `X-LEO-Signature: sha256=<hex HMAC-SHA256 of the body>`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone

log = logging.getLogger("leo.webhook")

CHANNELS = {"discom": ("LEO_WEBHOOK_URL", "LEO_WEBHOOK_SECRET"), "ops": ("LEO_OPS_WEBHOOK_URL", "LEO_OPS_WEBHOOK_SECRET")}
EXPORT_KEYS = ("rec_id", "dt_id", "phase", "window", "issue", "severity", "residual_gap_kw",
               "local_actions", "recommended_action", "evidence", "status")
LEASE_S = 60               # a row being sent is not picked up again for this long (a crashed sender's rows come back)
SEND_TIMEOUT_S = 5
BACKOFF_BASE_S, BACKOFF_CAP_S = 30.0, 3600.0


def export_shape(rec: dict) -> dict:
    return {k: rec[k] for k in EXPORT_KEYS}


def recommendation_key(event: str, run_id: str, rec: dict) -> str:
    """Stable per logical message: the same change enqueued twice is one message."""
    tail = rec["status"] if event.endswith("status_changed") else (
        json.dumps([rec["window"], rec["severity"], rec["evidence"].get("basis"), rec["evidence"].get("last_seen")], sort_keys=True,
                   default=str) if event.endswith("updated") else "")
    return f"rec:{run_id}:{rec['rec_id']}:{event}:" + hashlib.sha1(tail.encode()).hexdigest()[:12]


def _target(channel: str) -> tuple[str | None, str | None]:
    url_env, secret_env = CHANNELS[channel]
    return os.environ.get(url_env), os.environ.get(secret_env)


def enqueue(cur, channel: str, event: str, run_id: str | None, subject: str, key: str, body: dict) -> bool:
    """Queue a message, inside the caller's transaction (psycopg2 cursor). False if the channel is not configured or the
    message was already queued."""
    url, _ = _target(channel)
    if not url:
        return False
    cur.execute("""INSERT INTO webhook_delivery (channel, idempotency_key, event, run_id, subject, url, body)
                   VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (idempotency_key) DO NOTHING""",
                (channel, key, event, run_id, subject, url, json.dumps(body, default=str)))
    return cur.rowcount > 0


async def enqueue_async(conn, channel: str, event: str, run_id: str | None, subject: str, key: str, body: dict) -> bool:
    """The same, for an asyncpg connection (inside its transaction)."""
    url, _ = _target(channel)
    if not url:
        return False
    out = await conn.execute(
        """INSERT INTO webhook_delivery (channel, idempotency_key, event, run_id, subject, url, body)
           VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb) ON CONFLICT (idempotency_key) DO NOTHING""",
        channel, key, event, run_id, subject, url, json.dumps(body, default=str))
    return out.endswith(" 1")


def enqueue_recommendation(cur, event: str, run_id: str, rec: dict) -> bool:
    return enqueue(cur, "discom", event, run_id, rec["rec_id"], recommendation_key(event, run_id, rec),
                   {"event": event, "run_id": run_id, "recommendation": export_shape(rec)})


async def enqueue_recommendation_async(conn, event: str, run_id: str, rec: dict) -> bool:
    return await enqueue_async(conn, "discom", event, run_id, rec["rec_id"], recommendation_key(event, run_id, rec),
                               {"event": event, "run_id": run_id, "recommendation": export_shape(rec)})


def _post(url: str, body: bytes, headers: dict) -> str | None:
    """None on success (any 2xx), else why not."""
    try:
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=SEND_TIMEOUT_S) as resp:
            return None if 200 <= resp.status < 300 else f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        return f"HTTP {exc.code}"
    except Exception as exc:                     # refused, timed out, DNS, TLS ...
        return f"{type(exc).__name__}: {exc}"[:300]


def deliver_due(conn, limit: int = 20, post=_post) -> dict:
    """Send what is due. Safe to run from more than one process: rows are leased while being sent."""
    give_up_h = float(os.environ.get("LEO_WEBHOOK_GIVE_UP_H", "72"))
    with conn.cursor() as cur:
        cur.execute("""WITH due AS (
                         SELECT w.id FROM webhook_delivery w
                         WHERE w.status = 'pending' AND w.next_attempt_at <= now()
                           AND NOT EXISTS (SELECT 1 FROM webhook_delivery o WHERE o.channel = w.channel AND o.subject = w.subject
                                           AND o.status = 'pending' AND o.id < w.id)
                         ORDER BY w.id LIMIT %s FOR UPDATE SKIP LOCKED)
                       UPDATE webhook_delivery w SET next_attempt_at = now() + make_interval(secs => %s)
                       FROM due WHERE w.id = due.id
                       RETURNING w.id, w.channel, w.url, w.body, w.idempotency_key, w.attempts""", (limit, LEASE_S))
        rows = cur.fetchall()
    conn.commit()
    out = {"delivered": 0, "retry": 0, "failed": 0}
    for id_, channel, url, body, key, attempts in rows:
        body = body if isinstance(body, dict) else json.loads(body)
        payload = json.dumps({**body, "delivery_id": id_, "attempt": attempts + 1,
                              "sent_at": datetime.now(timezone.utc).isoformat()}).encode()
        headers = {"Content-Type": "application/json", "User-Agent": "leo-cloud", "Idempotency-Key": key}
        secret = _target(channel)[1]
        if secret:
            headers["X-LEO-Signature"] = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        err = post(url, payload, headers)
        with conn.cursor() as cur:
            if err is None:
                cur.execute("""UPDATE webhook_delivery SET status = 'delivered', delivered_at = now(), attempts = attempts + 1,
                               last_error = NULL WHERE id = %s""", (id_,))
                out["delivered"] += 1
            else:
                cur.execute("""UPDATE webhook_delivery SET attempts = attempts + 1, last_error = %s,
                                 status = CASE WHEN now() - created_at > %s * interval '1 hour' THEN 'failed' ELSE 'pending' END,
                                 next_attempt_at = now() + make_interval(secs => LEAST(%s * power(2, attempts), %s))
                               WHERE id = %s RETURNING status""", (err, give_up_h, BACKOFF_BASE_S, BACKOFF_CAP_S, id_))
                if cur.fetchone()[0] == "failed":
                    out["failed"] += 1
                    log.error("giving up on webhook delivery %s to %s after %s: %s", id_, url, f"{give_up_h:.0f} h", err)
                else:
                    out["retry"] += 1
                    log.warning("webhook delivery %s to %s failed (will retry): %s", id_, url, err)
        conn.commit()
    return out


def status_of(conn, subjects: list[str], channel: str = "discom") -> dict[str, dict]:
    """The latest delivery per subject (a recommendation id), for the dashboard."""
    with conn.cursor() as cur:
        cur.execute("""SELECT DISTINCT ON (subject) subject, status, attempts, last_error, delivered_at, created_at
                       FROM webhook_delivery WHERE channel = %s AND subject = ANY(%s) ORDER BY subject, id DESC""",
                    (channel, subjects))
        return {r[0]: {"status": r[1], "attempts": r[2], "last_error": r[3], "delivered_at": r[4], "queued_at": r[5]}
                for r in cur.fetchall()}
