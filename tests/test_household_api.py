"""The household API (contracts/api_household.md, C-3), end to end.

Runs the real FastAPI app with uvicorn in a background thread against a
throwaway run in Postgres, and calls it over HTTP like the app does.
Skips without a database (CI).
"""

import json
import socket
import threading
import time

import pytest
import requests

from tests.conftest import drop_run, make_run

RUN = "zz_test_household"
A, B, C = "HH-004", "HH-007", "HH-010"      # phase Y; A offered + AC event, B holdout, C pump home
P = "HH-014"                                  # a backup premise
EVT = "EVT-TEST-Y"
OFFER_SENT = "2026-04-26T16:15:00+00:00"      # 21:45 IST the night before
WIN_START, WIN_END = "2026-04-27T12:15:00+00:00", "2026-04-27T14:15:00+00:00"
CUT, BACK = "2026-04-27T14:10:00+00:00", "2026-04-27T15:40:00+00:00"


@pytest.fixture(scope="module")
def world(db):
    from cloud.alerts import dispatch_alerts
    make_run(db, RUN, "tests/test_household_api.py")
    with db.cursor() as cur:
        def event(ts, kind, scope, payload):
            cur.execute("INSERT INTO event (run_id, ts, kind, scope, source, payload) VALUES (%s,%s,%s,%s,'test',%s)",
                        (RUN, ts, kind, scope, json.dumps(payload)))
        event("2026-04-26T18:00:00+00:00", "dr_auto_shift", "all", {"pump_homes": [C], "pump_slot_ist": 10.75, "pump_kwh": 0.75})
        event(WIN_START, "dr_auto_ac", "all", {"ac_homes": [A], "ac_kw": 1, "ac_kwh": 2, "ac_payment_rs": 75})
        event(CUT, "grid_loss", "upstream", {"cause": "fault", "expected_end": BACK})
        event(CUT, "backup_start", "upstream", {"premises": [{"household_id": P, "allocated_kw": 1.5}]})
        event(BACK, "grid_return", "upstream", {})
        event("2026-04-27T15:43:00+00:00", "restore", "upstream", {"batch": 0, "household_ids": [P]})
        cur.execute("""INSERT INTO dr_event (run_id, id, phase, window_start, window_end, target_kw, v_paise_kwh)
                       VALUES (%s,%s,'Y',%s,%s,5,800)""", (RUN, EVT, WIN_START, WIN_END))
        cur.execute("""INSERT INTO dr_offer (run_id, event_id, household_id, level, predicted_kwh, sent_at, channel, is_holdout)
                       VALUES (%s,%s,%s,50,1.0,%s,'sms',FALSE), (%s,%s,%s,0,1.0,NULL,NULL,TRUE)""",
                    (RUN, EVT, A, OFFER_SENT, RUN, EVT, B))
        cur.execute("""INSERT INTO ledger (run_id, household_id, date, entry_type, amount_paise, linked_event_id,
                                           period_budget_paise, payout_scaling_factor, running_balance_paise)
                       VALUES (%s,%s,'2026-04-27','dr_incentive',7500,'AUTO-AC',0,1,7500),
                              (%s,%s,'2026-04-27','absorption_payment',0,NULL,0,1,7500)""", (RUN, A, RUN, A))
        cur.execute("DELETE FROM enrolment WHERE household_id = %s", (A,))
    db.commit()
    dispatch_alerts(db, RUN)     # SMS goes to SMS_URL; failures are recorded, app rows still land
    yield db
    with db.cursor() as cur:
        cur.execute("DELETE FROM enrolment WHERE household_id = %s", (A,))
    db.commit()
    drop_run(db, RUN)


@pytest.fixture(scope="module")
def api(world):
    import uvicorn

    from cloud.api import app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            requests.get(base + "/health", timeout=0.2)
            break
        except requests.ConnectionError:
            time.sleep(0.05)
    yield base + "/api"
    server.should_exit = True
    thread.join(5)          # the app's DB pool is global: let it close before the next module's app opens one


def get(api, path, at=None, lang=None, **params):
    params = {"run_id": RUN, **params}
    if at:
        params["at"] = at
    r = requests.get(f"{api}{path}", params=params, headers={"Accept-Language": lang} if lang else {})
    assert r.status_code == 200, r.text
    return r.json()


def post(api, path, at=None, json_body=None, **params):
    params = {"run_id": RUN, **params}
    if at:
        params["at"] = at
    return requests.post(f"{api}{path}", params=params, json=json_body)


def test_home_follows_the_day(api):
    assert get(api, f"/household/{A}/home", "2026-04-27T04:30:00Z")["grid"] == "on"
    out = get(api, f"/household/{A}/home", "2026-04-27T14:30:00Z")
    assert out["grid"] == "outage" and out["outage"]["planned"] is False and out["backup"] is None
    prem = get(api, f"/household/{P}/home", "2026-04-27T15:41:00Z")          # grid back, premise not yet restored
    assert prem["grid"] == "backup" and prem["outage"] is None and prem["backup"]["limit_kw"] == 1.5
    assert prem["next_action"]["kind"] == "backup_limit"
    assert get(api, f"/household/{P}/home", "2026-04-27T15:44:00Z")["grid"] == "on"


