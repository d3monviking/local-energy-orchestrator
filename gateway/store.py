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
import os
import pickle
import socket
import sqlite3
import threading
import time

log = logging.getLogger("leo.gateway.store")

# What each outbox table becomes in the cloud database. Every statement is
# safe to repeat: a row the cloud already has is skipped.
INSERT_SQL = {
    # the gateway confirming it holds a load-shedding notice, or its cancellation (a repeat changes nothing)
    "notice_ack": """UPDATE shedding_notice SET gateway_id = %(gateway_id)s, acked_at = COALESCE(acked_at, %(at)s::timestamptz)
        WHERE id = %(id)s""",
    # the gateway confirming a line clearance (islanding blocked) or its return (islanding allowed again)
    "line_clear_ack": """UPDATE line_clear SET gateway_id = %(gateway_id)s,
        acked_at = CASE WHEN %(released)s THEN acked_at ELSE COALESCE(acked_at, %(at)s::timestamptz) END,
        release_acked_at = CASE WHEN %(released)s THEN COALESCE(release_acked_at, %(at)s::timestamptz) ELSE release_acked_at END
        WHERE id = %(id)s""",
    "notice_cancel_ack": """UPDATE shedding_notice SET gateway_id = %(gateway_id)s,
        cancel_acked_at = COALESCE(cancel_acked_at, %(at)s::timestamptz) WHERE id = %(id)s""",
    # a live day registers itself (gateway/service.py); a repeat, or the cloud having done it first, changes nothing
    "run": """INSERT INTO run (run_id, scenario, leo_enabled, seed, sim_start, sim_end, notes)
        VALUES (%(run_id)s,%(scenario)s,%(leo_enabled)s,%(seed)s,%(sim_start)s,%(sim_end)s,%(notes)s) ON CONFLICT DO NOTHING""",
    # active_power_kw: the busbar CT (far-end sensors: None). Needs migration 006 in the cloud database.
    "sensor_reading": """INSERT INTO sensor_reading (run_id, sensor_id, ts_end, voltage_v, supply_present, provenance, active_power_kw)
        VALUES (%(run_id)s,%(sensor_id)s,%(ts_end)s,%(voltage_v)s,%(supply_present)s,'measured',%(active_power_kw)s) ON CONFLICT DO NOTHING""",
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


# Fields added to a table after rows may already sit in a gateway's buffer: those rows are sent with the default.
ROW_DEFAULTS = {"sensor_reading": {"active_power_kw": None}}


def _row(tbl: str, row: dict) -> dict:
    d = ROW_DEFAULTS.get(tbl)
    return row if not d else {**d, **row}


class Buffer:
    """The gateway's local store. It must never be the reason control stops, so:

    * a file that is corrupt at start-up is set aside (never deleted) and what can be read from it is copied
      into a fresh one;
    * a write that fails while running (disk full, I/O error, corruption) keeps the row in memory, still
      delivered to the cloud, instead of raising into the control loop; a corrupt file is set aside and
      replaced on the spot;
    * reads that fail return "nothing" instead of raising."""

    # high-volume telemetry that may be shed, oldest first, if a very long outage fills the disk;
    # events, dispatch, mode changes and backup meters are never dropped
    SHEDDABLE = ("sensor_reading", "battery_telemetry")
    MEM_BASE = 1 << 50                      # sequence numbers of rows held only in memory (always newer)
    HEAL_EVERY_S = 30.0

    def __init__(self, path: str, max_rows: int = 500_000, mem_max: int = 100_000) -> None:
        self.path, self.max_rows, self.mem_max = path, max_rows, mem_max
        self.dropped = 0                    # telemetry shed because the buffer was over its cap
        self.write_failures = 0             # rows that could not be written to disk
        self.mem_lost = 0                   # rows lost because even the memory fallback was full
        self.recovered_from: str | None = None     # where a corrupt file was set aside
        self.salvaged = 0
        self._mem: dict[int, tuple[str, str, float]] = {}
        self._mem_seq = self.MEM_BASE
        self._dead_mem = 0
        self._adds = 0
        self._healed_at = 0.0
        self._lock = threading.Lock()
        self._c = self._open()

    # ---- opening, quarantining, salvaging ----------------------------------------------

    def _init(self, c: sqlite3.Connection) -> sqlite3.Connection:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.executescript("""
            CREATE TABLE IF NOT EXISTS outbox (seq INTEGER PRIMARY KEY AUTOINCREMENT, tbl TEXT NOT NULL,
                                               row TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS dead (seq INTEGER, tbl TEXT, row TEXT, error TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value BLOB NOT NULL);
        """)
        ok = c.execute("PRAGMA quick_check").fetchone()[0]
        if ok != "ok":
            raise sqlite3.DatabaseError(f"integrity check failed: {ok}")
        return c

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)

    def _open(self) -> sqlite3.Connection:
        try:
            return self._init(self._connect())
        except sqlite3.DatabaseError as exc:
            return self._replace_corrupt(exc)

    def _replace_corrupt(self, exc: Exception) -> sqlite3.Connection:
        aside = f"{self.path}.corrupt-{int(time.time())}"
        log.error("local buffer %s is damaged (%s): setting it aside as %s and starting a new one", self.path, exc, aside)
        try:
            self._c.close()
        except Exception:
            pass
        for suffix in ("", "-wal", "-shm"):
            if os.path.exists(self.path + suffix):
                os.replace(self.path + suffix, aside + suffix)
        fresh = self._init(self._connect())
        self.recovered_from = aside
        self.salvaged += self._salvage(aside, fresh)
        return fresh

    @staticmethod
    def _salvage(old: str, new: sqlite3.Connection) -> int:
        """Copy every row that can still be read out of a damaged file, oldest first."""
        n = 0
        try:
            src = sqlite3.connect(f"file:{old}?mode=ro", uri=True)
        except sqlite3.Error:
            return 0
        for sql, ins in (("SELECT seq, tbl, row, created FROM outbox ORDER BY seq", "INSERT OR IGNORE INTO outbox (seq, tbl, row, created) VALUES (?,?,?,?)"),
                         ("SELECT seq, tbl, row, error, created FROM dead", "INSERT INTO dead VALUES (?,?,?,?,?)"),
                         ("SELECT key, value FROM cache", "INSERT OR REPLACE INTO cache VALUES (?,?)")):
            try:
                cur = src.execute(sql)
                while True:
                    r = cur.fetchone()
                    if r is None:
                        break
                    new.execute(ins, r)
                    n += 1
            except sqlite3.Error:
                continue          # the rest of this table is unreadable: keep what we got
        src.close()
        if n:
            log.warning("salvaged %d row(s) from the damaged buffer", n)
        return n

    def _heal(self, exc: Exception) -> bool:
        """After a write failed: if the file itself is damaged, replace it (at most every HEAL_EVERY_S)."""
        msg = str(exc).lower()
        damaged = any(w in msg for w in ("malformed", "not a database", "i/o error", "corrupt"))
        if not damaged or time.monotonic() - self._healed_at < self.HEAL_EVERY_S:
            return False
        self._healed_at = time.monotonic()
        try:
            self._c = self._replace_corrupt(exc)
            return True
        except Exception:
            log.exception("could not replace the damaged buffer")
            return False

    # ---- writing -----------------------------------------------------------------------

    def add(self, tbl: str, row: dict) -> None:
        payload, now = json.dumps(row, default=_iso), time.time()
        with self._lock:
            try:
                self._insert(tbl, payload, now)
            except sqlite3.Error as exc:
                try:
                    if not self._heal(exc):
                        raise
                    self._insert(tbl, payload, now)
                except sqlite3.Error as exc2:
                    self._to_memory(tbl, payload, now, exc2)
                    return
            self._adds += 1
            if self._adds % 500 == 0:
                try:
                    self._shed()
                except sqlite3.Error:
                    pass

    def _insert(self, tbl: str, payload: str, now: float) -> None:
        self._c.execute("INSERT INTO outbox (tbl, row, created) VALUES (?,?,?)", (tbl, payload, now))

    def _to_memory(self, tbl: str, payload: str, now: float, exc: Exception) -> None:
        self.write_failures += 1
        if self.write_failures == 1 or self.write_failures % 1000 == 0:
            log.error("cannot write to the local buffer (%s): keeping rows in memory (%d so far)", exc, self.write_failures)
        if len(self._mem) >= self.mem_max:       # shed the oldest telemetry, else the oldest row
            victim = next((k for k, v in self._mem.items() if v[0] in self.SHEDDABLE), next(iter(self._mem)))
            del self._mem[victim]
            self.mem_lost += 1
        self._mem_seq += 1
        self._mem[self._mem_seq] = (tbl, payload, now)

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

    # ---- reading and delivering --------------------------------------------------------

    def pending(self) -> int:
        with self._lock:
            try:
                return self._c.execute("SELECT count(*) FROM outbox").fetchone()[0] + len(self._mem)
            except sqlite3.Error:
                return len(self._mem)

    def oldest_age_s(self) -> float | None:
        with self._lock:
            try:
                r = self._c.execute("SELECT min(created) FROM outbox").fetchone()[0]
            except sqlite3.Error:
                r = None
            cands = ([r] if r is not None else []) + [v[2] for v in self._mem.values()]
        return round(time.time() - min(cands), 1) if cands else None

    def batch(self, limit: int = 500) -> list[tuple[int, str, dict]]:
        with self._lock:
            try:
                rows = self._c.execute("SELECT seq, tbl, row FROM outbox ORDER BY seq LIMIT ?", (limit,)).fetchall()
            except sqlite3.Error:
                rows = []
            for seq, (tbl, payload, _) in self._mem.items():     # newer than anything on disk
                if len(rows) >= limit:
                    break
                rows.append((seq, tbl, payload))
        return [(s, t, json.loads(r)) for s, t, r in rows]

    def ack_rows(self, rows: list[tuple[int, str, dict]]) -> None:
        """The cloud has committed these rows: forget them."""
        disk = [r[0] for r in rows if r[0] < self.MEM_BASE]
        with self._lock:
            for r in rows:
                self._mem.pop(r[0], None)
            for i in range(0, len(disk), 500):
                chunk = disk[i:i + 500]
                self._c.execute(f"DELETE FROM outbox WHERE seq IN ({','.join('?' * len(chunk))})", chunk)

    def bury(self, seq: int, error: str) -> None:
        """A row the cloud will never accept (a constraint it breaks): park
        it so it does not block the rows behind it."""
        with self._lock:
            if seq >= self.MEM_BASE:
                self._mem.pop(seq, None)
                self._dead_mem += 1
                return
            self._c.execute("INSERT INTO dead SELECT seq, tbl, row, ?, created FROM outbox WHERE seq = ?", (error, seq))
            self._c.execute("DELETE FROM outbox WHERE seq = ?", (seq,))

    def dead_count(self) -> int:
        with self._lock:
            try:
                return self._c.execute("SELECT count(*) FROM dead").fetchone()[0] + self._dead_mem
            except sqlite3.Error:
                return self._dead_mem

    # ---- the start-up cache and checkpoint ---------------------------------------------

    def put_cache(self, key: str, obj) -> bool:
        with self._lock:
            try:
                self._c.execute("INSERT OR REPLACE INTO cache (key, value) VALUES (?,?)", (key, pickle.dumps(obj)))
                return True
            except sqlite3.Error as exc:
                log.error("could not save %r to the local cache: %s", key, exc)
                return False

    def delete_cache(self, key: str) -> None:
        with self._lock:
            try:
                self._c.execute("DELETE FROM cache WHERE key = ?", (key,))
            except sqlite3.Error as exc:
                log.error("could not delete %r from the local cache: %s", key, exc)

    def get_cache(self, key: str):
        with self._lock:
            try:
                r = self._c.execute("SELECT value FROM cache WHERE key = ?", (key,)).fetchone()
                return None if r is None else pickle.loads(r[0])
            except (sqlite3.Error, pickle.UnpicklingError, EOFError, AttributeError) as exc:
                log.error("could not read %r from the local cache: %s", key, exc)
                return None

    def close(self) -> None:
        with self._lock:
            self._c.close()


