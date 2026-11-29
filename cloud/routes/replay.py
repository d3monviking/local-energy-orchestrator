"""cloud/routes/replay.py — the shared replay clock (contracts/api_discom.md, C-2).
Owner: Grid & DISCOM.

One "now" for replaying a recorded run, so the operator map, the DISCOM
dashboard and the phone show the same moment. It is separate from the
gateway's tick clock (sim/clock.py), which steps the simulation while a
run is being recorded.

State lives in this process, in memory: one clock for the whole API. A
restart returns it to "no run loaded". The clock never runs past the end
of the run; it stops there.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from cloud import db

router = APIRouter()

MAX_SPEED = 3600.0      # simulated seconds per real second (1 h per second)
DEFAULT_SPEED = 360.0   # 1 h per 10 s


class _Clock:
    run_id: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    base_time: datetime | None = None   # sim time at base_real
    base_real: float = 0.0              # time.monotonic() when base_time was set
    speed: float = DEFAULT_SPEED
    playing: bool = False

    def now(self) -> datetime | None:
        if self.base_time is None:
            return None
        if not self.playing:
            return self.base_time
        t = self.base_time + timedelta(seconds=self.speed * (time.monotonic() - self.base_real))
        if t >= self.end:                        # reached the end: stop there
            self.base_time, self.playing = self.end, False
            return self.end
        return t

    def set(self, t: datetime) -> None:
        self.base_time, self.base_real = t, time.monotonic()


clock = _Clock()


def _state() -> dict:
    t = clock.now()
    return {
        "run_id": clock.run_id,
        "sim_time": t.isoformat().replace("+00:00", "Z") if t else None,
        "speed": clock.speed, "playing": clock.playing,
        "sim_start": clock.start.isoformat().replace("+00:00", "Z") if clock.start else None,
        "sim_end": clock.end.isoformat().replace("+00:00", "Z") if clock.end else None,
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def _need_run() -> None:
    if clock.run_id is None:
        raise HTTPException(409, "no run is loaded: POST /api/replay/load first")


class LoadBody(BaseModel):
    run_id: str


class SeekBody(BaseModel):
    sim_time: datetime


class SpeedBody(BaseModel):
    speed: float = Field(gt=0, le=MAX_SPEED)


@router.get("/api/replay/state")
async def replay_state() -> dict:
    return _state()


@router.post("/api/replay/load")
async def replay_load(body: LoadBody) -> dict:
    async with db.pool().acquire() as conn:
        row = await conn.fetchrow("SELECT sim_start, sim_end FROM run WHERE run_id = $1", body.run_id)
    if row is None:
        raise HTTPException(404, f"no run {body.run_id!r}")
    clock.run_id, clock.start, clock.end, clock.playing = body.run_id, row["sim_start"], row["sim_end"], False
    clock.set(row["sim_start"])
    return _state()


@router.post("/api/replay/play")
async def replay_play() -> dict:
    _need_run()
    t = clock.now()
    if t >= clock.end:                           # playing from the end starts over
        t = clock.start
    clock.set(t)
    clock.playing = True
    return _state()


@router.post("/api/replay/pause")
async def replay_pause() -> dict:
    _need_run()
    clock.set(clock.now())
    clock.playing = False
    return _state()


@router.post("/api/replay/seek")
async def replay_seek(body: SeekBody) -> dict:
    _need_run()
    if body.sim_time.tzinfo is None:
        raise HTTPException(422, "sim_time needs a timezone, e.g. 2026-04-27T14:00:00Z")
    t = body.sim_time.astimezone(timezone.utc)
    if not clock.start <= t <= clock.end:
        raise HTTPException(422, f"sim_time must be within the run: {clock.start.isoformat()} to {clock.end.isoformat()}")
    clock.set(t)
    return _state()


@router.post("/api/replay/speed")
async def replay_speed(body: SpeedBody) -> dict:
    _need_run()
    clock.set(clock.now())                       # keep the current moment, change the rate from here
    clock.speed = body.speed
    return _state()
