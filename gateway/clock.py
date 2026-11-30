"""gateway/clock.py — the gateway's own sense of time (live mode).

In the simulation the clock service publishes ticks and the gateway acts on them (GATEWAY_CLOCK=mqtt). On a
real box nothing publishes ticks, so the gateway keeps time itself from the system clock (NTP), and this module
decides when the control loop runs:

  * at every 15-minute boundary b, `grace_s` seconds after it, with timestamp b exactly. The wait is for the
    sensors' uplinks for that boundary (radio, then network server, then MQTT), which arrive after it;
    acting at b would find no busbar reading and fall back to the forecast;
  * when a sensor reported a power-fail or restore (an event tick, at the time it was noticed), so an outage is
    acted on at once, except in the few seconds after a boundary, where it waits for the boundary tick so that
    time still only moves forward;
  * every `c9_period_s` seconds while the gateway is not in its normal mode (a pre-outage notice, an outage,
    a restoration in progress), to run the outage logic that does not depend on a sensor message.

It emits timestamps and nothing else: `emit(ts)` queues the tick on the gateway's one worker thread, exactly as
a tick from the clock service would be. `step(now)` takes the time as an argument so tests drive it with a fake
clock; the thread just calls it once a second with the real one.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

log = logging.getLogger("leo.gateway.clock")

INTERVAL = timedelta(minutes=15)


def floor_boundary(t: datetime) -> datetime:
    return t.replace(minute=(t.minute // 15) * 15, second=0, microsecond=0)


class SystemClock(threading.Thread):
    def __init__(self, emit: Callable[[datetime], None], *, grace_s: float = 30.0, c9_period_s: float = 60.0,
                 needs_c9: Callable[[], bool] = lambda: False, event_pending: Callable[[], bool] = lambda: False,
                 clear_event: Callable[[], None] = lambda: None, on_time: Optional[Callable[[datetime], None]] = None,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        super().__init__(name="gateway-clock", daemon=True)
        self.emit, self.grace, self.c9_period = emit, timedelta(seconds=grace_s), c9_period_s
        self.needs_c9, self.event_pending, self.clear_event, self.on_time = needs_c9, event_pending, clear_event, on_time
        self.now = now
        self._last_boundary: Optional[datetime] = None
        self._last_c9: Optional[datetime] = None
        self._halt = threading.Event()

    def step(self, now: datetime) -> list[datetime]:
        """One look at the clock. Returns the tick timestamps it emitted."""
        emitted: list[datetime] = []
        b = floor_boundary(now)
        in_grace = (now - b) < self.grace
        due = b - INTERVAL if in_grace else b            # the latest boundary that may be acted on now
        if self._last_boundary is None:
            # starting up: a boundary that was already due before we were here is not acted on; one still inside
            # its wait (in_grace) is not due yet and will be
            self._last_boundary = due
        if due > self._last_boundary:
            # one tick even if several boundaries passed (a suspended box): the gap is recorded as a gap, not replayed
            self._last_boundary = due
            self.emit(due)
            emitted.append(due)
        if not in_grace:
            wanted = self.event_pending() or (
                self.needs_c9() and (self._last_c9 is None or (now - self._last_c9).total_seconds() >= self.c9_period))
            if wanted:
                ts = now.replace(microsecond=0)
                self.emit(ts)
                emitted.append(ts)
                self.clear_event()
                self._last_c9 = now
        if self.on_time is not None:
            self.on_time(now)
        return emitted

    def run(self) -> None:
        while not self._halt.is_set():
            try:
                self.step(self.now())
            except Exception:                           # the clock must outlive any one failure
                log.exception("clock step failed")
            self._halt.wait(1.0)

    def stop(self) -> None:
        self._halt.set()
