"""sim/live_world.py — the simulated world, with nothing else of LEO in it.

The recording script (sim/loop.py) plays the whole show: it plans the day, approves the plan, tells the gateway to
start and stop, and records the result. A real deployment has none of that script: the cloud plans and approves,
the gateway starts its own days, and the world is just there. This runs LEO that way against the simulated world,
at whatever speed the clock service is set to, so the live code paths are exercised end to end:

    docker compose up -d                            # gateway started with GATEWAY_AUTO_DAY=1 (see below)
    LEO_AUTO_APPROVE=1 python -m cloud.scheduler    # the cloud's jobs, following the simulation's clock (LEO_TIME=mqtt)
    python -m sim.live_world --date 2026-04-27      # this: the sensors, the batteries' physics, the clock

What it does, for each day: moves the clock to 14:00 UTC (19:30 IST) the evening before and waits for the cloud's
day-ahead job to have drafted a plan, then to 18:00 UTC (23:30 IST) and waits for the plan to be approved (the
scheduler's demo auto-approve stands in for the operator), then plays the day: each interval it sends what the
sensors would send and moves the clock, and the gateway, which started the day itself on the first tick, acts.
It records only what the world itself produces (voltages, loadings) under the live run `live-<date>`.

The gateway for this needs GATEWAY_CLOCK=mqtt (the simulation's clock) and GATEWAY_AUTO_DAY=1.
"""

from __future__ import annotations

import argparse
import time
from datetime import date as date_cls, timedelta

import numpy as np
import pandas as pd

from cloud.jobs.day_ahead import run_id_for
from gateway.network_model import build_pandapower_net
from sim.field import Field
from sim.loop import Outage, build_true_load, db_connect, run_day
from world.feeder import build_feeder, load_scenario
from world.weather import fetch_scenario_weather, to_15min


