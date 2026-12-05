"""cloud/scheduler.py — the cloud's clock-driven jobs.

    python -m cloud.scheduler            # LEO_TIME=system (real time) or mqtt (the simulation's clock)

Every second it looks at the time and does what is due:

  day-ahead   from 19:30 IST (14:00 UTC) the evening before: forecast the next day and write the plan as a draft
              (cloud/jobs/day_ahead.py). Idempotent; retried every few minutes if it fails.
  approve     ONLY when LEO_AUTO_APPROVE=1, from 23:30 IST: approve the draft through the operator API. This stands in
              for the operator's click and exists for demos and soak tests; in a real deployment leave it off, a
              human approves, and an unapproved day simply runs idle.
  alerts      every few seconds: turn the gateway's events into household alerts (cloud/alerts.py, deduplicated).
  escalate    every few seconds: tell the DISCOM what it needs to know (cloud/escalation.py): what the approved plan leaves
              out of limits, an unplanned outage the moment it is recorded, voltage the sensors read out of limits for an hour.
  watch       every second: raise an alarm if the gateway has stopped reporting, clear it when it resumes (cloud/ops.py).
  deliver     every second: send what the webhook queue holds, with retries (cloud/webhook.py).

The next day is the one whose plan is due: (now + 10 h).date(), so 19:30 IST the evening before up to the end of
that day, which also catches a plan that was missed.
"""

from __future__ import annotations

import importlib
import logging
import os
import threading
import time
from datetime import timedelta

import pandas as pd
import psycopg2
import requests

from cloud import alerts, energy_audit, escalation, imbalance, ops, webhook
from cloud.jobs.day_ahead import has_plan, run_day_ahead, run_id_for
from cloud.timesource import make_time_source

log = logging.getLogger("leo.scheduler")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(name)s %(levelname)s %(message)s")

API_URL = os.environ.get("LEO_API_URL", "http://localhost:8030")
AUTO_APPROVE = os.environ.get("LEO_AUTO_APPROVE", "0") == "1"
RETRY_S = float(os.environ.get("LEO_JOB_RETRY_S", "120"))
ALERTS_EVERY_S = float(os.environ.get("LEO_ALERTS_EVERY_S", "10"))
ESCALATE_EVERY_S = float(os.environ.get("LEO_ESCALATE_EVERY_S", "5"))
IMBALANCE_EVERY_S = float(os.environ.get("LEO_IMBALANCE_EVERY_S", "900"))   # a two-week pattern: no need to look every 5 s
WORLD = os.environ.get("LEO_WORLD", "sim.world_inputs:WorldInputs")
APPROVE_FROM_UTC_HOUR = 18          # 23:30 IST


def connect():
    return psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"), port=int(os.environ.get("POSTGRES_PORT", "5432")),
        user=os.environ.get("POSTGRES_USER", "leo"), password=os.environ.get("POSTGRES_PASSWORD", "leo"),
        dbname=os.environ.get("POSTGRES_DB", "leo"), connect_timeout=5)


def load_world():
    module, _, name = WORLD.partition(":")
    return getattr(importlib.import_module(module), name)()


def due_day(now: pd.Timestamp):
    """The day whose plan is due at `now`."""
    return (now + timedelta(hours=10)).date()


def plan_approved(conn, run_id: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*), count(*) FILTER (WHERE approved_at IS NULL) FROM plan WHERE run_id = %s", (run_id,))
        total, unapproved = cur.fetchone()
    conn.rollback()
    return total > 0 and unapproved == 0


