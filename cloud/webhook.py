"""cloud/webhook.py — pushes recommendation changes to the DISCOM's own system (A5).

Set LEO_WEBHOOK_URL to turn it on (an email gateway, ticketing system or
chat hook). Unset, nothing is sent. Each delivery is a JSON POST:

    {"event": "recommendation.created" | "recommendation.status_changed",
     "run_id": ..., "sent_at": ..., "recommendation": {export-schema fields}}

If LEO_WEBHOOK_SECRET is set, the body is signed: header
X-LEO-Signature: sha256=<hex HMAC of the body>. Delivery is retried with
backoff and never blocks or fails the change that triggered it. Uses only
the standard library so the cloud image needs nothing new.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import threading
import time
import urllib.request
from datetime import datetime, timezone

log = logging.getLogger("leo.webhook")

EXPORT_KEYS = ("rec_id", "dt_id", "phase", "window", "issue", "severity", "residual_gap_kw",
               "local_actions", "recommended_action", "evidence", "status")


def export_shape(rec: dict) -> dict:
    return {k: rec[k] for k in EXPORT_KEYS}


def _body(event: str, run_id: str, rec: dict) -> bytes:
    return json.dumps({
        "event": event, "run_id": run_id,
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "recommendation": export_shape(rec),
    }, default=str).encode()


def deliver(url: str, body: bytes, secret: str | None = None, attempts: int = 4, backoff_s: float = 1.0) -> bool:
    """POST with retries; True if any attempt got a 2xx. Blocking."""
    headers = {"Content-Type": "application/json", "User-Agent": "leo-cloud"}
    if secret:
        headers["X-LEO-Signature"] = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=5) as resp:
                if 200 <= resp.status < 300:
                    return True
                log.warning("webhook %s answered %s", url, resp.status)
        except Exception as exc:  # network down, refused, 4xx/5xx, timeout
            log.warning("webhook attempt %d/%d to %s failed: %s", i + 1, attempts, url, exc)
        if i < attempts - 1:
            time.sleep(backoff_s * 2 ** i)
    log.error("webhook to %s gave up after %d attempts", url, attempts)
    return False


def notify(event: str, run_id: str, rec: dict, *, wait: bool = False) -> threading.Thread | None:
    """Fire-and-forget (own thread) unless wait=True. No-op without a URL."""
    url = os.environ.get("LEO_WEBHOOK_URL")
    if not url:
        return None
    body = _body(event, run_id, rec)
    secret = os.environ.get("LEO_WEBHOOK_SECRET")
    backoff = float(os.environ.get("LEO_WEBHOOK_BACKOFF_S", "1"))
    t = threading.Thread(target=deliver, args=(url, body, secret, 4, backoff), daemon=True)
    t.start()
    if wait:
        t.join()
    return t
