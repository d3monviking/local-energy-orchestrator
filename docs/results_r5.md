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
  with price-aware dispatch. The rating guard (pxg; superseded by pxgd, section H) was the design to propose: rural 6.7 L, peri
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

## H. Second random neighbourhood (seed 7) and the final design (round 5b, 2026-12-05)

Runs: `r3_{region}_s2` (same scenario, `sim.seed` 7), plus `leo_60_15_pxgd`, `leo_60_15_final2`, `leo_60_15_pxg85`
appended to `r3_{region}_irt` and `r3_{region}_s2`. The seed draws each home's appliances and habits, so seed 7
is a different neighbourhood on the same DT and weather. It is a much heavier one: about 20% failures/yr
without LEO, against the 7.5% the unrecorded load was fitted to on seed 1. Read it as a stressed DT, not a
second sample of the same DT.

| region | design | seed 1: failures, op NPV | seed 7: failures, op NPV | peak cut kW s1 / s7 |
|---|---|---|---|---|
| rural | no LEO | 7.46% | 20.27% | - |
| rural | plain | 1.00%, 3.46 L | 3.30%, 3.02 L | 38.8 / 35.8 |
| rural | price-aware | 2.14%, 8.58 L | 6.78%, 8.36 L | 38.8 / 35.8 |
| rural | rating guard (pxg) | 1.24%, 6.73 L | 3.27%, 2.76 L | 28.4 / 21.3 |
| rural | guard at 85% (pxg85) | 1.06%, 0.55 L | 8.85%, -4.84 L | 29.2 / 12.9 |
| rural | **guard on ordinary days (pxgd)** | **1.20%, 7.48 L** | **3.15%, 5.24 L** | 38.8 / 35.8 |
| rural | pxgd + charging cap + DR (final2) | 1.15%, 7.29 L | 3.17%, 3.42 L | 38.4 / 29.7 |
| peri | no LEO | 6.62% | 20.85% | - |
| peri | plain | 1.58%, 2.08 L | 5.30%, -1.09 L | 42.8 / 43.0 |
| peri | price-aware | 2.43%, 6.72 L | 7.45%, 2.56 L | 42.8 / 38.5 |
| peri | rating guard (pxg) | 1.81%, 4.12 L | 9.35%, -0.56 L | 28.3 / 26.0 |
| peri | guard at 85% | 3.77%, -4.49 L | 14.30%, -6.30 L | 16.0 / 23.2 |
| peri | **guard on ordinary days (pxgd)** | **1.75%, 6.13 L** | **5.80%, 1.33 L** | 42.8 / 40.7 |
| peri | final2 | 1.71%, 4.66 L | 9.00%, -0.50 L | 37.2 / 32.4 |
| urban | no LEO | 2.42% | 17.12% | - |
| urban | plain | 1.07%, -1.79 L | 5.72%, -1.96 L | 34.8 / 36.1 |
| urban | price-aware | 1.32%, 2.14 L | 7.35%, 2.02 L | 34.8 / 36.1 |
| urban | rating guard (pxg) | 1.22%, 0.74 L | 8.84%, -1.38 L | 18.6 / 13.3 |
| urban | guard at 85% | 1.28%, -2.63 L | 12.59%, -5.13 L | 16.2 / 17.2 |
| urban | **guard on ordinary days (pxgd)** | **1.22%, 2.05 L** | **5.86%, 1.23 L** | 34.8 / 36.1 |
| urban | final2 | 1.08%, 1.36 L | 8.41%, -0.34 L | 31.4 / 29.7 |

- The rating guard on every day (pxg, and the round-5 "final") under-protects a heavy DT: it shaves only the
  p50-forecast excess above the rating and spends the rest of the battery on price, so when the evening runs
  above forecast the real peak gets through (peri seed 7: 9.35% vs 5.30% plain).
- **pxgd** (`guard_offpeak`): on days forecast as peak days (top 20% evening peak) the block is a plain peak
  shave; on other days it is price-aware with the rating guard. It protects like plain on both neighbourhoods
  and earns the most of any protective design. Peak cut equals plain, which also raises the verified kW that
  DFPO pays on.
- The guard with a 15% margin starves the battery of price value and does not protect better: dropped.
- The charging cap hurts on heavy DTs (midday headroom is small, so the battery does not fill: final2 peri seed 7
  9.00% vs pxgd 5.80%). It stays an option for small DTs, not the default. Appliance DR (p90) adds hundredths.

### Operator IRR and what BESCOM keeps (pxgd, 10 years, operator paid at most the BESCOM max fee)

"BESCOM keeps" = BESCOM's 10-year NPV when the fee is set so the operator earns exactly 12% project IRR.

| region | world | no DFPO: IRR | DFPO Rs 2,000 (KERC 2026, today): IRR / BESCOM keeps | CEEW +1,000: IRR / keeps | +3,000: IRR / keeps |
|---|---|---|---|---|---|
| rural | seed 1 | 12.4% | 20.0% / 6.1 L | 23.5% / 9.0 L | 30.2% / 14.7 L |
| rural | seed 7 (heavy) | 9.9% | 17.1% / 3.8 L | 20.5% / 6.5 L | 26.9% / 11.8 L |
| peri | seed 1 | 9.7% | 18.3% / 4.7 L | 22.3% / 7.9 L | 29.7% / 14.3 L |
| peri | seed 7 (heavy) | 4.6% | 11.9% / -0.1 L | 15.6% / 2.9 L | 23.2% / 9.0 L |
| urban | seed 1 | 6.9% | 12.9% / 0.8 L | 15.7% / 3.4 L | 21.0% / 8.6 L |
| urban | seed 7 (heavy) | 5.3% | 11.8% / -0.2 L | 14.7% / 2.5 L | 21.3% / 7.9 L |

(pxg for comparison, DFPO today: rural 19.0% / 5.3 L, peri 15.7% / 2.7 L, urban 11.1% / -0.8 L on seed 1.)
+X raises both the DFPO payment and the penalty BESCOM avoids; raising only the payment is zero-sum at the max fee.

