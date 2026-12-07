"""cloud/routes/household.py — the household (citizen) app. Owner: Household.

The household API (contracts/api_household.md, C-3) that the Android app
reads, plus the older consent / DR-eligibility / community / citizen
endpoints the web citizen page still uses (deprecated by C-3).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Header, HTTPException

from cloud import db
from cloud.message_templates import IST, render

router = APIRouter()

@router.get("/api/consent/{household_id}")
async def get_consent(household_id: str) -> list[dict]:
    async with db.pool().acquire() as conn:
        rows = await conn.fetch(
            "SELECT purpose, granted, changed_at FROM consent WHERE household_id = $1 ORDER BY purpose",
            household_id,
        )
    return [{"purpose": r["purpose"], "granted": r["granted"], "changed_at": r["changed_at"].isoformat()} for r in rows]


@router.post("/api/consent/{household_id}/{purpose}")
async def set_consent(household_id: str, purpose: str, granted: bool) -> dict:
    """The citizen app's consent screen (§8.4). Revoking `dr_offers` here
    is what /api/dr_eligibility checks against — the value is the
    consequence (dropping out of the next event), not the toggle itself.
    """
    async with db.pool().acquire() as conn:
        await conn.execute(
            """INSERT INTO consent (household_id, purpose, granted, changed_at) VALUES ($1,$2,$3,now())
               ON CONFLICT (household_id, purpose) DO UPDATE SET granted = $3, changed_at = now()""",
            household_id, purpose, granted,
        )
    return {"household_id": household_id, "purpose": purpose, "granted": granted}


@router.get("/api/dr_eligibility/{household_id}")
async def dr_eligibility_check(
    household_id: str, phase: str = "R", window_start_hour: int = 19, window_end_hour: int = 21,
    # Defaults to a few days past the recorded day's event, past the
    # 3-day cooldown — checking the SAME day as an event everyone just
    # got offered would show "ineligible" before any consent change at
    # all (confirmed directly), which is a confusing baseline for the
    # demo's "revoke -> excluded" beat.
    event_date: str = "2026-05-01",
) -> dict:
    """Live-checks cloud/dr_engine/selection.eligible_households() (the
    real eligibility function, not a re-implementation) against current
    consent — the demonstrable consequence of revoking `dr_offers`
    (§11.3's fairness rule's sibling: consent is a harder gate, checked
    first). Runs the real (sync, psycopg2-based) selection logic in a
    worker thread since this service's pool is asyncpg.
    """
    from datetime import date as date_cls
    from cloud.dr_engine.selection import eligible_households

    def _check() -> bool:
        conn = db.sync_connect()
        try:
            eligible_pool = eligible_households(conn, phase, date_cls.fromisoformat(event_date), window_start_hour, window_end_hour, run_id="normal")
            return any(hh.household_id == household_id for hh in eligible_pool)
        finally:
            conn.close()

    import asyncio
    eligible = await asyncio.to_thread(_check)
    return {"household_id": household_id, "eligible_for_next_event": eligible}


@router.get("/api/community/{run_id}")
async def community_stats(run_id: str) -> dict:
    """The citizen app's community page (§8.4): battery status, outage
    minutes avoided, total payouts to the neighbourhood. Deprecated by
    /api/household/{id}/community (C-3), which follows the replay moment."""
    async with db.pool().acquire() as conn:
        total_payout_paise = await conn.fetchval("SELECT coalesce(sum(amount_paise),0) FROM ledger WHERE run_id = $1", run_id)
        n_paid = await conn.fetchval("SELECT count(DISTINCT household_id) FROM ledger WHERE run_id = $1", run_id)
        battery_soc = await conn.fetch(
            "SELECT block_id, avg(soc_after) AS avg_soc, max(soc_after) AS max_soc FROM dispatch WHERE run_id = $1 GROUP BY block_id",
            run_id,
        )
        # The asked-for run's own outage (it used to read the 'outage' run whatever was asked).
        outage_minutes = await conn.fetchval(
            """SELECT extract(epoch FROM (max(ts) - min(ts))) / 60.0 FROM event
               WHERE run_id = $1 AND kind IN ('grid_loss','grid_return')""", run_id
        )
        n_backup_served = await conn.fetchval("SELECT count(DISTINCT household_id) FROM premise_meter WHERE run_id = $1", run_id)
    return {
        "run_id": run_id,
        "total_payout_paise": total_payout_paise,
        "n_households_paid": n_paid,
        "battery_status": [dict(r) for r in battery_soc],
        "outage_minutes_protected": float(outage_minutes) if outage_minutes else 0.0,
        "n_backup_served": n_backup_served,
    }


@router.get("/api/citizen/{household_id}")
async def citizen_summary(household_id: str, run_id: str = "normal") -> dict:
    """Bundles everything the citizen app's screens need (§8.4) in one
    call: today's offer, earnings by stream, day-late usage, outage/
    backup status, consent — same underlying rows the operator and
    DISCOM surfaces read, just household-scoped.

    Offers, earnings and usage are for one recorded run (`run_id`):
    without the filter they repeated once per run that copies them.
    Backup usage is always the 'outage' run's. Deprecated by C-3.
    """
    async with db.pool().acquire() as conn:
        household = await conn.fetchrow(
            "SELECT id, phase, is_critical, critical_class FROM household WHERE id = $1", household_id
        )
        if household is None:
            raise HTTPException(404, f"no household {household_id!r}")

        consent = await conn.fetch("SELECT purpose, granted FROM consent WHERE household_id = $1", household_id)
        offers = await conn.fetch(
            """SELECT o.event_id, o.level, o.predicted_kwh, o.sent_at, o.replied, o.is_holdout, o.verified_kwh,
                      e.window_start, e.window_end, e.phase
               FROM dr_offer o JOIN dr_event e ON e.run_id = o.run_id AND e.id = o.event_id
               WHERE o.household_id = $1 AND o.run_id = $2 ORDER BY o.sent_at DESC""",
            household_id, run_id,
        )
        ledger_rows = await conn.fetch(
            "SELECT date, entry_type, amount_paise, matched_kwh FROM ledger WHERE household_id = $1 AND run_id = $2 ORDER BY date DESC",
            household_id, run_id,
        )
        usage = await conn.fetch(
            """SELECT ts_end, import_kwh, export_kwh, received_at FROM meter_interval
               WHERE household_id = $1 AND run_id = $2 ORDER BY ts_end DESC LIMIT 20""",
            household_id, run_id,
        )
        backup = await conn.fetchrow(
            "SELECT priority_class, max_current_a FROM premise_backup WHERE household_id = $1", household_id
        )
        backup_usage = await conn.fetch(
            """SELECT ts_end, backup_kwh, current_a FROM premise_meter
               WHERE run_id = 'outage' AND household_id = $1 ORDER BY ts_end""",
            household_id,
        )

    return {
        "household_id": household_id, "phase": household["phase"], "is_critical": household["is_critical"],
        "critical_class": household["critical_class"],
        "consent": {r["purpose"]: r["granted"] for r in consent},
        "offers": [
            dict(o) | {
                "sent_at": o["sent_at"].isoformat() if o["sent_at"] else None,
                "window_start": o["window_start"].isoformat(), "window_end": o["window_end"].isoformat(),
            }
            for o in offers
        ],
        "earnings": [dict(r) | {"date": r["date"].isoformat()} for r in ledger_rows],
        "total_earnings_paise": sum(r["amount_paise"] for r in ledger_rows),
        "usage": [
            dict(r) | {"ts_end": r["ts_end"].isoformat(), "received_at": r["received_at"].isoformat()}
            for r in usage
        ],
        "is_registered_for_backup": backup is not None,
        "backup_priority_class": backup["priority_class"] if backup else None,
        "backup_usage": [dict(r) | {"ts_end": r["ts_end"].isoformat()} for r in backup_usage],
    }


# =============================================================================
# Household API, C-3 (contracts/api_household.md): what the Android app reads.
#
# Every read takes `run_id` (which recorded day) and `at` (the replay's
# "now"): the household sees the world as it would have known it then -
# no alerts from the future, earnings only after the next-morning
# settlement, usage only once the day-late meter data has arrived. With
# `at` omitted, everything recorded for the run is returned.
# =============================================================================

CONSENT_PURPOSES = ("meter_data_access", "dr_offers", "critical_premise_disclosure", "sensor_hosting")
PROGRAMMES = ("pump_smart_plug", "ac_ir_blaster", "sms_offers")
AUTO_EVENTS = {"AUTO-AC": "dr_auto_ac", "AUTO-PUMP": "dr_auto_shift"}   # ledger linked_event_id -> event kind
EARNING_TYPES = ("dr_incentive", "absorption_payment", "discharge_rebate")
POOL_TYPES = ("absorption_payment", "discharge_rebate")
GROUPED_TYPES = ("absorption_payment",)    # one ledger row per 15-min slot: shown per day      # paid from the period budget, scaled to fit
AC_NOTICE = timedelta(hours=3)            # same as cloud/alerts.py
AC_DEFAULT = timedelta(hours=2)
PUMP_BLOCK = timedelta(hours=1)           # sim/loop.automated_dr runs a shifted pump for four 15-min slots
SETTLED_AFTER = timedelta(days=1, hours=3, minutes=30)   # next morning, 09:00 IST
PUMP_FEE_PAISE_PER_DAY = round(100 * 100 / 30)           # Rs 100/month, as settlement pays it

TIPS = {
    "backup": {"en": "You are on backup power. Run only essentials: lights, fans, phone charging, medical equipment.",
               "kn": "ನೀವು ಬ್ಯಾಕಪ್ ವಿದ್ಯುತ್‌ನಲ್ಲಿದ್ದೀರಿ. ಅಗತ್ಯ ಉಪಕರಣಗಳನ್ನು ಮಾತ್ರ ಬಳಸಿ: ದೀಪ, ಫ್ಯಾನ್, ಫೋನ್ ಚಾರ್ಜ್, ವೈದ್ಯಕೀಯ ಉಪಕರಣ."},
    "outage": {"en": "Keep the fridge closed and switch off heavy appliances so the restart is smooth.",
               "kn": "ಫ್ರಿಜ್ ಮುಚ್ಚಿಡಿ ಮತ್ತು ಭಾರೀ ಉಪಕರಣಗಳನ್ನು ಆಫ್ ಮಾಡಿ, ವಿದ್ಯುತ್ ಮರಳಿದಾಗ ಸುಗಮವಾಗಿರುತ್ತದೆ."},
    "peak": {"en": "Evening peak tonight: run the pump, iron and washing machine before 6 pm.",
             "kn": "ಇಂದು ಸಂಜೆ ಗರಿಷ್ಠ ಬಳಕೆ: ಪಂಪ್, ಇಸ್ತ್ರಿ ಮತ್ತು ವಾಷಿಂಗ್ ಮೆಷಿನ್ ಅನ್ನು ಸಂಜೆ 6 ರ ಮೊದಲು ಬಳಸಿ."},
    "default": {"en": "Midday is when your neighbourhood has the most solar power: the best time for heavy loads.",
                "kn": "ಮಧ್ಯಾಹ್ನ ನಿಮ್ಮ ನೆರೆಹೊರೆಯಲ್ಲಿ ಹೆಚ್ಚು ಸೌರ ವಿದ್ಯುತ್ ಇರುತ್ತದೆ: ಭಾರೀ ಉಪಕರಣಗಳಿಗೆ ಉತ್ತಮ ಸಮಯ."},
}


def _iso(t):
    return t.isoformat() if t is not None else None


def _payload(v) -> dict:
    if v is None:
        return {}
    return json.loads(v) if isinstance(v, str) else dict(v)


def _parse_ts(v) -> datetime | None:
    if v is None:
        return None
    t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _lang(accept_language: str | None, default: str) -> str:
    if accept_language:
        code = accept_language.split(",")[0].strip().lower()[:2]
        if code in ("en", "kn"):
            return code
    return default


class _Ctx:
    """A household within one recorded run, at one replay moment."""

    def __init__(self, hh, run, at: datetime | None):
        self.hh, self.run = hh, run
        self.id = hh["id"]
        self.cutoff = at if at is not None else run["sim_end"] + timedelta(days=2)
        self.at = at

    def in_scope(self, scope: str | None) -> bool:
        if scope in (None, "upstream", "all"):
            return True
        if scope.startswith("phase:"):
            return scope[6:] == self.hh["phase"]
        if scope.startswith("local:"):
            return scope[6:] == self.hh["bus_id"]
        return False


async def _ctx(conn, household_id: str, run_id: str, at: datetime | None) -> _Ctx:
    if at is not None and at.tzinfo is None:
        raise HTTPException(422, "`at` must include a timezone, e.g. 2026-04-27T14:00:00Z")
    hh = await conn.fetchrow("SELECT id, phase, bus_id, lang, has_pv, pv_kwp, is_business, is_critical, critical_class "
                             "FROM household WHERE id = $1", household_id)
    if hh is None:
        raise HTTPException(404, f"no household {household_id!r}")
    run = await conn.fetchrow("SELECT run_id, sim_start, sim_end FROM run WHERE run_id = $1", run_id)
    if run is None:
        raise HTTPException(404, f"no run {run_id!r}")
    return _Ctx(hh, run, at)


async def _events(conn, c: _Ctx, *kinds: str) -> list[dict]:
    rows = await conn.fetch("SELECT id, ts, kind::text AS kind, scope, payload FROM event "
                            "WHERE run_id = $1 AND kind::text = ANY($2) AND ts <= $3 ORDER BY ts, id",
                            c.run["run_id"], list(kinds), c.cutoff)
    return [dict(r) | {"payload": _payload(r["payload"])} for r in rows]


async def _backup_state(conn, c: _Ctx) -> dict | None:
    """This premise's backup allocation if it is on the backup circuit now."""
    starts = [e for e in await _events(conn, c, "backup_start")
              if any(p.get("household_id") == c.id for p in e["payload"].get("premises", []))]
    if not starts:
        return None
    start = starts[-1]
    restores = [e for e in await _events(conn, c, "restore")
                if e["ts"] >= start["ts"] and c.id in e["payload"].get("household_ids", [])]
    if restores:
        return None
    mine = next(p for p in start["payload"]["premises"] if p.get("household_id") == c.id)
    v = await conn.fetchval("SELECT nominal_v_ln FROM neighbourhood LIMIT 1") or 230.0
    drawn = await conn.fetchval("SELECT coalesce(sum(backup_kwh), 0)::float8 FROM premise_meter "
                                "WHERE run_id = $1 AND household_id = $2 AND ts_end <= $3",
                                c.run["run_id"], c.id, c.cutoff)
    now = await conn.fetchrow("SELECT ts_end, current_a FROM premise_meter WHERE run_id = $1 AND household_id = $2 "
                              "AND ts_end > $3 AND ts_end <= $4 ORDER BY ts_end DESC LIMIT 1",
                              c.run["run_id"], c.id, start["ts"], c.cutoff)
    kw = float(mine.get("allocated_kw", 0.0))
    return {"since": _iso(start["ts"]), "limit_kw": round(kw, 2), "limit_a": round(kw * 1000 / float(v), 1),
            "drawn_kwh": round(float(drawn), 3),
            # the latest 15-minute reading, null until the first one is in
            "current_a": round(float(now["current_a"]), 1) if now else None, "current_as_of": _iso(now["ts_end"]) if now else None}


