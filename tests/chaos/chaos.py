"""Fault injection against the live local stack (A7). Not collected by pytest: it breaks real containers.

    docker compose up -d            # the stack must be running (Postgres on host port 5434 here; see PG below)
    python -m tests.chaos.chaos     # all scenarios;  python -m tests.chaos.chaos s_kill s_inverter  for some

Each scenario starts a throwaway run (zz_chaos) on the real gateway, drives it with clock ticks over MQTT, then
really stops/pauses/kills Postgres, the inverters, the meters, the MQTT broker or the gateway itself (or corrupts
its disk file) and checks what the gateway did: that control kept ticking, nothing was lost or duplicated, and it
recovered by itself. Container names and ports are those of `docker compose -p leo` with POSTGRES on 5434.
"""
import json
import os
import random
import subprocess
import sys
import threading
import time

import paho.mqtt.client as mqtt
import psycopg2
import requests

from gateway.devices import Inverters

G, C = "http://localhost:8020", "http://localhost:8030"
RUN = "zz_chaos"
PG = dict(host="localhost", port=int(os.environ.get("POSTGRES_PORT", "5434")), user="leo", password="leo", dbname="leo")
CT = {"pg": "leo-postgres-1", "gw": "leo-gateway-1", "modbus": "leo-mock-modbus-1", "meters": "leo-mock-modbus-meters-1", "mqtt": "leo-mosquitto-1"}
results = []


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True, timeout=120)


def docker(verb, who):
    r = sh("docker", verb, CT[who]); assert r.returncode == 0, r.stderr; return r


def wait(cond, secs=30, every=0.5):
    end = time.time() + secs
    while time.time() < end:
        try:
            if cond(): return True
        except Exception: pass
        time.sleep(every)
    return False


def db():
    return psycopg2.connect(**PG)


def cleanup():
    c = db(); cur = c.cursor()
    for t in ("dispatch", "battery_telemetry", "sensor_reading", "premise_meter", "mode_transition", "event", "plan", "plan_decision", "forecast"):
        cur.execute(f"DELETE FROM {t} WHERE run_id=%s", (RUN,))
    cur.execute("DELETE FROM run WHERE run_id=%s", (RUN,)); c.commit(); c.close()


def seed():
    cleanup(); c = db(); cur = c.cursor()
    cur.execute("INSERT INTO run (run_id,scenario,leo_enabled,seed,sim_start,sim_end) SELECT %s,'t',TRUE,seed,sim_start,sim_end FROM run WHERE run_id='normal'", (RUN,))
    cur.execute("INSERT INTO plan SELECT %s,plan_date,phase,ts_end,setpoint_kw,mode,planner,reserve_kwh,approved_at,approved_by FROM plan WHERE run_id='normal'", (RUN,))
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='forecast' AND column_name<>'run_id' ORDER BY ordinal_position")
    cols = ",".join(r[0] for r in cur.fetchall())
    cur.execute(f"INSERT INTO forecast (run_id,{cols}) SELECT %s,{cols} FROM forecast WHERE run_id='normal'", (RUN,)); c.commit(); c.close()


class Bus:
    def __init__(self):
        self.acks = []
        self.m = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.m.on_message = lambda c, u, msg: self.acks.append(json.loads(msg.payload)["tick"]) if msg.topic == "leo/gateway/ack" else None
        self.m.on_connect = lambda c, *a: c.subscribe("leo/gateway/ack", 1)
        self.m.reconnect_delay_set(1, 3); self.m.connect("localhost", 1883); self.m.loop_start()

    def tick(self, h, mi, wait_ack=True):
        ts = f"2026-04-27T{h:02d}:{mi:02d}:00+00:00"
        self.m.publish("leo/clock/tick", ts, qos=1)
        return wait(lambda: ts in self.acks, 6) if wait_ack else True

    def raw(self, topic, payload):
        self.m.publish(topic, payload, qos=1).wait_for_publish(3)

    def stop(self): self.m.loop_stop(); self.m.disconnect()