BESCOM per year, rural pxgd, operator at 12%: power purchase avoided Rs 2.94 L, DFPO penalty avoided Rs 0.78 L,
paid to the operator Rs 3.56 L; the 10-year NPV of Rs 6.1 L also carries the DT augmentation deferral credit.

**Counted in "BESCOM keeps":** power purchase avoided (IEX, marginal upstream losses), DFPO penalty avoided,
DT failures avoided or augmentation deferred (the larger), less payments to the operator.
**Not counted:** future capacity avoided (verified kW x Rs 3,000/kW-yr, the grid BESS benchmark: Rs 6.4-7.9 L
per DT over 10 years), DT metering/energy audit, reliability for customers, KERC loss-target exposure.

### Scale, per 10,000 stressed 63-100 kVA rural/peri-urban DTs (pxgd, seed 1)

- About 400 MW off the evening peak (39-43 verified kW per DT), ~4.9% of BESCOM's ~8,128 MW peak. FY30
  DFPO (2% of peak, ~163 MW) needs ~4,000 such DTs.
- About Rs 290 Cr/yr gross power purchase avoided.
- BESCOM 10-year NPV, counted: ~Rs 540 Cr (rural/peri mix, operator at 12%); with the capacity claim ~Rs 1,300 Cr.
- DT failures on these DTs fall from 6.6-7.5%/yr to 1.2-1.8%/yr (3.2-5.8% from ~20% on the heavy draw).

### Recommendation

Design: **3 x 60 kWh / 15 kW, pxgd** (plain peak shave on forecast peak days, price-aware with the rating
guard otherwise), appliance DR kept in the system as a top-up, charging cap off by default. Deploy on stressed
63-100 kVA rural and peri-urban DTs, where it clears the 12% hurdle today under the KERC 2026 DFPO rule; on
urban DTs it is marginal (~12-13%) until DFPO rises. Small (25 kVA) DTs and unstressed urban DTs get the
software only: forecasting, escalations (phase rebalancing halves rural/peri failures), DR.

## I. Round 5c (2026-12-05): imbalance escalation, DT energy audit, the calibration gap, households, financing

### I.1 Phase-imbalance escalation (built: `cloud/imbalance.py`)

Section D assumed BESCOM rebalances phases on LEO's escalation, but no such escalation existed: the action table mapped
`recurring_phase_imbalance` to `rebalance_phase_load` and nothing raised it (only voltage and outage cards were raised).
Now:
- The busbar CT reading reaches the cloud (migration 006: `sensor_reading.active_power_kw`; gateway store/service). It is
  the phase feeder load with the battery block excluded, so the battery does not hide the imbalance.
- Rule: per IST day, mean evening (17-23 h) load per phase; a day is imbalanced if the heaviest phase is >= 10% above the
  three-phase mean, or >= 5% on an evening its peak runs above 90% of its rating; recurring if >= 70% of >= 10 usable
  days in the last 14 are imbalanced with the same heaviest phase on >= 70% of those.
- The card: heavy and light phase, kW to move, how many connections that is (from LEO's meters on that phase where it
  has them), days over rating, severity. One card per DT while open. After BESCOM marks it resolved, LEO checks >= 5 more
  evenings and records whether the imbalance went (`evidence.verification`), and only then can a new card be raised.
- Checked on the modelled DTs (year of no-LEO load, 26 fortnights): fires on all three as-is DTs (rural 26/26, peri
  26/26, urban 25/26) and rarely after rebalancing (1, 0, 2 of 26). Without the 5%-when-loaded rule it missed rural
  (9.7% average unbalance: 2/26), which is where rebalancing helped most.
- What has to happen physically: rural sanctioned load per phase 82/73/70 kW -> 75/75/75 (about 3 of 100 connections
  moved at the pole), peri 132/115/104 -> 117 each (about 8 of 150). KERC SoP allows 7 days.
- Caveat on the size of the benefit: the sweep drives both top-oil and hot-spot temperature from the heaviest phase. Top
  oil follows the whole tank's losses, so this overstates how much imbalance ages the DT, and so the benefit of
  rebalancing (rural 7.46 -> 3.81%, peri 6.62 -> 3.48%). The DISCOM API (`cloud/routes/discom.py`) uses the three-phase
  mean, which understates it. Both are bounds; the model's rebalancing is also perfect (an upper bound on one visit).
  Urban is unbalanced (1.15 max/avg) but rebalancing did not change its failures: not examined.

### I.2 DT energy audit (built: `cloud/energy_audit.py`)

Every LEO site is a metered DT (busbar CT per phase, every 15 min). KERC: about 50% of DTCs are metered and 40% of those
audited. With BESCOM's billed energy per consumer for a period (new table `billed_energy`, supplied by BESCOM), LEO
computes per phase and for the DT: CT energy (scaled up for missing intervals), billed import less export, unaccounted
kWh and loss % (table `energy_audit`). Above 15% loss (ASSUMPTION: beyond plausible LT technical loss; BESCOM total T&D
loss 9.3%, Hoskote 12.8%) with >= 90% CT coverage and >= 95% of consumers billed, BESCOM gets a `dt_energy_loss` card:
which phase, how many kWh, and the time-of-day profile of the feeder load. LEO cannot name the house; the far-end
voltage sensors can later bracket where on the line the extra load sits (not built). Per-phase figures depend on the
register's phase for each consumer, which must be updated after a rebalancing.

Value, not yet in any rupee figure: an RDSS DT meter avoided at each LEO site (cost: to find), and billing recovered
where the gap is theft (BESCOM domestic tariff and recovery rates from DT-level audits elsewhere: to find).

### I.3 The calibration gap (a limit of every result in rounds 3-5)

To reproduce BESCOM's failure rates, the scenarios add "unrecorded load" (fitted; nothing published measures it). In
energy terms it is large:

| region | metered home use | unrecorded load per home (all failures thermal) | at 50% thermal | at 30% thermal |
|---|---|---|---|---|
| rural (63 kVA, 100 homes) | ~124 kWh/month (CLASP rural) | 178 kWh/month | 165 | 155 |
| peri (100 kVA, 150 homes) | ~161 kWh/month (CLASP urban) | 158 | 143 | 132 |
| urban (100 kVA, 150 homes) | ~161 kWh/month | 122 | 103 | 89 |

The rural DT delivers ~298 kWh per home-month against ~124 billed: about 58% of its energy unbilled, where BESCOM reports
9-13% T&D loss. Possible reconciliations, none tested against data:
- the stressed DTs LEO targets are the high-loss ones (CAG found DT audits with "negative or 100% loss");
- much of it is billed load that is simply missing from the sanctioned-load records (then it is not loss);
- the shape: the unrecorded load runs all day (35% of its peak overnight), so it carries far more energy than an
  evening-only load that caused the same overloads would;
- more homes per DT, or smaller DTs, than modelled.
The failure rate is steep in this load (rural 4.5% -> 11% for 0.162 -> 0.178), and the energy gap barely closes when
only 30-50% of failures are thermal. **This is the first thing a pilot must measure**, and the energy audit above is
how: CT energy against billing on real stressed DTs.

### I.4 What households get

Final design (pxgd), BESCOM max fee, per year, with Stream 1 still on (superseded: Stream 1 is now off, see I.7):

| region | DR incentives | solar rebate (Streams 1+2) | backup | everyone else |
|---|---|---|---|---|
| rural | Rs 0 | Rs 0 (no rooftop PV on the DT) | 5-6 critical premises pay Rs 14.6k/yr in total for backup | Rs 0 |
| peri | Rs 0 | Rs 27,290 to the one PV home (2.5 kWp) | premises pay Rs 13.5k/yr in total | Rs 0 |
| urban | Rs 0 | Rs 61,281 to the two PV homes (4.0, 5.8 kWp; claims Rs 1.52 L, capped by alpha x revenue) | premises pay Rs 15.9k/yr in total | Rs 0 |

- **DR pays nothing in practice.** The bandit offers Rs 0 (an appeal) on 98-99% of offers: a home's cut is 0.1-0.2 kWh,
  worth Rs 1-2, so Rs 25 never pays. In the DR-with-battery designs the old trigger never fires (pxgd: 0-22 events).
- **The solar rebate looks wrong.** Each absorbed rooftop kWh is paid twice: Stream 1 at (feed-in + retail)/2 =
  Rs 5.47 and Stream 2 at retail Rs 8, i.e. Rs 13.47/kWh, while the home presumably keeps its net-metering credit.
  The peri PV home's Rs 27k/yr exceeds the value of its panel's whole output (~3,500 kWh x Rs ~7). To decide (owner):
  pay one stream, not both. Paying only Stream 2 (Rs 8/kWh) would cut peri payouts to ~Rs 16k and urban stays at the cap.
- What every home gets is not cash: rural failures 7.5% -> 1.2%/yr, low-voltage hours 147 -> 37 per home-year, and
  backup on load-shedding evenings for the critical premises.

### I.5 Financing: project IRR vs what an investor needs (owner's research, docs/sources.md 2026-12-05)

Regulated equity returns are 14% (KERC/CERC RE) to 15.5% (CERC general) post-tax, grossed up for tax, i.e. about
18.7-20.7% pre-tax at 25.17% corporate tax. With the 70:30 norm and debt at 10.5-11.5% (SBI MCLR + 200 bp; MCLR assumed),
pre-tax equity IRR for pxgd at the BESCOM max fee, DFPO today (constant yearly cash, no tax, approximate):

| case | project IRR | equity IRR, 7-yr loan | equity IRR, 10-yr loan |
|---|---|---|---|
| rural | 20.8% | 33-35% | 40-42% |
| peri | 19.2% | 29-31% | 35-37% |
| urban | 14.0% | 17-18% | 19-21% |
| rural, heavy DT (seed 7) | 18.1% | 27-28% | 32-34% |
| peri, heavy DT (seed 7) | 13.0% | 15-16% | 16-19% |

