# Round 3 results: rural, peri-urban, urban

Runs: `python -m eval.round3 all --lanes 3 --workers 3`, then `python -m eval.economics --sweep-id <id> --no-db`.
Prices: IEX DAM 2026 level (`price_year: latest`). Headline TRC at hourly IEX (see sources.md).
Hidden-load share fitted so the no-LEO run matches BESCOM's failure rates (sources.md, round-3 scenarios).

## No-LEO failure rate vs target

| Region | Target %/yr | No-LEO run |
|---|---|---|
| Rural (63 kVA, 100 homes) | 7.63 | 7.46 |
| Peri-urban (100 kVA, 150 homes) | 6.55 | 6.62 |
| Urban (100 kVA, 150 homes) | 2.42 | 2.42 |

## Designs (system NPV, 10 yr; today's hardware)

| Design | Rural: BESCOM saves/yr, failure %, system NPV | Peri-urban | Urban |
|---|---|---|---|
| dr_only | ₹0k, 7.40, −2.73 L | ₹0k, 6.49, −2.63 L | ₹0k, 2.35, −2.64 L |
| smart_only | ₹1k, 6.88, −3.67 L | ₹3k, 5.69, −3.61 L | ₹3k, 1.98, −3.86 L |
| leo_60_15 | ₹222k, 1.00, −9.05 L | ₹206k, 1.58, −9.78 L | ₹196k, 1.07, −11.58 L |
| leo_60_15_px | ₹289k, 2.14, −4.06 L | ₹280k, 2.43, −4.25 L | ₹275k, 1.32, −5.69 L |
| leo_60_15_smart_px | ₹290k, 2.07, −4.35 L | ₹282k, 2.28, −4.65 L | ₹278k, 1.28, −6.29 L |
| leo_30_15_smart_px | ₹156k, 1.87, −7.11 L | ₹153k, 2.18, −7.41 L | ₹149k, 1.03, −9.09 L |

Price-aware dispatch (px) gives up some failure reduction for about ₹0.7 L/yr more BESCOM saving
and is about 5 L better in system NPV. AC/pump control adds cost and almost no benefit.

## Hardware price for +₹5 L operator NPV (leo_60_15_smart_px, operator paid BESCOM's maximum fee)

| Hardware | Rural | Peri-urban | Urban |
|---|---|---|---|
| Today (3 × ₹2.75 L inverters, 7-yr battery): battery ₹/kWh | 1,193 | 1,131 | 627 |
| 1 Deye 50 kW (₹4.76 L) + 10-yr battery: op NPV at ₹5,000/kWh | +1.16 L | +0.98 L | −0.49 L |
| same: battery ₹/kWh for NPV 0 | 5,485 | 5,411 | 4,795 |
| same: battery ₹/kWh for +5 L | 3,394 | 3,319 | 2,704 |
| same: total inverter cost for +5 L, battery at ₹5,000/kWh | ₹1.87 L | ₹1.74 L | ₹0.63 L |
| TRC (Deye, 10-yr battery) | 1.01 | 0.97 | 0.94 |
| Contract indexed 5%/yr: battery for +5 L | 3,457 | 3,378 | 2,773 |

## AC enrolment (share of AC owners with a controller), battery ₹/kWh for +5 L (Deye, 10 yr)

| Share | Rural (AC 4% of homes) | Peri-urban (10%) | Urban (17%) |
|---|---|---|---|
| 10% | 3,394 | 3,369 | 2,797 |
| 25% | 3,394 | 3,351 | 2,757 |
| 48% | 3,394 | 3,319 | 2,704 |
| 75% | 3,394 | 3,303 | 2,659 |

More enrolment is slightly worse: controllers cost money, and AC curtailment acts only on the ~20 DR
event days a year, which do not fire once a battery is installed.

## Rooftop solar share (new world each; the no-LEO failure rate moves too)

| Share | Rural: no-LEO → LEO failure %, battery for +5 L | Peri-urban | Urban |
|---|---|---|---|
| base (0.5 / 0.5 / 1%) | 7.46 → 2.07, ₹3,394 | 6.62 → 2.28, ₹3,319 | 2.42 → 1.28, ₹2,704 |
| 10% | 4.26 → 0.39, ₹3,708 | 5.28 → 0.66, ₹3,611 | 1.51 → 0.21, ₹3,296 |
| 25% | 1.15 → 0.06, ₹3,775 | 3.53 → 0.24, ₹4,137 | 1.01 → 0.07, ₹3,773 |

