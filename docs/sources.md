# Sources and what they support

Every external number the scenarios or the README lean on, with how far it was checked. **Read** = the document was opened and the figure
found in its text. **Search summary** = reported by a search result or a fetch summary, the page itself not read in full. **Unverified** =
asserted by an AI answer with no source we could open; do not cite. Checked 2026-12-01.

## Read in the document

| figure | source | what it actually says |
|---|---|---|
| Household electricity use, India | CLASP, *Residential Energy Consumption Patterns and Appliance Ownership in India: Insights from a 2024 Household Survey* (May 2026). https://beeindia.gov.in/WriteReadData/L45218/2878513814676762.pdf (the link is hosted by BEE; the author is CLASP) | urban 1,937 kWh/household-year (161/month), rural 1,486 (124/month), combined 1,805; domestic consumers average about 97 to 100 kWh/month in FY2022-23 (MoSPI). National, not Karnataka. |
| Appliance ownership, India | same | geysers 7% of urban households, 2% rural, 6% overall; washing machines 22%; air conditioners 17% urban, 4% rural; air coolers 13% urban, 8% rural. |
| Evening peak per household | Prayas (Energy Group), *Insights from smart metering data* (eMARC, Pune area). https://energy.prayaspune.org/our-work/article-and-blog/electricity-load-patterns (search summary) | evening peak about 9 pm, 200 to 250 W per household in non-summer months; about 350 W in summer; about 600 W in homes with air conditioners. |
| Karnataka appliance ownership | Prayas, *Residential Electricity Consumption in India: What do we know?* (Dec 2016). https://energy.prayaspune.org/images/pdf/residential_electricity_consumption_in_india.pdf | a table from a Karnataka DISCOM consumer survey (not verified to be BESCOM's) lists electric geyser 12.09%, washing machine (fully plus semi automatic) 28.7%. Also: about 60% of urban households use under 100 units/month nationally. |
| EV charging pattern, Bengaluru | CSTEP, *Bengaluru 2030: EV Charging Demand and Infrastructure* (Nov 2024). https://cstep.in/publication/bengaluru-2030-ev-charging-demand-and-infrastructure/ | over 90% of public chargers needed in 2030 are 3.3 kW (e-2W); 80% or more of respondents prefer to charge in the evening (4 to 10 pm) or overnight; EV load concentrated 7 pm to 12 am. |
| Transformers and EVs | CSTEP, *Strengthened Grids: A Case of Electric Vehicles in Bengaluru*. https://cstep.in/wp-content/uploads/2025/07/Strengthened-grids-Abhishek-Rishu.pdf | an ISGF study of twelve Bengaluru 11 kV feeders found distribution transformers of 100 kVA or above need upgrading to take EV load. No percentages. |
| Number of distribution transformers | CAG, *Compliance audit, Power Sector PSUs, Chapter 3* (Dec 2020). https://cag.gov.in/uploads/download_audit_report/2020/6-Chapter%203_21.12.2020-0601bbdae9f6983.42932749.pdf | BESCOM had 77,333 transformer centres of 156,174 across the three ESCOMs audited. Loss figures only; nothing on loading or failure. |
| BESCOM distribution losses | same | 21.10% in FY2008 (BESCOM); the audited energy audits covered only about 60% of the metered centres, and many showed negative or 100% loss, so per-transformer consumer counts and loads are not reliable. |

### BESCOM's own figures (primary: the utility's published data and its statutory energy audit)

