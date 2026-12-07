"""Settlement budgets Stream 1/2 from a year's pool, not one day's revenue
(cloud/settlement/run_settlement.py). No database needed."""

import json

from cloud.settlement import run_settlement as rs


def _write(tmp_path, budget_rs, dr_rs):
    p = tmp_path / "econ_year.json"
    p.write_text(json.dumps({"recommended": "leo_60_15_pxgd_sun_nc_cc", "results": [
        {"config": "dr_only", "operator": {"budget": 1.0}, "households": {"dr_incentives_rs": 0.0}},
        {"config": "leo_60_15_pxgd_sun_nc_cc", "operator": {"budget": budget_rs}, "households": {"dr_incentives_rs": dr_rs}},
    ]}))
    return p


def test_pool_is_what_dr_leaves_of_the_recommended_design(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "ECON_YEAR_PATH", _write(tmp_path, 95786.10, 53552.68))
    assert rs.annual_stream_pool_paise() == 4223342


def test_pool_never_negative(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "ECON_YEAR_PATH", _write(tmp_path, 100.0, 500.0))
    assert rs.annual_stream_pool_paise() == 0


def test_no_sweep_output_means_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "ECON_YEAR_PATH", tmp_path / "missing.json")
    assert rs.annual_stream_pool_paise() is None


def test_older_design_means_fallback(tmp_path, monkeypatch):
    p = _write(tmp_path, 95786.10, 53552.68)
    p.write_text(p.read_text().replace("leo_60_15_pxgd_sun_nc_cc", "leo_60_15_smart"))
    monkeypatch.setattr(rs, "ECON_YEAR_PATH", p)
    assert rs.annual_stream_pool_paise() is None
