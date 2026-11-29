"""Pruebas unitarias para el motor de escenarios contrafactuales con deltas."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.services.engine.harvest_curve import LotInput
from app.services.engine.scenarios import ScenarioChange, compare


def _synthetic_history() -> pd.DataFrame:
    rows = []
    cur = date(2018, 1, 1)
    end = date(2024, 5, 31)
    while cur <= end:
        rain = 3.2 if (cur >= date(2023, 10, 1)) else 3.5
        rows.append(
            {
                "date": cur,
                "rain_mm": rain,
                "t_max_c": 31.0,
                "t_min_c": 21.0,
                "et0_mm": 4.8,
                "soil_wetness_root": np.nan,
            }
        )
        cur += timedelta(days=1)
    return pd.DataFrame(rows)


def test_empty_change_produces_zero_deltas():
    hist = _synthetic_history()
    lots = [LotInput(lot_id=1, hectares=100.0, sowing_date=date(2023, 11, 15))]
    res = compare(lots, hist, date(2024, 1, 15), ScenarioChange())

    assert res.deltas.total_tons_normal.delta == pytest.approx(0.0)
    assert res.deltas.total_tons_normal.delta_pct == pytest.approx(0.0)
    assert res.deltas.peak_week_shift_weeks == 0
    assert res.deltas.pct_ha_high_risk_delta_pp == pytest.approx(0.0)
    assert all(w.delta_tons_normal == 0.0 for w in res.deltas.weekly)


def test_dry_days_and_negative_rain_pct_do_not_increase_normal_tons():
    hist = _synthetic_history()
    lots = [LotInput(lot_id=1, hectares=100.0, sowing_date=date(2023, 11, 15))]
    as_of = date(2024, 1, 15)

    res_dry = compare(lots, hist, as_of, ScenarioChange(dry_days=14))
    assert res_dry.deltas.total_tons_normal.simulated <= res_dry.deltas.total_tons_normal.base + 1e-9

    res_neg = compare(lots, hist, as_of, ScenarioChange(rain_pct=-40.0))
    assert res_neg.deltas.total_tons_normal.simulated <= res_neg.deltas.total_tons_normal.base + 1e-9


def test_sowing_shift_plus_15_shifts_peak_week_forward():
    hist = _synthetic_history()
    lots = [LotInput(lot_id=1, hectares=100.0, sowing_date=date(2023, 11, 15))]
    res = compare(lots, hist, date(2024, 1, 15), ScenarioChange(sowing_shift_days=15))

    assert res.deltas.peak_week_shift_weeks > 0


def test_sowing_shift_after_as_of_does_not_fail():
    hist = _synthetic_history()
    lots = [LotInput(lot_id=1, hectares=80.0, sowing_date=date(2023, 12, 20))]
    as_of = date(2024, 1, 5)
    # 2023-12-20 + 30 días = 2024-01-19 > as_of (2024-01-05)
    res = compare(lots, hist, as_of, ScenarioChange(sowing_shift_days=30))

    assert len(res.simulated.weeks) == 1
    assert res.deltas.total_tons_normal.simulated > 0.0
