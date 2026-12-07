"""gateway/service.py — the LEO edge gateway (Architecture: C4, C6, C7, C9).

The process that would run on the Raspberry Pi-class box at the battery
site. It needs no internet: everything it uses arrives from LEO's own
devices or was put in the local store by the day-ahead job.

  in   MQTT   leo/sensor/{devEUI}/up      voltage uplinks (+ busbar CT)       -> C4 ingest
       MQTT   leo/sensor/{devEUI}/event   power-fail / restore, immediate     -> C9
       MQTT   leo/clock/tick              time; a 15-min boundary runs C7
       Modbus inverters 1-3               SoC, power actually flowed, grid state
       Modbus premise meters              backup energy and current per premise
       REST   POST /notices/load_shedding DISCOM schedule (relayed by the cloud)
       DB     plan (approved), forecast   the day-ahead plan and its P50
  out  Modbus inverters                   mode, setpoint, watchdog
       Modbus premise meters              backup current limits
       DB     sensor_reading, battery_telemetry, dispatch, mode_transition,
              event, premise_meter
       MQTT   leo/gateway/ack, leo/gateway/heartbeat

Only an APPROVED plan is executed: a run whose plan has not been approved
in the operator console is refused, and the inverters stay idle.

A run is started with POST /runs/start. `control: false` is shadow mode
(roadmap phase 1, and the no-LEO baseline): ingest and record, command
nothing.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
from concurrent.futures import Future
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date as date_cls
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
import paho.mqtt.client as mqtt
import psycopg2
import psycopg2.extras
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from gateway.clock import SystemClock
from gateway.controller import DEFAULT_POLICY, PHASES, Controller, TickOutput
from gateway.devices import DeviceError, Inverters, PremiseMeters
from gateway.ingest import IngestError, Ingestor, SupplyClock
from gateway.registry import Registry, load_registry
from gateway.orchestrator.design import FINAL_DESIGN
from gateway.store import Buffer, Uplink

log = logging.getLogger("leo.gateway")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(name)s %(levelname)s %(message)s")

GATEWAY_ID = os.environ.get("GATEWAY_ID", "gw-01")
MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
INVERTER_HOST = os.environ.get("INVERTER_HOST", "localhost")
INVERTER_PORT = int(os.environ.get("INVERTER_PORT", "5020"))
METER_HOST = os.environ.get("METER_HOST", "localhost")
METER_PORT = int(os.environ.get("METER_PORT", "5021"))
# Inverters fall back to idle if the gateway goes quiet: two control
# intervals, so one lost write keeps the last setpoint, a dead gateway
# leaves the blocks safe ("run their last plan, then safe default").
WATCHDOG_S = int(os.environ.get("INVERTER_WATCHDOG_S", "1800"))

TOPIC_UPLINK = "leo/sensor/+/up"
TOPIC_EVENT = "leo/sensor/+/event"
TOPIC_TICK = "leo/clock/tick"
TOPIC_ACK = "leo/gateway/ack"
TOPIC_HEARTBEAT = "leo/gateway/heartbeat"

INTERVAL = timedelta(minutes=15)

# The gateway's own disk: everything it records waits here until the cloud
# has it (gateway/store.py), so control never depends on the cloud link.
BUFFER_PATH = os.environ.get("GATEWAY_BUFFER_PATH", "gateway_buffer.sqlite")
# A day started from the cached plan (cloud unreachable) is refused if the cache is older than this: the
# operator may have withdrawn the plan since, and an offline gateway cannot know.
CACHE_MAX_AGE_H = float(os.environ.get("GATEWAY_CACHE_MAX_AGE_H", "48"))
# A restarted gateway resumes the day from its checkpoint only if it is this fresh.
RESUME_MAX_AGE_H = float(os.environ.get("GATEWAY_RESUME_MAX_AGE_H", "6"))
# How often (wall seconds, link up) the gateway re-checks that the plan it is executing is still approved.
PLAN_CHECK_S = float(os.environ.get("GATEWAY_PLAN_CHECK_S", "5"))
# A sensor timestamp further ahead of the gateway's clock than this is rejected as clock skew.
MAX_CLOCK_AHEAD = timedelta(minutes=20)
# Where time comes from. "mqtt": ticks published by the clock service (the simulation drives the day, and the demo's
# recording script starts each day and approves its plan). "system": the gateway keeps time itself from the system
# clock, starts each day on its own and picks up the approved plan (gateway/clock.py): how it runs on a real box.
CLOCK = os.environ.get("GATEWAY_CLOCK", "mqtt")
AUTO_DAY = os.environ.get("GATEWAY_AUTO_DAY", "1" if CLOCK == "system" else "0") == "1"
TICK_GRACE_S = float(os.environ.get("GATEWAY_TICK_GRACE_S", "30"))      # wait for the boundary's sensor uplinks
C9_PERIOD_S = float(os.environ.get("GATEWAY_C9_PERIOD_S", "60"))        # outage logic cadence outside normal mode
HEARTBEAT_S = float(os.environ.get("GATEWAY_HEARTBEAT_S", "60"))
INVERTER_POLL_S = float(os.environ.get("GATEWAY_INVERTER_POLL_S", "10"))   # how often the inverters' own grid reading is looked at
PREFETCH_FROM_UTC_HOUR = int(os.environ.get("GATEWAY_PREFETCH_FROM_UTC_HOUR", "18"))   # 23:30 IST: the plan is approved
AUTO_DAY_RETRY_S = float(os.environ.get("GATEWAY_AUTO_DAY_RETRY_S", "60"))
# How the battery relates to the approved plan: plan | resolve | hybrid (gateway/controller.py).
BATTERY_POLICY = os.environ.get("GATEWAY_POLICY", DEFAULT_POLICY)


def db_connect():
    return psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"), port=int(os.environ.get("POSTGRES_PORT", "5432")),
        user=os.environ.get("POSTGRES_USER", "leo"), password=os.environ.get("POSTGRES_PASSWORD", "leo"),
        dbname=os.environ.get("POSTGRES_DB", "leo"), connect_timeout=3,
        # a network that silently drops packets must not hang the uplink thread for minutes: give up on a
        # dead connection after 15 s, and on a query that runs for 30 s
        keepalives=1, keepalives_idle=10, keepalives_interval=5, keepalives_count=3,
        tcp_user_timeout=15000, options="-c statement_timeout=30000",
    )


def plan_is_approved(conn, plan_run_id: str, plan_date: date_cls) -> bool:
    """True if every interval of the plan is approved (the operator has neither withdrawn nor rejected it)."""
    with conn.cursor() as cur:
        cur.execute("""SELECT count(*), count(*) FILTER (WHERE approved_at IS NULL) FROM plan
                       WHERE run_id = %s AND plan_date = %s""", (plan_run_id, plan_date))
        total, unapproved = cur.fetchone()
    conn.rollback()            # a read: do not leave a transaction open on a long-lived connection
    return total > 0 and unapproved == 0


def is_boundary(ts: datetime) -> bool:
    return ts.second == 0 and ts.microsecond == 0 and ts.minute % 15 == 0


class PlanNotApproved(RuntimeError):
    pass


class CloudUnavailable(RuntimeError):
    """The cloud is unreachable and nothing for this run is cached locally."""


@dataclass
class Run:
    run_id: str
    plan_date: date_cls
    control: bool
    day_start: datetime
    day_end: datetime
    registry: Registry
    controller: Optional[Controller] = None
    plan_kw: dict = field(default_factory=dict)
    inverters: Optional[Inverters] = None
    meters: Optional[PremiseMeters] = None
    last_tick: Optional[datetime] = None
    pending: dict = field(default_factory=dict)        # phase -> (planned_kw, Decision)
    energy_kwh: dict = field(default_factory=dict)     # phase -> grid-port kWh this interval
    islanded_in_interval: set = field(default_factory=set)
    meter_kwh: dict = field(default_factory=dict)      # household -> cumulative kWh at last read
    soc: dict = field(default_factory=dict)
    plan_run_id: str = ""
    start_key: str = ""                                # where the start-up bundle is cached (for resume)
    blind_in_interval: bool = False                    # the inverters were unreachable for part of this interval
    halted: bool = False                               # the plan was withdrawn: hold the batteries at 0 kW
    halt_reason: str = ""
    notice_ids: set = field(default_factory=set)       # load-shedding notices this run has dealt with (gateway pulls them)
    notice_cancelled: set = field(default_factory=set)
    line_clear_seen: dict = field(default_factory=dict)  # line_clear id -> "on" / "off": what this run has applied
    supply_clock: SupplyClock = field(default_factory=SupplyClock)   # newest report wins, per sensor
    transition_ts: set = field(default_factory=set)    # mode_transition has one row per (run, instant)


class Gateway:
    def __init__(self) -> None:
        self.jobs: "queue.Queue[tuple]" = queue.Queue()
        self.run: Optional[Run] = None
        self.ingestor: Optional[Ingestor] = None
        self.conn = None
        self.mqtt: Optional[mqtt.Client] = None
        self.mqtt_connected = False
        self.ticks_seen = 0
        self.last_error: Optional[str] = None
        self.buffer = Buffer(BUFFER_PATH, int(os.environ.get("GATEWAY_BUFFER_MAX_ROWS", "500000")))
        self.clock: Optional[SystemClock] = None
        self._event_pending = False
        self._auto_day_busy = False
        self._last_day_try: Optional[datetime] = None      # in the clock's own time, real or simulated
        self._last_prefetch: Optional[datetime] = None
        self._last_auto_submit = 0.0
        self._last_heartbeat = 0.0
        self._last_cloud_beat = -1e9
        self._last_inv_poll = 0.0
        self._poll_busy = False
        self.uplink = Uplink(self.buffer, db_connect, periodic=self._periodic, periodic_every_s=PLAN_CHECK_S)
        self._watch_conn = None
        self._worker = threading.Thread(target=self._work, name="gateway-worker", daemon=True)

    # ---- plumbing ---------------------------------------------------------

    def start(self) -> None:
        self._worker.start()
        self.uplink.start()
        self.submit(self._resume)          # a gateway that restarted mid-day takes the day back over
        if CLOCK == "system":
            self.clock = SystemClock(lambda ts: self.submit(self._handle_tick, ts), grace_s=TICK_GRACE_S,
                                     c9_period_s=C9_PERIOD_S, needs_c9=self._needs_c9,
                                     event_pending=lambda: self._event_pending, clear_event=self._clear_event,
                                     on_time=self._on_time)
            self.clock.start()
        # A persistent session: while this process is down or reconnecting, the broker keeps the QoS 1
        # messages (sensor events, clock ticks) addressed to it and delivers them, in order, on return.
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"leo-{GATEWAY_ID}", clean_session=False)
        client.on_connect = self._on_connect
        client.on_disconnect = lambda *a, **k: setattr(self, "mqtt_connected", False)
        client.on_message = self._on_message
        client.reconnect_delay_set(1, 10)
        client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=30)
        client.loop_start()
        self.mqtt = client

    def stop(self) -> None:
        if self.clock is not None:
            self.clock.stop()
        self.uplink.stop()
        if self.mqtt is not None:
            self.mqtt.loop_stop()
            self.mqtt.disconnect()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        self.mqtt_connected = True
        # Sensor messages are queued by the broker while this gateway is down (QoS 1): each is a fact it must not miss. Clock
        # ticks are not (QoS 0): only the latest matters, and a replay of hours of old ticks would be worse than none.
        client.subscribe([(TOPIC_UPLINK, 1), (TOPIC_EVENT, 1), (TOPIC_TICK, 0)])
        log.info("MQTT connected to %s:%s", MQTT_HOST, MQTT_PORT)

    def _on_message(self, client, userdata, msg) -> None:
        # Never work in paho's network thread: queue it, in arrival order,
        # behind anything already waiting.
        if msg.topic == TOPIC_TICK:
            if CLOCK == "mqtt":
                self.submit(self._on_tick, msg.payload)
        elif msg.topic.endswith("/up"):
            self.submit(self._on_uplink, msg.topic, msg.payload)
        elif msg.topic.endswith("/event"):
            self.submit(self._on_event, msg.topic, msg.payload)

    def submit(self, fn, *args) -> Future:
        fut: Future = Future()
        self.jobs.put((fn, args, fut))
        return fut

    def call(self, fn, *args, timeout: float = 60.0):
        return self.submit(fn, *args).result(timeout=timeout)

    def _work(self) -> None:
        while True:
            fn, args, fut = self.jobs.get()
            try:
                fut.set_result(fn(*args))
            except Exception as exc:  # one bad message must not stop the gateway
                if not isinstance(exc, (IngestError, PlanNotApproved, LookupError)):
                    log.exception("gateway job %s failed", getattr(fn, "__name__", fn))
                self.last_error = f"{type(exc).__name__}: {exc}"
                fut.set_exception(exc)
                if self.conn is not None:
                    try:
                        self.conn.rollback()
                    except Exception:
                        self.conn = None

    def _db(self):
        """The cloud database, for day start only. Control never uses it."""
        if not self.uplink.link_up:
            raise psycopg2.OperationalError("cloud link is cut (simulated)")
        if self.conn is None or self.conn.closed:
            self.conn = db_connect()
        return self.conn

    def _emit(self, table: str, **row) -> None:
        """Record a row locally; the uplink delivers it to the cloud."""
        self.buffer.add(table, row)

    def _publish(self, topic: str, payload: dict) -> None:
        if self.mqtt is not None:
            self.mqtt.publish(topic, json.dumps(payload, default=str), qos=1)

    # ---- runs -------------------------------------------------------------

    def _fetch_start(self, run_id: str, plan_date: date_cls, plan_run_id: Optional[str],
                     forecast_run_id: Optional[str], control: bool, require_run: bool = True) -> dict:
        """Everything the day needs from the cloud, read once: the registry and,
        under control, the approved plan and its forecast."""
        conn = self._db()
        cur = conn.cursor()
        if require_run:
            cur.execute("SELECT 1 FROM run WHERE run_id = %s", (run_id,))
            if cur.fetchone() is None:
                raise LookupError(f"run {run_id!r} is not registered")
        bundle = {"registry": load_registry(conn)}
        if control:
            plan_run_id = plan_run_id or run_id
            day_start = datetime.combine(plan_date, datetime.min.time(), tzinfo=timezone.utc)
            cur.execute("""SELECT phase::text, ts_end, setpoint_kw, approved_at, approved_by,
                                  price_shift_kw, limit_kw, charge_limit_kw FROM plan
                           WHERE run_id = %s AND plan_date = %s ORDER BY phase, ts_end""", (plan_run_id, plan_date))
            rows = cur.fetchall()
            for p in PHASES:
                ph = [r for r in rows if r[0] == p]
                if len(ph) != 96:
                    raise PlanNotApproved(f"no complete plan for phase {p} on {plan_date} under run {plan_run_id!r}")
                if any(r[3] is None for r in ph):
                    raise PlanNotApproved(f"the plan for phase {p} on {plan_date} has not been approved")
            cur.execute("""SELECT phase::text, ts_end, p50_kw FROM forecast
                           WHERE run_id = %s AND model = 'net_load' AND ts_end > %s AND ts_end <= %s
                           ORDER BY phase, ts_end""",
                        (forecast_run_id or plan_run_id, day_start, day_start + timedelta(days=1)))
            frows = cur.fetchall()
            p50 = {p: np.array([r[2] for r in frows if r[0] == p]) for p in PHASES}
            if any(len(v) != 96 for v in p50.values()):
                raise LookupError(f"no day-ahead forecast for {plan_date} under run {forecast_run_id or plan_run_id!r}")
            bundle.update(plan_rows=rows, p50=p50)
        cur.close()
        return bundle

    @staticmethod
    def _start_key(run_id, plan_date, plan_run_id, forecast_run_id, control) -> str:
        return f"start:{run_id}:{plan_date}:{plan_run_id}:{forecast_run_id}:{control}"

    def _start_run(self, run_id: str, plan_date: date_cls, plan_run_id: Optional[str],
                   forecast_run_id: Optional[str], control: bool, require_run: bool = True) -> dict:
        key = self._start_key(run_id, plan_date, plan_run_id, forecast_run_id, control)
        from_cache = False
        try:
            bundle = self._fetch_start(run_id, plan_date, plan_run_id, forecast_run_id, control, require_run)
            bundle["cached_at"] = time.time()
            self.buffer.put_cache(key, bundle)         # only an approved plan is ever cached
            self.buffer.put_cache("registry", bundle["registry"])
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
            bundle = self.buffer.get_cache(key)
            if bundle is None and not control:         # a day that only records needs just what the site is made of
                reg = self.buffer.get_cache("registry")
                bundle = None if reg is None else {"registry": reg, "cached_at": time.time()}
            if bundle is None:
                raise CloudUnavailable(f"cloud unreachable and run {run_id!r} was never cached here: {exc}")
            age_h = (time.time() - bundle.get("cached_at", 0)) / 3600
            if control and age_h > CACHE_MAX_AGE_H:
                raise CloudUnavailable(f"cloud unreachable and the plan cached for {run_id!r} is {age_h:.0f} h old "
                                       f"(limit {CACHE_MAX_AGE_H:.0f} h): it may have been withdrawn since")
            from_cache = True
            log.warning("cloud unreachable: starting run %s from the plan cached on this gateway", run_id)
        registry = bundle["registry"]
        self.ingestor = Ingestor(registry.sensors)
        day_start = datetime.combine(plan_date, datetime.min.time(), tzinfo=timezone.utc)
        run = Run(run_id=run_id, plan_date=plan_date, control=control, day_start=day_start,
                  day_end=day_start + timedelta(days=1), registry=registry,
                  plan_run_id=plan_run_id or run_id, start_key=key)
        summary = {"run_id": run_id, "plan_date": plan_date.isoformat(), "control": control,
                   "started_from_cache": from_cache}
        if control:
            rows = bundle["plan_rows"]
            for p in PHASES:
                run.plan_kw[p] = np.array([r[2] for r in rows if r[0] == p])
            dvdp = registry.voltage_sensitivity()
            run.controller = Controller(registry.blocks, registry.sensors, registry.premises,
                                        registry.nominal_v_ln, registry.v_limit_pct, dvdp, policy=BATTERY_POLICY,
                                        homes=registry.homes, island_kw_home=FINAL_DESIGN.get("island_kw_home", 0.0))
            # The final design's live controls (contracts/migrations/007): None where the plan does not use them.
            col = lambda p, k: [r[k] if len(r) > k else None for r in rows if r[0] == p]
            price = {p: col(p, 5) for p in PHASES}
            run.controller.start_day(
                plan_date, bundle["p50"], plan_kw=run.plan_kw,
                price_shift_kw={p: v for p, v in price.items() if all(x is not None for x in v)},
                limit_kw={p: col(p, 6)[0] for p in PHASES if col(p, 6)[0] is not None},
                charge_limit_kw={p: [float("nan") if x is None else x for x in col(p, 7)] for p in PHASES})
            run.inverters = Inverters(INVERTER_HOST, INVERTER_PORT, registry.unit_by_phase)
            run.meters = PremiseMeters(METER_HOST, METER_PORT, registry.meter_unit_by_household)
            for h in registry.premises["household_id"]:
                run.meters.set_limit(h, 0.0)
                run.meter_kwh[h] = run.meters.read_meter(h).backup_kwh
            for p in PHASES:
                run.inverters.idle(p)
            summary.update({"approved_by": rows[0][4], "dvdp_pu_per_kw": dvdp,
                            "planned_discharge_kwh": {p: float(np.clip(run.plan_kw[p], 0, None).sum() * 0.25) for p in PHASES}})
        self.run = run
        self._checkpoint(run)
        log.info("run %s started (%s, %s)", run_id, plan_date, "control" if control else "shadow")
        return summary

    def _stop_run(self, drain: bool = True) -> dict:
        run, self.run = self.run, None
        if run is None:
            return {"stopped": None}
        if run.control:
            for p in PHASES:
                try:
                    run.inverters.idle(p)
                except DeviceError as exc:
                    log.warning("could not idle %s on stop: %s", p, exc)
            run.inverters.close()
            run.meters.close()
        self.buffer.delete_cache("checkpoint")
        drained = self.uplink.drain(float(os.environ.get("GATEWAY_STOP_DRAIN_S", "30")) if drain else 0.0)
        log.info("run %s stopped (%s)", run.run_id, "all rows delivered to the cloud" if drained
                 else f"{self.buffer.pending()} row(s) still waiting for the cloud link")
        return {"stopped": run.run_id, "cloud_rows_pending": self.buffer.pending()}

    def _notice(self, notice_ts: datetime, start: datetime, end: datetime, reason: str) -> dict:
        run = self._require_control()
        out = run.controller.announce_load_shedding(notice_ts, start, end, reason)
        self._persist(run, out)
        return {"mode": run.controller.mode.mode, "reserve_soc": run.controller.notice.reserve_soc}

    def _require_control(self) -> Run:
        if self.run is None or not self.run.control:
            raise LookupError("no run under LEO control")
        return self.run

    # ---- ingestion (C4) ---------------------------------------------------

    def _not_after(self) -> Optional[datetime]:
        """Latest plausible sensor timestamp: the gateway's own time (the last clock tick) plus a margin."""
        run = self.run
        return None if run is None or run.last_tick is None else run.last_tick + MAX_CLOCK_AHEAD

    def _on_uplink(self, topic: str, payload: bytes) -> None:
        if self.ingestor is None:
            return
        up = self.ingestor.uplink(topic, payload, self._not_after())
        run = self.run
        if up is None or run is None:
            return
        if run.controller is not None and run.supply_clock.accept(up.sensor_id, up.batch_end):
            run.controller.set_supply(up.sensor_id, up.supply_present)
        if run.day_start <= up.batch_end <= run.day_end:
            self._emit("sensor_reading", run_id=run.run_id, sensor_id=up.sensor_id, ts_end=up.batch_end,
                       voltage_v=up.mean_voltage_v, supply_present=up.supply_present, active_power_kw=up.active_power_kw)

    def _on_event(self, topic: str, payload: bytes) -> None:
        if self.ingestor is None:
            return
        ev = self.ingestor.event(topic, payload, self._not_after())
        run = self.run
        if run is None:
            return
        if CLOCK == "system":
            self._event_pending = True     # the gateway's clock runs the outage logic at once (gateway/clock.py)
        # a late event is still recorded (it happened) but must not undo newer state
        if run.controller is not None:
            if run.supply_clock.accept(ev.sensor_id, ev.ts):
                run.controller.set_supply(ev.sensor_id, ev.kind == "power_restore")
            else:
                log.warning("ignoring stale %s from %s stamped %s", ev.kind, ev.sensor_id, ev.ts)
        if ev.kind == "power_fail" and run.day_start <= ev.ts <= run.day_end:
            self._emit("event", run_id=run.run_id, ts=ev.ts, kind="power_fail", scope=f"phase:{ev.phase}", source="sensor",
                       payload=json.dumps({"sensor_id": ev.sensor_id, "placement": ev.placement,
                                           "last_voltage_v": ev.last_voltage_v}))

    # ---- the control tick (C7 at boundaries, C9 always) -------------------

    def _on_tick(self, payload: bytes) -> None:
        try:
            ts = datetime.fromisoformat(payload.decode().strip().strip('"').replace("Z", "+00:00"))
        except ValueError:
            log.warning("unparseable tick %r", payload)
            return
        self._handle_tick(ts)

    def _handle_tick(self, ts: datetime) -> None:
        """One tick of time, from the clock service or the gateway's own clock."""
        if AUTO_DAY and CLOCK == "mqtt":
            self._auto_day(ts)          # no system clock thread in this mode: the ticks are the only time there is
        self._process_tick(ts)
        if AUTO_DAY and CLOCK == "mqtt":
            self._auto_day(ts)          # that may have been a day's closing tick: the next day starts on it, not 15 min later

    def _process_tick(self, ts: datetime) -> None:
        self.ticks_seen += 1
        run = self.run
        if run is None or not (run.day_start <= ts <= run.day_end):
            return  # free-running clock outside any run, or a stale tick
        if run.last_tick is not None and ts < run.last_tick:
            return
        if run.last_tick is not None and ts == run.last_tick:
            self._ack(run, ts)  # a repeat of a tick already handled
            return
        seg_h = (ts - run.last_tick).total_seconds() / 3600.0 if run.last_tick else 0.0
        if run.control:
            self._control_tick(run, ts, seg_h)
        run.last_tick = ts
        self.uplink.wake.set()
        self._checkpoint(run)       # before the ack: whatever the sim waits for is already safe on disk
        self._ack(run, ts)

    def _ack(self, run: Run, ts: datetime) -> None:
        mode = run.controller.mode.mode if run.controller else "shadow"
        self._publish(TOPIC_ACK, {"tick": ts.isoformat(), "run_id": run.run_id, "mode": mode})
        self._publish(TOPIC_HEARTBEAT, {"gateway_id": GATEWAY_ID, "ts": ts.isoformat(), "run_id": run.run_id,
                                        "mode": mode})

    def _control_tick(self, run: Run, ts: datetime, seg_h: float) -> None:
        ctl = run.controller
        if run.last_tick is not None and ts - run.last_tick > INTERVAL:
            # Ticks were missed (gateway down, clock service stalled): the battery's power over the gap is
            # unknown, so do not book it as one long interval of the latest reading. The interval gets no
            # dispatch row, an honest gap.
            log.warning("no clock tick between %s and %s: that interval is recorded as a gap", run.last_tick, ts)
            seg_h = 0.0
            run.blind_in_interval = True
        try:
            tel = {p: run.inverters.read_telemetry(p) for p in PHASES}
        except DeviceError as exc:
            # Blind this tick: nothing can be commanded (the inverters ride their watchdog: last
            # setpoint, then idle) and no telemetry or dispatch is recorded for it. Everything that
            # does not need the inverters carries on: the sensors still show an outage, and the
            # controller must still react to one and say so.
            log.error("inverter telemetry unavailable at %s: %s", ts, exc)
            tel = {}
            run.blind_in_interval = True
        for p in tel:
            t = tel[p]
            ctl.set_inverter_grid(p, bool(t.grid_present))     # the wired signal, beside the radio sensors (the tick runs the outage logic anyway)
            run.soc[p] = t.soc
            run.energy_kwh[p] = run.energy_kwh.get(p, 0.0) + t.power_kw * seg_h
            self._emit("battery_telemetry", run_id=run.run_id, block_id=f"BATT-{p}", ts=ts, soc=t.soc,
                       power_kw=t.power_kw, voltage_v=t.voltage_v, grid_present=t.grid_present, alarm_bits=t.alarm_bits)
        run.islanded_in_interval |= set(ctl.islanded_phases())

        boundary = is_boundary(ts)
        if boundary and run.pending:
            self._finalize_interval(run, ts)
        if boundary:
            self._read_meters(run, ts)

        soc = {p: run.soc.get(p, ctl.blocks[p].soc_min) for p in PHASES}   # last known; unknown counts as empty
        out = ctl.on_tick(ts, soc)
        self._persist(run, out)
        run.islanded_in_interval |= set(ctl.islanded_phases())

        i = ctl.interval_index(ts) if boundary else None
        if i is not None:
            ing, nom = self.ingestor, run.registry.nominal_v_ln
            decisions = ctl.decide(
                i, load_kw={p: ing.phase_load_kw(p, ts) for p in PHASES},
                busbar_v_pu={p: ing.voltage_pu("busbar", p, nom) for p in PHASES},
                far_end_v_pu={p: ing.voltage_pu("far_end", p, nom) for p in PHASES},
                soc=soc)
            for p, d in decisions.items():
                if d.mode != "backup":
                    try:
                        run.inverters.command(p, 0.0 if run.halted else d.setpoint_kw, WATCHDOG_S)
                    except DeviceError as exc:
                        log.error("setpoint to %s failed: %s", p, exc)
                run.pending[p] = (float(run.plan_kw[p][i]), d)
            run.energy_kwh = {p: 0.0 for p in PHASES}
            run.islanded_in_interval = set(ctl.islanded_phases())
            run.blind_in_interval = False       # a new interval starts clean

    def _finalize_interval(self, run: Run, ts_end: datetime) -> None:
        """The dispatch row for the interval that just ended: what was
        planned, what actually flowed (from the inverter's own telemetry),
        the SoC it ended on, and why. An interval during which the inverters were unreachable gets no
        row: the gateway did not see what flowed, and the record says so by having a gap."""
        if run.blind_in_interval:
            run.pending, run.blind_in_interval = {}, False
            return
        for p, (planned_kw, d) in run.pending.items():
            mode = "backup" if p in run.islanded_in_interval else d.mode
            self._emit("dispatch", run_id=run.run_id, block_id=f"BATT-{p}", ts_end=ts_end, setpoint_kw=planned_kw,
                       actual_kw=run.energy_kwh.get(p, 0.0) / 0.25, soc_after=run.soc[p], mode=mode,
                       rule_triggered=None if mode == "backup" else d.rule)
        run.pending = {}

    def _read_meters(self, run: Run, ts_end: datetime) -> None:
        backup_live = bool(run.islanded_in_interval)
        for h in run.registry.premises["household_id"]:
            try:
                m = run.meters.read_meter(h)
            except DeviceError as exc:
                log.warning("premise meter %s unreadable: %s", h, exc)
                continue
            delta = max(0.0, m.backup_kwh - run.meter_kwh.get(h, m.backup_kwh))
            run.meter_kwh[h] = m.backup_kwh
            if backup_live or delta > 1e-6 or m.limit_active:
                self._emit("premise_meter", run_id=run.run_id, household_id=h, ts_end=ts_end, backup_kwh=delta,
                           current_a=m.current_a, limit_active=m.limit_active)

    def _persist(self, run: Run, out: TickOutput) -> None:
        for e in out.events:
            self._emit("event", run_id=run.run_id, ts=e.ts, kind=e.kind, scope=e.scope, source=e.source,
                       payload=json.dumps(e.payload, default=str))
        for tr in out.transitions:
            ts = tr.ts
            while ts in run.transition_ts:  # two transitions in one instant: keep both, in order
                ts += timedelta(seconds=1)
            run.transition_ts.add(ts)
            self._emit("mode_transition", run_id=run.run_id, ts=ts, from_mode=tr.from_mode, to_mode=tr.to_mode,
                       owner=tr.owner, reason=tr.reason)
        if out.premise_limits_a is not None and run.meters is not None:
            for h, amps in out.premise_limits_a.items():
                try:
                    run.meters.set_limit(h, amps)
                except DeviceError as exc:
                    log.error("backup limit for %s failed: %s", h, exc)
        if out.island_limit_w is not None and run.meters is not None:
            for p, w in out.island_limit_w.items():
                try:
                    run.meters.set_island_limit(p, w)
                except DeviceError as exc:
                    log.error("essential-supply limit for phase %s failed: %s", p, exc)

    # ---- live mode: the gateway runs its own day ---------------------------

    def _needs_c9(self) -> bool:
        run = self.run
        return run is not None and run.controller is not None and run.controller.mode.mode != "normal"

    def _clear_event(self) -> None:
        self._event_pending = False

    def _on_time(self, now: datetime) -> None:
        """Called by the gateway's clock once a second: a heartbeat for the cloud, and the day's housekeeping."""
        mono = time.monotonic()
        if mono - self._last_heartbeat >= HEARTBEAT_S:
            self._last_heartbeat = mono
            run = self.run
            self._publish(TOPIC_HEARTBEAT, {"gateway_id": GATEWAY_ID, "ts": now.isoformat(),
                                            "run_id": run.run_id if run else None,
                                            "mode": (run.controller.mode.mode if run and run.controller else "shadow"),
                                            "cloud_rows_waiting": self.buffer.pending(), "halted": bool(run and run.halted)})
        run = self.run
        if (run is not None and run.control and run.controller is not None and not self._poll_busy
                and mono - self._last_inv_poll >= INVERTER_POLL_S):
            self._last_inv_poll = mono
            self._poll_busy = True
            self.submit(self._poll_inverters)
        if AUTO_DAY and not self._auto_day_busy and mono - self._last_auto_submit >= 5.0:
            self._last_auto_submit = mono
            self._auto_day_busy = True
            self.submit(self._auto_day, now)

    def _poll_inverters(self) -> None:
        """Look at what the inverters say about the grid, between ticks. The radio sensors can be silent for reasons that
        have nothing to do with the grid (their own power, a storm); the inverters are wired. A change asks the clock for a
        tick at once so the outage logic acts on it."""
        try:
            run = self.run
            if run is None or run.controller is None or run.inverters is None:
                return
            changed = False
            for p in PHASES:
                try:
                    t = run.inverters.read_telemetry(p)
                except DeviceError:
                    return                                   # cannot see them: nothing learned
                changed |= run.controller.set_inverter_grid(p, bool(t.grid_present))
            if changed:
                self._event_pending = True
        finally:
            self._poll_busy = False

    def _auto_day(self, now: datetime) -> None:
        """Start, upgrade and end the gateway's days by itself (GATEWAY_AUTO_DAY): no one POSTs /runs/start."""
        try:
            today = now.date()
            run = self.run
            closed = run is not None and run.last_tick is not None and run.last_tick >= run.day_end
            if run is not None and run.plan_date < today and (
                    closed or now >= run.day_end + timedelta(seconds=2 * TICK_GRACE_S)):
                self._stop_run(drain=False)         # its closing tick has been processed (or never will be); do not wait for the cloud
                run = None
            if run is not None and run.plan_date > today:
                # The clock now says an earlier day than the one this gateway was running: it was set wrong (a box that booted
                # with a stale or future time) or has been stepped back. Time is the one thing the gateway cannot do without:
                # drop that day and start the one the clock now says, rather than ignore every tick until the calendar catches up.
                log.warning("the clock reads %s, before the day this gateway was running (%s): starting %s instead",
                            now.isoformat(), run.plan_date, today)
                self._stop_run(drain=False)
                run = None
            if run is None or (not run.control and run.plan_date == today):
                if self._waited(self._last_day_try, now, AUTO_DAY_RETRY_S):
                    self._last_day_try = now
                    self._start_live_day(today, now, upgrade=run is not None)
            if now.hour >= PREFETCH_FROM_UTC_HOUR and self._waited(self._last_prefetch, now, 600):
                self._last_prefetch = now
                self._prefetch(today + timedelta(days=1))
        except Exception:
            log.exception("automatic day handling failed")
        finally:
            self._auto_day_busy = False

    @staticmethod
    def _waited(last: Optional[datetime], now: datetime, seconds: float) -> bool:
        """Has `seconds` of the clock's time passed since `last`? Time that went backwards (a stepped system clock, a
        simulation restarting its day) counts as having waited: a retry must never stay blocked behind a later time."""
        if last is None:
            return True
        elapsed = (now - last).total_seconds()
        return elapsed < 0 or elapsed >= seconds

    def _start_live_day(self, today: date_cls, now: datetime, upgrade: bool = False) -> None:
        run_id = f"live-{today.isoformat()}"
        day_start = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
        if not upgrade:
            # The gateway registers its own day (the cloud's day-ahead job normally has already; this is a no-op then),
            # so that what it records always has a run to belong to, even if that job never ran.
            self._emit("run", run_id=run_id, scenario="live", leo_enabled=True, seed=0, sim_start=day_start,
                       sim_end=day_start + timedelta(days=1), notes="a live day, registered by the gateway")
        try:
            out = self._start_run(run_id, today, run_id, run_id, True, require_run=False)
            log.info("live day %s started under control, plan approved by %s", run_id, out.get("approved_by"))
            if now - day_start < timedelta(minutes=15):
                self._process_tick(day_start)      # the day's first interval still gets its decision
            return
        except (PlanNotApproved, LookupError) as exc:
            reason = f"no approved plan ({exc})"
        except CloudUnavailable as exc:
            reason = f"cloud unreachable, no cached plan ({exc})"
        if upgrade:
            return                                   # already recording; try again later
        log.warning("live day %s starts in shadow mode: %s. The batteries stay idle until a plan is approved.", run_id, reason)
        try:
            self._start_run(run_id, today, None, None, False, require_run=False)
        except CloudUnavailable as exc:
            log.error("live day %s cannot start at all: %s", run_id, exc)

    def _prefetch(self, day: date_cls) -> None:
        """Keep tomorrow's approved plan on the gateway's own disk, so that midnight does not depend on the cloud."""
        run_id = f"live-{day.isoformat()}"
        try:
            bundle = self._fetch_start(run_id, day, run_id, run_id, True, require_run=False)
        except (PlanNotApproved, LookupError, psycopg2.Error):
            return
        bundle["cached_at"] = time.time()
        self.buffer.put_cache(self._start_key(run_id, day, run_id, run_id, True), bundle)
        log.info("tomorrow's approved plan (%s) is cached on this gateway", run_id)

    # ---- resume after a restart -------------------------------------------

    CHECKPOINT_FIELDS = ("run_id", "plan_date", "control", "plan_kw", "last_tick", "pending", "energy_kwh",
                         "islanded_in_interval", "meter_kwh", "soc", "transition_ts", "supply_clock", "halted",
                         "halt_reason", "plan_run_id", "start_key", "controller", "blind_in_interval", "notice_ids",
                         "notice_cancelled", "line_clear_seen")

    def _checkpoint(self, run: Run) -> None:
        """Save what a restarted gateway needs to carry on this day: the controller's state and the
        interval in progress. (The registry and plan are already in the start-up cache.) Never lets a
        storage problem stop control."""
        try:
            state = {f: getattr(run, f) for f in self.CHECKPOINT_FIELDS}
            state.update(ingestor=self.ingestor.dynamic_state(), saved_at=time.time())
            self.buffer.put_cache("checkpoint", state)
        except Exception:
            log.exception("could not write the checkpoint")

    def _resume(self) -> dict:
        st = self.buffer.get_cache("checkpoint")
        if st is None:
            return {"resumed": False, "why": "no checkpoint"}
        age_h = (time.time() - st["saved_at"]) / 3600
        bundle = self.buffer.get_cache(st["start_key"])
        if age_h > RESUME_MAX_AGE_H or bundle is None:
            self.buffer.delete_cache("checkpoint")
            return {"resumed": False, "why": f"checkpoint too old ({age_h:.1f} h)" if bundle else "start-up cache missing"}
        day_start = datetime.combine(st["plan_date"], datetime.min.time(), tzinfo=timezone.utc)
        run = Run(day_start=day_start, day_end=day_start + timedelta(days=1), registry=bundle["registry"],
                  **{f: st[f] for f in self.CHECKPOINT_FIELDS if f in st})   # older checkpoints lack newer fields
        if run.control:     # reconnect to the devices without touching their state: they kept running meanwhile
            run.inverters = Inverters(INVERTER_HOST, INVERTER_PORT, run.registry.unit_by_phase)
            run.meters = PremiseMeters(METER_HOST, METER_PORT, run.registry.meter_unit_by_household)
        self.ingestor = Ingestor(run.registry.sensors)
        self.ingestor.restore_state(st["ingestor"])
        self.run = run
        log.warning("gateway restarted: resumed run %s from its checkpoint (last tick %s)", run.run_id, run.last_tick)
        return {"resumed": True, "run_id": run.run_id, "last_tick": run.last_tick.isoformat() if run.last_tick else None,
                "mode": run.controller.mode.mode if run.controller else "shadow"}

    def _simulate_restart(self) -> dict:
        """Demo/test: the process dies and comes back. Everything in memory is thrown away; only what is on
        the gateway's disk survives."""
        old, self.run, self.ingestor = self.run, None, None
        if old is not None and old.control:
            for dev in (old.inverters, old.meters):
                try:
                    dev.close()
                except Exception:
                    pass
        return self._resume()

    # ---- the plan must stay approved --------------------------------------

    def _periodic(self) -> None:
        """What the gateway asks the cloud, every few seconds while the link is up (on the uplink thread)."""
        for check in (self._watch_plan, self._watch_notices, self._watch_line_clear, self._send_heartbeat):
            try:
                check()
            except Exception as exc:                       # the cloud is unreachable or in a bad moment: nothing to learn
                log.debug("cloud check %s skipped: %s", check.__name__, exc)

    def _send_heartbeat(self) -> None:
        """A sign of life for the cloud (cloud/ops.py raises an alarm when these stop). Written straight to the cloud, not
        queued: only the latest matters, and a heartbeat that waited out an outage would say nothing true."""
        mono = time.monotonic()
        if mono - self._last_cloud_beat < HEARTBEAT_S:
            return
        run = self.run
        now = self._clock_now() or datetime.now(timezone.utc)
        if self._watch_conn is None or self._watch_conn.closed:
            self._watch_conn = db_connect()
        detail = {"clock": CLOCK, "policy": BATTERY_POLICY, "mqtt_connected": self.mqtt_connected,
                  "inverter_grid": dict(run.controller.inv_grid) if run and run.controller else None,
                  "rows_rejected": self.buffer.dead_count(), "local_write_failures": self.buffer.write_failures,
                  "last_error": self.last_error}
        try:
            with self._watch_conn.cursor() as cur:
                cur.execute("""INSERT INTO gateway_heartbeat (gateway_id, ts, received_at, run_id, mode, rows_waiting, halted, detail)
                               VALUES (%s,%s,now(),%s,%s,%s,%s,%s)
                               ON CONFLICT (gateway_id) DO UPDATE SET ts = EXCLUDED.ts, received_at = now(), run_id = EXCLUDED.run_id,
                                 mode = EXCLUDED.mode, rows_waiting = EXCLUDED.rows_waiting, halted = EXCLUDED.halted,
                                 detail = EXCLUDED.detail""",
                            (GATEWAY_ID, now, run.run_id if run else None,
                             run.controller.mode.mode if run and run.controller else ("shadow" if run else None),
                             self.buffer.pending(), bool(run and run.halted), psycopg2.extras.Json(detail)))
            self._watch_conn.commit()
        except Exception:
            self._watch_conn = None
            raise
        self._last_cloud_beat = mono

    def _clock_now(self) -> Optional[datetime]:
        if CLOCK == "system":
            return datetime.now(timezone.utc)
        run = self.run
        return run.last_tick if run is not None and run.last_tick is not None else None

    def _watch_notices(self) -> None:
        """Planned cuts the DISCOM has posted to the cloud (POST /api/discom/notices/load-shedding). The gateway pulls
        them, so it works behind a firewall and a notice posted while the link was down is picked up when it returns."""
        run = self.run
        now = self._clock_now()
        if run is None or run.controller is None or now is None:
            return
        if self._watch_conn is None or self._watch_conn.closed:
            self._watch_conn = db_connect()
        try:
            with self._watch_conn.cursor() as cur:
                cur.execute("""SELECT id, notice_ts, start_ts, end_ts, reason, cancelled_at, acked_at FROM shedding_notice
                               WHERE dt_id = (SELECT dt_id FROM neighbourhood WHERE id = %s) AND end_ts > %s ORDER BY id""",
                            (run.registry.dt_id, now))
                rows = cur.fetchall()
            self._watch_conn.rollback()
        except Exception:
            self._watch_conn = None
            raise
        todo = [r for r in rows if r[0] not in run.notice_ids or (r[5] is not None and r[0] not in run.notice_cancelled)]
        if todo:
            self.submit(self._apply_notices, run.run_id, todo)

    def _watch_line_clear(self) -> None:
        """BESCOM's line clearances on this LV network (POST /api/discom/line-clear). While one is in force the gateway
        never islands the network, so a lineman working on it cannot find it live from the battery side."""
        run = self.run
        if run is None or run.controller is None:
            return
        if self._watch_conn is None or self._watch_conn.closed:
            self._watch_conn = db_connect()
        try:
            with self._watch_conn.cursor() as cur:
                cur.execute("""SELECT id, ref, requested_by, released_at FROM line_clear
                               WHERE dt_id = (SELECT dt_id FROM neighbourhood WHERE id = %s)
                                 AND (released_at IS NULL OR release_acked_at IS NULL) ORDER BY id""",
                            (run.registry.dt_id,))
                rows = cur.fetchall()
            self._watch_conn.rollback()
        except Exception:
            self._watch_conn = None
            raise
        todo = [r for r in rows if run.line_clear_seen.get(r[0]) != ("off" if r[3] is not None else "on")]
        if todo:
            self.submit(self._apply_line_clear, run.run_id, todo)

    def _apply_line_clear(self, run_id: str, rows: list) -> None:
        run = self.run
        if run is None or run.run_id != run_id or run.controller is None:
            return
        now = self._clock_now() or run.last_tick or run.day_start
        for id_, ref, by, released_at in rows:
            state = "off" if released_at is not None else "on"
            run.line_clear_seen[id_] = state
            active = any(v == "on" for v in run.line_clear_seen.values())
            self._persist(run, run.controller.set_line_clear(now, active, ref=ref, by=by or ""))
            self._emit("line_clear_ack", id=id_, gateway_id=GATEWAY_ID, at=now, released=state == "off")
            log.warning("line clearance %s (%s) %s: islanding %s", id_, ref, "returned" if state == "off" else "taken",
                        "blocked" if active else "allowed again")

    def _apply_notices(self, run_id: str, rows: list) -> None:
        run = self.run
        if run is None or run.run_id != run_id or run.controller is None:
            return
        now = self._clock_now() or run.last_tick or run.day_start
        for id_, notice_ts, start, end, reason, cancelled_at, acked_at in rows:
            if id_ not in run.notice_ids:
                run.notice_ids.add(id_)
                if cancelled_at is not None:                   # cancelled before this gateway ever saw it
                    run.notice_cancelled.add(id_)
                    continue
                out = run.controller.announce_load_shedding(notice_ts, start, end, reason, quiet=acked_at is not None)
                self._persist(run, out)
                self._emit("notice_ack", id=id_, gateway_id=GATEWAY_ID, at=now)
                log.warning("load-shedding notice %s from the DISCOM: cut %s to %s, reserve raised", id_, start, end)
            elif cancelled_at is not None and id_ not in run.notice_cancelled:
                run.notice_cancelled.add(id_)
                self._persist(run, run.controller.cancel_load_shedding(now))
                self._emit("notice_cancel_ack", id=id_, gateway_id=GATEWAY_ID, at=now)
                log.warning("load-shedding notice %s cancelled: reserve stood down", id_)

    def _watch_plan(self) -> None:
        """Runs on the uplink thread while the link is up. The operator can withdraw or reject a plan after
        the day has started; the gateway must then stop executing it, and carry on if it is approved again."""
        run = self.run
        if run is None or not run.control:
            return
        if self._watch_conn is None or self._watch_conn.closed:
            self._watch_conn = db_connect()
        try:
            approved = plan_is_approved(self._watch_conn, run.plan_run_id, run.plan_date)
        except Exception:
            self._watch_conn = None
            raise
        if approved == run.halted:          # the plan's state changed since the gateway last looked
            self.submit(self._set_halted, run.run_id, not approved)

    def _set_halted(self, run_id: str, halted: bool) -> None:
        run = self.run
        if run is None or run.run_id != run_id or run.halted == halted:
            return
        run.halted = halted
        run.halt_reason = "plan approval withdrawn" if halted else ""
        ts = run.last_tick or run.day_start
        while ts in run.transition_ts:
            ts += timedelta(seconds=1)
        run.transition_ts.add(ts)
        live = run.controller.mode.mode
        self._emit("mode_transition", run_id=run.run_id, ts=ts, from_mode=live if halted else "idle",
                   to_mode="idle" if halted else live, owner="C7",
                   reason="plan approval withdrawn: batteries held at 0 kW" if halted else "plan approved again: resuming the plan")
        if halted:
            for p in PHASES:     # stop now; a phase on backup keeps its island up
                if p not in run.controller.islanded_phases():
                    try:
                        run.inverters.idle(p)
                    except DeviceError as exc:
                        log.error("could not idle %s: %s", p, exc)
        log.warning("run %s: %s", run_id, "plan withdrawn, batteries held at 0 kW" if halted else "plan approved again")

    # ---- introspection ----------------------------------------------------

    def snapshot(self) -> dict:
        run = self.run
        ing = self.ingestor
        return {
            "gateway_id": GATEWAY_ID, "mqtt_connected": self.mqtt_connected, "ticks_seen": self.ticks_seen,
            "clock": {"source": CLOCK, "auto_day": AUTO_DAY, "policy": BATTERY_POLICY},
            "run": None if run is None else {
                "run_id": run.run_id, "plan_date": run.plan_date.isoformat(), "control": run.control,
                "last_tick": run.last_tick.isoformat() if run.last_tick else None,
                "mode": run.controller.mode.mode if run.controller else "shadow",
                "stale_supply_reports_ignored": run.supply_clock.stale,
                "halted": run.halted, "halt_reason": run.halt_reason,
                "inverter_grid": dict(run.controller.inv_grid) if run.controller else None,
                "soc": run.soc, "islanded": run.controller.islanded_phases() if run.controller else [],
            },
            "ingest": None if ing is None else {
                "accepted": ing.accepted, "rejected": dict(ing.rejected),
                "latest": {s: {"batch_end": u.batch_end.isoformat(), "supply_present": u.supply_present,
                               "voltage_v": u.last_voltage_v, "active_power_kw": u.active_power_kw}
                           for s, u in ing.latest.items()},
            },
            "cloud": {
                "link_up": self.uplink.link_up, "reachable": self.uplink.connected(),
                "rows_waiting": self.buffer.pending(), "oldest_waiting_s": self.buffer.oldest_age_s(),
                "rows_delivered": self.uplink.delivered, "rows_rejected": self.buffer.dead_count(),
                "rows_dropped_buffer_full": self.buffer.dropped, "buffer_limit_rows": self.buffer.max_rows,
                "last_error": self.uplink.last_error,
                "local_write_failures": self.buffer.write_failures, "rows_lost_memory_full": self.buffer.mem_lost,
                "buffer_recovered_from": self.buffer.recovered_from, "rows_salvaged": self.buffer.salvaged,
            },
            "last_error": self.last_error,
        }


