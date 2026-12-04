# Round 4: overnight runs, 2026-12-04 (docs/run_queue.md 1-5)

All figures per transformer, 10 years at 10%. Standard assumptions unless stated:
- one Deye 50 kW inverter;
- a 10-year battery at Rs 5,000/kWh;
- 2% maintenance plus 0.5% insurance;
- installation counted (12%);
- upgrade deferral credited at Rs 1.74 L;
- 24 h repair time;
- 20% household share (alpha);
- operator paid BESCOM's maximum energy fee.

"X" is the location-specific availability payment, per kW-yr on top of the Rs 2,000 DFPO, that would bring the operator to +Rs 5 L.

Sweeps:
- r3_{region}_drsys;
- ov{30,50}_{region};
- r3_{region}_irt (holds leo_60_15, leo_60_15_px, leo_60_15_irt and leo_60_15_irt2 on the same world).

Regenerate: `PYTHONPATH=. .venv/bin/python eval/reports/r4_report.py` (uses eval/reports/r3report.py helpers).

## 1. If overload causes only part of transformer failures

Earlier rounds fitted the hidden load so that thermal ageing alone produces BESCOM's failure rate. Here the hidden load is refitted so that overload explains only s = 30% or 50% of it. The other failures (lightning, oil, loose joints) are added back, and LEO does not change them.

| Region | s | Design | Failure %/yr, total (no LEO -> LEO) | Hours over rating | Low-voltage h/home | Op NPV at BESCOM max |
|---|---|---|---|---|---|---|
| Rural | 30% | Plain | 7.65 -> 5.89 | 1,500 -> 106 | 53 -> 2 | -2.26 L |
| Rural | 30% | Price-aware | 7.65 -> 6.44 | 1,500 -> 1,293 | 53 -> 6 | +1.14 L |
| Rural | 50% | Plain | 7.63 -> 4.52 | 1,608 -> 238 | 80 -> 11 | -2.14 L |
| Rural | 50% | Price-aware | 7.63 -> 5.27 | 1,608 -> 1,494 | 80 -> 18 | +1.13 L |
| Rural | 100% | Plain | 7.46 -> 1.00 | 1,651 -> 537 | 147 -> 33 | -2.02 L |
| Rural | 100% | Price-aware | 7.46 -> 2.14 | 1,651 -> 1,809 | 147 -> 45 | +1.40 L |
| Peri-urban | 30% | Plain | 6.59 -> 5.37 | 1,045 -> 525 | 255 -> 170 | -3.07 L |
| Peri-urban | 50% | Plain | 6.56 -> 4.32 | 1,237 -> 778 | 319 -> 221 | -2.92 L |
| Peri-urban | 100% | Plain | 6.62 -> 1.58 | 1,591 -> 1,423 | 426 -> 314 | -2.67 L |
| Urban | 30% | Plain | 2.48 -> 2.24 | 564 -> 373 | 79 -> 50 | -5.47 L |
| Urban | 50% | Plain | 2.44 -> 1.92 | 945 -> 441 | 143 -> 81 | -4.12 L |
| Urban | 100% | Plain | 2.42 -> 1.07 | 1,255 -> 565 | 259 -> 167 | -3.80 L |

- **Failures:** the headline "failures fall 7.5% -> 1%" holds only if every failure is thermal. At 30-50%, rural falls to 4.5-5.9%, about a 25-40% cut rather than 85%. No source gives the split (sources.md), so quote it as a range.
- **Low voltage:** the low-voltage benefit survives in relative terms. Plain still removes 75-95% of low-voltage hours in rural. The baseline is smaller, though, because less hidden load also means less voltage drop.
- **Money:** operator money barely moves (within Rs 0.4 L), because avoided failures are a small part of the value.

## 2. DR on system-peak evenings

Rules:
- Events every March-April evening plus the 10% highest-price evenings.
- Offers go to every eligible home; earlier rounds offered only enough homes to cover the overload.
- Each kWh is valued at that evening's IEX price.
- The paid variant forces offers of Rs 25-100 per event.

| Region | Design | Events/yr | Offers | Accepted | Verified kWh | Incentive Rs | Peak kW verified | Op NPV at max | Same, smart meters |
|---|---|---|---|---|---|---|---|---|---|
| Rural | DR, transformer days (dr_only) | 22 | 869 | 217 | 71 | 0 | 0.1 | -2.73 L | -0.37 L |
| Rural | DR, system days | 122 | 4,815 | 1,234 | 368 | 326 | 1.4 | -2.55 L | -0.19 L |
| Rural | DR, system days, paid | 122 | 4,815 | 1,595 | 480 | 39,868 | 1.5 | -4.95 L | -2.59 L |
| Peri-urban | DR, system days | 122 | 7,178 | 1,999 | 515 | 1,412 | 1.6 | -2.60 L | -0.24 L |
| Peri-urban | DR, system days, paid | 122 | 7,178 | 2,451 | 655 | 61,594 | 1.8 | -6.24 L | -3.88 L |
| Urban | DR, system days | 122 | 7,178 | 1,938 | 478 | 1,521 | 0.7 | -2.76 L | -0.40 L |