The battery soaks up midday solar (42–49 MWh/yr at 10–25%) and sells it in the evening, so more solar
raises the battery price that still clears +5 L. Solar also cuts the no-LEO failure rate on its own
(less daytime ageing), so these worlds are no longer pinned to BESCOM's observed rates; read them as
"what if solar adoption grows", not as calibrated cases.

## Battery size and the rating guard (sweep r3_<region>_size)

Deye 50 kW (₹4.76 L), 10-yr battery at ₹5,000/kWh, O&M 2% + insurance 0.5%, installation 12% counted
(the "no install" column drops it). Operator NPV at BESCOM's maximum fee.

`pxg`: price-aware with a rating guard (planner_shave `limit_kw`). Charging never lifts a phase above
the guard and discharge first removes load above it, then follows price. `pxg85` puts the guard at 85% of the rating.

| Rural | Failure %/yr | Over-rating kVAh | Worst peak kW | Low-voltage h/home | Op NPV | No install | Battery for +5 L |
|---|---|---|---|---|---|---|---|
| no LEO | 7.46 | 25,889 | 88 | 147 | | | |
| 15 kWh/phase px | 3.10 | | | 95 | −4.67 L | −3.55 L | none |
| 30 px | 2.00 | | | 74 | −2.03 L | −0.59 L | none |
| 45 px | 1.79 | | | 58 | −0.02 L | +1.74 L | ₹2,200 |
| 60 plain | 1.00 | 315 | 51 | 33 | −2.58 L | −0.51 L | ₹1,829 |
| 60 px | 2.14 | 10,570 | 86 | 45 | +1.40 L | +3.47 L | ₹3,493 |
| 60 pxg | 1.24 | 2,770 | 64 | 37 | −0.11 L | +1.97 L | ₹2,863 |
| 60 pxg85 | 1.06 | 2,510 | 61 | 48 | −4.77 L | −2.70 L | ₹912 |
| 90 px | 6.54 | | | 29 | +2.58 L | +5.30 L | ₹4,325 |
| 90 pxg | 1.36 | | | 31 | −2.77 L | −0.05 L | ₹2,833 |

Peri-urban and urban follow the same pattern (see the session's tables). Smaller batteries cannot
break even at any battery price; larger unguarded ones earn more by running the transformer harder.
The 85% guard is worse: it blocks charging at midday when the load is already high (in peri-urban
the failure rate rose to 3.8%), so the battery starts the evening less full.

The battery's energy goes either to flattening the peak (transformer, voltage, capacity payment) or to
price arbitrage (BESCOM's energy saving); no guard setting tried gets both.

Augmentation deferral (`discom.count_deferral: true`, ₹5.05 L unverified): plain 60 kWh defers
8.6 / 6.1 / 11.8 years (rural / peri / urban), worth ₹2.56 / 2.00 / 3.36 L to BESCOM; rural plain then
reaches −0.54 L at the max fee (+1.54 L without installation).

## Ownership and the household cash share (60 kWh/phase, Deye, 10-yr battery, O&M 2% + insurance 0.5%, upgrade deferral at Rs 1.74 L)

BESCOM-owned: the same batteries at the same transformers, BESCOM pays capital (incl. 12% installation), asset O&M and
insurance; it keeps the purchase savings, DFPO penalty avoided, failures avoided, upgrade deferral and backup fees. The
operator owns sensors and gateway (~Rs 77k) and runs everything for a flat fee. No household cash share.

| Region, design | BESCOM NPV, operator at break-even (fee ~Rs 44-45k/yr) | BESCOM NPV, operator at +5 L (fee ~Rs 1.26 L/yr) |
|---|---|---|
| Rural plain | +3.08 L | -1.92 L (Rs 26/home/month) |
| Rural price-aware | +7.08 L | +2.08 L |
| Peri plain | +2.20 L | -2.80 L (Rs 25/home/month) |
| Peri price-aware | +6.97 L | +1.97 L |
| Urban plain | +0.64 L | -4.36 L (Rs 39/home/month) |
| Urban price-aware | +5.96 L | +0.96 L |

Most of the gain is removing the 20% household cash share, not the change of owner. Operator-owned, at BESCOM's max fee,
upgrade deferral on, plain design, operator NPV by household share:

| Plain | alpha 0.20 | 0.10 | 0 | 0, no installation |
|---|---|---|---|---|
| Rural | -2.02 L | +0.39 L | +2.80 L | +4.88 L |
| Peri-urban | -2.67 L | -0.35 L | +1.98 L | +4.05 L |
| Urban | -3.80 L | -1.61 L | +0.59 L | +2.66 L |

The DFPO penalty avoided (Rs 70-86k/yr) is a large part of BESCOM's benefit; it is real only if BESCOM would otherwise miss
its KERC DF obligation.
