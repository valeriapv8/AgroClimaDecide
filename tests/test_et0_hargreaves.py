"""Pruebas unitarias para la aproximación de ET0 por Hargreaves."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.services.engine.et0_hargreaves import fill_et0_with_hargreaves, hargreaves_et0_mm


def test_hargreaves_reasonable_tropical_summer_range():
    # San Julián en verano (enero): Tmax=32°C, Tmin=22°C -> ET0 típica ~4-7 mm/día
    et0 = hargreaves_et0_mm(-16.9105, date(2024, 1, 15), t_max_c=32.0, t_min_c=22.0)
    assert 3.5 <= et0 <= 7.5


def test_hargreaves_handles_nan_and_zero_amplitude():
    assert np.isnan(hargreaves_et0_mm(-16.9105, date(2024, 1, 15), np.nan, 20.0))
    assert hargreaves_et0_mm(-16.9105, date(2024, 1, 15), 25.0, 25.0) == pytest.approx(0.0)


def test_fill_et0_with_hargreaves_dataframe():
    df = pd.DataFrame(
        {
            "date": [date(2024, 1, 15), date(2024, 1, 16)],
            "t_max_c": [32.0, 30.0],
            "t_min_c": [22.0, 21.0],
            "et0_mm": [np.nan, np.nan],
        }
    )
    filled = fill_et0_with_hargreaves(df, -16.9105)
    assert not filled["et0_mm"].isna().any()
    assert (filled["et0_mm"] > 0.0).all()
