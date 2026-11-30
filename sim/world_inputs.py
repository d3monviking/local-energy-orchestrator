"""sim/world_inputs.py — the day-ahead job's data, taken from the simulated world.

The day-ahead job (cloud/jobs/day_ahead.py) needs two feeds a real deployment gets from outside:

    history   each phase's gross load, as it was received (the DISCOM's day-late meter data, MDM / India Energy
              Stack, already stamped with when each reading arrived)
    weather   the weather the day will bring (a forecast service)

Here both come from the simulated world: the households' generated load and the historical weather. This class
is the only simulation-specific piece of the job. A deployment supplies another class with the same attributes
(`feeder`, `scenario`, `inputs`, `gross_history`, `static_features`, `holidays_set`) and points LEO_WORLD at it.
"""

from __future__ import annotations

import numpy as np

from sim.loop import build_true_load, train_forecast_inputs
from world.feeder import build_feeder, load_scenario
from world.weather import fetch_scenario_weather, to_15min


class WorldInputs:
    def __init__(self) -> None:
        self.scenario = load_scenario()
        self.feeder = build_feeder(self.scenario)
        weather = to_15min(fetch_scenario_weather(self.scenario))
        rng = np.random.default_rng(self.scenario["sim"]["seed"])
        true_load, true_pv, _, _ = build_true_load(self.feeder, self.scenario, weather, rng, return_truth=True)
        self.inputs, self.gross_history, self.static_features, self.holidays_set = train_forecast_inputs(
            self.feeder, self.scenario, weather, true_load, true_pv)
