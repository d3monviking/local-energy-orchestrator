"""Household API additions (C-3): scheduled-cut notice, forecast strip,
battery charge, "why this amount", community, profile.

Real FastAPI app under uvicorn in a background thread, a throwaway run in
Postgres. Skips without a database (CI).
"""

import json
import socket
import threading
import time

import pytest
import requests

from tests.conftest import drop_run, make_run

RUN = "zz_test_household_extras"
H = "HH-004"                                   # phase Y
NOTICE, CUT, BACK = "2026-04-27T08:30:00+00:00", "2026-04-27T14:10:00+00:00", "2026-04-27T15:40:00+00:00"


@pytest.fixture(scope="module")
def api(db):
    import uvicorn

    from cloud.api import app
    make_run(db, RUN, "tests/test_household_extras.py")
    with db.cursor() as cur:
        cur.execute("INSERT INTO event (run_id, ts, kind, scope, source, payload) VALUES (%s,%s,'load_shedding_notice','all','test',%s)",
                    (RUN, NOTICE, json.dumps({"reason": "test", "scheduled_start": CUT, "scheduled_end": BACK})))
        # Battery Y: charging at 10:00 IST, discharging at 19:00 IST.
        for ts, kw, soc in (("2026-04-27T04:30:00+00:00", -10.0, 0.6), ("2026-04-27T13:30:00+00:00", 12.0, 0.4)):
            cur.execute("INSERT INTO dispatch (run_id, block_id, ts_end, setpoint_kw, actual_kw, soc_after, mode, rule_triggered) "
                        "VALUES (%s,'BATT-Y',%s,%s,%s,%s,'normal','test')", (RUN, ts, kw, kw, soc))
        cur.execute("""INSERT INTO ledger (run_id, household_id, date, entry_type, amount_paise, matched_kwh,
                                           period_budget_paise, payout_scaling_factor, running_balance_paise)
                       VALUES (%s,%s,'2026-04-27','absorption_payment',0,1.25,5000,0,0) RETURNING id""", (RUN, H))
    db.commit()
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
    yield base + "/api/household"
    server.should_exit = True
    thread.join(5)          # the app's DB pool is global: let it close before the next module's app opens one
    drop_run(db, RUN)


def get(api, path, at=None, status=200):
    params = {"run_id": RUN, **({"at": at} if at else {})}
    r = requests.get(f"{api}{path}", params=params)
    assert r.status_code == status, r.text
    return r.json()


def test_scheduled_cut_from_notice_until_the_cut_ends(api):
    assert get(api, f"/{H}/home", "2026-04-27T08:00:00Z")["scheduled_cut"] is None          # not issued yet
    cut = get(api, f"/{H}/home", "2026-04-27T09:00:00Z")["scheduled_cut"]
    assert cut["start"].startswith("2026-04-27T14:10") and cut["end"].startswith("2026-04-27T15:40")
    assert get(api, f"/{H}/home", "2026-04-27T15:00:00Z")["scheduled_cut"] is not None     # during the cut
    assert get(api, f"/{H}/home", "2026-04-27T16:00:00Z")["scheduled_cut"] is None          # over


def test_battery_follows_the_replay(api):
    assert get(api, f"/{H}/home", "2026-04-27T04:00:00Z")["battery"] is None                # no dispatch yet
    b = get(api, f"/{H}/home", "2026-04-27T05:00:00Z")["battery"]
    assert b["phase"] == "Y" and b["soc_pct"] == 60 and b["state"] == "charging"
    b = get(api, f"/{H}/home", "2026-04-27T14:00:00Z")["battery"]
    assert b["soc_pct"] == 40 and b["state"] == "discharging" and b["kwh"] == 24.0


def test_pool_scaling_and_why_this_amount(api, db):
    assert get(api, f"/{H}/earnings", "2026-04-27T20:00:00Z")["pool"] is None               # not settled yet
    e = get(api, f"/{H}/earnings")
    assert e["pool"] == {"date": "2026-04-27", "scaling_factor": 0.0, "period_budget_paise": 5000,
                         "matched_kwh": 1.25, "paid_paise": 0}
    assert e["entries"] == []                                                               # zero amounts left out
    with db.cursor() as cur:
        cur.execute("SELECT id FROM ledger WHERE run_id = %s AND household_id = %s", (RUN, H))
        entry_id = cur.fetchone()[0]
    d = get(api, f"/{H}/earnings/{entry_id}")
    assert d["basis"] == "solar_absorbed" and d["matched_kwh"] == 1.25 and d["scaling_factor"] == 0.0
    get(api, f"/{H}/earnings/{entry_id}", "2026-04-27T20:00:00Z", status=404)               # not settled yet
    get(api, f"/HH-007/earnings/{entry_id}", status=404)                                     # not theirs


def test_community_and_profile(api):
    c = get(api, f"/{H}/community", "2026-04-27T14:00:00Z")
    assert [b["phase"] for b in c["batteries"]] == ["Y"] and c["paid_out_paise"] == 0
    assert {r["kind"] for r in c["recent_events"]} == {"load_shedding_notice"}
    assert all(set(p) == {"category", "priority_class"} for p in c["backup"]["shown"])     # no ids or names
    p = requests.get(f"{api}/{H}/profile").json()
    assert p["household_id"] == H and p["phase"] == "Y" and "sanctioned_load_kw" in p
    assert requests.get(f"{api}/HH-NOPE/profile").status_code == 404


