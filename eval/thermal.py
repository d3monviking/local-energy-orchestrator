"""IEEE C57.91 clause 7 thermal model: shared by the sweep (eval/sweep.py) and
the DISCOM transformer endpoint (cloud/routes/discom.py)."""

from __future__ import annotations

import math

# IEEE C57.91 clause 7 thermal model, ONAN distribution transformer.
# (verify) IS 1180 DTs are specified for a 50 C design ambient with lower
# rises; these IEEE 65 C-rise constants are the published defaults. Used
# for the LEO/baseline RATIO of ageing, which is far less sensitive to
# the constants than the absolute value.
TO_RISE_R, HS_GRAD_R, LOSS_RATIO, N_EXP, M_EXP, TAU_TO_MIN = 55.0, 25.0, 4.5, 0.8, 0.8, 180.0


def aging_step(top_oil_rise: float, k: float, ambient_c: float) -> tuple[float, float, float]:
    ult = TO_RISE_R * ((k * k * LOSS_RATIO + 1) / (LOSS_RATIO + 1)) ** N_EXP
    top_oil_rise = ult + (top_oil_rise - ult) * math.exp(-15.0 / TAU_TO_MIN)
    hot_spot = ambient_c + top_oil_rise + HS_GRAD_R * k ** (2 * M_EXP)
    faa = math.exp(15000.0 / 383.0 - 15000.0 / (hot_spot + 273.0))
    return top_oil_rise, hot_spot, faa