- **Smart-meter column:** no sensors, gateway, technician or data plan; smart meters do the verification.
- **Five times the events, five times the energy, still about 1.5 kW per transformer.** An accepting home cuts about 0.3 kWh over 2 h (21% of a ~0.7 kW evening load). The offer limits (4 a month, 3 days apart) mean only about a third of homes can be offered on any one evening.
- **Paying does not pay.** Rs 25-100 offers raise acceptance from 26% to 33% and add about 110-140 kWh a year, at a cost of Rs 40-60k a year.
- **With smart meters, DR alone is close to break-even** (-0.2 to -0.4 L at BESCOM's maximum fee). It's a cheap add-on, not a business.
- **On top of a battery, system-peak DR changes nothing** (within Rs 0.1 L).
- **Too many events:** 122 a year is more than real programmes call (Tata Power-DDL: 12-16). A real rule would call fewer events and get a little more per event, because homes would be less fatigued.

## 3. Household payout: what "they contributed, so they get a rebate" costs

The economics charged Stream 2 as retail x all battery discharge, capped at 20% of revenue: Rs 54-64k a year everywhere, including rural transformers with no rooftop solar. The new option `operator.stream2_basis: solar_contribution` pays the rebate only up to the rooftop export the battery absorbed. Operator NPV at BESCOM max:

| Region | Design | Stream 2 on all discharge (current) | Stream 2 = solar put in | No household share |
|---|---|---|---|---|
| Rural | Plain | -2.02 L | +2.80 L | +2.80 L |
| Rural | Price-aware | +1.40 L | **+7.08 L** | +7.08 L |
| Peri-urban | Plain | -2.67 L | -0.01 L | +1.98 L |
| Peri-urban | Price-aware | +1.31 L | **+5.28 L** | +6.96 L |
| Urban | Plain | -3.80 L | -3.80 L | +0.59 L |
| Urban | Price-aware | +0.46 L | +0.46 L | +5.91 L |

Urban is unchanged because its rooftop solar is large: contribution claims alone fill the 20% budget. Decision for the owner: tie Stream 2 to solar contributed? This matches Architecture §12.4's ranking, and is what "they contributed" means. Default left unchanged.

## 4. Battery price range (operator NPV at BESCOM max)

| Design | Rs 4,200 (BNEF lowest, $50) | Rs 5,000 (assumed, second-life) | Rs 6,000 (BNEF 2025 average, $70) | Rs 10,000 | Rs 13,600 (Indian retail rack, low end) |
|---|---|---|---|---|---|
| Rural plain | -0.11 L | -2.02 L | -4.41 L | -13.98 L | -22.59 L |
| Rural price-aware | +3.31 L | +1.40 L | -0.99 L | -10.56 L | -19.17 L |
| Urban price-aware | +2.38 L | +0.46 L | -1.93 L | -11.49 L | -20.10 L |

Each Rs 1,000/kWh is about Rs 2.4 L of NPV. Rs 5,000 is below BNEF's 2025 new-pack average, so the case rests on second-life or bulk-tender packs.

## 5. Huang et al. reference-trajectory planner (`gateway/orchestrator/planner_irt.py`)

The planner solves one convex program per phase per day:
- IEX energy cost plus battery wear;
- overload above the rating (linear + quadratic penalty) and a quadratic "knee" from 75% of the rating;
- a pull toward the reference SoC: a similarity blend of perfect-foresight solves of past days, with the run week excluded.

Live, the controller follows the plan (hybrid policy). The `irt2` variant adds Rs 110/kW for the evening peak on forecast high-peak days: DFPO payment plus penalty avoided, Rs 4,000/kW-yr over about 36 verification days.

| Region | Design | Failure % | Hours over rating | Low-V h/home | Evening peak % of rating | BESCOM saves/yr | Op NPV at max |
|---|---|---|---|---|---|---|---|
| Rural | Plain | 1.00 | 537 | 33 | 77% | 222k | -2.02 L |
| Rural | Price-aware | 2.14 | 1,809 | 45 | 105% | 289k | +1.40 L |
| Rural | IRT | 1.47 | 481 | 43 | 91% | 227k | -3.74 L |
| Rural | IRT + peak value | 1.45 | 440 | 43 | 90% | 223k | -3.48 L |
| Peri-urban | Plain | 1.58 | 1,423 | 314 | 84% | 206k | -2.67 L |
| Peri-urban | Price-aware | 2.43 | 2,183 | 331 | 100% | 280k | +1.31 L |
| Peri-urban | IRT | 1.58 | 949 | 324 | 91% | 204k | -3.47 L |
| Urban | Plain | 1.07 | 565 | 167 | 70% | 196k | -3.80 L |
| Urban | Price-aware | 1.32 | 971 | 180 | 87% | 275k | +0.46 L |
| Urban | IRT | **0.73** | **453** | 178 | 84% | 223k | -3.24 L |

- **Protection:** IRT keeps the transformer under its rating best of all designs: the fewest hours over rating everywhere, and the lowest urban failure rate.
- **Money:** it earns less than plain. It flattens the evening only to about 90% of the rating, so the DFPO peak cut it's paid on is smaller (rural 25 kW vs 39 kW). It also does some morning arbitrage (about 4.5 MWh a year) that the evening-only contract doesn't pay for.
- **Peak value:** adding the capacity value barely changed this.
- **Verdict:** not adopted. Price-aware remains the money design and plain the protection design. IRT would pay only under a contract that pays all-day energy value, or under a rating-based (availability) payment instead of a peak-cut payment.
- **Data issue:** the load forecast has one missing 15-minute value on 3 sampled days (12-13 March and one more). The water-fill planners tolerate it silently; planner_irt interpolates.

## 6. BESCOM-owned batteries, with the household rebate paid by BESCOM

| Region | Design | BESCOM capex | Benefits PV | BESCOM NPV, operator at break-even (fee ~Rs 44k/yr) | BESCOM NPV, operator +5 L (fee Rs 1.26 L/yr) |
|---|---|---|---|---|---|
| Rural | Plain | 15.7 L | 24.4 L | -0.80 L | -5.80 L (Rs 79/home/month) |
| Rural | Price-aware | 15.7 L | 28.4 L | +3.21 L | -1.79 L (Rs 24/home/month) |
| Peri-urban | Price-aware | 15.6 L | 28.3 L | +3.03 L | -1.97 L (Rs 18/home/month) |
| Urban | Price-aware | 15.7 L | 27.3 L | +2.19 L | -2.81 L (Rs 25/home/month) |

With the Stream 2 rebate kept on all discharge (Rs 54-64k/yr), only price-aware leaves BESCOM ahead. A +5 L operator costs BESCOM about Rs 18-25 per home per month over its savings.

## 7. Benchmark for X: what Karnataka pays for grid batteries today

- **KPTCL standalone 2-hour BESS tender, Feb-Apr 2025:** 350 MW / 700 MWh awarded at Rs 2.49-2.54 L/MW-month, about **Rs 3,000/kW-yr** (press reports; award letters not opened). The utility also keeps the dispatch (arbitrage) value.
- **Other states, 2025-26:** 2-hour tenders cleared between Rs 1.48 L (IEEFA-JMK lowest) and Rs 2.38 L/MW-month (MSEDCL 2026), about Rs 1,800-2,900/kW-yr.

Distributed LEO with price-aware dispatch needs Rs 2,000 (DFPO) + X = Rs 3,750-4,650/kW-yr of verified peak cut to reach +5 L. That comes *on top of* passing all of BESCOM's local savings to the operator: energy, failures, deferral and upstream losses. A grid battery costs BESCOM about Rs 3,000/kW-yr and returns its arbitrage. So on capacity alone, BESCOM's rational buy is the grid battery. A per-DT battery has to be justified by what a grid battery cannot do (local overload, low voltage, failures), and those benefits are already counted inside the max fee.

## 8. Not yet counted (candidates, not applied)

- **Marginal upstream losses.** Losses go as I^2, so at the peak a kW saved avoids about twice the *average* loss %. The gross-up uses averages (2.8% + 2.8%). Using marginal losses on evening savings would add about 5% to power purchase saved, roughly Rs 0.5-0.9 L NPV. This is physics, not a price, but the owner has not yet approved it.
- **Energy Storage Obligation** (MoP order of July 2022: 1% in FY24 rising to 4% in FY30, energy basis). It is not known whether DT-level storage charged from rooftop solar counts, and one report says the obligation was dropped in the 2024 revision. Needs primary reading.
- **DT energy accounting.** BEE regulations require DT-level energy audit, and LEO's sensors are a DT meter. The value is an avoided RDSS DT meter (small) plus any billing recovered from unrecorded load (8-15% of DT energy in our fit; not all of it is theft). No source.