# ---- HTTP surface -----------------------------------------------------------

gateway = Gateway()


@asynccontextmanager
async def lifespan(app: FastAPI):
    gateway.start()
    yield
    gateway.stop()


app = FastAPI(title="leo-gateway", lifespan=lifespan)


class StartRun(BaseModel):
    run_id: str
    plan_date: date_cls
    plan_run_id: Optional[str] = None       # where the approved plan lives (default: run_id)
    forecast_run_id: Optional[str] = None   # where its P50 forecast lives (default: plan_run_id)
    control: bool = True                    # False = shadow mode: ingest and record only


class LoadSheddingNotice(BaseModel):
    notice_ts: datetime
    start: datetime
    end: datetime
    reason: str = ""


def _call(fn, *args):
    try:
        return gateway.call(fn, *args)
    except PlanNotApproved as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (DeviceError, CloudUnavailable) as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "gateway", "mqtt_connected": gateway.mqtt_connected,
            "run": gateway.run.run_id if gateway.run else None, "cloud_rows_waiting": gateway.buffer.pending()}


@app.get("/state")
def state() -> dict:
    return gateway.snapshot()


@app.post("/runs/start")
def start_run(req: StartRun) -> dict:
    return _call(gateway._start_run, req.run_id, req.plan_date, req.plan_run_id, req.forecast_run_id, req.control)


@app.post("/runs/stop")
def stop_run() -> dict:
    return _call(gateway._stop_run)


@app.post("/notices/load_shedding")
def load_shedding_notice(req: LoadSheddingNotice) -> dict:
    return _call(gateway._notice, req.notice_ts, req.start, req.end, req.reason)


class Link(BaseModel):
    up: bool


@app.post("/admin/simulate_restart")
def simulate_restart() -> dict:
    """Demo/test: throw away the gateway's memory as a crash would, then bring it back from its checkpoint."""
    return _call(gateway._simulate_restart)


@app.post("/link")
def set_link(req: Link) -> dict:
    """Demo and test switch: cut (up=false) or restore the gateway's link to
    the cloud. Control carries on either way; recorded rows queue locally and
    are delivered, in order, when the link returns. A real outage (Postgres
    stopped, network gone) behaves the same."""
    gateway.uplink.set_link(req.up)
    return {"link_up": req.up, "rows_waiting": gateway.buffer.pending()}
