# Round 7: standard DT ratings, stressed by homes; charge cap; islanding (2026-12-08)

Worlds (`eval/stdworlds.py`, `eval/scenarios_r7/`): BESCOM's standard ratings (rural 25 / 63 kVA, peri 100, urban 250),
the number of homes set so the year's peak with no LEO is ~80 / 100 / 120% of rating; hidden load = BESCOM's 12.79%
Hoskote T&D loss (a ceiling); battery 60 kWh + 15 kW per phase per 100 kVA (`battery_per_100kva`); LT circuits in
parallel above 100 kVA. Configs: `r7_final` (final design + charge cap), `_isl` (+ islanding, 150 W/home), `_nh`
(night headroom), `_s05` / `_s15` (0.5x / 1.5x battery). Report: `eval/reports/r7_report.py` (settings as
final_summary: 10-yr battery, DFPO Rs 2,000/kW-yr, KERC benefit escalation 5%/yr, contract indexation 0%).

## Final design (live, 2026-12-08): `r7_fix` = charging held to 90% of rating + night top-up; `r7_fix_isl` + islanding

The cap at the rating (`r7_final`) still overloaded stressed DTs: their worst loading is summer afternoons, when LEO
charges and the real load runs above the forecast. Holding charging to 90% and charging at night what midday can't
take fixes it, for ~0.2 IRR points on an ordinary DT. Technician cost folded into maintenance (owner): O&M = 2.0%
maintenance + 0.5% insurance of capex/yr. Worlds at ~140% (230 / 544 homes) added. All figures over a year.

| DT | Homes | Worst 15 min of year, no LEO -> LEO | Evening peak kW | Overload kVAh/yr | Operator IRR @max fee | BESCOM keeps @12% (fee) | + islanding: IRR / keeps |
|---|---|---|---|---|---|---|---|
| Rural 63 kVA | 135 | 102 -> 91% | 55 -> 50 | ~0 | 14.9% | Rs 1.68 L (Rs 7.80) | not run |
| Rural 63 kVA, 1.5x battery | 135 | 102 -> 98% | 55 -> 48 | ~0 | **17.8%** | **Rs 4.25 L** (Rs 6.57) | 15.2% / 2.41 L |
| Rural 63 kVA, overloaded | 132 | 129 -> 109% | 54 -> 47 | 1,820 -> 104 (-94%) | 10.7% (1.5x: 12.7%) | -0.70 L (1.5x: 0.50 L) | 7.3% / -2.67 L |
| **Peri 100 kVA** | 150 | 93 -> 93% | 78 -> 66 | 0 | **18.2%** | **Rs 4.76 L** (Rs 6.18) | 15.4% / 2.68 L |
| **Peri 100 kVA, overloaded (demo DT)** | 180 | 116 -> 112% | 93 -> 78 | 331 -> 107 (-68%) | **16.4%** | **Rs 3.31 L** (Rs 6.52) | 13.4% / 1.10 L |
| Peri 100 kVA, 148% | 230 | 148 -> 135% | 120 -> 99 | 11,162 -> 6,753 (-40%) | 5.8% | -4.29 L | 2.2% / -6.87 L |
| **Urban 250 kVA** | 309 | 97 -> 95% | 205 -> 156 | 0 | **18.1%** | **Rs 12.04 L** (Rs 6.45) | 16.3% / 8.69 L |
| **Urban 250 kVA, overloaded** | 396 | 117 -> 115% | 254 -> 194 | 1,362 -> 794 (-42%) | **15.7%** | **Rs 7.19 L** (Rs 6.47) | 13.5% / 2.97 L |
| Urban 250 kVA, 157% | 544 | 157 -> 164% | 355 -> 255 | 58,180 -> 44,050 (-24%) | 8.5% | -6.38 L | 5.7% / -11.60 L |
| Rural 25 kVA | 40 | | | | negative everywhere | | |

- LEO pays on ordinary DTs and on overloaded ones up to ~120% (operator 16-18%, BESCOM Rs 3-12 L); above ~140% the
  DT needs augmentation, LEO alone does not pay.
- The year's single worst 15 minutes on a ~120% DT is a hot April afternoon, before the evening window; LEO fixes the
  evening (the year's peak-demand day 27 Apr on the demo DT: 112% -> 68%) and cuts overload by two-thirds.
- Urban 157%: LEO raises the year's worst moment 157 -> 164% (likely night top-up on a DT overloaded at night;
  not investigated). Out of scope: that DT needs augmentation.
- **Base case = the fix + islanding; rural 63 kVA with the 1.5x battery** (owner, 2026-12-08). Islanding costs ~2-3
  IRR points and Rs 2-4 L of BESCOM's share; in return homes have essential power (150 W: lights, fans, phones) for
  ~58-63 of their ~73.5 outage hours a year (~80-85%), where without it they have none. Base-case IRR: rural 63 1.5x
  15.2%, peri 100 15.4%, peri 100 overloaded 13.4%, urban 250 16.3%, urban 250 overloaded 13.5% (target 12-14%);
  BESCOM keeps Rs 2.41 / 2.68 / 1.10 / 8.69 / 2.97 L. Rural 63 overloaded (129%), 1.5x + islanding: 129 -> 109%,
  overload -96% (1,820 -> 77 kVAh), essential power 60.8 of 73.4 outage h/home; operator 10.2% at BESCOM's break-even
  fee; BESCOM keeps -1.34 L (operator 12%) / -0.61 L (11%) / +0.11 L (10%): the case for BESCOM accepting a lower
  return on the DTs that need it most.
