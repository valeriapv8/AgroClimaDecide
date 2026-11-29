"""Semáforo de riesgo agroclimático por lote y agregado ponderado por zona."""

from datetime import date, timedelta
from typing import Literal

import pandas as pd
from pydantic import BaseModel

from app.services.engine.params import AgronomyConfig, load_agronomy_params

RiskLevel = Literal["green", "yellow", "red"]
_SEVERITY_ORDER: dict[RiskLevel, int] = {"green": 0, "yellow": 1, "red": 2}


class LotRiskResult(BaseModel):
    """Resultado de riesgo para un lote en una fecha de evaluación."""

    level: RiskLevel
    mean_stress_window: float
    rain_3d_mm: float
    reasons: list[str]


class ZoneRiskSummary(BaseModel):
    """Porcentaje de hectáreas por nivel de riesgo en una zona."""

    total_hectares: float
    pct_green: float
    pct_yellow: float
    pct_red: float


def lot_risk(
    water_balance_df: pd.DataFrame,
    as_of_date: date,
    cfg: AgronomyConfig | None = None,
) -> LotRiskResult:
    """Evalúa el semáforo de riesgo de un lote combinando estrés hídrico y exceso de lluvia."""
    params = cfg or load_agronomy_params()
    th = params.risk_thresholds

    if water_balance_df.empty:
        return LotRiskResult(level="green", mean_stress_window=0.0, rain_3d_mm=0.0, reasons=[])

    df = water_balance_df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date

    stress_start = as_of_date - timedelta(days=th.window_days - 1)
    stress_win = df[(df["date"] >= stress_start) & (df["date"] <= as_of_date)]
    mean_stress = float(stress_win["stress"].mean()) if not stress_win.empty else 0.0

    rain_start = as_of_date - timedelta(days=2)
    rain_win = df[(df["date"] >= rain_start) & (df["date"] <= as_of_date)]
    rain_3d = float(rain_win["rain"].sum()) if not rain_win.empty else 0.0

    reasons: list[str] = []

    if mean_stress >= th.water_stress_red:
        stress_level: RiskLevel = "red"
        reasons.append("water_stress_high")
    elif mean_stress >= th.water_stress_yellow:
        stress_level = "yellow"
        reasons.append("water_stress_moderate")
    else:
        stress_level = "green"

    if rain_3d >= th.excess_rain_3d_red_mm:
        rain_level: RiskLevel = "red"
        reasons.append("excess_rain_high")
    elif rain_3d >= th.excess_rain_3d_yellow_mm:
        rain_level = "yellow"
        reasons.append("excess_rain")
    else:
        rain_level = "green"

    overall: RiskLevel = (
        stress_level
        if _SEVERITY_ORDER[stress_level] >= _SEVERITY_ORDER[rain_level]
        else rain_level
    )

    return LotRiskResult(
        level=overall,
        mean_stress_window=round(mean_stress, 6),
        rain_3d_mm=round(rain_3d, 4),
        reasons=reasons,
    )


def zone_risk_summary(lots_with_risk: list[dict]) -> ZoneRiskSummary:
    """Agrega el porcentaje de hectáreas por nivel de riesgo ponderado por superficie."""
    if not lots_with_risk:
        return ZoneRiskSummary(total_hectares=0.0, pct_green=0.0, pct_yellow=0.0, pct_red=0.0)

    totals = {"green": 0.0, "yellow": 0.0, "red": 0.0}
    total_ha = 0.0

    for item in lots_with_risk:
        ha = float(item["hectares"])
        lvl = item.get("level") or item.get("risk_level")
        if lvl not in totals:
            raise ValueError(f"Nivel de riesgo inválido: '{lvl}'.")
        totals[lvl] += ha
        total_ha += ha

    if total_ha <= 0.0:
        return ZoneRiskSummary(total_hectares=0.0, pct_green=0.0, pct_yellow=0.0, pct_red=0.0)

    return ZoneRiskSummary(
        total_hectares=round(total_ha, 4),
        pct_green=round(totals["green"] / total_ha * 100.0, 2),
        pct_yellow=round(totals["yellow"] / total_ha * 100.0, 2),
        pct_red=round(totals["red"] / total_ha * 100.0, 2),
    )
