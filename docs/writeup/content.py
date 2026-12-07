"""Section text for the LEO submission. sections(ctx) returns [(title, html)]; the first entry is the cover.

Every number is the final design (round 7: r7_fix + islanding) as published in README.md and
docs/results_r7.md; every external figure is cited, and docs/sources.md records how each was checked.
Change a number here only together with the README."""


def sections(c):
    cite, fig, table = c["cite"], c["fig"], c["table"]
    out = []

    # ------------------------------------------------------------------ cover
    out.append(("", """
<div class='cover'>
  <h0>LEO</h0>
  <div class='sub'>Local Energy Orchestrator: shared batteries, smart load shifting and islanding that keep power
  dependable on India's stressed distribution transformers, paid for by the DISCOM's own avoided costs</div>
  <div class='meta'>
    Yuva Yodha Energy Tech Hackathon · Challenge: <b>Grid Reliability: Renewable Intermittency</b><br/>
    Detailed documentation: problem, solution, architecture, prototype, measured results, ownership and unit economics<br/>
    Target: ordinary and moderately overloaded 63–250 kVA distribution transformers in BESCOM's area (Karnataka)<br/>
    <b>Team: Siddharth Kini · Priyanshu Tiwari</b><br/>
    December 2026
  </div>
  <h2 style='margin-top:26pt'>Contents</h2>
  {{TOC}}
  <div class='callout' style='margin-top:14pt'><b>On sources.</b> Most of the evidence in this document comes from primary documents
  we opened and read: BESCOM's own transformer data and statutory energy audit, KERC tariff orders and regulations, CERC
  regulations, CEA guidelines, Ministry of Power orders and a full year of IEX market exports. The few secondary sources
  (analyst summaries, press reports, equipment listings) are marked <span class='verify'>Secondary</span> in the reference list.
  Our own assumptions are labelled as such where they appear.</div>
  <p class='small'>High-resolution copies of every figure (PNG and SVG), named by figure number, are in the same folder as this PDF.</p>
</div>"""))

    # ------------------------------------------------------- 1 Executive summary
    out.append(("Executive summary", f"""
<p>Rooftop solar and the evening peak meet at the distribution transformer (DT). On India's power exchange, evening
power from April to October 2026 cost ₹8.1–9.9/kWh against ₹1.4–2.7 at midday, with 25–59% of hours each month at
the ₹10 cap{cite('iex')}. BESCOM lost 38,062 of its 562,189 DTs in FY2025-26 (6.77%), and rural divisions fared worst
(7.63% against Bangalore Urban's 2.42%){cite('bescom_dt')}. KERC now requires DISCOMs to procure demand flexibility:
0.5% of peak in FY27, rising to 2.0% in FY30, with an incentive or penalty of ₹2,000 per kW{cite('kerc_dfdsm')}.</p>

<p><b>LEO</b> is a coordination layer at one DT, run by a local cooperative or NGO registered as a demand-flexibility
aggregator. Each 100 kVA DT gets three 60 kWh second-life battery blocks (one per phase) on a 50 kW-class hybrid
inverter, six low-cost sensors, smart plugs that move pumps, washers and EV charging into the midday solar window, and
a backup circuit to six critical premises. On fully smart-metered DTs, an interlocked changeover also lets the batteries
run the whole LV network in a power cut, with every home held to 150 W. LEO plans a day ahead, because household meter
data arrives a day late. The operator approves the plan; the edge gateway follows it and steps off it only by bounded,
logged amounts. LEO commands only the operator's own assets: everything on BESCOM's network is a recommendation.</p>

<div class='kpis'>
 <div class='kpi'><div class='v'>112% → 68%</div><div class='l'>busiest phase of an overloaded 100 kVA DT on the year's peak day (over its rating for 3¼ h without LEO)</div></div>
 <div class='kpi'><div class='v'>−30%</div><div class='l'>evening peak of an ordinary 100 kVA DT: 60.8 → 42.3 kW on average; ~30 kW verified flexibility</div></div>
 <div class='kpi'><div class='v'>~80–85%</div><div class='l'>of outage hours with 150 W essential power for every home (none today); critical premises ~89–92%</div></div>
 <div class='kpi'><div class='v'>−21 to −24%</div><div class='l'>of the DT's power purchase cost for BESCOM: ₹2.6–7.1 lakh a year per DT</div></div>
 <div class='kpi'><div class='v'>13.4–16.3%</div><div class='l'>operator project IRR across five DT types (15.7–18.2% without islanding); target 12–14%</div></div>
 <div class='kpi'><div class='v'>₹0</div><div class='l'>paid by households; BESCOM keeps ₹1.1–8.7 lakh per DT over 10 years after paying the operator</div></div>
</div>

<p>The economics rest on a two-part contract under the KERC regulations: ₹2,000 per verified kW a year plus a fee per
verified evening kWh. On a peri-urban 100 kVA DT the operator needs ₹6.87/kWh to earn 12%, and BESCOM can pay up to
₹7.88 and still gain: a deal zone both sides can negotiate in. We built the whole system as a running prototype (edge
gateway, operator cloud, DISCOM dashboard, Android household app) and evaluated it over a simulated year on a real
Hoskote street grid, priced at real IEX prices. We also state plainly what LEO does not do (Section 8.3).</p>
"""))

    # ------------------------------------------------------- 2 Problem
    out.append(("The problem, from primary sources", f"""
<p>The challenge asks for affordable, neighbourhood-scale tools that make clean power dependable{cite('brief')}. In
BESCOM's area the DT is where that fails. Every fact below comes from a primary document.</p>
""" + table(["Fact", "Evidence"], [
        ["<b>Solar has made evening power expensive, and the evening is the peak.</b>",
         f"IEX day-ahead prices, April–October 2026: ₹8.1–9.9/kWh from 18:00 to 23:00 against ₹1.4–2.7 at midday; 25–59% of hours each month at the ₹10 cap{cite('iex')}. "
         f"Karnataka's system peak falls in March–April in the early evening, as solar drops off{cite('dte')}. The Renewable Consumption Obligation rises from 35.95% (FY27) to 43.33% (FY30){cite('mop_rco')}."],
        ["<b>Transformers fail often, rural ones most.</b>",
         f"38,062 of 562,189 BESCOM DTs failed in FY2025-26 (6.77%; 6.8–8.1% every year since 2019-20). Rural divisions 7.63%, Bangalore Urban 2.42%{cite('bescom_dt')}. "
         f"BESCOM keeps 7,560 spare DTs to replace failures within 24 hours{cite('kerc_to23')}. Overloading and unauthorised pump sets are named causes{cite('bescom_dt', 'cea_dt')}; CEA's national target is below 2%{cite('cea_dt')}."],
        ["<b>BESCOM cannot see below the feeder.</b>",
         f"“Around 50% of DTCs are metered, in which only 40% of them are audited”{cite('kerc_to23')}. Hoskote division loses 12.79% of its energy against BESCOM's 9.28%{cite('bescom_audit')}. "
         "Smart-meter data reaches the DISCOM a day late, so nothing at the DT can be steered from it in real time."],
        ["<b>Flexibility is now an obligation.</b>",
         f"KERC DF/DSM Regulations 2026: 0.5% of the previous year's peak in FY27 rising to 2.0% in FY30, about 41 MW to 166 MW for BESCOM; ₹0.20 Cr per MW over or under (₹2,000/kW); aggregators may deliver it; costs are recoverable through tariff if the programme passes the Total Resource Cost test{cite('kerc_dfdsm')}. "
         f"The amount copies Maharashtra's 2024 regulations{cite('merc')}."],
    ], "The problem in four facts.") + f"""
<p>BESCOM therefore needs <b>verifiable, local kW and evening energy</b>, and the stressed DTs on its rural and peri-urban
feeders are where they are worth most. Feeder-level systems (SCADA, ADMS) stop at the 11 kV breaker. Household smart
meters, where they exist, report a day late. Nothing coordinates the 150–180 homes, the rooftop solar and the flexible loads on one
transformer. That gap is where LEO sits.</p>

<h2>How LEO meets the challenge</h2>
""" + table(["The challenge asks for", "What LEO provides"], [
        ["Forecasting", "Per-phase P10/P50/P90 load and rooftop-solar forecasts a day ahead (LightGBM quantile + pvlib), built for day-late meter data"],
        ["Smart load management", "Shared per-phase batteries that charge in the cheapest hours and discharge over the evening peak, never charging above 90% of a phase's rating"],
        ["Demand response", "Smart plugs moving pumps, washers and EV charging to midday solar; SMS offers on stressed evenings, priced by a contextual bandit"],
        ["Dependable power", "Backup circuit for critical premises; islanding with 150 W essential power per home in cuts"],
        ["Affordable and scalable", "₹17.5 lakh per 100 kVA DT, paid back from BESCOM's avoided costs; households pay nothing"],
    ], cls="")))

    # ------------------------------------------------------- 3 Solution
    out.append(("The solution: what is installed and who runs it", f"""
<p>LEO is the coordination layer between BESCOM's feeder-level systems and the households on one DT.</p>
""" + table(["Component", "Detail"], [
        ["<b>6 low-cost sensors</b> (LoRaWAN)", "Voltage and outage sensors at the DT busbar (one per phase, with a current transformer) and at the far end of each phase"],
        ["<b>3 shared storage blocks</b>", "Per 100 kVA: three 60 kWh second-life LFP packs with BMS, one per phase, on one 50 kW-class hybrid inverter (15 kW per phase, 100% unbalanced output), with a grid port and a backup port. Per-phase because Indian LV networks are unbalanced. Rural 63 kVA DTs take 1.5× the battery"],
        ["<b>Islanding changeover</b>", "Motorised, interlocked 4-pole LV changeover at the DT: in a cut the batteries run the LV network while each home's smart meter holds it to 150 W. Only on fully smart-metered DTs"],
        ["<b>Backup circuit</b>", "A separate LV cable from the backup ports to six registered critical premises (clinic, borewell pump, tuition centre, shops), each with a current-limited dual-source meter"],
        ["<b>Smart plugs</b>", "16 A plugs (~₹1,050, free to homes) moving enrolled pumps, washers and EV charging into the midday solar slot"],
        ["<b>Edge gateway</b>", "Raspberry Pi-class device on UPS: planning, control and outage response continue if the internet drops"],
        ["<b>Operator cloud</b>", "Forecast training, DR engine, settlement, recommendations, operator console, DISCOM dashboard, household app"],
    ], "What is installed at one DT.") + table(
        ["Actor", "Owns", "Controls", "Relationship"], [
        ["<b>DISCOM</b> (BESCOM)", "LV network, DT, meters, meter data", "Switching, taps, crews, restoration, line clearance", "Buys verified flexibility under its DFPO; receives recommendations"],
        ["<b>Operator</b> (cooperative / NGO)", "Sensors, batteries, changeover, backup circuit, plugs, LEO", "Only its own assets and messages", "Earns the two-part contract; pays households"],
        ["<b>Households</b> (~150–180 per 100 kVA)", "Appliances, consent", "Whether to respond or override", "Paid for stored solar and DR; essential power in cuts; pay nothing, risk nothing"],
        ["<b>Critical premises</b> (6)", "Their loads", "—", "Backup subscription ₹150/month + ₹12/kWh"],
    ], "Roles. LEO commands only operator-owned assets; everything on the DISCOM network is a recommendation.") + fig("01_system_context.png",
        "System context. LEO commands only what lies inside the operator boundary; BESCOM switches its own network and pushes the 150 W limit to its own smart meters.", land=True)))

    # ------------------------------------------------------- 4 How it works
    out.append(("How it works", f"""
<p>Household data reaches LEO a day late, so LEO plans a day ahead. On the day, the edge gateway follows the approved plan and
checks it against its own sensors, departing from it only when the plan is no longer sound.</p>
""" + table(["When", "Step", "What happens"], [
        ["D-1 19:30", "<b>Forecast</b>", f"Per-phase P10/P50/P90 net load for 96 intervals from weather, calendar and day-late meter history (LightGBM quantile{cite('lightgbm')}; pvlib for rooftop solar{cite('pvlib')})"],
        ["D-1 19:30", "<b>Model the network</b>", f"Unbalanced three-phase power flow{cite('pandapower')} on the forecast: which bus, which hour, how far out of limits; a safe charge/discharge limit per battery"],
        ["D-1 19:30", "<b>Plan storage and DR</b>", f"Charge each block in the cheapest hours (midday solar, or night when midday can't take it) at IEX prices{cite('iex')}, holding charging below 90% of the rating; spread its energy over the evening peak; schedule smart plugs into the solar slot; SMS offers on stressed evenings"],
        ["D-1 23:30", "<b>Operator approves</b>", "In the console, where every action carries its reason. Nothing runs until approved"],
        ["Day D, every 15 min", "<b>Follow the plan</b>", "Run the approved schedule. Only if load is more than 20% (or 4 kW) off forecast, or the charge no longer fits the rest of the plan, move each setpoint a bounded step (at most half the block's power), logging why. Safety rules (voltage, outage reserve, pack limits) override"],
        ["Day D", "<b>Escalate</b>", "What LEO can't fix locally (long-line undervoltage, recurring phase imbalance, unaccounted energy) becomes a structured recommendation to BESCOM"],
        ["D+1", "<b>Settle</b>", f"When meter data arrives: IPMVP Option C baselines{cite('ipmvp')} and a 10% random holdout verify the reduction; payouts sized from realised revenue"],
    ], "The daily cycle.") + """
<h2>Key techniques</h2>
""" + table(["Area", "Approach", "Why"], [
        ["Forecasting", "LightGBM quantile model on latency-respecting features; pvlib with clear-sky calibration for unmetered rooftop PV", "Held-out evening-peak error 1.9% (MAPE); actual load above P90 only 5.1% of the time"],
        ["Battery plan", f"IEX-price-aware water-filling on ordinary days, plain peak shave on forecast peak days; a convex reference-trajectory planner after Huang et al.{cite('huang')} is implemented as the upgrade path", "Energy goes to the highest-load, dearest intervals; the battery never empties before the peak"],
        ["Live policy", "Hybrid: follow the approved plan; bounded, logged deviation only when the plan is no longer sound", "What the operator approved is what runs"],
        ["Demand response", f"Daily smart-plug shift; SMS offers at ₹0/25/50/100 chosen by a disjoint LinUCB contextual bandit{cite('li_linucb')}. AC cycling is implemented but off: on these DTs it is not a useful lever", "Reliable kW where the regulation values it; money only where it buys a real cut"],
        ["Outages", f"Fault classification from the sensor pattern, confirmed by the inverters' wired grid signal; inverters anti-island{cite('iec62116')} except through the interlocked changeover; priority backup (health › water › livelihood); staggered re-transfer", "Essential power without risk to line crews; no cold-load surge"],
    ], "Techniques.") + fig("06a_sequence_day_ahead.png", "The peak day as a sequence: plan on D-1, approval at 23:30, the day itself under the follow-the-plan policy, settlement on D+1.", land=True) + "<div class='pair'>" + fig(
        "08_decision_pipeline.png", "Decision pipeline: what each stage decides, and why.") + fig(
        "07_mode_state_machine.png", "Operating modes, their triggers and the component that owns each.") + "</div>"))

    # ------------------------------------------------------- 5 Architecture
    out.append(("Architecture and integration", f"""
<p>Everything that must keep working through an internet outage runs on the edge gateway. The cloud trains, plans,
settles and serves the consoles.</p>
""" + table(["Tier", "Runs", "Talks over"], [
        ["<b>Field</b>", "Sensors, busbar CTs, hybrid inverter and packs, changeover, premise meters, smart plugs", "LoRaWAN, Modbus TCP/RTU (SunSpec)"],
        ["<b>Edge gateway</b> (offline-capable)", "Executes the approved plan with bounded adjustment; outage detection, backup and islanding", "MQTT, Modbus"],
        ["<b>Operator cloud</b>", "Forecast training, day-ahead planning, DR engine, settlement, recommendations, consoles", "REST, SMS gateway, meter-data exchange"],
    ], "Three tiers.") + fig("02_layered_architecture.png", "Layered architecture (components C1–C15) with the protocol on each link.") + fig(
        "03_data_flow_latency.png", "Data flow with the latency on each arrow: meter data a day late, sensors every 15 minutes. This is why LEO plans a day ahead and follows the plan live.", "52%") + """
<h2>Integration with BESCOM's systems and standards</h2>
""" + table(["Standard / system", "Prototype", "Real deployment"], [
        [f"Smart meters: AMISP head-end → MDMS (DLMS/COSEM, IS 15959/16444){cite('dlms')}", "Synthetic meter data released on the AMISP schedule", "Consented export from BESCOM's MDMS; 150 W limit pushed by the head-end"],
        [f"India Energy Stack (Beckn, W3C DID/VC){cite('beckn')}", "Mock endpoint, same schema", "Consented meter-data exchange"],
        [f"MQTT{cite('mqtt')}, LoRaWAN IN865{cite('lorawan')}", "Mosquitto broker, simulated payloads", "Same"],
        [f"Modbus TCP / SunSpec{cite('sunspec')}", "pymodbus mock inverters and meters", "Real hybrid inverter"],
        [f"IEC 61968/61970 CIM{cite('cim')}", "Recommendations as signed JSON (ID, DT, phase, window, issue, action, evidence) over API and webhook", "Exported as CIM messages to BESCOM's ADMS/OMS"],
        ["DNP3, IEC 60870-5-104, IEC 61850", "Not used", "DISCOM-internal; <b>LEO never writes to it</b>"],
        [f"OpenADR / IEEE 2030.5{cite('openadr')}", "Not used", "DISCOM-to-aggregator event signals"],
        [f"IPMVP Option C{cite('ipmvp')}", "Baselines + holdout in settlement", "Verification by an empanelled agency"],
        [f"TRAI DLT{cite('trai')}, DPDP Act{cite('dpdp')}, UPI", "Mock SMS, per-purpose consent, ledger", "Registered SMS, legal consent basis, monthly payouts"],
    ], "Standards and how far the prototype implements them.")))

    # ------------------------------------------------------- 6 Outages and fault tolerance
    out.append(("Outages, islanding and fault tolerance", f"""
<p>In an announced cut, LEO charges up beforehand and texts every home. When the grid goes, critical premises are
served first over the backup circuit. On fully smart-metered DTs the changeover then opens from the grid and the
inverter runs the LV network, while BESCOM's head-end holds every home to 150 W: lights, fans and phones. Islanding is
blocked while BESCOM holds a <b>line clearance</b> for crews. That keeps intentional islanding separate from the
“unintended island” the CEA connectivity regulations forbid{cite('cea_conn')}; a pilot still needs a BESCOM microgrid
agreement. After an unplanned evening fault the batteries hold less, and what remains is shared per phase.</p>
""" + fig("06b_sequence_load_shedding.png", "Announced load shedding with islanding: six critical premises on backup, the other 174 homes held to 150 W for the whole cut.") + """
<h2>Fault tolerance</h2>
<p>Control never waits for the cloud, the internet, the database or the radio. The gateway keeps its plan on disk,
writes every record locally first and delivers it later, in order and exactly once. If the gateway goes quiet, the
inverters' watchdog idles them and the console raises an alarm. A chaos suite injects each fault into the running stack:
<b>17 scenarios, 70 checks, all passing</b>.</p>
""" + table(["Fault", "What happens"], [
        ["Cloud, database or internet down", "Control continues; records queue on the gateway and drain when it is back"],
        ["Gateway killed; disk corrupt or full", "Resumes from its checkpoint; readable state salvaged; writes fall back to bounded memory"],
        ["Inverters, meters or MQTT broker unreachable", "Ticks still acknowledged, no readings invented; reconnects"],
        ["Radio sensors dead in a grid failure", "The inverters' wired grid-present signal confirms the outage"],
        ["Plan withdrawn by the operator", "Batteries to 0 kW within ~5 s"],
        ["Junk or flooding messages, clock stepping back, late reports; DISCOM webhook down", "Rejected or handled (newest wins); webhook retried for up to 72 h"],
    ], "Faults injected and the system's response. Not yet covered: database backups, endpoint authentication, a silently wrong sensor.")))

    # ------------------------------------------------------- 7 Prototype
    out.append(("The prototype", """
<p>The whole system runs with one <code>docker compose up</code>: mock field devices, the edge gateway, the operator
cloud and the consoles, against a closed-loop simulator. Every decision in a recording is made by the running gateway,
not the simulator. The gateway sees the simulated world only through real interfaces: MQTT sensor uplinks, Modbus to
inverters and meters, REST from the DISCOM. Its controller is the same code the year-long evaluation uses, so the
recordings and the headline numbers come from one engine.</p>
""" + table(["Recording", "What it shows"], [
        ["<b>Peak day, 27 Apr</b>, with and without LEO", "Overloaded 100 kVA DT, 180 homes: busiest phase 112% of rating and over it for 3¼ h without LEO; never above 68% with it. Forecast, plan, smart-plug shift, settlement next morning"],
        ["<b>Announced load shedding</b>", "Notice at 14:00 → batteries charged, every home texted → cut 19:40–21:10 → six premises on backup, 174 homes at 150 W → staggered restoration"],
        ["<b>Unplanned outage</b>", "Fault at 19:40 with no warning: backup from the charge left after the peak; the rest shared per phase"],
        ["<b>Sunny surplus, 11 Feb</b>", "Biggest rooftop export of the year stored at midday (solar homes paid ₹2/kWh); midday reverse flow 121% → 105% of rating"],
        ["<b>IEX price day, 12 Nov</b>", "Price-aware plan: charge in the cheapest hours, discharge in the dearest; evening 82% → 46% of rating"],
        ["<b>Night-charging day, 13 Jan</b>", "The coming night is cheaper than the next midday: part of the charge bought at night; evening 82% → 43%"],
    ], "Recorded scenarios, replayable in the consoles.") + table(["Application", "What it does"], [
        ["<b>Operator console</b>", "Satellite map of the feeder by voltage, replay with/without LEO; what LEO predicted and why; action log with reasons; <b>plan review</b> (approve, reject with reason, withdraw); live view; DR events; settlement; members"],
        ["<b>DISCOM dashboard</b>", "Overview (loading with/without LEO, hours over rating, ageing); <b>action queue</b> of recommendations with evidence and JSON (tap change, rebalance, outage scope, energy audit when over 15% is unaccounted); reliability (outages, essential supply, line clearance); flexibility (verified kW per event, CSV)"],
        ["<b>Household app</b> (Android, English / ಕನ್ನಡ)", "Power status and tonight's forecast; offers to accept or opt out of; wallet with “why this amount”; backup status in a cut; per-purpose consent. SMS for homes without smartphones"],
    ], "Applications.") + table(["Area", "Prototype", "Real deployment"], [
        ["Meter data", "Synthetic, on the AMISP schedule", "MDMS export or India Energy Stack, with consent"],
        ["Sensors, storage, changeover", "Simulated behind MQTT and Modbus servers", "LoRa loggers; second-life packs, BMS, Deye-class inverter, Socomec-class changeover"],
        ["Network and households", "Real OpenStreetMap streets; generated homes; behaviour calibrated to Indian pilots", "BESCOM GIS; real households"],
        ["SMS, payouts, logins", "Mock SMS, ledger, stub roles", "DLT-registered SMS, UPI, managed authentication"],
    ], "Prototype vs deployment.")))

    # ------------------------------------------------------- 8 Results
    out.append(("Evaluation and measured results", f"""
<h2>8.1 Method</h2>
<p><b>World.</b> The real Hoskote (Bengaluru Rural) street grid and buildings from OpenStreetMap{cite('osm')}; BESCOM's standard
DT ratings (63, 100, 250 kVA), with homes added until the year's no-LEO peak is ~100% or ~120% of the rating. Appliance loads
are built bottom-up every 15 minutes, calibrated to CLASP's 2024 national survey{cite('clasp')}, Prayas smart-meter data{cite('prayas_load')}
and BESCOM/KERC consumption figures{cite('bescom_audit', 'kerc_to23')}. Hidden load is set at Hoskote's 12.79% loss{cite('bescom_audit')}.
We use one real year of weather{cite('openmeteo')}, plus outages and summer load-shedding. Household DR response is calibrated to
the Tata Power-DDL and IGC pilots{cite('aeee', 'igc')}.</p>
<p><b>Protocol.</b> One week in every month (84 days) under each configuration, scaled to a year. Every configuration
sees the same world, weather, outages and households, so differences come from LEO's decisions alone. The evaluation runs
the gateway's own controller; forecasts are retrained in folds with the evaluated weeks held out. Every day is priced at
its own IEX hourly prices{cite('iex')}. Transformer ageing follows IEEE C57.91{cite('ieee_c5791')}.</p>

<h2>8.2 Results</h2>
""" + fig("04_energy_day.png",
        "Peak day, 27 April, on the overloaded demo DT, from the recorded runs. Thick lines: the busiest phase without LEO (grey) and with it (blue). "
        "The batteries charge at midday under the 90% guard and discharge over the evening peak; smart plugs run 22 homes' pumps, washers and EV chargers in the solar slot. "
        "The submitted recording reads 112% → 68%; this local re-recording reads 118% → 74%. The simulated households vary slightly from one recording to the next.") + table(
        ["DT", "Homes", "Overload, kVAh/yr", "Evening peak mean, kW", "Operator IRR (with / without islanding)", "BESCOM keeps, 10-yr NPV (with / without)"], [
        ["Rural 63 kVA, 1.5× battery", "135", "~0", "50.8 → 33.8", "15.2% / 17.8%", "₹2.41 L / ₹4.25 L"],
        ["Rural 63 kVA, overloaded, 1.5×", "132", "1,820 → 77 (−96%)", "50.8 → 32.0", "10.2% / 12.7%", "−₹1.34 L / ₹0.50 L"],
        ["Peri-urban 100 kVA", "150", "0", "60.8 → 42.3", "15.4% / 18.2%", "₹2.68 L / ₹4.76 L"],
        ["<b>Peri-urban 100 kVA, overloaded (demo)</b>", "180", "331 → 107 (−68%)", "70.3 → 54.0", "13.4% / 16.4%", "₹1.10 L / ₹3.31 L"],
        ["Urban 250 kVA", "309", "0", "153 → 95", "16.3% / 18.1%", "₹8.69 L / ₹12.04 L"],
        ["Urban 250 kVA, overloaded", "396", "1,362 → 794", "175 → 122", "13.5% / 15.7%", "₹2.97 L / ₹7.19 L"],
        ["Peri-urban 100 kVA at 148%", "230", "11,162 → 6,753", "—", "2.2% / 5.8%", "negative"],
    ], "Final design by DT, per DT per year (base case = with islanding).", "num") + table(["Result", "Value"], [
        ["Essential power (150 W) for ordinary homes", "~58–63 of ~73.5 outage hours a year (~80–85%); none without LEO"],
        ["Critical premises on backup", "~89–92% of their outage hours (100% without islanding, which shares the battery with homes)"],
        ["Verified evening flexibility", "~30 kW per 100 kVA DT (~82 kW on 250 kVA)"],
        ["Evening energy moved by the battery", "~40–44 MWh/yr per 63–100 kVA DT; ~110 MWh per 250 kVA"],
        ["BESCOM power purchase avoided", "₹2.6 L (rural 63), ₹2.7 L (peri 100), ₹7.1 L (urban 250) a year: 21–24% of the DT's purchase"],
        ["Rooftop solar stored locally", "1.5–8.5 MWh/yr per DT"],
    ], "Other results, base case.") + """
<h2>8.3 What LEO does not do</h2>
<div class='callout warn'><ul style='margin-bottom:0'>
<li><b>Transformer failures.</b> DTs loaded near their rating barely age thermally (~0.04% a year, with or without LEO).
BESCOM's ~7% failures come mostly from lightning, faults and insulation, which LEO does not change. We claim no failure reduction.
LEO does keep the battery from ever pushing the transformer over its rating.</li>
<li><b>Losses.</b> Network losses rise ~4–5% with LEO, because charging and discharging add current. No loss saving is claimed.</li>
<li><b>Long-line undervoltage.</b> On the demo DT, low-voltage customer-hours fall only ~3%; this is escalated to BESCOM (on the overloaded rural DT they halve).</li>
<li><b>Very overloaded DTs.</b> Above ~140% of rating the DT needs augmentation, and LEO alone does not pay there (on an urban DT at 157%, LEO's worst moment was worse: 164%).</li>
<li><b>Outages.</b> LEO cannot prevent faults or load shedding; homes get essential power, not full supply, and only on fully smart-metered DTs.</li>
<li><b>Field evidence.</b> These are simulation results. Forecast error (~7.6% of load) is optimistic, because the model and the simulated truth come from the same generator. Household response is calibrated to pilots, not observed. Field validation is the roadmap's first step.</li>
</ul></div>"""))

    # ------------------------------------------------------- 9 Unit economics
    out.append(("Unit economics", f"""
<p>Every price comes from a tariff order, a regulation, market data, a DISCOM report or a dealer quotation, or is labelled
as an assumption. All of them sit in one file (<code>economics.yaml</code>). Physical quantities (kW, kWh, outage hours)
come from the simulation. Settings: 10-year battery life; maintenance 2% and insurance 0.5% of capex a year; DFPO value
₹2,000/kW-yr{cite('kerc_dfdsm')}; BESCOM's benefits escalate 5% a year, as the KERC cost-effectiveness tests
prescribe{cite('kerc_dfdsm')}; the contract fee is not indexed.</p>

<h2>9.1 Capital and operating cost</h2>
""" + table(["Capital item (100 kVA DT, 180 homes, with islanding)", "₹"], [
        ["Second-life LFP packs, 3 × 60 kWh at ₹5,000/kWh (assumption)", "9,00,000"],
        [f"Hybrid inverter, Deye 50 kW class{cite('listings')}", "4,76,060"],
        ["Sensors, busbar CTs, LoRa concentrator, edge gateway with UPS", "59,500"],
        [f"Islanding changeover, Socomec ATyS R 4P, 160 A{cite('listings')}", "74,640"],
        ["Smart plugs for the solar shift (free to homes)", "23,100"],
        ["Backup circuit to critical premises", "20,000"],
        ["Installation and commissioning (12%)", "1,86,396"],
        ["Aggregator registration (share of a ~20-DT cluster)", "10,295"],
        ["<b>Total</b>", "<b>17,50,000</b> (16.66 L without islanding)"],
    ], "Capital cost. Rural 63 kVA with 1.5× battery: ₹16.79 L; urban 250 kVA: ₹44.02 L.", "num") + f"""
<p>Operating cost is about <b>₹49,000 a year</b> per 100 kVA DT: maintenance, insurance, SMS, and a cloud bill of ₹5,000 a month shared by ~20 DTs.
The battery price is an assumption: TERI reports that buyers expect second-life packs to cost 30–50% less than new{cite('teri')}.</p>

<h2>9.2 The contract and the operator</h2>
<p>BESCOM buys flexibility from a registered aggregator under the KERC regulations{cite('kerc_dfdsm')} through a <b>two-part contract</b>.
It pays ₹2,000 per verified kW a year, the regulation's own value of a kW, plus a fee per verified evening kWh. The table is for a peri-urban 100 kVA DT
(150 homes, with islanding), with the fee set so the operator earns 12%.</p>
""" + table(["Operator line", "₹ per year"], [
        ["Capacity payment (30.2 verified kW × ₹2,000)", "60,428"],
        ["Evening energy fee (43,472 kWh × ₹6.87)", "2,98,845"],
        ["Backup fees from critical premises (₹12/kWh + ₹150/month)", "11,757"],
        ["<b>Revenue</b>", "<b>3,71,030</b>"],
        ["Paid to households (₹2 per stored solar kWh, DR offers)", "−3,040"],
        ["Operating cost", "−48,984"],
        ["<b>Net cash</b> (payback ~5.5 years on ₹17.5 L)", "<b>3,19,007</b>"],
    ], "Operator, year 1.", "num") + f"""
<h2>9.3 BESCOM's position</h2>
""" + table(["BESCOM line", "₹ per year"], [
        [f"Power purchase avoided (each hour at that day's IEX price{cite('iex')})", "2,72,348"],
        [f"DFPO shortfall penalty avoided (30.2 kW × ₹2,000){cite('kerc_dfdsm')}", "60,428"],
        ["<b>Gross saving</b>", "<b>3,32,776</b>"],
        ["Paid to the operator", "−3,59,273"],
        ["<b>Year-1 net</b>", "<b>−26,526</b>"],
        ["<b>10-year NPV</b> (savings escalate 5%/yr; fee flat)", "<b>+2,68,000</b>"],
    ], "BESCOM, same DT, operator at 12%.", "num") + f"""
<p>BESCOM roughly breaks even in year one. Its gain comes from savings that grow 5% a year against a flat fee; if the fee
were also indexed at 5%, most of BESCOM's share would disappear. The avoided purchase is 21–24% of the DT's power
purchase. Under the KERC regulations BESCOM recovers programme costs through its tariff if
the programme passes the Total Resource Cost test{cite('kerc_dfdsm')}.</p>
""" + fig("05_money_flow.png", "Who pays whom in year 1, peri-urban 100 kVA DT with islanding, operator at 12%.") + fig(
        "09_deal_zone.png", "The deal zone. Below ₹6.87 per evening kWh the operator earns less than 12%; above ₹7.88 BESCOM pays more than it saves over 10 years.") + f"""
<h2>9.4 Why a 12–14% target return</h2>
<p><b>12% is our estimate of the blended cost of capital, not a regulator's figure.</b> It combines the regulators'
normative 70:30 debt to equity, debt at SBI MCLR + 200 basis points{cite('cerc_re')} (10.5–11.5%, assuming MCLR of 8.5–9.5%),
and equity at the regulated 14%: about 0.7 × 11% + 0.3 × 14% ≈ 12%. At 12% the equity itself earns only ~13–16% before tax,
below the regulated return, so <b>14% is the defensible hurdle</b>. At a 14% project IRR the equity earns about 18–21% before
tax. That is the regulated return on equity grossed up for 25.17% corporate tax: 14% under CERC's RE regulations{cite('cerc_re')}
and KERC, up to 15.5% under CERC's tariff regulations{cite('cerc_tr24')}. Indian C&I solar reports 12–18% equity returns{cite('ci_solar')}.
Four of the seven DT types clear 14% with islanding (15.2–16.3%) and two more sit just below it (13.4–13.5%); without islanding, all of those six clear it (15.7–18.2%).</p>
""" + fig("11_returns_by_dt.png", "Operator project IRR by DT type at BESCOM's maximum fee, with and without islanding, against the 12–14% target. "
          "Islanding costs ~2–3 IRR points and ₹2–4 L of BESCOM's share; it buys essential power for every home in cuts.") + f"""
<h2>9.5 Households</h2>
<p>Upfront cost ₹0, bills unchanged, no penalties. Solar homes are paid ₹2 per rooftop kWh the battery stores, on top of the
net-metering credit BESCOM already gives{cite('kerc_dspv')}; SMS-offer participants are paid per verified cut;
smart-plug homes get the plug free. The cash is small (₹20–50 per home a year on average). The real benefit is
<b>essential power in outages</b>, and critical premises on backup at ₹12/kWh against ₹25–30 for diesel.</p>

<h2>9.6 At scale</h2>
""" + table(["Per peri-urban 100 kVA DT, per year", "If deployed on 1,000 such DTs"], [
        ["₹17.5 L capital", "₹175 Cr"],
        ["₹2.7 L power purchase avoided", "₹27 Cr a year"],
        ["~30 kW verified flexibility", f"~30 MW: about three-quarters of BESCOM's FY27 obligation (~41 MW){cite('kerc_dfdsm')}"],
        ["~43 MWh of evening demand moved to midday", "~43 GWh a year"],
        ["150 W essential power in cuts for ~150 homes", "~1.5 lakh homes (on smart-metered DTs)"],
    ], "Scale, base case.")))

    # ------------------------------------------------------- 10 Ownership, O&M, innovation
    out.append(("Ownership, operations and what is new", f"""
<ul>
<li><b>Operator.</b> A cooperative, NGO or self-help-group federation runs a cluster of ~20 DTs (one O&M section or gram
panchayat), registered as an aggregator with BESCOM{cite('kerc_dfdsm')}. Site visits and repairs sit inside the 2% maintenance budget.</li>
<li><b>Daily work.</b> About 10 minutes per DT to review and approve tomorrow's plan; following up recommendations; household queries.</li>
<li><b>Maintenance.</b> Monthly BMS health review; packs over a 10-year life. Every component fails safe: the inverter idles
on the gateway watchdog, households revert to manual control, the gateway runs its approved plan offline.</li>
<li><b>Legal basis.</b> KERC DF/DSM Regulations 2026 for the aggregator role{cite('kerc_dfdsm')}; Electricity Act Sections 13–14
for the backup circuit{cite('ea2003')}; islanding behind an interlocked, padlockable changeover with a BESCOM pilot agreement and the
line-clear lockout{cite('cea_conn')}; DPDP Act consent{cite('dpdp')}; TRAI DLT for SMS{cite('trai')}.</li>
<li><b>Governance.</b> Members set the household share, backup fee and offer levels each year; the ledger is open to them; payouts can never exceed realised revenue.</li>
</ul>
<h2>What is new</h2>
""" + table(["", ""], [
        ["<b>Built for day-late data</b>", "Plans a day ahead from forecasts and checks the plan live against six cheap sensors and the battery's own CTs: designed for India's AMISP reality"],
        ["<b>Per-phase everything</b>", "Per-phase blocks, forecasts and safe limits, matched to unbalanced Indian LV networks"],
        ["<b>The approved plan is what runs</b>", "Bounded, logged deviations only; the battery cannot run empty before the peak or push the DT over its rating"],
        ["<b>Islanding with essential power</b>", "The whole LV network on the battery in a cut, every home held to 150 W by its own smart meter, blocked by a line clearance"],
        ["<b>A deal, not a subsidy</b>", "A two-part contract derived from BESCOM's own avoided costs, with a computed deal zone"],
        ["<b>Researched from primary sources</b>", "BESCOM's audit and transformer data, KERC orders and regulations, CERC and CEA documents, a year of IEX exports; every figure labelled by how it was checked"],
        ["<b>Advisory to the DISCOM</b>", "Commands only operator-owned assets; BESCOM keeps full control of its network"],
    ], cls="")))

    # ------------------------------------------------------- 11 Roadmap
    out.append(("Roadmap and future scope", """
<p>LEO targets ordinary and moderately overloaded (up to ~120%) 63–250 kVA DTs. DTs above ~140% need augmentation, and LEO flags them to BESCOM.</p>
""" + table(["Phase", "Timing", "Scope", "Exit criteria"], [
        ["0: Prototype", "Done", "Full system on a simulated world; year-sampled evaluation on BESCOM's standard ratings; unit economics; fault-injection suite", "This submission"],
        ["1: Shadow pilot", "Months 0–6", "One overloaded peri-urban or rural BESCOM DT; sensors and gateway; consented meter data; LEO forecasts and recommends only", "Forecast accuracy on real data; BESCOM acting on recommendations"],
        ["2: Active pilot", "Months 6–15", "Batteries, backup circuit, smart plugs; holdout verification. Islanding only if the DT is fully smart-metered, the head-end can push the 150 W limit as a group, and a microgrid pilot agreement with the line-clear lockout is signed", "Verified kW and evening kWh; premise availability; payouts settled"],
        ["3: Cluster", "Months 15–30", "~20 DTs under one cooperative; two-part contract with BESCOM", "Operator cash-positive; savings verified by an empanelled agency"],
        ["4: Scale", "Year 3+", "More clusters and DISCOMs with DF obligations; islanding as smart meters arrive; OpenADR; CIM export", "Share of BESCOM's DFPO; replication playbook"],
    ], "Implementation roadmap.") + """
<p><b>Next technical steps:</b> real DT data and forecast re-validation; field-measured DR enrolment and response
(sign-up in the IGC trial was ~1% of invited homes, the main risk to the smart-plug shift); a contract negotiated inside the deal zone; the convex
reference-trajectory planner as default; detecting a silently wrong sensor or a stuck inverter; DR events over OpenADR;
recommendations as IEC CIM messages; federated forecasting across DTs.</p>
"""))

    # ------------------------------------------------------- 12 Sources
    out.append(("How the evidence was gathered", f"""
<p>We built the case from documents published by the bodies that own the numbers, and read them ourselves. Every
external figure in the model and in this document is logged in <code>docs/sources.md</code> with where it was found and
how far it was checked: <b>read</b> in the document, <b>search summary</b> only, or <b>unverified</b> (never cited).</p>
""" + table(["Topic", "Primary documents read"], [
        ["Transformer failures and stock", f"BESCOM transformer page and its March-2026 workbook{cite('bescom_dt')}; KERC Tariff Order 2023{cite('kerc_to23')}; CEA DT O&M Guidelines 2023{cite('cea_dt')}"],
        ["Losses, metering, consumption", f"BESCOM Annual Energy Audit FY2022-23{cite('bescom_audit')}; KERC Tariff Order 2023{cite('kerc_to23')}; CLASP 2024 household survey{cite('clasp')}"],
        ["Flexibility obligation and contract", f"KERC DF/DSM Regulations 2026{cite('kerc_dfdsm')}; MERC DSM Regulations 2024{cite('merc')}"],
        ["Prices and tariffs", f"IEX day-ahead exports, Oct 2025–Dec 2026{cite('iex')}; KERC Combined ESCOM Tariff Order 2025{cite('kerc_to25')}; KERC DSPV Regulations and tariff 2026{cite('kerc_dspv')}"],
        ["Financing norms", f"CERC RE Tariff Regulations 2024{cite('cerc_re')}"],
        ["Household response", f"AEEE DF roadmap (Tata Power-DDL pilots){cite('aeee')}; IGC smart-switch trial{cite('igc')}"],
        ["Renewables policy", f"MoP RCO S.O. 4421(E){cite('mop_rco')}; TERI second-life battery brief{cite('teri')}"],
    ], "Primary documents behind the numbers.") + """
<p><b>Secondary sources</b> are used only where no primary could be opened: equipment prices (dealer quotations and
listings), CERC's 15.5% return under its 2024 tariff regulations and C&I solar returns (analyst summaries), and
Karnataka's evening-peak timing (press). They are marked in the reference list. Figures we could not trace to a
document, such as a widely quoted “29% of DT failures from overload” (it comes from a study of power transformers),
are not used.</p>
"""))
    return out
