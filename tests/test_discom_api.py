"""A3, the DISCOM API (contracts/api_discom.md): transformer health, reliability,
the DFPO flexibility report and the recommendation export, over HTTP against a
small seeded run (a LEO day and its no-LEO twin). Skips without a database (CI).
Needs the schema, not a built world."""

import json
import socket
import threading
import time

import pytest
import requests

from tests.conftest import drop_run, open_leo_test

RUN, BASE = "zz_test_discom", "zz_test_discom_base"
START = "2026-04-27T00:00:00+00:00"
H = ("zz-h1", "zz-h2", "zz-crit")
WIN = ("2026-04-27T13:15:00+00:00", "2026-04-27T15:15:00+00:00")        # 18:45-20:45 IST


def _ts(minutes):
    from datetime import datetime, timedelta
    return datetime.fromisoformat(START) + timedelta(minutes=minutes)


@pytest.fixture(scope="module")
def seeded():
    """Seeds into its own database (leo_test), never the real one, so it runs
    whether or not a built world is loaded. Only an unreachable Postgres skips."""
    c, conn_args = open_leo_test()
    from cloud import db as cloud_db
    saved = cloud_db.DB_DSN
    cloud_db.DB_DSN = "postgresql://{user}:{password}@{host}:{port}/leo_test".format(**conn_args)
    with c.cursor() as cur:
        cur.execute("DELETE FROM household WHERE id LIKE 'zz-%'")
        cur.execute("DELETE FROM bus WHERE id = 'zz-root'")
        cur.execute("DELETE FROM neighbourhood WHERE id = 'zz'")
        for r in (RUN, BASE):
            drop_run(c, r)
        cur.execute("INSERT INTO neighbourhood (id,name,dt_id,centroid_lat,centroid_lon,transformer_kva) VALUES ('zz','zz','DT-ZZ',0,0,100)")
        cur.execute("INSERT INTO bus (id,neighbourhood_id,lat,lon,is_transformer) VALUES ('zz-root','zz',0,0,TRUE)")
        for h in H:
            cur.execute("INSERT INTO household (id,bus_id,phase,sanctioned_load_kw,is_critical,critical_class) VALUES (%s,'zz-root','R',3,%s,%s)",
                        (h, h == "zz-crit", "health" if h == "zz-crit" else "none"))
        for rid, leo, peak in ((RUN, True, 70.0), (BASE, False, 130.0)):
            cur.execute("INSERT INTO run (run_id,scenario,leo_enabled,seed,sim_start,sim_end) VALUES (%s,'t',%s,0,%s,%s)",
                        (rid, leo, START, "2026-04-28T00:00:00+00:00"))
            for i in range(1, 97):               # a flat 50% day with a 4 h evening peak
                load = peak if 52 <= i <= 67 else 50.0
                for ph in "RYB":
                    cur.execute("INSERT INTO network_result (run_id,ts_end,bus_id,phase,voltage_v,loading_pct,is_forecast) VALUES (%s,%s,'zz-root',%s,240,%s,FALSE)",
                                (rid, _ts(15 * i), ph, load))
        ev = lambda ts, kind, scope, pay: cur.execute(  # noqa: E731
            "INSERT INTO event (run_id,ts,kind,scope,source,payload) VALUES (%s,%s,%s,%s,'gateway',%s)", (RUN, ts, kind, scope, json.dumps(pay)))
        ev(_ts(1170), "grid_loss", "upstream", {"cause": "upstream_fault", "detected_by": ["far_end", "busbar"]})
        ev(_ts(1170), "backup_start", "upstream", {"premises": [{"household_id": "zz-crit", "phase": "R"}]})
        ev(_ts(1260), "grid_return", "upstream", {})
        ev(_ts(1275), "restore", "upstream", {"batch": 0, "household_ids": ["zz-crit"]})
        for i in range(1, 7):                    # 90 min of backup energy
            cur.execute("INSERT INTO premise_meter (run_id,household_id,ts_end,backup_kwh) VALUES (%s,'zz-crit',%s,0.2)", (RUN, _ts(1170 + 15 * i)))
        cur.execute("INSERT INTO dr_event (run_id,id,phase,window_start,window_end,target_kw,v_paise_kwh) VALUES (%s,'E1','R',%s,%s,5,800)", (RUN, *WIN))
        cur.execute("""INSERT INTO dr_offer (run_id,event_id,household_id,level,predicted_kwh,sent_at,channel,replied,is_holdout,verified_kwh) VALUES
                       (%s,'E1','zz-h1',50,1,%s,'sms',TRUE,FALSE,1.0), (%s,'E1','zz-h2',0,1,NULL,NULL,FALSE,TRUE,NULL)""",
                    (RUN, _ts(-120), RUN))
        cur.execute("""INSERT INTO recommendation (run_id,rec_id,dt_id,window_start,window_end,issue,severity,recommended_action)
                       VALUES (%s,'R-2026-04-27-001','DT-ZZ',%s,%s,'outage','high','flisr_scope')""", (RUN, *WIN))
    c.commit()
    yield c
    for r in (RUN, BASE):
        drop_run(c, r)
    with c.cursor() as cur:
        cur.execute("DELETE FROM household WHERE id LIKE 'zz-%'")
        cur.execute("DELETE FROM bus WHERE id = 'zz-root'")
        cur.execute("DELETE FROM neighbourhood WHERE id = 'zz'")
    c.commit()
    c.close()
    cloud_db.DB_DSN = saved


