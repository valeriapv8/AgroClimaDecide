"""Pruebas unitarias para la carga y validación de parámetros agronómicos."""

from copy import deepcopy

import pytest
import yaml
from pydantic import ValidationError

from app.services.engine.params import AgronomyConfig, load_agronomy_params
from app.settings import CONFIG_DIR


def _raw_agronomy() -> dict:
    with (CONFIG_DIR / "agronomy.yaml").open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def test_load_valid_agronomy_yaml():
    cfg = load_agronomy_params()
    assert cfg.crop.id == "soybean_summer"
    assert cfg.crop.base_yield_t_ha == pytest.approx(2.36)
    assert cfg.water_model.depletion_fraction_p == pytest.approx(0.5)
    assert cfg.water_model.primary_provider == "open_meteo"
    assert cfg.risk_thresholds.window_days == 14
    assert len(cfg.phenology.stages) == 6


def test_rejects_gap_between_stages():
    raw = deepcopy(_raw_agronomy())
    raw["phenology"]["stages"][1]["fraction_start"] = 0.10  # hueco tras 0.08
    with pytest.raises(ValidationError) as exc:
        AgronomyConfig.model_validate(raw)
    assert "hueco" in str(exc.value).lower()


def test_rejects_overlap_between_stages():
    raw = deepcopy(_raw_agronomy())
    raw["phenology"]["stages"][1]["fraction_start"] = 0.05  # solape con 0.08
    with pytest.raises(ValidationError) as exc:
        AgronomyConfig.model_validate(raw)
    assert "solape" in str(exc.value).lower()


def test_rejects_non_zero_start_or_non_one_end():
    raw_start = deepcopy(_raw_agronomy())
    raw_start["phenology"]["stages"][0]["fraction_start"] = 0.01
    with pytest.raises(ValidationError):
        AgronomyConfig.model_validate(raw_start)

    raw_end = deepcopy(_raw_agronomy())
    raw_end["phenology"]["stages"][-1]["fraction_end"] = 0.95
    with pytest.raises(ValidationError):
        AgronomyConfig.model_validate(raw_end)


def test_rejects_negative_kc_or_ky():
    raw = deepcopy(_raw_agronomy())
    raw["phenology"]["stages"][0]["kc"] = -0.1
    with pytest.raises(ValidationError):
        AgronomyConfig.model_validate(raw)

    raw2 = deepcopy(_raw_agronomy())
    raw2["phenology"]["stages"][0]["ky"] = -0.2
    with pytest.raises(ValidationError):
        AgronomyConfig.model_validate(raw2)


def test_rejects_yellow_greater_or_equal_red():
    raw = deepcopy(_raw_agronomy())
    raw["risk_thresholds"]["water_stress_yellow"] = 0.40
    raw["risk_thresholds"]["water_stress_red"] = 0.40
    with pytest.raises(ValidationError):
        AgronomyConfig.model_validate(raw)

    raw2 = deepcopy(_raw_agronomy())
    raw2["risk_thresholds"]["excess_rain_3d_yellow_mm"] = 140.0
    raw2["risk_thresholds"]["excess_rain_3d_red_mm"] = 130.0
    with pytest.raises(ValidationError):
        AgronomyConfig.model_validate(raw2)
