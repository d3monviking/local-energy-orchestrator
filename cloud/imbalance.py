"""cloud/imbalance.py — recurring phase imbalance, from the busbar CTs, as a "rebalance phase load" card for the DISCOM.

Homes are wired to one of three phases; over the years connections pile onto one. The heaviest phase sets the hottest
winding, so a DT can overload on one phase while the other two have room. The fix is a lineman moving a few service
connections at the pole (KERC Standards of Performance: 7 days), not a new transformer. LEO sees it in the busbar CT
readings (sensor_reading.active_power_kw, migration 006), which measure each phase's feeder load with the battery block
excluded, so the battery does not hide the imbalance.

Rule (all thresholds are module constants):
  * each day, the mean evening load per phase (17:00-23:00 IST), from days with at least half the evening's readings;
  * a day is imbalanced when the heaviest phase is at least IMBALANCE_MIN (10%) above the three-phase mean (NEMA-style
    unbalance: max deviation from the mean over the mean), or IMBALANCE_MIN_LOADED (5%) on an evening its peak runs
    above 90% of its rating (on the modelled rural DT, 9.7% average unbalance with the heavy phase overloading: the
    10% rule alone flagged 2 of 26 fortnights, yet rebalancing halved its failures);
  * the imbalance is recurring when, over the last WINDOW_DAYS with at least MIN_DAYS usable days, at least
    RECURRING_SHARE of days are imbalanced and the same phase is the heaviest on at least RECURRING_SHARE of those.

The card names the heavy phase, the light phase, the kW to move (heavy-phase mean less the three-phase mean), the
number of homes that is (from the meters of homes on that phase when LEO has them), and how often the heavy phase went
above its rating. After the DISCOM marks it resolved, LEO checks the following days and records whether the
imbalance actually went (evidence.verification), so a rebalancing that did not happen or did not hold is visible.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import psycopg2.extras

from cloud import webhook
from cloud.recommendations import ACTION_BY_ISSUE, RecommendationDraft, _next_rec_id, write_recommendations

log = logging.getLogger("leo.imbalance")

PHASES = ("R", "Y", "B")
IST = timedelta(hours=5, minutes=30)
EVENING_IST = (17.0, 23.0)       # the evening peak, when the heaviest phase matters
INTERVALS_PER_EVENING = int((EVENING_IST[1] - EVENING_IST[0]) * 4)
IMBALANCE_MIN = 0.10             # heaviest phase 10% above the three-phase mean ...
IMBALANCE_MIN_LOADED = 0.05      # ... or 5% on an evening the heavy phase peaks above NEAR_RATING of its rating, when it matters
NEAR_RATING = 0.9
WINDOW_DAYS = 14
MIN_DAYS = 10
RECURRING_SHARE = 0.7
VERIFY_MIN_DAYS = 5              # days of readings after "resolved" before LEO says whether it worked
PF = 0.95                        # kW per kVA of rating, as eval/sweep.py
ISSUE = "recurring_phase_imbalance"


@dataclass
class DayPhase:
    day: str                      # IST date
    mean_kw: dict                 # phase -> mean evening kW
    peak_kw: dict                 # phase -> highest evening interval kW


def evening_days(rows: list[tuple]) -> list[DayPhase]:
    """rows: (ts_end UTC, phase, kW). One entry per IST day whose evening has at least half its readings on every
    phase."""
    by: dict = {}
    for ts, ph, kw in rows:
        if kw is None:
            continue
        loc = ts + IST
        h = loc.hour + loc.minute / 60.0 - 0.25       # the interval ENDING at ts starts 15 min earlier
        if not (EVENING_IST[0] <= h < EVENING_IST[1]):
            continue
        by.setdefault(loc.date().isoformat(), {p: [] for p in PHASES})[ph].append(float(kw))
    out = []
    for day, d in sorted(by.items()):
        if all(len(d[p]) >= INTERVALS_PER_EVENING / 2 for p in PHASES):
            out.append(DayPhase(day, {p: sum(d[p]) / len(d[p]) for p in PHASES}, {p: max(d[p]) for p in PHASES}))
    return out


def unbalance(mean_kw: dict) -> tuple[float, str, str]:
    """(max deviation from the mean / mean, heaviest phase, lightest phase)."""
    m = sum(mean_kw.values()) / 3.0
    heavy = max(PHASES, key=lambda p: mean_kw[p])
    light = min(PHASES, key=lambda p: mean_kw[p])
    if m <= 0:
        return 0.0, heavy, light
    return max(abs(mean_kw[p] - m) for p in PHASES) / m, heavy, light


def assess(days: list[DayPhase], rating_kw_phase: float) -> dict | None:
    """The recurring-imbalance finding for these days, or None if there is none (or too few usable days)."""
    if len(days) < MIN_DAYS:
        return None
    flagged = []
    for d in days:
        u, heavy, light = unbalance(d.mean_kw)
        if u >= IMBALANCE_MIN or (u >= IMBALANCE_MIN_LOADED and d.peak_kw[heavy] > NEAR_RATING * rating_kw_phase):
            flagged.append((d, u, heavy, light))
    if len(flagged) < RECURRING_SHARE * len(days):
        return None
    heavy = max(PHASES, key=lambda p: sum(1 for f in flagged if f[2] == p))
    same = [f for f in flagged if f[2] == heavy]
    if len(same) < RECURRING_SHARE * len(flagged):
        return None
    mean = {p: sum(f[0].mean_kw[p] for f in same) / len(same) for p in PHASES}
    light = min(PHASES, key=lambda p: mean[p])
    avg = sum(mean.values()) / 3.0
    over = sum(1 for d in days if d.peak_kw[heavy] > rating_kw_phase)
    near = sum(1 for d in days if d.peak_kw[heavy] > NEAR_RATING * rating_kw_phase)
    severity = "high" if over >= 3 else ("medium" if near >= 3 else "low")
    return {
        "phase": heavy, "to_phase": light, "move_kw": round(mean[heavy] - avg, 2),
        "unbalance_pct": round(100 * (mean[heavy] - avg) / avg, 1) if avg > 0 else None,
        "evening_mean_kw": {p: round(mean[p], 2) for p in PHASES},
        "days_usable": len(days), "days_imbalanced": len(flagged), "days_heaviest": len(same),
        "days_heavy_phase_over_rating": over, "days_heavy_phase_over_90pct": near,
        "rating_kw_phase": round(rating_kw_phase, 2), "first_day": days[0].day, "last_day": days[-1].day,
        "severity": severity,
    }


# ------------------------------------------------------------------ database

def site(conn) -> tuple[str, str, float]:
    """(neighbourhood id, DT id, per-phase rating in kW)."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, dt_id, transformer_kva FROM neighbourhood ORDER BY id LIMIT 1")
        row = cur.fetchone()
    conn.rollback()
    if row is None:
        raise LookupError("no neighbourhood registered")
    return row[0], row[1], float(row[2]) / 3.0 * PF


