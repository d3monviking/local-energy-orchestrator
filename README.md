# LEO — Local Energy Orchestrator

**Neighbourhood-scale flexibility that keeps clean power dependable on India's most stressed distribution transformers.**

Submission for the **Yuva Yodha Energy Tech Hackathon** · Challenge: **Grid Reliability — Renewable Intermittency**
Team: **Siddharth Kini · Priyanshu Tiwari**

📄 Earlier write-up (5 Oct, figures superseded by this README and [`docs/results_r7.md`](docs/results_r7.md)): [`docs/writeup/LEO_Detailed_Documentation.pdf`](docs/writeup/LEO_Detailed_Documentation.pdf)
📁 High-resolution figures, demo video and documentation: [Google Drive folder](https://drive.google.com/drive/folders/17-y-rsIEqzmaN_z9JdgjO-jhdBZ274j8?usp=drive_link)

---

## Contents

1. [At a glance](#at-a-glance)
2. [The problem](#the-problem)
3. [What we proposed](#what-we-proposed)
4. [How it works](#how-it-works)
5. [Architecture](#architecture)
6. [What we implemented](#what-we-implemented)
7. [Results](#results)
8. [Unit economics](#unit-economics)
9. [Ownership and operations](#ownership-and-operations)
10. [What makes it different](#what-makes-it-different)
11. [Running it locally](#running-it-locally)
12. [Repository layout](#repository-layout)
13. [Prototype vs real deployment](#prototype-vs-real-deployment)
14. [Roadmap and future scope](#roadmap-and-future-scope)

---

## At a glance

Final design (`r7_fix` + islanding, `docs/results_r7.md`): three 60 kWh second-life battery blocks with 15 kW of inverter per phase per 100 kVA, the day-ahead plan, smart-plug load shifting and islanding. Each figure is per transformer per year, against the same simulated world without LEO.

| Metric | Without LEO | With LEO |
|---|---|---|
| Year's peak day on the overloaded 100 kVA demo DT (180 homes), busiest phase | 112% of rating, over it for 3¼ h | **68%** |
| Energy above the rating, same DT | 331 kVAh | **107 kVAh** (−68%) |
| Energy above the rating, overloaded rural 63 kVA DT (129%) | 1,820 kVAh | **77 kVAh** (−96%) |
| Average evening peak, ordinary 100 kVA DT (150 homes) | 60.8 kW | **42.3 kW** (−30%) |
| BESCOM's power purchase for the DT | — | **−21 to −24%** (₹2.6–7.1 L/yr, 63–250 kVA) |
| Essential power (150 W) for ordinary homes in outages | none | **~80–85% of outage hours** (needs smart meters) |
| Critical premises (clinic, water pump, tuition centre, shops) powered in outages | none | **~89–92% of outage hours** (100% without islanding) |
| Operator return (project IRR at BESCOM's maximum fee), 63–250 kVA | — | **13.4–16.3%** (15.7–18.2% without islanding); target 12–14% |
| BESCOM keeps, 10-year NPV, at the fee giving the operator 12% | — | **₹1.1–8.7 L** per DT (₹3.3–12.0 L without islanding) |
| Upfront cost to households | — | **₹0**, bills unchanged |

All results are from simulation (closed loop, real gateway software); no field or user trial yet.

---

## The problem

Distribution transformers (DTs) are where renewable intermittency and growing evening demand meet. Every figure below is from a primary document unless marked; sources in [`docs/sources.md`](docs/sources.md).

| Fact | Evidence |
|---|---|
| **Solar has made evening power expensive, and the evening is the peak.** | IEX day-ahead prices, April–October 2026: ₹8.1–9.9/kWh between 18:00 and 23:00 against ₹1.4–2.7 at midday; 25–59% of hours each month at the ₹10 cap (IEX market exports). Karnataka's system peak is March–April, early evening, as solar drops off; ~5% of renewable generation was curtailed in late 2025 (Down To Earth, search summary). The Renewable Consumption Obligation rises from 35.95% (FY27) to 43.33% (FY30) (MoP S.O. 4421(E)). |
| **Transformers fail often, rural ones most.** | BESCOM lost 38,062 of 562,189 DTs in FY2025-26 (6.77%; 6.8–8.1% a year since 2019-20); rural divisions 7.63% against Bangalore Urban's 2.42% (BESCOM *Transformer information* page and *Distribution Transformers* workbook, March 2026). Repairing and replacing failed units cost ₹208 Cr in FY22 (*KERC Tariff Order 2023 for BESCOM*). Overloading and unauthorised pump sets are named causes (BESCOM; *CEA Guidelines and Best Practices for O&M of Distribution Transformers*, 2023, whose target is below 2%). |
| **BESCOM cannot see below the feeder.** | "Around 50% of DTCs are metered, in which only 40% of them are audited" (*KERC Tariff Order 2023*, Ch. 5). Hoskote division's T&D loss is 12.79% against BESCOM's 9.28% (*BESCOM Annual Energy Audit Report FY 2022-23*). About 2.9 lakh smart meters for ~92 lakh consumers (May 2026), and smart-meter data reaches the DISCOM a day late. |
| **Flexibility is now an obligation.** | *KERC (Framework for Demand Flexibility and Demand Side Management) Regulations 2026*: 0.5% of peak in FY27 rising to 2.0% in FY30 (about 41 MW to 166 MW for BESCOM), with an incentive/penalty of ₹0.20 Cr per MW (₹2,000/kW); aggregators may deliver it. |

So BESCOM needs **verifiable, local kW and evening energy**, and the stressed DTs on its rural and peri-urban feeders are where it is worth most.

---

## What we proposed

LEO is the **missing coordination layer between the DISCOM's feeder-level systems and the households on one transformer**. It is run by a local cooperative, NGO or self-help-group federation registered as a demand-flexibility aggregator.

### What is installed at one transformer

| Component | Detail |
|---|---|
| **6 low-cost sensors** (LoRaWAN) | Voltage/outage sensors at the DT busbar (one per phase, with a current transformer) and at the far end of each phase |
| **3 shared storage blocks** | One per phase, per 100 kVA: 60 kWh second-life LFP pack + BMS and 15 kW of hybrid inverter (one 50 kW-class unit, 100% unbalanced output) with a grid port and a backup port. Per-phase because Indian LV networks are unbalanced. Rural 63 kVA DTs take the 1.5× battery. |
| **Islanding changeover** | Motorised, interlocked 4-pole LV changeover at the DT (Socomec ATyS R 4P class): in an outage the batteries run the LV network while every home's smart meter is held to 150 W. Only on fully smart-metered DTs |
| **Backup circuit** | A separate LV cable from the batteries' backup ports to 6 registered critical premises (clinic, borewell pump, tuition centre, shops), each with a current-limited dual-source meter |
| **Automated DR devices** | Smart plugs (~₹1,050) moving enrolled homes' water pumps, washers and EV charging to the midday solar slot, free to homes |
| **Edge gateway** | Raspberry Pi-class device on UPS — planning, live control and outage response keep running if the internet drops |
| **Operator cloud** | Forecast training, DR engine, settlement, recommendations and the web consoles |

### Who runs it and who pays

| Actor | Owns | Controls | Relationship |
|---|---|---|---|
| **DISCOM** | LV network, DT, meters, meter data | Switching, taps, crews, restoration | Buys verified flexibility under DFPO; receives recommendations |
| **Operator** (cooperative / NGO) | Sensors, batteries, backup circuit, devices, LEO | Only its own assets and messages | Earns a two-part DFPO contract; pays households |
| **Households** (~150–180 per 100 kVA DT) | Their appliances, their consent | Whether to respond or override | Solar homes paid for stored solar, DR offers paid; essential power in cuts; **pay nothing, risk nothing** |
| **Critical premises** (6) | Their loads | — | Small backup subscription and per-kWh fee |

**LEO commands only the operator's own assets. Everything on the DISCOM network is a recommendation.**

---

## How it works

LEO plans a day ahead (because household data is a day late). On the day, the edge gateway follows the approved plan and checks it against its own sensors, stepping off it only when the plan is no longer sound.

| When | Step | What happens |
|---|---|---|
| D-1, 19:30 | **Forecast** | Per-phase P10/P50/P90 net load for the next 24 h from weather, calendar and day-late meter history (LightGBM quantile + pvlib solar) |
| D-1, 19:30 | **Model the network** | Three-phase power flow on the forecast: which bus, which hour, how far out of limits, and the safe charge/discharge limit for each battery |
| D-1, 19:30 | **Plan storage and DR** | Charge each block in the cheapest hours (midday solar, or night when midday can't take it), holding charging below 90% of the rating; spread its energy over the evening peak; move enrolled pumps, washers and EV charging into the solar window; send SMS offers on stressed evenings |
| D-1, 23:30 | **Operator approves** | In the console, where every action carries its reason. Nothing runs until approved. |
| Day D, every 15 min | **Follow the plan** | Run the approved battery schedule; check it against the busbar sensors, and only when the load is more than 20% (or 4 kW) off the forecast, or the battery's charge no longer fits the rest of the plan, move each setpoint a bounded step (at most half the block's power) toward a re-solve, logging why. Safety rules (voltage limits, pre-outage reserve, pack limits) override. On a load-shedding notice enter Pre-outage; on grid loss run the backup circuit and island the LV network |
| Day D | **Escalate** | Problems LEO can't fix locally (e.g. undervoltage on long lines) become structured recommendations to the DISCOM, such as a tap change |
| D+1 | **Settle** | When meter data arrives, verify reductions against IPMVP baselines and a random holdout; pay DR first, then the household pool |

### Key techniques

| Area | Approach | Why |
|---|---|---|
| Forecasting | LightGBM quantile model, latency-respecting features; pvlib with clear-sky calibration for invisible rooftop PV | Held-out evening-peak error 1.9% (MAPE); actual load exceeded P90 only 5.1% of the time |
| Network | pandapower unbalanced three-phase power flow on a feeder built from the real OpenStreetMap street grid | A battery action never creates a violation of its own |
| Battery planning | Water-filling peak shave for the day-ahead plan, which the gateway follows; the same solver gives the bounded live adjustment when the plan stops being sound; a convex reference-trajectory (IRT) planner after Huang et al. is implemented as the upgrade path | Energy goes to the highest-load intervals, so the battery never empties before the peak |
| Demand response | Automated load shifting by smart plug (daily); AC cycling is implemented but off in the final design (not a lever on these DTs); SMS offers chosen by a **contextual bandit** (disjoint LinUCB) at ₹0/25/50/100 | Reliable kW where the regulation values it; pays real money only where it buys a real cut |
| Outages | Sensor-pattern fault classification, confirmed by the inverters' wired grid signal; inverters anti-island (IEC 62116) except through the interlocked changeover; backup by priority (health > water > livelihood); islanding with every other home's smart meter held to 150 W, blocked by a BESCOM line clearance; staggered re-transfer | Critical premises and homes keep essential power; no cold-load surge on restoration |
| Settlement | IPMVP Option C baselines, 10% random holdout, payouts sized from realised revenue, never negative | Defensible to an independent verification agency; no blockchain, no penalties |

### Operating modes

```
Normal ──(DISCOM load-shedding notice)──► Pre-outage ──(grid lost)──► Backup ──(grid back)──► Restoration ──► Normal
   └───────────────────────────(unplanned fault)───────────────────────┘
```

---

## Architecture

The operator commands only assets it owns, and everything that must keep working through an internet outage runs on the neighbourhood edge gateway.

| Tier | Runs | Talks over |
|---|---|---|
| **Field** | Sensors, current transformers, 3 hybrid inverters + battery packs, premise meters, smart plugs / IR blasters | LoRaWAN, Modbus TCP/RTU (SunSpec) |
| **Edge gateway** (offline-capable) | Executes the approved plan with bounded live adjustment, outage detection, backup allocation and islanding | MQTT, Modbus |
| **Operator cloud** | Forecast training, day-ahead planning, DR engine, settlement, recommendations, consoles | REST, SMS gateway, meter-data exchange (MDMS / India Energy Stack) |

<p align="center">
  <img src="docs/diagrams/01_system_context.png" width="720" alt="System context"/>
  <br/><em>System context: LEO commands only what is inside the operator's boundary; the DISCOM switches its own network.</em>
</p>

<p align="center">
  <img src="docs/diagrams/02_layered_architecture.png" width="820" alt="Layered architecture"/>
  <br/><em>Layered architecture with the protocol on each link.</em>
</p>

### Integration with existing DISCOM infrastructure

| Standard / system | Prototype | Real-world integration |
|---|---|---|
| Smart meters: AMISP head-end system → MDMS (DLMS/COSEM, IS 15959/16444) | Synthetic meter data released on the AMISP SLA schedule | Consented export from the DISCOM's MDMS or the India Energy Stack |
| India Energy Stack (Beckn, W3C DID/VC) | Mock endpoint, same schema | Consented meter-data exchange |
| MQTT, LoRaWAN (IN865), ChirpStack | Mosquitto broker, simulated payloads | Same |
| Modbus TCP / SunSpec | pymodbus mock inverters | Real hybrid inverters |
| IEC 61968/61970 (CIM) | Not yet — recommendations use LEO's own JSON schema | Recommendations exported as CIM messages to the DISCOM's ADMS/OMS |
| DNP3, IEC 60870-5-104, IEC 61850 | Not used | DISCOM-internal; **LEO never writes to it** |
| OpenADR / IEEE 2030.5 | Not used | DISCOM-to-aggregator DR event signals |
| IPMVP Option C | Baselines + holdout in settlement | Verification by empanelled agencies |
| TRAI DLT, DPDP Act 2023, UPI | Mock SMS, per-purpose consent, ledger | Registered SMS, legal consent basis, monthly payouts |

Recommendations are stored today as structured JSON (recommendation ID, DT, phase, time window, issue, recommended action, local actions already tried, evidence), served over the API and shown as text on the DISCOM dashboard. Because the schema is fixed and machine-readable, it can later be exported in the standard formats a DISCOM's control-room software uses.

---

## What we implemented

The whole system runs locally with one `docker compose up`: mock field devices, the edge gateway, the operator cloud and the web consoles, against a **closed-loop simulator**. All models execute for real; the consoles replay recorded runs from Postgres.

Every LEO decision in a recorded run is made by the running edge gateway (`gateway/service.py`), not by the simulator. The simulator (`sim/loop.py`) owns the truth: loads, PV, outages, the three-phase power flow and fuse trips. The gateway sees that world only through real interfaces (`sim/field.py`). Sensor uplinks, including the busbar CT, and power-fail/restore events arrive over MQTT. It commands the inverters and the backup premise meters over Modbus. A DISCOM notice reaches it over REST. The clock is stepped in lockstep: the simulator publishes, jumps the clock, waits for the gateway's `leo/gateway/ack`, then advances the inverter physics. Baselines run the gateway in shadow mode, where it ingests but does not command. The gateway's live controller (`gateway/controller.py`) is the same code the year-long sweep (`eval/sweep.py`) uses, so the recorded demo and the headline numbers come from one engine. The day-ahead plan runs the final design (`gateway/orchestrator/design.py`, sweep config `r7_fix`): IEX price-aware with the rating guard on ordinary days, plain peak shave on forecast peak days, charging held below 90% of a phase's rating on every day, and night charging for what midday can't take or when the night is cheaper. The gateway runs it under the `hybrid` policy (`gateway/controller.py`, chosen in `docs/battery_plan_vs_live.md`): follow the approved schedule, deviate by a bounded, logged step only when the plan is no longer sound. In an outage the gateway islands the LV network: critical premises on their backup circuit first, then every other home's smart meter held to 150 W (lights, fans, phones) until the grid returns or the batteries reach their backup floor; a BESCOM line clearance (`POST /api/discom/line-clear`) blocks islanding until it is returned (`contracts/migrations/008_a_islanding.sql`). The plan's price tilt and limits reach the gateway with the approved plan (`contracts/migrations/007_a_plan_controls.sql`). Settlement pays solar homes Rs 2 per rooftop kWh the battery absorbed; Stream 1 is off and plug homes are not paid.

### Recorded scenarios

| Recording | What it shows |
|---|---|
| **Peak day, 27 Apr** — with and without LEO | An overloaded transformer (100 kVA, 180 homes) on the year's highest-demand day: without LEO its busiest phase reaches 112% of its rating and is over it for 3¼ hours; with LEO it never goes above 68%. Forecast, plan (a forecast peak day, so plain peak shave, charging held below 90% of the rating), smart-plug shift to midday, DR offers, settlement next morning |
| **Announced load shedding** | DISCOM notice at 14:00 → Pre-outage (batteries charged up, every home texted) → cut 19:40–21:10 → backup for 6 critical premises, and the batteries run the LV network: the other 174 homes held to 150 W each by their smart meters for the whole cut (blocked while BESCOM holds a line clearance) → staggered restoration |
| **Unplanned outage** | Upstream fault at 19:40 with no warning: detection from sensors, backup for the 6 critical premises from the charge left after the evening peak; what remains is shared as essential power (about 100 W per home on one phase, under 20 W on another, none on the third) |
| **Sunny surplus day, 11 Feb** — with and without LEO | The year's biggest rooftop export: batteries store it at midday (solar homes paid Rs 2/kWh) and give it back in the evening. The reverse flow through the DT at midday falls from 121% of the rating to 105%: still over it on the worst phase |
| **Ordinary day on IEX prices, 12 Nov** — with and without LEO | The final design's price-aware plan: charge in the cheapest hours, discharge in the dearest; evening 82% -> 46% of rating |
| **Night-charging day, 13 Jan** — with and without LEO | A winter day whose coming night is cheaper than the next midday: the batteries buy part of their charge at night; evening 82% -> 43% |
| *history* (not a replay) | The 30 days of busbar CT readings and BESCOM bills before the peak day: input to the energy audit and the phase-imbalance escalation, whose cards appear on the peak day |

The recorded world (`scenario.yaml`) is round 7's overloaded peri-urban DT (`eval/scenarios_r7/r7_peri100_L120`: 100 kVA, 180 homes, hidden load at BESCOM's 12.79% loss ceiling) with 25% rooftop solar, so the recording can show solar payments. Every scenario below is recorded on it. The earlier, uncalibrated demo world is `scenario_demo_v1.yaml`.

### Operator console (`/operator`)

| Screen | What it does |
|---|---|
| **Map** | deck.gl map over real satellite imagery: feeder lines coloured by voltage, icons for the transformer, per-phase batteries (filled to live charge), sensors and critical premises. Replay any recording on a timeline; compare with and without LEO; one plain-language situation banner using only values at the current moment |
| **What LEO predicted** | Forecast vs actual transformer loading; one card per predicted event with when, why, LEO's response and the outcome |
| **What LEO did, and why** | Time-ordered action log, each entry with its reason; click to jump the replay |
| **Plan review** | The 23:30 decision: per-phase charts (forecast band, load after plan, battery in/out, rating), expected outcome table, demand response in the plan; **approve, reject with a reason, or withdraw**, with a decision history |
| **Live** | Battery charge and far-end voltage per phase through the day; the outage card (grid lost, premises on backup, homes on essential supply); any departures from the plan, grouped into episodes with their reasons |
| **DR events** | Automated pump/AC programmes and SMS offers: messaged, accepted, held back, verified saving |
| **Settlement** | Daily payouts by stream with the share of claims funded, grouped by household |
| **Members** | Household registry with phase, solar, business and critical-premise filters |

### DISCOM dashboard (`/discom`) and household app (Android)

| App | What it does |
|---|---|
| **DISCOM — Overview** | Transformer loading through the day with and without LEO, hours over the rating, ageing (equivalent hours, hot-spot peak) and the day-ahead forecast |
| **DISCOM — Action queue** | What LEO can't fix locally, as recommendations with window, phase, evidence and JSON: tap-change raise, review inverter settings, outage scope, rebalance a recurring phase imbalance, and the **energy audit** (energy the busbar CTs measured into the neighbourhood against what BESCOM billed its homes; above 15% unaccounted, an "inspect for losses or theft" card). open → acknowledged → dispatched → resolved |
| **DISCOM — Reliability** | Each outage: how it was detected, duration, critical premises kept on backup and minutes served, homes on essential supply, restoration order; announcing a planned cut; **line clearance** (while held, LEO will not island the network) |
| **DISCOM — Flexibility (DFPO)** | Verified reduction at the transformer per event and from automated load shifting, measured against the holdout; CSV download |
| **Household app** (`mobile/`, Android, English / ಕನ್ನಡ) | Power status and tonight's forecast for the home's street; offers to accept or opt out of; wallet with "why this amount"; day-late usage clearly labelled; backup status in a cut; community battery and payouts; per-purpose consent. Follows the replay clock |
| **SMS / IVR** | Offers and alerts through a mock SMS service (IVR designed, not built) so households without smartphones aren't excluded |

### Fault tolerance (`docs/fault_tolerance.md`)

Control never waits for the cloud, the internet, the database or the radio: the gateway keeps its plan and registry on disk, writes every record to its own disk first and delivers it later, in order and in effect exactly once. If the gateway goes quiet, the inverters' watchdog idles them and the operator console raises an alarm.

| Fault | What happens |
|---|---|
| Cloud, database or internet down | Control continues; records queue on the gateway and drain when it is back |
| Gateway killed | Resumes from its checkpoint |
| Gateway disk corrupt, full or failing | The readable part is salvaged; writes fall back to bounded memory |
| Inverters or meters unreachable, MQTT broker restart | Ticks still acknowledged, no readings invented; the gateway reconnects |
| Radio sensors dead in a grid failure | The inverters' wired grid-present signal confirms the outage |
| Planned cut posted while the gateway is offline | Pulled when it reconnects, and acknowledged |
| Plan withdrawn by the operator | Batteries to 0 kW within ~5 s |
| Junk or flooding messages, clock stepping back, late reports | Rejected, or handled (newest wins) |
| DISCOM webhook down | Retried for up to 72 h |

`tests/chaos/chaos.py` injects each of these into the running stack: 17 scenarios, 70 checks, all passing. Not yet covered: database backups, authentication on the endpoints and MQTT, detecting a silently wrong sensor or a stuck inverter.

### Technology stack

| Layer | Technology |
|---|---|
| Simulation | Python: numpy, pandas, pandapower (3-phase power flow), pvlib, osmnx, Open-Meteo weather history |
| Forecasting | LightGBM quantile models; pvlib with clear-sky calibration |
| Planning | Water-filling peak-shave planner; cvxpy/OSQP reference-trajectory planner |
| Demand response | Disjoint LinUCB contextual bandit; hidden behavioural personas in the simulator |
| Field interfaces | Mosquitto MQTT; pymodbus TCP/RTU mock batteries and meters; mock SMS; mock India Energy Stack |
| Data and APIs | PostgreSQL 16; FastAPI + asyncpg |
| Web | Next.js 15 (App Router), React 19, Tailwind CSS 4, deck.gl 9, IBM Plex Sans |
| Packaging | Docker Compose |

---

## Results

Full tables: [`docs/results_r7.md`](docs/results_r7.md). Earlier rounds (`docs/results_r2.md`–`r6.md`) are history: their worlds and numbers are superseded.

### Evaluation method

- **World:** the real Hoskote (Bengaluru Rural) street grid and building footprints from OpenStreetMap; BESCOM's standard DT ratings (63, 100, 250 kVA) with the number of homes set so the year's peak with no LEO is ~100% or ~120% (and ~140%) of rating; bottom-up appliance loads every 15 minutes calibrated to CLASP 2024, Prayas and BESCOM/KERC figures; hidden load at Hoskote's 12.79% loss; one real year of Open-Meteo weather; outages at rates typical for rural feeders plus summer load-shedding cuts.
- **Protocol:** one week in every month (84 days across summer, monsoon and winter) under each configuration, scaled to a year. Every configuration sees the **same world, weather, outages and households**, so differences come from LEO's decisions alone. The sweep runs the gateway's own controller code; forecasts are retrained in folds with the evaluated weeks held out.
- **Money:** every simulated day is priced at real IEX day-ahead prices (`eval/iex_prices.py`); costs from `economics.yaml`.

### Final design by DT (per DT per year; base case = with islanding)

| DT | Homes | Worst 15 min of year, no LEO → LEO | Overload kVAh/yr | Evening peak mean, kW | Operator IRR (with / without islanding) | BESCOM keeps, 10-yr NPV (with / without) |
|---|---:|---|---|---|---|---|
| Rural 63 kVA, 1.5× battery | 135 | 102 → 98% | ~0 | 50.8 → 33.8 | 15.2% / 17.8% | ₹2.41 L / ₹4.25 L |
| Rural 63 kVA, overloaded, 1.5× | 132 | 129 → 109% | 1,820 → 77 | 50.8 → 32.0 | 10.2% / 12.7% | −₹1.34 L / ₹0.50 L |
| Peri-urban 100 kVA | 150 | 93 → 93% | 0 | 60.8 → 42.3 | 15.4% / 18.2% | ₹2.68 L / ₹4.76 L |
| **Peri-urban 100 kVA, overloaded (demo)** | 180 | 116 → 112% | 331 → 107 | 70.3 → 54.0 | 13.4% / 16.4% | ₹1.10 L / ₹3.31 L |
| Urban 250 kVA | 309 | 97 → 95% | 0 | 153 → 95 | 16.3% / 18.1% | ₹8.69 L / ₹12.04 L |
| Urban 250 kVA, overloaded | 396 | 117 → 115% | 1,362 → 794 | 175 → 122 | 13.5% / 15.7% | ₹2.97 L / ₹7.19 L |
| Peri-urban 100 kVA at 148% | 230 | 148 → 135% | 11,162 → 6,753 | | 2.2% / 5.8% | negative |
| Rural 25 kVA | 40 | | | | negative | |

Other results (base case):

| Result | Value |
|---|---|
| Essential power (150 W) for ordinary homes | ~58–63 of ~73.5 outage hours a year per home (~80–85%); none without LEO |
| Critical premises kept on backup | ~89–92% of their outage hours (islanding shares the battery with homes); 100% without islanding |
| Verified evening reduction (flexibility) | ~30 kW per 100 kVA DT (~82 kW on 250 kVA) |
| Evening energy moved by the battery | ~40–44 MWh/yr per 63–100 kVA DT, ~110 MWh per 250 kVA |
| BESCOM power purchase avoided | ₹2.6 L (rural 63), ₹2.7 L (peri 100), ₹7.1 L (urban 250) a year: 21–24% of the DT's purchase |
| Rooftop solar stored locally | 1.5–8.5 MWh/yr per DT (25% rooftop solar on the overloaded worlds, BESCOM's actual ~0.5–1% elsewhere) |

**What LEO does not do:**
- **Transformer failures:** with hidden load at 12.8%, DTs at their rating barely age thermally (~0.04%/yr with or without LEO); BESCOM's ~7% failures are mostly lightning, faults and insulation, which LEO does not change. No failure reduction is claimed.
- **Losses:** network losses rise ~4–5% with LEO (charging and discharging adds current). No loss saving is claimed.
- **Long-line undervoltage:** on the overloaded demo DT LEO cuts low-voltage customer-hours only ~3%; that is escalated to BESCOM. (On the overloaded rural DT it halves them.)
- **Very overloaded DTs:** above ~140% of rating the DT needs augmentation; LEO alone does not pay there. On the urban 157% DT LEO made the worst moment worse (157 → 164%, not investigated).
- **Outages:** LEO cannot prevent faults or load shedding; homes get essential power, not full supply, and only on fully smart-metered DTs.
- **Simulation, not field:** forecast error (~7.6% of load) is optimistic because model and truth come from the same generator; household response is calibrated to the Tata Power-DDL and IGC pilots, not observed. Field validation is the first step of the roadmap.

---

## Unit economics

Every price is from a tariff order, market data, a regulator, a DISCOM report or a listing, or flagged as an assumption, in one file ([`economics.yaml`](economics.yaml)); physical quantities come from the simulation. Settings: 10-year battery life, maintenance 2% + insurance 0.5% of capex a year, DFPO ₹2,000/kW-yr, KERC benefit escalation 5%/yr, contract not indexed.

### Capital and operating cost (100 kVA DT, 180 homes, with islanding)

| Capital item | ₹ |
|---|---:|
| Second-life LFP battery packs, 3 × 60 kWh at ₹5,000/kWh (assumption) | 9,00,000 |
| Hybrid inverter (Deye 50 kW class) | 4,76,060 |
| Sensors, busbar CTs, LoRa concentrator, edge gateway with UPS | 59,500 |
| Islanding changeover (Socomec ATyS R 4P, 160 A) | 74,640 |
| Smart plugs for the solar shift (free to homes) | 23,100 |
| Backup circuit to critical premises | 20,000 |
| Installation and commissioning (12%) | 1,86,396 |
| Aggregator registration (share) | 10,295 |
| **Total** | **₹17.50 L** (₹16.66 L without islanding) |

Rural 63 kVA with the 1.5× battery: ₹16.79 L; urban 250 kVA: ₹44.02 L. Operating cost about ₹49,000 a year per 100 kVA DT (maintenance, insurance, SMS, cloud ₹5,000/month shared by ~20 DTs).

### The contract and the operator (peri-urban 100 kVA, 150 homes, with islanding)

BESCOM pays a two-part contract under the KERC DF/DSM Regulations 2026 (aggregator, reg. 3.4(e)): ₹2,000 per verified kW a year plus a fee per verified evening kWh.

| Line | ₹ per year |
|---|---:|
| Capacity payment (30.2 verified kW) | 60,428 |
| Evening energy fee (43,472 kWh at ₹6.87, the fee giving the operator 12%) | 2,98,845 |
| Backup fees from critical premises (₹12/kWh + ₹150/month) | 11,757 |
| **Revenue** | **3,71,030** |
| Paid to households (solar homes ₹2/kWh stored, DR offers) | −3,040 |
| Operating cost | −48,984 |
| **Net cash** | **3,19,007** (payback ~5.5 years) |

### BESCOM (same DT, operator at 12%)

| Line | ₹ per year |
|---|---:|
| Power purchase avoided (each hour at that day's IEX price) | 2,72,348 |
| DFPO shortfall penalty avoided | 60,428 |
| **Gross saving** | **3,32,776** |
| Paid to the operator | −3,59,273 |
| **Year-1 net** | **−26,526** |
| **10-year NPV** (savings escalate 5%/yr per KERC; fee flat) | **+₹2.68 L** |

BESCOM roughly breaks even in year one; its gain comes from its savings growing 5% a year against a flat fee (with the fee also indexed at 5%, its share largely disappears). The most BESCOM can pay is ₹7.88 per evening kWh; the operator needs ₹6.87 for 12%: the **deal zone** is ₹6.87–7.88. Under the KERC regulations BESCOM recovers programme costs through its tariff if the programme passes the Total Resource Cost test.

### Why a 12–14% target

12% is our estimate of the blended cost of capital (not a regulator's figure): the regulators' 70:30 debt-equity norm, debt at 10.5–11.5% (SBI MCLR + 200 bp per the CERC RE Tariff Regulations 2024; MCLR assumed) and equity at their 14%, about 0.7 × 11% + 0.3 × 14% ≈ 12%. At 12% the equity return is only ~13–16% pre-tax, below the regulated return (`docs/results_r5.md` I.5), so 14% is the defensible hurdle: at 14% project IRR the equity return is about 18–21% pre-tax, matching the regulated 14% (KERC, CERC RE) to 15.5% (CERC Tariff Regulations 2024) post-tax return grossed up for 25.17% corporate tax. Indian C&I solar reports 12–18% equity returns.

### What households get

Upfront cost ₹0, bills unchanged, no penalties. Solar homes are paid ₹2 per rooftop kWh the battery stores (on top of net metering); SMS-offer participants are paid per verified cut; smart-plug homes get the plug free. Money to households is small in the model (₹20–50 per home a year on average); the main benefit is **essential power in outages** on smart-metered DTs, and critical premises on backup at ₹12/kWh against ₹25–30 for diesel.

### At scale (1,000 peri-urban 100 kVA DTs, base case)

| Per DT per year | Per 1,000 DTs |
|---|---|
| ₹17.5 L capital | ₹175 Cr |
| ₹2.7 L power purchase avoided | ₹27 Cr a year |
| ~30 kW verified flexibility | ~30 MW, about three-quarters of BESCOM's FY27 obligation (~41 MW) |
| ~43 MWh evening demand moved to midday | ~43 GWh a year |
| 150 W essential power in cuts for ~150 homes | ~1.5 lakh homes (on smart-metered DTs) |

---

## Ownership and operations

- **Operator:** a cooperative / NGO aggregator runs a cluster of ~20 DTs (one O&M section or gram panchayat). Site visits and repairs sit inside the maintenance budget (2% of capex a year); there is no separate technician salary in the model.
- **Daily work:** about 10 minutes per DT to review and approve tomorrow's plan; follow up DISCOM recommendations; answer household queries.
- **Maintenance:** monthly BMS health review; battery packs over a 10-year life; every component fails safe (inverters idle on the gateway watchdog, households revert to manual, the gateway runs its approved plan offline; see Fault tolerance).
- **Legal basis:** KERC DF/DSM Regulations 2026 for the aggregator role; Electricity Act Sections 13/14 for the backup circuit; islanding behind an interlocked, padlockable changeover needs a BESCOM pilot / microgrid agreement and the line-clear lockout (CEA DG connectivity regulations forbid only unintended islands); DPDP Act consent; TRAI DLT for SMS.
- **Governance:** the household revenue share, backup fee and offer levels are set by members each year; the ledger is open to members; payouts can never exceed realised revenue.

---

## What makes it different

| | |
|---|---|
| **Built around day-late data** | Plans a day ahead from forecasts and checks the plan live only against six cheap sensors and the batteries' own CTs — engineered for India's AMISP reality |
| **Per-phase everything** | Three single-phase second-life blocks, per-phase forecasts and safe limits — matched to unbalanced Indian LV networks |
| **The approved plan is what runs** | The gateway follows the operator's approved plan, deviating only by bounded, logged steps; the battery can't run empty before the peak |
| **DR designed for the DFPO** | Buys kW where the regulation values it: automated devices for reliable kW, daily pump shifting for energy, a bandit that pays only where it buys a real cut |
| **A deal, not a subsidy** | A two-part contract derived from the DISCOM's own avoided costs, with a computed deal zone to negotiate in |
| **Researched from primary sources** | BESCOM's energy audit and transformer data, KERC tariff orders and DF/DSM regulations, CEA guidelines, real IEX prices; every figure labelled by how it was checked in `docs/sources.md` |
| **Built to keep running** | Control never waits for the cloud; 17 fault scenarios (70 checks) injected into the running stack pass |
| **Honest settlement** | Payouts sized from realised revenue, random holdouts for causal verification, no blockchain, no penalties |
| **Explainability as a feature** | Every predicted event has reasons, every action has a why, every outcome is compared with the forecast |
| **Advisory to the DISCOM** | Commands only operator-owned assets; the DISCOM keeps full control of its network |

---

## Running it locally

### Requirements

- Docker with Docker Compose
- Python 3.12 (to build the simulated world and record the scenarios)
- Ports 3000 (web), 8030 (API), 5433 (Postgres), 1883 (MQTT), 5020–5021, 8010–8012, 8020 free

### 1. Start the stack

```bash
docker compose up -d --build
```

This starts Postgres (schema from `contracts/ddl.sql`), the MQTT broker, mock field devices (Modbus batteries and meters, SMS, India Energy Stack), the clock, the edge gateway, the cloud API and the web app.

### 2. Build the world and record the scenarios

The consoles replay recorded runs, so a fresh database needs them generated once:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export POSTGRES_PORT=5433
python -m world.build                         # neighbourhood, households, sensors, batteries → Postgres
python -m sim.loop                            # records every scenario (peak day, outages, sunny, price, night charging) and the CT history (needs the stack up)
# python -m sim.loop --offline                # also records "offline": the peak day with the gateway's cloud link cut mid-peak
python -m cloud.settlement.run_settlement     # next-morning settlement for the peak day
python -m cloud.recommendations               # DISCOM recommendations
```

Unit tests (controller, ingest validation, inverter mock):

```bash
pip install pytest && PYTHONPATH=. pytest tests
```

### 3. Open the consoles

Go to <http://localhost:3000> and sign in with a prototype login:

| Role | Username / password | Lands on |
|---|---|---|
| Operator | `operator` / `operator` | `/operator` — map, plan review, live, DR, settlement, members |
| DISCOM | `discom` / `discom` | `/discom` — overview, action queue, reliability, flexibility |

### 4. (Optional) Re-run the year-long evaluation

```bash
python -m eval.sweep --sweep-id year          # 84 days × every configuration
python -m eval.economics --sweep-id year      # prices the sweep with economics.yaml
```

---

## Repository layout

```
.
├── world/          Simulated neighbourhood: OSM feeder, households, PV, weather, outages, IRT library
├── sim/            Closed-loop simulated world (loop.py) and its device side (field.py), stepped with the gateway
├── gateway/        Edge gateway service (MQTT/Modbus): day-ahead forecast and plan, plan execution, outage handling and islanding, durable outbox
├── cloud/          FastAPI API, DR engine (LinUCB), settlement, recommendations, explainability
├── mocks/          Mock field devices: Modbus batteries and meters, SMS service, India Energy Stack
├── contracts/      Database schema (ddl.sql), Modbus register map, MQTT topics, JSON schemas
├── eval/           Year-sampled sweep, reliability metrics and unit economics
├── tests/          pytest unit tests
├── web/            Next.js app: operator console, DISCOM dashboard
├── docs/
│   ├── diagrams/   Architecture and results figures (Mermaid sources, SVG, PNG)
│   └── writeup/    Submission document source and PDF
├── scenario.yaml   Simulation scenario (neighbourhood, adoption, DR, outages)
├── economics.yaml  Every price and cost, each tagged with its source
└── docker-compose.yml
```

---

## Prototype vs real deployment

| Area | In this prototype | In a real deployment |
|---|---|---|
| Household meter data | Synthetic, released on the AMISP SLA schedule by a mock endpoint | MDMS export or India Energy Stack, with consent |
| Voltage sensors | Simulated from power-flow voltages with noise and dropouts | LoRa loggers hosted with consent |
| Storage | Battery models behind a Modbus server | Second-life packs, BMS and hybrid inverters over Modbus TCP |
| Backup circuit | Simulated premise meters | Cable, changeover and dual-source meters; legal basis secured |
| Network topology | Generated from OpenStreetMap streets | DISCOM GIS / consumer indexing |
| Household behaviour | Hidden personas calibrated to Indian pilots | Real households |
| Smart devices | Modelled pump shift and AC cycling | Commercial smart plugs and IR blasters via their APIs |
| SMS / IVR | Mock service | DLT-registered provider; IVR in Kannada, Hindi, English |
| Payouts | Ledger only | UPI |
| Logins | Stub users per role | Managed authentication with the same roles |
| Gateway | Docker Compose on a laptop | Raspberry Pi-class device on UPS at the battery site |

**Simplifications to be aware of:** the neighbourhood is synthetic (real streets and weather, generated households); forecasts are scored on synthetic data, so field accuracy will be lower; DR responses come from calibrated personas; annual figures scale one week per month.

---

## Roadmap and future scope

LEO targets ordinary and moderately overloaded (up to ~120%) 63–250 kVA DTs. DTs above ~140% need augmentation; LEO flags them to BESCOM.

| Phase | Timing | Scope | Exit criteria |
|---|---|---|---|
| 0 — Prototype | Done | Full system on a simulated world; year-sampled evaluation on BESCOM's standard ratings; unit economics; fault-injection suite | This repository |
| 1 — Shadow pilot | Months 0–6 | One overloaded peri-urban or rural BESCOM DT (63–100 kVA); sensors and edge gateway; consented meter data; LEO forecasts and recommends only | Forecast accuracy on real data; BESCOM acting on recommendations |
| 2 — Active pilot | Months 6–15 | Second-life blocks, backup circuit, smart plugs; DR April–September; holdout verification. Islanding only if the DT is fully smart-metered, BESCOM's head-end can push the 150 W limit as a group, and a microgrid pilot agreement with the line-clear lockout is signed. Authentication and database backups before go-live | Verified kW and evening kWh; critical-premise availability; payouts settled |
| 3 — Cluster | Months 15–30 | ~20 DTs under one cooperative; two-part contract with BESCOM | Operator cash-positive; savings verified by an empanelled agency |
| 4 — Scale | Year 3+ | More clusters and DISCOMs with DF obligations; islanding as smart meters arrive; OpenADR; CIM export | DFPO portfolio share; replication playbook |

**Next:** real DT data and forecast re-validation; field-validated DR enrolment and response; a contract negotiated inside the deal zone; the convex reference-trajectory planner as default; detecting a silently wrong sensor or a stuck inverter; DR events received over OpenADR; recommendations exported as IEC 61968/61970 CIM messages for the DISCOM's ADMS/OMS; federated forecasting across DTs.

---

<sub>All results are from a simulated world calibrated to public data and Indian pilots. Sources for every figure and price: [`docs/sources.md`](docs/sources.md) and [`economics.yaml`](economics.yaml).</sub>