def _iso(o):
    if hasattr(o, "isoformat"):
        return o.isoformat()
    raise TypeError(f"cannot store {type(o).__name__}")


# A delivery that has not finished in this long is abandoned and retried: a database that froze mid-query
# (or a network that silently dropped the connection) never answers, and no client-side timeout covers that.
FLUSH_TIMEOUT_S = float(os.environ.get("GATEWAY_FLUSH_TIMEOUT_S", "60"))


def _watchdog(conn, seconds: float) -> threading.Timer:
    """After `seconds`, shut down the connection's socket from the outside so that a call blocked on it
    returns with an error instead of waiting forever. Cancel it when the call finishes."""
    def trip() -> None:
        try:
            s = socket.socket(fileno=os.dup(conn.fileno()))
            s.shutdown(socket.SHUT_RDWR)
            s.close()
            log.warning("cloud connection unresponsive for %.0f s: abandoned", seconds)
        except Exception:
            pass
    t = threading.Timer(seconds, trip)
    t.daemon = True
    t.start()
    return t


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
            dog = _watchdog(conn, FLUSH_TIMEOUT_S)
            try:
                with conn:
                    with conn.cursor() as cur:
                        for _, tbl, row in rows:
                            cur.execute(INSERT_SQL[tbl], _row(tbl, row))
            except (psycopg2.OperationalError, psycopg2.InterfaceError):
                raise
            except psycopg2.Error:
                # one bad row must not hold up the rest: find it
                for seq, tbl, row in rows:
                    try:
                        with conn:
                            with conn.cursor() as cur:
                                cur.execute(INSERT_SQL[tbl], _row(tbl, row))
                    except (psycopg2.OperationalError, psycopg2.InterfaceError):
                        raise
                    except psycopg2.Error as exc:
                        log.error("cloud rejected %s row %s: %s", tbl, seq, exc)
                        buf.bury(seq, str(exc))
                        sent -= 1
            finally:
                dog.cancel()
            buf.ack_rows(rows)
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
