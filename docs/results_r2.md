# Results, round 2 (2026-12-02): measured prices, new inverter cost, KERC cost per failure, pilot-based AC inputs

Every figure comes from `eval/results/econ_*.json` (gitignored; regenerate with `eval.sweep` and `eval.economics`). Sources for each input are in `docs/sources.md`. Nothing here was tuned for profit.

## What changed against the earlier calibrated runs

| Input | Before | Now | Basis |
|---|---|---|---|
| Evening purchase price (DISCOM) | Rs 10.00 | Rs 7.85 | IEX DAM 18-22 h mean, average of Apr-May (8.59) and Nov-Dec (7.10) |
| Midday purchase price | Rs 1.91 | Rs 1.40 | IEX DAM 10-16 h mean, average of 1.36 and 1.44 |
| Average purchase price | Rs 7.6 | Rs 4.71 | IEX DAM all-block mean, average of 5.25 and 4.16 |
| Spread used | Rs 8.09 | Rs 6.45 | observed spread was 7.24 (Apr-May) and 5.66 (Nov-Dec) |
| Cost per transformer failure | Rs 505,000 | Rs 57,900 | KERC order: Rs 184.59 Cr repairs of 34,895 + Rs 23.85 Cr replacement of 1,092 |
| Inverter, per 15 kW unit | Rs 1.2 L | Rs 2.75 L | owner's reading of listings (Rs 2.5-3 L); not a quote |
| AC owners enrolled | 60% | 48% | Tata Power-DDL residential pilot, 48% of enrolled took part per event |
| AC duty cut on event days | 60% | 30% | BYPL AC pilot (commercial HVAC), 30% reduction |

