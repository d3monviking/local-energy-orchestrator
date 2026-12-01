# The battery and the approved plan: follow it, re-solve, or both?

**Decision: `hybrid` (the gateway's default).** The battery follows the plan the operator approved. It leaves the plan
only when the plan is no longer sound, moves each setpoint by at most half the block's power, and records why.

## The three policies (`gateway/controller.py`)

| policy | what the battery does |
|---|---|
| `plan` | executes the approved schedule exactly; only safety rules override it |
| `resolve` | ignores the schedule's setpoints; redoes the peak-shaving calculation every 15 min on what is left of the window (the original behaviour) |
| `hybrid` | follows the schedule; questions it when (a) the measured load is more than 20% (or 4 kW) off the forecast, or (b) the energy left differs from what the rest of the plan needs by more than 20%; then moves toward the re-solved setpoint by at most half the block's power. Each deviation is a `rule_triggered` of `forecast_miss` or `energy_adjust` |

In every policy these override the plan: a far-end overvoltage (charge to absorb), the pre-outage reserve (top up
first) and the pack's own limits. Outage handling does not use the plan at all.

## Why it matters

The operator approves a schedule. If the battery then runs a different calculation, "approved" means little. The
gateway previously re-solved every interval and used the approved setpoints only as a benchmark. The re-solve is
not reactive: it is the same peak-shaving algorithm as the plan, on the rest of the window, with the forecast
corrected by recent error and the first interval replaced by the measured load.

## Evidence (`python -m eval.policy_compare`)

84 sampled days (one week a month), the held-out day-ahead forecasts used elsewhere in the evaluation, 3 x 60 kWh /
15 kW, battery only (no DR), no voltage limits, so this isolates energy allocation. Every day is "stressed": the
transformer is over its rating with no battery. Forecasts are then made worse on purpose. Share of the transformer's
overload energy removed, in %:

| | honest forecast | 25% low | 25% high | peak 1 h early | peak 1 h late | noisy (20%) |
|---|---|---|---|---|---|---|
| oracle (perfect foresight, the ceiling) | 97.3 | 97.3 | 97.3 | 97.3 | 97.3 | 97.3 |
| plan (open loop) | 97.3 | 97.1 | 97.3 | 84.7 | 61.0 | 92.7 |
| resolve | 97.2 | 96.7 | 97.3 | 85.7 | 55.5 | 92.8 |
| **hybrid (default)** | 97.3 | 96.7 | 97.3 | 84.7 | 61.2 | **95.0** |
| hybrid_mid (15% / 3 kW) | 97.3 | 96.7 | 97.3 | 84.6 | 61.2 | 94.8 |
| hybrid_tight (10% / 2 kW) | 97.3 | 96.7 | 97.3 | 85.2 | 60.9 | 94.4 |

What it says:

* **With a good forecast all policies are the same**, and equal to the ceiling. A day-ahead plan is already the
  peak-shaving optimum; re-solving does not improve on it.
* **A forecast that is too high or too low in level costs almost nothing** (under 1 point): the water-filling
  allocation depends on the shape of the load, not its scale.
* **A forecast that gets the timing of the peak wrong is what hurts**, for every policy: 61% (an hour late) against
  97%. Re-solving does not repair it, because it reuses the same mistimed forecast for the rest of the window, and it
  is the worst of the three when the peak is late (55.5%). Better forecasts, not a cleverer controller, are the
  lever.
* **Hybrid is never meaningfully worse than the best policy, and best on noisy forecasts**, while keeping what the
  operator approved in force: about 6 deviations a day under an honest forecast (against 39 for the tighter
  setting, with no better result).

Choice of parameters: the three hybrid settings are within a point of each other everywhere; the default is the one
that deviates least.

## Caveats, stated plainly

* The "honest" forecast is trained on data from the same simulated generator as the "true" load, so it is more
  accurate than a real one (mean absolute error 7.6% of load, evening peak timed within 15 minutes on 97% of days).
  The stress scenarios are the informative columns, not a prediction of real forecast skill.
* The one-hour timing shifts and the 25% biases are chosen stress tests, not measured error distributions.
* Battery only: DR, voltage limits and outages are tested separately.
* `eval/sweep.py` (the year-sampled economics) now defaults to the gateway's policy; see the next section.

## The year economics, re-run on the hybrid (`eval/sweep.py`, 84 sampled days, 12 configurations)

Control first: the October sweep was re-run on today's code under the old `resolve` policy for the baseline and the recommended
design, and reproduced the October results exactly (0 of 84 days differ on any metric), so what follows is purely the policy.

| recommended design (3 × 60 kWh + automated DR) | October (re-solve) | hybrid | change |
|---|---:|---:|---:|
| verified peak reduction | 60.89 kW | 60.81 kW | −0.1% |
| battery energy delivered | 44,911 kWh/yr | 44,349 kWh/yr | −1.3% |
| equivalent full cycles per year | 336 | 332 | −1.2% |
| evening peak, average (worst day) | 71.8 (108.5) kW | 71.9 (109.5) kW | +0.1 (+1.0) |
| hours a year over the rating | 130.4 | 131.4 | +1.0 |
| undervoltage customer-hours | 34,227 | 34,095 | −0.4% |
| operator revenue | ₹4.79 L | ₹4.75 L | −0.8% |
| operator net cash | ₹3.19 L | ₹3.16 L | −0.9% |
| operator payback | 4.97 yr | 5.02 yr | +0.05 yr |
| operator 10-year NPV | ₹1.10 L | ₹0.92 L | −16% |
| DISCOM net (after paying the operator) | ₹38,890 | ₹39,557 | +1.7% |
| combined 10-year value | ₹3.49 L | ₹3.35 L | −4% |

The recommended design is the same, and still viable for the operator and the DISCOM. The hybrid moves about 1% less energy
(it does not chase forecast noise), which costs about 1% of the energy payment and, because NPV is a small difference between large
numbers, about ₹18,000 of the operator's 10-year NPV. Every configuration without a battery is identical to the October numbers.
The price assumptions (`economics.yaml`) were not touched.

## On the recorded peak day (gateway, hybrid)

110 intervals executed on-plan, 8 deliberate adjustments, mean difference from the approved setpoint 0.03 kW (0.26 kW
under `resolve`), total discharge 124.1 kWh against 124.2 kWh planned. Transformer peak 127% of rating with LEO
against 213% without (128% under `resolve`).