async def _outage_state(conn, c: _Ctx) -> dict | None:
    losses = [e for e in await _events(conn, c, "grid_loss") if c.in_scope(e["scope"])]
    if not losses:
        return None
    loss = losses[-1]
    returns = [e for e in await _events(conn, c, "grid_return") if c.in_scope(e["scope"]) and e["ts"] >= loss["ts"]]
    if returns:
        return None
    p = loss["payload"]
    return {"since": _iso(loss["ts"]), "expected_end": p.get("expected_end"), "cause": p.get("cause"),
            "planned": p.get("cause") == "load_shedding"}


async def _tonight(conn, c: _Ctx) -> dict | None:
    """The evening peak from the day-ahead forecast, once it has been issued."""
    run_id, start, end = c.run["run_id"], c.run["sim_start"], c.run["sim_end"]
    src = await conn.fetchval("SELECT run_id FROM forecast WHERE ts_end > $1 AND ts_end <= $2 "
                              "ORDER BY run_id = $3 DESC, run_id = 'normal' DESC LIMIT 1", start, end, run_id)
    if src is None:
        return None
    rows = await conn.fetch("SELECT ts_end, sum(p50_kw) AS kw, sum(p10_kw) AS p10, sum(p90_kw) AS p90, "
                            "max(run_time) AS issued FROM forecast "
                            "WHERE run_id = $1 AND ts_end > $2 AND ts_end <= $3 GROUP BY ts_end ORDER BY ts_end",
                            src, start, end)
    if not rows or rows[0]["issued"] > c.cutoff:
        return None
    # Best 2-hour window (8 slots) ending between 17:00 and 23:30 IST.
    evening = [r for r in rows if 17 <= (r["ts_end"].astimezone(IST).hour + r["ts_end"].astimezone(IST).minute / 60) <= 23.5]
    if len(evening) < 8:
        return None
    best = max(range(len(evening) - 7), key=lambda i: sum(float(r["kw"]) for r in evening[i:i + 8]))
    window = evening[best:best + 8]
    peak_kw = max(float(r["kw"]) for r in window)
    kva = await conn.fetchval("SELECT transformer_kva FROM neighbourhood LIMIT 1") or 1.0
    ratio = peak_kw / float(kva)
    peak_end = window[-1]["ts_end"]
    if c.at is not None and c.at >= peak_end:
        return None   # tonight's peak is over
    # How sure the forecast is at the peak: the p10-p90 band relative to p50.
    spread = sum((float(r["p90"]) - float(r["p10"])) / max(float(r["kw"]), 1e-6) for r in window) / len(window)
    return {"peak_start": _iso(window[0]["ts_end"] - timedelta(minutes=15)), "peak_end": _iso(peak_end),
            "peak_kw": round(peak_kw, 1), "transformer_kva": float(kva),
            "stress": _stress(ratio),
            "confidence": "high" if spread < 0.3 else "medium" if spread < 0.6 else "low",
            "hourly": _hourly(rows, float(kva))}


