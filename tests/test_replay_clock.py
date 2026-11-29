"""C-2, the shared replay clock: load, play, pause, seek, speed, and stopping
at the end of the run. Skips without a database (CI). Needs the schema only."""

import os
import socket
import threading
import time

import pytest
import requests

from tests.conftest import drop_run

RUN = "zz_test_replay"


@pytest.fixture(scope="module")
def api():
    psycopg2 = pytest.importorskip("psycopg2")
    try:
        c = psycopg2.connect(
            host=os.environ.get("POSTGRES_HOST", "localhost"), port=int(os.environ.get("POSTGRES_PORT", "5432")),
            user=os.environ.get("POSTGRES_USER", "leo"), password=os.environ.get("POSTGRES_PASSWORD", "leo"),
            dbname=os.environ.get("POSTGRES_DB", "leo"), connect_timeout=2)
    except psycopg2.OperationalError:
        pytest.skip("Postgres not reachable")
    drop_run(c, RUN)
    with c.cursor() as cur:
        cur.execute("INSERT INTO run (run_id,scenario,leo_enabled,seed,sim_start,sim_end) VALUES (%s,'t',TRUE,0,'2026-04-27T00:00Z','2026-04-28T00:00Z')", (RUN,))
    c.commit()

    import uvicorn

    from cloud.api import app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        try:
            requests.get(f"http://127.0.0.1:{port}/health", timeout=0.2)
            break
        except requests.ConnectionError:
            time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/api/replay"
    server.should_exit = True
    thread.join(5)
    drop_run(c, RUN)
    c.close()


def test_needs_a_run_then_loads_paused_at_the_start(api):
    assert requests.post(f"{api}/play").status_code == 409
    assert requests.post(f"{api}/load", json={"run_id": "no_such_run"}).status_code == 404
    s = requests.post(f"{api}/load", json={"run_id": RUN}).json()
    assert s["run_id"] == RUN and s["sim_time"] == "2026-04-27T00:00:00Z" and s["playing"] is False
    assert s["sim_end"] == "2026-04-28T00:00:00Z"
    time.sleep(0.3)
    assert requests.get(f"{api}/state").json()["sim_time"] == "2026-04-27T00:00:00Z"     # paused clocks do not move


def test_play_advances_at_speed_and_pause_holds(api):
    requests.post(f"{api}/load", json={"run_id": RUN})
    assert requests.post(f"{api}/speed", json={"speed": 3600}).json()["speed"] == 3600
    requests.post(f"{api}/play")
    time.sleep(1.2)
    t = requests.post(f"{api}/pause").json()
    assert t["playing"] is False and "2026-04-27T01:" in t["sim_time"]                   # about 1 h at 1 h per second
    time.sleep(0.3)
    assert requests.get(f"{api}/state").json()["sim_time"] == t["sim_time"]


def test_seek_and_validation(api):
    requests.post(f"{api}/load", json={"run_id": RUN})
    assert requests.post(f"{api}/seek", json={"sim_time": "2026-04-27T14:00:00Z"}).json()["sim_time"] == "2026-04-27T14:00:00Z"
    assert requests.post(f"{api}/seek", json={"sim_time": "2026-04-27T14:00:00+05:30"}).json()["sim_time"] == "2026-04-27T08:30:00Z"
    assert requests.post(f"{api}/seek", json={"sim_time": "2026-04-27T14:00:00"}).status_code == 422     # no timezone
    assert requests.post(f"{api}/seek", json={"sim_time": "2026-05-01T00:00:00Z"}).status_code == 422     # outside the run
    assert requests.post(f"{api}/speed", json={"speed": 0}).status_code == 422
    assert requests.post(f"{api}/speed", json={"speed": 99999}).status_code == 422


def test_stops_at_the_end_and_play_restarts(api):
    requests.post(f"{api}/load", json={"run_id": RUN})
    requests.post(f"{api}/speed", json={"speed": 3600})
    requests.post(f"{api}/seek", json={"sim_time": "2026-04-27T23:59:00Z"})
    requests.post(f"{api}/play")
    time.sleep(0.3)
    s = requests.get(f"{api}/state").json()
    assert s["sim_time"] == "2026-04-28T00:00:00Z" and s["playing"] is False
    again = requests.post(f"{api}/play").json()                  # playing from the end starts over
    assert again["playing"] is True and again["sim_time"].startswith("2026-04-27T00:0")
    requests.post(f"{api}/pause")
