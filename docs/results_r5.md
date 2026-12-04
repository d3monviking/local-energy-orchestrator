# Round 5: appliance DR, protection vs money, BESCOM acting on escalations, 2026-12-04

Reproduce: `PYTHONPATH=. .venv/bin/python eval/reports/r5_report.py`. All operator NPVs are at the
BESCOM maximum fee, standard assumptions (10-year life, O&M 2.5%, deferral credit by DT rating),
Stream 2 on solar contribution, upstream losses marginal. Runs: `r3_{region}_drsys`, `r3_{region}_irt`
(with `*_app90` appended), `r3_{region}_fix`, `r3_urban_ac50k250`, `r3_urban_ev2w`.

## A. DR follows appliances, not a flat share

An accepted home now cuts what it has running: shiftable loads (pump, washer, EV) in full, cooling
(AC + cooler) by persona (0.3-0.6), and 5% of the rest. Rebound: shiftable 100%, cooling 20%.

| region | design | events/yr | kWh/event flat | kWh/event appliance | peak cut kW (appliance) | op NPV | with smart meters |
|---|---|---|---|---|---|---|---|
| rural | DR on DT peaks | 22 | 3.3 | 1.4 | 0.2 | -2.71 L | -0.35 L |
| peri | DR on DT peaks | 22 | 4.7 | 4.3 | 0.7 | -2.64 L | -0.28 L |
| urban | DR on DT peaks | 22 | 4.0 | 3.8 | 0.8 | -2.63 L | -0.27 L |
| urban | 16 dearest evenings (pilot-sized) | 17 | 4.5 | 3.1 | 0.0 | -2.76 L | -0.40 L |

Bengaluru evenings are mild: AC duty is near zero below 26 °C, so the cut is mostly fans, lights and
the odd shiftable load. Rural loses most (little cooling, pumps already off at evening peak).
DR on the 16 dearest system evenings does not hit the DT's own peak days, so verified peak cut is 0.

## B/C. DR with a battery, with the p90 trigger

The old trigger (p50 forecast after the battery plan above the rating) never fired with a 45-60 kWh
battery. `dr_trigger_p90` fires when the p90 forecast after the battery plan exceeds 90% of the rating
on the top-20% days. It now fires (hundreds to thousands of offers a year), but delivers little:

| region | design | failures %/yr | overload kVAh | op NPV, no DR | op NPV, p90 DR | DR kWh/yr |
|---|---|---|---|---|---|---|
| rural | 60 kWh plain | 7.46 -> 1.00 | 313 | 3.46 L | 3.46 L | 4 |
| rural | 45 kWh plain | 7.46 -> 0.85 | 733 | 1.54 L | 1.52 L | 42 |
| rural | 30 kWh plain | 7.46 -> 1.15 | 5,901 | -0.70 L | -0.74 L | 62 |
| rural | 60 kWh price-aware + rating guard | 7.46 -> 1.23 | 2,694 | 6.73 L | 6.77 L | 93 |
| rural | 45 kWh price-aware + rating guard | 7.46 -> 1.04 | 3,276 | 4.25 L | 4.29 L | - |
| peri | 60 kWh plain | 6.62 -> 1.57 | 4,397 | 2.08 L | 2.08 L | 112 |
| peri | 45 kWh plain | 6.62 -> 1.51 | 4,522 | -0.01 L | -0.04 L | 120 |
| peri | 60 kWh price-aware + rating guard | 6.62 -> 1.79 | 6,820 | 4.12 L | 4.25 L | 177 |
| urban | 60 kWh plain | 2.42 -> 1.05 | 2,690 | -1.79 L | -1.74 L | 52 |
| urban | 45 kWh plain | 2.42 -> 0.89 | 1,961 | -2.95 L | -2.91 L | 98 |
| urban | 60 kWh price-aware + rating guard | 2.42 -> 1.20 | 4,021 | 0.74 L | 0.78 L | 190 |

DR alone with the p90 trigger: failures fall 0.2-0.3 points (rural 7.46 -> 7.23), op NPV about -2.6 L.

Per accepted home the delivered cut is about 0.05-0.1 kW, against TPDDL's ~0.23 kW per enrolled
home in Delhi summer (AC load). Targets per event are 10-30 kW; DR delivers 1-2 kW. With realistic
Bengaluru appliance load, DR cannot replace battery kWh: going 60 -> 45 -> 30 kWh with DR loses
the same protection as without it. Its value is a small top-up on the price-aware designs
(+0.04 to +0.13 L) and a few hundredths of a failure point.

Price-aware vs plain: price-aware earns 4-5 L more but lets 3-30x more kVAh through above the rating.
The rating guard (pxg) keeps most of the money (rural 6.73 L vs 8.58 L) while cutting overload kVAh by
three-quarters; it is the best balance of protection and money in every region.

## D. BESCOM acts on LEO's escalations (phase rebalancing; no taps on DTs of 100 kVA or less)

| region | no LEO, as is | no LEO, phases rebalanced | 60 kWh plain after rebalancing | op NPV plain / pxg |
|---|---|---|---|---|
| rural | 7.46% | 3.81% | 0.66% | 3.42 L / 6.80 L |
| peri | 6.62% | 3.48% | 1.13% | 2.09 L / 4.98 L |
| urban | 2.42% | 2.42% | 1.09% | -1.75 L / 0.72 L |