def _stress(ratio: float) -> str:
    return "high" if ratio >= 0.9 else "medium" if ratio >= 0.7 else "low"


def _hourly(rows, kva: float) -> list[dict]:
    """The day-ahead forecast per full IST clock hour (the four 15-minute
    slots averaged), transformer total, for the forecast strip."""
    hours: dict[datetime, list] = {}
    for r in rows:
        start = (r["ts_end"] - timedelta(minutes=15)).astimezone(IST).replace(minute=0, second=0, microsecond=0)
        hours.setdefault(start, []).append(r)
    out = []
    for start, rs in sorted(hours.items()):
        if len(rs) < 4:
            continue          # the run's day starts and ends at half past (05:30 IST)
        p50 = sum(float(r["kw"]) for r in rs) / len(rs)
        out.append({"start": _iso(start.astimezone(timezone.utc)), "p10_kw": round(sum(float(r["p10"]) for r in rs) / len(rs), 1),
                    "p50_kw": round(p50, 1), "p90_kw": round(sum(float(r["p90"]) for r in rs) / len(rs), 1),
                    "stress": _stress(p50 / kva)})
    return out


async def _sms_offers(conn, c: _Ctx) -> list[dict]:
    rows = await conn.fetch(
        """SELECT o.event_id, o.level, o.sent_at, o.replied, o.response, o.responded_at, o.verified_kwh,
                  e.window_start, e.window_end
           FROM dr_offer o JOIN dr_event e ON e.run_id = o.run_id AND e.id = o.event_id
           WHERE o.run_id = $1 AND o.household_id = $2 AND NOT o.is_holdout
             AND o.sent_at IS NOT NULL AND o.sent_at <= $3
           ORDER BY o.sent_at DESC""", c.run["run_id"], c.id, c.cutoff)
    out = []
    for r in rows:
        if r["response"] is not None:      # replied through the app/SMS: known from responded_at on
            known = r["responded_at"] is None or r["responded_at"] <= c.cutoff
            status = r["response"] if known else "expired" if c.cutoff >= r["window_start"] else "open"
        elif r["replied"]:
            status = "accepted"            # the simulated household's own reply, made when the offer arrived
        elif c.cutoff >= r["window_start"]:
            status = "expired"
        else:
            status = "open"
        settled = c.cutoff >= datetime.combine(r["window_start"].date(), datetime.min.time(), timezone.utc) + SETTLED_AFTER
        paid = None
        if settled:
            paid = await conn.fetchval("SELECT coalesce(sum(amount_paise), 0)::bigint FROM ledger WHERE run_id = $1 "
                                       "AND household_id = $2 AND linked_event_id = $3",
                                       c.run["run_id"], c.id, r["event_id"])
        out.append({"event_id": r["event_id"], "kind": "sms_offer", "level_rs": float(r["level"]),
                    "sent_at": _iso(r["sent_at"]), "window_start": _iso(r["window_start"]),
                    "window_end": _iso(r["window_end"]), "status": status,
                    "verified_kwh": (round(float(r["verified_kwh"]), 3) if settled and r["verified_kwh"] is not None else None),
                    "paid_paise": paid})
    return out