- Not run with the fix: rural 25 kVA, urban 250 heavier homes; the savings-ledger table below is from `r7_final`
  (charge cap at the rating, technician cost included), within ~0.2 IRR points of the fix on ordinary DTs.

## Earlier headline (`r7_final`, cap at the rating, technician cost included)

| DT | Homes | Battery/phase | Operator IRR @max fee | BESCOM keeps (operator 12%) | + islanding: IRR / keeps | Essential supply h/home (of ~73.5) |
|---|---|---|---|---|---|---|
| Rural 63 kVA | 135 | 37.8 kWh | 12.6% | Rs 0.35 L (fee Rs 8.60) | 9.1% / -1.66 L | 56.5 |
| Rural 63 kVA, 1.5x battery | 135 | 56.7 kWh | 17.3% | Rs 3.83 L (fee Rs 6.93) | not run | - |
| Peri 100 kVA | 150 | 60 kWh | 16.7% | Rs 3.51 L (fee Rs 6.68) | 13.9% / 1.50 L | 61.1 |
| Urban 250 kVA | 309 | 150 kWh | 17.7% | Rs 11.19 L (fee Rs 6.65) | 15.9% / 7.86 L | 63.3 |
| Rural 25 kVA | 40 | 15 kWh | negative everywhere (fixed hardware > savings) | | | 53.7 |

BESCOM's power purchase for the DT with no LEO, and what LEO saves (final design; rural at 1.5x):

| DT | Purchase/yr (IEX) | Saved/yr | Share | + DFPO penalty avoided (gross) |
|---|---|---|---|---|
| Rural 63 kVA | Rs 10.94 L | Rs 2.82 L | 25.8% | Rs 3.44 L, 31.5% |
| Peri 100 kVA | Rs 12.98 L | Rs 2.82 L | 21.7% | Rs 3.49 L, 26.9% |
| Urban 250 kVA | Rs 29.96 L | Rs 7.34 L | 24.5% | Rs 9.08 L, 30.3% |

At the 12%-operator fee BESCOM's year-1 net is about zero or slightly negative; its positive NPV comes from its
savings escalating 5%/yr (KERC) against a flat fee. With the fee indexed at 5% its share largely disappears.

## Findings
- **Overload is no longer the story on a DT at its rating.** With hidden load at 12.8% (was ~52%), these DTs peak at
  93-102% of rating with no LEO; thermal failures are ~0.04%/yr with or without LEO; total failures (~6-7%/yr,
  division rate) are lightning, faults and insulation, which LEO does not change. No upgrade is deferred.
- **What LEO does:** cuts the DT's power-purchase bill ~22-26% (58% of its evening bill), evening peak mean -30%,
  undervoltage to ~0, keeps rooftop solar local; pays the operator 13-18% on 63-250 kVA DTs.
- **Battery size:** 60 kWh/phase per 100 kVA is right on 100 and 250 kVA; on 63 kVA a fixed 50 kW inverter makes the
  1.5x battery (56.7 kWh/phase) far better (17.3% vs 12.6%). 25 kVA never pays.
- **Charge cap:** free here (these DTs are not stressed); on stressed DTs it trades money for transformer life (r6).
- **Islanding** (switch Rs 74,640 at 160 A / Rs 1,20,435 at 400 A, Socomec ATyS R 4P): 56-63 of ~73.5 outage h/home on
  lights, fans and phones (Rs 40-43k/yr at Rs 40/kWh lost-load value), for ~3 points of IRR. Pays on 100 and 250 kVA,
  not on rural 63 kVA at the standard battery. After an evening peak the batteries have little left: the recorded
  surprise fault gave 28-60 W/home; an announced cut (LEO charges first) gives the full 150 W.

## Islanding: conditions for a pilot (owner's research 2026-12-08)
1. Smart meters: IS 16444 meters have the load-control relay, a remotely set load limit and local auto-reconnect
   (retry, then lockout). To confirm with BESCOM's AMI cell: the head-end can push an ad-hoc 150 W limit to one DT's
   meters as a group, and how fast (~1 min expected). Sequence: grid lost -> limits sent and confirmed -> changeover
   closes (a 1-2 min gap, <2% of outage time; not simulated).
2. Coverage: BESCOM had ~2.9 lakh smart meters (May 2026). The pilot DT must be 100% smart-metered; islanding scales
   with the smart-meter rollout, the rest of LEO does not need it.
3. Inverter: Deye SUN-50K-SG01HP3 takes 100% unbalanced output and 1.5x for 10 s; at 150 W/home the load is ~7.5 kW/phase.
   Confirm motor inrush and neutral-earth bonding on a public LT network with Deye India.
4. Rules: intentional islanding behind an interlocked, padlockable 4-pole changeover is not the "unintended island" CEA
   (DG connectivity regs 2013/2019, reg. 11(6)) forbids; it needs a BESCOM pilot / microgrid agreement and the
   line-clear lockout (built: `POST /api/discom/line-clear`).

## Demo recording (2026-12-08): the overloaded peri 100 kVA DT, 180 homes, 25% solar, final design
Worst phase, % of rating: peak day 27 Apr 112% (over 3.25 h) -> 68%; price day 82 -> 46% evening; night-charging day
82 -> 43%; sunny day evening 81 -> 42% (midday reverse flow 121 -> 105%: still over). Announced cut: 6 critical
premises + 174 homes at 150 W for the whole 90 min. Unplanned fault at 19:40 after the peak: critical premises on;
essential power R 108 W, Y 16 W, B none. Energy audit 11.6%.
