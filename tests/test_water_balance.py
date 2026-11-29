"""Pruebas unitarias para el balance hídrico diario FAO-56."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.services.engine.params import load_agronomy_params
from app.services.engine.water_balance import run_water_balance


def _synthetic_climate(
    start: date,
    days: int,
    rain_mm: float = 0.0,
    et0_mm: float = 5.0,
) -> pd.DataFrame:
    dates = [start + timedelta(days=i) for i in range(days)]
    return pd.DataFrame(
        {
            "date": dates,
            "rain_mm": [rain_mm] * days,
            "t_max_c": [30.0] * days,
            "t_min_c": [20.0] * days,
            "et0_mm": [et0_mm] * days,
            "soil_wetness_root": [np.nan] * days,
        }
    )


def test_zero_rain_decreases_storage_and_increases_stress():
    cfg = load_agronomy_params()
    sowing = date(2023, 11, 15)
    clim = _synthetic_climate(sowing, 120, rain_mm=0.0, et0_mm=5.0)

    wb = run_water_balance(clim, sowing, cycle_days=115, cfg=cfg)
    assert wb["storage_mm"].is_monotonic_decreasing
    assert wb["stress"].iloc[-1] > cfg.risk_thresholds.water_stress_red


def test_abundant_rain_keeps_no_stress_and_produces_drainage():
    cfg = load_agronomy_params()
    sowing = date(2023, 11, 15)
    clim = _synthetic_climate(sowing, 120, rain_mm=30.0, et0_mm=4.0)

    wb = run_water_balance(clim, sowing, cycle_days=115, cfg=cfg)
    assert (wb["ks"] == 1.0).all()
    assert (wb["stress"] == 0.0).all()
    assert (wb["drainage_mm"] > 0.0).any()


def test_mass_conservation_every_day():
    cfg = load_agronomy_params()
    sowing = date(2023, 11, 15)
    clim = _synthetic_climate(sowing, 120, rain_mm=4.0, et0_mm=5.0)
    # Variar lluvia algunos días
    clim.loc[10:15, "rain_mm"] = 45.0
    clim.loc[30:50, "rain_mm"] = 0.0

    awc = 100.0
    init_frac = 0.65
    wb = run_water_balance(
        clim, sowing, cycle_days=115, awc_mm=awc, initial_moisture_fraction=init_frac, cfg=cfg
    )

    prev_storage = awc * init_frac
    for row in wb.itertuples(index=False):
        expected = prev_storage + row.rain - row.eta - row.drainage_mm
        assert row.storage_mm == pytest.approx(expected, abs=1e-9)
        prev_storage = row.storage_mm


def test_nan_in_cycle_raises_clear_error():
    cfg = load_agronomy_params()
    sowing = date(2023, 11, 15)
    clim = _synthetic_climate(sowing, 120, rain_mm=5.0, et0_mm=5.0)
    clim.loc[20, "et0_mm"] = np.nan

    with pytest.raises(ValueError) as exc:
        run_water_balance(clim, sowing, cycle_days=115, cfg=cfg)
    assert "faltantes" in str(exc.value).lower()
