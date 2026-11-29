"""Pruebas unitarias para la curva de cosecha semanal con tres escenarios."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.services.engine.harvest_curve import LotInput, build_harvest_curve
from app.services.engine.params import load_agronomy_params


def _synthetic_multiyear_climate(
    years: list[int],
    rain_by_year: dict[int, float],
    et0: float = 4.5,
) -> pd.DataFrame:
    rows = []
    for yr in years:
        cur = date(yr, 10, 1)
        end = date(yr + 1, 5, 1)
        rain = rain_by_year[yr]
        while cur <= end:
            rows.append(
                {
                    "date": cur,
                    "rain_mm": rain,
                    "t_max_c": 31.0,
                    "t_min_c": 21.0,
                    "et0_mm": et0,
                    "soil_wetness_root": np.nan,
                }
            )
            cur += timedelta(days=1)
    return pd.DataFrame(rows)


def test_harvest_curve_hectares_sum_and_scenario_ordering():
    rain_map = {
        2018: 1.0,
        2019: 2.5,
        2020: 4.0,
        2021: 5.5,
        2022: 7.0,
        2023: 3.0,
    }
    hist = _synthetic_multiyear_climate(list(rain_map.keys()), rain_map)
    lots = [
        LotInput(lot_id=1, hectares=40.0, sowing_date=date(2023, 11, 10)),
        LotInput(lot_id=2, hectares=60.0, sowing_date=date(2023, 11, 20)),
        LotInput(lot_id=3, hectares=25.0, sowing_date=date(2023, 11, 20)),
    ]
    res = build_harvest_curve(lots, hist, as_of_date=date(2024, 1, 15))

    total_ha = sum(w.ha_harvest for w in res.weeks)
    assert total_ha == pytest.approx(125.0)
    assert res.meta.yield_basis == "relative_to_climatology"
    assert res.meta.assumption is True

    for w in res.weeks:
        assert w.tons_dry <= w.tons_normal + 1e-9
        assert w.tons_normal <= w.tons_wet + 1e-9


def test_harvest_curve_anti_leakage():
    rain_map = {2018: 1.0, 2019: 2.5, 2020: 4.0, 2021: 5.5, 2022: 7.0, 2023: 3.0}
    hist_base = _synthetic_multiyear_climate(list(rain_map.keys()), rain_map)
    lots = [LotInput(lot_id=1, hectares=100.0, sowing_date=date(2023, 11, 15))]
    as_of = date(2024, 1, 15)

    res1 = build_harvest_curve(lots, hist_base, as_of_date=as_of)

    hist_tampered = hist_base.copy()
    hist_tampered.loc[hist_tampered["date"] > as_of, "rain_mm"] = 120.0
    res2 = build_harvest_curve(lots, hist_tampered, as_of_date=as_of)

    assert res1.weeks == res2.weeks
    assert res1.meta.campaign_class == res2.meta.campaign_class


def test_average_historical_year_yields_near_base_yield():
    cfg = load_agronomy_params()
    # Todos los años históricos iguales -> F_clim == factor_campaña -> toneladas == ha * base_yield
    rain_map = {yr: 4.0 for yr in [2018, 2019, 2020, 2021, 2022, 2023]}
    hist = _synthetic_multiyear_climate(list(rain_map.keys()), rain_map)
    lots = [LotInput(lot_id=1, hectares=100.0, sowing_date=date(2023, 11, 15))]

    res = build_harvest_curve(lots, hist, as_of_date=date(2024, 2, 1), cfg=cfg)
    expected_tons = 100.0 * cfg.crop.base_yield_t_ha
    total_normal = sum(w.tons_normal for w in res.weeks)
    assert total_normal == pytest.approx(expected_tons, rel=0.02)