def test_alerts_respect_time_and_language(api):
    before = get(api, f"/household/{A}/alerts", "2026-04-26T12:00:00Z")
    assert before == []                                                       # nothing sent yet
    feed = get(api, f"/household/{A}/alerts", lang="en")
    assert [a["sent_at"] for a in feed] == sorted((a["sent_at"] for a in feed), reverse=True)
    kinds = {a["kind"] for a in feed}
    assert {"dr_offer", "dr_auto_ac", "grid_loss", "grid_return"} <= kinds
    assert all(a["body"].startswith("LEO: ") and a["lang"] == "en" for a in feed)
    offer = next(a for a in feed if a["kind"] == "dr_offer")
    assert {"action": "accept", "event_id": EVT} in offer["actions"]
    r = post(api, f"/household/{A}/alerts/{offer['id']}/read", at="2026-04-26T17:00:00Z")
    assert r.status_code == 200
    assert next(a for a in get(api, f"/household/{A}/alerts") if a["id"] == offer["id"])["read"] is True
    assert get(api, f"/household/{P}/alerts", lang="en")[-1]["kind"] != "grid_loss"   # premises hear backup_start


def test_offer_reply_rules(api):
    offers = get(api, f"/household/{A}/offers", "2026-04-26T17:00:00Z")
    sms = next(o for o in offers if o["kind"] == "sms_offer")
    assert sms["status"] == "open" and sms["level_rs"] == 50
    assert get(api, f"/household/{A}/offers", "2026-04-27T13:00:00Z")[0]["status"] in ("expired", "active")
    assert post(api, f"/household/{B}/offers/{EVT}/reply", json_body={"accept": True}).status_code == 404    # holdout
    assert post(api, f"/household/{A}/offers/{EVT}/reply", at="2026-04-27T12:30:00Z",
                json_body={"accept": True}).status_code == 409                                                # too late
    assert post(api, f"/household/{A}/offers/{EVT}/reply", json_body={"yes": 1}).status_code == 422
    r = post(api, f"/household/{A}/offers/{EVT}/reply", at="2026-04-26T17:00:00Z", json_body={"accept": True})
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert post(api, f"/household/{A}/offers/{EVT}/reply", at="2026-04-26T17:05:00Z",
                json_body={"accept": False}).status_code == 409                                               # once only
    assert get(api, f"/household/{A}/offers", "2026-04-26T16:30:00Z")[0]["status"] == "open"   # before the reply
    assert get(api, f"/household/{B}/offers") == []                                          # holdout sees no offer


def test_override_stops_payment_without_penalty(api, world):
    assert get(api, f"/household/{A}/earnings")["by_programme"]["ac_event"] == 7500
    assert get(api, f"/household/{A}/earnings", "2026-04-27T16:00:00Z")["total_paise"] == 0       # before settlement
    assert post(api, f"/household/{A}/events/AUTO-PUMP/override").status_code == 404              # not in that event
    assert post(api, f"/household/{A}/events/AUTO-AC/override", at="2026-04-27T15:00:00Z").status_code == 409  # over
    r = post(api, f"/household/{A}/events/AUTO-AC/override", at="2026-04-27T12:45:00Z")
    assert r.status_code == 200 and r.json()["status"] == "overridden" and r.json()["can_override"] is False
    assert post(api, f"/household/{A}/events/AUTO-AC/override", at="2026-04-27T12:50:00Z").status_code == 200  # idempotent
    earn = get(api, f"/household/{A}/earnings")
    assert earn["by_programme"]["ac_event"] == 0 and earn["total_paise"] == 0 and "backup_fees_paise" not in earn

    from datetime import date

    from cloud.settlement.run_settlement import settle_automated_dr
    rows, paise, _ = settle_automated_dr(world, RUN, date(2026, 4, 27))
    assert A not in set(rows.get("household_id", [])) and C in set(rows["household_id"])        # pump home still paid


def test_usage_waits_for_meter_data(api):
    out = get(api, f"/household/{A}/usage")
    assert out["date"] is None and out["intervals"] == []


def test_consent_and_enrolment(api):
    consent = get(api, f"/household/{A}/consent")
    assert {c["purpose"] for c in consent} == {"meter_data_access", "dr_offers", "critical_premise_disclosure", "sensor_hosting"}
    assert requests.post(f"{api}/household/{A}/consent/nope", params={"granted": "true"}).status_code == 422
    assert requests.post(f"{api}/household/HH-NOPE/consent/dr_offers", params={"granted": "true"}).status_code == 404
    first = requests.post(f"{api}/household/{A}/enrol", json={"programme": "ac_ir_blaster"})
    again = requests.post(f"{api}/household/{A}/enrol", json={"programme": "ac_ir_blaster"})
    assert first.status_code == again.status_code == 200 and first.json()["id"] == again.json()["id"]
    assert first.json()["status"] == "requested"
    assert requests.post(f"{api}/household/{A}/enrol", json={"programme": "solar"}).status_code == 422
    assert [e["programme"] for e in requests.get(f"{api}/household/{A}/enrolments").json()] == ["ac_ir_blaster"]


def test_errors_and_demo_picker(api):
    assert requests.get(f"{api}/household/HH-NOPE/home", params={"run_id": RUN}).status_code == 404
    assert requests.get(f"{api}/household/{A}/home", params={"run_id": "no_such_run"}).status_code == 404
    assert requests.get(f"{api}/household/{A}/home", params={"run_id": RUN, "at": "2026-04-27T14:00:00"}).status_code == 422
    demo = requests.get(f"{api}/demo/households", params={"run_id": RUN}).json()
    assert {d["role"] for d in demo} >= {"pump_home", "ac_home", "backup_premise"}


def test_citizen_summary_is_per_run(api):
    out = requests.get(f"{api}/citizen/{A}", params={"run_id": RUN}).json()
    assert [o["event_id"] for o in out["offers"]] == [EVT]
    assert out["total_earnings_paise"] == 7500