A 12% project IRR gives roughly 13-16% pre-tax equity at these terms: below the regulated 14-15.5% post-tax. **A project
IRR of about 14% is the defensible hurdle** (it reaches ~18-21% pre-tax equity). On that basis rural and peri clear it in
the base worlds; urban (12.9% with the model's year-by-year cash flows) and the heavy peri DT (11.9%) do not today.

### I.6 Overload share of failures (re-run with pxgd: `ov30_*`, `ov50_*`)

No source splits BESCOM's DT failures by cause (overload vs lightning, oil, joints, theft-related faults). The ov worlds
re-fit the hidden load so overload explains 30% or 50% of the failure rate; the rest is added back unchanged by LEO.
pxgd, BESCOM max fee, DFPO Rs 2,000 (today):

| region | thermal share | failures/yr, no LEO -> pxgd | cut | op NPV | project IRR | BESCOM keeps (op at 12%) |
|---|---|---|---|---|---|---|
| rural | 100% | 7.46 -> 1.20 | 84% | 7.48 L | 20.0% | 6.1 L |
| rural | 50% | 7.63 -> 4.72 | 38% | 7.47 L | 20.0% | 6.1 L |
| rural | 30% | 7.65 -> 6.07 | 21% | 7.54 L | 20.0% | 6.1 L |
| peri | 100% | 6.62 -> 1.75 | 74% | 6.13 L | 18.3% | 4.7 L |
| peri | 50% | 6.56 -> 4.49 | 32% | 6.60 L | 18.9% | 5.2 L |
| peri | 30% | 6.59 -> 5.54 | 16% | 6.91 L | 19.3% | 5.5 L |
| urban | 100% | 2.42 -> 1.22 | 50% | 2.05 L | 12.9% | 0.8 L |
| urban | 50% | 2.44 -> 2.04 | 16% | 2.08 L | 12.9% | 0.8 L |
| urban | 30% | 2.48 -> 2.32 | 6% | 0.56 L | 10.8% | -1.1 L |

- The money barely depends on the share: it comes from energy, DFPO and the augmentation-deferral credit (which is
  taken instead of failures avoided because it is larger), not from failures avoided.
- The protection claim does: "failures fall 85%" holds only if every failure is thermal. Quote rural as 21-84% and
  peri 16-74% fewer failures, by share. The energy audit and failure records from a pilot (cause per failure) settle it.

### I.7 Stream 1 removed; rooftop solar on 20% of homes (`r3_{region}_pv20`)

**Stream 1 is now off by default** (`economics.yaml operator.stream1: false`). With Stream 2 on the solar contribution it
paid each absorbed rooftop kWh twice. Today's solar share (0-2 PV homes per DT, PM Surya Ghar: <1% of Bengaluru homes),
pxgd, BESCOM max fee, DFPO today:

| region | Stream 1 + 2 (old) | Stream 2 only (now) | 20% of revenue to every home instead |
|---|---|---|---|
| rural | 7.48 L, IRR 20.0%, Rs 0 paid | same (no PV homes) | 1.72 L, 12.4%, Rs 78/home-month |
| peri | 6.13 L, 18.3%, Rs 27k to 1 home | 6.81 L, 19.2%, Rs 16k to 1 home | 1.99 L, 12.8%, Rs 53/home-month |
| urban | 2.05 L, 12.9%, Rs 95k to 2 homes | 2.34 L, 13.3%, Rs 90k to 2 homes | 2.05 L, 12.9%, Rs 53/home-month |

With 20% of homes on rooftop PV (everything else unchanged; the unrecorded load was fitted at today's PV):

| region | failures/yr no LEO -> pxgd | op NPV | IRR | BESCOM keeps (op 12% / 14%) | paid to homes | per solar home | if shared by all |
|---|---|---|---|---|---|---|---|
| rural | 4.01 -> 0.09 | 2.68 L | 13.8% | 1.6 L / -0.2 L | Rs 98k/yr (capped) | Rs 4,884/yr (20 homes) | Rs 81/home-month |
| peri | 2.24 -> 0.14 | 3.98 L | 15.5% | 3.2 L / 1.4 L | Rs 103k/yr (capped) | Rs 3,434/yr (30 homes) | Rs 57/home-month |
| urban | 0.70 -> 0.07 | 3.86 L | 15.3% | 3.1 L / 1.3 L | Rs 103k/yr (capped) | Rs 3,418/yr (30 homes) | Rs 57/home-month |

- The battery absorbs ~48,000 kWh/yr of rooftop export per DT. At Rs 8/kWh that is Rs 3.9 L of claims, so the household
  pot always fills to its cap (alpha 20% of operator revenue, ~Rs 1 L/yr): whichever way it is split, the operator pays
  the same and its NPV is the same. Rural and peri lose 3-5 L of operator NPV against today because the pot is now spent;
  urban gains (more energy through the battery, higher fee).
- Solar takes daytime load off the DT, so baseline failures fall (rural 7.46 -> 4.01%) and the battery takes them to ~0.1%.
- Who gets the pot is a design choice with no effect on the operator or BESCOM: solar homes for what they put in
  (Rs 3,400-4,900/yr each), or everyone (Rs 57-81/home-month).

## J. Round 5e-5f (2026-12-05): realistic PV yield; renewables report; daily solar-hours shift

### J.1 PV yield corrected (`world/pv_truth.OTHER_LOSSES` = 0.19)

- **The problem.** The PV model gave about 1,800 kWh/kWp/yr. Open-Meteo GHI averages 5.75 kWh/m²/day for Bengaluru, against about 5.0–5.3 measured on the ground. Shading, mismatch, degradation and availability losses were also missing.
- **The fix.** It now gives 4.0 kWh/kWp/day, about 1,460 kWh/kWp/yr. That is the MNRE / PM Surya Ghar rule of thumb, still to verify. The 12 sampled weeks scale to about 1,500.
- **Forecasts.** The forecast caches are versioned (`_pv2`), so old forecasts made against the higher PV are not reused.
- **Runs.** Every run with rooftop PV was redone: `r3_{region}_pv20`, and `r3_{peri,urban}_irtpv2` at today's share. Rural has no PV homes, so it is unchanged.

pxgd, Stream 2 to solar homes only, DFPO ₹2,000/kW-yr:

| Case | Failures base → LEO | Op NPV | IRR | BESCOM keeps @12% / @14% | Per solar home |
|---|---|---|---|---|---|
| Peri, today (1 PV home) | 6.62 → 1.75% | 7.10 L | 19.5% | 5.70 / 4.25 L | ₹11,349/yr |
| Urban, today (2 PV homes) | 2.58 → 1.38% | 3.40 L | 14.7% | 1.99 / 0.54 L | ₹36,050/yr |
| Rural, 20% PV | 3.90 → 0.10% | 2.56 L | 13.6% | 1.44 / −0.38 L | ₹4,859/yr |
| Peri, 20% PV | 2.49 → 0.17% | 3.80 L | 15.3% | 2.99 / 1.17 L | ₹3,409/yr |
| Urban, 20% PV | 0.84 → 0.09% | 3.62 L | 15.0% | 2.77 / 0.95 L | ₹3,385/yr |

- **20% PV.** Export falls by about 23%. The battery still absorbs about 46–48 MWh/yr, because it is full most days. The household pot is still capped at about ₹1 L/yr.
- **Today's share.** Smaller PV means less absorbed export and a smaller Stream 2. That lifts urban to 14.7%.
- **Open: Stream 2 rate.** ₹8/kWh pays 1–2 homes ₹11–36k/yr each. The real system value is about ₹0.35–0.45/kWh (line losses), and the home is already credited by net or gross metering. A fixed ₹2/kWh within the cap has been proposed; awaiting the owner's decision.

### J.2 Renewables report (`eval/economics.renewables_report`, key `renewables` in every result)

For each DT and year, the report gives:
- battery charge in the grid's solar hours (09–15 IST, KPTCL SLDC profile);
- solar-hours energy delivered in the evening gap (18–22, the KERC ToD peak);
- rooftop solar kept on the LT network;
- flexible load moved into the solar hours;
- the DT's grid draw by period, against no LEO.

pxgd, today's PV:

| Region | Battery charge in solar hours | Solar-hours kWh delivered 18–22 | Rooftop kept local | Evening-gap draw, no LEO → LEO | Evening share of daily draw |
|---|---|---|---|---|---|
| Rural | 43.9 MWh (89% of charge) | 37.0 MWh | 0 | 102.3 → 64.5 MWh | 27.9% → 17.4% |
| Peri | 43.6 MWh (89%) | 34.7 MWh | 1.4 MWh | 139.5 → 104.1 MWh | 25.2% → 18.7% |
| Urban | 44.3 MWh (90%) | 34.1 MWh | 9.0 MWh | 122.3 → 87.7 MWh | 24.8% → 17.6% |

- **What LEO already does for renewables.** It moves about 35–37 MWh/yr per DT of midday energy, when Karnataka's grid is solar-rich, into the evening gap. The DT's dependence on the evening draws down by about a third.
- **RCO.** The MoP RCO is 35.95% in FY27; its distributed-RE part is 2.70%. It counts renewable energy procured or consumed. LEO does not add generation; it shifts when energy is drawn, so it is not an RCO credit in itself. Its value runs through the evening purchase saving already counted, and through curtailment avoided. Karnataka curtailment is about 5%, and KERC (Nov 2026) has denied solar curtailment compensation. We have no hourly curtailment data to value that.

### J.3 Daily solar-hours shift (`leo_60_15_pxgd_sun`, `sun_only`; `solar_shift_share` 0.3 ASSUMPTION)

- **How it works.** Each day, enrolled homes with a pump, washer or EV have their 17–23 IST shiftable load moved into the 2-hour slot in 10–15 IST with the lowest forecast feeder load. Each enrolled home has one 16 A smart plug at ₹2,090 (researched); 5% of days are overridden.
- **Bug fixed during this round.** The day's intervals start at 05:30 IST, so the slot search could wrap to 23:30. The first full runs moved load to 23:30 and were discarded. The pre-existing smart-pump slot had the same bug, so smart-pump results before 2026-12-05 are wrong. None of the final-design figures use it.

| Region | Homes / kWh moved per yr | Failures | Op NPV | IRR | BESCOM keeps @12% / @14% | BESCOM purchase saved |
|---|---|---|---|---|---|---|
| Rural | 6 / 452 | 1.20 → 1.21% | 7.48 → 7.56 L | 20.0 → 20.0% | 6.07 → 6.14 / 4.61 → 4.67 L | +₹2.8k/yr |
| Peri | 19 / 1,590 | 1.75 → 1.78% | 7.10 → 7.52 L | 19.5 → 19.8% | 5.70 → 6.09 / 4.25 → 4.59 L | +₹9.4k/yr |
| Urban | 21 / 2,835 | 1.37 → 1.40% | 3.40 → 4.33 L | 14.7 → 15.8% | 1.99 → 2.89 / 0.54 → 1.39 L | +₹16.8k/yr |

- **Value per kWh.** The shift is worth about ₹6/kWh moved to the system: the evening/midday IEX spread grossed up for losses. It pays for its plugs in peri and urban. Rural has few pumps or washers and no EVs on these DTs; irrigation pumps sit on segregated agricultural feeders.
- **Failures.** They do not change; the battery already carries the evening.
- **Without the battery (`sun_only`)** the operator loses ₹1.8–2.5 L. The shift is an add-on, not a standalone design.
- **Who gets paid for the shifted kWh.** At the maximum fee BESCOM can pay, operator NPV is the whole system surplus. So whether BESCOM pays the DFPO energy rate for the shifted kWh (`renewables.daily_shift_paid_as_dfpo_energy`, default false) moves money between the two, not the total. A daily habit sinks into the DFPO baseline, so the conservative default stands.
- **To verify.** The 30% uptake. Also whether EV charging can really move to midday, since commuter EVs are away then.

### J.4 Smart AC controllers and night charging on the current design (round 5g)

Both are tested on top of `leo_60_15_pxgd_sun`. Operator NPV is at the highest fee BESCOM can pay, DFPO ₹2,000.

| Region | pxgd_sun | + smart AC (`_ac`) | + night charging (`_nc`) |
|---|---|---|---|
| Rural | 7.56 L, 20.0%, failures 1.21% | no AC enrolled (4% own an AC): same | 7.65 L, 20.1%, 1.19% |
| Peri | 7.52 L, 19.8%, 1.78% | 7.33 L, 19.5%, 1.78% | 7.65 L, 20.0%, 1.75% |
| Urban | 4.33 L, 15.8%, 1.40% | 3.92 L, 15.2%, 1.42% | 4.77 L, 16.4%, 1.39% |

- **Smart AC loses money.** Events fire about 22 evenings a year and cut only 162–275 kWh a year in total. The controllers cost ₹8–13k and are replaced every 5 years. The battery already covers the evening, so there is little left for the ACs to cut.
- **Night charging adds a little.** The rule picks about 12% of days (10 of 84 sampled), when the coming night's cheapest hours beat the next midday's, mostly in December–January. It gains ₹0.1–0.4 L NPV.
  - It is simulated in the sweep only (an override in the closed loop); the gateway controller does not have it yet.
- **SMS DR in the final design makes no offers.** Events fire about 22 times a year in peri and urban, but the per-phase target inside the 2-hour window is always ≤0. The battery has already brought the p50 forecast under the rating. Households earn nothing from DR in this design.

### J.5 Final settings and night charging v2 (round 5h, 2026-12-06)

Owner decisions: solar homes are paid ₹2 per absorbed rooftop kWh (`operator.stream2_rate_rs_per_kwh: 2.0`, below
the ₹2.93 FiT). Smart plugs cost ₹1,050, the top of the researched ₹700–1,050 retail range for a 16 A plug alone
(`smart_dr.pump_relay_rs`). Night charging stays.

Night charging v2 (`leo_60_15_pxgd_sun_nc`) differs from J.4 in two ways:
- It buys at night only what the forecast rooftop export of the phase will not fill at midday.
- It never lifts a phase above its rating, or the guard, to charge.

In J.4 rural overload rose from 2,432 to 3,397 kVAh because night charging landed on top of night pump load. In v2 it is 2,378.

**Recommended final design: `leo_60_15_pxgd_sun_nc`.** Operator NPV is at the BESCOM max fee, DFPO ₹2,000. Today's ~1% rooftop solar:

| Region | Failures (no LEO → LEO) | Op NPV | IRR | BESCOM keeps @12% / @14% | Paid to solar homes | Smart plugs |
|---|---|---|---|---|---|---|
| Rural | 7.46 → 1.17% | 7.74 L | 20.3% | 6.33 / 4.87 L | — | ₹6.3k |
| Peri | 6.62 → 1.75% | 8.37 L | 21.0% | 6.95 / 5.48 L | ₹2.5k/yr (1 home) | ₹20.0k |
| Urban | 2.58 → 1.39% | 8.08 L | 20.6% | 6.66 / 5.18 L | ₹8.2k/yr each (2 homes) | ₹22.1k |

Without night charging (`pxgd_sun`): rural 7.64 L, 20.1%; peri 8.31 L, 20.9%; urban 7.95 L, 20.4%.

- **How night charging works.**
  - IEX day-ahead prices for the coming night and the next midday clear by about 13:00.
  - If the cheapest night quarter-hours beat the cheapest midday ones, the battery charges between 00:00 and 05:30 IST.
  - It follows the price alone, not a plant or a wind forecast. IEX is a national price.
  - It fires on 10 of 84 sampled days, all in December–January, when night demand is low and the winter sun is weak. The gap is only ₹0.1–0.5/kWh (e.g. night ₹2.4 vs midday ₹2.7).
  - BESCOM's purchase saving is ₹0.5–1.3k a year per DT.
- **Rooftop credit.** In peri and urban the battery takes less of the solar homes' export at midday (urban 9,014 → 8,193 kWh/yr), so they are paid ₹0.4–1.6k a year less in total. At today's ~1% solar each phase's net load stays positive. Rooftop export is used on the phase by neighbours either way, so this moves the credit, not the solar. With more rooftop solar (pv20) the v2 headroom rule applies.
- **Gateway.** Night charging is in the sweep only; the gateway controller does not have it yet.

### J.6 DR against the pilots

| | Pilot | LEO, Bengaluru |
|---|---|---|
| TPDDL BDR (Delhi summer, 2,044 homes) | 48% take part per event; 0.5 kW per participating home; 470 kW per event | ~26% of offers accepted; ~0.3 kWh over 2 h per accepting home (~0.15 kW) |
| IGC smart switch (Tata Power) | AC use −60–69%, 16–23% overridden; reward size had no effect | Same cut and override; ₹25–100 offers add 110–140 kWh/yr for ₹40–60k/yr |

- **The behaviour matches the pilots. The gap is the climate.** The Delhi pilots cut summer evening AC load. Bengaluru evenings are mostly below 26 °C, so AC duty there is close to zero.
- **What was tested:**
  - event days from the DT's peaks, the system peak and the 16 dearest evenings;
  - a flat cut and an appliance-based cut;
  - the p90 trigger, paid offers and smart AC;
  - an AC-heavy area and an e-scooter area.
- **What it is worth:**
  - With the battery in place, DR has nothing left to cut: events make zero offers.
  - The daily solar-hours shift (J.3, ~₹6 per kWh moved) is where load shifting pays, and it is in the final design.
  - The battery's flexibility is already counted as DFPO capacity.
- **Geyser shift:** modelled later in J.8; worth ~₹4k NPV per DT, not added.

### J.7 Possible opportunity: align with BESCOM-area plants (not built)

- **Pavagada solar park:** ~2,050 MW in Tumakuru, inside BESCOM's area.
- **Wind:** plants in Chitradurga, Gadag and Davanagere.
- **What the profiles would add:** Open-Meteo irradiance and 100 m wind at the plant coordinates would let the renewables report show how far LEO's charging tracks these plants rather than the IEX price.
- **Scale:** 10,000 DTs × ~180 kWh/day ≈ 1.8 GWh/day, about 16% of Pavagada's ~11 GWh/day.
- **Expected effect on the plan:** probably small. IEX midday is already cheapest on 94% of days, even in the windy monsoon.
- **Verify first:** whether SLDC/REMC publish day-ahead wind and solar forecasts LEO could use.

### J.8 Hotter climate, geysers, and a forecast bug (rounds 5i-5l, 2026-12-06)

**Sunrise NaN in the PV forecast (fixed).**
- **Cause.** pvlib's Perez model returns NaN when the sun is on the horizon and irradiance is 0. One forecast interval at sunrise went NaN on 3 of 84 Bengaluru days and 14 of 84 Delhi-weather days.
- **Effect.**
  - NaN comparisons switched off the DR trigger and parts of the plan on those days.
  - Hot-climate events were the worst hit: the top days made 0 AC events.
  - The simulated world was not affected (`sim/loop.py` already filled PV NaN with 0).
- **Fix.**
  - `np.nan_to_num` on plane-of-array irradiance in `gateway/forecast/pv_model.py` and `world/pv_truth.py`.
  - `eval/sweep.py` refuses to cache a NaN forecast.
  - NaN days were dropped from every `*_pv2.pkl` cache.
  - Test: `tests/test_pv_sunrise_nan.py`.
- **Rerun (5k).** The final-design configs, `smart_only`, pv20 and every hot config were rerun. The final Bengaluru design came out identical to J.5. Configs not rerun (`pxgd`, `pxgd_sun_ac` and older) carry the error on 3 of 84 days. It only matters on DR-event days, and the battery designs make almost no offers.

**Hot climate (`r3_hot`: the urban street and home mix under Delhi weather, 28.70 N 77.10 E).**
- **Scenario.**
  - AC owners 30% (ASSUMPTION; verify against Delhi survey data).
  - DT 160 kVA. At 100 kVA it fails 15%/yr even with no hidden load; at 250 kVA it is never stressed.
  - Unrecorded load 14.5%, fitted so the no-LEO failure rate is 2.40%/yr, the Bengaluru urban target (`fit_hot_*`).
  - Economics are BESCOM's (tariff, augmentation, DFPO) with national IEX prices. The aim is to test the climate, not to model a Delhi DISCOM.
- **Load shape.** Overload runs 10:00–22:00 on hot days, not just in the evening.
- **AC enrolment.** 48% (the TPDDL take-up) or 90% (`r3_hot_enrol90`).
- **Triggers.** p50 (events only when the forecast after the battery tops the rating), or p90 (`_acp90`: p90 above 90% of the rating on the top-20% days).

Results at BESCOM's max fee, DFPO ₹2,000. At the max fee BESCOM is at break-even, so the operator NPV is the whole system NPV.

| Design | Failures/yr | Op NPV | IRR | AC events/yr | AC kWh cut/yr | AC payouts/yr |
|---|---|---|---|---|---|---|
| No LEO | 2.40% | — | — | — | — | — |
| Smart AC + pumps only, p90, 48% | 1.77% | −2.24 L | — | 74 | 1,907 | ₹11.4k |
| Smart AC + pumps only, p90, 90% | 1.51% | −3.01 L | — | 74 | 3,493 | ₹21.0k |
| **60 kWh final design (`pxgd_sun_nc`)** | **0.99%** | **6.87 L** | **19.1%** | 0 | 0 | 0 |
| 60 kWh + smart AC, p50, 48% | 0.99% | 6.49 L | 18.5% | 4 | 117 | ₹0.7k |
| 60 kWh + smart AC, p90, 48% | 0.95% | 5.75 L | 17.6% | 70 | 1,824 | ₹10.9k |
| 60 kWh + smart AC, p90, 90% | 0.93% | 4.52 L | 16.0% | 70 | 3,301 | ₹19.8k |
| 30 kWh final design | 1.17% | 1.21 L | 12.4% | 0 | 0 | 0 |
| 30 kWh + smart AC, p90, 48% | 1.06% | 0.60 L | 11.2% | 74 | 1,948 | ₹11.7k |
| 30 kWh + smart AC, p90, 90% | 0.98% | −0.55 L | 8.9% | 74 | 3,499 | ₹21.0k |

- **AC DR works physically in the heat.**
  - With the p90 trigger it fires on about 74 days a year.
  - At 90% enrolment, AC alone takes failures from 2.40% to 1.51%.
  - With 30 kWh it matches the 60 kWh battery's reliability (0.98% vs 0.99%).
- **It does not pay.**
  - Swapping 30 kWh of battery for AC controllers costs 7.4 L of NPV.
  - Each event-hour of AC cut is paid at ~₹6/kWh and earns only the avoided failure.
  - The battery earns every day: price shift, the solar shift and DFPO capacity.
  - Controllers cost ₹20–37k plus payouts every year.
- **Why AC-heavy Bengaluru gained little.** Bengaluru evenings are mild, so AC barely runs at the DT peak (J.6). In Delhi AC does run then, yet the battery still has to carry the daytime overload.
- **Result.** More AC take-up buys reliability at a loss in every combination tested. The battery is the core and smart AC stays optional.
- **The final design carries over.** At the same failure target, the 60 kWh final design gives 0.99%, 6.87 L, 19.1% in a Delhi-like climate, close to Bengaluru's 20–21%.

**Geyser shift (`leo_60_15_pxgd_sun_nc_gy`).**
- **Mechanism.** An enrolled storage geyser (30% of geyser owners, one ₹1,050 plug each) heats in the midday solar slot for the next morning instead of 05:30–09:00. It pays a 0.8 kWh standing loss and is overridden on 10% of days.
- **IEX gap.** Morning 06–09 averages ₹5.11; the cheapest midday hour is ₹1.46.
- **First run (no guard).**
  - BESCOM's purchase saving rose ₹10k a year.
  - Failures also rose: peri 1.75 → 2.09%, urban 1.39 → 1.65%.
  - Cause: about 5 geysers (~8 kW) landed in a 10:00–12:00 slot when the DT is already close to its rating on hot April–May late mornings, with ~1% rooftop solar there is no midday dip.
- **With the guard (5l).** A geyser moves only while the phase's p90 forecast in the slot, plus battery charging and geysers already moved, stays under 90% of the rating (`GEYSER_HEADROOM`).

| Region | Failures | Op NPV | IRR | Geyser moves (84 days) | Skipped for headroom |
|---|---|---|---|---|---|
| Rural | 1.17% (no change) | 7.74 L | 20.3% | 0 (no enrolled geyser) | — |
| Peri | 1.75% (no change) | 8.41 L (+0.04) | 21.0% | 63 | 322 |
| Urban | 1.39% (no change) | 8.12 L (+0.04) | 20.6% | 77 | 297 |

- **Not added to the final design.** The geyser shift is safe with the guard but worth only ~₹4k of NPV per DT: it moves on ~20% of eligible days and ~6–7% of homes own a geyser. It is worth revisiting where rooftop solar opens a midday dip (pv20) or geysers are common (north India winters).

**pv20 with the final design (`r3_{region}_pv20`, `leo_60_15_pxgd_sun_nc`, solar homes at ₹2/kWh).** Compare I.7 (pxgd, Stream 2 at retail):

| Region | Failures (no LEO → LEO) | Op NPV | IRR | BESCOM keeps @12% / @14% | Paid to solar homes/yr | Rooftop kWh absorbed/yr |
|---|---|---|---|---|---|---|
| Rural | 4.01 → 0.10% | 3.38 L | 14.7% | 1.97 / 0.51 L | ₹88k | 43,795 |
| Peri | 2.24 → 0.15% | 5.47 L | 17.3% | 4.04 / 2.57 L | ₹88k | 45,072 |
| Urban | 0.70 → 0.08% | 5.73 L | 17.7% | 4.30 / 2.82 L | ₹88k | 45,009 |

**Where this leaves the design.** The final design is unchanged: `leo_60_15_pxgd_sun_nc`, J.5 table. Tested since J.5 and not added:
- smart AC (Bengaluru and the Delhi-like test, 48% and 90% enrolment, p50 and p90 triggers);
- a 30 kWh battery with AC;
- the geyser shift (adds ~₹4k NPV).

Covered elsewhere:
- Pumps: the smart-pump slot and the solar shift.
- Washing machines and EV/e-scooter charging: the solar shift's flexible load (J.3), plus the e-scooter area (round 5b).

The remaining open items are inputs, not levers (I.3 calibration; the research checks in `docs/sources.md`).

### J.9 Smart-plug uptake as a stated assumption (round 5m, 2026-12-06)

- **Why the share is a parameter.**
  - No Indian source gives uptake for a daily load-shift plug. The IGC/Tata Power trial signed up about 1% of the households it contacted, even with a free switch (`docs/sources.md`).
  - So the final design is shown across a range of uptake. `solar_shift_share` is set per config (`_ssNN`). The draws are nested: every home enrolled at 5% is also enrolled at 15%.
- **What the plugs control.** One ₹1,050 plug per enrolled home moves its 17:00–23:00 pump, washing-machine and EV/e-scooter load into the 2-hour midday slot.
- **Tariff.** Retail is now BESCOM LT-1 domestic at ₹5.80/unit (owner research). The 30% rows reproduce J.5 exactly.

| Region | Uptake | Plugs | kWh moved/yr | Failures | Op NPV | IRR | BESCOM keeps @12% |
|---|---|---|---|---|---|---|---|
| Rural | 0% | 0 | 0 | 1.16% | 7.58 L | 20.1% | 6.17 L |
| | 5% | 1 | 106 | 1.16% | 7.64 L | 20.2% | 6.23 L |
| | 15% | 3 | 198 | 1.16% | 7.64 L | 20.2% | 6.23 L |
| | 30% | 6 | 452 | 1.17% | 7.74 L | 20.3% | 6.33 L |
| | 50% | 10 | 964 | 1.21% | 7.96 L | 20.5% | 6.54 L |
| Peri | 0% | 0 | 0 | 1.72% | 7.69 L | 20.3% | 6.28 L |
| | 5% | 3 | 308 | 1.71% | 7.81 L | 20.4% | 6.40 L |
| | 15% | 10 | 823 | 1.73% | 8.09 L | 20.7% | 6.68 L |
| | 30% | 19 | 1,590 | 1.75% | 8.37 L | 21.0% | 6.95 L |
| | 50% | 32 | 3,697 | 1.87% | 9.59 L | 22.3% | 8.16 L |
| Urban | 0% | 0 | 0 | 1.37% | 6.86 L | 19.2% | 5.45 L |
| | 5% | 4 | 375 | 1.37% | 6.99 L | 19.3% | 5.58 L |
| | 15% | 11 | 897 | 1.38% | 7.24 L | 19.6% | 5.82 L |
| | 30% | 21 | 2,835 | 1.39% | 8.08 L | 20.6% | 6.66 L |
| | 50% | 36 | 6,216 | 1.57% | 9.68 L | 22.4% | 8.24 L |

- **The case does not rest on the plugs.** At 0% uptake the design still gives 6.9–7.7 L operator NPV at 19–20% IRR. Each enrolled home adds roughly ₹4–5k of NPV in peri and urban.
- **The plug value is not linear above 30%.**
  - At 50%, NPV jumps (kWh moved more than doubles, as enrolment reaches the bigger EV and washer users).
  - Failures also rise: peri 1.75 → 1.87%, urban 1.39 → 1.57%.
  - The cause is the one seen with geysers (J.8). Everything moved lands in one 2-hour late-morning slot, which on hot April–May days is already near the rating.
  - The geyser headroom guard (or spreading the load across several slots) would be needed before pushing uptake past ~30%. Not run.
- **Which loads really shift (web check, `docs/sources.md`):**
  - Pumps: yes. Best with a float controller and contactor, the plug only scheduling it.
  - E-scooters: yes, if the scooter is home at midday.
  - Washing machines: only machines with auto-restart, or a delay-start habit instead of a plug.

### J.10 The final design on rebalanced DTs (2026-12-06)

BESCOM rebalances phases on LEO's imbalance escalation (`cloud/imbalance.py`; scenarios `eval/scenarios_r3/r3_{region}_fixfd.yaml`
= the `_fix` worlds with the 30% plug share). Same settings as J.5 (STD, DFPO Rs 2,000/kW-yr, operator at BESCOM's max fee).

| region | DT failures, as is (no LEO -> LEO) | rebalanced (no LEO -> LEO) | op NPV / IRR rebalanced (as is) | BESCOM keeps @12% rebalanced (as is) |
|---|---|---|---|---|
| rural | 7.46 -> 1.17% | 3.81 -> 0.85% | 7.79 L / 20.3% (7.74 L) | 6.38 L (6.33 L) |
| peri | 6.62 -> 1.75% | 3.59 -> 1.40% | 8.67 L / 21.3% (8.37 L) | 7.25 L (6.95 L) |
| urban | 2.58 -> 1.39% | 2.60 -> 1.48% | 8.17 L / 20.7% (8.08 L) | 6.74 L (6.66 L) |

Rebalancing halves rural and peri failures on its own; LEO cuts the rest; the money hardly moves, so the case does not
depend on it. Urban is not helped (as in D). The rebalancing gain is an upper bound (I.1: the sweep ages the DT on the
heaviest phase). The rating guard holds the price tilt under the rating; it does not remove all overload: what is left
is evenings beyond the block's power or energy (peri 26,286 -> 7,038 kVAh/yr as is).
