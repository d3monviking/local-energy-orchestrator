"""cloud/imbalance.py (recurring phase imbalance -> rebalance card, then verification) and cloud/energy_audit.py
(busbar CT energy vs DISCOM billing). Pure rules first, then against the real leo_test database."""

from datetime import date, datetime, timedelta, timezone

import pytest

import cloud.energy_audit as audit
import cloud.imbalance as imb
from tests.conftest import drop_run, open_leo_test

IST = timedelta(hours=5, minutes=30)
RATING = 100 / 3 * 0.95                     # 100 kVA DT, kW per phase


def evening(day: date, kw: dict, peak: dict | None = None) -> list[tuple]:
    """Busbar rows for one IST evening (17:00-23:00), flat at kw[phase], with one interval at peak[phase]."""
    rows = []
    for i in range(24):
        ts = datetime(day.year, day.month, day.day, 17, 15, tzinfo=timezone.utc) - IST + timedelta(minutes=15 * i)
        for p in "RYB":
            rows.append((ts, p, (peak or {}).get(p, kw[p]) if i == 12 else kw[p]))
    return rows


def days(n: int, kw: dict, start=date(2099, 1, 1), **k) -> list[tuple]:
    return [r for d in range(n) for r in evening(start + timedelta(days=d), kw, **k)]


# ---- the rule ---------------------------------------------------------------------------------------------

def test_a_phase_15_percent_heavy_every_evening_is_recurring_and_the_card_says_how_much_to_move_where():
    f = imb.assess(imb.evening_days(days(14, {"R": 23.0, "Y": 20.0, "B": 17.0})), RATING)
    assert f["phase"] == "R" and f["to_phase"] == "B"
    assert f["move_kw"] == pytest.approx(3.0) and f["unbalance_pct"] == pytest.approx(15.0)
    assert f["days_imbalanced"] == 14 and f["severity"] == "low"


def test_balanced_phases_or_too_few_days_raise_nothing():
    assert imb.assess(imb.evening_days(days(14, {"R": 20.5, "Y": 20.0, "B": 19.5})), RATING) is None
    assert imb.assess(imb.evening_days(days(9, {"R": 30.0, "Y": 20.0, "B": 10.0})), RATING) is None


def test_imbalance_that_moves_between_phases_is_not_a_wiring_problem():
    rows = []
    for d in range(14):
        heavy = "RYB"[d % 3]
        rows += evening(date(2099, 1, 1) + timedelta(days=d), {p: 25.0 if p == heavy else 18.0 for p in "RYB"})
    assert imb.assess(imb.evening_days(rows), RATING) is None


def test_severity_follows_how_often_the_heavy_phase_goes_over_its_rating():
    hot = imb.assess(imb.evening_days(days(14, {"R": 23.0, "Y": 20.0, "B": 17.0}, peak={"R": RATING + 2})), RATING)
    warm = imb.assess(imb.evening_days(days(14, {"R": 23.0, "Y": 20.0, "B": 17.0}, peak={"R": 0.95 * RATING})), RATING)
    assert hot["severity"] == "high" and hot["days_heavy_phase_over_rating"] == 14 and warm["severity"] == "medium"


def test_an_evening_with_half_its_readings_missing_is_not_used():
    rows = [r for r in evening(date(2099, 1, 1), {"R": 30.0, "Y": 20.0, "B": 10.0}) if r[1] != "Y" or r[0].minute == 0]
    assert imb.evening_days(rows) == []


def test_the_audit_arithmetic_scales_for_missing_ct_intervals_and_nets_off_billed_export():
    ct = {p: {"kwh": 900.0, "coverage": 0.9, "by_hour_kwh": [0.0] * 24} for p in "RYB"}
    bill = {p: {"kwh": 700.0, "consumers": 10, "billed": 10} for p in "RYB"}
    rows = audit.compare(ct, bill)
    assert rows["R"]["input_kwh"] == pytest.approx(1000.0) and rows["R"]["loss_pct"] == pytest.approx(30.0)
    assert rows["ALL"]["unaccounted_kwh"] == pytest.approx(900.0) and rows["ALL"]["billed_coverage"] == 1.0


# ---- against the database --------------------------------------------------------------------------------

RUN = "live-2099-01-20"
NOW = datetime(2099, 1, 20, 18, 0, tzinfo=timezone.utc)


