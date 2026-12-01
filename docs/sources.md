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

## Search summary only (the page was not opened in full)

| figure | source | what it says |
|---|---|---|
| Transformer failure rate, BESCOM | Deccan Herald, 11 Apr 2022, "More transformers fail despite Bescom's monitoring claims". https://www.deccanherald.com/india/karnataka/bengaluru/more-transformers-fail-despite-bescom-s-monitoring-claims-1099576.html | 6.96% in 2018-19, 7.5% in 2020-21, 7% in 2021-22 (to February). A later Deccan Herald piece gives 7.52% and 7.9% for 2020-21 and 2021-22. Rs 83.95 crore spent repairing failed transformers in 2020-21. |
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

1. **Per-home load.** Hoskote's simulated 301 kWh/month and 1.1 kW worst-day peak per home are 2 to 3 times what the surveys support for a peri-urban area.
2. **But transformers do fail.** BESCOM's reported failure rate is about 7% a year, and officials attribute about three quarters of failures to extra load from unauthorised connections, which no per-consumer survey counts. The baseline's 5.8% a year in the scenario is the same order of magnitude, so its outcome is plausible even though its per-home inputs are not.
3. **Homes per transformer, ratings and overload percentages remain open.** The CAG audit shows BESCOM does not have reliable per-transformer consumer data. The next sources to try: BESCOM's annual energy audit report, KERC filings, and a Karnataka Legislature answer on overloaded transformers.
