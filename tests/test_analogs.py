"""Pruebas unitarias para años análogos y prevención de fuga de datos futuros."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.services.engine.analogs import analyze_analogs


def _build_synthetic_history(
    years: list[int],
    daily_rain_by_year: dict[int, float],
    daily_et0: float = 4.5,
) -> pd.DataFrame:
    rows = []
    for yr in years:
        start = date(yr, 10, 1)
        end = date(yr + 1, 5, 1)
        cur = start
        rain_val = daily_rain_by_year[yr]
        while cur <= end:
            rows.append(
                {
                    "date": cur,
                    "rain_mm": rain_val,
                    "t_max_c": 31.0,
                    "t_min_c": 21.0,
                    "et0_mm": daily_et0,
                    "soil_wetness_root": np.nan,
                }
            )
            cur += timedelta(days=1)
    return pd.DataFrame(rows)


def test_anti_leakage_altering_future_does_not_change_analogs_or_class():
    # 6 años históricos (lluvia 1..6 mm/día) + campaña actual 2023 (lluvia 1.2 mm/día)
    rain_map = {
        2017: 1.0,
        2018: 2.0,
        2019: 3.0,
        2020: 4.0,
        2021: 5.0,
        2022: 6.0,
        2023: 1.2,
    }
    hist_base = _build_synthetic_history(list(rain_map.keys()), rain_map)
    sowing = date(2023, 11, 15)
    as_of = date(2024, 1, 15)  # cruza fin de año

    res_base = analyze_analogs(hist_base, sowing, cycle_days=115, as_of_date=as_of, k=3)

    # Alterar drásticamente los datos posteriores a as_of_date en la campaña actual
    hist_tampered = hist_base.copy()
    hist_tampered.loc[hist_tampered["date"] > as_of, "rain_mm"] = 99.0
    hist_tampered.loc[hist_tampered["date"] > as_of, "et0_mm"] = 12.0

    res_tampered = analyze_analogs(hist_tampered, sowing, cycle_days=115, as_of_date=as_of, k=3)

    assert res_base.campaign_class == res_tampered.campaign_class == "dry"
    assert [a.sowing_year for a in res_base.analogs] == [a.sowing_year for a in res_tampered.analogs]
    assert res_base.scenarios["dry"].rain_mm == res_tampered.scenarios["dry"].rain_mm


def test_expected_analogs_and_terciles_and_year_crossing():
    rain_map = {
        2015: 1.0,
        2016: 2.0,
        2017: 3.0,
        2018: 4.0,
        2019: 5.0,
        2020: 6.0,
        2023: 5.9,  # muy parecido a 2020 y 2019 -> húmedo
    }
    hist = _build_synthetic_history(list(rain_map.keys()), rain_map)
    sowing = date(2023, 11, 20)
    as_of = date(2024, 1, 10)  # ventana cruza de 2023 a 2024

    res = analyze_analogs(hist, sowing, cycle_days=115, as_of_date=as_of, k=3)
    assert res.campaign_class == "wet"
    assert [a.sowing_year for a in res.analogs] == [2020, 2019, 2018]
    assert res.scenarios["dry"].analog_sowing_year == 2018
    assert res.scenarios["normal"].analog_sowing_year == 2019
    assert res.scenarios["wet"].analog_sowing_year == 2020
    assert len(res.scenarios["normal"].dates) == (sowing + timedelta(days=115) - as_of).days


def test_use_all_years_option():
    rain_map = {yr: float(idx + 1) for idx, yr in enumerate(range(2015, 2022))}
    rain_map[2023] = 4.0
    hist = _build_synthetic_history(list(rain_map.keys()), rain_map)

    res_all = analyze_analogs(
        hist, date(2023, 11, 15), cycle_days=100, as_of_date=date(2024, 1, 5), k=3, use_all_years=True
    )
    assert res_all.used_all_years is True
    assert res_all.scenarios["dry"].analog_sowing_year == 2015
    assert res_all.scenarios["wet"].analog_sowing_year == 2021
