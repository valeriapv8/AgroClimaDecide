"""Pruebas unitarias para el modelo de rendimiento relativo FAO-33."""

import pandas as pd
import pytest

from app.services.engine.params import load_agronomy_params
from app.services.engine.yield_model import yield_factor, yield_factor_by_stage


def test_no_stress_returns_one():
    wb = pd.DataFrame(
        {
            "stage": ["VE", "V", "R1-R2", "R3-R4"],
            "ky": [0.2, 0.4, 0.85, 1.0],
            "eta": [10.0, 50.0, 60.0, 80.0],
            "etc": [10.0, 50.0, 60.0, 80.0],
        }
    )
    assert yield_factor(wb) == pytest.approx(1.0)


def test_hand_calculated_multiplicative_fao33():
    # Etapa V: Ky=0.4, ETa/ETc = 0.75 -> 1 - 0.4*(0.25) = 0.90
    # Etapa R3-R4: Ky=1.0, ETa/ETc = 0.80 -> 1 - 1.0*(0.20) = 0.80
    # Producto = 0.90 * 0.80 = 0.72
    wb = pd.DataFrame(
        {
            "stage": ["V", "V", "R3-R4", "R3-R4"],
            "ky": [0.4, 0.4, 1.0, 1.0],
            "eta": [15.0, 15.0, 40.0, 40.0],
            "etc": [20.0, 20.0, 50.0, 50.0],
        }
    )
    cfg = load_agronomy_params()
    details = yield_factor_by_stage(wb, cfg=cfg)
    assert len(details) == 2
    assert details[0].stage_factor == pytest.approx(0.90)
    assert details[1].stage_factor == pytest.approx(0.80)
    assert yield_factor(wb, cfg=cfg) == pytest.approx(0.72)


def test_more_stress_produces_lower_yield_factor():
    wb_mild = pd.DataFrame(
        {"stage": ["R3-R4"], "ky": [1.0], "eta": [90.0], "etc": [100.0]}
    )
    wb_severe = pd.DataFrame(
        {"stage": ["R3-R4"], "ky": [1.0], "eta": [50.0], "etc": [100.0]}
    )
    assert yield_factor(wb_severe) < yield_factor(wb_mild)


def test_stage_with_zero_ky_ignores_stress_and_zero_etc_does_not_contribute():
    cfg = load_agronomy_params().model_copy(deep=True)
    cfg.phenology.stages[0].ky = 0.0  # VE con Ky=0

    wb = pd.DataFrame(
        {
            "stage": ["VE", "V"],
            "ky": [0.0, 0.4],
            "eta": [0.0, 10.0],
            "etc": [20.0, 0.0],  # V tiene sumETc=0 -> no aporta
        }
    )
    assert yield_factor(wb, cfg=cfg) == pytest.approx(1.0)
