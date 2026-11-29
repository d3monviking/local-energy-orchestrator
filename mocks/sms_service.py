"""mocks/sms_service.py — FastAPI mock messaging service. Owner B.

Real interface preserved: a REST send endpoint, a delivery log, and
inbound replies. In deployment this becomes an SMS/IVR gateway; nothing
upstream (DR engine, outage alerts) needs to change to swap it in.

Replies (POST /messages/{id}/reply) are forwarded to INBOUND_URL when it
is set (the cloud's /api/sms/inbound), the way a real gateway calls a
webhook, with our message id from the send's meta. The forwarding result
is kept on the message as `forwarded`.
"""

from __future__ import annotations

import itertools
import json
import os
import urllib.error
import urllib.request
from datetime import datetime
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

try:
    from sim.clock_client import sim_now
except ImportError:  # pragma: no cover - allows running standalone
    def sim_now() -> datetime:
        return datetime.utcnow()

app = FastAPI(title="leo-mock-sms")

_id_counter = itertools.count(1)
_messages: dict[int, dict] = {}


class SendRequest(BaseModel):
    to: str  # household_id
    channel: Literal["sms", "ivr", "email"] = "sms"
    body: str
    meta: dict = {}
    # Simulated sending time (cloud/messaging.notify passes it). Without it
    # the mock stamps its own clock, which during a recording is not the
    # simulated moment the message went out.
    sent_at: datetime | None = None


class ReplyRequest(BaseModel):
    body: str
    # Simulated time of the reply (as `sent_at` on send). Without it the
    # mock stamps its own clock.
    at: datetime | None = None


INBOUND_URL = os.environ.get("INBOUND_URL")


def _forward(record: dict) -> dict:
    """Pass a reply on to the cloud. Never raises: the reply is already
    stored here, and the result is recorded for whoever looks."""
    payload = {"message_id": record["meta"].get("message_id"), "provider_id": record["id"],
               "from": record["to"], "body": record["reply"], "received_at": record["replied_at"]}
    req = urllib.request.Request(INBOUND_URL, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return {"status": r.status, **json.loads(r.read() or b"{}")}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "detail": e.read().decode(errors="replace")[:300]}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"status": None, "detail": str(e)[:300]}


@app.post("/send")
def send(req: SendRequest) -> dict:
    msg_id = next(_id_counter)
    record = {
        "id": msg_id,
        "to": req.to,
        "channel": req.channel,
        "body": req.body,
        "meta": req.meta,
        "sent_at": (req.sent_at or sim_now()).isoformat(),
        "delivered": True,
        "reply": None,
        "replied_at": None,
    }
    _messages[msg_id] = record
    return record


@app.get("/messages")
def list_messages(to: str | None = None) -> list[dict]:
    values = list(_messages.values())
    if to is not None:
        values = [m for m in values if m["to"] == to]
    return values


@app.get("/messages/{msg_id}")
def get_message(msg_id: int) -> dict:
    if msg_id not in _messages:
        raise HTTPException(404, "message not found")
    return _messages[msg_id]


@app.post("/messages/{msg_id}/reply")
def reply(msg_id: int, req: ReplyRequest) -> dict:
    if msg_id not in _messages:
        raise HTTPException(404, "message not found")
    record = _messages[msg_id]
    record["reply"] = req.body
    record["replied_at"] = (req.at or sim_now()).isoformat()
    if INBOUND_URL and record["meta"].get("message_id") is not None:
        record["forwarded"] = _forward(record)
    return record


@app.post("/_reset")
def reset() -> dict:
    """Dev-only: clear the log between recorded runs."""
    _messages.clear()
    return {"status": "cleared"}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