def start_run(plan_date="2026-04-27"):
    requests.post(G + "/runs/stop", timeout=40)
    return requests.post(G + "/runs/start", json={"run_id": RUN, "plan_date": plan_date, "plan_run_id": RUN, "forecast_run_id": "normal"}, timeout=60)


def state():
    return requests.get(G + "/state", timeout=5).json()


def cloud_ticks():
    c = db(); cur = c.cursor(); cur.execute("SELECT count(distinct ts) FROM battery_telemetry WHERE run_id=%s", (RUN,)); n = cur.fetchone()[0]; c.close(); return n


def check(name, ok, detail=""):
    results.append((name, ok)); print(("  PASS " if ok else "  FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def pg_ready(): 
    c = db(); c.close(); return True

def s_pg_stop():
    print("S1 Postgres stopped hard mid-run")
    seed(); b = Bus(); start_run()
    ok = all(b.tick(13, m) for m in (0, 15, 30, 45))
    check("4 ticks acknowledged with the cloud up", ok)
    check("their rows reached the cloud", wait(lambda: cloud_ticks() == 4, 15), f"{cloud_ticks()} ticks in cloud")
    docker("stop", "pg")
    t0 = time.time(); acked = [b.tick(14, m) for m in (0, 15, 30, 45, 0 if False else 59)]
    lat = time.time() - t0
    check("5 ticks acknowledged while Postgres is down", all(acked), f"{lat:.1f}s for 5")
    s = state(); check("gateway kept ticking (last_tick 14:59)", s["run"]["last_tick"].startswith("2026-04-27T14:59"), s["run"]["last_tick"])
    check("rows are queued locally", s["cloud"]["rows_waiting"] > 0, f"{s['cloud']['rows_waiting']} waiting; last_error={s['cloud']['last_error']}")
    check("no control error recorded", s["last_error"] is None, str(s["last_error"]))
    docker("start", "pg")
    check("Postgres back", wait(pg_ready, 40))
    check("queue drains by itself", wait(lambda: state()["cloud"]["rows_waiting"] == 0, 60), str(state()["cloud"]))
    check("every tick's telemetry arrived (9)", cloud_ticks() == 9, f"{cloud_ticks()}")
    b.stop(); requests.post(G + "/runs/stop", timeout=40); cleanup()

def s_pg_pause():
    print("S2 Postgres frozen (connections hang, nothing refused)")
    seed(); b = Bus(); start_run()
    assert all(b.tick(13, m) for m in (0, 15))
    wait(lambda: cloud_ticks() == 2, 15)
    docker("pause", "pg")
    t0 = time.time(); acked = [b.tick(14, m) for m in (0, 15, 30, 45)]
    check("ticks still acknowledged promptly while the database hangs", all(acked) and time.time() - t0 < 12, f"{time.time()-t0:.1f}s for 4")
    t0 = time.time()
    try:
        r = requests.post(G + "/runs/stop", timeout=60); dur = time.time() - t0
        check("stopping a run does not hang forever", True, f"{dur:.1f}s -> {r.json()}")
    except Exception as e:
        check("stopping a run does not hang forever", False, str(e))
    s = state(); print("   state:", s["cloud"])
    docker("unpause", "pg")
    check("queue drains after unpause", wait(lambda: state()["cloud"]["rows_waiting"] == 0, 90), str(state()["cloud"]))
    check("all 6 ticks arrived", wait(lambda: cloud_ticks() == 6, 20), f"{cloud_ticks()}")
    b.stop(); cleanup()


def gw_ready(): return requests.get(G + "/health", timeout=2).status_code == 200

def sensors():
    c = db(); cur = c.cursor(); cur.execute("SELECT id, dev_eui, phase, placement FROM sensor ORDER BY id"); r = cur.fetchall(); c.close(); return r

def fail_events(b, h, mi):
    ts = f"2026-04-27T{h:02d}:{mi:02d}:00+00:00"
    for sid, eui, ph, pl in sensors():
        b.raw(f"leo/sensor/{eui}/event", json.dumps({"devEUI": eui, "fCnt": 1, "object": {"event": "power_fail", "ts": ts, "last_voltage_v": 230.0}}))

def s_kill():
    print("S3 gateway process SIGKILLed with unsent rows on its disk, Postgres also down")
    seed(); b = Bus(); start_run()
    assert all(b.tick(13, m) for m in (0, 15, 30))
    wait(lambda: cloud_ticks() == 3, 15)
    docker("stop", "pg")
    assert all(b.tick(13, m) for m in (45,)) and b.tick(14, 0) and b.tick(14, 15)
    waiting = state()["cloud"]["rows_waiting"]
    check("rows queued with the cloud down", waiting > 0, f"{waiting}")
    sh("docker", "kill", CT["gw"]); time.sleep(1); sh("docker", "start", CT["gw"])
    check("gateway process back", wait(gw_ready, 40))
    s = state()
    check("it resumed the day by itself, cloud still down", s["run"] is not None and s["run"]["run_id"] == RUN, str(s["run"] and s["run"]["last_tick"]))
    check("it still holds the unsent rows", s["cloud"]["rows_waiting"] >= waiting, f"{s['cloud']['rows_waiting']} (was {waiting})")
    b.acks.clear()
    check("ticks continue and are acked after the crash", b.tick(14, 30) and b.tick(14, 45), "")
    docker("start", "pg")
    check("queue drains once Postgres is back", wait(lambda: state()["cloud"]["rows_waiting"] == 0, 90), str(state()["cloud"]["rows_waiting"]))
    check("no tick lost: all 8 ticks in the cloud", wait(lambda: cloud_ticks() == 8, 20), f"{cloud_ticks()}")
    b.stop(); requests.post(G + "/runs/stop", timeout=40); cleanup()

def s_inverter():
    print("S4 inverter Modbus unreachable (and an outage starts while blind)")
    seed(); b = Bus(); start_run()
    assert all(b.tick(13, m) for m in (0, 15))
    docker("stop", "modbus")
    t0 = time.time(); a = [b.tick(13, 30), b.tick(13, 45)]
    check("ticks still acknowledged while the inverters are unreachable", all(a), f"{time.time()-t0:.1f}s")
    fail_events(b, 13, 50)
    b.tick(14, 0)
    s = state()
    check("an upstream outage seen by the sensors is still detected (mode=backup)", s["run"]["mode"] == "backup", f"mode={s['run']['mode']} islanded={s['run']['islanded']} err={s['last_error']}")
    docker("start", "modbus"); time.sleep(3)
    b.tick(14, 15); b.tick(14, 30)
    s = state(); check("gateway recovered after the inverters returned", s["run"]["last_tick"].startswith("2026-04-27T14:30"), f"mode={s['run']['mode']}")
    b.stop(); requests.post(G + "/runs/stop", timeout=40); cleanup()

def s_mqtt():
    print("S5 MQTT broker restart")
    seed(); b = Bus(); start_run()
    assert b.tick(13, 0)
    docker("stop", "mqtt"); time.sleep(4)
    check("gateway notices the broker is gone", requests.get(G + "/health").json()["mqtt_connected"] is False)
    docker("start", "mqtt")
    check("gateway reconnects by itself", wait(lambda: requests.get(G + "/health").json()["mqtt_connected"], 40))
    time.sleep(3); b.acks.clear()
    check("and processes ticks again (resubscribed)", b.tick(13, 15) and b.tick(13, 30))
    b.stop(); requests.post(G + "/runs/stop", timeout=40); cleanup()

def s_junk():
    print("S6 junk and floods on every topic")
    seed(); b = Bus(); start_run(); assert b.tick(13, 0)
    rnd = random.Random(1); euis = [e for _, e, _, _ in sensors()]
    for i in range(300):
        junk = [os.urandom(rnd.randint(0, 200)), b"{}", b'{"devEUI":1}', b"null", b"[]", b'{"object":{}}', b"\xff\xfe", ("x" * 100000).encode() if i % 50 == 0 else b"1"]
        for t in ("leo/clock/tick", f"leo/sensor/{rnd.choice(euis)}/up", f"leo/sensor/{rnd.choice(euis)}/event", "leo/sensor/zzzz/up", "leo/sensor/a/b/c/up"):
            b.m.publish(t, rnd.choice(junk), qos=0)
    time.sleep(3)
    check("still alive", requests.get(G + "/health", timeout=5).status_code == 200)
    b.acks.clear()
    check("still ticking after the flood", b.tick(13, 15) and b.tick(13, 30))
    s = state(); print("   ingest:", s["ingest"]["accepted"], dict(s["ingest"]["rejected"]))
    b.stop(); requests.post(G + "/runs/stop", timeout=40); cleanup()

def s_corrupt():
    print("S7 the local buffer file is corrupt when the gateway starts")
    seed(); b = Bus(); start_run(); assert b.tick(13, 0)
    docker("stop", "gw")
    r = sh("docker", "run", "--rm", "-v", "leo_gwdata:/data", "busybox", "sh", "-c", "ls -la /data; echo 'this is not a database' > /data/buffer.sqlite; rm -f /data/buffer.sqlite-wal /data/buffer.sqlite-shm"); print("  ", r.stdout.strip().splitlines()[-1:] )
    docker("start", "gw")
    up = wait(gw_ready, 30)
    check("gateway starts anyway (does not crash-loop)", up, sh("docker", "logs", "--tail", "4", CT["gw"]).stderr[-300:] if not up else "")
    if up:
        s = state(); print("   cloud:", s["cloud"])
        r = start_run(); check("and can run a day", r.status_code == 200, r.text[:200])
        check("ticks work", b.tick(13, 15) and b.tick(13, 30))
    b.stop(); requests.post(G + "/runs/stop", timeout=40); cleanup()


def s_meters():
    print("S8 backup-circuit meters unreachable during an outage")
    seed(); b = Bus(); start_run(); assert b.tick(13, 0) and b.tick(13, 15)
    docker("stop", "meters")
    fail_events(b, 13, 20)
    t0 = time.time(); ok = b.tick(13, 30) and b.tick(13, 45) and b.tick(14, 0)
    check("ticks acknowledged with the meters down", ok, f"{time.time()-t0:.1f}s")
    s = state(); check("outage still detected, backup mode", s["run"]["mode"] == "backup", f"mode={s['run']['mode']} err={s['last_error']}")
    docker("start", "meters"); time.sleep(3); ok = b.tick(14, 15) and b.tick(14, 30)
    check("recovers when the meters return", ok)
    b.stop(); requests.post(G + "/runs/stop", timeout=60); cleanup()

def s_gap():
    print("S9 clock jumps forward 1h45 (gateway was away / ticks lost): nothing invented for the gap")
    seed(); b = Bus(); start_run(); assert b.tick(13, 0) and b.tick(13, 15)
    docker("stop", "pg") if False else None
    assert b.tick(15, 0) and b.tick(15, 15) and b.tick(15, 30)
    requests.post(G + "/runs/stop", timeout=60); time.sleep(1)
    c = db(); cur = c.cursor()
    cur.execute("SELECT ts_end, block_id, setpoint_kw, actual_kw FROM dispatch WHERE run_id=%s ORDER BY ts_end, block_id", (RUN,)); rows = cur.fetchall()
    cur.execute("SELECT max(power_kw), min(power_kw) FROM battery_telemetry WHERE run_id=%s", (RUN,)); mx, mn = cur.fetchone(); c.close()
    worst = max((abs(r[3]) for r in rows), default=0)
    check("no dispatch row claims more than the battery's 15 kW", worst <= 15.5, f"largest |actual_kw| = {worst:.1f}, telemetry range {mn}..{mx}")
    print("   dispatch rows:", [(r[0].strftime('%H:%M'), r[1][-1], round(r[3], 1)) for r in rows])
    b.stop(); cleanup()

def s_killdb_during_drain():
    print("S10 Postgres connections killed repeatedly while the backlog drains: exactly-once delivery")
    seed(); b = Bus(); start_run(); assert b.tick(13, 0)
    requests.post(G + "/link", json={"up": False})
    eui = [e for _, e, ph, pl in sensors() if pl == "busbar"][0]
    N = 4000
    for i in range(N):
        ts = f"2026-04-27T01:{(i // 60) % 60:02d}:{i % 60:02d}+00:00" if i < 3600 else f"2026-04-27T02:{((i-3600) // 60) % 60:02d}:{(i-3600) % 60:02d}+00:00"
        b.m.publish(f"leo/sensor/{eui}/up", json.dumps({"devEUI": eui, "fCnt": i, "object": {"interval_s": 900, "batch_end": ts, "voltages_v": [240.0], "supply_present": True, "active_power_kw": 5.0}}), qos=0)
    for k in range(10):
        ts = f"2026-04-27T03:{k:02d}:00+00:00"
        for sid, e, ph, pl in sensors()[:1]:
            b.raw(f"leo/sensor/{e}/event", json.dumps({"devEUI": e, "fCnt": k, "object": {"event": "power_fail", "ts": ts, "last_voltage_v": 1.0}}))
    wait(lambda: state()["cloud"]["rows_waiting"] > N, 60)
    waiting = state()["cloud"]["rows_waiting"]; print("   queued:", waiting)
    stop = threading.Event(); kills = [0]
    def killer():
        c = db(); c.autocommit = True; cur = c.cursor()
        while not stop.is_set():
            cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE pid<>pg_backend_pid() AND usename='leo' AND datname='leo' AND application_name='' AND state IS NOT NULL")
            kills[0] += cur.rowcount; time.sleep(0.04)
    t = threading.Thread(target=killer); t.start()
    requests.post(G + "/link", json={"up": True}); time.sleep(8); stop.set(); t.join()
    print("   backends terminated:", kills[0])
    check("queue drains despite the killed connections", wait(lambda: state()["cloud"]["rows_waiting"] == 0, 90), str(state()["cloud"]["rows_waiting"]))
    c = db(); cur = c.cursor()
    cur.execute("SELECT count(*) FROM sensor_reading WHERE run_id=%s", (RUN,)); sr = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM event WHERE run_id=%s AND kind='power_fail'", (RUN,)); ev = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM (SELECT ts, scope, payload FROM event WHERE run_id=%s AND kind='power_fail' GROUP BY 1,2,3 HAVING count(*)>1) x", (RUN,)); dup = cur.fetchone()[0]; c.close()
    s = state()
    check("every sensor reading arrived exactly once", sr == N + 0 or sr == N, f"{sr} of {N} sent ({s['ingest']['rejected']})")
    check("every event arrived exactly once (10, no duplicates)", ev == 10 and dup == 0, f"{ev} events, {dup} duplicated")
    b.stop(); requests.post(G + "/runs/stop", timeout=60); cleanup()

def s_hung_mid_flush():
    print("S11 database freezes in the middle of a delivery (nothing refused, nothing answered)")
    seed(); b = Bus(); start_run(); assert b.tick(13, 0)
    requests.post(G + "/link", json={"up": False})
    eui = [e for _, e, ph, pl in sensors() if pl == "busbar"][0]
    for i in range(6000):
        ts = f"2026-04-27T01:{(i // 60) % 60:02d}:{i % 60:02d}+00:00" if i < 3600 else f"2026-04-27T02:{((i-3600) // 60) % 60:02d}:{(i-3600) % 60:02d}+00:00"
        b.m.publish(f"leo/sensor/{eui}/up", json.dumps({"devEUI": eui, "fCnt": i, "object": {"interval_s": 900, "batch_end": ts, "voltages_v": [240.0], "supply_present": True, "active_power_kw": 5.0}}), qos=0)
    wait(lambda: state()["cloud"]["rows_waiting"] >= 5900, 60)
    n0 = state()["cloud"]["rows_waiting"]
    requests.post(G + "/link", json={"up": True}); time.sleep(0.25)
    docker("pause", "pg")
    mid = state()["cloud"]["rows_waiting"]
    check("a delivery was in flight when it froze", 0 < mid < n0, f"{n0} -> {mid} waiting")
    t0 = time.time(); acked = b.tick(13, 15) and b.tick(13, 30)
    check("control keeps ticking while the delivery is stuck", acked, f"{time.time()-t0:.1f}s")
    gave_up = wait(lambda: state()["cloud"]["last_error"] is not None, 110, 2)
    check("the stuck delivery gives up by itself (no manual unpause needed)", gave_up, str(state()["cloud"]["last_error"])[:150])
    docker("unpause", "pg")
    check("then completes after unpause", wait(lambda: state()["cloud"]["rows_waiting"] == 0, 90), str(state()["cloud"]["rows_waiting"]))
    c = db(); cur = c.cursor(); cur.execute("SELECT count(*) FROM sensor_reading WHERE run_id=%s", (RUN,)); sr = cur.fetchone()[0]; c.close()
    check("all 6000 readings present exactly once", sr == 6000, str(sr))
    b.stop(); requests.post(G + "/runs/stop", timeout=60); cleanup()

def s_withdraw_offline():
    print("S12 plan withdrawn while the gateway is cut off")
    seed(); b = Bus(); start_run(); assert b.tick(13, 0) and b.tick(13, 15)
    requests.post(G + "/link", json={"up": False})
    requests.post(f"{C}/api/plan/{RUN}/withdraw")
    time.sleep(8)
    check("cut off, it cannot know: still running the plan", state()["run"]["halted"] is False)
    requests.post(G + "/link", json={"up": True})
    check("link back: it learns of the withdrawal and halts", wait(lambda: state()["run"]["halted"], 20), "")
    inv = Inverters("localhost", 5020, {"R": 1, "Y": 2, "B": 3})
    check("inverters held at 0 kW", all(inv.read(u, 40011, 1)[0] == 0 for u in (1, 2, 3)))
    b.stop(); requests.post(G + "/runs/stop", timeout=60); cleanup()


def s_flood_qos1():
    print("S13 burst of 4000 QoS-1 sensor messages right after a gateway restart")
    sh("docker", "restart", CT["gw"]); wait(gw_ready, 40); time.sleep(1)
    seed(); b = Bus(); start_run(); assert b.tick(13, 0)
    requests.post(G + "/link", json={"up": False})
    base = state()["ingest"]["accepted"]
    eui = [e for _, e, ph, pl in sensors() if pl == "busbar"][0]
    for i in range(4000):
        ts = f"2026-04-27T01:{(i // 60) % 60:02d}:{i % 60:02d}+00:00" if i < 3600 else f"2026-04-27T02:{((i-3600) // 60) % 60:02d}:{(i-3600) % 60:02d}+00:00"
        b.m.publish(f"leo/sensor/{eui}/up", json.dumps({"devEUI": eui, "fCnt": i, "object": {"interval_s": 900, "batch_end": ts, "voltages_v": [240.0], "supply_present": True, "active_power_kw": 5.0}}), qos=1)
    got = wait(lambda: state()["ingest"]["accepted"] - base >= 4000, 60)
    check("all 4000 accepted", got, f"{state()['ingest']['accepted'] - base}")
    requests.post(G + "/link", json={"up": True}); wait(lambda: state()["cloud"]["rows_waiting"] == 0, 60)
    c = db(); cur = c.cursor(); cur.execute("SELECT count(*) FROM sensor_reading WHERE run_id=%s", (RUN,)); n = cur.fetchone()[0]; c.close()
    check("all 4000 in the cloud", n == 4000, str(n))
    b.stop(); requests.post(G + "/runs/stop", timeout=90); cleanup()

def s_events_while_down():
    print("S14 sensor events published while the gateway process is down")
    seed(); b = Bus(); start_run(); assert b.tick(13, 0) and b.tick(13, 15)
    docker("stop", "gw")
    eui = [(e, ph) for _, e, ph, pl in sensors() if pl == "busbar"][0][0]
    for k in range(5):
        b.raw(f"leo/sensor/{eui}/event", json.dumps({"devEUI": eui, "fCnt": k, "object": {"event": "power_fail", "ts": f"2026-04-27T13:{20+k}:00+00:00", "last_voltage_v": 1.0}}))
    docker("start", "gw")
    check("gateway back and resumed", wait(lambda: gw_ready() and state()["run"] is not None, 40))
    check("events published during the outage were delivered to it after", wait(lambda: state()["ingest"] and state()["ingest"]["accepted"] >= 5, 20), str(state()["ingest"] and state()["ingest"]["accepted"]))
    requests.post(G + "/runs/stop", timeout=90)
    c = db(); cur = c.cursor(); cur.execute("SELECT count(*) FROM event WHERE run_id=%s AND kind='power_fail'", (RUN,)); n = cur.fetchone()[0]; c.close()
    check("all 5 events are in the cloud record", n == 5, str(n))
    b.stop(); cleanup()


def s_radio_dead():
    print("S15 the radio sensors say nothing and the grid fails: the wired inverters alone must detect it")
    seed(); b = Bus(); start_run()
    inv = Inverters("localhost", 5020, {"R": 1, "Y": 2, "B": 3})
    for u in (1, 2, 3):
        inv.write(u, 40104, 1)                                   # the grid is at the inverters' terminals
    assert b.tick(13, 0) and b.tick(13, 15)
    check("normal before the failure", state()["run"]["mode"] == "normal")
    for u in (1, 2, 3):
        inv.write(u, 40104, 0)                                   # the grid fails; no sensor message is sent, none ever is here
    b.tick(13, 30)
    check("one reading alone is not believed (a glitch is possible)", state()["run"]["mode"] == "normal")
    b.tick(13, 45)
    s = state()["run"]
    check("the second confirms it: backup mode, all three phases, no sensor involved", s["mode"] == "backup" and sorted(s["islanded"]) == ["B", "R", "Y"], str(s["mode"]) + str(s["islanded"]))
    check("the gateway reports which signal told it", all(not v for v in s["inverter_grid"].values()), str(s["inverter_grid"]))
    for u in (1, 2, 3):
        inv.write(u, 40104, 1)
    b.tick(14, 0)
    s = state()["run"]
    check("when the grid returns it sees that too, with no sensor to say so", s["islanded"] == [] and s["mode"] in ("restoration", "normal"), str(s["mode"]))
    requests.post(G + "/runs/stop", timeout=60); time.sleep(1)
    c = db(); cur = c.cursor()
    cur.execute("SELECT payload->'detected_by' FROM event WHERE run_id=%s AND kind='grid_loss'", (RUN,)); detected = cur.fetchone(); c.close()
    check("the record says it was the inverters", detected is not None and all(x.startswith("INV-") for x in detected[0]), str(detected))
    b.stop(); cleanup()


def s_notice_while_link_cut():
    print("S16 a planned cut is posted to the cloud while the gateway's link is cut: it picks it up when the link returns")
    seed(); b = Bus(); start_run(); assert b.tick(13, 0)
    c = db(); cur = c.cursor(); cur.execute("DELETE FROM shedding_notice"); c.commit()
    requests.post(G + "/link", json={"up": False})
    r = requests.post(C + "/api/discom/notices/load-shedding", json={
        "start": "2026-04-27T15:00:00+00:00", "end": "2026-04-27T17:00:00+00:00", "reason": "chaos test",
        "notice_ts": "2026-04-27T13:00:00+00:00", "source": "operator"})
    check("the cloud accepts it", r.status_code == 200, r.text[:100])
    nid = r.json()["id"]
    time.sleep(14)
    check("cut off, the gateway cannot have it yet", state()["run"]["mode"] == "normal")
    requests.post(G + "/link", json={"up": True})
    check("link back: it applies it (reserve raised, pre-outage mode)", wait(lambda: state()["run"]["mode"] == "pre_outage", 40), state()["run"]["mode"])
    check("and the DISCOM can see the gateway confirmed it", wait(lambda: requests.get(C + "/api/discom/notices").json()[0]["gateway"]["acked_at"] is not None, 30))
    requests.post(f"{C}/api/discom/notices/{nid}/cancel", json={})
    check("cancelled: it stands the reserve down", wait(lambda: state()["run"]["mode"] == "normal", 40), state()["run"]["mode"])
    check("and confirms that too", wait(lambda: requests.get(C + "/api/discom/notices").json()[0]["gateway"]["cancel_acked_at"] is not None, 30))
    cur.execute("DELETE FROM shedding_notice"); c.commit(); c.close()
    b.stop(); requests.post(G + "/runs/stop", timeout=60); cleanup()


def s_heartbeat_alarm():
    print("S17 the gateway goes silent: an alarm is raised for the operator, and cleared when it returns")
    from datetime import datetime, timezone
    from cloud import ops
    ops.SILENT_AFTER_S = 25.0
    c = db(); cur = c.cursor(); cur.execute("DELETE FROM ops_alarm"); cur.execute("DELETE FROM gateway_heartbeat"); c.commit()
    check("the gateway reports in (every minute)", wait(lambda: requests.get(C + "/api/ops/gateways").json() != [], 90, 2))
    g = requests.get(C + "/api/ops/gateways").json()[0]
    check("with how long ago it last did", g["silent_s"] < 80, f"{g['silent_s']}s")
    ops.check_gateways(c, datetime.now(timezone.utc))
    check("no alarm while it is reporting", requests.get(C + "/api/ops/alarms").json() == [])
    docker("stop", "gw")
    wait(lambda: requests.get(C + "/api/ops/gateways").json()[0]["silent_s"] > 30, 90, 2)
    ops.check_gateways(c, datetime.now(timezone.utc))
    al = requests.get(C + "/api/ops/alarms").json()
    check("silence raises one alarm the console can show", len(al) == 1 and al[0]["subject"] == "gw-01", str(al)[:150])
    ops.check_gateways(c, datetime.now(timezone.utc))
    check("and only one", len(requests.get(C + "/api/ops/alarms").json()) == 1)
    docker("start", "gw")
    wait(gw_ready, 60)
    check("it comes back and reports again", wait(lambda: requests.get(C + "/api/ops/gateways").json()[0]["silent_s"] < 30, 120, 2))
    ops.check_gateways(c, datetime.now(timezone.utc))
    check("the alarm clears", requests.get(C + "/api/ops/alarms").json() == [])
    cur.execute("DELETE FROM ops_alarm"); c.commit(); c.close()


ALL = (s_pg_stop, s_pg_pause, s_kill, s_inverter, s_meters, s_mqtt, s_junk, s_corrupt, s_gap, s_killdb_during_drain,  # noqa: F821
       s_hung_mid_flush, s_withdraw_offline, s_flood_qos1, s_events_while_down, s_radio_dead, s_notice_while_link_cut,  # noqa: F821
       s_heartbeat_alarm)


def main() -> int:
    chosen = [globals()[n] for n in sys.argv[1:]] or list(ALL)
    for f in chosen:
        try:
            f()
        except Exception as e:      # a scenario that cannot run is a failure, not a pass
            check(f.__name__ + " ran to completion", False, repr(e)[:200])
    bad = [n for n, ok in results if not ok]
    print(f"\n{sum(ok for _, ok in results)}/{len(results)} checks passed" + (f"; FAILED: {bad}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
