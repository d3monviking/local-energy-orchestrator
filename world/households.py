"""world/households.py — appliance-level truth load per household.

Owner A. See Build Specification v1.0 §7.1 and System Architecture v3.0
§11.5 (personas) and §4 (household_truth is hidden from LEO).

Bottom-up appliance model: each household's 15-minute true load is the sum
of a handful of components (a diurnal base load standing in for lighting/
fans/TV/misc, a cycling fridge, temperature-driven AC/cooler duty, a
scheduled pump, and business-hours load), vectorised over
(household x time) with numpy — not a single hand-drawn curve. That's
what makes the evening peak and heat dependence in aggregate load real
(§7.7's realism check): it emerges from many independent appliance
schedules, not from having been drawn that way.

Populates:
  - `appliance` rows (kind, rating_w, count) — fridge for every household,
    ac/cooler/pump if that household happens to own one.
  - `household_truth` rows (persona, has_inverter) — hidden from LEO;
    pv_tilt_deg/pv_azimuth_deg/pv_soiling are world/pv_truth.py's job, not
    this file's, and are left null here.
  - the true load timeseries itself, which is not a DDL table on its own
    — it becomes meter_interval.import_kwh net of PV once world/pv_truth.py
    and sim/measure.py combine it and mask it to what LEO can see.

Feeder.household (world/feeder.py) already carries sanctioned_load_kw,
has_pv, is_business, is_critical — the static registry attributes a
DISCOM would actually hold. AC/cooler/pump/inverter ownership is decided
here instead, since it's truth-side detail no registry carries.
"""

from __future__ import annotations

import random

import numpy as np
import pandas as pd

from sim.personas import choose_persona  # the persona mix is in personas.yaml

# (verify) Typical Indian household appliance ratings — not a datasheet,
# just plausible order-of-magnitude figures for a peri-urban connection.
APPLIANCE_RATING_KW = {
    "fridge": 0.150,
    "ac": 1.500,
    "cooler": 0.200,
    "pump": 0.750,
    # Added for the calibrated scenarios (scenario_calibrated*.yaml); ASSUMED
    # ratings, see docs/sources.md "Calibrated scenarios". Only used when the
    # scenario's `shares` names them, so existing scenarios are unchanged.
    "geyser": 2.000,       # storage water heater, typical element size
    "washer": 0.500,       # average draw over a wash cycle
    "ev": 3.300,           # CSTEP: over 90% of 2030 public e-2W chargers are 3.3 kW
    "irrigation": 3.700,   # 5 HP pump set; BESCOM's IP sets average ~18 kWh/day (KERC)
}
EXTRA_KINDS = {"has_geyser": "geyser", "has_washer": "washer", "has_ev": "ev", "has_irrigation": "irrigation"}

IST_OFFSET_HOURS = 5.5  # weather/ts is stored UTC; diurnal behaviour is local (§1.5)