Unchanged and still unverified: battery Rs 5,000/kWh, battery life 7 years, pump enrolment 70%, 20 transformers per technician, Rs 5/kWh evening payment, Rs 2,000/kW capacity payment (MERC value; the Delhi roadmap's Rs 20 million/MW network-saving estimate agrees), household shares, device prices.

Two steps: first only the economics were re-run on the old sweeps; then the four sweeps were re-run with the new AC inputs (`scenario_*_r2.yaml`). The AC change moved the peak cut by less than 1 kW (peri-urban) and 2-4 kW (urban); the large NPV change comes from the price, inverter and failure-cost inputs.

## Headline table

NPV is over 10 years at 10%, in Rs lakh. DISCOM net is per year, in Rs thousand. "Before" is the earlier calibrated run.

| Case / design | Verified peak cut | Capex (L) | Operator NPV before | Operator NPV now | DISCOM net before | DISCOM net now | Failure saving now (k/yr) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Peri-urban, smart devices only | 16 kW | 1.4 | -1.70 | -1.76 | +36 | +13 | 1.6 |
| Peri-urban, battery only (`leo_60_15`) | 47 kW | 20.4 | -0.38 | -6.39 | +49 | -51 | 3.8 |
| Peri-urban, battery + smart (`leo_60_15_smart`) | 61 kW | 20.9 | +1.66 | -4.38 | +70 | -40 | 3.8 |
| Urban, smart devices only | 19 kW | 1.7 | -1.98 | -2.10 | +43 | +19 | 1.1 |
| Urban, battery only | 47 kW | 20.4 | -0.84 | -6.85 | +8 | -65 | 1.3 |
| Urban, battery + smart | 65 kW | 21.3 | +2.20 | -4.03 | +41 | -47 | 1.4 |
| Peri-urban, no hidden load, smart devices only | 10 kW | 1.4 | -1.74 | -1.73 | +18 | +9 | 0.0 |
| Peri-urban, no hidden load, battery only | 46 kW | 20.4 | -1.02 | -7.03 | -6 | -74 | 0.0 |
| Peri-urban, no hidden load, battery + smart | 55 kW | 20.9 | +0.55 | -5.45 | +11 | -65 | 0.0 |
| Urban, no hidden load, smart devices only | 10 kW | 1.7 | -3.16 | -3.22 | +31 | +15 | 0.0 |
| Urban, no hidden load, battery only | 46 kW | 20.4 | -1.36 | -7.37 | -21 | -81 | 0.1 |
| Urban, no hidden load, battery + smart | 53 kW | 21.3 | +0.35 | -5.62 | +8 | -66 | 0.1 |

"Hidden load" is the fitted unrecorded-load term, an assumption (see `docs/sources.md`, Calibrated scenarios).

## Every rupee, recommended design (`leo_60_15_smart`), with hidden load

| Rs per year unless noted | Peri-urban | Urban |
|---|---:|---:|
| **Capex (once)** | 20,93,923 | 21,29,948 |
| battery packs | 9,00,000 | 9,00,000 |
| inverters (3 x Rs 2.75 L) | 8,25,000 | 8,25,000 |
| smart relays and controllers | 51,882 | 84,047 |
| sensors and gateways | 59,500 | 59,500 |
| backup circuit | 24,000 | 24,000 |
| installation (12% of hardware) | 2,23,246 | 2,27,106 |
| registration | 10,295 | 10,295 |
| **Operator revenue** | 4,86,842 | 5,02,431 |
| capacity payment (verified kW x Rs 2,000) | 1,21,947 | 1,29,805 |
| evening energy (flex kWh x Rs 5) | 2,48,913 | 2,66,242 |
| energy settlement | 98,267 | 89,567 |
| backup fees | 17,714 | 16,817 |
| payouts to households (20%) | -97,368 | -1,00,486 |
| technician (Rs 32,145 x 12 / 20 DTs) | -19,287 | -19,287 |
| cloud, SMS | -5,448 | -5,446 |
| insurance 1% + maintenance 1.5% of capex | -52,348 | -53,248 |
| **Net cash per year** | 3,12,390 | 3,23,963 |
| PV of 10 years of net cash | 19,19,502 | 19,90,610 |
| up-front capex | -20,93,923 | -21,29,948 |
| battery replacement (year 7, discounted) | -4,61,842 | -4,61,842 |
| residual value (discounted) | +1,98,279 | +1,98,279 |
| **Operator NPV** | **-4,37,983** | **-4,02,900** |
| **DISCOM:** power purchase saved | +3,03,829 | +3,07,786 |
| penalty avoided | +1,21,947 | +1,29,805 |
| failures avoided | +3,824 | +1,376 |
| paid to operator: capacity | -1,21,947 | -1,29,805 |
| paid to operator: evening energy | -2,48,913 | -2,66,242 |
| paid to operator: settlement | -98,267 | -89,567 |
| retail revenue lost to DR | -553 | -835 |
| **DISCOM net per year** | **-40,081** | **-47,481** |

(These are the sweep values. The economics-only run on the old sweep gave -4.35 L peri-urban; the AC input change moved it to -4.38 L.)

## What the results say

1. **No battery design is profitable for the operator or the DISCOM** with the verified prices. Before, the smart-device designs showed +Rs 1.7-2.2 L NPV; that depended on a Rs 10 / Rs 1.91 spread, a Rs 1.2 L inverter and a Rs 5.05 L failure cost, none of which holds up.
2. **The battery is the cost driver:** about Rs 17 L of capex (battery plus inverters) buys about 28-31 kW of extra peak cut over smart devices alone. Smart devices give 10-19 kW for Rs 1.4-1.7 L.
3. **The DISCOM loses** because the Rs 5/kWh evening payment plus the settlement and capacity payments exceed the purchase cost it avoids. The capacity payment and the penalty avoided cancel exactly (both Rs 2,000/kW). Against a Rs 6.45 spread, Rs 5 leaves a thin margin; the Rs 5 is a negotiated term, not a research figure.
4. **Failure savings are small** (Rs 1-4k a year) once the cost per failure is the KERC average. They were Rs 12-33k at Rs 5.05 L. The ageing model's sensitivity near the fitted knife-edge still applies (see `docs/sources.md`).
5. **Hidden load matters less than before**: it adds 6-12 kW of peak cut for the smart designs and almost all of the failure saving.

## Open (what could change the sign)

- Battery price and life (sourcing second-life packs; TERI says a 30-50% discount is needed, gives no price).
- Inverter quotes, and whether three 15 kW units are needed for a 47-65 kW cut.
- The Rs 5/kWh payment and the DISCOM's real avoided cost (BESCOM buys mostly under long-term contracts at about Rs 5.27/kWh, not at exchange prices).
- Summer versus winter: results use the average of two 31-day windows; no monsoon month. The summer evening peak is at 19-23 h, the winter one at 17-19 h.
- Pump enrolment (70%, unsourced) drives most of the device-based cut.
- Not yet tested: smaller batteries, fewer inverters, a different payment structure.