@pytest.fixture
def conn(monkeypatch):
    c, _ = open_leo_test()

    def clean():
        c.rollback()
        drop_run(c, RUN)
        with c.cursor() as cur:
            cur.execute("DELETE FROM webhook_delivery")
            cur.execute("DELETE FROM recommendation WHERE dt_id = 'DT-ZZI'")
            cur.execute("DELETE FROM energy_audit WHERE dt_id = 'DT-ZZI'")
            cur.execute("DELETE FROM billed_energy WHERE household_id LIKE 'ZZI-%'")
            cur.execute("DELETE FROM sensor_reading WHERE sensor_id LIKE 'ZZI-%'")
            cur.execute("DELETE FROM sensor WHERE id LIKE 'ZZI-%'")
            cur.execute("DELETE FROM household WHERE id LIKE 'ZZI-%'")
            cur.execute("DELETE FROM bus WHERE id = 'zzi-root'")
            cur.execute("DELETE FROM neighbourhood WHERE id = 'zzi'")
        c.commit()

    clean()
    with c.cursor() as cur:
        cur.execute("INSERT INTO neighbourhood (id,name,dt_id,centroid_lat,centroid_lon,transformer_kva) VALUES ('zzi','zz','DT-ZZI',0,0,100)")
        cur.execute("INSERT INTO bus (id,neighbourhood_id,lat,lon,is_transformer) VALUES ('zzi-root','zzi',0,0,TRUE)")
        for p in "RYB":
            cur.execute("INSERT INTO sensor (id,bus_id,phase,placement,dev_eui) VALUES (%s,'zzi-root',%s,'busbar',%s)",
                        (f"ZZI-BUS-{p}", p, f"zzi{p}"))
            for k in range(10):
                cur.execute("INSERT INTO household (id,bus_id,phase,sanctioned_load_kw) VALUES (%s,'zzi-root',%s,2.0)",
                            (f"ZZI-{p}{k}", p))
        cur.execute("INSERT INTO run (run_id,scenario,leo_enabled,seed,sim_start,sim_end) VALUES (%s,'live',TRUE,0,%s,%s)",
                    (RUN, NOW - timedelta(hours=18), NOW + timedelta(hours=6)))
    c.commit()
    monkeypatch.setattr(imb, "site", lambda _c: ("zzi", "DT-ZZI", RATING))
    monkeypatch.setattr(audit, "site", lambda _c: ("zzi", "DT-ZZI"))
    monkeypatch.setenv("LEO_WEBHOOK_URL", "http://127.0.0.1:9/hook")
    yield c
    clean()
    c.close()


def readings(c, rows, run=RUN):
    with c.cursor() as cur:
        for ts, p, kw in rows:
            cur.execute("""INSERT INTO sensor_reading (run_id,sensor_id,ts_end,voltage_v,supply_present,provenance,active_power_kw)
                           VALUES (%s,%s,%s,240,TRUE,'measured',%s) ON CONFLICT DO NOTHING""", (run, f"ZZI-BUS-{p}", ts, kw))
    c.commit()


def cards(c, issue):
    with c.cursor() as cur:
        cur.execute("SELECT rec_id, phase::text, severity::text, recommended_action, evidence, status::text FROM recommendation "
                    "WHERE dt_id = 'DT-ZZI' AND issue = %s ORDER BY rec_id", (issue,))
        out = cur.fetchall()
    c.rollback()
    return out


def test_a_recurring_imbalance_raises_one_rebalance_card_and_leo_later_checks_whether_the_fix_held(conn):
    readings(conn, days(14, {"R": 26.0, "Y": 20.0, "B": 14.0}, start=date(2099, 1, 6)))
    assert imb.escalate_imbalance(conn, RUN, NOW) == [("R:recurring_phase_imbalance", "created")]
    (card,) = cards(conn, "recurring_phase_imbalance")
    assert card[1] == "R" and card[3] == "rebalance_phase_load" and card[4]["to_phase"] == "B"
    assert card[4]["move_kw"] == pytest.approx(6.0) and card[4]["homes_on_phase"] == 10 and "6.0 kW" in card[4]["ask"]
    assert imb.escalate_imbalance(conn, RUN, NOW + timedelta(hours=1))[0][1] == "unchanged"   # one card while it is open
    assert len(cards(conn, "recurring_phase_imbalance")) == 1

    fixed = NOW + timedelta(days=1)
    with conn.cursor() as cur:
        cur.execute("UPDATE recommendation SET status = 'resolved', status_changed_at = %s WHERE rec_id = %s", (fixed, card[0]))
    conn.commit()
    after = days(6, {"R": 20.5, "Y": 20.0, "B": 19.5}, start=date(2099, 1, 21))   # the 21st is before the fix: 5 count
    readings(conn, after)
    assert imb.escalate_imbalance(conn, RUN, fixed + timedelta(days=6, hours=12))[0][1] == "updated"
    v = cards(conn, "recurring_phase_imbalance")[0][4]["verification"]
    assert v["worked"] is True and v["days"] == 5 and v["share_of_days_still_imbalanced"] == 0.0
    assert imb.escalate_imbalance(conn, RUN, fixed + timedelta(days=7)) == []        # said once; balanced: nothing new