class Scheduler:
    def __init__(self, time_source, conn_factory=connect, world_factory=load_world, approve=None) -> None:
        self.time, self.connect, self.world_factory = time_source, conn_factory, world_factory
        self.approve = approve or self._approve_via_api
        self.world = None
        self._conn = None
        self._failed_at: dict[str, float] = {}
        self._alerts_at = 0.0
        self._escalate_at = 0.0

    def _connection(self):
        if self._conn is None or self._conn.closed:
            self._conn = self.connect()
        return self._conn

    @staticmethod
    def _approve_via_api(run_id: str) -> None:
        requests.post(f"{API_URL}/api/plan/{run_id}/approve", timeout=30).raise_for_status()

    def _throttled(self, key: str) -> bool:
        return time.monotonic() - self._failed_at.get(key, -1e9) < RETRY_S

    def step(self, now: pd.Timestamp, with_alerts: bool = True) -> list[str]:
        """Do whatever is due at `now`. Returns what it did, for the log and the tests. `with_alerts=False`: the household
        alerts are being sent by their own thread (run_forever does this: texting a hundred homes takes long enough to hold
        up, for a minute, the one thing that must not wait, telling the DISCOM)."""
        did = []
        conn = self._connection()
        try:
            day = due_day(now)
            run_id = run_id_for(day)
            # the day-ahead job: from 14:00 UTC the evening before, and any time later if it was missed
            if not has_plan(conn, run_id) and not self._throttled("day_ahead"):
                try:
                    if self.world is None:
                        log.info("loading the data provider %s ...", WORLD)
                        self.world = self.world_factory()
                    out = run_day_ahead(conn, day, now, self.world)
                    did.append(f"planned {out['run_id']}" if out else "nothing to plan")
                except Exception:
                    conn.rollback()
                    self._failed_at["day_ahead"] = time.monotonic()
                    log.exception("the day-ahead job failed for %s: will retry in %.0f s", run_id, RETRY_S)
            if AUTO_APPROVE and has_plan(conn, run_id) and not plan_approved(conn, run_id):
                evening_before = now.date() < day and now.hour >= APPROVE_FROM_UTC_HOUR
                if (evening_before or now.date() == day) and not self._throttled("approve"):
                    try:
                        self.approve(run_id)
                        did.append(f"approved {run_id} (demo auto-approve)")
                    except Exception:
                        self._failed_at["approve"] = time.monotonic()
                        log.exception("auto-approve of %s failed", run_id)
            if with_alerts:
                did += self.alert_pass(conn, now, day)
            if time.monotonic() - self._escalate_at >= ESCALATE_EVERY_S:
                self._escalate_at = time.monotonic()
                did += self._escalate(conn, now, day)
            try:
                did += ops.check_gateways(conn, now.to_pydatetime())
            except Exception:
                conn.rollback()
                log.exception("gateway liveness check failed")
            try:
                sent = webhook.deliver_due(conn)
                if sent["delivered"] or sent["failed"]:
                    did.append(f"webhook: {sent['delivered']} delivered, {sent['failed']} given up on")
            except Exception:
                conn.rollback()
                log.exception("webhook delivery pass failed")
        except psycopg2.Error:
            self._conn = None                       # the database went away: reconnect at the next look
            raise
        return did

    def alert_pass(self, conn, now: pd.Timestamp, day) -> list[str]:
        """Turn the gateway's events into household alerts (cloud/alerts.py; deduplicated, so safe to repeat)."""
        did = []
        if time.monotonic() - self._alerts_at < ALERTS_EVERY_S:
            return did
        self._alerts_at = time.monotonic()
        for rid in (run_id_for(day - timedelta(days=1)), run_id_for(now.date())):
            try:
                if self._exists(conn, rid):
                    n = alerts.dispatch_alerts(conn, rid)
                    if n:
                        did.append(f"{n} alert message(s) for {rid}")
            except Exception:
                conn.rollback()
                log.exception("alert job failed for %s", rid)
        return did

    def _alerts_loop(self) -> None:
        """Household alerts, on a connection and a thread of their own."""
        conn = None
        while True:
            try:
                now = self.time.now()
                if now is not None:
                    if conn is None or conn.closed:
                        conn = self.connect()
                    for line in self.alert_pass(conn, now, due_day(now)):
                        log.info("%s (time %s)", line, now.isoformat())
            except Exception:
                conn = None
                log.exception("alerts thread step failed")
            time.sleep(1.0)

    def _escalate(self, conn, now: pd.Timestamp, day) -> list[str]:
        """The DISCOM's side of the live day. Each piece is independent: one failing must not stop the others."""
        did = []
        t = now.to_pydatetime()
        runs = {rid: self._exists(conn, rid) for rid in (run_id_for(day - timedelta(days=1)), run_id_for(now.date()), run_id_for(day))}
        for rid in dict.fromkeys(runs):
            if not runs[rid]:
                continue
            for name, fn, scope in (("predicted", escalation.escalate_predicted, None), ("outage", escalation.escalate_outages, "live"),
                                    ("measured", escalation.escalate_measured, "live")):
                if scope and rid == run_id_for(day) and now.date() < day:
                    continue                          # nothing has happened yet on a day that has not started
                try:
                    for what, outcome in fn(conn, rid, t):
                        if outcome in ("created", "updated"):
                            did.append(f"escalated to the DISCOM ({name}, {outcome}): {what} in {rid}")
                except Exception:
                    conn.rollback()
                    log.exception("%s escalation failed for %s", name, rid)
        # Phase imbalance (the last two weeks of busbar CT readings) and the energy audit (a billing period) span days:
        # checked every IMBALANCE_EVERY_S on today's run; a card stays open across days until the DISCOM resolves it.
        today = run_id_for(now.date())
        due = time.monotonic() - getattr(self, "_imbalance_at", -1e9) >= IMBALANCE_EVERY_S
        if due and (runs.get(today, False) or (today not in runs and self._exists(conn, today))):
            self._imbalance_at = time.monotonic()
            for name, fn in (("imbalance", imbalance.escalate_imbalance), ("energy audit", energy_audit.audit_pending)):
                try:
                    for what, outcome in fn(conn, today, t):
                        if outcome in ("created", "updated"):
                            did.append(f"escalated to the DISCOM ({name}, {outcome}): {what} in {today}")
                except Exception:
                    conn.rollback()
                    log.exception("%s escalation failed for %s", name, today)
        return did

    @staticmethod
    def _exists(conn, run_id: str) -> bool:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM run WHERE run_id = %s", (run_id,))
            found = cur.fetchone() is not None
        conn.rollback()
        return found

    def run_forever(self) -> None:
        log.info("scheduler up: time=%s, auto-approve=%s", os.environ.get("LEO_TIME", "mqtt"), AUTO_APPROVE)
        threading.Thread(target=self._alerts_loop, name="alerts", daemon=True).start()
        while True:
            now = self.time.now()
            if now is not None:
                try:
                    for line in self.step(now, with_alerts=False):
                        log.info("%s (time %s)", line, now.isoformat())
                except Exception:
                    log.exception("scheduler step failed")
            time.sleep(1.0)


def main() -> None:
    Scheduler(make_time_source()).run_forever()


if __name__ == "__main__":
    main()
