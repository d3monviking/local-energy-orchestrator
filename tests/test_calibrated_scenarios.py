"""The calibrated scenarios add appliances, a base-load scale and unrecorded
load. None of that may change the original scenarios: their true load is
pinned by hash against the code as it was before the additions."""
import hashlib
from pathlib import Path

import numpy as np
import pytest

from sim.loop import build_true_load
from world.feeder import build_feeder, load_scenario
from world.households import assign_ownership_and_truth, unrecorded_load_kw
from world.weather import fetch_scenario_weather, to_15min

ROOT = Path(__file__).resolve().parent.parent
# sha256[:16] of the rounded true-load matrix, computed on the commit before the additions
LEGACY = {"scenario_demo_v1.yaml": "847bad97802675db",  # the pre-2026-12-06 scenario.yaml
          "scenario_urban.yaml": "d9811f8fea3ee774"}


def _world(name):
    sc = load_scenario(ROOT / name)
    return sc, build_feeder(sc), to_15min(fetch_scenario_weather(sc))


@pytest.mark.parametrize("name", list(LEGACY))
def test_original_scenarios_unchanged(name):
    sc, feeder, weather = _world(name)
    true_load, _, _ = build_true_load(feeder, sc, weather, np.random.default_rng(sc["sim"]["seed"]))
    assert hashlib.sha256(np.round(true_load.to_numpy(), 9).tobytes()).hexdigest()[:16] == LEGACY[name]


def test_calibrated_scenarios_have_the_extra_appliances():
    sc, feeder, _ = _world("scenario_calibrated.yaml")
    app, _, own = assign_ownership_and_truth(feeder.household, sc["households"]["shares"],
                                             np.random.default_rng(sc["sim"]["seed"]))
    kinds = app["kind"].value_counts().to_dict()
    for k in ("geyser", "washer", "ev", "irrigation"):
        assert kinds.get(k, 0) > 0, k
    assert {"has_geyser", "has_washer", "has_ev", "has_irrigation"} <= set(own.columns)


def test_urban_calibrated_has_no_irrigation():
    sc, feeder, _ = _world("scenario_urban_calibrated.yaml")
    app, _, _ = assign_ownership_and_truth(feeder.household, sc["households"]["shares"],
                                           np.random.default_rng(sc["sim"]["seed"]))
    assert "irrigation" not in set(app["kind"])


def test_unrecorded_load_is_exactly_the_stated_fraction_and_adds_on_top():
    sc, feeder, weather = _world("scenario_calibrated.yaml")
    sc["households"]["unrecorded_load_frac"] = 0.0
    base, _, _ = build_true_load(feeder, sc, weather, np.random.default_rng(sc["sim"]["seed"]))
    sc["households"]["unrecorded_load_frac"] = 0.1
    more, _, _ = build_true_load(feeder, sc, weather, np.random.default_rng(sc["sim"]["seed"]))
    extra = unrecorded_load_kw(feeder.household, weather, 0.1)
    assert np.allclose((more - base).to_numpy(), extra)
    assert (extra >= 0).all() and extra.sum() > 0


def test_every_calibrated_parameter_is_labelled():
    # each share line in the calibrated files must say where it comes from or that it is an assumption/unchanged
    for name in ("scenario_calibrated.yaml", "scenario_urban_calibrated.yaml"):
        text = (ROOT / name).read_text().split("shares:")[1].split("battery_blocks:")[0]
        for line in text.splitlines():
            if line.strip().startswith("has_") or line.strip().startswith("is_"):
                assert "#" in line, f"{name}: unlabelled parameter: {line.strip()}"