def _billing(c, start, end, kwh_per_home):
    with c.cursor() as cur:
        for p in "RYB":
            for k in range(10):
                cur.execute("INSERT INTO billed_energy (household_id,period_start,period_end,import_kwh,source) VALUES (%s,%s,%s,%s,'test')",
                            (f"ZZI-{p}{k}", start, end, kwh_per_home[p]))
    c.commit()


def _ct_month(c, start: date, n_days: int, kw: dict):
    rows = []
    for d in range(n_days):
        for i in range(96):
            ts = datetime(start.year, start.month, start.day, tzinfo=timezone.utc) - IST + timedelta(days=d, minutes=15 * (i + 1))
            rows += [(ts, p, kw[p]) for p in "RYB"]
    readings(c, rows)


def test_the_audit_compares_ct_energy_with_billing_and_flags_a_dt_losing_far_more_than_technical_loss(conn):
    start, end = date(2099, 1, 1), date(2099, 1, 11)
    _ct_month(conn, start, 10, {"R": 2.0, "Y": 1.0, "B": 1.0})          # 480, 240, 240 kWh in
    _billing(conn, start, end, {"R": 24.0, "Y": 22.8, "B": 22.8})       # 240, 228, 228 kWh billed
    r = audit.audit_period(conn, RUN, start, end, NOW)
    assert r["R"]["input_kwh"] == pytest.approx(480.0) and r["R"]["loss_pct"] == pytest.approx(50.0)
    assert r["Y"]["loss_pct"] == pytest.approx(5.0) and r["ALL"]["loss_pct"] == pytest.approx(100 * 264 / 960)
    (card,) = cards(conn, "dt_energy_loss")
    assert card[1] == "R" and card[3] == "loss_inspection" and card[4]["by_phase"]["R"]["unaccounted_kwh"] == 240
    audit.audit_period(conn, RUN, start, end, NOW + timedelta(hours=1))
    assert len(cards(conn, "dt_energy_loss")) == 1                       # re-running the audit does not repeat the card


def test_no_card_when_billing_is_incomplete_or_loss_is_ordinary(conn):
    start, end = date(2099, 1, 1), date(2099, 1, 11)
    _ct_month(conn, start, 10, {"R": 1.0, "Y": 1.0, "B": 1.0})
    _billing(conn, start, end, {"R": 22.0, "Y": 22.0, "B": 22.0})       # 8% loss: within technical loss
    assert audit.audit_period(conn, RUN, start, end, NOW)["card"] is None
    with conn.cursor() as cur:
        cur.execute("DELETE FROM billed_energy WHERE household_id IN ('ZZI-R0','ZZI-R1','ZZI-Y0')")
        cur.execute("UPDATE billed_energy SET import_kwh = 5 WHERE household_id LIKE 'ZZI-%'")
    conn.commit()
    r = audit.audit_period(conn, RUN, start, end, NOW)
    assert r["ALL"]["billed_coverage"] == pytest.approx(0.9) and r["card"] is None and cards(conn, "dt_energy_loss") == []


def test_audit_pending_runs_each_ended_billing_period_once(conn):
    start, end = date(2099, 1, 1), date(2099, 1, 11)
    _ct_month(conn, start, 10, {"R": 1.0, "Y": 1.0, "B": 1.0})
    _billing(conn, start, end, {"R": 22.0, "Y": 22.0, "B": 22.0})
    assert [o[1] for o in audit.audit_pending(conn, RUN, NOW)] == ["unchanged"]
    assert audit.audit_pending(conn, RUN, NOW + timedelta(hours=1)) == []