Rebalancing (KERC SoP: 7 days) halves rural and peri-urban failures at almost no cost. Urban is
already balanced. The battery still takes failures much lower on top. The operator NPV hardly moves,
because the deferral credit (taken instead of failures avoided when larger) dominates. No high-voltage
hours anywhere. Low voltage per home is unchanged by rebalancing alone: it is a feeder problem.

## E. AC-heavy urban (50% AC, 250 kVA)

The 250 kVA DT is barely stressed (failures 0.05%, 4 overload hours/yr). DR now has cooling to cut
(273 of 469 kWh), but there is no overload to protect against; 60 kWh plain -4.63 L, price-aware
0.73 L. Low voltage stays at ~325 h/home: the LT feeder, not the DT.

## F. Urban with e-scooters (0.75 kW x 3 h) instead of 3.3 kW x 1 h

Baseline failures 2.15% (vs 2.42%). 60 kWh plain -1.75 L, price-aware 1.89 L, rating guard 0.84 L.
Same conclusions.

## Where this leaves things

- Battery protection works in every region; the money works only in rural and peri-urban, and only
  with price-aware dispatch. The rating guard (pxg) is the design to propose: rural 6.7 L, peri
  4.1-5.0 L, urban 0.7 L.
- DR stays in the system (bandit, appliance model, p90 trigger) but in Bengaluru today it is a small
  top-up. It helps when evenings carry AC or EV load that can move: hot-climate DISCOMs, or the
  AC-heavy CEEW futures, on DTs that are actually overloaded.
- The escalation path has real value of its own: phase rebalancing on escalation halves failures in
  rural and peri-urban. This is the software-only part of the story.

## G. Small village: 25 kVA, 40 homes (`r3_village25`)

Owner's research: 25 kVA domestic DTs serve 25-50 homes; 8 kW hybrid inverter about Rs 1,20,750.
Unrecorded load re-fitted to 0.11 so the baseline fails like the rural world (6.73%/yr; at the rural
0.171, 40 homes on 25 kVA fail ~108%/yr: fewer homes, less diversity). Battery scaled with the rating
(3 x 24 kWh, 6 kW per phase; and 3 x 16 kWh), one 8 kW inverter per phase.

| design | failures %/yr | overload h | overload kVAh | op NPV @ BESCOM max |
|---|---|---|---|---|
| no LEO | 6.73 | 1,754 | - | - |
| DR only, p90 trigger | 6.63 | 1,755 | 3,946 | -2.71 L |
| 16 kWh plain | 1.90 | 2,289 | 723 | -3.64 L |
| 24 kWh plain | 2.47 | 2,634 | 2,323 | -2.53 L |
| 24 kWh price-aware | 9.12 | 2,367 | 5,160 | -0.88 L |
| 24 kWh price-aware + rating guard | 1.99 | 3,106 | 1,078 | -2.32 L |
| same + appliance DR | 1.99 | 3,099 | 1,073 | -2.31 L |

- No design pays. Revenue per kWh of battery is about the same as rural (Rs ~1,580 vs ~1,760/kWh-yr),
  so the gap is cost: the inverter is Rs ~5,000 per kWh of storage here against ~2,600 on 63 kVA,
  and the DT it defers costs only Rs 84k to upgrade (25 -> 63 kVA). Fixed sensors/gateway/technician
  are a smaller part.
- Price-aware dispatch without the guard makes failures worse than no LEO (9.1% vs 6.7%): on an
  8 kW/phase DT, 6 kW of charging at cheap hours lands on the rating. The guard is required here.
- Overload hours rise with every battery design (more, shallower overloads) while overload kVAh and
  failures fall: the battery charges into a DT that has little headroom at any hour. Not yet examined
  by hour; candidate fix: cap charging at the rating headroom.

### Charging cap (`charge_cap`: charging never lifts a phase above its rating, plan and live)

| case | design | failures %/yr | overload kVAh | op NPV, no cap -> cap |
|---|---|---|---|---|
| rural 63 kVA | 60 kWh plain | 1.00 -> 0.96 | 315 -> 159 | 3.46 -> 3.33 L |
| rural 63 kVA | 60 kWh price-aware | 2.14 -> 1.67 | 10,570 -> 4,812 | 8.58 -> 7.96 L |
| rural 63 kVA | 60 kWh rating guard | 1.24 -> 1.21 | 2,770 -> 2,519 | 6.73 -> 6.63 L |
| village 25 kVA | 24 kWh plain | 2.47 -> 1.82 | 2,323 -> 556 | -2.53 -> -3.39 L |
| village 25 kVA | 16 kWh plain | 1.90 -> 1.77 | 723 -> 549 | -3.64 -> -3.74 L |
| village 25 kVA | 24 kWh price-aware | 9.12 -> 3.34 | 5,160 -> 1,806 | -0.88 -> -2.22 L |
| village 25 kVA | 24 kWh rating guard | 1.99 -> 1.98 | 1,078 -> 954 | -2.32 -> -2.44 L |

The cap removes the charging overloads (price-aware on the village no longer makes failures worse
than no LEO) at a cost of Rs 0.1-1.3 L, since cheap-hour charging is the money. It does not bring the
overload *hours* down: those rise because, on days the battery cannot cover the whole excess, the
shave flattens the peak into a plateau just above the rating (many shallow intervals instead of a
few deep ones). Ageing and failures fall, so this is benign; hours over rating is the wrong measure
for a battery-shaved DT, overload kVAh is the right one.
