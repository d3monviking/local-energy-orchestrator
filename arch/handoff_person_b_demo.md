# Handoff to Person B: demo video

First written 2026-12-06; **updated 2026-12-06 after PRs #14 and #15 and P1/P2, and again after the demo world became the figure world.** The aim is a recorded demo video, so everything here is about what appears on screen.

The final design and every number come from `docs/results_r5.md` sections J.5–J.10.

## Status

| Part | Who | State |
|---|---|---|
| P1: recorded day runs the final design | A | **Done on main** (`a8c1936`, `500c0a1`, `4072cec`) |
| P2: settlement for the final design | A | **Done on main** (`5b93d78`, `c398e76`, `130379e`) |
| P3: DISCOM Impact page | B | Done (PR #14) |
| P4: app and operator copy, IEX price curve | B | Done (PR #15). The follow-ups are now done on A's side too (below) |
| P5: follow the clock | B | Done (PR #15) |
| Demo world = the figure world, extra demo days, audit and imbalance history | A | **Done on main** (this update) |

### Second update (2026-12-06, later): what changed after your PRs

- **The recorded world is now the figure world.**
  - `scenario.yaml` is the calibrated peri-urban world the headline figures use (`scenario_calibrated_r3.yaml`): appliance mix with washers and EVs, pump habits, unrecorded load, 30% smart-plug share.
  - The one change is 25% rooftop solar instead of 0.5% (the results' `pv25` variant), so the video can show solar homes being paid.
  - The old demo world is `scenario_demo_v1.yaml`.
- **Two more recorded days, each with and without LEO:**
  - `price_day` (12 Nov): an ordinary day on IEX prices, with the rating guard;
  - `night_charge` (13 Jan): the batteries buy 86 kWh at night.
  - Both are registered in `cloud/explain.py`, the operator console (`RunSelect`, the overview's scenarios, Plan, Live, DR, Settlement), `DISCOM_RUNS` and the app's `RUN_LABELS`.
- **`history` run:** 30 days of busbar CT readings and BESCOM bills before the peak day. `python -m cloud.recommendations` then runs the phase-imbalance check and the energy audit, so **two new DISCOM cards** appear on the peak day:
  - "Phases unevenly loaded, repeatedly": move about 3 kW of evening load from R to B;
  - "Energy unaccounted for at the transformer".

  `history` is not a replay; it's left out of the run catalog.
- **Pages I changed** (please pull before touching them):
  - **Operator Plan:**
    - the price curve now comes from `/api/plan`'s `controls`: each quarter-hour at its own date's price, from 05:30 to 05:30, so night charging sits on the right night's prices;
    - dashed, with a "Peak day: prices not used" badge, when `prices_used` is false;
    - a one-line reason ("Forecast peak day: … plainly shave the peak" or "Ordinary day: the batteries follow IEX prices … rating guard");
    - "rating guard on" on the rating line;
    - the plug card (pumps, washers and EVs, 2 h, free, no payment);
    - AC rows removed.
    - `/api/prices/{date}` is still there, but the page no longer uses it.
  - **Operator DR:**
    - plug card ("Pumps, washers and EVs moved to midday", the split by appliance, the 2-h slot, free/no payment);
    - AC card removed;
    - the intro says SMS responders are paid at least the IEX value of what they saved.
  - **Elsewhere:**
    - Settlement's DR note;
    - the Glossary (peak day, sunny day, DR);
    - the overview's "ACs cycled down" banner line removed;
    - the DISCOM Flexibility page's automated-DR copy.
  - **App copy, `mobile/src/i18n.ts`, EN and KN:**
    - `role_pump_home`, `kind_pump_shift`, `steps_pump_*`, `eveningShareBody`, `prog_pump_shift`, `why_pump_fee` (now "free, no payment") and `event_dr_auto_shift`;
    - `faqZeroA` now has the fixed-₹2 answer.
- **No more midday overvoltage.** The calibrated world's load absorbs the rooftop export even at 25% solar. The 11 Feb sunny day is still the year's biggest export day (575 kWh), and the batteries store about 150 kWh of it. Its story is now "stores the solar homes' export (₹2/unit) for the evening", not "fixes high voltage". I changed the Glossary to match. Please check your own copy for "overvoltage" on the sunny day.

## What the final design is (for on-screen copy)

- **Battery:** 60 kWh + 15 kW per phase, which is 180 kWh per transformer (DT), on one 50 kW inverter.
- **Charging:** on ordinary days it charges at midday, when IEX power is cheapest and solar is plentiful, and discharges into the dearest evening hours. A rating guard stops the price-chasing from ever pushing a phase over its rating. On a **forecast peak day** (evening peak in the top 20% of days) it ignores prices and plainly shaves the peak. On the few winter days when the night is cheaper than the next midday, it charges at night.
  - Say "the battery never pushes the DT over its rating". Don't say "the DT never goes over its rating": on the biggest evenings the load is more than the block can cover. Overload falls a lot (e.g. peri-urban 26,286 → 7,038 kVAh/yr) but isn't zero.
- **Smart plugs:** each enrolled home gets a free ₹1,050 plug. The plug moves the home's water pump, washing machine or EV/e-scooter out of the evening (17:00–23:00) into a **2-hour midday slot** (between 10:00 and 15:00) on neighbourhood solar. **There is no payment for this**: the plug is free and the appliance runs on cheap, sunny power.
- **Solar homes:** paid **₹2 per unit** of their rooftop solar that the battery stores, on top of their normal BESCOM net-metering credit.
- **SMS demand-response offers:** still exist but rarely fire, because the battery covers the peak. When a home does respond it is paid **what its saved kWh were worth at the IEX price at that time** (or the offer amount, if that is higher). Expect single rupees, like the TPDDL/BYPL pilots.
- **AC controllers:** not part of the design.
- **Critical premises** (clinics, shops): powered through load-shedding, for a fee.
- **Households:** no upfront cost, no monthly charge, no tariff change. What they get is fewer transformer failures and better voltage.

## Answers to your questions

1. **Is ₹2 a unit fixed, or scaled by the budget?** Fixed. It's a contract rate, counted in full in the operator's costs, and settlement never scales it by the payout pool (`130379e`). The one cap: a day's paid units can't exceed what the battery discharged that day. If homes' matched solar exceeds that, all are scaled down together. That didn't happen in the recording.
   - So "Why is a solar payment ₹0?" becomes: *"You're paid only for solar the community battery actually stored. On days your panels weren't exporting while the battery was charging (cloud, or your home used it all), or the battery was already full, there was nothing to pay."*
   - `poolScaled`, `whyScaled` and `faqZeroA` in `mobile/src/i18n.ts` can go, or stay unused. `payout_scaling_factor` is 1.0 on every new row.
2. **`discharge_rebate` entries / ~8% of ₹2:** these come from your old recording. After you pull and re-record (below), there are no `discharge_rebate` rows and solar payments are the full ₹2. Then you can drop the "left out" note on the Settlement page and the "Battery rebate" label in the app.
3. **`econ_year.json`:** not needed. It only sized the shared pool for the older streams. Stream 1 is off and Stream 2 is a fixed rate, so settlement doesn't depend on it.
   - Settlement prints "econ_year.json … ignored" or "not found … fallback": that's expected and harmless.
   - The Impact page keeps using `web/public/final_design.json`.

## Re-record after pulling

```bash
git pull
docker compose up -d --build          # rebuilds gateway + cloud
export POSTGRES_PORT=5433
python -m world.build                 # the new world; clears old recordings first; applies migration 007
python -m sim.loop --offline          # every recording below, plus the 30-day history (about 15 min)
python -m cloud.settlement.run_settlement
python -m cloud.recommendations       # also the imbalance and energy-audit cards
```

What you should see (my run, same seed, 0 trips in every run):

| Recording | No LEO → LEO |
|---|---|
| Peak day, 27 Apr (`normal`) | Peak loading 171 → 125%, hot-spot 156 → 111 °C |
| Sunny day, 11 Feb (`surplus`) | 154 → 106% |
| Price day, 12 Nov (`price_day`) | 154 → 109% |
| Night-charge day, 13 Jan (`night_charge`) | 153 → 105%; 86 kWh bought at night |

- **Peak day, 27 Apr** (`normal`):
  - it's a forecast peak day (forecast 138.0 kW against the 125.3 kW threshold): plain shave, prices not used;
  - the plugs moved 11 homes (6 pumps, 6 washers) to 10:45 IST, 4.3 kWh.
- **Sunny, price and night-charge days:** ordinary days, so they're price-aware with a 31.7 kW/phase guard.
- **Settlement:**
  - 38 solar homes, 78.3 kWh, ₹156.50 at ₹2/unit (scaling 1.0);
  - SMS DR: 17 homes, ₹0.88–6.82 each, ₹52.69 in total (about ₹10/kWh, the evening IEX price);
  - backup fees: 6 premises, ₹158.40;
  - no `discharge_rebate` rows.

## Follow-ups on your pages

The Plan and DR page changes I asked for are done (see "Second update" above). What's left for you:
- After the re-record, check that the wallet shows the full ₹2/unit, then remove the "left out" note (Settlement) and the "Battery rebate" label (app).
- `poolScaled` and `whyScaled` can go: nothing is scaled any more.
- The new recordings and the two new DISCOM cards (`recurring_phase_imbalance`, `dt_energy_loss`): check that they look right in your DISCOM pages and the replay clock.

### DISCOM Impact page (optional)

Add one line or toggle "**with phase rebalancing**" from J.10, i.e. the DT's phases rebalanced before the battery goes in:

| | Rural | Peri-urban | Urban |
|---|---|---|---|
| DT failures/yr, no LEO → LEO | 3.81 → 0.85% | 3.59 → 1.40% | 2.60 → 1.48% |
| Operator NPV / IRR | ₹7.79 L / 20.3% | ₹8.67 L / 21.3% | ₹8.17 L / 20.7% |
| BESCOM keeps at 12% | ₹6.38 L | ₹7.25 L | ₹6.74 L |

The main figures in `final_design.json` stay as they are (DTs as found).

## Things to know before you say them on camera

- **Energy audit:** the card is real output, but don't quote its percentage on camera yet.
  - It reads about 76% of the DT's net input as unbilled. That isn't a bug: the calibrated world's "unrecorded load", fitted to BESCOM's DT failure rates, is about half of all the energy the transformer carries. Rooftop export also nets against the input.
  - This is being checked on A's side, because BESCOM's reported losses are far lower (Hoskote 12.8%). Say "LEO audits every DT's energy against billing and flags the phase to inspect" and show the card, not the number.
- **Smart plugs are simulated** in the world (`sim/loop.py`), not driven by the gateway. That's fine for the video: say "smart plugs move…", not "LEO's gateway switches…".
- **Rebalancing:** the imbalance card asks BESCOM to move about 3 kW from R to B. J.10 (above) is what that is worth.

## Not needed for the video

Live mode (Stage 2b), sign-in, push notifications, hosting, and plug devices in the gateway.