async def _auto_events(conn, c: _Ctx) -> list[dict]:
    """Automated AC cycling / pump shifts this household is enrolled in."""
    run_id = c.run["run_id"]
    overrides = {r["event_id"]: r["overridden_at"] for r in await conn.fetch(
        "SELECT event_id, overridden_at FROM dr_override WHERE run_id = $1 AND household_id = $2 AND overridden_at <= $3",
        run_id, c.id, c.cutoff)}
    out = []
    for ev in await _events(conn, c, "dr_auto_ac", "dr_auto_shift"):
        p = ev["payload"]
        if ev["kind"] == "dr_auto_ac":
            if c.id not in p.get("ac_homes", []):
                continue
            end = await conn.fetchval("SELECT window_end FROM dr_event WHERE run_id = $1 AND window_start = $2 LIMIT 1",
                                      run_id, ev["ts"]) or ev["ts"] + AC_DEFAULT
            event_id, kind, start, notified, level = "AUTO-AC", "ac_event", ev["ts"], ev["ts"] - AC_NOTICE, float(p.get("ac_payment_rs", 0))
        else:
            if c.id not in p.get("pump_homes", []):
                continue
            slot = float(p["pump_slot_ist"])
            day = c.run["sim_start"].astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
            start = (day + timedelta(hours=slot)).astimezone(timezone.utc)
            # solar_shift (final design): pump / washer / EV in a 2-h slot, smart plug free, no payment.
            block = timedelta(hours=float(p.get("slot_hours", PUMP_BLOCK.total_seconds() / 3600)))
            pay = 0.0 if p.get("kind") == "solar_shift" else PUMP_FEE_PAISE_PER_DAY / 100
            end, event_id, kind, notified, level = start + block, "AUTO-PUMP", "pump_shift", ev["ts"], pay
        if c.cutoff < notified:
            continue                       # not announced yet
        if event_id in overrides:
            status = "overridden"
        elif c.cutoff < start:
            status = "scheduled"
        elif c.cutoff < end:
            status = "active"
        else:
            status = "completed"
        out.append({"event_id": event_id, "kind": kind, "level_rs": round(level, 2), "sent_at": _iso(notified),
                    "window_start": _iso(start), "window_end": _iso(end), "status": status,
                    "overridden_at": _iso(overrides.get(event_id)), "can_override": status in ("scheduled", "active")})
    return out


async def _scheduled_cut(conn, c: _Ctx) -> dict | None:
    """A DISCOM planned cut, from its notice until it ends. Two sources: the
    run's own notice events (what the gateway announced), and the cuts posted
    to the cloud (`shedding_notice`, live days), which also say when one was
    cancelled and cover a cut announced on the previous day's run. A
    cancelled cut is still returned, with `cancelled_at`, until its end."""
    cuts = []
    for n in await _events(conn, c, "load_shedding_notice"):
        p = n["payload"]
        start, end = _parse_ts(p.get("scheduled_start")), _parse_ts(p.get("scheduled_end"))
        if start is not None and end is not None:
            cuts.append({"notified_at": n["ts"], "start": start, "end": end, "reason": p.get("reason"), "cancelled_at": None})
    posted = await conn.fetch("SELECT notice_ts, start_ts, end_ts, reason, cancelled_at FROM shedding_notice "
                              "WHERE notice_ts <= $1 AND end_ts > $1 ORDER BY notice_ts", c.cutoff)
    for r in posted:
        cancelled = r["cancelled_at"] if r["cancelled_at"] is not None and r["cancelled_at"] <= c.cutoff else None
        same = next((x for x in cuts if x["start"] == r["start_ts"] and x["end"] == r["end_ts"]), None)
        if same is not None:
            same["cancelled_at"] = cancelled
        else:
            cuts.append({"notified_at": r["notice_ts"], "start": r["start_ts"], "end": r["end_ts"],
                         "reason": r["reason"] or None, "cancelled_at": cancelled})
    live = [x for x in cuts if c.cutoff < x["end"]]
    if not live:
        return None
    n = max(live, key=lambda x: x["notified_at"])
    return {"notified_at": _iso(n["notified_at"]), "start": _iso(n["start"]), "end": _iso(n["end"]),
            "reason": n["reason"], "cancelled_at": _iso(n["cancelled_at"])}


async def _batteries(conn, c: _Ctx) -> list[dict]:
    """Each community battery block's charge at the replay moment (the last
    dispatch step by then). Empty for runs without LEO."""
    rows = await conn.fetch(
        """SELECT DISTINCT ON (d.block_id) d.block_id, b.phase::text AS phase, d.ts_end, d.soc_after,
                  d.mode::text AS mode, d.actual_kw, b.capacity_kwh, b.soc_min, b.soc_max
           FROM dispatch d JOIN battery_block b ON b.id = d.block_id
           WHERE d.run_id = $1 AND d.ts_end <= $2
           ORDER BY d.block_id, d.ts_end DESC""", c.run["run_id"], c.cutoff)
    out = []
    for r in rows:
        soc = float(r["soc_after"])
        out.append({"block_id": r["block_id"], "phase": r["phase"], "as_of": _iso(r["ts_end"]),
                    "soc_pct": round(soc * 100), "kwh": round(soc * float(r["capacity_kwh"]), 1),
                    "capacity_kwh": float(r["capacity_kwh"]),
                    # the usable share left above the floor the controller keeps
                    "usable_pct": round(100 * max(0.0, soc - float(r["soc_min"])) / (float(r["soc_max"]) - float(r["soc_min"]))),
                    "mode": r["mode"],
                    "state": "charging" if (r["actual_kw"] or 0) < -0.05 else "discharging" if (r["actual_kw"] or 0) > 0.05 else "idle"})
    return sorted(out, key=lambda b: b["phase"])


@router.get("/api/household/{household_id}/home")
async def household_home(household_id: str, run_id: str, at: datetime | None = None,
                         accept_language: str | None = Header(None)) -> dict:
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, at)
        lang = _lang(accept_language, c.hh["lang"])
        backup = await _backup_state(conn, c)
        outage = await _outage_state(conn, c)
        tonight = await _tonight(conn, c)
        offers = await _sms_offers(conn, c)
        autos = await _auto_events(conn, c)
        is_backup_premise = bool(await conn.fetchval("SELECT 1 FROM premise_backup WHERE household_id = $1", c.id))
        scheduled_cut = await _scheduled_cut(conn, c)
        battery = next((b for b in await _batteries(conn, c) if b["phase"] == c.hh["phase"]), None)
    grid = "backup" if backup else "outage" if outage else "on"
    next_action = None
    if backup:
        next_action = {"kind": "backup_limit", "id": None, "title": f"Keep use under {backup['limit_a']:g} A"}
    elif (o := next((o for o in offers if o["status"] == "open"), None)):
        next_action = {"kind": "dr_offer", "id": o["event_id"], "title": "Reply to tonight's power-saving request"}
    elif (a := next((a for a in autos if a["can_override"]), None)):
        next_action = {"kind": a["kind"], "id": a["event_id"],
                       "title": "AC power-saving event today" if a["kind"] == "ac_event" else "Pump moved to midday today"}
    tip_key = "backup" if backup else "outage" if outage else "peak" if tonight and tonight["stress"] != "low" else "default"
    return {"household_id": c.id, "phase": c.hh["phase"], "lang": c.hh["lang"], "run_id": run_id, "at": _iso(at),
            "grid": grid, "outage": outage, "backup": backup, "tonight": tonight,
            "scheduled_cut": scheduled_cut, "battery": battery,
            "is_backup_premise": is_backup_premise,
            "next_action": next_action, "tip": TIPS[tip_key][lang]}


def _alert_actions(kind: str, dedupe_key: str | None) -> list[dict]:
    if kind == "dr_offer" and dedupe_key and dedupe_key.startswith("offer-"):
        ev = dedupe_key[len("offer-"):]
        return [{"action": "accept", "event_id": ev}, {"action": "decline", "event_id": ev}]
    if kind in ("dr_auto_ac", "dr_auto_shift"):
        return [{"action": "override", "event_id": "AUTO-AC" if kind == "dr_auto_ac" else "AUTO-PUMP"}]
    return [{"action": "ack"}]