def test_backup_shows_the_latest_current(api, db):
    hh = "HH-056"                               # a registered backup premise (phase R)
    with db.cursor() as cur:
        cur.execute("INSERT INTO event (run_id, ts, kind, scope, source, payload) VALUES (%s,%s,'backup_start','all','test',%s)",
                    (RUN, CUT, json.dumps({"premises": [{"household_id": hh, "allocated_kw": 4.0, "phase": "R"}]})))
        cur.execute("INSERT INTO premise_meter (run_id, household_id, ts_end, backup_kwh, current_a) VALUES (%s,%s,%s,0.2,9.8)",
                    (RUN, hh, "2026-04-27T14:15:00+00:00"))
    db.commit()
    b = get(api, f"/{hh}/home", "2026-04-27T14:12:00Z")["backup"]
    assert b["limit_kw"] == 4.0 and b["current_a"] is None                                  # no reading yet
    b = get(api, f"/{hh}/home", "2026-04-27T14:20:00Z")["backup"]
    assert b["current_a"] == 9.8 and b["current_as_of"].startswith("2026-04-27T14:15")


def test_solar_payments_show_as_one_line_per_day(api, db):
    hh = "HH-127"
    with db.cursor() as cur:
        for kwh, paise in ((0.5, 20), (0.25, 0), (0.75, 30)):
            cur.execute("""INSERT INTO ledger (run_id, household_id, date, entry_type, amount_paise, matched_kwh,
                                               period_budget_paise, payout_scaling_factor, running_balance_paise)
                           VALUES (%s,%s,'2026-04-27','absorption_payment',%s,%s,11571,0.08,0)""", (RUN, hh, paise, kwh))
    db.commit()
    e = get(api, f"/{hh}/earnings")
    solar = [x for x in e["entries"] if x["type"] == "absorption_payment"]
    assert len(solar) == 1 and solar[0]["amount_paise"] == 50 and solar[0]["slots"] == 2 and solar[0]["kwh"] == 1.25
    assert e["by_type"]["absorption_payment"] == 50
    d = get(api, f"/{hh}/earnings/{solar[0]['id']}")
    assert d["id"] == solar[0]["id"] and d["amount_paise"] == 50 and d["slots"] == 2 and d["matched_kwh"] == 1.25


def test_battery_rebate_detail_names_the_pool(api, db):
    hh = "HH-013"
    with db.cursor() as cur:
        cur.execute("""INSERT INTO ledger (run_id, household_id, date, entry_type, amount_paise, matched_kwh, deficit_kwh,
                                           rank_snapshot, period_budget_paise, payout_scaling_factor, running_balance_paise)
                       VALUES (%s,%s,'2026-04-27','discharge_rebate',40,2.0,9.0,3,11571,0.08,40) RETURNING id""", (RUN, hh))
        entry_id = cur.fetchone()[0]
    db.commit()
    d = get(api, f"/{hh}/earnings/{entry_id}")
    # the fixture's dispatch discharges 12 kW for one 15-minute step
    assert d["basis"] == "battery_rebate" and d["battery_discharge_kwh"] == 3.0 and d["rank"] == 3


def test_cancelled_cut_is_shown_and_announced(api, db):
    """The DISCOM calls the cut off (shedding_notice.cancelled_at): Home keeps the card
    with cancelled_at from then on, and every home gets one 'cut cancelled' alert."""
    from cloud.alerts import cancellation_alerts
    cancel = "2026-04-27T10:00:00+00:00"
    with db.cursor() as cur:
        cur.execute("""INSERT INTO shedding_notice (dt_id, notice_ts, start_ts, end_ts, reason, source, cancelled_at)
                       VALUES ('DT-TEST', %s, %s, %s, 'test', 'discom_api', %s) RETURNING id""", (NOTICE, CUT, BACK, cancel))
        notice_id = cur.fetchone()[0]
    db.commit()
    try:
        assert get(api, f"/{H}/home", "2026-04-27T09:30:00Z")["scheduled_cut"]["cancelled_at"] is None
        cut = get(api, f"/{H}/home", "2026-04-27T10:30:00Z")["scheduled_cut"]
        assert cut["cancelled_at"].startswith("2026-04-27T10:00") and cut["start"].startswith("2026-04-27T14:10")
        assert cancellation_alerts(db, RUN) > 0
        db.commit()
        assert cancellation_alerts(db, RUN) == 0                                               # sent once
        kinds = [a["kind"] for a in get(api, f"/{H}/alerts", "2026-04-27T10:30:00Z")]
        assert "load_shedding_cancelled" in kinds
        assert "load_shedding_cancelled" not in [a["kind"] for a in get(api, f"/{H}/alerts", "2026-04-27T09:59:00Z")]
    finally:
        with db.cursor() as cur:
            cur.execute("DELETE FROM shedding_notice WHERE id = %s", (notice_id,))
        db.commit()
