"""eval/sweep.py — year-sampled, multi-configuration evaluation.

Produces the evidence behind the reliability metrics (Architecture §15.3,
M1-M5) and the unit economics (eval/economics.py): the same world, the
same weather, the same outage schedule and the same household behaviour,
replayed under several configurations:

    baseline   no LEO: no battery, no DR, no backup circuit
    dr_only    LEO software only: forecasts + DR offers, no storage
    leo_15     three 15 kWh / 7.5 kW second-life blocks + DR + backup
    leo_30     three 30 kWh / 15 kW blocks + DR + backup
    leo_45     three 45 kWh / 22.5 kW blocks + DR + backup

Sampling: one week per month (days 8-14) across the simulated year, so
every season is represented and annual totals are 365/84 x the sample.

Honesty rules, because these numbers go in front of judges:
  * The load forecast is retrained per fold with the evaluated weeks
    (+-1 day) held out, so no forecast is scored on data it was fitted to.
  * LEO decides from what it could know: the day-ahead forecast, the
    busbar CT/voltage sensors and far-end voltage sensors (last reading).
    Household truth (persona, true load) only drives the simulated world.
  * DR has rebound: half of each household's reduced energy comes back in
    the two hours after the window (REBOUND_FRACTION, verify).
  * Offer fatigue: at most one offer per household per sampled week,
    standing in for the 4-per-month cap in cloud/dr_engine/selection.py.

Each worker owns one (configuration, week): the battery's state of
charge, the transformer's top-oil temperature and DR offer history carry
from day to day within the week. Results land in Postgres (eval_day).

Usage:
    python -m eval.sweep --sweep-id smoke --months 4          # one week
    python -m eval.sweep --sweep-id year                       # all 12
"""

from __future__ import annotations

import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import argparse
import copy
import json
import math
import multiprocessing as mp
import pickle
import time
import warnings
from datetime import date as date_cls, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pandapower as pp
import psycopg2
import psycopg2.extras

warnings.filterwarnings("ignore")

from world.feeder import build_feeder, load_scenario
from world.weather import fetch_scenario_weather, to_15min
from world.outages import generate_outage_schedule, to_dataframe as outages_to_dataframe
from gateway.network_model import build_pandapower_net, run_power_flow, compute_phase_limits, get_bus_index
from gateway.forecast.run import forecast_phase_net_load_kw
from gateway.orchestrator.planner_shave import plan_day, in_window, DISCHARGE_WINDOW_IST
from gateway.controller import DEFAULT_POLICY, SOC_BACKUP_FLOOR, BlockSpec, live_decision, pre_outage_reserve_soc
from gateway.outage import MAX_CURRENT_A_BY_PRIORITY, PRIORITY_BY_CRITICAL_CLASS
from cloud.dr_engine.linucb import LinUCB, choose_level, build_feature_vector, LEVELS
from sim.personas import respond_to_offer
from sim.loop import build_true_load, train_forecast_inputs, db_connect, V_RUPEES_PER_KWH

PHASES = ["R", "Y", "B"]
LETTER = {"R": "a", "Y": "b", "B": "c"}
IST = pd.Timedelta(hours=5, minutes=30)
DT_H = 0.25

SOC_MIN, SOC_MAX, EFF = 0.15, 0.90, 0.92

TRIP_THRESHOLD_PCT = 100.0    # same fuse model as sim/loop.py
TRIP_CONSECUTIVE = 4
TRIP_REPAIR_INTERVALS = 8

REBOUND_FRACTION = 0.5        # (verify) share of DR-reduced energy consumed after the window
REBOUND_INTERVALS = 8
DR_WINDOW_INTERVALS = 8       # 2-hour events
DR_SEARCH_IST = (17.0, 21.0)  # window may start anywhere in this range
# DR is a scarce resource (offer fatigue, flat Rs 25-100 payouts) and DFPO
# pays for kW at the peak instant, so events are called only on the most
# stressed days: forecast evening peak >= ~1.5x the transformer rating,
# the top ~5% of days (~20 events/yr) - a DFPO peak season.
DR_EVENT_MIN_PEAK_KW = 140.0
MONTHLY_OFFER_CAP, MIN_DAYS_BETWEEN_OFFERS = 4, 3  # cloud/dr_engine/selection.py
HOLDOUT_FRAC = 0.10
# Appliance-based DR response (configs with dr_appliance): the persona decides WHETHER a home accepts
# (sim/personas.py); WHAT it cuts follows the appliances running in the window (world/households.py
# parts). Shiftable loads (pump, washer, EV charging) are run after the window in full; cooling (AC,
# cooler) is turned down by a share; the rest (lights, fans, TV, fridge, business) barely moves.
APP_COOL_CUT = {"price_sensitive": 0.6, "already_flexible": 0.6, "comfort_first": 0.3,
                "non_responsive": 0.3, "small_business": 0.0}   # 0.6: IGC Tata Power AC trial, 60-69% appliance cut; the others ASSUMPTION
APP_COMFORT_HOT_C = 30.0      # ASSUMPTION: a comfort-first home keeps its AC on above this window temperature
APP_OTHER_CUT = 0.05          # ASSUMPTION: lights/TV switched off by an engaged home, ~5% of the rest
APP_REBOUND = {"shift": 1.0, "cool": 0.2, "other": 0.0}   # shifted loads run later in full; cooling rebound 20% (smart_dr.rebound_frac)

from eval.thermal import LOSS_RATIO, N_EXP, TO_RISE_R, aging_step

PRICE_K = float(os.environ.get("SWEEP_PRICE_K", "10.0"))   # kW per Rs/kWh; chosen on year_r2_px: k=10 with peak days shaved gave the best system NPV (-3.49 L vs -6.67 L at k=0)
PRICE_FILE = Path("eval/data/iex_dam_hourly.csv")
PEAK_DAY_PCT = float(os.environ.get("SWEEP_PEAK_DAY_PCT", "20"))   # % of days kept for pure peak shaving

