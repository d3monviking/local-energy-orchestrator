"""gateway/store.py — the gateway's local store (A7: it must not need the cloud).

Two things live in one small SQLite file on the gateway's own disk:

  outbox   every reading, event, dispatch and mode change the gateway
           produces, in order. The control loop only ever appends here; a
           separate uplink thread copies the rows to the cloud database
           whenever it can reach it, and deletes them once the cloud has
           committed them. If the link is down, the rows wait.
  cache    what the gateway needs to start a day without the cloud (the
           registry, the approved plan and its forecast), saved while the
           link was up, so a gateway that reboots during an outage can
           still take the day over.

Delivery is at-least-once and idempotent: the cloud inserts skip rows they
already have, so a retry after a half-finished upload never duplicates.
"""

from __future__ import annotations

import json
import logging
import pickle
import sqlite3
import threading
import time

log = logging.getLogger("leo.gateway.store")

# What each outbox table becomes in the cloud database. Every statement is
# safe to repeat: a row the cloud already has is skipped.
INSERT_SQL = {
    "sensor_reading": """INSERT INTO sensor_reading (run_id, sensor_id, ts_end, voltage_v, supply_present, provenance)
        VALUES (%(run_id)s,%(sensor_id)s,%(ts_end)s,%(voltage_v)s,%(supply_present)s,'measured') ON CONFLICT DO NOTHING""",
    "battery_telemetry": """INSERT INTO battery_telemetry (run_id, block_id, ts, soc, power_kw, voltage_v, grid_present, alarm_bits)
        VALUES (%(run_id)s,%(block_id)s,%(ts)s,%(soc)s,%(power_kw)s,%(voltage_v)s,%(grid_present)s,%(alarm_bits)s)
        ON CONFLICT DO NOTHING""",
    "dispatch": """INSERT INTO dispatch (run_id, block_id, ts_end, setpoint_kw, actual_kw, soc_after, mode, rule_triggered)
        VALUES (%(run_id)s,%(block_id)s,%(ts_end)s,%(setpoint_kw)s,%(actual_kw)s,%(soc_after)s,%(mode)s,%(rule_triggered)s)
        ON CONFLICT DO NOTHING""",
    "premise_meter": """INSERT INTO premise_meter (run_id, household_id, ts_end, backup_kwh, current_a, limit_active)
        VALUES (%(run_id)s,%(household_id)s,%(ts_end)s,%(backup_kwh)s,%(current_a)s,%(limit_active)s) ON CONFLICT DO NOTHING""",
    "mode_transition": """INSERT INTO mode_transition (run_id, ts, from_mode, to_mode, owner, reason)
        VALUES (%(run_id)s,%(ts)s,%(from_mode)s,%(to_mode)s,%(owner)s,%(reason)s) ON CONFLICT DO NOTHING""",
    # event has no natural key (its id is assigned by the cloud), so a repeat is recognised by its content
    "event": """INSERT INTO event (run_id, ts, kind, scope, source, payload)
        SELECT %(run_id)s, %(ts)s::timestamptz, %(kind)s::event_kind_t, %(scope)s, %(source)s, %(payload)s::jsonb
        WHERE NOT EXISTS (SELECT 1 FROM event WHERE run_id = %(run_id)s AND ts = %(ts)s::timestamptz
                          AND kind = %(kind)s::event_kind_t AND scope IS NOT DISTINCT FROM %(scope)s
                          AND source = %(source)s AND payload IS NOT DISTINCT FROM %(payload)s::jsonb)""",
}


class Buffer:
    # high-volume telemetry that may be shed, oldest first, if a very long outage fills the disk;
    # events, dispatch, mode changes and backup meters are never dropped
    SHEDDABLE = ("sensor_reading", "battery_telemetry")

    def __init__(self, path: str, max_rows: int = 500_000) -> None:
        self.max_rows, self.dropped = max_rows, 0
        self._adds = 0
        self._lock = threading.Lock()
        self._c = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._c.execute("PRAGMA journal_mode=WAL")
        self._c.execute("PRAGMA synchronous=NORMAL")
        self._c.executescript("""
            CREATE TABLE IF NOT EXISTS outbox (seq INTEGER PRIMARY KEY AUTOINCREMENT, tbl TEXT NOT NULL,
                                               row TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS dead (seq INTEGER, tbl TEXT, row TEXT, error TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value BLOB NOT NULL);
        """)

    def add(self, tbl: str, row: dict) -> None:
        with self._lock:
            self._c.execute("INSERT INTO outbox (tbl, row, created) VALUES (?,?,?)",
                            (tbl, json.dumps(row, default=_iso), time.time()))
            self._adds += 1
            if self._adds % 500 == 0:
                self._shed()

    def _shed(self) -> None:
        """Over the cap: drop the oldest telemetry down to 90% of it. Called with the lock held."""
        n = self._c.execute("SELECT count(*) FROM outbox").fetchone()[0]
        if n <= self.max_rows:
            return
        over = n - int(self.max_rows * 0.9)
        marks = ",".join("?" * len(self.SHEDDABLE))
        cur = self._c.execute(f"DELETE FROM outbox WHERE seq IN (SELECT seq FROM outbox WHERE tbl IN ({marks}) "
                              f"ORDER BY seq LIMIT ?)", (*self.SHEDDABLE, over))
        self.dropped += cur.rowcount
        log.error("gateway buffer over %d rows: dropped %d oldest telemetry rows (%d dropped in all)",
                  self.max_rows, cur.rowcount, self.dropped)

    def pending(self) -> int:
        with self._lock:
            return self._c.execute("SELECT count(*) FROM outbox").fetchone()[0]

    def oldest_age_s(self) -> float | None:
        with self._lock:
            r = self._c.execute("SELECT min(created) FROM outbox").fetchone()[0]
        return None if r is None else round(time.time() - r, 1)

    def batch(self, limit: int = 500) -> list[tuple[int, str, dict]]:
        with self._lock:
            rows = self._c.execute("SELECT seq, tbl, row FROM outbox ORDER BY seq LIMIT ?", (limit,)).fetchall()
        return [(s, t, json.loads(r)) for s, t, r in rows]

    def ack(self, upto_seq: int) -> None:
        with self._lock:
            self._c.execute("DELETE FROM outbox WHERE seq <= ?", (upto_seq,))

    def bury(self, seq: int, error: str) -> None:
        """A row the cloud will never accept (a constraint it breaks): park
        it so it does not block the rows behind it."""
        with self._lock:
            self._c.execute("INSERT INTO dead SELECT seq, tbl, row, ?, created FROM outbox WHERE seq = ?", (error, seq))
            self._c.execute("DELETE FROM outbox WHERE seq = ?", (seq,))

    def dead_count(self) -> int:
        with self._lock:
            return self._c.execute("SELECT count(*) FROM dead").fetchone()[0]

    def put_cache(self, key: str, obj) -> None:
        with self._lock:
            self._c.execute("INSERT OR REPLACE INTO cache (key, value) VALUES (?,?)", (key, pickle.dumps(obj)))

    def delete_cache(self, key: str) -> None:
        with self._lock:
            self._c.execute("DELETE FROM cache WHERE key = ?", (key,))

    def get_cache(self, key: str):
        with self._lock:
            r = self._c.execute("SELECT value FROM cache WHERE key = ?", (key,)).fetchone()
        return None if r is None else pickle.loads(r[0])

    def close(self) -> None:
        with self._lock:
            self._c.close()


