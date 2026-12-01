"""The payout pool is monthly. A settled day sizes it as a typical day of a month, not as a thirtieth of one."""
import pandas as pd

from cloud.settlement import budget, run_settlement


def claims(n=10, paise=3000):
    return pd.DataFrame({"household_id": [f"H{i}" for i in range(n)], "date": "2026-04-27",
                         "entry_type": "absorption_payment", "amount_paise": [paise] * n})


def test_the_demo_event_day_no_longer_zeroes_everyone():
    day_revenue = 119_910                       # the figures that produced 0% before the fix
    dr_incentives = 141_660
    old = budget.compute_payout_budget(day_revenue, 0.20)
    new = budget.compute_payout_budget(day_revenue * run_settlement.PERIOD_DAYS, 0.20)
    _, f_old = budget.scale_claims_to_budget(claims(), dr_incentives, old)
    paid, f_new = budget.scale_claims_to_budget(claims(), dr_incentives, new)
    assert f_old == 0.0 and f_new == 1.0 and int(paid["amount_paise"].sum()) == 30_000


def test_the_pool_is_still_a_hard_ceiling():
    paid, f = budget.scale_claims_to_budget(claims(10, 100_000), 50_000, 300_000)
    assert 0 < f < 1 and int(paid["amount_paise"].sum()) <= 300_000 - 50_000


def test_default_alpha_is_the_economics_value():
    assert budget.DEFAULT_ALPHA == run_settlement.ALPHA
