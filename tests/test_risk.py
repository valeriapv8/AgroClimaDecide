"""Pruebas unitarias para el semáforo de riesgo por lote y por zona."""

from datetime import date, timedelta

import pandas as pd
import pytest

from app.services.engine.params import load_agronomy_params
from app.services.engine.risk import lot_risk, zone_risk_summary


def _make_wb(as_of: date, days: int, stress_val: float, rain_last_3d: float) -> pd.DataFrame:
    start = as_of - timedelta(days=days - 1)
    dates = [start + timedelta(days=i) for i in range(days)]
    rains = [0.0] * days
    if days >= 3:
        rains[-1] = rain_last_3d / 3.0
        rains[-2] = rain_last_3d / 3.0
        rains[-3] = rain_last_3d / 3.0
    return pd.DataFrame(
        {
            "date": dates,
            "stress": [stress_val] * days,
            "rain": rains,
        }
    )


def test_lot_risk_threshold_boundaries():
    cfg = load_agronomy_params()
    as_of = date(2024, 2, 15)

    # Justo debajo del umbral amarillo
    r_green = lot_risk(_make_wb(as_of, 14, 0.199, 79.9), as_of, cfg)
    assert r_green.level == "green"
    assert r_green.reasons == []

    # En el borde amarillo de estrés
    r_yellow_stress = lot_risk(_make_wb(as_of, 14, 0.20, 0.0), as_of, cfg)
    assert r_yellow_stress.level == "yellow"
    assert "water_stress_moderate" in r_yellow_stress.reasons

    # En el borde rojo de estrés
    r_red_stress = lot_risk(_make_wb(as_of, 14, 0.40, 0.0), as_of, cfg)
    assert r_red_stress.level == "red"
    assert "water_stress_high" in r_red_stress.reasons

    # Estrés verde pero lluvia 3d en borde rojo -> prevalece el peor (rojo)
    r_red_rain = lot_risk(_make_wb(as_of, 14, 0.05, 130.0), as_of, cfg)
    assert r_red_rain.level == "red"
    assert "excess_rain_high" in r_red_rain.reasons

    # Lluvia 3d en borde amarillo
    r_yellow_rain = lot_risk(_make_wb(as_of, 14, 0.0, 80.0), as_of, cfg)
    assert r_yellow_rain.level == "yellow"
    assert "excess_rain" in r_yellow_rain.reasons


def test_zone_risk_summary_weighted_by_hectares():
    lots = [
        {"hectares": 50.0, "level": "green"},
        {"hectares": 30.0, "level": "yellow"},
        {"hectares": 20.0, "level": "red"},
    ]
    summary = zone_risk_summary(lots)
    assert summary.total_hectares == pytest.approx(100.0)
    assert summary.pct_green == pytest.approx(50.0)
    assert summary.pct_yellow == pytest.approx(30.0)
    assert summary.pct_red == pytest.approx(20.0)