| figure | source | what it says |
|---|---|---|
| Transformers in service and failures, 2019-20 to 2025-26 | BESCOM, "Transformer information" page (Kannada), https://bescom.karnataka.gov.in/50/transformer-details/kn . Read through a fetch tool, which returned the table verbatim and summarised the rest; the page's "last updated" field is empty. | existing / failed / failure %: 2019-20 381,103 / 30,751 / 8.07; 2020-21 425,897 / 32,034 / 7.52; 2021-22 455,604 / 35,987 / 7.90; 2022-23 478,361 / 38,047 / 7.95; 2023-24 497,991 / 38,288 / 7.96; 2024-25 529,848 / 40,791 / 7.70; 2025-26 562,189 / 38,062 / 6.77. 571,178 in service at end of July 2026. About 28,000 added a year. The 2026-27 row is a part-year; do not use it. |
| Why transformers fail | same page | "overloading, addition of unauthorised irrigation pumpsets, ageing, manufacturing defects" are the causes it lists; about 39,000 fail per year on average. No breakdown by cause. |
| Transformer count cross-check | BESCOM, *Annual Energy Audit Report FY 2022-23* (by East Coast Sustainable Pvt Ltd, June 2023, under the Bureau of Energy Efficiency's Perform, Achieve and Trade scheme). https://www.beeindia.gov.in/WriteReadData/RTF1984/RTF-PDF-44ae90a0e385eec5_1775546166.pdf | "478361 numbers of DTCs existing as at the end of March 2023": the same number as the BESCOM page's 2022-23 row, so two independent publications agree. |
| Consumers and energy, BESCOM FY2022-23 | same audit, consumption table | domestic: 10,171,408 consumers, 8,234.5 MU, which is **810 kWh per domestic consumer per year, 67.5 per month**. Irrigation pump sets: 1,013,019 consumers, 6,279.6 MU (21% of all energy). All categories: 13,901,031 consumers, 29,333.6 MU. Per transformer: about 29 consumers and about 61 MWh a year. A domestic consumer is a meter, not a household (flats each have one), and the average includes rural and low-use connections. |
| Losses | same audit | BESCOM overall T&D loss 9.28%, AT&C loss 13.4% for FY2022-23. Hoskote division: input 1,483.4 MU, T&D loss 12.79%, collection efficiency 92.96%, AT&C loss 18.93% (Whitefield: 5.59% and 6.34%). |
| Transformer metering by division | same audit, Annexure 9 | counts of transformers by division (for example Whitefield 3,636). No kVA ratings or per-transformer loading. |

### BESCOM monthly "Distribution Transformers" workbooks (downloaded from the BESCOM transformer page by the project owner, kept in `arch/`)

Files `arch/media_to_upload1787826120.xlsx` (March 2026 sheets) and `arch/media_to_upload1787828460.xlsx` (July 2026 sheets); each is BESCOM's own workbook with older months left in it. Read directly with openpyxl.

| figure | sheet | what it says |
|---|---|---|
| Failures by division, FY2025-26 | "March-26 district": *District wise Distribution Transformer failure details of March-2026* | columns: existing transformers at end of March 2026, failed in the month, cumulative failed, cumulative failure rate. **BESCOM total 562,189 existing, 38,062 failed, 6.77%.** Bangalore Urban (15 divisions): 87,198 existing, 2,106 failed, **2.42%** (HSR 1.00%, Whitefield 2.20%, Kengeri 3.42%, Chandapura 4.35%). Bangalore Rural: 42,677 existing, 2,970 failed, **6.96%**; **Hosakote division 21,945 existing, 1,437 failed, 6.55%**; Nelamangala 7.39%. Rural districts 3.6% to 9.9%, highest Chitradurga 9.91% (Hiriyur 12.0%). |
| Existing stock by capacity, Jan 2019 | "Jan MD": *Division wise and capacity wise distribution transformers existing as at the end of Jan-19* (the only stock-by-rating sheet in the workbooks) | BESCOM 339,307 in total: 25 kVA about 189,000 (56%), 63 kVA 60,400, 100 kVA 56,700, 250 kVA 23,400, 500 kVA 5,300. **Hosakote division 14,044: 25 kVA 6,573; 63 kVA 3,657; 100 kVA 2,848; 250 kVA 706; 500 kVA 199; 200 kVA 54.** Whitefield (urban) 2,583, mostly 250 kVA (1,101), 100 kVA (627), 500 kVA (492). Seven years old: Hosakote division has since grown to 21,945. |

Not usable: the sheet "March-26" and its July counterpart are titled *installed during the month* but their totals equal the failure counts, and their column layout did not reconcile, so the by-capacity failure figures are not used.

## KERC Tariff Order 2023 for BESCOM (FY24 ARR, FY22 APR): read in the PDFs

Files: `arch/70511683892826.pdf` (Chapter 4, APR FY22, 67 pp.) and `arch/79731684127938.pdf` (Chapter 5, ARR FY24, 66 pp.), text extracted with `pdftotext -layout`. Both were read for the passages below only, not in full.

| Figure | Value | Where |
|---|---|---|
| Domestic (LT-2a) consumption, FY22 | **68.41 kWh per installation per month** | Ch. 4, para on specific consumption |
| Bhagya Jyoti / Kutir Jyoti installations using 40 units or less | 788,434 installations, 19.14 kWh/month each | Ch. 5, p. 113 |
| Same scheme, over 40 units | 54,931 installations, 98.17 kWh/month (KERC adopts 80.29 on a monthly weighted basis) | Ch. 5, pp. 113-114 |
| LT-2a domestic installations, FY24 approved | 9,680,700 | Ch. 5 consumer table |
| Irrigation pump sets (IP sets, 10 HP and below), end FY22 | 984,387 installations; 6,351.44 MU; **6,563 kWh per pump per year (about 547 kWh/month)** | Ch. 4 IP set table |
| IP sets approved FY24 | 1,043,427 | Ch. 5 consumer table |
| Transformer failures | "35,987 failed transformers", 34,895 replaced by repaired units, 1,092 by new; buffer stock 7,560 | Ch. 4, BESCOM reply on faulty transformers |
| Transformer centres to be smart-metered | 233,788 | Ch. 5 AMISP capex paragraph |
| DTC metering and audit status (KERC's words) | "around 50% of DTCs are metered, in which only 40% of them are audited" | Ch. 5 |
| Feeder analysis effect (367 feeders) | transformer failures 466 before, 221 after | Ch. 5, reliability table |

Observations:
- The domestic figure of 68 kWh/month is an average over all connections, and about 0.8 million of them are Bhagya Jyoti connections using 19 kWh. It is far below what a connected household that runs appliances uses. The slab-wise consumer distribution is not in these two chapters.
- 35,987 failures against 478,361 transformers is 7.5%, in line with BESCOM's own table (6.8% to 8.0%). That confirms the failure rate from a second document.
- An irrigation pump uses about 547 kWh/month, roughly eight average households. KERC's directives mention unauthorised IP sets being regularised, and BESCOM's failure table names unauthorised pump sets as a cause. Rural transformers carry load that sits outside the consumer count.
- Only about half of transformers are metered, so a measured loading figure per transformer does not exist for BESCOM. We cannot cite one.

Not found in these chapters: slab-wise domestic consumers, per-transformer loading, consumers per transformer by rating. Not read: Chapters 1-3, 6, the annexures, and the MESCOM order (a different utility, not our site).

## CSTEP blog post on BESCOM transformers: read in full (via fetch)

Rishu Garg and Mallik EV, CSTEP, 10 June 2020, https://cstep.in/bescom-transformers-poorly-maintained-can-disrupt-power-supply/ . A blog post, not a peer-reviewed study. It links no full report and gives no method or survey dates.
- 707 BESCOM transformers surveyed; 40% unmetered; of the metered ones, 49% had meters defective or inaccessible. BESCOM's own list had 577 transformers.
- It gives **no** loading figures, no share overloaded and no consumers per transformer. So it cannot be used to calibrate load.
- Cited cause: poor maintenance and metering gaps. It also says BESCOM spent Rs 145 crore on replacing faulty transformers in 2017-18.

## CEA Guidelines and Best Practices for O&M of Distribution Transformers (March 2023): read in the PDF

File: `arch/Guidelines_for_O&M_of_Distribution_Transformer.pdf` (87 pp., text extracted with `pdftotext -layout`). I read the introduction, the failure-cause chapter and the best-practice sections, not the whole document.

| Figure or statement | Value | Where |
|---|---|---|
| Distribution transformers in India | about 1.3 crore (13 million), over 6 lakh MVA (March 2021) | Introduction, p. 2 |
| Failure rate by discom, 2020-21 | 24 discoms listed, range 1.90% (KSEBL) to 27.14% (KPDCL); 7.76% to 10.64% for several north-Indian discoms; Karnataka is not among the rows I saw | Introduction table |
| Failure rate framing | "less than 1% in developed countries compared to around 10% in India in some utilities"; the document assumes an average high 10% (about 1.3 million failures a year) | pp. 2, 28 |
| Target | "less than 2% DT failure rate in the country" | p. 2 |
| Repair share | around 80% of failed transformers are repaired, the rest replaced | p. 25 |
| Causes named | overloading, unbalanced load, unauthorised connections, bypassed protection, power theft, weather and lightning on long LT lines, poor LT/11 kV maintenance | pp. 25-30, 37 |
| On how load gets added | "common practice to connect additional load on the basis of maximum demand recorded at some point of time or ... assessed maximum demand without considering the seasonal variations and the actual diversity factor" | p. 30 |
| Unauthorised connections | "Un-authorized electrical connections also result in overloading" | p. 30 |

What it does **not** give: a numeric loading limit (no "80% of rating" figure appears in the passages I read), no consumers per transformer, no share of transformers overloaded. The "80% loading" figure from an earlier search snippet is not confirmed by this document and stays uncited.

What it supports for the scenarios: overload and unrecorded load are named by the national regulator's technical body as failure causes, and load is added to transformers without a diversity analysis. That is the basis for modelling unrecorded load as a labelled assumption.

## Calibrated scenarios (scenario_calibrated.yaml, scenario_urban_calibrated.yaml)

`scenario.yaml` and `scenario_urban.yaml` are unchanged, and a test pins their true load by hash. Results from them are kept as `year_oct4_resolve`, `urban_oct4_resolve`. The calibrated files add the parameters below. Fits come from baseline-only sweeps (`eval/calibrate_load.py`, `eval/fit/*.yaml`), not from the profit side.

| Parameter | Peri-urban | Urban | Basis |
|---|---|---|---|
| Mean household use (irrigation excluded) | 161 kWh/month, fitted via `base_load_frac` [0.01, 0.025] | same | CLASP 2024 urban average, 161. CLASP rural (124) is unreachable: fridge, coolers and 10% small businesses already total ~154 with zero base load. BESCOM's domestic average is 68 (KERC 2023) and includes about 0.8 million connections at 19 kWh. |
| AC share | 10% | 17% | Urban: CLASP 2024. Peri-urban: **assumption**, below the urban figure. |
| Geyser share | 6% | 7% | CLASP 2024 (all households / urban). Rating 2 kW, one hour in the morning: **assumed**. |
| Washing machine share | 22% | 22% | CLASP 2024. 0.5 kW for one hour, 60% morning / 40% evening: **assumed**. |
| EV share | 2% | 5% | **Assumption**, no verified local figure. 3.3 kW (CSTEP: over 90% of 2030 public e-2W chargers), one evening hour: assumed. |
| Irrigation pumps | 10% of homes | none | KERC 2023: 984,387 IP sets / 9,665,260 domestic installations. 3.7 kW (5 HP, **assumed**) for 4.9 h gives 18 kWh/day, the KERC average of 6,563 kWh per pump per year. Schedule (06:00-10:00 start) is assumed. Pumps are not controllable. |
| Other shares (PV, cooler, domestic pump, inverter, business) | unchanged | unchanged from scenario_urban.yaml | Still unsourced. |
| Transformer | 100 kVA, 150 homes | 100 kVA (was 200) | 100 kVA is in Hosakote's 2019 stock list; the earlier 200 kVA is not in that list. 250 kVA never overloads in this scenario. The weighted mix of ratings is **not** modelled yet. |
| **Unrecorded load** | 15.2% of sanctioned load | 10.3% | **Fitted assumption.** Nothing published measures it. Peri-urban: fitted so the baseline failure rate is near BESCOM's 6.55% for Hosakote (got 6.84%); fits 10%: 0.4%, 13%: 1.95%, 15%: 6.1%, 20%: 115%. Urban: fitted on 100 kVA to BESCOM Bangalore Urban 2.42% (8%: 0.86%, 10%: 2.1%, 15.2%: 27.9%). The qualitative basis is CEA O&M guidelines p. 30 and BESCOM's failure-cause list. |

Limits to quote with the results:
- The modelled failure rate is thermal ageing divided by a 180,000 h normal life. Real failures also come from lightning, manufacturing defects and poor maintenance. Only overload-driven failure is modelled, and no source gives the overload share (the "29%" figure in `economics.yaml` is from the unverified AI answer and is not used by any code).
- The failure rate is very steep in the unrecorded load (0.4% to 115% across 10% to 20%), so the fitted value is one number carrying a lot of weight. A fit to one target cannot be checked against anything else.
- Unrecorded load is treated as uncontrollable, it appears on the feeder and the busbar history (so the forecast learns it) but is in nobody's meter, and it is spread across all homes in proportion to sanctioned load. In practice it would be concentrated.
- Household use is above BESCOM's 68 kWh/month average connection by design (a peri-urban stressed transformer is not an average one).

## Money inputs checked (2026-12-02)

What was read, and what each result does to `economics.yaml`. "Read" means I opened the document or page text; "search summary" means only a search snippet.

| Input in economics.yaml | What was found | Status |
|---|---|---|
| DISCOM average purchase price Rs 7.6/kWh ("DAM average") | CERC monthly report for January 2026 (text extracted from the PDF): weighted average IEX day-ahead price **Rs 3.82/kWh**, real-time Rs 3.58, DSM Rs 4.35. News summaries: FY26 IEX DAM average about Rs 3.86; March 2026 Rs 4.20; April Rs 5.26; May Rs 4.88 (search summary). | **The model's 7.6 is about twice the observed exchange average.** |
| BESCOM's cost of power | KERC Tariff Order 2023, Annexure 4 (read): average power purchase cost for all ESCOMs FY24 = **Rs 5.27/kWh** (526.51 paise), mostly long-term PPAs. | Read |
| Evening peak Rs 10 and solar-hours Rs 1.91 per kWh | **No time-of-day price figures found.** CERC monthly reports give monthly averages only. CEA's monthly market reports have block-wise tables but cea.nic.in would not serve the PDFs to me. | **Unverified** |
| Penalty/incentive Rs 2,000/kW-year (MERC) | MERC's explanatory memorandum for the DRAFT Demand Flexibility and DSM Regulations, August 2024, gives an *incentive* of Rs 0.20 crore per MW (search summary). A shortfall penalty at that rate was not found. The final notified text was not found. | **Partly; penalty unverified** |
| Karnataka electrician wage Rs 32,145/month | Draft notification, April 2025 (Hindustan Times, search summary): skilled electrician about Rs 31,114. No final notification found. | **Unverified** |
| BESCOM LT commercial energy charge Rs 8.0 | KERC combined order of 27 March 2025 covers FY26-28 (https://data.opencity.in/... kerc.pdf); a later revision is reported at Rs 7.10 per unit plus Rs 235 per kW fixed for LT-3a (search summary, not read). | **Unverified** |
| Smart plug Rs 2,090 bundle; IR blaster Rs 999 | Retail listings (search summary, December 2026): 16 A Wi-Fi smart plugs about Rs 700-1,050; Wi-Fi IR blasters about Rs 800-1,300 (some Rs 2,000-3,000). | IR blaster consistent; pump bundle looks high, plug alone is about Rs 700-1,000 |
| Hybrid inverter Rs 1.2 lakh per 15 kW unit | Listings (search summary): a 10 kW 48 V single-phase hybrid at Rs 1.13 lakh (unbranded import), Rs 1.8 lakh (Consul, 120 V) and Rs 2.9 lakh (Loom Solar 10 kVA, listing is three-phase). | **Likely understated for branded units; unverified** |
| Second-life battery Rs 5,000/kWh | Ministry of Power figure quoted by pv magazine India (15 Dec 2025, search summary): lithium-ion pack price about Rs 8,388/kWh (USD 100) in 2025, all chemistries. The "40-60% of new" range was not found in WRI or TERI material; those say the advantage over new packs is narrowing. | **Unverified** |
| Prayas evening peak | Prayas "Electricity Load Patterns" page (read in full): 115 households, Jan 2018 to Jun 2020, Pune city plus semi-urban/rural Pune, Aurangabad, Kanpur Rural and Gonda. Evening peak "around 9 pm", **200 to 250 W per household in non-summer months**. The 350 W figure is the **night-time (12-1 am) peak in May**, and 600 W is the night-time peak for AC homes, not evening figures. | Read. The earlier note that 350 W and 600 W were evening figures was wrong. |
| DT cost of a failure | KERC Tariff Order 2023 Ch. 4 (read): Rs 184.59 crore to repair 34,895 failed transformers and Rs 23.85 crore to replace 1,092 with new ones = **about Rs 57,900 per failure** on average. The model charges Rs 5.05 lakh per failure avoided. | Read |

## Search summary only (the page was not opened in full)

| figure | source | what it says |
|---|---|---|
| Transformer failure rate, BESCOM (confirmed above by BESCOM's own table) | Deccan Herald, 11 Apr 2022, "More transformers fail despite Bescom's monitoring claims". https://www.deccanherald.com/india/karnataka/bengaluru/more-transformers-fail-despite-bescom-s-monitoring-claims-1099576.html | 6.96% in 2018-19, 7.5% in 2020-21, 7% in 2021-22 (to February). A later Deccan Herald piece gives 7.52% and 7.9% for 2020-21 and 2021-22. Rs 83.95 crore spent repairing failed transformers in 2020-21. |
| Cause of failures | same | BESCOM officials attribute them to unauthorised connections and weather; one official said about 75% of failures come from the extra load unauthorised connections put on transformers, and that this is worse in rural areas. |
| Records are unreliable | CSTEP, *BESCOM transformers poorly maintained* https://cstep.in/bescom-transformers-poorly-maintained-can-disrupt-power-supply/ | BESCOM's records listed 577 transformers where a field survey found 707. |
| Overload threshold | CEA advisory on summer load shedding (search result) | DISCOMs asked to flag distribution transformers loaded above 80% before summer, and says much summer load shedding comes from distribution constraints, not generation. |
| BESCOM 2024 | The Hindu, 3 May 2024 | officials said there was no load shedding that summer but the distribution system was overloaded. |

## Unverified (from an AI answer, no source opened; do not cite)

* Transformer ratings and homes served (25/63/100/250/500 kVA; 18 to 220 homes per unit), the 40 to 75% planning band, diversity factor 1.5.
* Household use of 180 to 280 kWh/month for urban Bengaluru and 70 to 130 for peri-urban or rural Karnataka (the second is consistent with the CLASP national rural figure).
* Evening peak per household of 0.8 to 1.4 kW (urban), 0.35 to 0.6 (peri-urban): contradicted by the Prayas smart-meter figures above.
* 12 to 18% of BESCOM transformers above 85% in summer, 5 to 8% above 100%.
* Geyser penetration 85 to 90% and washing machine 75 to 85% in middle-class Bengaluru: contradicted by CLASP and Prayas.
* Two-wheeler EV 12 to 18% and car EV 3 to 6% of households; timer use shares; the 100 kVA/250 kVA safe-capacity table.
* The KERC, SRPC, BESCOM links in that answer were search-engine wrappers and were not opened.

## What this changes in the scenarios

0. **BESCOM's own data (added 2026-12-02).** The average domestic connection uses 67.5 kWh a month and BESCOM runs about 21 domestic consumers per transformer, so a simulated Hoskote home at 301 kWh is about 4.5 times the average connection. Irrigation pumps are a fifth of BESCOM's energy, and the utility itself lists overloading and unauthorised pumpsets first among failure causes. The failure rate is 7 to 8% a year (6.77% in 2025-26) from BESCOM's own table.
1. **Per-home load.** Hoskote's simulated 301 kWh/month and 1.1 kW worst-day peak per home are 2 to 3 times what the surveys support for a peri-urban area.
2. **But transformers do fail.** BESCOM's reported failure rate is about 7% a year, and officials attribute about three quarters of failures to extra load from unauthorised connections, which no per-consumer survey counts. The baseline's 5.8% a year in the scenario is the same order of magnitude, so its outcome is plausible even though its per-home inputs are not.
3. **Still open: kVA ratings, load per transformer, share overloaded.** BESCOM's page links monthly Excel reports titled Distribution Transformers (2019 to Jan 2025); they may hold capacity and rural/urban splits and have not been opened. Earlier note, partly superseded: The CAG audit shows BESCOM does not have reliable per-transformer consumer data. The next sources to try: BESCOM's annual energy audit report, KERC filings, and a Karnataka Legislature answer on overloaded transformers.

## Second round of sources read (2026-12-02, files the owner added to `arch/`)

### IEX day-ahead market, 15-minute blocks, 2 Nov to 2 Dec 2026 (`arch/DAM_Market Snapshot(1).xlsx`, IEX export)
Units are **Rs/MWh** (divide by 1,000 for Rs/kWh). MCP is the right column. 2,976 blocks, 31 days. Computed by me from the file:
- Mean Rs 4.16/kWh. Cap Rs 10.00 (410 of 2,976 blocks sit exactly at the cap). Floor Rs 0.10.
- Hourly mean: 00-05 h about 3.2-3.6; 06-07 h 6.7-7.2 (morning ramp); **10-14 h 1.0-1.5 (the solar trough)**; 16 h 4.9; **17-19 h 7.9-8.9 (evening peak)**; 20 h 6.6; 21 h 5.0; 22-23 h 3.7-4.3.
- Evening 18-22 h mean 7.10; midday 10-16 h mean 1.44. Daily spread (evening minus midday): mean **5.66**, min 2.99, max 8.48.
- This is one winter month, all-India day-ahead (not Karnataka retail, not BESCOM's purchase cost). The model's Rs 10 peak and Rs 1.91 midday are therefore the cap and the upper edge of the trough, not typical values; Rs 7.10 and Rs 1.44 are the observed averages for this month.
- Seasonality: monthly averages recorded earlier (CERC Jan 2026 Rs 3.82; news summaries Mar 4.20, Apr 5.26, May 4.88) say summer is about Rs 1 higher. Hourly shape for summer has not been checked; the owner saw a Rs 10,000/MWh (= cap) block in April-May. One block at the cap is not a monthly average.

### MERC DSM Regulations 2024 (gazette 19 Nov 2024, `arch/DSM-Regulations-English-and-Marathi.pdf`) - Maharashtra, not Karnataka
- DFPO as % of previous year's peak demand: FY26 1.5%, FY27 1.5%, FY28 2.0%, FY29 2.5%, FY30 3.5%, then 3.5% perpetually. Must be demonstrated for at least one hour a year; at least one DR event must coincide with the top-10 peak days of the previous year.
- **Both** an incentive and a disincentive: Rs 0.20 Cr (= Rs 20 lakh = Rs 2,000/kW) per MW over or under the DFPO. This replaces the earlier note that only a draft incentive was found; the per-year basis is implied, not stated.
- Reg. 11(b): societal-cost test avoided power purchase cost Rs 10/kWh, "prevalent ceiling rate for Day ahead market set by CERC". So Rs 10 is a cap used for a regulatory test, not an observed price. Reg. 11(a): for the other tests, weighted average of the highest marginal cost of the top 10% of the energy stack of the past year.

### KERC Draft Electricity Supply Regulations 2026 (secondary: vyqon.in, 25 Aug 2026)
Notification KERC/DDD/ESR/2026-27/2376 dated 14 Aug 2026: DF equal to 0.5% of peak for FY27 rising to 2.0% by FY30; "incentive/penalty of INR 0.20 crore per MW". A draft with a 30-day consultation window; no evidence it is final; the article does not link the primary document. The article also cites a separate DF/DSM framework notified 24 Mar 2026 that may be the real home of the DFPO. **Unverified until the KERC text is read.** Note the Karnataka figures are a copy of the MERC amount.

### KERC Tariff Order 27 Mar 2025 (`arch/TariffRates2026-27-28.pdf`)
The file is the Hukeri rural co-operative's schedule, but the ToD table is the common KERC one: for LT-5, HT-1, HT-2: Dec-Jun +100 paise 06-09 h and 18-22 h, -100 paise 22-06 h; Jul-Nov zero. Optional ToD applies to industrial/HT, **not to domestic LT-2**. So households see no ToD price. Check how `energy_settlement` uses "retail ToD".

### TERI second-life battery brief (`arch/Policy brief - Building India's Market for SLB_TERI.pdf`)
- Stakeholders "expected repurposed systems to need a 30%-50% price advantage" over new (a requirement, not a measured price). Cost advantage "can be eroded" by testing, power electronics, certification, warranty, insurance.
- Illustration: hybrid inverter Rs 75,000 for a household system; proposed central assistance 40% of eligible battery + inverter cost, capped Rs 10,000/kWh and Rs 30,000/household. Says pilot only on feeders with a measured evening peak.
- No Rs/kWh price for second-life packs.

### AEEE whitepaper, roadmap for demand flexibility in India (2021) (`arch/Roadmap-for-Demand-Flexibility-in-India.pdf`) - pilots
- TPDDL BDR rewards: one-time enrolment bonus plus a reward for shedding >10% of baseline; the amounts are blank in the PDF text. TPDDL programme page: rewards are gift vouchers or a lucky draw, declared after the events. BYPL C&I pilot: Rs 1/kWh. Average shed 470 kW per event (2,044 enrolled), against a 2,000+ MW company peak.
- TPDDL BDR (residential, Delhi, 2021, 11 weeks, 16 events): 2,044 enrolled; **48% participated per event on average**; **average shed 0.5 kW per participating consumer** (max 0.75 kW); rebate-based, opt-in.
- TPDDL annual audit FY25-26 (`arch/Annual_Energy_Accounting...pdf`): BDR 150,000+ customers, "cumulative load curtailment of 360 MW"; zero overloaded feeders.
- TPDDL automated DR (162 consumers, sanctioned load 100 kVA+): 17 events, shed potential 12 MW, observed max 7.2 MVA. Consumers saw utility control as interference (Tata Power Mumbai pilot).
- BYPL AC DR (commercial HVAC, 2020): 50+ events, average reduction 5 kW = **30%** of consumption, events about 15 minutes, setpoint/mode change.
- BYPL 2017: incentive Rs 1/kWh; gross savings Rs 2.11-3.3/kWh.
- Delhi peak reduction valued at network savings **Rs 20 million/MW (= Rs 2,000/kW)** (roadmap footnote citing its ref [50]).
- The model's 60% AC duty cut for homes and 60-70% enrolment have no match: the nearest verified figures are 30% (commercial) and 48% participation (residential, rebate-based).

### Page reads (CSTEP, Prayas) - nothing usable for loading
No measured DT loading, overload share or per-failure cost in the CSTEP post (2020), nor in the two Prayas pages. Facts: CSTEP survey of 707 BESCOM DTs: 40% unmetered, 49% of metered defective/inaccessible; BESCOM spent Rs 145 Cr on replacement in 2017-18. Prayas: 56% of DTs nationally unmetered (Mar 2026); national DT metering 42% (Mar 2024), rural 32%. Hosakote loading remains unsourced.

### Inverter
No sourced price. The owner saw IndiaMART Rs 12k-70k, which are small units. What is needed: a single-phase **hybrid (battery) inverter, 5-10 kW, LFP-compatible, with a communications port**; or for a three-phase DT-side battery a three-phase PCS of 30-60 kW. These are different products, which explains the spread.

### IEX DAM, 15 Apr to 15 May 2026 (`arch/DAM_Market Snapshot_May.xlsx`) - computed by me
Mean Rs 5.25/kWh; **1,030 of 2,976 blocks (35%) at the Rs 10 cap**. Hourly mean: 00-06 h Rs 6.6-8.4 (night is dear too), 07-09 h 1.5-3.2, **10-15 h 0.9-1.5**, 16 h 2.6, 17 h 3.8, 18 h 7.0, **19-23 h 9.0-9.6**. Evening 18-22 h mean 8.59; midday 10-16 h mean 1.36; daily spread mean **7.24** (min 3.26, max 8.95).
Seasonal comparison of the daily evening-minus-midday spread: Apr-May **7.24** vs Nov-Dec **5.66**. The model's 10 - 1.91 = 8.09 sits above both; the average of the two months is about 6.45. Two 31-day windows only; no monsoon month yet. The evening peak moves later in summer (19-23 h vs 17-19 h in winter), which matters for the battery's discharge window.

### Inverter price (owner, 2 Dec 2026): "15 kW inverter around Rs 2.5-3 L" - owner's reading of listings, no document. The model has Rs 1.2 L per unit.

## Third round (2026-12-03): KERC DF/DSM text, loss figures, full-year IEX prices

### KERC [Framework for DF/DSM] Regulations 2026 (`arch/media_to_upload1774253459.pdf`, read)
Notification KERC/DF/DSM/2025-26/1719, 10.03.2026, Karnataka Gazette; replaces the 2015 DSM regulations.
- DFPO, % of previous year's peak: FY27 0.5%, FY28 1.0%, FY29 1.5%, FY30 2.0% (reg. 3.4(c)). No one-hour or top-10-day rule (unlike MERC); the licensee proposes measurement, an empanelled Independent Verification Agency checks it, and IVAs must be separate from aggregators.
- Incentive and disincentive INR 0.20 Cr per MW over/under the DFPO (reg. 3.4(d)) = Rs 2,000/kW.
- Aggregator: "registered with the Distribution Licensee" for DR, DG, storage (def. 2); programmes may run "through the Aggregators appointed by them" (3.4(e)). Listed programmes include behind-the-meter batteries, ACs, and time-based pumping for village drinking-water schemes. No registration fee stated.
- Funding: costs go in the MYT capex/ARR, recoverable only if the programme passes the TRC test (main hurdle) and RIM test (reg. 4-7). In those tests: savings at the point of use are grossed up by 1/[(1-TL)(1-DL)]; benefits escalate 5% a year; discount at WACC; life = warrantied life; avoided cost = weighted average of the highest marginal cost of the top 10% of the energy stack (SCT: Rs 10/kWh). The DFPO incentive/penalty is not among the listed benefits.

### Losses (owner's research, via secondary reproductions; primary orders not opened)
- KPTCL transmission loss approved, KPTCL Tariff Order 2025 Table 5.3: FY26 2.866%, FY27 2.816%, FY28 2.766%.
- BESCOM HT (11 kV) wheeling loss 2.76%, KERC Combined ESCOM Tariff Order 2025 s. 6.10 (an earlier open-access benchmark was 2.58%).
- Not used: a quoted "Rs 8.32/kWh evening marginal cost" for BESCOM, from an unnamed analysis.

### IEX day-ahead market, full year (`arch/iex_prices/`, 13 monthly exports, 1 Oct 2025 to 1 Nov 2026, all 397 days complete)
Built into `eval/data/iex_dam_hourly.csv` by `python -m eval.iex_prices`; the economics prices each simulated day at its own hourly prices. Monthly means (Rs/kWh, evening = 18-23 h, midday = 10-16 h):

| month | all | evening | midday | spread | hours at cap |
|---|---:|---:|---:|---:|---:|
| 2025-10 | 2.67 | 4.73 | 1.22 | 3.51 | 1% |
| 2025-11 | 3.07 | 4.76 | 1.65 | 3.11 | 4% |
| 2025-12 | 3.92 | 5.26 | 2.80 | 2.46 | 6% |
| 2026-01 | 3.86 | 5.35 | 2.67 | 2.68 | 5% |
| 2026-02 | 3.58 | 4.66 | 2.25 | 2.41 | 2% |
| 2026-03 | 4.20 | 6.32 | 1.96 | 4.36 | 7% |
| 2026-04 | 5.26 | 8.26 | 1.45 | 6.82 | 28% |
| 2026-05 | 4.88 | 8.36 | 1.53 | 6.83 | 25% |
| 2026-06 | 5.17 | 8.10 | 1.59 | 6.51 | 28% |
| 2026-07 | 5.00 | 8.28 | 1.44 | 6.84 | 27% |
| 2026-08 | 4.88 | 8.68 | 1.54 | 7.13 | 25% |
| 2026-09 | 7.34 | 9.88 | 2.73 | 7.15 | 59% |
| 2026-10 | 6.66 | 9.18 | 2.37 | 6.81 | 48% |

The 84 simulated days average Rs 4.29 overall, Rs 6.77 evening, Rs 1.81 midday. The winter of 2025-26 had a spread of about Rs 2.5-3.5; from April 2026 it is about Rs 6.8-7.2, and the Nov-Dec 2026 window read earlier had 5.66. Prices rose through 2026, so a forward year may look more like the recent months than the simulated one.

### Price year, pumps, AC control, BESCOM peak (2026-12-03)
- **Price year (owner's decision):** prices rose through 2026 (October MCP about Rs 5/kWh in 2025, Rs 10 in 2026), so `price_year: latest` prices each simulated date at the most recent year's prices for the same calendar date (Jan-Nov from 2026, Dec from 2025; the Nov-Dec 2026 export in `arch/` is now in the table). Simulated dates then average Rs 4.74 overall, Rs 7.16 evening (18-23 h), Rs 1.97 midday (10-16 h).
- **Household water pumps (CLASP 2024 survey, read in the PDF, p. 28 figure):** ownership about 8% rural, 13% urban, 12% overall; middle-class households hold 55% of them. Water pumps are about 1% of household electricity use (end-use split figure). No timing or rating figures in the survey. The model has 15% ownership and all pumps running 06-07 and 18-19 together (unsourced).
- **Automated AC switch-off (Khanna, Martin, Muuls, IGC working paper, Sept 2024, read):** Tata Power smart-meter customers in Delhi and Mumbai; about 250,000 invited by SMS/email, 734 installed (sign-up 0.97-1.13% of invited, installed 0.26-0.32%); 77-83% of smart switches on ACs. Switch-off events cut appliance use 60-69%, household demand 8.5% (15% in late afternoon and evening); 16-23% of events overridden. Reward Rs 6-30 per kWh avoided (1x-5x the wholesale price), randomised; response did not rise with the reward. Mean non-zero reward Rs 2.22 per event. Smart switch Rs 4,749, provided free.
- **BESCOM peak:** all-time February high 8,128 MW on 23 Feb 2026 (The Hindu, via inkl; search summary); March estimated 8,300 MW. Karnataka state peak 18,478 MW in 2026 (news, scope unclear). So BESCOM's FY27 DFPO (0.5%) is about 41 MW, FY30 (2%) about 166 MW.

### BESCOM approved power purchase stack FY2026-27 (2026-12-03)
KERC Combined ESCOM Tariff Order 2025, Annexure-2(b), pp. 465-467; screenshots in `arch/annexure_2b/` (the full PDF is view-only). Grand total 45,924.46 MU, Rs 29,103.22 Cr, Rs 6.34/unit including transmission charges. Top 10% (4,592 MU) by variable charge: bundled solar VVNL 40 MU @ 11.10, KUSUM-C 65 @ 7.71, Bhadra 22 @ 6.12, YCCP gas 1,216 @ 6.04, bundled coal VVNL 216 @ 5.95, solar 30 @ 5.61, UPCL 1,889 @ 5.25, NTPC Kudgi 1,113 of 2,928 @ 5.16 -> **weighted Rs 5.56/kWh** (dispatchable plants only: Rs 5.47). KERC reg. 9(a) asks for the "past one year" actual stack, so this approved plan is a proxy; it has no exchange/short-term purchases, which the actual year likely had in evening hours.

### BESCOM on the exchange: FY22 actuals (2026-12-03)
KERC Tariff Order 2023 (BESCOM), ch. 4 APR for FY22, p. 36 (`arch/70511683892826.pdf`): IEX sale -2,935.68 MU (Rs 1,202.18 Cr, Rs 4.10/unit); IEX purchase 125.56 MU (Rs 49.49 Cr, Rs 3.94); UPCL actual Rs 11.54/unit against Rs 5.78 approved; p. 45: about Rs 414.50 Cr fixed cost paid for thermal backed down in the monsoon, "made good out of revenue realised in IEX from sale of surplus power". FY26 actuals are not public (APR for FY26 due with the FY28 order; the April 2026 APR order trued up FY24-25). Basis for valuing the evening at IEX prices as opportunity cost (`kerc.trc_valuation: iex`, owner's decision); the strict reg. 9(a) stack value Rs 5.56 is reported alongside.

## Round 3 scenarios (2026-12-03): rural, peri-urban, urban

Files: `scenario_rural_calibrated_r3.yaml`, `scenario_calibrated_r3.yaml` (peri-urban), `scenario_urban_calibrated_r3.yaml`; runs by `python -m eval.round3`.

| Input | Rural | Peri-urban | Urban | Basis |
|---|---|---|---|---|
| DT rating, homes | 63 kVA, 100 | 100 kVA, 150 | 100 kVA, 150 | Rural ASSUMPTION (common village rating in the stock list); others unchanged |
| Water pump ownership | 8% | 12% | 13% | CLASP 2024 (p. 28 figure) |
| Pump habit | 0.75 kW, 15-35 min, one run 05:30-08:30 and one 17:00-20:30, start drawn per home | same | same | Rating/run length: owner's research (Bengaluru installer guides, 0.5-1 HP, 1,000 L tank ~31 min). Start times ASSUMPTION |
| Rooftop PV share | 0.5% | 0.5% | 1% | PM Surya Ghar tracker (owner's research, 28 Nov 2026): Bengaluru Rural 696 installs (<0.5% of households), Bengaluru Urban 11,205 |
| AC / cooler / geyser / washer | 4 / 8 / 2 / 6% | 10 / 35 / 6 / 22% | 17 / 20 / 7 / 22% | CLASP 2024 rural, overall, urban |
| Irrigation pump-sets on the DT | 0 | 0 (was 10%) | 0 | Round 3 decision: the 10% was the statewide IP-set:domestic ratio, not the mix on a domestic DT; IP sets sit on their own DTs. With them and no rooftop PV the peri-urban DT overloaded mostly at 10-16 h (1,577 of 2,655 overload h/yr) and the rural 63 kVA DT failed >700%/yr. Without them rural homes average 124 kWh/month (CLASP rural 124) |
| Mean use, kWh/home-month | 124 (base load fitted [0.0325, 0.065]) | 146 | 155 | `eval.calibrate_load` |
| Unrecorded load (FITTED) | 0.171 | 0.146 | 0.114 | Fitted on the sweep's own no-LEO baseline (baseline-only runs, `eval/scenarios_r3/fit_*.yaml`) so the failure rate matches: rural 7.63% (BESCOM total less Bangalore Urban and Rural, March-2026 sheet: 32,986 / 432,314), Hosakote 6.55%, Bangalore Urban 2.42%. The quicker `eval.calibrate_load` fit (0.184 / 0.163 / 0.131) gave sweep baselines of 15.4 / 16.4 / 4.9%: it leaves out network losses and the sampled weeks, and near these targets the failure rate rises ~5x per 0.03 of hidden load |
| AC control | enrolment 48% (sensitivity 10/25/75%), cut 60%, override 20%, paid Rs 6/kWh curtailed | same | same | IGC smart-switch trial (Khanna et al. 2024): 60-69% appliance cut, 16-23% overridden, Rs 6-30/kWh offered with no effect of amount; enrolment unknown (trial sign-up ~1% of invited) |

### Price-aware battery dispatch (round 3)
The planner water-fills on load + k x day-ahead IEX price (`gateway/orchestrator/planner_shave.py`, `eval/sweep.py` PRICE_K), and stands down to pure peak shaving on the top 20% of days by forecast evening peak, where the DFPO peak cut is verified. Tuned on the round-2 peri-urban world (`eval/results/year_r2_px.json`): k = 0 / 1 / 3 / 10 gave BESCOM savings Rs 2.38 / 2.53 / 2.77 / 3.04 L/yr but verified peak cut 47.1 / 46.9 / 34.9 / 20.0 kW; with the peak-day stand-down k = 10 kept 41.4 kW, Rs 2.90 L/yr, failure 0.79%/yr (6.84% with no LEO), system NPV -3.49 L vs -6.67 L at k = 0. Chosen k = 10. The live gateway needs a daily IEX DAM price feed for this (not built; without prices it runs the old peak shaving).

### AC control is not a lever in these worlds (round 3, provisional run)
Automated AC curtailment acts only on DR event days (top 5% of forecast evening peaks, ~20 a year), for 2 hours, and only when the battery cannot cover the excess. AC duty rises with temperature above 26 C, and evenings near Bengaluru are mild, so the sampled year had 5 event days with 0-60 kWh curtailed in total (rural: no AC running at event time; 4 homes own one). In battery designs no event fired at all. AC enrolment from 10% to 75% made no visible difference. Pump shifting is larger but still small (0.5-0.75 kWh per pump-day).

## Owner's research, 2026-12-04: system peak, capacity, upgrade cost, loss incentive, grants

- **System peak:** Karnataka's peak stress is March-April, early evening, when solar drops off (Down To Earth; KPTCL SLDC load curves). Evening cuts therefore coincide with system scarcity. CEA Resource Adequacy Plan for Karnataka 2025-26 to 2035-36 (v3.0, Jan 2026) projects ~8,913 MU (4.4%) unserved energy by 2035-36 under likely contracted capacity.
- **Transmission charge allocation:** no single rule found; KERC sets KPTCL's ARR and apportions it among ESCOMs in tariff orders.
- **Capacity cost benchmark (new capacity):** 2-hour standalone BESS tenders 2025-26 at Rs 1.48-2.9 lakh/MW/month = **Rs 1,780-3,480 per kW-yr** (Rs 2.3 L benchmark = Rs 2,760); 4-hour Rs 2.85 L/MW/month = Rs 3,420 per kW-yr (IEEFA-JMK; pv magazine India). Most are VGF-backed. Note 1 lakh/MW/month = Rs 100/kW-month.
- **Average fixed cost (approved FY27, Annexure-2(b)):** capacity charges Rs 10,718 Cr (thermal Rs 5,961 Cr, transmission and GNA Rs 4,727 Cr) of Rs 29,102 Cr; about Rs 13,200/kW-yr of BESCOM's ~8,128 MW peak. Existing contracts; not avoidable by a peak cut.
- **DT cost:** BESCOM SoR cost data: complete 63 kVA 5-star DT system Rs 1.45-1.74 lakh. 63->100 and 100->160 kVA upgrade costs not listed separately. `dt_augmentation_rs` set to Rs 1.74 L as a lower bound.
- **Loss incentive:** KERC MYT Regulations 2024 (control period FY26-30); APR orders compute an incentive/penalty for distribution loss against target. Sharing percentage not yet read.
- **Grants:** Union Cabinet, 4 Nov 2026: Rs 14,500 Cr VGF for 92 GWh storage (30 GWh BESS), grid-scale only; no distribution-transformer-level grant found.
- **Not found:** transformer-wise residential losses (BEE FY24 audit), rural feeder SAIDI, household inverter ownership.

## User-story checks, 2026-12-04

- **Overload share of DT failures:** no sourced percentage. The "29.09%" in the Grid Reliability Research Plan comes from a study of 612 *power* transformers, not distribution transformers. Indian DT studies name overloading as the main cause (Singh & Singh, IEEE 2010), a Gujarat study found insulation failure from low voltage and internal faults leading. Owner's research lists overload, phase imbalance and loose connections, lightning and surges, oil and insulation deterioration, and repair quality, without shares. Handled as a range (run queue #1).
- **Repair time:** BESCOM keeps 7,560 buffer DTs "to replace failed transformers within 24 hours, both in urban and rural areas" (KERC Tariff Order 2023, APR FY22). Other states: 24 h urban / 48 h rural (Telangana SoP 2016, JERC 2009). `dt_failure_repair_hours: 24`.
- **Voltage limit:** ±6% LT is the common benchmark (CEA rules, UERC draft); KERC's own clause not read (Scribd copy of KERC Conditions of Supply not readable).
- **CSTEP field survey (2020, via Citizen Matters):** of 707 BESCOM transformers surveyed, 40% were unmetered and 49% of meters defective or inaccessible; BESCOM spent Rs 145 Cr replacing faulty transformers in 2017-18. Supports the value of transformer-level metering.
- **Smart meters in BESCOM:** urban rollout from Feb 2025, ~15-30k installed; mandatory for new rural connections from July 2025. Per-home DR verification through smart meters is not yet possible at scale; LEO's transformer sensors are the verification route.
- **ESMI (Prayas):** minute-wise voltage and outage data at 400+ sites, some in Karnataka (Nakre village, Udupi), on watchyourpower.org and Harvard Dataverse; candidate for checking low-voltage and outage hours.
- **CEEW DF roadmap (June 2026):** a DF market needs revenue stacking across six streams (capacity, energy, ancillary, emergency, distribution-level congestion, RE integration); distribution-level flexibility is paid as location-specific per-kW availability payments (GB contracted 9 GW of local flexibility in 2025). Recommends: DFPO penalties proportionate to the returns discoms earn on network capex; discoms to publish location-specific congestion data and the value of deferred upgrades; mandatory non-wires-alternative assessment for capex above a threshold; a grant-based national demonstration fund covering storage-as-a-service. These are proposals; none exists in Karnataka yet.

### Grid-scale BESS tariffs (press reports, read 2026-12-04; primaries not opened)
- KPTCL 500 MW/1 GWh standalone BESS tender (2025): 350 MW/700 MWh awarded at Rs 2.49-2.54 L/MW-month (pv-magazine India, Powerline, Saur Energy; reports disagree on which bidder got 2.49).
- IEEFA-JMK (May 2026): 10.4 GW of standalone BESS allocated in 2025; lowest 2-hour tariff Rs 1.48 L/MW-month; benchmark Rs 2.3 L. GUVNL Phase VII Rs 1.85-1.89 L; MSEDCL 2026 Rs 2.38 L/MW-month.
- Energy Storage Obligation: MoP order 22 July 2022, 1% (FY24) to 4% (FY30). A Mercom headline says it was removed in the 2024 RCO revision. Not resolved.

### Owner's research, 2026-12-04 (round 5)
- **BESCOM network:** 2,03,803 DTs, 92.41 lakh consumers (70.30% domestic), about 45 consumers (about 32 homes) per DT system-wide, including IP-set DTs (BESCOM Citizen's Charter). Standard ratings are 25/63/100/250/500 kVA: 25 and 63 kVA dominate rural and agricultural feeders, 100-500 kVA urban Bengaluru. The rating mix by division is not public (it is in RDSS DPRs); CSTEP's audit found BESCOM's asset registers do not match field counts. Model: rural 63 kVA/100 homes and urban 100 kVA/150 homes are above the average homes per DT (both are deliberately stressed DTs).
- **DT prices (BESCOM SR, 11 kV/433 V Al, BEE 5-star incl. taxes/F&I):** 25 kVA Rs 1,04,390; 63 kVA Rs 1,79,782; 100 kVA Rs 2,18,592; 250 kVA Rs 5,30,910. There is no 160 kVA (BESCOM steps 100 -> 250). Pole structure: 25/63/100 kVA Rs 28,518-39,271; 100/300 kVA Rs 33,723-46,150; erection labour Rs 5,361. Estimate overheads: 2% transport, 2% contingency, 18% GST on labour. The released healthy unit goes back to stores and is redeployed; TRC refurbishment lump sums are Rs 30,025 (63 kVA) and Rs 33,707 (100 kVA). Used: net upgrade 63 -> 100 kVA about Rs 45,900; 100 -> 250 kVA about Rs 3.72 L (economics.yaml dt_augmentation_rs_by_kva).
- **Home EV charging:** CSTEP 2024 covers Kolkata, Pune, Coimbatore and Patna, not Bengaluru, and samples EV users rather than households. There is no Bengaluru household share, charger kW or plug-in time. e-2Ws are more than 85% of Bengaluru's projected 2030 EV fleet (CSTEP Bengaluru 2030). The socket is 15 A (3.3 kW capacity), but the e-2W charger's own draw is not sourced (Claude's understanding: about 0.5-1 kW; verify against a charger spec). Ather rider data (dated): 72% charge at home, mostly 19:00-06:00.
- **TPDDL BDR rewards (TPDDL BDR overview/FAQs):** Rs 50 or Rs 100 per event (vouchers or money) for at least a 10% cut below baseline ("high 10 of 10"), capped at Rs 1,000 a season, with no sign-up bonus, plus lucky draws; 3-4 events a month. The AEEE whitepaper mentions a one-time enrolment bonus (amount blank), which conflicts with this.
- **BESCOM field action and KERC SoP:** voltage complaints are met by phase rebalancing or off-circuit tap adjustment where fitted. Under IS 1180, DTs up to 100 kVA generally have no taps; larger units carry +2.5% to -5% HV taps. SoP: 7 days where no network work is needed (10 days for rural voltage, Citizen's Charter); 120 days where it is; failed DT replaced in 24 h urban / 72 h rural. Compensation claims under Sec. 57 are almost never filed. Model: bescom_fixes uses rebalancing only, no tap.
- **Energy Storage Obligation:** the MoP order of 22 July 2022 counted storage charged at least 85% from RE, and the Aug 2023 National Framework allows ESS as a distribution asset. The RCO notifications (Oct 2023; S.O. 4421(E), 27 Sept 2025) removed the separate ESO. Four RCO buckets total 29.91% (FY25) rising to 43.33% (FY30); battery discharge of rooftop solar counts toward DRE/RCO, but that solar counts anyway, so storage adds no separate compliance value. Secondary sources (Senseible, EnerTsoL); primaries not opened.

### Owner's research, 2026-12-04 (round 5b: e-scooters, small inverters, small DTs)
- **E-scooter charger draw:** Ather 450X/Rizta portable 450-700 W, Ather Duo home charger 700-900 W on a 6 A socket (atherenergy.com blog; bikedekho specs; Ather store lists the Duo at Rs 9,999, 700 W). Ola S1 X/Air 500 W portable, S1 Pro 750 W portable, optional 1,350 W fast charger (bikewale, carbike360). TVS iQube 650 W or 950 W portable (tvsmotor.com; a Scribd spec sheet; aftermarket 58 V 10 A unit ~580-650 W). Used: `r3_urban_ev2w` at 0.75 kW x 3 h sits inside this range; no rerun needed.
- **Small hybrid inverter + pack (retail listings, not quotes):** 5 kW hybrid + 5.12 kWh LiFePO4 Rs 1.50-2.25 L (solaragency.in; livsol.store Rs 1,66,800 IP65 combo; Vigood Solartek Luminous combo Rs 2,24,999, 3,000 cycles). 8 kW hybrid + 10.24 kWh Rs 2,83,900 single-phase, Rs 3,42,660 three-phase (livsol.store). Standalone 8 kW 48 V hybrid inverter about Rs 1,20,750 (devsolenergy.com; the cited URL names a 5 kW product, so the model is to be checked). Used: small-village case at Rs 1,20,750 per inverter unit, up to 8 kW per unit (one per phase); pack price kept at the Rs 5,000/kWh second-life assumption.
- **Homes per small DT:** rural domestic DTs are 16/25/63/100 kVA; utilities typically connect 25-50 homes to 25 kVA and 80-150 to 63 kVA (heavengreenenergy.com, electrical-equipment-factory.com blogs: secondary, not utility data). Used: small village of 40 homes on 25 kVA (`eval/scenarios_r3/r3_village25.yaml`); our 63 kVA/100 homes rural case sits in the quoted range.

### Owner's research, 2026-12-05 (regulated returns, financing norms, market hurdle)

Secondary summaries; clause numbers of the 2024 regulations not confirmed.
- **CERC (Terms and Conditions of Tariff) Regulations 2024 (FY25-29):** base RoE 15.5% (thermal, existing transmission),
  15% (new transmission after April 2024), 16.5% (hydro), 17% (new pumped storage) (Elara Capital / InvestmentGuruIndia
  summary). RoE is grossed up for income tax / MAT (CERC Petition 577/TT/2025; IITK summary). December 2025 draft Second
  Amendment: supplementary tariff for storage co-located with regulated stations, no separate headline RoE (Norton Rose).
- **CERC RE Tariff Regulations 2024 (draft summary):** normative RoE 14% (14.5% small hydro); interest on loan = 1-year
  SBI MCLR (6-month lookback) + 200 bp; loan tenure 15 years (12 in earlier frameworks) (IITK summary; BESCOM comments).
- **Debt:equity 70:30** normative (KERC SRTPV order; CERC RE 2024).
- **KERC:** normative RoE 14% on 30% equity (KERC SRTPV order; Reslink summary); working-capital interest 11.5% (SRTPV
  order). BESCOM's own RoE/WACC for FY27 is in the KERC MYT order FY26-28: not yet read.
- **Market:** Indian C&I solar equity IRRs 12-18% (12.1% conservative unlevered case; 23.6-27.9% at 70% debt) (Qbits
  Energy); ~15% equity IRR as a tariff-supported benchmark (CRISIL via Waaree). C&I BESS still scaling (EY-Parthenon).

Used (docs/results_r5.md section I): pre-tax equity IRR at 70:30, debt at 10.5-11.5% (SBI MCLR assumed ~8.5-9.5% + 200 bp:
**MCLR not checked**), 7- and 10-year loans (inside the 10-year battery life, not the 15-year norm), compared with
14-15.5% post-tax RoE grossed up at 25.17% corporate tax (= 18.7-20.7% pre-tax).

## Owner's research, 2026-12-05 (renewables, RCO, curtailment)

- **Karnataka generation by source.** KPTCL SLDC (kptclsldc.in, Load curve page) publishes daily snapshots and load-wind-solar profiles, not a public hourly archive. Peak demand 20,094 MW on 11 Sep 2026 (18,655 MW on 13 Mar 2026). Renewables are about two-thirds of installed capability and 56.4% of metered in-state generation in live snapshots (New Indian Express, 22 Sep 2026; energymap.in). Sample day, 21 Sep 2026 (16,719 MW peak at 11:00): thermal 78.35 MU, major hydel 34.40 MU, other hydel 11.76 MU, solar 32.34 MU, wind 13.55 MU. Solar is concentrated 09:00–15:00 IST. Demand peaks 06:00–09:00 and 18:00–22:00 (Down To Earth; vyqon.in).
- **RCO.** MoP S.O. 4421(E), 27 Sep 2025, under EC Act s.14(x). Total obligation: FY25 29.91%, FY26 33.01%, FY27 35.95%, FY28 38.81%, FY29 41.36%, FY30 43.33%.
  - FY27 split: wind 1.97%, hydro 1.34%, distributed RE 2.70%, other 29.94%.
  - Shortfall penalties fall under EC Act s.26(3). A shortfall can be bridged with RECs or buyout (resolven.com).
  - KERC Eleventh Amendment 2025. The draft KERC RE Procurement Regulations 2026 (Oct 2026) align with the national trajectory (elekore.com; reslink.org).
  - No public BESCOM RPO/RCO compliance scorecard was found.
- **Curtailment.** About 5% overall in late 2025 (Down To Earth). Thermal units struggle to ramp down to their 55% technical minimum. In Nov 2026 KERC dismissed solar curtailment claims and partly allowed wind claims (Mercom).
- **Midday surplus.** BESCOM handles it through tariffs and scheduling, not storage:
  - ToD tariff: day 09:00–18:00 off-peak; peaks 06:00–09:00 and 18:00–22:00.
  - Open-access banking: 8% in kind.
  - From Dec 2026, wheeled solar is set off against off-peak slots only (sunwavetech.com; vyqon.in).

## Assumptions added 2026-12-06 (round 5i-5l; verify)
| Item | Value | Status |
|---|---|---|
| Delhi-like test area: homes with AC | 30% | ASSUMPTION (verify vs Delhi household survey / TPDDL data) |
| Delhi-like test area: DT rating, unrecorded load | 160 kVA, 14.5% | Fitted so the no-LEO failure rate equals the Bengaluru urban 2.40%/yr; not a Delhi DT |
| Storage geyser standing loss when heated at midday for the next morning | 0.8 kWh/day | ASSUMPTION (verify vs BEE star-rating standing-loss limits, 15-25 L tank) |
| Geyser shift overridden (water reheated in the morning anyway) | 10% of days | ASSUMPTION |
| Geyser shift headroom | moves only while the phase's p90 forecast in the slot stays under 90% of rating | Design choice (`eval/sweep.GEYSER_HEADROOM`) |

## Research checks, 2026-12-06 (Claude web search; owner to confirm the unresolved ones)
- **Rooftop metering, Karnataka (resolved).**
  - Source: KERC (Grid Interactive DSPV Plants) Regulations 2026, notified 19.08.2026 (Gazette 24.08.2026), Reg. 4.1.1.
  - Net metering is open to all consumer categories, domestic included. Net billing and gross metering are also allowed.
  - Under net metering (Reg. 5.1), export first offsets the home's own consumption in the billing month, at retail value. Only the monthly excess is bought at the PPA tariff.
  - So a solar home's export is already credited by BESCOM; LEO's ₹2/kWh (Stream 2) comes on top of that.
  - Export tariff: KERC DSPV tariff order dated 25.08.2026, valid 25.08.2026 to 30.06.2029. Domestic 1–10 kW pays ₹3.89/kWh without subsidy. With PM Surya Ghar subsidy it pays ₹1.96 (1–2 kW), ₹2.14 (2–3 kW) or ₹2.58 (above 3 kW).
  - `economics.yaml feed_in_tariff_rs_per_kwh` moved 2.93 → 2.58. It is unused while Stream 1 is off.
- **Geyser standing loss (partly resolved).**
  - The BEE rating is kWh per 24 h at a 45 °C temperature difference.
  - Revised schedule valid 1.07.2026 to 31.12.2027, per secondary sources (evtlindia, vsctimes):
    - 15 L: 5-star ≤0.346; 1-star ≤0.507.
    - 25 L: 5-star ≤0.423 (one source only).
  - For about 18 h of storage that is roughly 0.3–0.5 kWh, so 0.8 kWh is conservative. It does not change J.8: the headroom guard was the binding limit.
- **Smart-plug / switch uptake (risk).**
  - The IGC/Tata Power trial (Khanna, Martin, Muûls; LSE summary) reports about 1% of contacted households signed up, even with a free switch.
  - The TPDDL BDR 48% figure is participation per event among already-enrolled homes, not uptake.
  - The 30% `solar_shift_share` has no Indian source. The solar shift is ₹0.1 / 0.4 / 0.9 L of the final NPV (rural / peri / urban, J.3), and most of that goes at ~1% uptake.
- **PV yield (checked).**
  - Generic India figure: ~4 kWh/kWp/day (1,400–1,600 kWh/yr). Karnataka CUF 19% gives ~4.6.
  - One Bengaluru owner log: ~4.8 over 6 months of 2023.
  - The model's ~4.0 (1,460 kWh/kWp/yr) is at the conservative end. It matters only with more rooftop solar (pv20).
- **SLDC/REMC renewables forecasts (unresolved).**
  - Generators must send day-ahead forecasts to the SLDC under the KERC DSM Regulations 2026 (gazetted 22.06.2026).
  - No public posting was found; kptclsldc.in has a REMC tab. Only J.7, an optional item, depends on this.
- **BESCOM domestic tariff (unresolved).**
  - The KERC retail tariff order of 27.03.2025 (FY26–FY28) could not be fetched (403).
  - Aggregator sites contradict each other (flat ₹5.80–5.90, or slabs).
  - Reported: fixed charge ₹145/kW (FY26), +₹5 (FY27); 56 paise/unit true-up from 1.05.2026 to 30.04.2027.
- **BESCOM domestic tariff (resolved, owner research 2026-12-06).**
  - Source: KERC order of 27.03.2025.
  - LT-1 domestic energy charge: flat 580 paise/unit in FY26 and FY27 (575 in FY28).
  - Fixed charge: ₹145/kW-month (FY26), ₹150 (FY27).
  - No time-of-day tariff for homes.
  - `economics.yaml retail_rs_per_kwh` moved 8.0 → 5.8. It only feeds the retail revenue lost to DR, which is near zero in the final design.
- **Can a smart plug control the shifted loads? (web check 2026-12-06)**
  - Pumps: 16 A Wi-Fi plugs are sold for 1 HP pumps. Cheap relays are not rated for repeated motor starts, so a float controller driving a contactor is more robust.
  - Washing machines: cutting and restoring power does not start a wash. It works only with auto-restart machines and a plug set to restore its last state; otherwise it is a delay-start habit.
  - E-scooters: Ather owners schedule charging with smart plugs, and the charger stops itself when full. It works only if the scooter is home at midday.
  - Sources: studiomatrx smart-plug guide; Bajaj auto-restart; TP-Link community; smarthousegears Smarteefi review; EQL pump plug; Ather forum and FAQ.
