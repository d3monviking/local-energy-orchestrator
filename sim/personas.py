"""sim/personas.py — DR response behaviour, simulator side only. Owner B.

See Build Specification v1.0 §5.5 and System Architecture v3.0 §11.5.

This is ground truth the bandit (cloud/dr_engine) never sees — it only
ever observes an accept/decline and a verified kWh, the same as it would
from real households. Persona labels themselves come from
world/households.py, which already assigns one of these five to every
household and writes it to the hidden `household_truth.persona` column
(never exposed to LEO; see contracts/ddl.sql's comment on that table).

Acceptance probability: sigmoid(base + incentive_effect - heat_effect -
fatigue_effect). Reduction magnitude is drawn with normal noise around a
per-persona mean once accepted, and is what sim/loop.py subtracts from
that household's true load for the event window before sim/measure.py
turns it into synthetic meter data.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

PERSONAS = ("price_sensitive", "comfort_first", "already_flexible", "non_responsive", "small_business")


@dataclass(frozen=True)
class PersonaParams:
    base_accept: float          # logit at level 0, comfortable weather, well-rested
    incentive_sensitivity: float  # logit gain per unit of the old 0..0.75 level scale; Rs 100 = 0.75 (see respond_to_offer)
    heat_sensitivity: float     # logit loss per degree C above a comfort reference
    fatigue_sensitivity: float  # logit loss per "too-recent" offer
    reduction_mean_frac: float  # mean fractional cut to the window's baseline load, once accepted
    reduction_std_frac: float
    # small_business only: offers inside these local hours (inclusive start,
    # exclusive end) are never accepted — a shop mid-opening won't cut load.
    blackout_hours: tuple[int, int] | None = None


# The numbers live in personas.yaml, labelled as assumptions (see its header); this file is the model that uses them.
_FILE = Path(__file__).resolve().parents[1] / "personas.yaml"


def load_assumptions(path: Path = _FILE) -> dict:
    """personas.yaml, validated: every persona present with every parameter, the residential mix summing to 1."""
    a = yaml.safe_load(open(path))
    missing = [p for p in PERSONAS if p not in a["personas"]]
    if missing:
        raise ValueError(f"{path.name}: no parameters for persona(s) {missing}")
    fields = [f for f in PersonaParams.__dataclass_fields__ if f != "blackout_hours"]
    for p in PERSONAS:
        lacking = [f for f in fields if f not in a["personas"][p]]
        if lacking:
            raise ValueError(f"{path.name}: persona {p!r} lacks {lacking}")
    mix = a["mix"]["residential"]
    if set(mix) != set(PERSONAS) - {a["mix"]["business"]}:
        raise ValueError(f"{path.name}: the residential mix must name exactly the residential personas")
    if abs(sum(mix.values()) - 1.0) > 1e-9 or min(mix.values()) < 0:
        raise ValueError(f"{path.name}: the residential mix must be non-negative and sum to 1, not {sum(mix.values())}")
    return a


_A = load_assumptions()
HEAT_COMFORT_REF_C = float(_A["global"]["heat_comfort_ref_c"])
FATIGUE_COOLDOWN_DAYS = float(_A["global"]["fatigue_cooldown_days"])  # beyond this, an offer's recency has no effect
INCENTIVE_SCALE = float(_A["global"]["incentive_scale"])
PERSONAS_RESIDENTIAL = list(_A["mix"]["residential"])
PERSONA_BUSINESS = _A["mix"]["business"]

PERSONA_PARAMS: dict[str, PersonaParams] = {
    name: PersonaParams(**{**p, "blackout_hours": tuple(p["blackout_hours"]) if p.get("blackout_hours") else None})
    for name, p in _A["personas"].items()
}


def choose_persona(rng, is_business: bool = False) -> str:
    """The hidden persona for one household. Equal shares draw exactly as `rng.choice(list)` always did, so a world built
    from the default file is unchanged; unequal shares use the file's weights."""
    if is_business:
        return PERSONA_BUSINESS
    weights = list(_A["mix"]["residential"].values())
    if len(set(weights)) == 1:
        return rng.choice(PERSONAS_RESIDENTIAL)
    return rng.choices(PERSONAS_RESIDENTIAL, weights=weights)[0]


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _in_blackout(hours: tuple[int, int], window_start_hour: float) -> bool:
    lo, hi = hours
    return lo <= window_start_hour < hi


