"""cloud/energy_audit.py — DT energy audit: what went into the neighbourhood against what the DISCOM billed.

LEO's busbar sensors carry a CT per phase (sensor_reading.active_power_kw, migration 006), so every LEO site is a
metered DT: the energy fed to the LT network, phase by phase, every 15 minutes. KERC (Ch. 5): "around 50% of DTCs are
metered, in which only 40% of them are audited". The DISCOM supplies each consumer's billed energy for a period
(billed_energy); LEO compares, per phase and for the whole DT, and keeps the result (energy_audit).

    unaccounted = CT energy - (billed import - billed export)
    loss %      = unaccounted / (CT energy + billed export)

The denominator is all the energy delivered into the LT network: what came through the DT plus what rooftop solar
exported into it. Dividing by the CT's net energy alone overstates the loss wherever homes export (round 6: 44% instead
of 16% on a 25%-rooftop-solar DT with 12.8% hidden load), since export shrinks the net input but not the unbilled load.

The unaccounted energy is technical loss on the LT network plus energy nobody is billed for (hooking, bypassed or
faulty meters, load beyond what was assessed). LEO cannot tell which house; it can say which phase, how much, at what
time of day the feeder load runs highest relative to the billed homes, and that it is beyond technical loss. Above
LOSS_FLAG_PCT, with both data sets nearly complete, the DISCOM gets an inspection card.

Billed energy is attributed to a phase by the household register's phase (household.phase); after a rebalancing the
register must be updated or per-phase figures will be off while the DT total stays right.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone

import psycopg2.extras

from cloud.recommendations import RecommendationDraft, _next_rec_id, write_recommendations

log = logging.getLogger("leo.energy_audit")

PHASES = ("R", "Y", "B")
IST = timedelta(hours=5, minutes=30)
INTERVAL_H = 0.25
MIN_CT_COVERAGE = 0.9          # share of intervals with a CT reading; scaled up for the rest
MIN_BILLED_COVERAGE = 0.95     # share of the DT's consumers with a bill for the period
LOSS_FLAG_PCT = 15.0           # ASSUMPTION: above plausible LT technical loss (BESCOM total T&D loss 9.3% FY23, Hoskote 12.8%)
ISSUE = "dt_energy_loss"
ACTION = "loss_inspection"


def _utc(d: date) -> datetime:
    """Midnight IST of `d`, in UTC: billing periods are IST calendar days."""
    return datetime.combine(d, time(0), tzinfo=timezone.utc) - IST


def site(conn) -> tuple[str, str]:
    """(neighbourhood id, DT id)."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, dt_id FROM neighbourhood ORDER BY id LIMIT 1")
        row = cur.fetchone()
    conn.rollback()
    if row is None:
        raise LookupError("no neighbourhood registered")
    return row[0], row[1]


def ct_energy(conn, nb: str, start: date, end: date) -> dict:
    """Per phase: kWh from the busbar CT over [start, end) IST, the share of intervals present, and kWh by IST hour."""
    expected = (end - start).days * 96
    with conn.cursor() as cur:
        cur.execute("""SELECT s.phase::text, count(*), sum(x.kw) * %s,
                              array_agg(x.kw ORDER BY x.ts_end), array_agg(x.ts_end ORDER BY x.ts_end)
                       FROM (SELECT DISTINCT ON (r.sensor_id, r.ts_end) r.sensor_id, r.ts_end, r.active_power_kw AS kw
                             FROM sensor_reading r JOIN sensor s0 ON s0.id = r.sensor_id JOIN bus b ON b.id = s0.bus_id
                             WHERE b.neighbourhood_id = %s AND s0.placement = 'busbar' AND r.supply_present AND r.active_power_kw IS NOT NULL
                               AND r.ts_end > %s AND r.ts_end <= %s
                             ORDER BY r.sensor_id, r.ts_end, r.run_id DESC) x
                       JOIN sensor s ON s.id = x.sensor_id GROUP BY s.phase""",
                    (INTERVAL_H, nb, _utc(start), _utc(end)))
        rows = cur.fetchall()
    conn.rollback()
    out = {p: {"kwh": 0.0, "coverage": 0.0, "by_hour_kwh": [0.0] * 24} for p in PHASES}
    for ph, n, kwh, kws, tss in rows:
        by_hour = [0.0] * 24
        for kw, ts in zip(kws, tss):
            by_hour[(ts + IST - timedelta(minutes=15)).hour] += kw * INTERVAL_H
        out[ph] = {"kwh": float(kwh or 0.0), "coverage": n / expected if expected else 0.0, "by_hour_kwh": by_hour}
    return out