def _iso(o):
    if hasattr(o, "isoformat"):
        return o.isoformat()
    raise TypeError(f"cannot store {type(o).__name__}")


def flush(buf: Buffer, connect, batch: int = 500) -> int:
    """Copy the outbox to the cloud, oldest first, deleting each batch only
    after the cloud has committed it. Raises the driver's connection errors
    (the caller retries later); returns the number of rows delivered."""
    import psycopg2
    sent = 0
    conn = connect()
    try:
        while True:
            rows = buf.batch(batch)
            if not rows:
                return sent
            try:
                with conn:
                    with conn.cursor() as cur:
                        for _, tbl, row in rows:
                            cur.execute(INSERT_SQL[tbl], row)
            except (psycopg2.OperationalError, psycopg2.InterfaceError):
                raise
            except psycopg2.Error:
                # one bad row must not hold up the rest: find it
                for seq, tbl, row in rows:
                    try:
                        with conn:
                            with conn.cursor() as cur:
                                cur.execute(INSERT_SQL[tbl], row)
                    except (psycopg2.OperationalError, psycopg2.InterfaceError):
                        raise
                    except psycopg2.Error as exc:
                        log.error("cloud rejected %s row %s: %s", tbl, seq, exc)
                        buf.bury(seq, str(exc))
                        sent -= 1
            buf.ack(rows[-1][0])
            sent += len(rows)
    finally:
        conn.close()


class Uplink(threading.Thread):
    """Moves the outbox to the cloud in the background. The control loop
    never waits for it and never touches the cloud database itself."""

    def __init__(self, buf: Buffer, connect, periodic=None, periodic_every_s: float = 5.0) -> None:
        super().__init__(name="gateway-uplink", daemon=True)
        self.buf, self.connect = buf, connect
        self.periodic, self.periodic_every_s = periodic, periodic_every_s   # e.g. "is the plan still approved?"
        self._periodic_at = 0.0
        self.link_up = True                      # False simulates a cut link (demo / tests)
        self.wake = threading.Event()
        self._halt = threading.Event()
        self.delivered = 0
        self.last_ok: float | None = None
        self.last_error: str | None = None
        self._retry_at = 0.0
        self._backoff = 1.0

    def set_link(self, up: bool) -> None:
        self.link_up = up
        self._retry_at = 0.0
        self._backoff = 1.0
        self.wake.set()

    def connected(self) -> bool:
        """True when the last attempt reached the cloud and the link isn't cut."""
        return self.link_up and self.last_error is None

    def run(self) -> None:
        while not self._halt.is_set():
            self.wake.wait(1.0)
            self.wake.clear()
            self.try_once()
            if self.periodic and self.link_up and time.monotonic() - self._periodic_at >= self.periodic_every_s:
                self._periodic_at = time.monotonic()
                try:
                    self.periodic()
                except Exception as exc:   # cloud unreachable: nothing to check against, carry on
                    log.debug("periodic cloud check skipped: %s", exc)

    def try_once(self) -> None:
        if not self.link_up or self.buf.pending() == 0 or time.monotonic() < self._retry_at:
            return
        try:
            self.delivered += flush(self.buf, self.connect)
            self.last_ok, self.last_error, self._backoff = time.time(), None, 1.0
        except Exception as exc:  # the cloud is unreachable or hung up: keep everything, retry later
            self.last_error = f"{type(exc).__name__}: {exc}"
            self._retry_at = time.monotonic() + self._backoff
            self._backoff = min(self._backoff * 2, 10.0)
            log.warning("cloud unreachable, %d row(s) waiting: %s", self.buf.pending(), exc)

    def drain(self, timeout: float) -> bool:
        """Wait until the outbox is empty (link permitting); True if it is."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.buf.pending() == 0:
                return True
            if not self.link_up:
                return False
            self.wake.set()
            time.sleep(0.05)
        return self.buf.pending() == 0

    def stop(self) -> None:
        self._halt.set()
        self.wake.set()
