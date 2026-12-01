"""personas.yaml: the simulated households' behaviour, now in a labelled assumptions file. Moving it must not change a number:
the golden values in tests/golden/personas.json were captured from the hard-coded version."""

import json
import random
from pathlib import Path

import numpy as np
import pytest
import yaml

import sim.personas as sp

GOLD = json.load(open(Path(__file__).parent / "golden" / "personas.json"))


def test_the_file_reproduces_every_number_that_used_to_be_in_the_code():
    got = {p: [v.base_accept, v.incentive_sensitivity, v.heat_sensitivity, v.fatigue_sensitivity, v.reduction_mean_frac,
               v.reduction_std_frac, list(v.blackout_hours) if v.blackout_hours else None] for p, v in sp.PERSONA_PARAMS.items()}
    assert got == GOLD["params"]
    assert [sp.HEAT_COMFORT_REF_C, sp.FATIGUE_COOLDOWN_DAYS] == GOLD["consts"]


def test_every_offer_response_is_unchanged():
    for key, acc in GOLD["acc"].items():
        persona, level, temp, gap = key.split("|")
        rng = np.random.default_rng(1234)
        accepted, kwh = 0, 0.0
        for _ in range(300):
            r = sp.respond_to_offer(persona, float(level), window_baseline_kw=1.3, window_hours=2.0, window_start_local_hour=19.0,
                                    mean_temperature_c=float(temp), days_since_last_offer=None if gap == "None" else int(gap), rng=rng)
            accepted += r.accepted
            kwh += r.verified_kwh
        assert accepted == acc and round(kwh, 6) == GOLD["kwh"][key], key


def test_the_default_equal_mix_assigns_households_exactly_as_before():
    r = random.Random(7)
    assert [sp.choose_persona(r) for _ in range(40)] == GOLD["mix_seq"]
    assert sp.choose_persona(random.Random(1), is_business=True) == "small_business"


def test_an_unequal_mix_in_the_file_is_honoured(monkeypatch):
    a = sp.load_assumptions()
    a["mix"]["residential"] = {"price_sensitive": 0.7, "comfort_first": 0.1, "already_flexible": 0.1, "non_responsive": 0.1}
    monkeypatch.setattr(sp, "_A", a)
    r = random.Random(3)
    draws = [sp.choose_persona(r) for _ in range(4000)]
    share = draws.count("price_sensitive") / len(draws)
    assert 0.66 < share < 0.74 and set(draws) == set(a["mix"]["residential"])


def test_the_file_says_what_it_is():
    a = yaml.safe_load(open(sp._FILE))
    assert a["status"] == "assumption" and a["version"] == 1
    head = open(sp._FILE).read().split("version:")[0]
    assert "ASSUMPTIONS, NOT MEASUREMENTS" in head and "never sees a household's persona" in head


@pytest.mark.parametrize("edit,message", [
    (lambda a: a["personas"].pop("non_responsive"), "no parameters"),
    (lambda a: a["personas"]["comfort_first"].pop("heat_sensitivity"), "lacks"),
    (lambda a: a["mix"]["residential"].update(price_sensitive=0.9), "sum to 1"),
    (lambda a: a["mix"]["residential"].pop("comfort_first"), "residential personas"),
])
def test_a_bad_file_is_refused_with_a_reason(tmp_path, edit, message):
    a = yaml.safe_load(open(sp._FILE))
    edit(a)
    p = tmp_path / "personas.yaml"
    p.write_text(yaml.safe_dump(a))
    with pytest.raises(ValueError, match=message):
        sp.load_assumptions(p)
