# Round 6: loss-consistent worlds (2026-12-07/08)

Why: the round-3 worlds fitted `unrecorded_load_frac` so one DT reproduced BESCOM's whole DT failure rate through
overload, which put ~45-59% of the DT's energy in nobody's meter, against BESCOM's reported Hoskote T&D loss of 12.79%
(FY2022-23). Round 6 sets the hidden load from the loss instead (`eval/lossfit.py`): all 12.79% of the DT's net
input is put on it as unbilled load (the most favourable defensible figure; AT&C's extra ~6% is unpaid bills, no load
on the wire). Failures then come from the thermal model; non-overload failures are added at the division rate x
(1 - overload share), unchanged by LEO.

| Region | unrecorded_load_frac (r3 -> r6) | Hidden share of DT energy | Year's peak on its own DT |
|---|---|---|---|
| Rural, 63 kVA | 0.171 -> 0.0175 | 59% -> 12.8% | 74% of rating |
| Peri, 100 kVA | 0.146 -> 0.0195 | 52% -> 12.8% | 93% |
| Urban, 100 kVA | 0.114 -> 0.0201 | 45% -> 12.8% | 116% |

Worlds: `lc_<region>` (own DT), `lc_<region>_L100/L115/L130` (DT rated so the fitted peak is 100/115/130% of rating;
the simulated peaks came out at 111-159%), `lc_<region>_pv25` (25% rooftop solar). Configs: final design, + charge cap
(`_cc`, charging never lifts a phase above its rating, every day), 85% cap (`_cc85`), 85% cap + night charging of what
midday cannot take (`_cc85nh`), islanding (`_isl`, `_isl300`, `_isl_cc`), 30/90 kWh per phase.
Report: `PYTHONPATH=. .venv/bin/python eval/reports/r6_report.py` (settings as final_summary: STD, DFPO Rs 2,000/kW-yr,
operator figures at BESCOM's max fee; "BESCOM keeps" at the fee giving the operator 12%). Full output: eval/logs/r6_report.txt.

## R6.1 The final design overloads stressed DTs (a bug in the design, now found)

On forecast peak days the rating guard is off, so midday charging was unlimited (up to 15 kW/phase). On a DT whose
midday load is near its rating, that charging is the overload. Final design (uncapped), thermal failures %/yr and DT life:

| DT (year's peak, no LEO) | Overload kVAh/yr | Thermal failures %/yr | DT life yrs |
|---|---|---|---|
| Peri 129% | 1,935 -> 7,479 | 0.89 -> 2.22 | 112 -> 45 |
| Urban 159% | 6,758 -> 10,957 | 6.28 -> 8.53 | 16 -> 12 |
| Rural 154% (31 kVA; 15 kW/phase pack on a ~10 kW/phase rating) | 6,379 -> 8,424 | 3.85 -> 41.1 | 26 -> 2.4 |

The 90 kWh pack is worse still (48% failures on peri 146%). Islanding's pre-outage charging hit 252% on rural L115.

## R6.2 Charge cap: free where the DT is not stressed, protective where it is

| World | Final: IRR / BESCOM keeps | Final + cap: IRR / BESCOM keeps | Thermal failures no LEO -> final -> final+cap |
|---|---|---|---|
| Peri own | 16.8% / 3.64 L | 16.8% / 3.64 L | 0.04 -> 0.10 -> 0.10 |
| Urban own | 16.8% / 3.62 L | 16.6% / 3.49 L | 0.14 -> 0.21 -> 0.20 |
| Rural own | 14.6% / 1.91 L | 14.6% / 1.91 L | 0.01 -> 0.06 -> 0.06 |
| pv25 (all three) | identical | identical | ~0 |
| Urban 140% | 16.6% / 3.47 L | 14.5% / 1.88 L | 1.15 -> 1.63 -> 0.93 |
| Urban 159% | 15.6% / 2.73 L | 10.8% / -0.89 L | 6.28 -> 8.53 -> 4.01 |
| Peri 129% | 15.5% / 2.61 L | 11.1% / -0.64 L | 0.89 -> 2.22 -> 1.02 |
| Peri 146% | 11.6% / -0.28 L | 3.9% / -5.42 L | 4.49 -> 10.74 -> 3.45 |
| Rural 154% | 5.7% / -4.27 L | none / -8.53 L | 3.85 -> 41.1 -> 1.74 |

On stressed DTs the capped battery cannot fill (no midday headroom), shaves less, and earns less; the failures it avoids
are worth little in rupees. `_cc85nh` is best for the transformer (urban 159%: 6.28 -> 2.77%, life 16 -> 36 yrs; rural
154%: 3.85 -> 0.74%) but buys ~29 MWh/yr of night power at near-evening IEX prices, so it loses money everywhere stressed.

**Recommendation:** final design + charge cap at the rating (`leo_60_15_pxgd_sun_nc_cc`) as the new final design. LEO
pays on ordinary and solar-heavy DTs and is safe on stressed ones; above ~140% loading it does not pay alone (that DT
needs augmentation; `_cc85nh` is a reliability mode BESCOM could buy for a named DT).

## R6.3 Battery size

90 kWh/phase beats 60 on unstressed DTs (peri own 17.2% IRR, keeps 5.15 L; urban own keeps 4.56 L capped) but loses on
every stressed DT and raises thermal failures a little everywhere. 30 kWh never pays (best 9.1% IRR, rural own). 60 stays.

## R6.4 Islanding: the problem statement's outage-hours measure

New sweep option `island_kw_home`: when the grid is down on a phase, the block islands the LV network and serves every
home up to 150 W (lights, fans, phone), after the critical premises, down to the backup floor. Each home has ~73.5
outage hours a year (load shedding + upstream faults); islanding covers **61 h (peri/urban) to 65 h (rural)**, ~83-88%.
Cost: ~Rs 1 L operator NPV (~1.2 points of IRR). 300 W/home covers fewer hours (inverter power runs out) and costs more.
Hardware not costed yet (needs an LV isolation switch, inverter grid-forming, meter load limits, BESCOM consent).

## R6.5 25% rooftop solar

LEO charges from export: peaks fall (peri 97 -> 84%, urban 108 -> 85%), overvoltage ~100 -> ~0 customer-hours, DT life
up 5-10x, ~47 MWh/yr of export absorbed per DT. Money is lower (peri 12.5%, urban 14.0%, rural 8.6% IRR); the Rs 2/kWh
Stream 2 on ~47 MWh is ~Rs 94k/yr (to verify against the cost lines).

## Not yet done
- Make the charge cap the final design in the live code (gateway/orchestrator/design.py: charge_limit_kw = rating on
  peak days too) and re-run the demo world / final_summary.json on the loss-consistent world.
- Fleet scale-up per overloaded-DT share (5/10/20%) once the user picks the overload-share assumption.
- Islanding hardware prices, second-life LFP prices (user research).