@router.get("/api/household/{household_id}/alerts")
async def household_alerts(household_id: str, run_id: str, at: datetime | None = None,
                           since: datetime | None = None, accept_language: str | None = Header(None)) -> list[dict]:
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, at)
        lang = _lang(accept_language, c.hh["lang"])
        rows = await conn.fetch(
            """SELECT id, kind, lang, body, payload, sent_at, dedupe_key, read_at FROM message
               WHERE run_id = $1 AND household_id = $2 AND channel = 'app' AND sent_at <= $3
                 AND ($4::timestamptz IS NULL OR sent_at > $4)
               ORDER BY sent_at DESC, id DESC""", run_id, household_id, c.cutoff, since)
    out = []
    for r in rows:
        body = r["body"]
        if lang != r["lang"]:
            try:
                body = render(r["kind"], lang, _payload(r["payload"]), r["sent_at"])
            except Exception:
                pass   # keep the stored text if it can't be re-rendered
        out.append({"id": r["id"], "kind": r["kind"], "channel": "app", "lang": lang, "body": body,
                    "sent_at": _iso(r["sent_at"]), "read": r["read_at"] is not None and r["read_at"] <= c.cutoff,
                    "actions": _alert_actions(r["kind"], r["dedupe_key"])})
    return out


@router.post("/api/household/{household_id}/alerts/{alert_id}/read")
async def household_alert_read(household_id: str, alert_id: int, run_id: str, at: datetime | None = None) -> dict:
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, at)
        row = await conn.fetchrow("UPDATE message SET read_at = coalesce(read_at, coalesce($4, sent_at)) "
                                  "WHERE id = $1 AND run_id = $2 AND household_id = $3 RETURNING id, read_at",
                                  alert_id, run_id, c.id, at)
    if row is None:
        raise HTTPException(404, "no such alert for this household and run")
    return {"id": row["id"], "read_at": _iso(row["read_at"])}


@router.get("/api/household/{household_id}/offers")
async def household_offers(household_id: str, run_id: str, at: datetime | None = None) -> list[dict]:
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, at)
        offers = await _sms_offers(conn, c) + await _auto_events(conn, c)
    return sorted(offers, key=lambda o: o["window_start"])


@router.post("/api/household/{household_id}/offers/{event_id}/reply")
async def household_offer_reply(household_id: str, event_id: str, run_id: str, at: datetime | None = None,
                                body: dict = Body(..., examples=[{"accept": True}])) -> dict:
    """Accept or decline an SMS/app DR offer. `at` (the replay's now)
    defaults to the moment the offer was sent."""
    if not isinstance(body.get("accept"), bool):
        raise HTTPException(422, 'body must be {"accept": true|false}')
    accept = body["accept"]
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, at)
        offer = await conn.fetchrow(
            """SELECT o.sent_at, o.replied, o.response, e.window_start FROM dr_offer o
               JOIN dr_event e ON e.run_id = o.run_id AND e.id = o.event_id
               WHERE o.run_id = $1 AND o.event_id = $2 AND o.household_id = $3
                 AND NOT o.is_holdout AND o.sent_at IS NOT NULL""", run_id, event_id, household_id)
        if offer is None:
            raise HTTPException(404, "no offer sent to this household for that event")
        when = at or offer["sent_at"]
        if when < offer["sent_at"]:
            raise HTTPException(409, "the offer had not been sent yet at that time")
        if when >= offer["window_start"]:
            raise HTTPException(409, "the event has started; replies are closed")
        if offer["response"] is not None or offer["replied"]:
            raise HTTPException(409, "already replied")
        async with conn.transaction():
            await conn.execute("UPDATE dr_offer SET response = $1, responded_at = $2, replied = $3 "
                               "WHERE run_id = $4 AND event_id = $5 AND household_id = $6",
                               "accepted" if accept else "declined", when, accept, run_id, event_id, household_id)
            await conn.execute("UPDATE message SET reply = $1, replied_at = $2 WHERE run_id = $3 AND household_id = $4 "
                               "AND dedupe_key = $5", "YES" if accept else "NO", when, run_id, household_id,
                               f"offer-{event_id}")
        c.cutoff = max(c.cutoff, when)
        return next(o for o in await _sms_offers(conn, c) if o["event_id"] == event_id)


@router.post("/api/household/{household_id}/events/{event_id}/override")
async def household_override(household_id: str, event_id: str, run_id: str, at: datetime | None = None,
                             channel: str = "app") -> dict:
    """One-tap override of an automated event (AUTO-AC / AUTO-PUMP). No
    payment for it, no penalty. `at` defaults to the event's start."""
    if event_id not in AUTO_EVENTS:
        raise HTTPException(404, f"only automated events can be overridden: {sorted(AUTO_EVENTS)}")
    if channel not in ("app", "sms"):
        raise HTTPException(422, "channel must be app or sms")
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, None)        # see every event of the run
        event = next((e for e in await _auto_events(conn, c) if e["event_id"] == event_id), None)
        if event is None:
            raise HTTPException(404, "this household is not in that automated event")
        when = at or _parse_ts(event["window_start"])
        if when < _parse_ts(event["sent_at"]):
            raise HTTPException(409, "the event had not been announced yet at that time")
        if when >= _parse_ts(event["window_end"]):
            raise HTTPException(409, "the event is over")
        async with conn.transaction():
            await conn.execute("INSERT INTO dr_override (run_id, household_id, event_id, overridden_at, channel) "
                               "VALUES ($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING", run_id, household_id, event_id, when, channel)
            ev_id = await conn.fetchval("SELECT id FROM event WHERE run_id = $1 AND kind::text = $2 ORDER BY ts LIMIT 1",
                                        run_id, AUTO_EVENTS[event_id])
            await conn.execute("UPDATE message SET reply = 'STOP', replied_at = $1 WHERE run_id = $2 AND household_id = $3 "
                               "AND dedupe_key = $4 AND reply IS NULL", when, run_id, household_id, f"event-{ev_id}")
        c.cutoff = max(when, c.cutoff)
        return next(e for e in await _auto_events(conn, c) if e["event_id"] == event_id)