def assign_ownership_and_truth(
    household_df: pd.DataFrame, shares: dict, rng: np.random.Generator
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Decide AC/cooler/pump/inverter ownership and hidden persona per
    household. Returns (appliance_rows, household_truth_rows).
    """
    n = len(household_df)
    has_ac = rng.random(n) < shares.get("has_ac", 0.20)
    has_cooler = rng.random(n) < shares.get("has_cooler", 0.35)
    has_pump = rng.random(n) < shares.get("has_pump", 0.15)
    has_inverter = rng.random(n) < shares.get("has_inverter", 0.10)
    # Extra appliances: drawn only when the scenario names them, after the
    # four draws above, so a scenario without them gets the same world as before.
    extra_flags = {k: rng.random(n) < shares[k] for k in EXTRA_KINDS if k in shares}

    appliance_rows = []
    truth_rows = []
    py_rng = random.Random(int(rng.integers(0, 2**31)))

    for i, row in enumerate(household_df.itertuples()):
        appliance_rows.append(
            {"household_id": row.id, "kind": "fridge", "rating_w": APPLIANCE_RATING_KW["fridge"] * 1000, "count": 1}
        )
        if has_ac[i]:
            appliance_rows.append(
                {"household_id": row.id, "kind": "ac", "rating_w": APPLIANCE_RATING_KW["ac"] * 1000, "count": 1}
            )
        if has_cooler[i]:
            appliance_rows.append(
                {"household_id": row.id, "kind": "cooler", "rating_w": APPLIANCE_RATING_KW["cooler"] * 1000, "count": 1}
            )
        if has_pump[i]:
            appliance_rows.append(
                {"household_id": row.id, "kind": "pump", "rating_w": APPLIANCE_RATING_KW["pump"] * 1000, "count": 1}
            )

        for flag, kind in EXTRA_KINDS.items():
            if flag in extra_flags and extra_flags[flag][i]:
                appliance_rows.append(
                    {"household_id": row.id, "kind": kind, "rating_w": APPLIANCE_RATING_KW[kind] * 1000, "count": 1}
                )

        persona = choose_persona(py_rng, bool(row.is_business))
        truth_rows.append({
            "household_id": row.id,
            "persona": persona,
            "pv_tilt_deg": None,
            "pv_azimuth_deg": None,
            "pv_soiling": None,
            "has_inverter": bool(has_inverter[i]),
        })

    ownership = pd.DataFrame({"household_id": household_df["id"], "has_ac": has_ac,
                               "has_cooler": has_cooler, "has_pump": has_pump})
    for flag, arr in extra_flags.items():
        ownership[flag] = arr
    return pd.DataFrame(appliance_rows), pd.DataFrame(truth_rows), ownership


def _overlap(hour_ist: np.ndarray, start: np.ndarray, dur_h: np.ndarray) -> np.ndarray:
    """Fraction of the 15-min interval starting at hour_ist covered by [start, start + dur)."""
    return np.clip(np.minimum(hour_ist + 0.25, start + dur_h) - np.maximum(hour_ist, start), 0.0, 0.25) / 0.25


def pump_schedule(ownership: pd.DataFrame, cfg: dict, seed: int) -> pd.DataFrame:
    """Per-owner sump-to-overhead-tank pump habit: one morning and one
    evening run at the home's own start times, each `minutes` long, drawn
    once from cfg ranges. Own rng, so the rest of the world is unchanged."""
    r = np.random.default_rng(seed)
    n = len(ownership)
    out = ownership.copy()
    out["pump_kw"] = float(cfg.get("rating_kw", APPLIANCE_RATING_KW["pump"]))
    out["pump_am_start"] = r.uniform(*cfg["am_start_ist"], size=n)
    out["pump_pm_start"] = r.uniform(*cfg["pm_start_ist"], size=n)
    out["pump_minutes"] = r.uniform(*cfg["minutes"], size=n)
    return out


def _bell(x: np.ndarray, center: np.ndarray, width: float) -> np.ndarray:
    return np.exp(-((x - center) ** 2) / (2 * width ** 2))


def generate_true_load(
    household_df: pd.DataFrame,
    ownership: pd.DataFrame,
    weather_15min: pd.DataFrame,
    rng: np.random.Generator,
    base_load_frac: tuple[float, float] = (0.10, 0.20),
    parts: dict | None = None,
    ev: tuple[float, float] | None = None,
) -> pd.DataFrame:
    """15-minute true load in kW for every household over the weather
    series' time range. Returns a wide DataFrame indexed by `ts`, one
    column per household id.

    `parts`: if a dict is given, it is filled with the flexible appliance loads (same draws, same
    noise, so they are exactly inside the total): "cooling" (AC + cooler: can be turned down) and
    "shiftable" (pump, washer, EV: can be run later), "geyser" (morning water heating), each a DataFrame like the return value. Used
    by appliance-based DR (eval/sweep.py). No extra random draws, so the world is unchanged.
    """
    ts = weather_15min["ts"]
    n_t = len(weather_15min)
    n_h = len(household_df)

    hour_ist = (((ts.dt.hour + ts.dt.minute / 60.0) + IST_OFFSET_HOURS) % 24).to_numpy()[None, :]
    temp_c = weather_15min["temperature_c"].to_numpy()[None, :]

    sanctioned_kw = household_df["sanctioned_load_kw"].to_numpy()[:, None]
    is_business = household_df["is_business"].to_numpy()[:, None].astype(float)
    has_ac = ownership["has_ac"].to_numpy()[:, None].astype(float)
    has_cooler = ownership["has_cooler"].to_numpy()[:, None].astype(float)
    has_pump = ownership["has_pump"].to_numpy()[:, None].astype(float)

    # Base load: lighting/fans/TV/misc. Morning and evening bumps, staggered
    # per household so 60 households don't peak in perfect lockstep.
    jitter_h = rng.uniform(-0.4, 0.4, size=(n_h, 1))
    base_scale_kw = sanctioned_kw * rng.uniform(base_load_frac[0], base_load_frac[1], size=(n_h, 1))
    base_kw = base_scale_kw * (
        0.35
        + 0.5 * _bell(hour_ist, 7.5 + jitter_h, 1.5)
        + 1.0 * _bell(hour_ist, 20.0 + jitter_h, 2.0)
    )

    # Fridge: compressor duty-cycles roughly every hour, phase-staggered.
    fridge_duty = 0.35
    fridge_phase_h = rng.uniform(0, 1.0, size=(n_h, 1))
    cycle_pos = ((hour_ist + fridge_phase_h) % 1.0)
    fridge_kw = np.where(cycle_pos < fridge_duty, APPLIANCE_RATING_KW["fridge"], 0.0)

    # AC: duty rises with temperature above a comfort threshold, only when
    # people are typically home/awake to run it.
    ac_duty = np.clip((temp_c - 26.0) / 8.0, 0.0, 1.0)
    ac_hours = ((hour_ist >= 10) & (hour_ist <= 23)).astype(float)
    ac_kw = has_ac * APPLIANCE_RATING_KW["ac"] * ac_duty * ac_hours

    # Cooler: cheaper, lower onset threshold, similar active window.
    cooler_duty = np.clip((temp_c - 24.0) / 10.0, 0.0, 1.0)
    cooler_hours = ((hour_ist >= 9) & (hour_ist <= 22)).astype(float)
    cooler_kw = has_cooler * APPLIANCE_RATING_KW["cooler"] * cooler_duty * cooler_hours

    # Pump: two daily runs, no temperature dependence. Scenarios with a
    # `households.pump` block give each owner its own start times and run
    # length (ownership columns from pump_schedule); otherwise the original
    # fixed 06-07 and 18-19 IST windows.
    if "pump_am_start" in ownership:
        dur = ownership["pump_minutes"].to_numpy()[:, None] / 60.0
        pump_window = sum(_overlap(hour_ist, ownership[c].to_numpy()[:, None], dur) for c in ("pump_am_start", "pump_pm_start"))
        pump_kw = has_pump * ownership["pump_kw"].to_numpy()[:, None] * pump_window
    else:
        pump_window = (((hour_ist >= 6) & (hour_ist < 7)) | ((hour_ist >= 18) & (hour_ist < 19))).astype(float)
        pump_kw = has_pump * APPLIANCE_RATING_KW["pump"] * pump_window

    # Business load: extra draw during opening hours.
    business_hours = ((hour_ist >= 9) & (hour_ist <= 20)).astype(float)
    business_kw = is_business * sanctioned_kw * 0.30 * business_hours

    total_kw = base_kw + fridge_kw + ac_kw + cooler_kw + pump_kw + business_kw
    shift_kw = pump_kw + 0.0

    # Extra appliances (calibrated scenarios only). Each owner gets a fixed
    # daily habit, drawn once. All schedules are ASSUMPTIONS (docs/sources.md).
    def _flag(name):
        return ownership[name].to_numpy()[:, None].astype(float) if name in ownership else None

    geyser_kw = np.zeros((1, n_t))
    if _flag("has_geyser") is not None:   # one ~1 h heating run, early morning
        start = rng.uniform(5.5, 7.5, size=(n_h, 1))
        on = ((hour_ist >= start) & (hour_ist < start + 1.0)).astype(float)
        geyser_kw = _flag("has_geyser") * APPLIANCE_RATING_KW["geyser"] * on
        total_kw = total_kw + geyser_kw
    if _flag("has_washer") is not None:   # one ~1 h cycle: 60% morning habit, 40% evening habit
        evening = rng.random(size=(n_h, 1)) < 0.4
        start = np.where(evening, rng.uniform(18.0, 21.0, size=(n_h, 1)), rng.uniform(7.0, 10.0, size=(n_h, 1)))
        on = ((hour_ist >= start) & (hour_ist < start + 1.0)).astype(float)
        total_kw = total_kw + _flag("has_washer") * APPLIANCE_RATING_KW["washer"] * on
        shift_kw = shift_kw + _flag("has_washer") * APPLIANCE_RATING_KW["washer"] * on
    if _flag("has_ev") is not None:       # one evening charge: default ~1 h at 3.3 kW; `ev` = (kW, hours) overrides
        start = rng.uniform(19.0, 22.0, size=(n_h, 1))
        if ev:   # e.g. a home e-scooter charger: lower power, longer, may run past midnight
            ev_kw, ev_h = ev
            dur = np.full((n_h, 1), float(ev_h))
            on = _overlap(hour_ist, start, dur) + _overlap(hour_ist, start - 24.0, dur)
        else:    # unchanged default (existing worlds reproduce exactly)
            ev_kw = APPLIANCE_RATING_KW["ev"]
            on = ((hour_ist >= start) & (hour_ist < start + 1.0)).astype(float)
        total_kw = total_kw + _flag("has_ev") * ev_kw * on
        shift_kw = shift_kw + _flag("has_ev") * ev_kw * on
    if _flag("has_irrigation") is not None:   # ~5 h daytime run: 3.7 kW x 4.9 h = 18 kWh/day
        start = rng.uniform(6.0, 10.0, size=(n_h, 1))
        on = ((hour_ist >= start) & (hour_ist < start + 4.9)).astype(float)
        total_kw = total_kw + _flag("has_irrigation") * APPLIANCE_RATING_KW["irrigation"] * on
    noise = rng.normal(1.0, 0.05, size=(n_h, n_t))
    total_kw = np.clip(total_kw * noise, 0.03, None)  # small standby floor, never negative
    if parts is not None:
        cols, idx = household_df["id"].to_numpy(), ts.to_numpy()
        for name, arr in (("cooling", ac_kw + cooler_kw), ("shiftable", shift_kw), ("geyser", geyser_kw)):
            arr = np.broadcast_to(arr, (n_h, n_t)) * noise
            parts[name] = pd.DataFrame(np.minimum(arr, total_kw).T.astype(np.float32), index=idx, columns=cols).rename_axis("ts")

    return pd.DataFrame(total_kw.T, index=ts.to_numpy(), columns=household_df["id"].to_numpy()).rename_axis("ts")


def unrecorded_load_kw(household_df: pd.DataFrame, weather_15min: pd.DataFrame, frac: float) -> np.ndarray:
    """Load that reaches the transformer but is not in the consumer records:
    unauthorised connections and load added beyond what was assessed (CEA O&M
    guidelines, p. 30; BESCOM's failure-cause list; KERC Ch. 4). Returned as
    an (n_times, n_households) array: `frac` of each household's sanctioned
    load, on the ordinary household diurnal shape. `frac` is a FITTED
    assumption, not a measurement: nothing published measures it.
    """
    ts = weather_15min["ts"]
    hour_ist = (((ts.dt.hour + ts.dt.minute / 60.0) + IST_OFFSET_HOURS) % 24).to_numpy()[:, None]
    shape = 0.35 + 0.5 * _bell(hour_ist, 7.5, 1.5) + 1.0 * _bell(hour_ist, 20.0, 2.0)
    return frac * shape * household_df["sanctioned_load_kw"].to_numpy()[None, :]


if __name__ == "__main__":
    from world.feeder import build_feeder, load_scenario
    from world.weather import fetch_scenario_weather, to_15min

    scenario = load_scenario()
    feeder = build_feeder(scenario)
    rng = np.random.default_rng(scenario["sim"]["seed"])

    appliances, truth, ownership = assign_ownership_and_truth(feeder.household, scenario["households"]["shares"], rng)
    print(f"appliance rows: {len(appliances)}  (expect >= {len(feeder.household)}, one fridge each plus extras)")
    print(appliances["kind"].value_counts())
    print(f"\npersona mix:\n{truth['persona'].value_counts()}")
    print(f"households with inverter: {truth['has_inverter'].sum()} / {len(truth)}")

    weather_hourly = fetch_scenario_weather(scenario)
    weather_15min = to_15min(weather_hourly)

    load = generate_true_load(feeder.household, ownership, weather_15min, rng)
    print(f"\ntrue load shape: {load.shape} (expect {len(weather_15min)} x {len(feeder.household)})")

    daily_mean = load.mean(axis=1)
    peak_ts = daily_mean.idxmax()
    # 1-4 AM IST == 19:30-22:30 UTC the previous day.
    overnight_ist = daily_mean[daily_mean.index.hour.isin([20, 21, 22])]
    trough_ts = overnight_ist.idxmin()
    print(f"aggregate peak: {daily_mean.max():.3f} kW/household at {peak_ts} UTC")
    print(f"overnight (IST) trough: {daily_mean[trough_ts]:.3f} kW/household at {trough_ts} UTC")
    print(f"total connected sanctioned load: {feeder.household['sanctioned_load_kw'].sum():.1f} kW")
    print(f"peak aggregate demand: {load.sum(axis=1).max():.1f} kW")
