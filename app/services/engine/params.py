"""Carga y validación tipada de parámetros agronómicos desde config/agronomy.yaml."""

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator

from app.settings import CONFIG_DIR


class CropParams(BaseModel):
    id: str
    name: dict[str, str]
    default_cycle_days: int = Field(gt=0)
    base_yield_t_ha: float = Field(gt=0)
    base_yield_source: str


class SoilParams(BaseModel):
    available_water_capacity_mm: float = Field(gt=0)
    awc_sensitivity_mm: list[float] = Field(min_length=1)
    initial_moisture_fraction: float = Field(ge=0.0, le=1.0)


class WaterModelParams(BaseModel):
    depletion_fraction_p: float = Field(gt=0.0, lt=1.0)
    primary_provider: str


class StageParams(BaseModel):
    id: str
    fraction_start: float = Field(ge=0.0, le=1.0)
    fraction_end: float = Field(ge=0.0, le=1.0)
    kc: float = Field(ge=0.0)
    ky: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _validate_stage_bounds(self) -> "StageParams":
        if self.fraction_end <= self.fraction_start:
            raise ValueError(
                f"La etapa '{self.id}' tiene fraction_end ({self.fraction_end}) "
                f"<= fraction_start ({self.fraction_start})."
            )
        return self


class PhenologyParams(BaseModel):
    stages: list[StageParams] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_contiguous_stages(self) -> "PhenologyParams":
        tol = 1e-9
        stages = self.stages
        if abs(stages[0].fraction_start - 0.0) > tol:
            raise ValueError(
                f"La primera etapa ('{stages[0].id}') debe iniciar en 0.0, "
                f"pero inicia en {stages[0].fraction_start}."
            )
        for idx in range(1, len(stages)):
            prev = stages[idx - 1]
            curr = stages[idx]
            diff = curr.fraction_start - prev.fraction_end
            if diff > tol:
                raise ValueError(
                    f"Existe un hueco entre '{prev.id}' (fin {prev.fraction_end}) "
                    f"y '{curr.id}' (inicio {curr.fraction_start})."
                )
            if diff < -tol:
                raise ValueError(
                    f"Existe un solape entre '{prev.id}' (fin {prev.fraction_end}) "
                    f"y '{curr.id}' (inicio {curr.fraction_start})."
                )
        if abs(stages[-1].fraction_end - 1.0) > tol:
            raise ValueError(
                f"La última etapa ('{stages[-1].id}') debe terminar en 1.0, "
                f"pero termina en {stages[-1].fraction_end}."
            )
        return self


class RiskThresholdsParams(BaseModel):
    window_days: int = Field(ge=1)
    water_stress_yellow: float = Field(ge=0.0, le=1.0)
    water_stress_red: float = Field(ge=0.0, le=1.0)
    excess_rain_3d_yellow_mm: float = Field(ge=0.0)
    excess_rain_3d_red_mm: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _validate_threshold_order(self) -> "RiskThresholdsParams":
        if self.water_stress_yellow >= self.water_stress_red:
            raise ValueError(
                f"water_stress_yellow ({self.water_stress_yellow}) debe ser menor que "
                f"water_stress_red ({self.water_stress_red})."
            )
        if self.excess_rain_3d_yellow_mm >= self.excess_rain_3d_red_mm:
            raise ValueError(
                f"excess_rain_3d_yellow_mm ({self.excess_rain_3d_yellow_mm}) debe ser menor que "
                f"excess_rain_3d_red_mm ({self.excess_rain_3d_red_mm})."
            )
        return self


class AgronomyConfig(BaseModel):
    """Esquema validado de parámetros agronómicos."""

    crop: CropParams
    soil: SoilParams
    water_model: WaterModelParams
    phenology: PhenologyParams
    risk_thresholds: RiskThresholdsParams


@lru_cache
def load_agronomy_params(path: Path | None = None) -> AgronomyConfig:
    """Carga y valida config/agronomy.yaml."""
    target = path or (CONFIG_DIR / "agronomy.yaml")
    with target.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return AgronomyConfig.model_validate(raw)