def busbar_rows(conn, nb: str, since: datetime, until: datetime) -> list[tuple]:
    """(ts_end, phase, kW) from the busbar CTs across every run (a live day is a run), latest reading per interval."""
    with conn.cursor() as cur:
        cur.execute("""SELECT DISTINCT ON (r.ts_end, s.phase) r.ts_end, s.phase::text, r.active_power_kw
                       FROM sensor_reading r JOIN sensor s ON s.id = r.sensor_id JOIN bus b ON b.id = s.bus_id
                       WHERE b.neighbourhood_id = %s AND s.placement = 'busbar' AND r.supply_present AND r.active_power_kw IS NOT NULL
                         AND r.ts_end > %s AND r.ts_end <= %s
                       ORDER BY r.ts_end, s.phase, r.run_id DESC""", (nb, since, until))
        rows = cur.fetchall()
    conn.rollback()
    return rows


def homes_to_move(conn, nb: str, phase: str, move_kw: float, since: datetime, until: datetime) -> dict:
    """How many homes `move_kw` is: the mean evening kW per home on `phase`, from LEO's meters where it has them."""
    with conn.cursor() as cur:
        cur.execute("""SELECT count(DISTINCT m.household_id), sum(m.import_kwh), count(*)
                       FROM meter_interval m JOIN household h ON h.id = m.household_id JOIN bus b ON b.id = h.bus_id
                       WHERE b.neighbourhood_id = %s AND h.phase::text = %s AND m.ts_end > %s AND m.ts_end <= %s
                         AND (extract(hour FROM m.ts_end AT TIME ZONE 'Asia/Kolkata') * 60
                              + extract(minute FROM m.ts_end AT TIME ZONE 'Asia/Kolkata') - 15) >= %s
                         AND (extract(hour FROM m.ts_end AT TIME ZONE 'Asia/Kolkata') * 60
                              + extract(minute FROM m.ts_end AT TIME ZONE 'Asia/Kolkata') - 15) < %s""",
                    (nb, phase, since, until, EVENING_IST[0] * 60, EVENING_IST[1] * 60))
        n_homes, kwh, n_rows = cur.fetchone()
        cur.execute("""SELECT count(*) FROM household h JOIN bus b ON b.id = h.bus_id
                       WHERE b.neighbourhood_id = %s AND h.phase::text = %s""", (nb, phase))
        on_phase = cur.fetchone()[0]
    conn.rollback()
    if not n_homes or not kwh or not n_rows:
        return {"homes_on_phase": on_phase, "homes_to_move": None, "basis": "no meter data on this phase"}
    kw_per_home = float(kwh) / (n_rows * 0.25)
    return {"homes_on_phase": on_phase, "homes_to_move": max(1, round(move_kw / kw_per_home)) if kw_per_home > 0 else None,
            "evening_kw_per_metered_home": round(kw_per_home, 3), "metered_homes": n_homes,
            "basis": "LEO meters on this phase" + ("" if n_homes >= on_phase else f" ({n_homes} of {on_phase} homes)")}