@pytest.fixture(scope="module")
def api(seeded):
    import uvicorn

    from cloud.api import app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}/api/discom"
    for _ in range(100):
        try:
            requests.get(f"http://127.0.0.1:{port}/health", timeout=0.2)
            break
        except requests.ConnectionError:
            time.sleep(0.05)
    yield base
    server.should_exit = True
    thread.join(5)          # the app's pool is global: let it close before the next test's app opens one


def test_transformer_leo_against_baseline(api):
    out = requests.get(f"{api}/{RUN}/transformer", params={"ambient_c": 30}).json()
    assert out["baseline_run"] == BASE and out["transformer_kva"] == 100
    assert out["run"]["hours_above_rating"] == 0 and out["baseline"]["hours_above_rating"] == 4.0   # 16 intervals at 130%
    assert out["run"]["peak_loading_pct"] == 70 and out["baseline"]["peak_loading_pct"] == 130
    assert out["avoided"]["ageing_equivalent_hours"] > 0 and out["avoided"]["hours_above_rating"] == 4.0
    assert len(out["intervals"]) == 96 and out["intervals"][60]["baseline_loading_pct"] == 130
    early = requests.get(f"{api}/{RUN}/transformer", params={"ambient_c": 30, "at": "2026-04-27T06:00:00Z"}).json()
    assert len(early["intervals"]) == 24 and early["baseline"]["hours_above_rating"] == 0          # the future is hidden
    assert requests.get(f"{api}/{RUN}/transformer", params={"at": "2026-04-27T06:00:00"}).status_code == 422
    assert requests.get(f"{api}/nope/transformer").status_code == 404


def test_reliability_counts_critical_backup(api):
    out = requests.get(f"{api}/{RUN}/reliability").json()
    (o,) = out["outages"]
    assert o["duration_min"] == 90 and o["planned"] is False and o["detected_by"] == ["far_end", "busbar"]
    assert o["critical_premises_on_backup"] == [{"household_id": "zz-crit", "class": "health", "minutes_served": 90}]
    assert o["critical_premise_minutes_served"] == 90
    assert o["restoration"][0]["n_premises"] == 1 and o["restoration"][0]["batch"] == 0
    assert requests.get(f"{api}/{BASE}/reliability").json()["n_outages"] == 0


def test_flexibility_report_and_csv(api):
    out = requests.get(f"{api}/{RUN}/flexibility").json()
    (e,) = out["events"]
    assert e["n_offered"] == 1 and e["n_holdout"] == 1 and e["n_accepted"] == 1
    assert e["sms_verified_kwh"] == 1.0 and e["sms_verified_kw"] == 0.5          # 1 kWh over 2 h
    assert e["transformer_peak"]["baseline_kw"] == 130.0 and e["transformer_peak"]["with_leo_kw"] == 70.0
    assert e["transformer_peak"]["verified_reduction_kw"] == 60.0
    assert "baseline_method" in out
    r = requests.get(f"{api}/{RUN}/flexibility", params={"format": "csv"})
    assert r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("event_id,phase") and lines[1].startswith("E1,R") and lines[1].endswith("60.0")
    assert requests.get(f"{api}/{RUN}/flexibility", params={"format": "xml"}).status_code == 422