@dataclass
class OfferResponse:
    accepted: bool
    verified_kwh: float  # 0 if declined; can be returned even for a decline in principle, but kept 0 here


def respond_to_offer(
    persona: str,
    level: float,
    window_baseline_kw: float,
    window_hours: float,
    window_start_local_hour: float,
    mean_temperature_c: float,
    days_since_last_offer: float | None,
    rng: np.random.Generator,
) -> OfferResponse:
    """One household's response to one DR offer. `window_baseline_kw` is
    that household's usual load in the event window (what it would have
    drawn with no offer) — the reduction is a fraction of this, not an
    absolute LEO-wide constant, so a small household can't be asked to
    cut more than it actually uses.
    """
    params = PERSONA_PARAMS[persona]

    if params.blackout_hours is not None and _in_blackout(params.blackout_hours, window_start_local_hour):
        return OfferResponse(accepted=False, verified_kwh=0.0)

    # `level` is the offer in rupees per event. Calibrated so Rs 100 has the
    # effect the old top level (0.75) had: a price-sensitive household
    # accepts ~30% at Rs 25, ~55% at Rs 50, ~90% at Rs 100 on a mild day.
    incentive_effect = params.incentive_sensitivity * INCENTIVE_SCALE * level / 100.0
    heat_effect = params.heat_sensitivity * max(0.0, mean_temperature_c - HEAT_COMFORT_REF_C)
    if days_since_last_offer is None:
        fatigue_effect = 0.0
    else:
        recency_gap = max(0.0, FATIGUE_COOLDOWN_DAYS - days_since_last_offer)
        fatigue_effect = params.fatigue_sensitivity * recency_gap

    logit = params.base_accept + incentive_effect - heat_effect - fatigue_effect
    p_accept = _sigmoid(logit)

    if rng.random() >= p_accept:
        return OfferResponse(accepted=False, verified_kwh=0.0)

    frac = max(0.0, rng.normal(params.reduction_mean_frac, params.reduction_std_frac))
    reduction_kw = frac * window_baseline_kw
    verified_kwh = max(0.0, reduction_kw * window_hours)
    return OfferResponse(accepted=True, verified_kwh=verified_kwh)


if __name__ == "__main__":
    rng = np.random.default_rng(42)

    print("acceptance rate by persona x incentive level, 500 draws each, mild weather, no fatigue")
    print(f"{'persona':>16} " + " ".join(f"L={l:<5}" for l in (0, 0.25, 0.5, 0.75)))
    for persona in PERSONAS:
        rates = []
        for level in (0.0, 25.0, 50.0, 100.0):
            n_accept = sum(
                respond_to_offer(
                    persona, level, window_baseline_kw=1.0, window_hours=2.0,
                    window_start_local_hour=19.0, mean_temperature_c=26.0,
                    days_since_last_offer=30, rng=rng,
                ).accepted
                for _ in range(500)
            )
            rates.append(n_accept / 500)
        print(f"{persona:>16} " + " ".join(f"{r:6.2f}" for r in rates))

    print("\ncomfort_first on a hot day (38C) vs mild day (26C), level=0.5")
    for temp in (26.0, 38.0):
        n_accept = sum(
            respond_to_offer(
                "comfort_first", 50.0, window_baseline_kw=1.0, window_hours=2.0,
                window_start_local_hour=19.0, mean_temperature_c=temp,
                days_since_last_offer=30, rng=rng,
            ).accepted
            for _ in range(500)
        )
        print(f"  {temp}C: {n_accept/500:.2f}")

    print("\nsmall_business inside vs outside opening hours (9-20), level=0.5")
    for hour in (14.0, 21.0):
        n_accept = sum(
            respond_to_offer(
                "small_business", 50.0, window_baseline_kw=1.0, window_hours=2.0,
                window_start_local_hour=hour, mean_temperature_c=30.0,
                days_since_last_offer=30, rng=rng,
            ).accepted
            for _ in range(500)
        )
        print(f"  window starts at {hour:.0f}:00 -> accept rate {n_accept/500:.2f}")
