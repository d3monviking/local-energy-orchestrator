"""SMS replies (C-4): the SMS mock forwards a household's reply to the
cloud's /api/sms/inbound, which acts on it like a tap in the app.

Runs the real SMS mock and the real cloud API under uvicorn in background
threads, against a throwaway run in Postgres. Skips without a database (CI).
"""

import json
import os
import socket
import threading
import time

import pytest
import requests

from tests.conftest import drop_run, make_run

RUN = "zz_test_sms_inbound"
A, D = "HH-004", "HH-019"                     # A: SMS offer; D: automated AC event
EVT = "EVT-TEST-SMS"
OFFER_SENT = "2026-04-26T16:15:00+00:00"      # 21:45 IST the night before
WIN_START, WIN_END = "2026-04-27T12:15:00+00:00", "2026-04-27T14:15:00+00:00"


def _serve(app) -> str:
    import uvicorn
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            requests.get(base + "/health", timeout=0.2)
            break
        except requests.ConnectionError:
            time.sleep(0.05)
    return base


@pytest.fixture(scope="module")
def world(db):
    from cloud.alerts import dispatch_alerts
    from cloud.api import app as cloud_app
    from cloud.messaging import notify
    from mocks import sms_service

    api = _serve(cloud_app)
    mock = _serve(sms_service.app)
    sms_service.INBOUND_URL = f"{api}/api/sms/inbound"       # as docker-compose sets it
    old_sms_url = os.environ.get("SMS_URL")
    os.environ["SMS_URL"] = mock

    make_run(db, RUN, "tests/test_sms_inbound.py")
    with db.cursor() as cur:
        cur.execute("INSERT INTO event (run_id, ts, kind, scope, source, payload) VALUES (%s,%s,'dr_auto_ac','all','test',%s)",
                    (RUN, WIN_START, json.dumps({"ac_homes": [D], "ac_kw": 1, "ac_kwh": 2, "ac_payment_rs": 75})))
        cur.execute("""INSERT INTO dr_event (run_id, id, phase, window_start, window_end, target_kw, v_paise_kwh)
                       VALUES (%s,%s,'Y',%s,%s,5,800)""", (RUN, EVT, WIN_START, WIN_END))
        cur.execute("""INSERT INTO dr_offer (run_id, event_id, household_id, level, predicted_kwh, sent_at, channel, is_holdout)
                       VALUES (%s,%s,%s,50,1.0,%s,'sms',FALSE)""", (RUN, EVT, A, OFFER_SENT))
    db.commit()
    notify(db, RUN, [A], "dr_offer", {"start": WIN_START, "end": WIN_END, "per_household": {A: {"level_rs": 50}}},
           at=OFFER_SENT, dedupe_key=f"offer-{EVT}", sms_url=mock)
    dispatch_alerts(db, RUN)          # the AC event's SMS to D, 3 h ahead
    yield {"api": api, "mock": mock, "db": db}
    if old_sms_url is None:
        os.environ.pop("SMS_URL", None)
    else:
        os.environ["SMS_URL"] = old_sms_url
    sms_service.INBOUND_URL = None
    drop_run(db, RUN)


def _sms(db, household, kind):
    """(our message id, the mock's id) of the SMS sent to `household`."""
    with db.cursor() as cur:
        cur.execute("SELECT id, provider_id FROM message WHERE run_id = %s AND household_id = %s AND kind = %s "
                    "AND channel = 'sms'", (RUN, household, kind))
        row = cur.fetchone()
    assert row and row[1], "the SMS should have gone through the mock"
    return row[0], int(row[1])


def _offer_state(db):
    with db.cursor() as cur:
        cur.execute("SELECT response, replied FROM dr_offer WHERE run_id = %s AND event_id = %s AND household_id = %s",
                    (RUN, EVT, A))
        return cur.fetchone()


def test_inbound_checks_the_message(world):
    api = world["api"]
    msg_id, _ = _sms(world["db"], A, "dr_offer")
    assert requests.post(f"{api}/api/sms/inbound", json={"message_id": 99999999, "body": "YES"}).status_code == 404
    assert requests.post(f"{api}/api/sms/inbound", json={"message_id": msg_id, "from": D, "body": "YES"}).status_code == 404
    assert requests.post(f"{api}/api/sms/inbound", json={"body": "YES"}).status_code == 422


def test_late_reply_is_stored_not_applied(world):
    api, db = world["api"], world["db"]
    msg_id, _ = _sms(db, A, "dr_offer")
    r = requests.post(f"{api}/api/sms/inbound", json={"message_id": msg_id, "from": A, "body": "yes",
                                                        "received_at": "2026-04-27T12:30:00Z"})   # window started
    assert r.status_code == 200 and r.json()["action"] == "accept" and r.json()["applied"] is False
    assert _offer_state(db) == (None, False)


def test_yes_by_sms_accepts_the_offer(world):
    db = world["db"]
    _, provider_id = _sms(db, A, "dr_offer")
    r = requests.post(f"{world['mock']}/messages/{provider_id}/reply", json={"body": "YES", "at": "2026-04-26T17:00:00Z"})
    assert r.status_code == 200
    assert r.json()["forwarded"]["status"] == 200 and r.json()["forwarded"]["applied"] is True
    assert _offer_state(db) == ("accepted", True)
    offers = requests.get(f"{world['api']}/api/household/{A}/offers", params={"run_id": RUN}).json()
    assert next(o for o in offers if o["event_id"] == EVT)["status"] == "accepted"


def test_stop_by_sms_opts_out_of_the_ac_event(world):
    db = world["db"]
    _, provider_id = _sms(db, D, "dr_auto_ac")
    r = requests.post(f"{world['mock']}/messages/{provider_id}/reply", json={"body": "STOP", "at": "2026-04-27T12:30:00Z"})
    assert r.json()["forwarded"]["action"] == "override" and r.json()["forwarded"]["applied"] is True
    with db.cursor() as cur:
        cur.execute("SELECT channel FROM dr_override WHERE run_id = %s AND household_id = %s AND event_id = 'AUTO-AC'", (RUN, D))
        assert cur.fetchone() == ("sms",)


def test_other_text_is_only_stored(world):
    api, db = world["api"], world["db"]
    msg_id, _ = _sms(db, D, "dr_auto_ac")
    r = requests.post(f"{api}/api/sms/inbound", json={"message_id": msg_id, "body": "who is this?"})
    assert r.json() == {"action": None, "applied": False, "detail": None}
    with db.cursor() as cur:
        cur.execute("SELECT reply FROM message WHERE id = %s", (msg_id,))
        assert cur.fetchone() == ("who is this?",)