def billed(conn, nb: str, start: date, end: date) -> dict:
    """Per phase: net billed kWh for the period, consumers billed, consumers on the register."""
    with conn.cursor() as cur:
        cur.execute("""SELECT h.phase::text, count(*), count(b.household_id), coalesce(sum(b.import_kwh - b.export_kwh), 0),
                              coalesce(sum(b.export_kwh), 0)
                       FROM household h JOIN bus u ON u.id = h.bus_id LEFT JOIN billed_energy b
                         ON b.household_id = h.id AND b.period_start = %s AND b.period_end = %s
                       WHERE u.neighbourhood_id = %s
                       GROUP BY h.phase""", (start, end, nb))
        rows = cur.fetchall()
    conn.rollback()
    out = {p: {"kwh": 0.0, "export_kwh": 0.0, "consumers": 0, "billed": 0} for p in PHASES}
    for ph, n, nb, kwh, exp in rows:
        out[ph] = {"kwh": float(kwh), "export_kwh": float(exp), "consumers": n, "billed": nb}
    return out


def compare(ct: dict, bill: dict) -> dict:
    """The audit rows (phase -> figures, plus "ALL"). CT energy is scaled up for missing intervals."""
    rows = {}
    for p in PHASES:
        cov = ct[p]["coverage"]
        inp = ct[p]["kwh"] / cov if cov > 0 else 0.0
        bc = bill[p]["billed"] / bill[p]["consumers"] if bill[p]["consumers"] else 0.0
        rows[p] = {"input_kwh": inp, "billed_kwh": bill[p]["kwh"], "export_kwh": bill[p].get("export_kwh", 0.0),
                   "ct_coverage": cov, "billed_coverage": bc,
                   "by_hour_kwh": ct[p]["by_hour_kwh"]}
    tot_in = sum(r["input_kwh"] for r in rows.values())
    tot_cons = sum(bill[p]["consumers"] for p in PHASES)
    rows["ALL"] = {"input_kwh": tot_in, "billed_kwh": sum(bill[p]["kwh"] for p in PHASES),
                   "export_kwh": sum(bill[p].get("export_kwh", 0.0) for p in PHASES),
                   "ct_coverage": min(r["ct_coverage"] for r in rows.values() if "ct_coverage" in r),
                   "billed_coverage": sum(bill[p]["billed"] for p in PHASES) / tot_cons if tot_cons else 0.0,
                   "by_hour_kwh": [sum(rows[p]["by_hour_kwh"][h] for p in PHASES) for h in range(24)]}
    for r in rows.values():
        r["unaccounted_kwh"] = r["input_kwh"] - r["billed_kwh"]
        delivered = r["input_kwh"] + r["export_kwh"]
        r["loss_pct"] = 100.0 * r["unaccounted_kwh"] / delivered if delivered > 0 else 0.0
    return rows