def _open_card(conn, dt_id: str) -> tuple | None:
    """The newest imbalance card for this DT in any run: (run_id, rec_id, status, status_changed_at, evidence)."""
    with conn.cursor() as cur:
        cur.execute("""SELECT run_id, rec_id, status::text, status_changed_at, evidence FROM recommendation
                       WHERE dt_id = %s AND issue = %s ORDER BY window_end DESC, rec_id DESC LIMIT 1""", (dt_id, ISSUE))
        row = cur.fetchone()
    conn.rollback()
    return row


def escalate_imbalance(conn, run_id: str, now: datetime) -> list[tuple[str, str]]:
    """Raise a rebalancing card for a recurring imbalance (one per DT while one is open), or record whether a resolved
    one worked. Safe to repeat. Returns [(what, "created" | "updated" | "unchanged")]."""
    nb, dt_id, rating = site(conn)
    since = now - timedelta(days=WINDOW_DAYS)
    card = _open_card(conn, dt_id)
    if card is not None and card[2] != "resolved":
        return [(f"{card[1]}:{ISSUE}", "unchanged")]          # one card while BESCOM has it in hand
    if card is not None and card[2] == "resolved":
        if "verification" not in card[4]:
            return [_verify(conn, nb, card, now)]
        since = max(since, card[3])                            # a new card only from evenings after the last fix
    found = assess(evening_days(busbar_rows(conn, nb, since, now)), rating)
    if found is None:
        return []
    homes = homes_to_move(conn, nb, found["phase"], found["move_kw"], since, now)
    start = datetime.fromisoformat(found["first_day"]).replace(tzinfo=timezone.utc) - IST
    draft = RecommendationDraft(
        rec_id=_next_rec_id(conn, start), dt_id=dt_id, phase=found["phase"], window_start=start, window_end=now,
        issue=ISSUE, severity=found.pop("severity"), residual_gap_kw=found["move_kw"],
        local_actions=["battery_dispatch"], recommended_action=ACTION_BY_ISSUE[ISSUE],
        evidence={"basis": "measured", "source": "busbar CT, battery excluded", **found, **homes,
                  "ask": f"move about {found['move_kw']:.1f} kW of evening load from phase {found['phase']} to phase "
                         f"{found['to_phase']}" + (f" (about {homes['homes_to_move']} connections)" if homes.get("homes_to_move") else ""),
                  "run_id": run_id})
    write_recommendations(conn, [draft], run_id, raised_at=now)
    return [(f"{draft.phase}:{ISSUE}", "created")]


def _verify(conn, nb: str, card: tuple, now: datetime) -> tuple[str, str]:
    """After "resolved": once VERIFY_MIN_DAYS of evenings are in, record whether the heavy phase came down."""
    run_id, rec_id, _, changed_at, ev = card
    ev = dict(ev)
    if "verification" in ev or changed_at is None:
        return (f"{rec_id}:{ISSUE}", "unchanged")
    days = evening_days(busbar_rows(conn, nb, changed_at, now))
    if len(days) < VERIFY_MIN_DAYS:
        return (f"{rec_id}:{ISSUE}", "unchanged")
    after = [unbalance(d.mean_kw)[0] for d in days]
    share = sum(1 for u in after if u >= IMBALANCE_MIN) / len(days)
    mean_after = {p: round(sum(d.mean_kw[p] for d in days) / len(days), 2) for p in PHASES}
    ev["verification"] = {"days": len(days), "from": days[0].day, "to": days[-1].day, "evening_mean_kw_after": mean_after,
                          "share_of_days_still_imbalanced": round(share, 2),
                          "unbalance_pct_after": round(100 * sum(after) / len(after), 1),
                          "worked": share < 1 - RECURRING_SHARE, "checked_at": now.isoformat()}
    with conn.cursor() as cur:
        cur.execute("UPDATE recommendation SET evidence = %s, updated_at = %s WHERE run_id = %s AND rec_id = %s",
                    (psycopg2.extras.Json(ev), now, run_id, rec_id))
        cur.execute("""SELECT rec_id, dt_id, phase::text, window_start, window_end, issue, severity::text, residual_gap_kw,
                               local_actions, recommended_action, evidence, status::text
                        FROM recommendation WHERE run_id = %s AND rec_id = %s""", (run_id, rec_id))
        r = cur.fetchone()
        webhook.enqueue_recommendation(cur, "recommendation.updated", run_id, {
            "rec_id": r[0], "dt_id": r[1], "phase": r[2], "window": [r[3].isoformat(), r[4].isoformat()], "issue": r[5],
            "severity": r[6], "residual_gap_kw": r[7], "local_actions": r[8], "recommended_action": r[9],
            "evidence": r[10], "status": r[11]})
    conn.commit()
    return (f"{rec_id}:{ISSUE}", "updated")