def wait_for(cond, what: str, timeout_s: float) -> None:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(1.0)
    raise SystemExit(f"gave up waiting for {what} after {timeout_s:.0f} s: is `python -m cloud.scheduler` running "
                     "(LEO_TIME=mqtt, LEO_AUTO_APPROVE=1)?")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", default="2026-04-27", help="the first live day")
    ap.add_argument("--days", type=int, default=1)
    ap.add_argument("--wait-s", type=float, default=900.0, help="how long to wait for each cloud job")
    ap.add_argument("--outage-ist", default=None, metavar="HH:MM,MINUTES",
                    help="an unplanned upstream outage on the first day, e.g. 19:40,90")
    ap.add_argument("--radio-dark", action="store_true",
                    help="the sensors' radio is down from 15 min before the outage to 30 min after it: only the inverters can tell")
    args = ap.parse_args()

    scenario = load_scenario()
    nb = scenario["neighbourhood"]
    print("building the simulated world...", flush=True)
    feeder = build_feeder(scenario)
    weather = to_15min(fetch_scenario_weather(scenario))
    rng = np.random.default_rng(scenario["sim"]["seed"])
    true_load, _, net_load, _ = build_true_load(feeder, scenario, weather, rng, return_truth=True)
    net = build_pandapower_net(feeder, nb["transformer_kva"], nb["nominal_v_ln"])

    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""SELECT pb.household_id, h.phase::text AS phase FROM premise_backup pb
                   JOIN household h ON h.id = pb.household_id ORDER BY pb.household_id""")
    premises = pd.DataFrame(cur.fetchall(), columns=["household_id", "phase"])
    cur.close()
    devices = Field(feeder.sensor, premises, nb["nominal_v_ln"])
    devices.connect()
    devices.pause_clock()

    def plan_state(run_id: str) -> tuple[int, int]:
        c = conn.cursor()
        c.execute("SELECT count(*), count(*) FILTER (WHERE approved_at IS NOT NULL) FROM plan WHERE run_id = %s", (run_id,))
        out = c.fetchone()
        conn.rollback()
        return out

    def escalated(rid: str) -> bool:
        c = conn.cursor()
        c.execute("SELECT predicted_escalated_at IS NOT NULL FROM run WHERE run_id = %s", (rid,))
        row = c.fetchone()
        conn.rollback()
        return bool(row and row[0])

    def outage_card(rid: str) -> bool:
        c = conn.cursor()
        c.execute("SELECT 1 FROM recommendation WHERE run_id = %s AND issue = 'outage'", (rid,))
        found = c.fetchone() is not None
        conn.rollback()
        return found

    first = date_cls.fromisoformat(args.date)
    for k in range(args.days):
        day = first + timedelta(days=k)
        run_id = run_id_for(day)
        d0 = pd.Timestamp(day, tz="UTC")
        if k == 0:
            print(f"\nthe evening before {day}: 19:30 IST, the cloud plans the day...", flush=True)
            devices.clock_to(d0 - pd.Timedelta(hours=10))
            wait_for(lambda: plan_state(run_id)[0] > 0, f"a draft plan for {run_id}", args.wait_s)
            print("  draft written. 23:30 IST: the operator approves...", flush=True)
            devices.clock_to(d0 - pd.Timedelta(hours=6))
            wait_for(lambda: plan_state(run_id)[0] > 0 and plan_state(run_id)[0] == plan_state(run_id)[1],
                     f"approval of {run_id}", args.wait_s)
            print("  approved.", flush=True)
            wait_for(lambda: escalated(run_id), f"the escalation of {run_id}'s plan to the DISCOM", args.wait_s)
            print("  what the plan leaves out of limits has been escalated to the DISCOM.", flush=True)
        else:
            wait_for(lambda: plan_state(run_id)[0] > 0 and plan_state(run_id)[0] == plan_state(run_id)[1],
                     f"an approved plan for {run_id}", args.wait_s)
        nxt = run_id_for(day + timedelta(days=1))
        outages, dark, o_start, held = (), None, None, []
        if args.outage_ist and k == 0:
            hhmm, minutes = args.outage_ist.split(",")
            h, m = (int(x) for x in hhmm.split(":"))
            o_start = d0 + pd.Timedelta(hours=h, minutes=m) - pd.Timedelta(hours=5, minutes=30)      # IST -> UTC
            outages = (Outage(o_start, o_start + pd.Timedelta(minutes=int(minutes))),)
            if args.radio_dark:
                dark = (o_start - pd.Timedelta(minutes=15), o_start + pd.Timedelta(minutes=int(minutes) + 30))
            print(f"  an unplanned outage is scripted for {args.outage_ist} IST (minutes) on {day}"
                  + (", with the sensors' radio dark" if dark else ""), flush=True)

        def pace(t: pd.Timestamp, day=day, nxt=nxt, last=(k == args.days - 1)) -> None:
            """Real time gives the cloud hours for its jobs; the simulated clock gives it seconds. Hold the world at 14:15
            until tomorrow's plan is drafted and at 18:15 until it is approved, as hours would have; and a moment after a
            scripted outage begins, until the DISCOM's card for it exists (it should while the outage is still going)."""
            if o_start is not None and not held and t >= o_start + pd.Timedelta(minutes=15):
                held.append(t)
                wait_for(lambda: outage_card(run_id), f"an outage card for {run_id}", args.wait_s)
                print(f"  the DISCOM has been told about the outage at {t} (15 min in), while it is still going.", flush=True)
            if last:
                return
            if t == pd.Timestamp(day, tz="UTC") + pd.Timedelta(hours=14, minutes=15):
                wait_for(lambda: plan_state(nxt)[0] > 0, f"a draft plan for {nxt}", args.wait_s)
            elif t == pd.Timestamp(day, tz="UTC") + pd.Timedelta(hours=18, minutes=15):
                wait_for(lambda: plan_state(nxt)[0] > 0 and plan_state(nxt)[0] == plan_state(nxt)[1],
                         f"approval of {nxt}", args.wait_s)

        print(f"\nplaying {day} as {run_id}: the gateway starts the day itself on the first tick", flush=True)
        run_day(conn, run_id, True, day, scenario, feeder, net, net_load, true_load, None, {}, devices,
                np.random.default_rng(scenario["sim"]["seed"] + 100), live_driven=True, fresh_packs=(k == 0),
                on_interval=pace, outages=outages, radio_dark=dark)
        print(f"{run_id} played", flush=True)


if __name__ == "__main__":
    main()