def audit_period(conn, run_id: str | None, start: date, end: date, now: datetime) -> dict:
    """Audit [start, end): store the rows, and raise an inspection card if the DT loses more than LOSS_FLAG_PCT with
    both data sets complete enough to trust. Returns the rows (and "card": rec_id or None)."""
    nb, dt_id = site(conn)
    rows = compare(ct_energy(conn, nb, start, end), billed(conn, nb, start, end))
    trusted = rows["ALL"]["ct_coverage"] >= MIN_CT_COVERAGE and rows["ALL"]["billed_coverage"] >= MIN_BILLED_COVERAGE
    with conn.cursor() as cur:
        for ph, r in rows.items():
            cur.execute("""INSERT INTO energy_audit (dt_id, period_start, period_end, phase, input_kwh, billed_kwh, unaccounted_kwh,
                               loss_pct, ct_coverage, billed_coverage, evidence, computed_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (dt_id, period_start, period_end, phase) DO UPDATE SET input_kwh = EXCLUDED.input_kwh,
                               billed_kwh = EXCLUDED.billed_kwh, unaccounted_kwh = EXCLUDED.unaccounted_kwh,
                               loss_pct = EXCLUDED.loss_pct, ct_coverage = EXCLUDED.ct_coverage,
                               billed_coverage = EXCLUDED.billed_coverage, evidence = EXCLUDED.evidence,
                               computed_at = EXCLUDED.computed_at""",
                        (dt_id, start, end, ph, r["input_kwh"], r["billed_kwh"], r["unaccounted_kwh"], r["loss_pct"],
                         r["ct_coverage"], r["billed_coverage"],
                         psycopg2.extras.Json({"by_hour_kwh": [round(x, 2) for x in r["by_hour_kwh"]], "trusted": trusted}), now))
    conn.commit()
    card = None
    if trusted and rows["ALL"]["loss_pct"] > LOSS_FLAG_PCT and run_id is not None and not _carded(conn, dt_id, start, end):
        worst = max(PHASES, key=lambda p: rows[p]["unaccounted_kwh"])
        hours = rows[worst]["by_hour_kwh"]
        evening = sum(hours[17:23]) / sum(hours) if sum(hours) > 0 else None
        ws = _utc(start)
        draft = RecommendationDraft(
            rec_id=_next_rec_id(conn, ws), dt_id=dt_id, phase=worst, window_start=ws, window_end=_utc(end),
            issue=ISSUE, severity="high" if rows["ALL"]["loss_pct"] > 2 * LOSS_FLAG_PCT else "medium",
            residual_gap_kw=None, local_actions=[], recommended_action=ACTION,
            evidence={"basis": "measured", "source": "busbar CT vs DISCOM billing", "period": [start.isoformat(), end.isoformat()],
                      "loss_pct": round(rows["ALL"]["loss_pct"], 1), "unaccounted_kwh": round(rows["ALL"]["unaccounted_kwh"]),
                      "input_kwh": round(rows["ALL"]["input_kwh"]), "billed_kwh": round(rows["ALL"]["billed_kwh"]),
                      "flag_above_pct": LOSS_FLAG_PCT, "worst_phase": worst,
                      "by_phase": {p: {"loss_pct": round(rows[p]["loss_pct"], 1), "unaccounted_kwh": round(rows[p]["unaccounted_kwh"])}
                                   for p in PHASES},
                      "worst_phase_evening_share_of_feeder_energy": None if evening is None else round(evening, 3),
                      "ask": f"inspect phase {worst} for unbilled load: {rows[worst]['unaccounted_kwh']:.0f} kWh "
                             f"({rows[worst]['loss_pct']:.0f}%) not billed in the period",
                      "run_id": run_id})
        write_recommendations(conn, [draft], run_id, raised_at=now)
        card = draft.rec_id
    rows["card"] = card
    return rows


def _carded(conn, dt_id: str, start: date, end: date) -> bool:
    with conn.cursor() as cur:
        cur.execute("""SELECT 1 FROM recommendation WHERE dt_id = %s AND issue = %s AND evidence->'period'->>0 = %s
                       AND evidence->'period'->>1 = %s LIMIT 1""", (dt_id, ISSUE, start.isoformat(), end.isoformat()))
        hit = cur.fetchone() is not None
    conn.rollback()
    return hit


def audit_pending(conn, run_id: str | None, now: datetime) -> list[tuple[str, str]]:
    """Audit every billed period that has ended and has no audit yet (or was audited before more bills came in)."""
    with conn.cursor() as cur:
        cur.execute("""SELECT b.period_start, b.period_end, max(b.received_at) FROM billed_energy b
                       GROUP BY b.period_start, b.period_end
                       HAVING NOT EXISTS (SELECT 1 FROM energy_audit a WHERE a.period_start = b.period_start
                                          AND a.period_end = b.period_end AND a.phase = 'ALL' AND a.computed_at >= max(b.received_at))""")
        due = [(s, e) for s, e, _ in cur.fetchall() if _utc(e) <= now]
    conn.rollback()
    out = []
    for s, e in due:
        r = audit_period(conn, run_id, s, e, now)
        out.append((f"{s}..{e}: loss {r['ALL']['loss_pct']:.1f}%", "created" if r["card"] else "unchanged"))
    return out
