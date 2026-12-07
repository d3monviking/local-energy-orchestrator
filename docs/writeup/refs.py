"""Bibliography for the write-up. Keys are cited with cite("key"); numbers are assigned in order of
first citation. Each entry says how it was used: PRIMARY = the regulator's, utility's, exchange's or
author's own document, opened and read; SECONDARY = a summary, press report or retail listing, used
only where no primary was available. docs/sources.md records what each document actually says."""

P = "<span class='ok'>Primary.</span> "
S = "<span class='verify'>Secondary.</span> "

REFS = {
    "brief": P + "Yuva Yodha Energy Tech Hackathon, “Grid Reliability: Renewable Intermittency — making clean power dependable, neighbourhood by neighbourhood”, problem statement, 2026.",
    # ---- BESCOM, KERC, CEA, MoP, CERC (primary documents)
    "bescom_dt": P + "BESCOM, “Transformer information” page (failures by year, 2019-20 to 2025-26), https://bescom.karnataka.gov.in/50/transformer-details/kn ; and BESCOM's monthly “Distribution Transformers” workbook, sheet “District wise Distribution Transformer failure details of March-2026”.",
    "bescom_audit": P + "BESCOM, Annual Energy Audit Report FY 2022-23 (East Coast Sustainable Pvt Ltd, June 2023, under BEE's PAT scheme): T&D loss 9.28%; Hoskote division 12.79%. https://www.beeindia.gov.in/WriteReadData/RTF1984/RTF-PDF-44ae90a0e385eec5_1775546166.pdf",
    "kerc_to23": P + "KERC, Tariff Order 2023 for BESCOM: Chapter 4 (APR FY22: 35,987 failed transformers, repair and replacement cost, 24-hour replacement buffer stock) and Chapter 5 (ARR FY24: “around 50% of DTCs are metered, in which only 40% of them are audited”).",
    "kerc_dfdsm": P + "KERC (Framework for Demand Flexibility and Demand Side Management) Regulations, 2026, notification KERC/DF/DSM/2025-26/1719, 10.03.2026, Karnataka Gazette: DFPO 0.5% (FY27) to 2.0% (FY30) of peak, reg. 3.4(c); incentive/disincentive ₹0.20 Cr per MW, reg. 3.4(d); aggregators, def. 2 and reg. 3.4(e); TRC and RIM cost-effectiveness tests, regs. 4–7.",
    "kerc_to25": P + "KERC, Combined ESCOM Tariff Order, 27.03.2025: Annexure-2(b), BESCOM approved power purchase FY2026-27 (₹6.34/unit average; top-10% stack weighted ₹5.56/kWh); LT-1 domestic energy charge 580 paise/unit, no time-of-day tariff for homes.",
    "kerc_dspv": P + "KERC (Grid Interactive Distributed Solar PV Plants) Regulations, 2026 (19.08.2026), Reg. 4.1.1 and 5.1 (net metering open to domestic consumers), and the DSPV tariff order of 25.08.2026.",
    "cea_dt": P + "Central Electricity Authority, Guidelines and Best Practices for Operation and Maintenance of Distribution Transformers, March 2023 (failure causes; national target below 2% a year).",
    "cea_conn": P + "CEA (Technical Standards for Connectivity of the Distributed Generation Resources) Regulations, 2013, as amended 2019, reg. 11(6) (unintended islanding).",
    "mop_rco": P + "Ministry of Power, Renewable Consumption Obligation, S.O. 4421(E), 27 September 2025 (35.95% in FY27 rising to 43.33% in FY30).",
    "cerc_re": P + "CERC (Terms and Conditions for Tariff determination from Renewable Energy Sources) Regulations, 2024: Reg. 13 (debt:equity 70:30), interest on loan at SBI MCLR + 200 basis points, Reg. 16(2) (return on equity 14%). https://cercind.gov.in/regulations/189-Noti.pdf",
    "merc": P + "MERC (Demand Flexibility and Demand Side Management, Measurement and Verification) Regulations, 2024, gazette 19.11.2024 (the model for Karnataka's ₹0.20 Cr/MW incentive and disincentive).",
    "iex": P + "Indian Energy Exchange, Day-Ahead Market “Market Snapshot” exports, 15-minute blocks, 13 monthly files, 1 October 2025 to 2 December 2026 (every simulated day priced at its own hourly prices).",
    "ea2003": P + "The Electricity Act, 2003, Sections 12–14.",
    "dpdp": P + "Digital Personal Data Protection Act, 2023.",
    "trai": P + "TRAI, Telecom Commercial Communications Customer Preference Regulations, 2018 (DLT registration).",
    # ---- surveys and pilots (primary reports)
    "clasp": P + "CLASP, Residential Energy Consumption Patterns and Appliance Ownership in India: Insights from a 2024 Household Survey, May 2026 (hosted by BEE). https://beeindia.gov.in/WriteReadData/L45218/2878513814676762.pdf",
    "aeee": P + "AEEE, Roadmap for Demand Flexibility in India, 2021: Tata Power-DDL behavioural DR, 2,044 enrolled, 48% participation per event, 0.5 kW per participant; BYPL pilots.",
    "igc": P + "A. Khanna, R. Martin, M. Muûls, automated appliance switching with Tata Power smart-meter customers in Delhi and Mumbai, International Growth Centre working paper, September 2024 (sign-up ~1% of invited; switch-off events cut appliance use 60–69%).",
    "teri": P + "TERI, Policy brief: Building India's Market for Second-Life Batteries (repurposed systems need a 30–50% price advantage over new).",
    "prayas_load": S + "Prayas (Energy Group), “Electricity load patterns” (eMARC smart-meter insights, Pune): evening peak per household 200–350 W, ~600 W with air conditioning. https://energy.prayaspune.org/our-work/article-and-blog/electricity-load-patterns",
    # ---- secondary sources (summaries, press, listings)
    "cerc_tr24": S + "CERC (Terms and Conditions of Tariff) Regulations, 2024: base return on equity 15.5% (thermal, existing transmission), grossed up for income tax; read through analyst summaries, clause not opened.",
    "ci_solar": S + "Indian C&I solar equity returns 12–18% (Qbits Energy analysis; CRISIL benchmark via Waaree).",
    "dte": S + "Down To Earth, reports on Karnataka's early-evening peak and ~5% renewable curtailment in late 2025.",
    "listings": S + "Equipment prices from Indian dealer quotations and listings: Deye SUN-50K-SG01HP3 three-phase hybrid inverter (₹4,76,060; 100% unbalanced output); Socomec ATyS R 4P motorised changeover (₹74,640 at 160 A, ₹1,20,435 at 400 A); 16 A smart plugs (~₹1,050). Second-life LFP at ₹5,000/kWh is our assumption.",
    # ---- standards and protocols
    "ieee_c5791": P + "IEEE Std C57.91, Guide for Loading Mineral-Oil-Immersed Transformers (thermal model and ageing acceleration factor).",
    "ipmvp": P + "Efficiency Valuation Organization, International Performance Measurement and Verification Protocol (IPMVP), Option C.",
    "dlms": P + "IS 16444 (smart meters); IS 15959 / IEC 62056 (DLMS/COSEM).",
    "lorawan": P + "LoRa Alliance, LoRaWAN Regional Parameters (IN865–867).",
    "mqtt": P + "OASIS, MQTT Version 5.0.",
    "sunspec": P + "SunSpec Alliance, SunSpec Modbus information models for inverters and storage.",
    "iec62116": P + "IEC 62116 (anti-islanding test procedure); IEEE 1547-2018.",
    "cim": P + "IEC 61968 / IEC 61970 Common Information Model.",
    "openadr": P + "OpenADR Alliance, OpenADR 2.0 / 3.0; IEEE 2030.5.",
    "beckn": P + "India Energy Stack (Ministry of Power, REC): Beckn protocol, W3C Decentralized Identifiers and Verifiable Credentials.",
    # ---- methods and tools
    "huang": P + "K. Huang et al., “Real-Time Peer-to-Peer Energy Trading for Multi-Microgrids: Improved Double Auction Mechanism and Prediction-Free Online Trading Approach”, arXiv:2510.02985, 2025.",
    "li_linucb": P + "L. Li, W. Chu, J. Langford, R. Schapire, “A contextual-bandit approach to personalized news article recommendation”, WWW 2010.",
    "pandapower": P + "L. Thurner et al., “pandapower — an open-source Python tool for convenient modeling, analysis, and optimization of electric power systems”, IEEE Trans. Power Systems, 2018.",
    "pvlib": P + "W. F. Holmgren, C. W. Hansen, M. A. Mikofski, “pvlib python: a python package for modeling solar energy systems”, JOSS, 2018.",
    "lightgbm": P + "G. Ke et al., “LightGBM: A Highly Efficient Gradient Boosting Decision Tree”, NeurIPS 2017.",
    "openmeteo": P + "Open-Meteo historical weather and forecast APIs. https://open-meteo.com/",
    "osm": P + "OpenStreetMap contributors; G. Boeing, “OSMnx”, 2017.",
}