@router.get("/api/household/{household_id}/earnings")
async def household_earnings(household_id: str, run_id: str, at: datetime | None = None) -> dict:
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, at)
        rows = await conn.fetch("SELECT id, date, entry_type::text AS type, amount_paise, matched_kwh, linked_event_id, "
                                "payout_scaling_factor, period_budget_paise "
                                "FROM ledger WHERE run_id = $1 AND household_id = $2 ORDER BY date, id", run_id, household_id)
        overridden = {r["event_id"] for r in await conn.fetch(
            "SELECT event_id FROM dr_override WHERE run_id = $1 AND household_id = $2 AND overridden_at <= $3",
            run_id, household_id, c.cutoff)}
        backup_premise = bool(await conn.fetchval("SELECT 1 FROM premise_backup WHERE household_id = $1", household_id))
    month = (c.at or c.run["sim_start"]).astimezone(IST)
    by_type = {t: 0 for t in EARNING_TYPES}
    by_programme = {"sms_offer": 0, "pump_shift": 0, "ac_event": 0}
    entries, fees, this_month = [], 0, 0
    pool = None     # the latest settled day's pooled payments (solar absorbed, battery rebate)
    for r in rows:
        settled_at = datetime.combine(r["date"], datetime.min.time(), timezone.utc) + SETTLED_AFTER
        if settled_at > c.cutoff or r["linked_event_id"] in overridden:
            continue
        amount = int(r["amount_paise"])
        if r["type"] in POOL_TYPES:
            if pool is None or pool["date"] != r["date"].isoformat():
                pool = {"date": r["date"].isoformat(), "scaling_factor": float(r["payout_scaling_factor"]),
                        "period_budget_paise": int(r["period_budget_paise"]), "matched_kwh": 0.0, "paid_paise": 0}
            pool["matched_kwh"] = round(pool["matched_kwh"] + float(r["matched_kwh"] or 0), 3)
            pool["paid_paise"] += amount
        if r["type"] == "backup_fee":
            fees += amount
            continue
        if amount == 0:
            continue
        programme = None
        if r["type"] == "dr_incentive":
            programme = {"AUTO-AC": "ac_event", "AUTO-PUMP": "pump_shift"}.get(r["linked_event_id"], "sms_offer")
            by_programme[programme] += amount
        by_type[r["type"]] = by_type.get(r["type"], 0) + amount
        if (r["date"].year, r["date"].month) == (month.year, month.month):
            this_month += amount
        kwh = float(r["matched_kwh"]) if r["matched_kwh"] is not None else None
        if r["type"] in GROUPED_TYPES:
            # Settlement writes one of these per 15-minute slot: show the
            # day as one line (id = its first slot; the detail sums the day).
            day = next((e for e in reversed(entries) if e["type"] == r["type"] and e["date"] == r["date"].isoformat()), None)
            if day is not None:
                day["amount_paise"] += amount
                day["kwh"] = (day["kwh"] or 0) + (kwh or 0)
                day["slots"] += 1
                continue
        entries.append({"id": r["id"], "date": r["date"].isoformat(), "type": r["type"], "programme": programme,
                        "amount_paise": amount, "kwh": kwh, "event_id": r["linked_event_id"],
                        "slots": 1})
    for e in entries:
        e["kwh"] = _round(e["kwh"])
    out = {"total_paise": sum(by_type.values()), "this_month_paise": this_month, "by_type": by_type,
           "by_programme": by_programme, "entries": entries, "pool": pool}
    if backup_premise:
        out["backup_fees_paise"] = fees
    return out


@router.get("/api/household/{household_id}/earnings/{entry_id}")
async def household_earning_detail(household_id: str, entry_id: int, run_id: str, at: datetime | None = None) -> dict:
    """One ledger entry with what it was worked out from ("why this amount").
    404 if it isn't this household's, or isn't settled yet at `at`."""
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, at)
        r = await conn.fetchrow(
            """SELECT id, date, entry_type::text AS type, amount_paise, matched_kwh, deficit_kwh, rank_snapshot,
                      payout_scaling_factor, period_budget_paise, linked_event_id, running_balance_paise
               FROM ledger WHERE run_id = $1 AND household_id = $2 AND id = $3""", run_id, household_id, entry_id)
        settled_at = datetime.combine(r["date"], datetime.min.time(), timezone.utc) + SETTLED_AFTER if r else None
        if r is None or settled_at > c.cutoff:
            raise HTTPException(404, "no settled entry with that id for this household and run")
        slots = 1
        if r["type"] in GROUPED_TYPES:
            # The statement shows the day as one line under its first slot's id.
            day = await conn.fetchrow(
                """SELECT coalesce(min(id) FILTER (WHERE amount_paise > 0), min(id)) AS first_id, count(*) FILTER (WHERE amount_paise > 0) AS slots,
                          sum(amount_paise)::bigint AS amount_paise,
                          coalesce(sum(matched_kwh) FILTER (WHERE amount_paise > 0), sum(matched_kwh)) AS matched_kwh,
                          (array_agg(running_balance_paise ORDER BY id DESC))[1] AS running_balance_paise
                   FROM ledger WHERE run_id = $1 AND household_id = $2 AND date = $3 AND entry_type::text = $4""",
                run_id, household_id, r["date"], r["type"])
            r = dict(r) | {k: day[k] for k in ("amount_paise", "matched_kwh", "running_balance_paise")} | {"id": day["first_id"]}
            slots = int(day["slots"])
        n_ranked = None
        if r["rank_snapshot"] is not None:
            n_ranked = await conn.fetchval("SELECT count(*) FROM ledger WHERE run_id = $1 AND date = $2 AND entry_type::text = $3",
                                           run_id, r["date"], r["type"])
        pool_kwh = None
        if r["type"] == "discharge_rebate":
            # The rebate shares out the battery's discharge that day, as settlement counts it.
            pool_kwh = await conn.fetchval("SELECT coalesce(sum(setpoint_kw) FILTER (WHERE setpoint_kw > 0), 0) * 0.25 "
                                           "FROM dispatch WHERE run_id = $1", run_id)
        offer = None
        if r["type"] == "dr_incentive" and r["linked_event_id"] not in AUTO_EVENTS:
            o = next((o for o in await _sms_offers(conn, c) if o["event_id"] == r["linked_event_id"]), None)
            if o:
                offer = {k: o[k] for k in ("event_id", "level_rs", "window_start", "window_end", "verified_kwh")}
    if r["type"] == "dr_incentive":
        basis = {"AUTO-AC": "ac_event", "AUTO-PUMP": "pump_fee"}.get(r["linked_event_id"], "verified_reduction")
    else:
        basis = {"absorption_payment": "solar_absorbed", "discharge_rebate": "battery_rebate", "backup_fee": "backup_fee"}.get(r["type"], r["type"])
    return {"id": r["id"], "date": r["date"].isoformat(), "type": r["type"], "basis": basis,
            "amount_paise": int(r["amount_paise"]),
            "matched_kwh": _round(r["matched_kwh"]), "deficit_kwh": _round(r["deficit_kwh"]),
            "rank": r["rank_snapshot"], "ranked_of": n_ranked,
            "scaling_factor": float(r["payout_scaling_factor"]), "period_budget_paise": int(r["period_budget_paise"]),
            "event_id": r["linked_event_id"], "offer": offer, "running_balance_paise": int(r["running_balance_paise"]),
            "slots": slots, "battery_discharge_kwh": _round(pool_kwh, 1)}


def _round(v, n: int = 3):
    return round(float(v), n) if v is not None else None


