"""Años análogos y generación de escenarios climáticos sin fuga de datos futuros.

Nota metodológica: con k=5 análogos la muestra de escenarios futuros es pequeña;
por ello se expone `use_all_years=True` como alternativa para usar toda la serie
histórica disponible.
"""

from datetime import date, timedelta
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

CampaignClass = Literal["dry", "normal", "wet"]


class AnalogYearInfo(BaseModel):
    """Información resumida de un año histórico análogo."""

    sowing_year: int
    rmse_mm: float
    observed_rain_mm: float
    remaining_rain_mm: float


class AnalogScenarioSeries(BaseModel):
    """Serie diaria emparejada (lluvia y ET0) para el resto del ciclo."""

    scenario: CampaignClass
    analog_sowing_year: int
    dates: list[date]
    rain_mm: list[float]
    et0_mm: list[float]


class AnalogAnalysisResult(BaseModel):
    """Resultado completo de años análogos, clasificación y escenarios."""

    as_of_date: date
    sowing_date: date
    observed_rain_mm: float
    campaign_class: CampaignClass
    tercile_q33_mm: float
    tercile_q67_mm: float
    analogs: list[AnalogYearInfo]
    scenarios: dict[CampaignClass, AnalogScenarioSeries]
    used_all_years: bool


def _safe_year_date(year: int, month: int, day: int) -> date:
    """Construye una fecha en otro año manejando 29 de febrero."""
    if month == 2 and day == 29:
        try:
            return date(year, 2, 29)
        except ValueError:
            return date(year, 2, 28)
    return date(year, month, day)


def analyze_analogs(
    history_df: pd.DataFrame,
    sowing_date: date,
    cycle_days: int,
    as_of_date: date,
    k: int = 5,
    use_all_years: bool = False,
) -> AnalogAnalysisResult:
    """Encuentra años análogos usando exclusivamente clima observado hasta as_of_date."""
    if cycle_days <= 0:
        raise ValueError(f"cycle_days debe ser > 0 (recibido: {cycle_days}).")
    if as_of_date < sowing_date:
        raise ValueError(f"as_of_date ({as_of_date}) es anterior a sowing_date ({sowing_date}).")

    df = history_df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df.sort_values("date").drop_duplicates(subset=["date"]).reset_index(drop=True)

    # Regla anti-fuga: la campaña en curso SOLO puede usar registros <= as_of_date
    harvest_date = sowing_date + timedelta(days=cycle_days)
    eval_end = min(as_of_date, harvest_date)
    observed_days = (eval_end - sowing_date).days + 1
    remaining_days = (harvest_date - eval_end).days

    obs_mask = (df["date"] >= sowing_date) & (df["date"] <= eval_end)
    obs_df = df.loc[obs_mask].sort_values("date")
    if len(obs_df) != observed_days:
        raise ValueError(
            f"Faltan datos observados de la campaña actual entre {sowing_date} y {eval_end}: "
            f"esperados {observed_days}, encontrados {len(obs_df)}."
        )
    if obs_df["rain_mm"].isna().any():
        raise ValueError("Existen valores NaN en rain_mm durante la ventana observada actual.")

    obs_cum_rain = np.cumsum(obs_df["rain_mm"].to_numpy(dtype=float))
    cur_obs_total = float(obs_cum_rain[-1])

    # Indexar por fecha para búsqueda rápida O(1)
    rain_by_date = dict(zip(df["date"], df["rain_mm"].astype(float)))
    et0_by_date = dict(zip(df["date"], df["et0_mm"].astype(float)))

    min_year = min(df["date"]).year
    max_year = max(df["date"]).year

    candidates: list[tuple[AnalogYearInfo, list[float], list[float]]] = []
    for yr in range(min_year, max_year + 1):
        # Excluir la campaña en curso
        if yr == sowing_date.year:
            continue

        hist_sow = _safe_year_date(yr, sowing_date.month, sowing_date.day)
        hist_harvest = hist_sow + timedelta(days=cycle_days)
        # No incluir años cuya ventana histórica aún invade el futuro posterior a as_of_date
        if hist_harvest > as_of_date:
            continue

        obs_dates = [hist_sow + timedelta(days=i) for i in range(observed_days)]
        rem_dates = [hist_sow + timedelta(days=observed_days + i) for i in range(remaining_days)]

        if not all(d in rain_by_date for d in obs_dates + rem_dates):
            continue

        hist_obs_rain = [rain_by_date[d] for d in obs_dates]
        hist_rem_rain = [rain_by_date[d] for d in rem_dates]
        hist_rem_et0 = [et0_by_date[d] for d in rem_dates]

        if any(np.isnan(x) for x in hist_obs_rain + hist_rem_rain + hist_rem_et0):
            continue

        hist_cum = np.cumsum(np.array(hist_obs_rain, dtype=float))
        rmse = float(np.sqrt(np.mean((obs_cum_rain - hist_cum) ** 2)))

        info = AnalogYearInfo(
            sowing_year=yr,
            rmse_mm=round(rmse, 4),
            observed_rain_mm=round(float(hist_cum[-1]), 4),
            remaining_rain_mm=round(float(sum(hist_rem_rain)), 4),
        )
        candidates.append((info, hist_rem_rain, hist_rem_et0))

    if not candidates:
        raise ValueError("No hay años históricos completos disponibles para calcular análogos.")

    all_obs_totals = np.array([c[0].observed_rain_mm for c in candidates], dtype=float)
    q33, q67 = np.quantile(all_obs_totals, [1.0 / 3.0, 2.0 / 3.0])

    if cur_obs_total < q33:
        campaign_class: CampaignClass = "dry"
    elif cur_obs_total > q67:
        campaign_class = "wet"
    else:
        campaign_class = "normal"

    # Ordenar por similitud (menor RMSE) y tomar k (o todos)
    candidates_by_rmse = sorted(candidates, key=lambda c: c[0].rmse_mm)
    pool = candidates_by_rmse if use_all_years else candidates_by_rmse[: min(k, len(candidates_by_rmse))]

    # Ordenar el pool por lluvia acumulada del resto de la campaña para dry / normal / wet
    pool_by_rem = sorted(pool, key=lambda c: c[0].remaining_rain_mm)
    dry_pick = pool_by_rem[0]
    normal_pick = pool_by_rem[len(pool_by_rem) // 2]
    wet_pick = pool_by_rem[-1]

    future_dates = [eval_end + timedelta(days=1 + i) for i in range(remaining_days)]

    scenarios: dict[CampaignClass, AnalogScenarioSeries] = {}
    for label, pick in (("dry", dry_pick), ("normal", normal_pick), ("wet", wet_pick)):
        scenarios[label] = AnalogScenarioSeries(
            scenario=label,
            analog_sowing_year=pick[0].sowing_year,
            dates=future_dates,
            rain_mm=pick[1],
            et0_mm=pick[2],
        )

    return AnalogAnalysisResult(
        as_of_date=as_of_date,
        sowing_date=sowing_date,
        observed_rain_mm=round(cur_obs_total, 4),
        campaign_class=campaign_class,
        tercile_q33_mm=round(float(q33), 4),
        tercile_q67_mm=round(float(q67), 4),
        analogs=[c[0] for c in candidates_by_rmse[: min(k, len(candidates_by_rmse))]],
        scenarios=scenarios,
        used_all_years=use_all_years,
    )