def test_recommendation_export(api):
    out = requests.get(api.replace("/discom", "") + f"/recommendations/{RUN}/export").json()
    assert out[0]["rec_id"] == "R-2026-04-27-001" and out[0]["recommended_action"] == "flisr_scope"
    assert set(out[0]) == {"rec_id", "dt_id", "phase", "window", "issue", "severity", "residual_gap_kw",
                           "local_actions", "recommended_action", "evidence", "status"}


def _receiver():
    """A tiny HTTP server that records what it is sent."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    got = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            got.append((body, self.headers.get("X-LEO-Signature"), self.headers.get("Idempotency-Key")))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, got


def test_recommendation_webhook_on_status_change(api, seeded, monkeypatch):
    """Advancing a recommendation queues a message in the same transaction; the worker delivers it, signed and keyed;
    a dead receiver never blocks or fails the change (the message waits for a retry); with no URL nothing is queued."""
    import hashlib
    import hmac
    from cloud import webhook
    base = api.replace("/discom", "")
    srv, got = _receiver()
    monkeypatch.setenv("LEO_WEBHOOK_URL", f"http://127.0.0.1:{srv.server_port}/hook")
    monkeypatch.setenv("LEO_WEBHOOK_SECRET", "s3cret")
    r = requests.post(f"{base}/recommendations/{RUN}/R-2026-04-27-001/advance")
    assert r.status_code == 200 and r.json()["status"] == "acknowledged"
    recs = requests.get(f"{base}/recommendations/{RUN}").json()
    assert recs[0]["push"]["status"] == "pending"                              # queued, not yet sent
    assert webhook.deliver_due(seeded) == {"delivered": 1, "retry": 0, "failed": 0}
    body, sig, key = got[0]
    msg = json.loads(body)
    assert msg["event"] == "recommendation.status_changed" and msg["run_id"] == RUN and msg["attempt"] == 1
    assert msg["recommendation"]["rec_id"] == "R-2026-04-27-001" and msg["recommendation"]["status"] == "acknowledged"
    assert set(msg["recommendation"]) == {"rec_id", "dt_id", "phase", "window", "issue", "severity", "residual_gap_kw",
                                          "local_actions", "recommended_action", "evidence", "status"}
    assert sig == "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert key.startswith(f"rec:{RUN}:R-2026-04-27-001:recommendation.status_changed")
    recs = requests.get(f"{base}/recommendations/{RUN}").json()
    assert recs[0]["push"]["status"] == "delivered" and recs[0]["push"]["delivered_at"]
    srv.shutdown()

    # the receiver is gone: the advance still succeeds, the message waits
    r = requests.post(f"{base}/recommendations/{RUN}/R-2026-04-27-001/advance")
    assert r.status_code == 200 and r.json()["status"] == "dispatched"
    assert webhook.deliver_due(seeded) == {"delivered": 0, "retry": 1, "failed": 0}
    recs = requests.get(f"{base}/recommendations/{RUN}").json()
    assert recs[0]["push"]["status"] == "pending" and recs[0]["push"]["attempts"] == 1 and recs[0]["push"]["last_error"]

    # no URL: nothing is queued
    monkeypatch.delenv("LEO_WEBHOOK_URL")
    with seeded.cursor() as cur:
        cur.execute("SELECT count(*) FROM webhook_delivery WHERE run_id = %s", (RUN,))
        before = cur.fetchone()[0]
    assert webhook.enqueue(seeded.cursor(), "discom", "x", RUN, "R", "k", {}) is False
    with seeded.cursor() as cur:
        cur.execute("DELETE FROM webhook_delivery WHERE run_id = %s", (RUN,))
    seeded.commit()
    assert before == 2
