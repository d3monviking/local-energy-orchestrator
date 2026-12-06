# Handoff to Person B: demo video

First written 2026-12-06; **updated 2026-12-06 after PRs #14 and #15 and after P1/P2 landed on main.** The aim is a recorded demo video, so everything here is about what appears on screen.

The final design and every number come from `docs/results_r5.md` sections J.5–J.10.

## Status

| Part | Who | State |
|---|---|---|
| P1: recorded day runs the final design | A | **Done on main** (`a8c1936`, `500c0a1`, `4072cec`) |
| P2: settlement for the final design | A | **Done on main** (`5b93d78`, `c398e76`, `130379e`) |
| P3: DISCOM Impact page | B | Done (PR #14) |
| P4: app and operator copy, IEX price curve | B | Done (PR #15); a few follow-ups below |
| P5: follow the clock | B | Done (PR #15) |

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
docker compose up -d --build          # rebuilds gateway + cloud with the final design
export POSTGRES_PORT=5433
python -m world.build                 # also applies migration 007 (plan controls)
python -m sim.loop --offline          # normal, baseline, offline, outage, load_shedding, surplus, surplus_baseline
python -m cloud.settlement.run_settlement
python -m cloud.recommendations
```

What you should see (my run, same seed):
- **Peak day, 27 Apr** (`normal`):
  - forecast 153.5 kW against the 130.4 kW peak-day threshold, so it's a **peak day: plain shave, no prices**;
  - peak cut 54.7 kW, 0 trips;
  - plugs moved 10 homes' pumps (7.5 kWh) to 10:30 IST.
- **Surplus day, 11 Feb:** an ordinary day, so it's price-aware with a 31.7 kW/phase guard.
- **Settlement:**
  - 38 solar homes, 75.5 kWh, ₹151 at ₹2/unit;
  - SMS DR: 6 homes, ₹0.67–8.83 each, ₹23.49 in total, at about ₹9.8/kWh IEX;
  - backup fees: 6 premises, ₹136.80;
  - no `discharge_rebate` rows.
- Night charging doesn't trigger on either recorded day (it's a winter thing).

## Follow-ups on your pages

### Operator Plan page: use the plan's own controls

`GET /api/plan/{run_id}` now returns what the planner actually used, so the page can show *why* the battery did what it did:
- top-level `controls`:
  - `design`, `peak_day`, `notes` (e.g. "forecast peak day: plain peak shave, no prices, no guard");
  - `prices_rs_per_kwh` (per interval) and `prices_used`;
  - `peak_day_kw`, `forecast_evening_peak_kw`, `night_charge_kwh` per phase;
- per phase, `limit_kw`: the rating guard, or null on a peak day;
- per interval, `price_shift_kw` and `charge_limit_kw`.

Please change three things:
1. **The recorded peak day (27 Apr) does not use prices.** If the page draws the IEX curve there as if it drove the plan, the video says the wrong thing. When `controls.prices_used` is false, draw the curve dashed or greyed, captioned "IEX price (not used: peak day, plain shave)". Add a "Peak day" badge from `controls.peak_day` and show `notes`. On an ordinary day (the 11 Feb surplus run) show it solid: "Charges in the cheapest hours, discharges in the dearest".
2. Draw the **rating guard** as a horizontal line from `limit_kw` when it isn't null.
3. You can keep `/api/prices/{date}`, but for the plan, prefer `controls.prices_rs_per_kwh`: it is exactly what the planner saw, per interval.

### Operator DR page: the plug card is out of date

The `auto_dr` event payload is now the solar-hours shift:
- new fields: `kind: "solar_shift"`, `slot_ist`, `slot_hours` (2.0), `homes_by_appliance`, `enrolled_homes`, `payment_rs` (0);
- the old `pump_homes`, `pump_slot_ist`, `pump_kwh` keys are still there.

Change on the page:
- **Title:** "Pumps, washers and EVs moved to midday".
- **Caption:** "Smart plugs run them for 2 hours on midday solar instead of the evening (17:00–23:00). Free plug, no payment." Replace "for an hour … instead of 18:00–19:00".
- **Breakdown:** use `homes_by_appliance` for the split.
- **AC card and intro:** drop the AC card. Change the intro line "Enrolled pumps and ACs respond automatically" to "Enrolled pumps, washers and EVs".
- **SMS DR rows:** amounts are now small rupee figures, the IEX value of the saved kWh. If there's a "paid" column, a caption like "paid what the saved units were worth at that hour's IEX price" helps.

### Household app

- The DR-shift SMS text is already updated on my side (`cloud/message_templates.py`): "Your smart plug will run your pump, washing machine or EV at {slot} {day} on neighbourhood solar, not in the evening." The Kannada text is updated too. The household API's role text is now "Smart plug: pump / washer / EV runs at midday on neighbourhood solar".
- After the re-record, check that the wallet shows the full ₹2/unit and that no "Battery rebate" rows remain.

### DISCOM Impact page (optional)

Add one line or toggle "**with phase rebalancing**" from J.10, i.e. the DT's phases rebalanced before the battery goes in:

| | Rural | Peri-urban | Urban |
|---|---|---|---|
| DT failures/yr, no LEO → LEO | 3.81 → 0.85% | 3.59 → 1.40% | 2.60 → 1.48% |
| Operator NPV / IRR | ₹7.79 L / 20.3% | ₹8.67 L / 21.3% | ₹8.17 L / 20.7% |
| BESCOM keeps at 12% | ₹6.38 L | ₹7.25 L | ₹6.74 L |

The main figures in `final_design.json` stay as they are (DTs as found).

## Things to know before you say them on camera

- **Energy audit and phase-imbalance cards** are built (`cloud/energy_audit.py`, `cloud/imbalance.py`, with a scheduler and tests). They need billed-energy data and about 2 weeks of CT data, so the 1-day recording shows no cards. Mention them as "built in", not as a result.
- **Smart plugs are simulated** in the world (`sim/loop.py`), not driven by the gateway. That's fine for the video: say "smart plugs move…", not "LEO's gateway switches…".
- **The demo world isn't the figure world.** The recorded neighbourhood has more solar and only pumps on plugs. The headline figures come from the calibrated r3 worlds. Keep the recording for "how it works" and the Impact page for the numbers.
- **Other demo days that look good** (from a screen of 84 days, demo world, no LEO → LEO). They can be recorded with `--plan-date` / `--surplus-date` if we want them:

  | Day | What it shows | Change |
  |---|---|---|
  | 11 Apr 2026 | Peak relief | 160 → 103 kW (192% → 130% loading), overload 173 → 39 kVAh |
  | 12 Nov 2025 | Ordinary price-aware day | Overload 52 → 0, IEX ₹1,154 saved |
  | 13 Jan 2026 | Night charging | IEX ₹1,009 saved |
  | 8 Sep 2026 | Unplanned outages | All 1,062 critical-premise minutes backed up |
  | 13 Mar 2026 | Load shedding | All 540 critical-premise minutes served; overload 74 → 1 kVAh |
  | 8 May 2026 | Undervoltage | 206 → 118 customer-hours |

## Not needed for the video

Live mode (Stage 2b), sign-in, push notifications, hosting, and plug devices in the gateway.