@router.get("/api/household/{household_id}/usage")
async def household_usage(household_id: str, run_id: str, at: datetime | None = None) -> dict:
    """The latest day whose meter data has arrived by `at` (it arrives a
    day late), compared with similar homes (same PV / business status)."""
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, at)
        last = await conn.fetchval("SELECT max(ts_end) FROM meter_interval WHERE run_id = $1 AND household_id = $2 "
                                   "AND received_at <= $3", run_id, household_id, c.cutoff)
        if last is None:
            return {"date": None, "intervals": [], "total_import_kwh": None, "similar_homes_median_kwh": None,
                    "evening_share": None, "reason": "no meter data has arrived for this run yet"}
        day = (last - timedelta(minutes=15)).date()
        lo = datetime.combine(day, datetime.min.time(), timezone.utc)
        hi = lo + timedelta(days=1)
        rows = await conn.fetch("SELECT ts_end, import_kwh, export_kwh FROM meter_interval WHERE run_id = $1 "
                                "AND household_id = $2 AND ts_end > $3 AND ts_end <= $4 AND received_at <= $5 ORDER BY ts_end",
                                run_id, household_id, lo, hi, c.cutoff)
        median = await conn.fetchval(
            """SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY total) FROM (
                 SELECT m.household_id, sum(m.import_kwh) AS total FROM meter_interval m JOIN household h ON h.id = m.household_id
                 WHERE m.run_id = $1 AND m.ts_end > $2 AND m.ts_end <= $3 AND m.received_at <= $4
                   AND h.has_pv = $5 AND h.is_business = $6 AND m.household_id <> $7
                 GROUP BY m.household_id) t""", run_id, lo, hi, c.cutoff, c.hh["has_pv"], c.hh["is_business"], household_id)
    total = sum(float(r["import_kwh"]) for r in rows)
    evening = sum(float(r["import_kwh"]) for r in rows
                  if 18 <= (r["ts_end"] - timedelta(minutes=15)).astimezone(IST).hour < 22)
    return {"date": day.isoformat(),
            "intervals": [{"ts_end": _iso(r["ts_end"]), "import_kwh": round(float(r["import_kwh"]), 4),
                           "export_kwh": round(float(r["export_kwh"]), 4)} for r in rows],
            "total_import_kwh": round(total, 2), "total_export_kwh": round(sum(float(r["export_kwh"]) for r in rows), 2),
            "similar_homes_median_kwh": round(float(median), 2) if median is not None else None,
            "evening_share": round(evening / total, 3) if total > 0 else None}


@router.get("/api/household/{household_id}/consent")
async def household_consent(household_id: str) -> list[dict]:
    async with db.pool().acquire() as conn:
        if not await conn.fetchval("SELECT 1 FROM household WHERE id = $1", household_id):
            raise HTTPException(404, f"no household {household_id!r}")
        rows = await conn.fetch("SELECT purpose::text AS purpose, granted, changed_at FROM consent WHERE household_id = $1",
                                household_id)
    known = {r["purpose"]: r for r in rows}
    return [{"purpose": p, "granted": bool(known[p]["granted"]) if p in known else False,
             "changed_at": _iso(known[p]["changed_at"]) if p in known else None} for p in CONSENT_PURPOSES]


@router.post("/api/household/{household_id}/consent/{purpose}")
async def household_set_consent(household_id: str, purpose: str, granted: bool) -> dict:
    if purpose not in CONSENT_PURPOSES:
        raise HTTPException(422, f"purpose must be one of {list(CONSENT_PURPOSES)}")
    async with db.pool().acquire() as conn:
        if not await conn.fetchval("SELECT 1 FROM household WHERE id = $1", household_id):
            raise HTTPException(404, f"no household {household_id!r}")
        row = await conn.fetchrow(
            """INSERT INTO consent (household_id, purpose, granted, changed_at) VALUES ($1, $2, $3, now())
               ON CONFLICT (household_id, purpose) DO UPDATE SET granted = $3, changed_at = now()
               RETURNING changed_at""", household_id, purpose, granted)
    return {"purpose": purpose, "granted": granted, "changed_at": _iso(row["changed_at"])}


def _enrolment(r) -> dict:
    return {"id": r["id"], "programme": r["programme"], "channel": r["channel"], "status": r["status"],
            "requested_at": _iso(r["requested_at"]), "updated_at": _iso(r["updated_at"])}


@router.post("/api/household/{household_id}/enrol")
async def household_enrol(household_id: str, body: dict = Body(..., examples=[{"programme": "pump_smart_plug"}])) -> dict:
    """Ask to join a programme. Repeating a pending request returns it."""
    programme, channel = body.get("programme"), body.get("channel", "app")
    if programme not in PROGRAMMES:
        raise HTTPException(422, f"programme must be one of {list(PROGRAMMES)}")
    if channel not in ("app", "sms", "field"):
        raise HTTPException(422, "channel must be app, sms or field")
    async with db.pool().acquire() as conn:
        if not await conn.fetchval("SELECT 1 FROM household WHERE id = $1", household_id):
            raise HTTPException(404, f"no household {household_id!r}")
        row = await conn.fetchrow(
            """INSERT INTO enrolment (household_id, programme, channel) VALUES ($1, $2, $3)
               ON CONFLICT (household_id, programme) WHERE status = 'requested' DO NOTHING RETURNING *""",
            household_id, programme, channel)
        if row is None:
            row = await conn.fetchrow("SELECT * FROM enrolment WHERE household_id = $1 AND programme = $2 "
                                      "AND status = 'requested'", household_id, programme)
    return _enrolment(row)


@router.get("/api/household/{household_id}/enrolments")
async def household_enrolments(household_id: str) -> list[dict]:
    async with db.pool().acquire() as conn:
        rows = await conn.fetch("SELECT * FROM enrolment WHERE household_id = $1 ORDER BY requested_at DESC", household_id)
    return [_enrolment(r) for r in rows]


@router.get("/api/demo/households")
async def demo_households(run_id: str = "normal") -> list[dict]:
    """A few representative homes for the app's demo picker."""
    async with db.pool().acquire() as conn:
        roles: list[tuple[str, str, list[str]]] = []     # role, description, candidates in preference order
        dr = await conn.fetch("SELECT household_id FROM dr_offer WHERE run_id = $1 AND replied AND NOT is_holdout "
                              "ORDER BY household_id", run_id)
        roles.append(("dr_participant", "Took part in tonight's power-saving request", [r[0] for r in dr]))
        pv = await conn.fetch("SELECT id FROM household WHERE has_pv ORDER BY pv_kwp DESC, id LIMIT 10")
        roles.append(("pv_home", "Rooftop solar home: earns for midday surplus", [r[0] for r in pv]))
        for kind, key, role, text in (("dr_auto_shift", "pump_homes", "pump_home", "Smart plug: pump / washer / EV runs at midday on neighbourhood solar"),
                                      ("dr_auto_ac", "ac_homes", "ac_home", "AC in the automated power-saving event")):
            p = _payload(await conn.fetchval("SELECT payload FROM event WHERE run_id = $1 AND kind::text = $2 LIMIT 1",
                                             run_id, kind))
            roles.append((role, text, sorted(p.get(key, []))))
        bp = await conn.fetch("SELECT pb.household_id, h.critical_class::text AS cls FROM premise_backup pb "
                              "JOIN household h ON h.id = pb.household_id ORDER BY pb.priority_class, pb.household_id")
        if bp:
            roles.append(("backup_premise", f"Critical premise ({bp[0]['cls']}): kept on backup in an outage",
                          [r["household_id"] for r in bp]))
        phases = {r["id"]: r["phase"] for r in await conn.fetch("SELECT id, phase FROM household")}
    seen, out = set(), []
    for role, text, candidates in roles:
        # A different home per role where possible; otherwise reuse one (it plays both roles).
        hid = next((h for h in candidates if h not in seen), candidates[0] if candidates else None)
        if hid:
            seen.add(hid)
            out.append({"household_id": hid, "role": role, "description": text, "phase": phases.get(hid)})
    return out


# --- Inbound SMS (C-4) -------------------------------------------------------
# The SMS provider (mocks/sms_service.py today) forwards each reply here, the
# way a real gateway calls a webhook. A reply is matched to the message it
# answers by our message id (sent to the provider as meta.message_id), then
# acted on with the same rules as the app: YES / NO on a DR offer, STOP on an
# automated AC or pump event. Anything else is only stored.