CONFIGS = {
    "baseline": {"battery": None, "dr": False, "label": "No LEO"},
    "dr_only": {"battery": None, "dr": True, "label": "LEO software + DR, no storage"},
    "leo_15": {"battery": (15.0, 7.5), "dr": True, "label": "LEO, 3 x 15 kWh blocks"},
    "leo_30": {"battery": (30.0, 15.0), "dr": True, "label": "LEO, 3 x 30 kWh blocks"},
    "leo_45": {"battery": (45.0, 22.5), "dr": True, "label": "LEO, 3 x 45 kWh blocks"},
    # Same energy, quarter-C inverters: peak shaving spreads the energy over
    # ~5 evening hours, so a smaller (cheaper) inverter may lose little.
    "leo_30_c4": {"battery": (30.0, 7.5), "dr": True, "label": "LEO, 3 x 30 kWh, 7.5 kW inverters"},
    "leo_45_c4": {"battery": (45.0, 11.25), "dr": True, "label": "LEO, 3 x 45 kWh, 11 kW inverters"},
    # One 15 kW inverter per phase costs the same Rs 1.2 L as a 7.5 kW one
    # (research: 7.5-15 kW units ~Rs 1.2 L each), so use all of it.
    "leo_45_15": {"battery": (45.0, 15.0), "dr": True, "label": "LEO, 3 x 45 kWh, 15 kW inverters"},
    "leo_60_15": {"battery": (60.0, 15.0), "dr": True, "label": "LEO, 3 x 60 kWh, 15 kW inverters"},
    # Automated DR: smart pump relays (daily shift to midday) and smart AC
    # controllers (curtailment on DFPO event days), on top of SMS DR.
    "smart_only": {"battery": None, "dr": True, "smart": True, "label": "LEO software + automated DR, no storage"},
    "leo_30_15_smart": {"battery": (30.0, 15.0), "dr": True, "smart": True, "label": "LEO, 3 x 30 kWh + automated DR"},
    "leo_60_15_smart": {"battery": (60.0, 15.0), "dr": True, "smart": True, "label": "LEO, 3 x 60 kWh + automated DR"},
    # Price-aware dispatch: the plan water-fills on load + k x IEX day-ahead price (planner_shave), k in kW per Rs/kWh.
    "leo_60_15_px1": {"battery": (60.0, 15.0), "dr": True, "price_k": 1.0, "label": "LEO, 3 x 60 kWh, price-aware k=1"},
    "leo_60_15_px3": {"battery": (60.0, 15.0), "dr": True, "price_k": 3.0, "label": "LEO, 3 x 60 kWh, price-aware k=3"},
    "leo_60_15_px10": {"battery": (60.0, 15.0), "dr": True, "price_k": 10.0, "label": "LEO, 3 x 60 kWh, price-aware k=10"},
    "leo_60_15_px3pk": {"battery": (60.0, 15.0), "dr": True, "price_k": 3.0, "label": "LEO, 3 x 60 kWh, k=3, peak days shaved"},
    "leo_60_15_px10pk": {"battery": (60.0, 15.0), "dr": True, "price_k": 10.0, "label": "LEO, 3 x 60 kWh, k=10, peak days shaved"},
    "leo_60_15_px": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "label": "LEO, 3 x 60 kWh, price-aware"},
    "leo_15_15_px": {"battery": (15.0, 15.0), "dr": True, "price_k": PRICE_K, "label": "LEO, 3 x 15 kWh, 15 kW, price-aware"},
    "leo_30_15_px": {"battery": (30.0, 15.0), "dr": True, "price_k": PRICE_K, "label": "LEO, 3 x 30 kWh, 15 kW, price-aware"},
    "leo_45_15_px": {"battery": (45.0, 15.0), "dr": True, "price_k": PRICE_K, "label": "LEO, 3 x 45 kWh, 15 kW, price-aware"},
    "leo_90_15_px": {"battery": (90.0, 15.0), "dr": True, "price_k": PRICE_K, "label": "LEO, 3 x 90 kWh, 15 kW, price-aware"},
    "leo_60_10_px": {"battery": (60.0, 10.0), "dr": True, "price_k": PRICE_K, "label": "LEO, 3 x 60 kWh, 10 kW, price-aware"},
    "leo_45_15_pxg": {"battery": (45.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "label": "LEO, 3 x 45 kWh, price-aware, rating guard"},
    "leo_60_15_pxg": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "label": "LEO, 3 x 60 kWh, price-aware, rating guard"},
    "leo_90_15_pxg": {"battery": (90.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "label": "LEO, 3 x 90 kWh, price-aware, rating guard"},
    "leo_60_15_pxg85": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": 0.85, "label": "LEO, 3 x 60 kWh, price-aware, guard at 85% of rating"},
    "leo_90_15_pxg85": {"battery": (90.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": 0.85, "label": "LEO, 3 x 90 kWh, price-aware, guard at 85% of rating"},
    "dr_system": {"battery": None, "dr": True, "dr_system": True, "label": "LEO software + DR on system-peak evenings, all homes offered"},
    "leo_60_15_drsys": {"battery": (60.0, 15.0), "dr": True, "dr_system": True, "label": "LEO, 3 x 60 kWh + DR on system-peak evenings"},
    "dr_system16": {"battery": None, "dr": True, "dr_system": True, "dr_sys_16": True, "label": "DR on the 16 dearest evenings a year (pilot-sized), all homes offered"},
    # Appliance-based DR (dr_appliance): the cut follows what each home has running (APP_* above).
    "dr_only_app": {"battery": None, "dr": True, "dr_appliance": True, "label": "LEO software + appliance-based DR on transformer-stress days"},
    "dr_system16_app": {"battery": None, "dr": True, "dr_system": True, "dr_sys_16": True, "dr_appliance": True, "label": "Appliance-based DR on the 16 dearest evenings a year, all homes offered"},
    "dr_system_app": {"battery": None, "dr": True, "dr_system": True, "dr_appliance": True, "label": "Appliance-based DR on system-peak evenings, all homes offered"},
    "leo_60_15_app": {"battery": (60.0, 15.0), "dr": True, "dr_appliance": True, "label": "LEO, 3 x 60 kWh + appliance-based DR"},
    "leo_45_15_app": {"battery": (45.0, 15.0), "dr": True, "dr_appliance": True, "label": "LEO, 3 x 45 kWh + appliance-based DR"},
    "leo_30_15_app": {"battery": (30.0, 15.0), "dr": True, "dr_appliance": True, "label": "LEO, 3 x 30 kWh + appliance-based DR"},
    "leo_45_15_nodr": {"battery": (45.0, 15.0), "dr": False, "label": "LEO, 3 x 45 kWh, no DR"},
    "leo_60_15_nodr": {"battery": (60.0, 15.0), "dr": False, "label": "LEO, 3 x 60 kWh, no DR"},
    "leo_45_15_pxg_app": {"battery": (45.0, 15.0), "dr": True, "dr_appliance": True, "price_k": PRICE_K, "rating_guard": True, "label": "LEO, 3 x 45 kWh, price-aware with rating guard + appliance DR"},
    # DR triggered from the p90 forecast at 90% of the rating (dr_trigger_p90), appliance-based response.
    "dr_only_app90": {"battery": None, "dr": True, "dr_appliance": True, "dr_trigger_p90": True, "label": "Appliance DR, p90 trigger at 90% of rating, no storage"},
    "leo_60_15_app90": {"battery": (60.0, 15.0), "dr": True, "dr_appliance": True, "dr_trigger_p90": True, "label": "LEO, 3 x 60 kWh + appliance DR, p90 trigger"},
    "leo_45_15_app90": {"battery": (45.0, 15.0), "dr": True, "dr_appliance": True, "dr_trigger_p90": True, "label": "LEO, 3 x 45 kWh + appliance DR, p90 trigger"},
    "leo_30_15_app90": {"battery": (30.0, 15.0), "dr": True, "dr_appliance": True, "dr_trigger_p90": True, "label": "LEO, 3 x 30 kWh + appliance DR, p90 trigger"},
    "leo_60_15_pxg_app90": {"battery": (60.0, 15.0), "dr": True, "dr_appliance": True, "dr_trigger_p90": True, "price_k": PRICE_K, "rating_guard": True, "label": "LEO, 3 x 60 kWh, price-aware with rating guard + appliance DR, p90 trigger"},
    "leo_45_15_pxg_app90": {"battery": (45.0, 15.0), "dr": True, "dr_appliance": True, "dr_trigger_p90": True, "price_k": PRICE_K, "rating_guard": True, "label": "LEO, 3 x 45 kWh, price-aware with rating guard + appliance DR, p90 trigger"},
    # Small village (25 kVA, ~8 kW per phase): battery scaled with the rating (60 kWh / 15 kW on 63 kVA -> 24 kWh / 6 kW).
    "leo_24_6": {"battery": (24.0, 6.0), "dr": True, "label": "LEO, 3 x 24 kWh, 6 kW inverters"},
    "leo_16_6": {"battery": (16.0, 6.0), "dr": True, "label": "LEO, 3 x 16 kWh, 6 kW inverters"},
    "leo_24_6_px": {"battery": (24.0, 6.0), "dr": True, "price_k": PRICE_K, "label": "LEO, 3 x 24 kWh, 6 kW, price-aware"},
    "leo_24_6_pxg": {"battery": (24.0, 6.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "label": "LEO, 3 x 24 kWh, 6 kW, price-aware, rating guard"},
    "leo_24_6_pxg_app90": {"battery": (24.0, 6.0), "dr": True, "dr_appliance": True, "dr_trigger_p90": True, "price_k": PRICE_K, "rating_guard": True, "label": "LEO, 3 x 24 kWh, 6 kW, rating guard + appliance DR, p90 trigger"},
    # charge_cap: charging held under the rating (plan + live), see gateway/controller.py live_decision.
    "leo_24_6_cc": {"battery": (24.0, 6.0), "dr": True, "charge_cap": True, "label": "LEO, 3 x 24 kWh, 6 kW, charging capped at rating"},
    "leo_16_6_cc": {"battery": (16.0, 6.0), "dr": True, "charge_cap": True, "label": "LEO, 3 x 16 kWh, 6 kW, charging capped at rating"},
    "leo_24_6_px_cc": {"battery": (24.0, 6.0), "dr": True, "price_k": PRICE_K, "charge_cap": True, "label": "LEO, 3 x 24 kWh, 6 kW, price-aware, charging capped"},
    "leo_24_6_pxg_cc": {"battery": (24.0, 6.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "charge_cap": True, "label": "LEO, 3 x 24 kWh, 6 kW, rating guard, charging capped"},
    "leo_60_15_cc": {"battery": (60.0, 15.0), "dr": True, "charge_cap": True, "label": "LEO, 3 x 60 kWh, charging capped at rating"},
    "leo_60_15_px_cc": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "charge_cap": True, "label": "LEO, 3 x 60 kWh, price-aware, charging capped"},
    "leo_60_15_pxg_cc": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "charge_cap": True, "label": "LEO, 3 x 60 kWh, rating guard, charging capped"},
    # Final recommended design (round 5): price-aware with rating guard, charging capped, appliance DR on the p90 trigger.
    # Guard on ordinary days only; forecast peak days are plain shave (round 5b, after seed 7 showed the
    # guard under-protects heavy DTs when the p50 forecast is low).
    "leo_60_15_pxgd": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True, "label": "LEO, 3 x 60 kWh, price-aware with rating guard on ordinary days, plain shave on peak days"},
    # solar_shift (RE alignment, 2026-12-05): enrolled homes' shiftable load (pump, washer, EV) that would run in the
    # evening is moved every day into the 2 h midday slot with the most forecast surplus (smart plug / timer).
    "leo_60_15_pxgd_sun": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                           "solar_shift": True, "label": "LEO, pxgd + daily shift of flexible loads into the solar hours"},
    "leo_60_15_pxgd_sun_ac": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                              "solar_shift": True, "smart_ac": True,
                              "label": "LEO, pxgd + solar-hours shift + smart AC controllers on DR event days"},
    # night_charge: on days the next night's IEX price (00-05:30 IST) is below the next midday's, the block charges in
    # the cheapest night hours instead (it then starts the day full and the midday charge tops up only). It leaves room
    # for the forecast rooftop export of the phase and never lifts a phase above its rating (or guard) at night.
    "leo_60_15_pxgd_sun_nc": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                              "solar_shift": True, "night_charge": True,
                              "label": "LEO, pxgd + solar-hours shift + night charging when the night is cheaper"},
    # Community islanding (2026-12-07): when the grid is down on a phase (upstream outage or load shedding), the block
    # islands the DT's LV network and serves every home an essential supply, capped per home at island_kw_home (lights,
    # fans, phone, TV; the cap enforced by the home's smart meter load limit), after the critical premises, down to the
    # backup floor. Before an announced cut the block holds charge for it too.
    "leo_60_15_pxgd_sun_nc_isl": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True,
                                  "guard_offpeak": True, "solar_shift": True, "night_charge": True, "island_kw_home": 0.15,
                                  "label": "LEO final design + islanded essential supply (150 W/home) in outages"},
    "leo_60_15_pxgd_sun_nc_isl300": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True,
                                     "guard_offpeak": True, "solar_shift": True, "night_charge": True, "island_kw_home": 0.30,
                                     "label": "LEO final design + islanded essential supply (300 W/home) in outages"},
    # charge_cap on the final design (round 6): on forecast peak days the guard is off, so midday charging was
    # unlimited and on stressed DTs (midday load near the rating) it added overload; cc holds charging under the rating.
    "leo_60_15_pxgd_sun_nc_cc": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True,
                                 "guard_offpeak": True, "solar_shift": True, "night_charge": True, "charge_cap": True,
                                 "label": "LEO final design, charging held under the rating every day"},
    "leo_60_15_pxgd_sun_nc_isl_cc": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True,
                                     "guard_offpeak": True, "solar_shift": True, "night_charge": True, "charge_cap": True,
                                     "island_kw_home": 0.15,
                                     "label": "LEO final design, charging capped, islanded essential supply (150 W/home)"},
    "leo_60_15_pxgd_sun_nc_cc85": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True,
                                   "guard_offpeak": True, "solar_shift": True, "night_charge": True, "charge_cap": 0.85,
                                   "label": "LEO final design, charging held under 85% of the rating"},
    "leo_60_15_pxgd_sun_nc_cc85nh": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True,
                                     "guard_offpeak": True, "solar_shift": True, "night_charge": True, "charge_cap": 0.85,
                                     "night_headroom": True,
                                     "label": "LEO final design, charging under 85% of rating, the shortfall charged at night"},
    # Round 7 (standard ratings): the final design with the charge cap, sized to the DT (60 kWh + 15 kW per phase per
    # 100 kVA), with islanding, with night charging for what midday cannot take, and at 0.5x / 1.5x size.
    "r7_final": {"battery": (60.0, 15.0), "battery_per_100kva": (60.0, 15.0), "dr": True, "price_k": PRICE_K,
                 "rating_guard": True, "guard_offpeak": True, "solar_shift": True, "night_charge": True,
                 "charge_cap": True, "label": "LEO final design (charging capped at the rating), sized to the DT"},
    "r7_final_isl": {"battery": (60.0, 15.0), "battery_per_100kva": (60.0, 15.0), "dr": True, "price_k": PRICE_K,
                     "rating_guard": True, "guard_offpeak": True, "solar_shift": True, "night_charge": True,
                     "charge_cap": True, "island_kw_home": 0.15,
                     "label": "LEO final design + islanded essential supply (150 W/home), sized to the DT"},
    "r7_final_nh": {"battery": (60.0, 15.0), "battery_per_100kva": (60.0, 15.0), "dr": True, "price_k": PRICE_K,
                    "rating_guard": True, "guard_offpeak": True, "solar_shift": True, "night_charge": True,
                    "charge_cap": True, "night_headroom": True,
                    "label": "LEO final design + night charging of what midday cannot take under the rating"},
    # Stressed-DT fix (2026-12-08): on DTs whose summer afternoon is near the rating, midday charging under a cap AT the
    # rating still overloaded them (load runs above the forecast). Cap charging at 90% of the rating and charge at night
    # what midday cannot take (night_headroom); on unstressed DTs midday has room and this changes nothing.
    "r7_fix": {"battery": (60.0, 15.0), "battery_per_100kva": (60.0, 15.0), "dr": True, "price_k": PRICE_K,
               "rating_guard": True, "guard_offpeak": True, "solar_shift": True, "night_charge": True,
               "charge_cap": 0.9, "night_headroom": True,
               "label": "LEO final design, charging held to 90% of the rating, night top-up of the rest"},
    # The final design as it is live (gateway/orchestrator/design.py): the fix + islanding; and the fix at 1.5x battery
    # (rural 63 kVA, where one 50 kW inverter is bought whatever the battery).
    "r7_fix_isl": {"battery": (60.0, 15.0), "battery_per_100kva": (60.0, 15.0), "dr": True, "price_k": PRICE_K,
                   "rating_guard": True, "guard_offpeak": True, "solar_shift": True, "night_charge": True,
                   "charge_cap": 0.9, "night_headroom": True, "island_kw_home": 0.15,
                   "label": "LEO final design (fix) + islanded essential supply (150 W/home)"},
    "r7_fix_s15": {"battery": (60.0, 15.0), "battery_per_100kva": (60.0, 15.0), "battery_size": 1.5, "dr": True,
                   "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True, "solar_shift": True,
                   "night_charge": True, "charge_cap": 0.9, "night_headroom": True,
                   "label": "LEO final design (fix), 1.5x battery"},
    "r7_fix_s15_isl": {"battery": (60.0, 15.0), "battery_per_100kva": (60.0, 15.0), "battery_size": 1.5, "dr": True,
                       "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True, "solar_shift": True,
                       "night_charge": True, "charge_cap": 0.9, "night_headroom": True, "island_kw_home": 0.15,
                       "label": "LEO final design (fix), 1.5x battery, + islanding"},
    "r7_final_s05": {"battery": (60.0, 15.0), "battery_per_100kva": (60.0, 15.0), "battery_size": 0.5, "dr": True,
                     "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True, "solar_shift": True,
                     "night_charge": True, "charge_cap": True, "label": "LEO final design, half size"},
    "r7_final_s15": {"battery": (60.0, 15.0), "battery_per_100kva": (60.0, 15.0), "battery_size": 1.5, "dr": True,
                     "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True, "solar_shift": True,
                     "night_charge": True, "charge_cap": True, "label": "LEO final design, 1.5x size"},
    "leo_30_15_pxgd_sun_nc_cc": {"battery": (30.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True,
                                 "guard_offpeak": True, "solar_shift": True, "night_charge": True, "charge_cap": True,
                                 "label": "LEO final design, 3 x 30 kWh, charging held under the rating"},
    "leo_90_15_pxgd_sun_nc_cc": {"battery": (90.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True,
                                 "guard_offpeak": True, "solar_shift": True, "night_charge": True, "charge_cap": True,
                                 "label": "LEO final design, 3 x 90 kWh, charging held under the rating"},
    "leo_90_15_pxgd_sun_nc": {"battery": (90.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                              "solar_shift": True, "night_charge": True,
                              "label": "LEO final design with 90 kWh per phase (stressed DTs)"},
    # Hot-climate tests (round 5i): smart AC on top of night charging, and a half-size battery with and without it
    # (does AC curtailment replace battery kWh where evenings carry AC load?).
    "leo_60_15_pxgd_sun_nc_ac": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                                 "solar_shift": True, "night_charge": True, "smart_ac": True,
                                 "label": "LEO final (pxgd + solar shift + night charging) + smart AC controllers"},
    "leo_30_15_pxgd_sun_nc": {"battery": (30.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                              "solar_shift": True, "night_charge": True, "label": "LEO final design, 3 x 30 kWh"},
    "leo_30_15_pxgd_sun_nc_ac": {"battery": (30.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                                 "solar_shift": True, "night_charge": True, "smart_ac": True,
                                 "label": "LEO final design, 3 x 30 kWh + smart AC controllers"},
    "leo_60_15_pxgd_sun_nc_gy": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                                 "solar_shift": True, "night_charge": True, "geyser_shift": True,
                                 "label": "LEO final design + storage geysers heated in the midday slot"},
    # p90 trigger (fires with a battery when the p90 forecast after the plan tops 90% of the rating, top-20% days).
    "leo_60_15_pxgd_sun_nc_acp90": {"battery": (60.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                                    "solar_shift": True, "night_charge": True, "smart_ac": True, "dr_trigger_p90": True,
                                    "label": "LEO final design + smart AC, p90 DR trigger"},
    "leo_30_15_pxgd_sun_nc_acp90": {"battery": (30.0, 15.0), "dr": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True,
                                    "solar_shift": True, "night_charge": True, "smart_ac": True, "dr_trigger_p90": True,
                                    "label": "LEO final design, 3 x 30 kWh + smart AC, p90 DR trigger"},
    "smart_only_p90": {"battery": None, "dr": True, "smart": True, "dr_trigger_p90": True,
                       "label": "LEO software + automated DR (pumps, ACs), p90 trigger, no storage"},
    "sun_only": {"battery": None, "dr": True, "solar_shift": True, "label": "Daily shift of flexible loads into the solar hours, no storage"},
    "leo_60_15_final2": {"battery": (60.0, 15.0), "dr": True, "dr_appliance": True, "dr_trigger_p90": True, "price_k": PRICE_K, "rating_guard": True, "guard_offpeak": True, "charge_cap": True, "label": "LEO final v2: pxgd + charging capped + appliance DR (p90)"},
    "leo_60_15_final": {"battery": (60.0, 15.0), "dr": True, "dr_appliance": True, "dr_trigger_p90": True, "price_k": PRICE_K, "rating_guard": True, "charge_cap": True, "label": "LEO final: 3 x 60 kWh, price-aware, rating guard, charging capped, appliance DR (p90)"},
    "dr_system_paid": {"battery": None, "dr": True, "dr_system": True, "dr_min_offer": 25.0, "label": "DR on system-peak evenings, all homes, offers of Rs 25-100 per event"},
    "leo_60_15_drsys_paid": {"battery": (60.0, 15.0), "dr": True, "dr_system": True, "dr_min_offer": 25.0, "label": "LEO, 3 x 60 kWh + paid DR on system-peak evenings"},
    "leo_60_15_irt": {"battery": (60.0, 15.0), "dr": True, "planner": "irt", "label": "LEO, 3 x 60 kWh, Huang et al. reference-trajectory plan on IEX prices with rating protection"},
    "leo_60_15_irt2": {"battery": (60.0, 15.0), "dr": True, "planner": "irt", "irt_peak_value": 110.0, "label": "LEO, 3 x 60 kWh, IRT plan + evening-peak capacity value on high-peak days (Rs 4,000/kW-yr over ~36 verification days)"},
    "leo_30_15_smart_px": {"battery": (30.0, 15.0), "dr": True, "smart": True, "price_k": PRICE_K,
                           "label": "LEO, 3 x 30 kWh + automated DR, price-aware"},
    "leo_60_15_smart_px": {"battery": (60.0, 15.0), "dr": True, "smart": True, "price_k": PRICE_K,
                           "label": "LEO, 3 x 60 kWh + automated DR, price-aware"},
}
# Smart-plug uptake sensitivity (2026-12-06): the final design with solar_shift_share overriding the scenario's 0.3.
for _x in (0.0, 0.05, 0.15, 0.5):
    CONFIGS[f"leo_60_15_pxgd_sun_nc_ss{round(_x * 100):02d}"] = {
        **CONFIGS["leo_60_15_pxgd_sun_nc"], "solar_shift_share": _x,
        "label": f"LEO final design, {_x:.0%} of pump/washer/EV owners on smart plugs"}

# How the battery relates to the day-ahead plan in this evaluation (gateway/controller.py POLICIES). It follows the gateway's
# default, so the published numbers come from what the gateway does; SWEEP_POLICY=resolve reproduces the pre-December results
# (eval/results/year_oct4_resolve.json, compared in docs/battery_plan_vs_live.md).
SWEEP_POLICY = os.environ.get("SWEEP_POLICY", DEFAULT_POLICY)

W: dict = {}  # the world, built once in the parent and inherited by forked workers


# --------------------------------------------------------------------------
# World
# --------------------------------------------------------------------------

def sampled_weeks(scenario: dict, months: list[int] | None) -> list[list[date_cls]]:
    start = pd.Timestamp(scenario["sim"]["date_start"])
    weeks = []
    for k in range(1, 13):
        m = (start + pd.DateOffset(months=k)).replace(day=8)
        if months and m.month not in months:
            continue
        weeks.append([(m + pd.Timedelta(days=j)).date() for j in range(7)])
    return weeks


def backup_registry(feeder, scenario: dict) -> pd.DataFrame:
    """Premises wired to the operator's backup circuit: the feeder's
    registered critical premises plus scenario.yaml's backup_circuit list."""
    hh = feeder.household.set_index("id")
    rows = {r.id: r.critical_class for r in feeder.household.itertuples() if r.critical_class in PRIORITY_BY_CRITICAL_CLASS}
    for p in scenario.get("backup_circuit", {}).get("premises", []):
        rows[p["household_id"]] = p["critical_class"]
    out = []
    for hid, cls in rows.items():
        pr = PRIORITY_BY_CRITICAL_CLASS[cls]
        out.append({"household_id": hid, "critical_class": cls, "phase": hh.loc[hid, "phase"],
                    "max_kw": MAX_CURRENT_A_BY_PRIORITY[pr] * scenario["neighbourhood"]["nominal_v_ln"] / 1000.0})
    return pd.DataFrame(out)


def load_shedding_days(scenario: dict, weeks: list[list[date_cls]]) -> dict[date_cls, tuple]:
    """(notice_ts, start_ts, end_ts) UTC for each scheduled cut in the sample."""
    cfg = scenario.get("load_shedding") or {}
    out = {}
    for week in weeks:
        if week[0].month not in cfg.get("months", []):
            continue
        for j in cfg.get("weekdays_in_sample", []):
            d = week[j]
            hh, mm = map(int, cfg["start_ist"].split(":"))
            start = pd.Timestamp(d, tz="UTC") + pd.Timedelta(hours=hh, minutes=mm) - IST
            out[d] = (start - pd.Timedelta(hours=cfg["notice_hours"]), start,
                      start + pd.Timedelta(minutes=cfg["duration_min"]))
    return out


def engagement_features(a: dict, days_since: float, offers_this_month: int) -> dict:
    return {"offers_received": a["offers"],
            "past_response_rate": a["replied"] / a["offers"] if a["offers"] else 0.0,
            "avg_verified_kwh": a["kwh"] / a["offers"] if a["offers"] else 0.0,
            "days_since_last_offer": days_since, "offers_this_month": offers_this_month,
            "appeal_response_rate": a["ar"] / a["ao"] if a["ao"] else 0.0,
            "paid_response_rate": a["pr"] / a["po"] if a["po"] else 0.0}


def record_response(a: dict, level: float, resp) -> None:
    ok = int(resp.accepted and resp.verified_kwh > 0)
    a["offers"] += 1
    a["replied"] += int(resp.accepted)
    a["kwh"] += resp.verified_kwh
    if level > 0:
        a["po"] += 1
        a["pr"] += ok
    else:
        a["ao"] += 1
        a["ar"] += ok


SUN_EVENING_IST = (17.0, 23.0)   # shiftable load starting in these hours is moved
SUN_SLOT_INTERVALS = 8           # into one 2-hour midday slot
# geyser_shift: an enrolled storage geyser heats in the midday slot for the next morning instead of 05:30-09:00 IST.
GEYSER_MORNING_IST = (5.5, 9.0)
GEYSER_STANDING_LOSS_KWH = 0.8   # ASSUMPTION (verify vs BEE standing-loss rating, 15-25 L tank): extra heat for ~18 h of storage
GEYSER_OVERRIDE_PROB = 0.10      # ASSUMPTION: water not hot enough, reheated in the morning anyway
GEYSER_HEADROOM = 0.9            # share of the phase rating the slot may reach with moved geysers (p90 forecast)


def solar_shift_enrolled(own: pd.DataFrame, sd: dict, seed: int, share: float | None = None) -> np.ndarray:
    """Homes with a pump, washer or EV that took a smart plug / timer for the daily solar-hours shift. Own rng.
    share overrides smart_dr.solar_shift_share (config key solar_shift_share); same draws, so enrolment is nested."""
    has = np.zeros(len(own), bool)
    for k in ("has_pump", "has_washer", "has_ev"):
        if k in own.columns:
            has |= own[k].fillna(False).to_numpy(bool)
    share = sd.get("solar_shift_share", 0.0) if share is None else share
    return has & (np.random.default_rng(seed + 4).random(len(own)) < share)


def geyser_shift_enrolled(own: pd.DataFrame, sd: dict, seed: int) -> np.ndarray:
    """Geyser owners that took a smart plug for the midday heating shift (solar_shift_share). Own rng."""
    has = own["has_geyser"].fillna(False).to_numpy(bool) if "has_geyser" in own.columns else np.zeros(len(own), bool)
    return has & (np.random.default_rng(seed + 5).random(len(own)) < sd.get("solar_shift_share", 0.0))


def smart_enrolment(scenario: dict | None = None) -> tuple[int, int]:
    """(enrolled pumps, enrolled ACs) - same draws as build_world, without
    building the loads (ownership is the first draw on the world rng)."""
    from world.households import assign_ownership_and_truth
    scenario = scenario or load_scenario()
    feeder = build_feeder(scenario)
    _, _, own = assign_ownership_and_truth(feeder.household, scenario["households"]["shares"],
                                           np.random.default_rng(scenario["sim"]["seed"]))
    sd = scenario.get("smart_dr", {})
    erng = np.random.default_rng(scenario["sim"]["seed"] + 3)
    pump = own["has_pump"].to_numpy(bool) & (erng.random(len(own)) < sd.get("pump_relay_share", 0.0))
    ac = own["has_ac"].to_numpy(bool) & (erng.random(len(own)) < sd.get("ac_controller_share", 0.0))
    return int(pump.sum()), int(ac.sum())


def solar_shift_count(scenario: dict | None = None, geyser: bool = False, share: float | None = None) -> int:
    """Smart plugs for the daily solar-hours shift (same draws as build_world); with geyser, plus one per enrolled geyser."""
    from world.households import assign_ownership_and_truth
    scenario = scenario or load_scenario()
    feeder = build_feeder(scenario)
    _, _, own = assign_ownership_and_truth(feeder.household, scenario["households"]["shares"],
                                           np.random.default_rng(scenario["sim"]["seed"]))
    own, sd, seed = own.reset_index(drop=True), scenario.get("smart_dr", {}), scenario["sim"]["seed"]
    return int(solar_shift_enrolled(own, sd, seed, share).sum()) + (int(geyser_shift_enrolled(own, sd, seed).sum()) if geyser else 0)


def pretrain_bandit(hh: pd.DataFrame, rng: np.random.Generator) -> tuple[LinUCB, dict]:
    """Same offline pre-training as sim/loop.py main(): 30 simulated days
    of history against these households, explore wide, then serve narrow."""
    bandit = LinUCB(alpha=0.6)
    acc = {r.id: {"offers": 0, "replied": 0, "kwh": 0.0, "ao": 0, "ar": 0, "po": 0, "pr": 0} for r in hh.itertuples()}
    for day in range(30):
        # Pilot events at the times and temperatures real events happen
        # (17:00-21:00 starts, hot evenings): trained only at 19:00, the
        # bandit learned to pay shops that are still open at 18:00.
        start_h = float(rng.choice(np.arange(DR_SEARCH_IST[0], DR_SEARCH_IST[1], 0.25)))
        event = {"start_hour_frac": start_h / 24, "duration_hours": 2.0, "day_of_week_frac": (day % 7) / 7,
                 "forecast_temp_c": float(rng.uniform(28, 38)), "hours_notice": 20.0}
        for r in hh.itertuples():
            a = acc[r.id]
            # Pilot cadence: offers 3-30 days apart, as served offers are
            # (3-day minimum, 4/month cap). Training at 1 day apart and
            # serving at 30 made the model extrapolate and over-predict.
            gap = 30.0 if a["offers"] == 0 else float(rng.integers(3, 31))
            eng = engagement_features(a, gap, int(rng.integers(0, 4)))
            # Pre-launch pilot: offers are RANDOMISED across levels (an A/B
            # trial), so the bandit learns what Rs 50 and Rs 100 actually buy;
            # greedy pre-training never tried them and so never learned it.
            level = float(rng.choice(LEVELS))
            choice = {"level": level, "x": build_feature_vector(r.dr_features, eng, event, level)}
            resp = respond_to_offer(r.persona, choice["level"], window_baseline_kw=r.dr_features["typical_window_kw"],
                                    window_hours=2.0, window_start_local_hour=start_h,
                                    mean_temperature_c=event["forecast_temp_c"],
                                    days_since_last_offer=gap, rng=rng)
            bandit.update(choice["x"], resp.verified_kwh)
            record_response(a, level, resp)
    bandit.alpha = 0.15
    return bandit, acc


def build_world(months: list[int] | None, scenario_path: str | None = None, skip_forecasts: bool = False) -> None:
    t0 = time.perf_counter()
    scenario = load_scenario(Path(scenario_path)) if scenario_path else load_scenario()
    feeder = build_feeder(scenario)
    weather = to_15min(fetch_scenario_weather(scenario))
    rng = np.random.default_rng(scenario["sim"]["seed"])
    parts: dict = {}
    true_load, true_pv, net_load, truth = build_true_load(feeder, scenario, weather, rng, return_truth=True, parts=parts)

    hh = feeder.household.copy().reset_index(drop=True)
    truth = truth.set_index("household_id")
    hh["persona"] = hh["id"].map(truth["persona"])
    hh["dr_features"] = [
        {"typical_window_kw": 0.35 * r.sanctioned_load_kw, "window_variability": 0.3,
         "has_ac_or_cooler": float(truth.loc[r.id, "has_ac"] or truth.loc[r.id, "has_cooler"]),
         "has_pump": float(truth.loc[r.id, "has_pump"]), "is_business": float(r.is_business)}
        for r in hh.itertuples()
    ]

    weeks = sampled_weeks(scenario, months)
    outages = outages_to_dataframe(generate_outage_schedule(
        scenario["sim"]["date_start"], scenario["sim"]["date_end"], phases=PHASES,
        local_bus_ids=hh["bus_id"].tolist(), rng=np.random.default_rng(scenario["sim"]["seed"] + 1),
    ))

    # Forecasts: 4 folds by quarter of the sample; each fold's model never
    # sees its own evaluated weeks (+-1 day).
    forecasts: dict[date_cls, dict] = {}
    tag = Path(scenario_path).stem if scenario_path else "scenario"
    cache = Path("eval/results/forecast_cache.pkl" if tag == "scenario" else f"eval/results/forecast_cache_{tag}.pkl")
    # PV model v2 (world/pv_truth.OTHER_LOSSES, 2026-12-05): forecasts made against the old, higher PV are stale.
    cache = cache.with_name(cache.stem + "_pv2.pkl")
    cached = pickle.loads(cache.read_bytes()) if cache.exists() else {}
    folds: dict[int, list] = {}
    for week in weeks:
        folds.setdefault(((week[0].month - 10) % 12) // 3, []).append(week)
    for fold, fweeks in sorted(folds.items()):
        if skip_forecasts:   # baseline-only fitting run: no LEO decisions, so no forecast is read
            forecasts.update({d: {p: {"p50": np.zeros(96), "p90": np.zeros(96)} for p in PHASES} for w in fweeks for d in w})
            continue
        if all(d in cached for w in fweeks for d in w):
            forecasts.update({d: cached[d] for w in fweeks for d in w})
            print(f"  forecast fold {fold}: cached", flush=True)
            continue
        exclude = [(pd.Timestamp(w[0], tz="UTC") - pd.Timedelta(days=1), pd.Timestamp(w[-1], tz="UTC") + pd.Timedelta(days=2))
                   for w in fweeks]
        tf = time.perf_counter()
        inputs, gross_history, static_features, holidays_set = train_forecast_inputs(
            feeder, scenario, weather, true_load, true_pv, exclude=exclude)
        for week in fweeks:
            for d in week:
                target = pd.date_range(pd.Timestamp(d, tz="UTC") + pd.Timedelta(minutes=15), periods=96, freq="15min")
                run_time = pd.Timestamp(d, tz="UTC") - pd.Timedelta(hours=10)
                forecasts[d] = {
                    p: {q: forecast_phase_net_load_kw(p, target, run_time, inputs, gross_history[p], static_features[p],
                                                      holidays_set, set(), quantile=q).to_numpy()
                        for q in ("p50", "p90")}
                    for p in PHASES
                }
        print(f"  forecast fold {fold}: {len(fweeks)} week(s), {time.perf_counter()-tf:.0f}s", flush=True)
    bad = sorted(str(d) for d, v in forecasts.items() if any(np.isnan(v[p][q]).any() for p in v for q in v[p]))
    if bad:   # a NaN interval silently disables the DR trigger and the plan's comparisons (2026-12-06: sunrise PV NaN)
        raise ValueError(f"NaN in forecasts for {bad[:5]}{'...' if len(bad) > 5 else ''}: delete those days from {cache}")
    if not skip_forecasts:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(pickle.dumps({**cached, **forecasts}))

    from eval.iex_prices import load as load_prices, latest_same_date
    prices = latest_same_date(load_prices(PRICE_FILE), {str(d) for w in weeks for d in w}) if PRICE_FILE.exists() else {}
    # The next day's prices too (night_charge reads the coming night's); kept apart so `prices` stays the sampled days.
    prices_next = latest_same_date(load_prices(PRICE_FILE), {str(d + timedelta(days=1)) for w in weeks for d in w}) if PRICE_FILE.exists() else {}

    bandit, engagement = pretrain_bandit(hh, np.random.default_rng(scenario["sim"]["seed"] + 2))

    # DR event days: the top 5% of sampled days by forecast evening peak
    # (~20/yr; Tata Power-DDL called 12-16/yr, research), relative so it
    # works on any transformer.
    evpk = [max(sum(forecasts[d][p]["p50"][i] for p in PHASES) for i in range(43, 72)) for d in forecasts]
    dr_event_min_peak_kw = float(np.percentile(evpk, 95))
    # Price-aware dispatch stands down (pure peak shaving) on forecast high-peak days: the top
    # PEAK_DAY_PCT of days by forecast evening peak, where the DFPO peak cut is verified.
    peak_day_kw = float(np.percentile(evpk, 100 - PEAK_DAY_PCT))
    # System-peak DR days (config dr_system): Karnataka's peak-stress evenings are March-April
    # (owner's research, CEA RA plan / SLDC), plus the sampled days whose 18-22 h IEX price is in the
    # top 10% (scarcity evenings). Independent of this transformer's own load.
    eve_px = {d: float(np.mean(prices[d][18:22])) for d in prices}
    px_cut = float(np.percentile(list(eve_px.values()), 90)) if eve_px else float("inf")
    sys_dr_days = {d for d in eve_px if pd.Timestamp(d).month in (3, 4) or eve_px[d] >= px_cut}
    # Pilot-sized programme (config dr_sys_per_year): only the N dearest evenings a year (Tata
    # Power-DDL BDR: 16 events in 11 weeks), scaled to the sampled days.
    n16 = max(1, round(16 * len(eve_px) / 365))
    sys_dr_days16 = set(sorted(eve_px, key=lambda d: -eve_px[d])[:n16])

    # Automated-DR enrolment: its own rng so the world is unchanged.
    sd = scenario.get("smart_dr", {})
    erng = np.random.default_rng(scenario["sim"]["seed"] + 3)
    has_pump = hh["id"].map(truth["has_pump"]).fillna(False).to_numpy(bool)
    has_ac = hh["id"].map(truth["has_ac"]).fillna(False).to_numpy(bool)
    hh["smart_pump"] = has_pump & (erng.random(len(hh)) < sd.get("pump_relay_share", 0.0))
    hh["smart_ac"] = has_ac & (erng.random(len(hh)) < sd.get("ac_controller_share", 0.0))
    hh["solar_shift"] = solar_shift_enrolled(truth.reindex(hh["id"]), sd, scenario["sim"]["seed"])
    for x in sorted({c["solar_shift_share"] for c in CONFIGS.values() if "solar_shift_share" in c}):
        hh[f"solar_shift_{x}"] = solar_shift_enrolled(truth.reindex(hh["id"]), sd, scenario["sim"]["seed"], x)
    hh["geyser_shift"] = geyser_shift_enrolled(truth.reindex(hh["id"]), sd, scenario["sim"]["seed"])
    pump_sched = None
    if "pump_pm_start" in truth.columns:   # per-home evening run: (kW, start IST, hours)
        t = truth.reindex(hh["id"])
        pump_sched = list(zip(t["pump_kw"].fillna(0).to_numpy(), t["pump_pm_start"].fillna(0).to_numpy(),
                              (t["pump_minutes"].fillna(0) / 60.0).to_numpy()))

    W.update(dict(
        scenario=scenario, feeder=feeder, weather=weather.set_index("ts"), hh=hh,
        true_load=true_load[hh["id"]], net_load=net_load[hh["bus_id"]], true_pv=true_pv,
        flex_cool=parts["cooling"][hh["id"]], flex_shift=parts["shiftable"][hh["id"]], flex_geyser=parts["geyser"][hh["id"]],
        weeks=weeks, outages=outages, shedding=load_shedding_days(scenario, weeks),
        forecasts=forecasts, bandit=bandit, engagement=engagement,
        backup=backup_registry(feeder, scenario), dr_event_min_peak_kw=dr_event_min_peak_kw, peak_day_kw=peak_day_kw,
        scenario_path=scenario_path, prices=prices, prices_next=prices_next, pump_sched=pump_sched, sys_dr_days=sys_dr_days, sys_dr_days16=sys_dr_days16,
    ))
    print(f"world built in {time.perf_counter()-t0:.0f}s: {len(weeks)} week(s), "
          f"{len(W['shedding'])} load-shedding day(s), {len(W['backup'])} backup premises", flush=True)


# --------------------------------------------------------------------------
# One (configuration, week)
# --------------------------------------------------------------------------

def outage_fraction(day_ts: pd.DatetimeIndex, hh: pd.DataFrame, events: list[tuple]) -> np.ndarray:
    """(96, n_households) fraction of each interval without grid supply.
    events: (start, end, scope) with scope 'upstream' | 'phase:X' | 'local:<bus>'."""
    out = np.zeros((len(day_ts), len(hh)))
    starts = day_ts - pd.Timedelta(minutes=15)
    for s, e, scope in events:
        ov = ((np.minimum(day_ts.asi8, e.value) - np.maximum(starts.asi8, s.value)) / 9e11).clip(0, 1)
        if not ov.any():
            continue
        if scope == "upstream":
            mask = np.ones(len(hh), bool)
        elif scope.startswith("phase:"):
            mask = (hh["phase"] == scope.split(":")[1]).to_numpy()
        else:
            mask = (hh["bus_id"] == scope.split(":", 1)[1]).to_numpy()
        out[:, mask] = np.maximum(out[:, mask], ov[:, None])
    return out


def resolve_config(cfg: dict, transformer_kva: float) -> dict:
    """battery_per_100kva (round 7): the block is sized to the DT, at that many kWh and kW per phase for every
    100 kVA of rating (the final design's 60 kWh + 15 kW per phase on 100 kVA), times battery_size if given."""
    if not cfg.get("battery_per_100kva"):
        return cfg
    k = transformer_kva / 100.0 * cfg.get("battery_size", 1.0)
    cap, power = cfg["battery_per_100kva"]
    return {**cfg, "battery": (round(cap * k, 2), round(power * k, 3))}


def run_task(task: tuple[str, int]) -> list[dict]:
    config_name, week_idx = task
    sc, feeder, hh = W["scenario"], W["feeder"], W["hh"]
    cfg = resolve_config(CONFIGS[config_name], sc["neighbourhood"]["transformer_kva"])
    nb = sc["neighbourhood"]
    v_lim = nb["v_limit_pct"] / 100.0
    rating_kva_phase = nb["transformer_kva"] / 3.0
    rating_kw_phase = rating_kva_phase * 0.95
    week = W["weeks"][week_idx]
    # Same DR draws for every configuration of a week: differences between
    # configurations come from LEO's decisions, not from luck.
    rng = np.random.default_rng(1000 + week_idx)
    bandit = copy.deepcopy(W["bandit"])

    net = build_pandapower_net(feeder, nb["transformer_kva"], nb["nominal_v_ln"])
    # BESCOM acting on LEO's escalation "persistent evening undervoltage": one off-circuit tap step on the
    # DT (IS 1180: +/-5% in 2.5% steps) raises the LV voltage all day (scenario bescom_fixes.tap_pu).
    tap = float(W["scenario"].get("bescom_fixes", {}).get("tap_pu", 0.0))
    if tap:
        net.ext_grid.at[net.ext_grid.index[0], "vm_pu"] = float(net.ext_grid["vm_pu"].iloc[0]) + tap
    root = get_bus_index(net, feeder.root)
    load_idx = net.asymmetric_load.reset_index().set_index("name").loc[hh["id"], "index"].to_numpy()
    hh_bus_idx = np.array([get_bus_index(net, b) for b in hh["bus_id"]])
    hh_letter = hh["phase"].map(LETTER).to_numpy()
    phase_mask = {p: (hh["phase"] == p).to_numpy() for p in PHASES}
    far_end = {r.phase: get_bus_index(net, r.bus_id) for r in feeder.sensor.itertuples() if r.placement == "far_end"}
    sgen = {p: pp.create_asymmetric_sgen(net, bus=root, **{f"p_{LETTER[p]}_mw": 0.0}) for p in PHASES}
    for c in ("p_a_mw", "p_b_mw", "p_c_mw", "q_a_mvar", "q_b_mvar", "q_c_mvar"):
        net.asymmetric_load[c] = 0.0
    q_factor = math.tan(math.acos(0.95))

    battery = cfg["battery"]
    cap, power = battery if battery else (0.0, 0.0)
    soc = {p: 0.5 for p in PHASES}
    block_spec = {p: BlockSpec(p, cap, power, SOC_MIN, SOC_MAX, EFF) for p in PHASES} if battery else {}
    dvdp = {}
    if battery:
        run_power_flow(net)
        for p in PHASES:
            dvdp[p] = max(compute_phase_limits(net, feeder.root, p, nb["v_limit_pct"], power).dv_dp_pu_per_kw, 1e-6)
    backup = W["backup"] if battery else W["backup"].iloc[0:0]
    backup_idx = {p: np.where(hh["id"].isin(backup.loc[backup["phase"] == p, "household_id"]))[0] for p in PHASES}
    backup_cap = {p: backup.loc[backup["phase"] == p].set_index("household_id")["max_kw"]
                  .reindex(hh["id"].iloc[backup_idx[p]]).to_numpy() for p in PHASES}
    all_backup_idx = np.where(hh["id"].isin(W["backup"]["household_id"]))[0]
    is_backup = np.zeros(len(hh), bool)
    is_backup[all_backup_idx] = True
    island_mask = {p: phase_mask[p] & ~is_backup for p in PHASES}    # homes the islanded supply serves

    engagement = copy.deepcopy(W["engagement"])
    last_offer: dict[str, list[date_cls]] = {}
    trip_left = {p: 0 for p in PHASES}
    consec = {p: 0 for p in PHASES}
    top_oil = None
    last_v = {"bus": {p: 1.0 for p in PHASES}, "far": {p: 1.0 for p in PHASES}}

    results = []
    for d in week:
        day_ts = pd.date_range(pd.Timestamp(d, tz="UTC") + pd.Timedelta(minutes=15), periods=96, freq="15min")
        local_h = ((day_ts.hour + day_ts.minute / 60.0 + 5.5) % 24).to_numpy()
        # Day-ahead IEX prices (published the afternoon before), most recent year for this date,
        # as the economics prices it (economics.yaml discom.price_year: latest).
        px_shift = None
        # rating_guard True = hold at the rating; a number = hold at that fraction of it (a margin, since
        # loading is in kVA and the planner works in kW).
        rg = cfg.get("rating_guard")
        guard_kw = None if not rg else rating_kw_phase * (1.0 if rg is True else float(rg))
        # charge_cap: charging never lifts a phase above its rating (plan and live), any design.
        # charge_cap True = the rating; a number = that fraction of it (a margin: the rating is kVA, the cap kW, and
        # hours at full rating heat the oil before the evening).
        cc = cfg.get("charge_cap")
        ccap_kw = None if not cc else rating_kw_phase * (1.0 if cc is True else float(cc))
        fc_eve_peak = max(sum(W["forecasts"][d][p]["p50"][i] for p in PHASES) for i in range(43, 72))
        # Rating guard: the planner itself protects the transformer, so prices apply every day.
        # guard_offpeak: the guard design only on days not forecast as peak days; on forecast peak days
        # plain peak shave (no price, no guard), as the plain price-aware design does.
        peak_day = fc_eve_peak >= W["peak_day_kw"]
        if cfg.get("guard_offpeak") and peak_day:
            guard_kw = None
        if cfg.get("price_k") and ((cfg.get("rating_guard") and not (cfg.get("guard_offpeak") and peak_day)) or not peak_day):
            hp = W["prices"].get(str(d))
            if hp is None:
                raise ValueError(f"no IEX prices for {d}")
            px_shift = cfg["price_k"] * np.array([hp[int((h - 0.25) % 24)] for h in local_h])
        # 15-min interval ENDING at ts; its local hour bucket is that of its start
        hour_bucket = (((day_ts - pd.Timedelta(minutes=15)) + IST).hour).to_numpy()
        base = W["net_load"].reindex(day_ts).to_numpy()
        gross = W["true_load"].reindex(day_ts).to_numpy()
        app_mode = bool(cfg.get("dr_appliance"))
        if app_mode:
            f_cool = W["flex_cool"].reindex(day_ts).fillna(0).to_numpy(dtype=float)
            f_shift = W["flex_shift"].reindex(day_ts).fillna(0).to_numpy(dtype=float)
        ambient = W["weather"]["temperature_c"].reindex(day_ts).ffill().bfill().to_numpy()
        fc = W["forecasts"][d]

        # Outages: exogenous schedule + any DISCOM load shedding today.
        ev = [(r.start, r.end, r.scope) for r in W["outages"].itertuples()
              if r.end > day_ts[0] - pd.Timedelta(minutes=15) and r.start < day_ts[-1]]
        shed = W["shedding"].get(d)
        if shed:
            ev.append((shed[1], shed[2], "upstream"))
        out_frac = outage_fraction(day_ts, hh, ev)

        # Pre-outage reserve: the backup premises' full allowance for the
        # announced cut, plus 50% margin, above the backup floor.
        reserve_soc = {p: 0.0 for p in PHASES}
        if shed and battery:
            cut_h = (shed[2] - shed[1]).total_seconds() / 3600.0
            isl_kw = cfg.get("island_kw_home", 0.0)
            for p in PHASES:
                reserve_soc[p] = pre_outage_reserve_soc(
                    block_spec[p], float(backup_cap[p].sum()) + isl_kw * int(island_mask[p].sum()), cut_h)

        # ---- Day-ahead: battery plan, then DR on the residual it can't cover.
        if cfg.get("planner") == "irt":
            # Huang et al. reference-trajectory plan (planner_irt.py): IEX prices + rating protection,
            # pulled toward a blend of similar past days' perfect-foresight trajectories (this week excluded).
            from gateway.orchestrator.irt import blend_reference_trajectory
            from gateway.orchestrator.planner_irt import solve_day
            feats = W["irt_features"]
            wk = {str(x) for x in week}
            lib_dates = set(W["irt_lib"][config_name]["date"])
            num = ["mean_temp_c", "max_temp_c", "clear_sky_index"]
            lib_f = feats[~feats["date"].isin(wk) & feats["date"].isin(lib_dates) & feats[num].notna().all(axis=1)]
            tgt_rows = feats[feats["date"] == str(d)]
            tgt = tgt_rows.iloc[0] if len(tgt_rows) and tgt_rows[num].notna().all(axis=1).iloc[0] else None
            pr_iv = W["irt_prices"][str(d)]
            plan = {}
            for p in PHASES:
                ref = None
                if tgt is not None:
                    ref, _ = blend_reference_trajectory(tgt, lib_f, W["irt_lib"][config_name], p)
                    ref = ref if np.isfinite(ref).all() and ref.max() > 0 else None   # no usable similar days: price + rating only
                # irt_peak_value: Rs per kW of evening peak on forecast high-peak days (the DFPO verification days).
                pw = cfg.get("irt_peak_value", 0.0) if fc_eve_peak >= W["peak_day_kw"] else 0.0
                plan[p] = solve_day(fc[p]["p50"], pr_iv, cap, power, soc[p], SOC_MIN, SOC_MAX, EFF,
                                    rating_kw_phase, ref_soc=ref, peak_rs_per_kw=pw,
                                    peak_mask=(local_h > 16.5) & (local_h <= 23.5))[0]
        else:
            plan = {p: plan_day(fc[p]["p50"], local_h, cap, power, soc[p], SOC_MIN, SOC_MAX, EFF, px_shift, guard_kw, ccap_kw)
                    if battery else np.zeros(96) for p in PHASES}
        dr_red = np.zeros_like(base)
        m_dr = {"events": 0, "offers": 0, "accepted": 0, "holdout": 0, "verified_kwh": 0.0,
                "incentive_rs": 0.0, "rebound_kwh": 0.0, "target_kw": 0.0, "reduction_kw": 0.0,
                "offered_rs": {}, "pump_shift_kwh": 0.0, "pump_shift_hh": 0, "ac_events": 0,
                "ac_participants": 0, "ac_curtail_kwh": 0.0, "ac_curtail_kw": 0.0, "ac_paid_rs": 0.0,
                "precool_kwh": 0.0, "ac_rebound_kwh": 0.0}
        sd = sc.get("smart_dr", {})
        smart = bool(cfg.get("smart"))
        smart_ac = smart or bool(cfg.get("smart_ac"))   # smart_ac: AC controllers only (no pump relays)
        if smart:
            # Daily automated load shift: enrolled pumps skip their 18-19 IST
            # run; LEO schedules it in the midday hour with the most forecast
            # solar surplus (lowest forecast feeder load).
            eve = [i for i in range(96) if 18.0 <= local_h[i] - 0.25 < 19.0]
            sched = W["pump_sched"]
            lo, hi = sd["shift_window_ist"]
            fc_tot = sum(fc[p]["p50"] for p in PHASES)
            # Local hours wrap at 05:30 IST (UTC midnight): the slot's hours must rise (fixed 2026-12-05; before, the
            # "midday" pump slot could land at 23:30 IST, so smart-pump results before then are wrong).
            cand = [i for i in range(92) if lo <= local_h[i] - 0.25 and local_h[i] < local_h[i + 3] <= hi]
            s0 = min(cand, key=lambda i: fc_tot[i:i + 4].sum())
            m_dr["pump_slot_ist"] = float(local_h[s0] - 0.25)
            for i in np.where(hh["smart_pump"].to_numpy())[0]:
                if rng.random() < sd["pump_override_prob"]:
                    continue
                if sched is not None:
                    # This home's own evening run, moved whole into LEO's midday slot.
                    kw, st, dur = sched[i]
                    frac = np.clip(np.minimum(local_h, st + dur) - np.maximum(local_h - 0.25, st), 0.0, 0.25) / 0.25
                    frac[local_h < 0.25] = 0.0
                    e_kwh = kw * dur
                    dr_red[:, i] += kw * frac
                    dr_red[s0:s0 + 4, i] -= e_kwh / (4 * DT_H)
                    m_dr["pump_shift_kwh"] += e_kwh
                    m_dr["pump_shift_hh"] += 1
                    continue
                dr_red[eve, i] += 0.75
                dr_red[s0:s0 + 4, i] -= 0.75
                m_dr["pump_shift_kwh"] += 0.75 * len(eve) * DT_H
                m_dr["pump_shift_hh"] += 1
        m_dr["solar_shift_kwh"], m_dr["solar_shift_hh"] = 0.0, 0
        m_dr["geyser_shift_kwh"], m_dr["geyser_shift_hh"] = 0.0, 0
        if cfg.get("geyser_shift") and not cfg.get("solar_shift"):
            raise ValueError("geyser_shift uses the solar_shift slot; set both")
        if cfg.get("solar_shift"):
            if app_mode:
                raise ValueError("solar_shift and dr_appliance both use the shiftable load; not combined")
            f_sh = W["flex_shift"].reindex(day_ts).fillna(0).to_numpy(dtype=float)
            h0 = local_h - 0.25
            eve_m = (h0 >= SUN_EVENING_IST[0]) & (h0 < SUN_EVENING_IST[1])
            lo, hi = sd["shift_window_ist"]
            fc_tot = sum(fc[p]["p50"] for p in PHASES)
            # The day's intervals start at UTC midnight (05:30 IST), so local hours wrap: require the slot's hours to rise.
            cand = [i for i in range(96 - SUN_SLOT_INTERVALS)
                    if lo <= h0[i] and h0[i] < h0[i + SUN_SLOT_INTERVALS - 1] and h0[i + SUN_SLOT_INTERVALS - 1] + 0.25 <= hi]
            s0 = min(cand, key=lambda i: fc_tot[i:i + SUN_SLOT_INTERVALS].sum())
            m_dr["solar_slot_ist"] = float(h0[s0])
            ss_col = f"solar_shift_{cfg['solar_shift_share']}" if "solar_shift_share" in cfg else "solar_shift"
            for i in np.where(hh[ss_col].to_numpy())[0]:
                e_kwh = float(f_sh[eve_m, i].sum()) * DT_H
                if e_kwh <= 0 or rng.random() < sd.get("pump_override_prob", 0.0):
                    continue
                dr_red[eve_m, i] += f_sh[eve_m, i]
                dr_red[s0:s0 + SUN_SLOT_INTERVALS, i] -= e_kwh / (SUN_SLOT_INTERVALS * DT_H)
                m_dr["solar_shift_kwh"] += e_kwh
                m_dr["solar_shift_hh"] += 1
            if cfg.get("geyser_shift"):
                f_gy = W["flex_geyser"].reindex(day_ts).fillna(0).to_numpy(dtype=float)
                morn = (h0 >= GEYSER_MORNING_IST[0]) & (h0 < GEYSER_MORNING_IST[1])
                # Headroom: a geyser moves only while its phase's p90 forecast in the slot, plus battery charging
                # and the geysers already moved, stays under GEYSER_HEADROOM of the phase rating. Without it the
                # midday heat pushed the DT over its rating on hot April-May late mornings (low rooftop PV).
                sl = slice(s0, s0 + SUN_SLOT_INTERVALS)
                head = {p: GEYSER_HEADROOM * rating_kw_phase - fc[p]["p90"][sl] - np.clip(-plan[p][sl], 0, None)
                        - (dr_red[sl][:, phase_mask[p]] * -1).clip(0, None).sum(axis=1) for p in PHASES}
                for i in np.where(hh["geyser_shift"].to_numpy())[0]:
                    e_kwh = float(f_gy[morn, i].sum()) * DT_H
                    if e_kwh <= 0 or rng.random() < GEYSER_OVERRIDE_PROB:
                        continue
                    add_kw = (e_kwh + GEYSER_STANDING_LOSS_KWH) / (SUN_SLOT_INTERVALS * DT_H)
                    ph_i = hh["phase"].iat[i]
                    if (head[ph_i] < add_kw).any():
                        m_dr["geyser_skip_hh"] = m_dr.get("geyser_skip_hh", 0) + 1
                        continue
                    head[ph_i] = head[ph_i] - add_kw
                    # Energy accounting within the sampled day: the morning run goes, the midday run (plus the
                    # tank's standing loss) comes; the midday heat serves the next morning.
                    dr_red[morn, i] += f_gy[morn, i]
                    dr_red[s0:s0 + SUN_SLOT_INTERVALS, i] -= (e_kwh + GEYSER_STANDING_LOSS_KWH) / (SUN_SLOT_INTERVALS * DT_H)
                    m_dr["geyser_shift_kwh"] += e_kwh
                    m_dr["geyser_shift_hh"] += 1
        if cfg["dr"]:
            # DR trigger. Default: the p50 forecast after the battery plan above the rating, on the top 5% days.
            # cfg dr_trigger_p90: the p90 forecast after the plan above 90% of the rating, on the top PEAK_DAY_PCT
            # days (p50 underestimates the worst evenings, so with a battery the default almost never fired
            # although the DT still overloaded).
            trig = cfg.get("dr_trigger_p90")
            q_, dr_lim = ("p90", 0.9 * rating_kw_phase) if trig else ("p50", rating_kw_phase)
            resid = {p: fc[p][q_] - np.clip(plan[p], 0, None) for p in PHASES}
            excess = sum(np.clip(resid[p] - dr_lim, 0, None) for p in PHASES)
            starts = [i for i in range(96 - DR_WINDOW_INTERVALS - REBOUND_INTERVALS)
                      if DR_SEARCH_IST[0] <= local_h[i] - 0.25 < DR_SEARCH_IST[1]]
            fc_peak = float(max(sum(fc[p]["p50"][i] for p in PHASES) for i in range(96) if 16.5 <= local_h[i] < 23.5))
            sys_mode = bool(cfg.get("dr_system"))
            hp_d = W["prices"].get(str(d))
            if sys_mode:
                fire = bool(starts) and str(d) in W["sys_dr_days16" if cfg.get("dr_sys_16") else "sys_dr_days"] and hp_d is not None
            else:
                fire = bool(starts) and excess.max() > 0 and fc_peak >= (W["peak_day_kw"] if trig else W["dr_event_min_peak_kw"])
            if fire:
                if sys_mode:   # the dearest 2 h of the evening, offered to every eligible home
                    w0 = max(starts, key=lambda i: sum(hp_d[int((local_h[j] - 0.25) % 24)] for j in range(i, i + DR_WINDOW_INTERVALS)))
                else:
                    w0 = max(starts, key=lambda i: excess[i:i + DR_WINDOW_INTERVALS].sum())
                win = slice(w0, w0 + DR_WINDOW_INTERVALS)
                m_dr["events"] = 1
                temp = float(ambient[win].mean())
                ac_kw_by_phase = {p: 0.0 for p in PHASES}
                if smart_ac:
                    # Automated AC event: enrolled ACs cycle down for the window,
                    # pre-cool in the 2 h before, small rebound after.
                    m_dr["ac_events"] = 1
                    ac_duty = np.clip((ambient - 26.0) / 8.0, 0.0, 1.0) * ((local_h >= 10) & (local_h <= 23))
                    pre = slice(max(0, w0 - 8), w0)
                    post = slice(w0 + DR_WINDOW_INTERVALS, w0 + 2 * DR_WINDOW_INTERVALS)
                    for i in np.where(hh["smart_ac"].to_numpy())[0]:
                        if rng.random() < sd["override_prob"]:
                            continue
                        cut = np.minimum(sd["ac_curtail_frac"] * 1.5 * ac_duty[win], np.clip(base[win, i], 0, None))
                        e = float(cut.sum() * DT_H)
                        if e <= 0:
                            continue
                        dr_red[win, i] += cut
                        dr_red[pre, i] -= sd["precool_frac"] * e / (8 * DT_H)
                        dr_red[post, i] -= sd["rebound_frac"] * e / (8 * DT_H)
                        m_dr["ac_participants"] += 1
                        m_dr["ac_curtail_kwh"] += e
                        m_dr["ac_curtail_kw"] += float(cut.mean())
                        m_dr["precool_kwh"] += sd["precool_frac"] * e
                        m_dr["ac_rebound_kwh"] += sd["rebound_frac"] * e
                        # Per kWh curtailed if the scenario says so (IGC trial: Rs 6-30/kWh offered), else flat per event.
                        m_dr["ac_paid_rs"] += (sd["ac_payment_rs_per_kwh"] * e if "ac_payment_rs_per_kwh" in sd
                                               else sd["ac_event_payment_rs"])
                        ac_kw_by_phase[hh["phase"].iat[i]] += float(cut.mean())
                event = {"start_hour_frac": (local_h[w0] - 0.25) / 24, "duration_hours": 2.0,
                         "day_of_week_frac": d.weekday() / 7, "forecast_temp_c": temp, "hours_notice": 20.0}
                for p in PHASES:
                    if sys_mode:
                        target = float("inf")
                    else:
                        target = float(np.clip(resid[p][win] - dr_lim, 0, None).max()) - ac_kw_by_phase[p]
                        if target <= 0:
                            continue
                        m_dr["target_kw"] += target
                    def eligible(hid):
                        past = last_offer.get(hid, [])
                        return (not past or (d - past[-1]).days >= MIN_DAYS_BETWEEN_OFFERS) and \
                            sum((d - x).days < 30 for x in past) < MONTHLY_OFFER_CAP
                    pool = [i for i in np.where(phase_mask[p])[0] if eligible(hh["id"].iat[i])
                            and not (smart_ac and hh["smart_ac"].iat[i])]
                    rng.shuffle(pool)
                    n_hold = int(len(pool) * HOLDOUT_FRAC)
                    m_dr["holdout"] += n_hold
                    scored = []
                    # Value of a kWh cut: in system mode the evening IEX price of the window, else the fixed value.
                    v_dr = (float(np.mean([hp_d[int((local_h[j] - 0.25) % 24)] for j in range(w0, w0 + DR_WINDOW_INTERVALS)]))
                            if sys_mode else V_RUPEES_PER_KWH)
                    for i in pool[n_hold:]:
                        hid_ = hh["id"].iat[i]
                        eng = engagement_features(
                            engagement[hid_],
                            float((d - last_offer[hid_][-1]).days) if hid_ in last_offer else 30.0,
                            sum((d - x).days < 30 for x in last_offer.get(hid_, [])))
                        scored.append((i, choose_level(bandit, hh["dr_features"].iat[i], eng, event, v_dr,
                                                     levels=tuple(l for l in (0.0, 25.0, 50.0, 100.0) if l >= cfg.get("dr_min_offer", 0.0)))))
                    scored.sort(key=lambda s: -s[1]["profit"])
                    predicted = 0.0
                    for i, choice in scored:
                        if predicted >= target * 1.1:
                            break
                        hid = hh["id"].iat[i]
                        predicted += choice["predicted_kwh"] / 2.0
                        window_kw = max(0.0, float(base[win, i].mean()))
                        resp = respond_to_offer(hh["persona"].iat[i], choice["level"], window_baseline_kw=window_kw,
                                                window_hours=2.0, window_start_local_hour=local_h[w0] - 0.25,
                                                mean_temperature_c=temp, days_since_last_offer=30.0, rng=rng)
                        if app_mode and resp.accepted:
                            # What this home actually has running in the window decides the cut.
                            ld = np.clip(base[win, i], 0, None)
                            sh = np.minimum(f_shift[win, i], ld)
                            persona = hh["persona"].iat[i]
                            cf = 0.0 if (persona == "comfort_first" and temp >= APP_COMFORT_HOT_C) else APP_COOL_CUT.get(persona, 0.0)
                            co = np.minimum(cf * f_cool[win, i], ld - sh)
                            ot = APP_OTHER_CUT * np.clip(ld - sh - f_cool[win, i], 0, None)
                            app_cut = sh + co + ot
                            app_e = {k: float(v.sum() * DT_H) for k, v in (("shift", sh), ("cool", co), ("other", ot))}
                            resp = type(resp)(accepted=True, verified_kwh=float(app_cut.sum() * DT_H))
                            m_dr["app_kwh"] = {k: m_dr.get("app_kwh", {}).get(k, 0.0) + v for k, v in app_e.items()}
                        bandit.update(choice["x"], resp.verified_kwh)
                        last_offer.setdefault(hid, []).append(d)
                        record_response(engagement[hid], choice["level"], resp)
                        m_dr["offers"] += 1
                        key = str(int(choice["level"]))
                        m_dr["offered_rs"][key] = m_dr["offered_rs"].get(key, 0) + 1
                        pk = f'{hh["persona"].iat[i]}@{key}'
                        bp = m_dr.setdefault("by_persona", {}).setdefault(pk, [0, 0])
                        bp[0] += 1
                        bp[1] += int(resp.accepted and resp.verified_kwh > 0)
                        if resp.accepted and resp.verified_kwh > 0:
                            m_dr["accepted"] += 1
                            m_dr["verified_kwh"] += resp.verified_kwh
                            m_dr["incentive_rs"] += choice["level"]  # flat offer, paid once verified
                            red_kw = resp.verified_kwh / 2.0
                            m_dr["reduction_kw"] += red_kw
                            rb = slice(w0 + DR_WINDOW_INTERVALS, w0 + DR_WINDOW_INTERVALS + REBOUND_INTERVALS)
                            if app_mode:
                                dr_red[win, i] += app_cut
                                reb = sum(APP_REBOUND[k] * v for k, v in app_e.items())
                            else:
                                dr_red[win, i] += red_kw
                                reb = REBOUND_FRACTION * resp.verified_kwh
                            dr_red[rb, i] -= reb / (REBOUND_INTERVALS * DT_H)
                            m_dr["rebound_kwh"] += reb

        # Night charging (cfg night_charge): the day's last intervals are 00:00-05:30 IST of the next date, whose DAM
        # prices clear at 13:00 today, as do the next midday's. Charge there if the cheapest night hours beat midday.
        night_kw = {p: np.zeros(96) for p in PHASES}
        if battery and cfg.get("night_charge"):
            hp1 = W["prices_next"].get(str(d + timedelta(days=1)))
            h0n = local_h - 0.25
            night = np.where(h0n < 5.5)[0]
            night = night[night > 48]
            if hp1 is not None and len(night):
                npx = np.array([hp1[int(h0n[j])] for j in night])
                order = night[np.argsort(npx, kind="stable")]
                mid_all = np.sort(np.repeat(np.asarray(hp1[9:16], dtype=float), 4))
                solar_iv = (h0n >= 9) & (h0n < 16)
                for p in PHASES:
                    # Leave room for the rooftop export the battery would take for free tomorrow midday (today's
                    # p50 forecast as the estimate): only the rest is bought at night.
                    free_kwh = float(np.minimum(np.clip(-fc[p]["p50"][solar_iv], 0, None), power).sum()) * DT_H
                    need_kwh = max(0.0, (SOC_MAX - SOC_MIN) * cap / EFF - free_kwh)
                    k = int(np.ceil(need_kwh / (power * DT_H)))
                    # Like for like: the cheapest k quarter-hours of the night against the cheapest k of the next midday.
                    cheaper = bool(k) and np.sort(npx)[:k].mean() < mid_all[:k].mean()
                    if not cheaper and k and cfg.get("night_headroom") and ccap_kw is not None:
                        # Stressed DT: what midday cannot take under the charge cap (today's p50 as the estimate of
                        # tomorrow's) is charged at night, price or not.
                        room = float(np.clip(ccap_kw - fc[p]["p50"][solar_iv], 0, power).sum()) * DT_H
                        need_kwh = max(0.0, need_kwh - room)
                        k = int(np.ceil(need_kwh / (power * DT_H)))
                    if k and (cheaper or (cfg.get("night_headroom") and ccap_kw is not None)):
                        night_kw[p][order[:k]] = power
                        m_dr["night_charge_day"] = 1
                        m_dr["night_charge_plan_kwh"] = m_dr.get("night_charge_plan_kwh", 0.0) + need_kwh
        # ---- Closed loop over the day.
        m = {k: 0.0 for k in ("overload_kvah", "overload_hours", "aging_hours", "loss_kwh", "energy_served_kwh",
                              "cust_min_under", "cust_min_over", "trip_cust_min", "outage_cust_min",
                              "crit_out_min", "crit_served_min", "backup_kwh", "absorbed_export_kwh",
                              "trips", "export_kwh", "shed_cust_min", "island_cust_min", "island_kwh")}
        m.update({"peak_loading_pct": 0.0, "peak_import_kw": -1e9, "evening_peak_kw": -1e9, "hotspot_max_c": 0.0,
                  "far_under_min": {p: 0.0 for p in PHASES}, "far_over_min": {p: 0.0 for p in PHASES},
                  "import_kwh_by_hour": [0.0] * 24, "charge_kwh_by_hour": [0.0] * 24,
                  "discharge_kwh_by_hour": [0.0] * 24, "soc_end": {}, "battery_discharge_kwh": 0.0,
                  "battery_charge_kwh": 0.0, "shed_day": bool(shed)})
        m["dr"] = m_dr
        bias = {p: 0.0 for p in PHASES}

        for i, ts in enumerate(day_ts):
            loads = base[i] - dr_red[i]
            of = out_frac[i].copy()
            for p in PHASES:
                if trip_left[p] > 0:
                    of[phase_mask[p]] = 1.0
                    m["trip_cust_min"] += 15.0 * phase_mask[p].sum()
            m["outage_cust_min"] += 15.0 * out_frac[i].sum()
            if shed and shed[1] < ts <= shed[2] + pd.Timedelta(minutes=15):
                m["shed_cust_min"] += 15.0 * out_frac[i].sum()
            supplied = of < 0.5
            m["crit_out_min"] += 15.0 * of[all_backup_idx].sum()
            grid_up = {p: bool(supplied[phase_mask[p]].any()) for p in PHASES}

            pre_outage = bool(shed) and shed[0] <= ts <= shed[1]
            setp = {p: 0.0 for p in PHASES}
            if battery:
                for p in PHASES:
                    measured = float(loads[phase_mask[p] & supplied].sum())
                    if not grid_up[p] or of[backup_idx[p]].max(initial=0) > 0:
                        # Grid loss on this phase: the inverter islands onto its backup port.
                        need = float(np.minimum(gross[i, backup_idx[p]], backup_cap[p]) @ of[backup_idx[p]]) if len(backup_idx[p]) else 0.0
                        avail = max(0.0, (soc[p] - SOC_BACKUP_FLOOR) * cap * EFF / DT_H)
                        served = min(need, avail, power)
                        frac = served / need if need > 0 else 1.0
                        m["crit_served_min"] += 15.0 * of[backup_idx[p]].sum() * frac
                        m["backup_kwh"] += served * DT_H
                        soc[p] -= served * DT_H / EFF / cap
                        isl = cfg.get("island_kw_home", 0.0)
                        if isl and not grid_up[p]:
                            # The DT is off: island the LV network, every home capped at its essential supply.
                            mask = island_mask[p]
                            want = np.minimum(np.clip(gross[i, mask], 0, None), isl) * of[mask]
                            need_i = float(want.sum())
                            avail_i = max(0.0, (soc[p] - SOC_BACKUP_FLOOR) * cap * EFF / DT_H)
                            served_i = min(need_i, avail_i, max(0.0, power - served))
                            fr = served_i / need_i if need_i > 0 else 0.0
                            m["island_cust_min"] += 15.0 * float(of[mask].sum()) * fr
                            m["island_kwh"] += served_i * DT_H
                            soc[p] -= served_i * DT_H / EFF / cap
                        if not grid_up[p]:
                            continue
                    # LEO's decision: the same code the edge gateway runs live
                    # (gateway/controller.py), fed only what its devices report.
                    decision, bias[p] = live_decision(
                        i, load_kw=measured, busbar_v_pu=last_v["bus"][p], far_end_v_pu=last_v["far"][p],
                        soc=soc[p], block=block_spec[p], dvdp_pu_per_kw=dvdp[p], v_limit_pu=v_lim,
                        forecast_p50_kw=fc[p]["p50"], bias_kw=bias[p], local_hour=local_h,
                        pre_outage=pre_outage, reserve_soc=reserve_soc[p], plan_kw=plan[p],
                        policy="hybrid" if cfg.get("planner") == "irt" else SWEEP_POLICY,
                        price_shift_kw=px_shift, limit_kw=guard_kw, charge_limit_kw=ccap_kw)
                    sp = decision.setpoint_kw
                    if night_kw[p][i] > 0 and sp == 0:
                        # Never lift the phase above its rating (or the guard) to charge at night.
                        lim = guard_kw if guard_kw is not None else rating_kw_phase
                        sp = -min(night_kw[p][i], max(0.0, lim - measured))
                    # BMS (world side): clip to what the pack can deliver or absorb.
                    if sp > 0:
                        sp = min(sp, (soc[p] - SOC_MIN) * cap * EFF / DT_H)
                        soc[p] -= sp * DT_H / EFF / cap
                    elif sp < 0:
                        sp = -min(-sp, (SOC_MAX - soc[p]) * cap / EFF / DT_H)
                        soc[p] -= sp * DT_H * EFF / cap
                    setp[p] = sp
                    hb = hour_bucket[i]
                    if sp > 0:
                        m["discharge_kwh_by_hour"][hb] += sp * DT_H
                        m["battery_discharge_kwh"] += sp * DT_H
                    elif sp < 0:
                        m["charge_kwh_by_hour"][hb] += -sp * DT_H
                        m["battery_charge_kwh"] += -sp * DT_H
                        phase_export = float(-np.clip(loads[phase_mask[p] & supplied], None, 0).sum())
                        m["absorbed_export_kwh"] += min(-sp, phase_export) * DT_H

            m["export_kwh"] += float(-np.clip(loads[supplied], None, 0).sum()) * DT_H
            m["energy_served_kwh"] += float(np.clip(loads[supplied], 0, None).sum()) * DT_H

            if not supplied.any():
                for p in PHASES:
                    consec[p] = 0
                top_oil, hs, faa = aging_step(top_oil if top_oil is not None else 0.0, 0.0, ambient[i])
                m["aging_hours"] += faa * DT_H
                continue

            pl = np.where(supplied, loads, 0.0)
            for letter in "abc":
                sel = hh_letter == letter
                net.asymmetric_load.loc[load_idx[sel], f"p_{letter}_mw"] = pl[sel] / 1000.0
                net.asymmetric_load.loc[load_idx[sel], f"q_{letter}_mvar"] = pl[sel] * q_factor / 1000.0
            for p in PHASES:
                net.asymmetric_sgen.at[sgen[p], f"p_{LETTER[p]}_mw"] = setp[p] / 1000.0
            run_power_flow(net)

            rt = net.res_trafo_3ph.iloc[0]
            rb_ = net.res_bus_3ph
            loading = {p: float(rt[f"loading_{LETTER[p]}_percent"]) for p in PHASES}
            k = max(loading.values()) / 100.0
            if top_oil is None:
                top_oil = TO_RISE_R * ((k * k * LOSS_RATIO + 1) / (LOSS_RATIO + 1)) ** N_EXP
            top_oil, hs, faa = aging_step(top_oil, k, ambient[i])
            m["aging_hours"] += faa * DT_H
            m["hotspot_max_c"] = max(m["hotspot_max_c"], hs)
            m["peak_loading_pct"] = max(m["peak_loading_pct"], 100 * k)
            if k > 1:
                m["overload_hours"] += DT_H
            for p in PHASES:
                m["overload_kvah"] += max(0.0, loading[p] / 100 - 1) * rating_kva_phase * DT_H
            imp = 1000.0 * float(rt["p_a_hv_mw"] + rt["p_b_hv_mw"] + rt["p_c_hv_mw"])
            m["import_kwh_by_hour"][hour_bucket[i]] += imp * DT_H
            m["peak_import_kw"] = max(m["peak_import_kw"], imp)
            if in_window(local_h[i], DISCHARGE_WINDOW_IST):
                m["evening_peak_kw"] = max(m["evening_peak_kw"], imp)
            rl = net.res_line_3ph
            m["loss_kwh"] += 1000.0 * DT_H * float(
                rl[["pl_a_mw", "pl_b_mw", "pl_c_mw"]].to_numpy().sum() + rt["pl_a_mw"] + rt["pl_b_mw"] + rt["pl_c_mw"])

            vm = np.array([rb_.at[b, f"vm_{l}_pu"] for b, l in zip(hh_bus_idx, hh_letter)])
            m["cust_min_under"] += 15.0 * float(((vm < 1 - v_lim) & supplied).sum())
            m["cust_min_over"] += 15.0 * float(((vm > 1 + v_lim) & supplied).sum())
            for p in PHASES:
                vf = float(rb_.at[far_end[p], f"vm_{LETTER[p]}_pu"])
                last_v["far"][p] = vf if not math.isnan(vf) else 1.0
                vb = float(rb_.at[root, f"vm_{LETTER[p]}_pu"])
                last_v["bus"][p] = vb if not math.isnan(vb) else 1.0
                if grid_up[p]:
                    m["far_under_min"][p] += 15.0 * (vf < 1 - v_lim)
                    m["far_over_min"][p] += 15.0 * (vf > 1 + v_lim)
                # Fuse model (sim/loop.py): sustained conductor overload trips the phase.
                if trip_left[p] > 0:
                    trip_left[p] -= 1
                    continue
                line_loading = float(np.nan_to_num(rl[f"loading_{LETTER[p]}_percent"].to_numpy()).max())
                consec[p] = consec[p] + 1 if line_loading > TRIP_THRESHOLD_PCT else 0
                if consec[p] >= TRIP_CONSECUTIVE:
                    trip_left[p], consec[p] = TRIP_REPAIR_INTERVALS, 0
                    m["trips"] += 1

        m["soc_end"] = dict(soc)
        m["peak_import_kw"] = max(m["peak_import_kw"], 0.0)
        m["evening_peak_kw"] = max(m["evening_peak_kw"], 0.0)
        m["temp_max_c"] = float(ambient.max())
        results.append({"config": config_name, "day": d.isoformat(), "metrics": m})
    return results


def persist(sweep_id: str, rows: list[dict], params: dict) -> None:
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS eval_sweep (
        sweep_id TEXT PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), params JSONB NOT NULL)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS eval_day (
        sweep_id TEXT NOT NULL REFERENCES eval_sweep(sweep_id) ON DELETE CASCADE,
        config TEXT NOT NULL, day DATE NOT NULL, metrics JSONB NOT NULL,
        PRIMARY KEY (sweep_id, config, day))""")
    cur.execute("DELETE FROM eval_sweep WHERE sweep_id = %s", (sweep_id,))
    cur.execute("INSERT INTO eval_sweep (sweep_id, params) VALUES (%s, %s)", (sweep_id, psycopg2.extras.Json(params)))
    psycopg2.extras.execute_values(cur, "INSERT INTO eval_day (sweep_id, config, day, metrics) VALUES %s",
                                   [(sweep_id, r["config"], r["day"], psycopg2.extras.Json(r["metrics"])) for r in rows])
    conn.commit()
    conn.close()


def build_irt_library(cfg_names: list[str]) -> None:
    """Huang et al.'s reference library (gateway/orchestrator/planner_irt.py): a perfect-foresight
    solve per day and phase over the whole simulated year (true net load, IEX prices), and each
    day's similarity features. Days in the week being run are excluded when blending (run_task)."""
    from eval.iex_prices import load as load_prices, latest_same_date
    from gateway.orchestrator.irt import compute_daily_features
    from gateway.orchestrator.planner_irt import build_library
    t0 = time.perf_counter()
    nb = W["scenario"]["neighbourhood"]
    rating_kw_phase = nb["transformer_kva"] / 3.0 * 0.95
    net = W["net_load"]
    days = sorted({str((ts - pd.Timedelta(minutes=15)).date()) for ts in net.index})
    phase_load = {}
    for p in PHASES:
        cols = net.columns[(W["hh"]["phase"] == p).to_numpy()]
        series = net[cols].sum(axis=1)
        phase_load[p] = {}
        for dd in days:
            idx = pd.date_range(pd.Timestamp(dd, tz="UTC") + pd.Timedelta(minutes=15), periods=96, freq="15min")
            v = series.reindex(idx).to_numpy()
            if not np.isnan(v).any():
                phase_load[p][dd] = v
    allp = latest_same_date(load_prices(PRICE_FILE), set(days))
    price_iv = {}
    for dd, hp in allp.items():
        idx = pd.date_range(pd.Timestamp(dd, tz="UTC") + pd.Timedelta(minutes=15), periods=96, freq="15min")
        lh = ((idx.hour + idx.minute / 60.0 + 5.5) % 24).to_numpy()
        price_iv[dd] = np.array([hp[int((h - 0.25) % 24)] for h in lh])
    wx = W["weather"].reset_index()
    feats = compute_daily_features(wx, nb["centroid_lat"], nb["centroid_lon"])
    W["irt_prices"], W["irt_features"], W["irt_lib"] = price_iv, feats, {}
    for c in cfg_names:
        cap, power = CONFIGS[c]["battery"]
        W["irt_lib"][c] = build_library(phase_load, price_iv, cap, power, SOC_MIN, SOC_MAX, EFF, rating_kw_phase)
    print(f"IRT library: {len(days)} days x {len(PHASES)} phases in {time.perf_counter()-t0:.0f}s", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweep-id", required=True)
    ap.add_argument("--months", type=int, nargs="*", help="restrict to these calendar months (default: all 12)")
    ap.add_argument("--configs", nargs="*", default=list(CONFIGS))
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--append", action="store_true", help="add/replace these configs in an existing sweep")
    ap.add_argument("--no-db", action="store_true", help="write the JSON only, skip Postgres")
    ap.add_argument("--scenario", default=None, help="scenario YAML (default scenario.yaml), e.g. scenario_urban.yaml")
    args = ap.parse_args()

    build_world(args.months, args.scenario, skip_forecasts=set(args.configs) == {"baseline"})
    if any(CONFIGS[c].get("planner") == "irt" for c in args.configs):
        build_irt_library([c for c in args.configs if CONFIGS[c].get("planner") == "irt"])
    tasks = [(c, w) for w in range(len(W["weeks"])) for c in args.configs]
    t0 = time.perf_counter()
    rows: list[dict] = []
    ctx = mp.get_context("fork")
    with ctx.Pool(min(args.workers, len(tasks))) as pool:
        for n, res in enumerate(pool.imap_unordered(run_task, tasks), 1):
            rows.extend(res)
            print(f"  [{n}/{len(tasks)}] {res[0]['config']} week of {res[0]['day']} "
                  f"({time.perf_counter()-t0:.0f}s)", flush=True)
    configs = {c: resolve_config(CONFIGS[c], W["scenario"]["neighbourhood"]["transformer_kva"]) for c in args.configs}
    prev = Path(f"eval/results/{args.sweep_id}.json")
    if args.append and prev.exists():
        old = json.loads(prev.read_text())
        rows = [r for r in old["rows"] if r["config"] not in configs] + rows
        configs = {**old["params"]["configs"], **configs}
    params = {"configs": configs, "weeks": [[str(d) for d in w] for w in W["weeks"]],
              "rebound_fraction": REBOUND_FRACTION, "backup_premises": W["backup"].to_dict("records"),
              "load_shedding": {str(k): [str(x) for x in v] for k, v in W["shedding"].items()},
              "scale_to_year": 365.0 / (7 * len(W["weeks"])),
              "scenario_path": args.scenario, "scenario_name": W["scenario"]["neighbourhood"]["name"],
              "transformer_kva": W["scenario"]["neighbourhood"]["transformer_kva"],
              "appliance_shares": W["scenario"]["households"]["shares"],
              "dr_event_min_peak_kw": W["dr_event_min_peak_kw"]}
    os.makedirs("eval/results", exist_ok=True)
    with open(f"eval/results/{args.sweep_id}.json", "w") as fh:
        json.dump({"params": params, "rows": rows}, fh, default=str)
    if args.no_db:
        print("--no-db: results only in the JSON file")
    else:
        persist(args.sweep_id, rows, params)
    print(f"done: {len(rows)} config-days in {time.perf_counter()-t0:.0f}s -> eval_day[{args.sweep_id}]")


if __name__ == "__main__":
    main()
