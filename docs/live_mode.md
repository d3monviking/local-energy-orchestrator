# Running LEO live, and running it against the simulated world

The same code runs both ways. Only two things differ: where **time** comes from and where the **world** comes from.

| | demo recording (`python -m sim.loop`) | live code against the simulated world (`sim.live_world`) | real |
|---|---|---|---|
| time | the clock service, driven by the script | the clock service, accelerated | the system clock (`GATEWAY_CLOCK=system`, `LEO_TIME=system`) |
| who starts the day, plans, approves | the script | the gateway (`GATEWAY_AUTO_DAY=1`), the cloud's `scheduler`, and a demo auto-approve | the gateway, the scheduler, **the operator** |
| the world (sensors, batteries, grid) | simulated | simulated | field devices |
| the data the day-ahead job needs | the simulated world | the simulated world (`sim/world_inputs.py`) | meter history (MDM / India Energy Stack) and a weather forecast service |

## The gateway (`gateway/service.py`)

| setting | meaning |
|---|---|
| `GATEWAY_CLOCK=mqtt` (default) | acts on ticks published by the clock service (the simulation) |
| `GATEWAY_CLOCK=system` | keeps time itself (`gateway/clock.py`): a control tick at every 15-minute boundary, 30 s after it (`GATEWAY_TICK_GRACE_S`) so that the boundary's sensor uplinks have arrived; an immediate tick when a sensor reports power failing or returning; the outage logic every 60 s outside normal mode; a heartbeat to the cloud every 60 s |
| `GATEWAY_AUTO_DAY=1` (default with `system`) | starts each day by itself as `live-<date>`: under control if the plan is approved, otherwise recording only (the batteries stay idle) and upgraded to control as soon as a plan is approved; rolls over after the day's closing tick; from 23:30 IST keeps tomorrow's approved plan on its own disk so midnight does not depend on the cloud; registers its own run so what it records always has a run to belong to |
| `GATEWAY_POLICY` | how the battery relates to the approved plan: `hybrid` (default), `plan`, `resolve` (docs/battery_plan_vs_live.md) |

## The cloud's scheduler (`python -m cloud.scheduler`)

* **day-ahead** from 19:30 IST: forecast the next day and write the plan as a draft (`cloud/jobs/day_ahead.py`). A day
  that was missed is planned late rather than never. Idempotent.
* **approve**, only with `LEO_AUTO_APPROVE=1` (demos and soak tests): stands in for the operator's click at 23:30 IST. Off
  by default: a human approves, and an unapproved day runs idle.
* **alerts**: turns the gateway's events into household alerts every few seconds.
* `LEO_TIME=system|mqtt`, `LEO_WORLD=module:Class` (the data provider; default `sim.world_inputs:WorldInputs`).

With `LEO_TIME=system` an approval is stamped with the time it was made; with `mqtt` (simulated time) at the 23:30 IST slot.

## Exercising the live path at accelerated speed

```
docker compose up -d                                   # with GATEWAY_AUTO_DAY=1 on the gateway
LEO_TIME=mqtt LEO_AUTO_APPROVE=1 python -m cloud.scheduler &
python -m sim.live_world --date 2026-04-27 --days 2    # the world only: sensors, battery physics, the clock
```

The simulator never plans, approves, starts or stops anything here. Needs the stack's clock service paused (the
simulator does that) and no one else moving it.

## What has been verified, and how

Not a claim about real hardware: the world is simulated. Against the simulated world, with the gateway starting its own
days and the cloud's scheduler planning and (demo) approving, two consecutive live days (`live-2026-04-27`, `-28`) were played
at accelerated speed with 0 missed acknowledgements:

* the live day-ahead job produced a plan identical, row for row, to the recording script's plan for the same day;
* the gateway started each day under control on the first tick, rolled over at the closing tick, and recorded all 288
  dispatch rows of each day including the first interval; the second day's plan assumed the batteries would start at 15%
  and they did;
* the battery followed the approved plan (mean difference 0.03 and 0.02 kW; 9 and 6 deliberate adjustments);
* a plan approved late (after midnight) is picked up mid-day: the day records first, then goes under control.

The live runs found five defects that the unit tests had not: a retry throttle that stayed blocked when time went
backwards, the first interval of a day lost at the rollover, a day-ahead plan built on the wrong start-of-day charge, a
stray day started from the demo clock's free-running time, and an approval stamped at the demo's fixed slot. All are
fixed and covered by tests (`tests/test_gateway_live.py`, `tests/test_scheduler.py`, `tests/test_day_ahead_job.py`).

The system clock path (`GATEWAY_CLOCK=system`) is tested with a fake clock (`gateway/clock.py`); it has not been run
for a real quarter-hour against real sensors.

## What is still not live

* The data provider is the simulated world: real meter history and a weather forecast service are not connected, and
  the model is retrained only when the provider is loaded (no weekly retrain).
* The alert job runs in the scheduler; DISCOM escalation (recommendations and the webhook) is still computed after the
  fact, not triggered live. See the work plan.
* Nothing consumes the gateway's heartbeat yet, so no one is alerted if it stops.
* The gateway's REST endpoints, MQTT and the demo switches (`/link`, `/admin/simulate_restart`) are unauthenticated.