_REPLY_WORDS = {
    "YES": "yes", "Y": "yes", "OK": "yes", "HAAN": "yes", "ಹೌದು": "yes",
    "NO": "no", "N": "no", "ಇಲ್ಲ": "no", "ಬೇಡ": "no",
    "STOP": "stop", "ನಿಲ್ಲಿಸಿ": "stop",
}


def _reply_word(text: str) -> str | None:
    words = text.strip().split()
    return _REPLY_WORDS.get(words[0].strip(".,!").upper()) if words else None


@router.post("/api/sms/inbound")
async def sms_inbound(body: dict = Body(..., examples=[{"message_id": 812, "from": "HH-013", "body": "YES",
                                                         "received_at": "2026-04-26T16:30:00Z"}])) -> dict:
    """An SMS reply. Body: `message_id` (ours), `from` (household id),
    `body` (the text), optional `received_at` (simulated time; without it
    the same defaults as the app apply). 404 if the message doesn't exist
    or wasn't sent to `from`. Otherwise 200 with what was done:
    `{"action": "accept"|"decline"|"override"|null, "applied": bool, "detail"}`;
    a reply that can't be applied (too late, already replied) is stored and
    reported with `applied: false`, so the provider doesn't retry it."""
    text = body.get("body")
    if not isinstance(body.get("message_id"), int) or not isinstance(text, str):
        raise HTTPException(422, 'body must include "message_id" (int) and "body" (str)')
    at = _parse_ts(body.get("received_at"))
    async with db.pool().acquire() as conn:
        msg = await conn.fetchrow("SELECT id, run_id, household_id, kind, dedupe_key FROM message "
                                  "WHERE id = $1 AND channel = 'sms'", body["message_id"])
        if msg is None or (body.get("from") is not None and body["from"] != msg["household_id"]):
            raise HTTPException(404, "no SMS with that id was sent to that household")

    word = _reply_word(text)
    run_id, hh, kind, key = msg["run_id"], msg["household_id"], msg["kind"], msg["dedupe_key"] or ""
    action = None
    if kind == "dr_offer" and key.startswith("offer-") and word in ("yes", "no", "stop"):
        action = "accept" if word == "yes" else "decline"
    elif kind in ("dr_auto_ac", "dr_auto_shift") and word in ("no", "stop"):
        action = "override"

    detail = None
    if action is not None:
        try:
            if action == "override":
                await household_override(hh, "AUTO-AC" if kind == "dr_auto_ac" else "AUTO-PUMP", run_id, at, channel="sms")
            else:
                await household_offer_reply(hh, key[len("offer-"):], run_id, at, body={"accept": action == "accept"})
            return {"action": action, "applied": True, "detail": None}
        except HTTPException as e:
            detail = e.detail

    # Not acted on: keep the text on the SMS it answers. Without a time, use
    # the SMS's sending time (as the app's reply does), not the wall clock:
    # the run is a recorded day.
    async with db.pool().acquire() as conn:
        await conn.execute("UPDATE message SET reply = $1, replied_at = coalesce($2, sent_at) WHERE id = $3",
                           text.strip(), at, msg["id"])
    return {"action": action, "applied": False, "detail": detail}


# --- Community and profile (C-3) --------------------------------------------

COMMUNITY_EVENT_KINDS = ("load_shedding_notice", "grid_loss", "grid_return", "overload_trip", "backup_start",
                         "island_start", "island_end", "restore", "dr_auto_ac", "dr_auto_shift", "dr_event_start")


@router.get("/api/household/{household_id}/community")
async def household_community(household_id: str, run_id: str, at: datetime | None = None) -> dict:
    """The neighbourhood as this household can see it at `at`: battery
    charge, what LEO has paid out (settled), the critical premises kept on
    backup (by category, and only those that agreed to be shown), and
    recent events."""
    async with db.pool().acquire() as conn:
        c = await _ctx(conn, household_id, run_id, at)
        batteries = await _batteries(conn, c)
        settled_by = c.cutoff - SETTLED_AFTER       # entries dated on or before this day are settled
        paid = await conn.fetchrow(
            """SELECT coalesce(sum(amount_paise), 0)::bigint AS paise,
                      count(DISTINCT household_id) FILTER (WHERE amount_paise > 0) AS n
               FROM ledger WHERE run_id = $1 AND entry_type::text <> 'backup_fee' AND date <= $2::date""",
            run_id, settled_by.date())
        starts = [e for e in await _events(conn, c, "backup_start")]
        restores = await _events(conn, c, "restore")
        premise_minutes, premises_on_backup = 0.0, set()
        for s_ev in starts:
            for p in s_ev["payload"].get("premises", []):
                pid = p.get("household_id")
                end = next((r["ts"] for r in restores if r["ts"] >= s_ev["ts"] and pid in r["payload"].get("household_ids", [])), None)
                premise_minutes += ((end or c.cutoff) - s_ev["ts"]).total_seconds() / 60
                premises_on_backup.add(pid)
        backup_kwh = await conn.fetchval("SELECT coalesce(sum(backup_kwh), 0)::float8 FROM premise_meter "
                                         "WHERE run_id = $1 AND ts_end <= $2", run_id, c.cutoff)
        shown = await conn.fetch(
            """SELECT h.critical_class::text AS category, p.priority_class FROM premise_backup p
               JOIN household h ON h.id = p.household_id
               JOIN consent k ON k.household_id = p.household_id AND k.purpose = 'critical_premise_disclosure' AND k.granted
               ORDER BY p.priority_class, h.critical_class""")
        n_premises = await conn.fetchval("SELECT count(*) FROM premise_backup")
        events = await _events(conn, c, *COMMUNITY_EVENT_KINDS)
    recent = [{"kind": e["kind"], "ts": _iso(e["ts"])} for e in events if c.in_scope(e["scope"])][-8:][::-1]
    return {"run_id": run_id, "at": _iso(at), "batteries": batteries,
            "paid_out_paise": int(paid["paise"]), "households_paid": int(paid["n"]),
            "backup": {"premises_registered": int(n_premises), "premises_served": len(premises_on_backup),
                       "premise_minutes": round(premise_minutes), "kwh": round(float(backup_kwh), 1),
                       "shown": [dict(r) for r in shown]},
            "recent_events": recent}


@router.get("/api/household/{household_id}/profile")
async def household_profile(household_id: str) -> dict:
    """The connection and, for a critical premise, its backup registration.
    Not run-scoped."""
    async with db.pool().acquire() as conn:
        h = await conn.fetchrow("SELECT id, phase::text AS phase, bus_id, sanctioned_load_kw, has_pv, pv_kwp, is_business, "
                                "is_critical, critical_class::text AS critical_class, enrolled_at, lang FROM household WHERE id = $1",
                                household_id)
        if h is None:
            raise HTTPException(404, f"no household {household_id!r}")
        b = await conn.fetchrow("SELECT priority_class, max_current_a FROM premise_backup WHERE household_id = $1", household_id)
    return {"household_id": h["id"], "phase": h["phase"], "bus_id": h["bus_id"], "lang": h["lang"],
            "sanctioned_load_kw": _round(h["sanctioned_load_kw"], 2), "has_pv": h["has_pv"],
            "pv_kwp": _round(h["pv_kwp"], 2) if h["has_pv"] else None, "is_business": h["is_business"],
            "enrolled_at": h["enrolled_at"].isoformat() if h["enrolled_at"] else None,
            "backup": ({"category": h["critical_class"], "priority_class": b["priority_class"],
                        "max_current_a": float(b["max_current_a"])} if b else None)}
