"""Perez transposition returns NaN when the sun sits on the horizon with zero irradiance. A NaN in one forecast interval
silently disabled the DR trigger for the whole day (2026-12-06), so both PV models must return 0 W there."""
import numpy as np
import pandas as pd

from gateway.forecast.pv_model import unit_pv_output_kw
from world.pv_truth import true_ac_output_kw


def _sunrise_weather():
    # Delhi, 9 June 2026, 05:15-05:45 IST: the 05:30 IST interval returned NaN before the fix.
    ts = pd.date_range("2026-06-08 23:45", periods=3, freq="15min", tz="UTC")
    return pd.DataFrame({"ts": ts, "temperature_c": 32.0, "humidity_pct": 40.0, "wind_speed_ms": 2.0,
                         "ghi_w_m2": [0.0, 0.0, 11.75], "dni_w_m2": [0.0, 0.0, 15.4], "dhi_w_m2": [0.0, 0.0, 9.75]})


def test_forecast_pv_finite_at_sunrise():
    out = unit_pv_output_kw(28.70, 77.10, _sunrise_weather()).to_numpy()
    assert np.isfinite(out).all()
    assert out[1] == 0.0


def test_true_pv_finite_at_sunrise():
    out = np.asarray(true_ac_output_kw(28.70, 77.10, 15.0, 180.0, 0.97, 3.0, _sunrise_weather()))
    assert np.isfinite(out).all()
