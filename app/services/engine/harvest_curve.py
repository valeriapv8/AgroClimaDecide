"""Curva semanal de cosecha con tres escenarios (seco/normal/húmedo) y normalización climatológica.

Tope documentado: la productividad por hectárea se acota a `1.5 * base_yield_t_ha`
para evitar extrapolaciones irreales cuando `F_clim` es bajo.
"""

from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import BaseModel

from app.services.engine.analogs import CampaignClass, _safe_year_date, analyze_analogs
from app.services.engine.cache import (
    CACHE_STATS,
    compute_agronomy_hash,
    compute_climate_hash,
    compute_lots_hash,
    get_cached_curve,
    get_cached_f_clim,
    set_cached_curve,
    set_cached_f_clim,
)
from app.services.engine.params import AgronomyConfig, load_agronomy_params
from app.services.engine.phenology import stage_for
from app.services.engine.risk import lot_risk
from app.services.engine.water_balance import run_water_balance
from app.services.engine.yield_model import yield_factor

MAX_YIELD_MULTIPLIER = 1.5


class LotInput(BaseModel):
    """Representación mínima de un lote para el cálculo de curva de cosecha."""

    lot_id: int | str
    hectares: float
    sowing_date: date
    cycle_days: int | None = None
    data_origin: str = "simulated"


class HarvestWeekEntry(BaseModel):
    """Volumen y superficie esperada de cosecha para una semana ISO (lunes-domingo)."""

    week_start: date
    iso_week: str
    ha_harvest: float
    tons_dry: float
    tons_normal: float
    tons_wet: float
    dominant_stage: str
    pct_ha_high_risk: float
    observed: bool


class HarvestCurveMeta(BaseModel):
    """Metadatos y trazabilidad de supuestos de la curva de cosecha."""

    as_of_date: date
    campaign_class: CampaignClass
    analog_years: list[int]
    yield_basis: str = "relative_to_climatology"
    assumption: bool = True
    lots_data_origin: list[str]
    assumptions: list[str]


class HarvestCurveResult(BaseModel):
    """Resultado completo de la curva semanal de cosecha."""

    weeks: list[HarvestWeekEntry]
    meta: HarvestCurveMeta


def compute_climatology_factor(
    history_df: pd.DataFrame,
    sowing_date: date,
    cycle_days: int,
    as_of_date: date,
    cfg: AgronomyConfig,
    agronomy_hash: str | None = None,
    climate_hash: str | None = None,
    cache_dir: Path | None = None,
    rain_by_date: dict[date, float] | None = None,
    et0_by_date: dict[date, float] | None = None,
) -> float:
    """Calcula el yield_factor medio histórico (F_clim) con caché persistente en disco."""
    agro_h = agronomy_hash or compute_agronomy_hash(cfg)
    clim_h = climate_hash or compute_climate_hash(history_df)
    awc_mm = cfg.soil.available_water_capacity_mm

    cached = get_cached_f_clim(
        sowing_date, cycle_days, awc_mm, agro_h, clim_h, cache_dir=cache_dir
    )
    if cached is not None:
        return cached

    CACHE_STATS["f_clim_computes"] += 1

    if rain_by_date is None or et0_by_date is None:
        df = history_df.copy()
        df["date"] = pd.to_datetime(df["date"]).dt.date
        df = df.sort_values("date").drop_duplicates(subset=["date"])
        rain_by_date = dict(zip(df["date"], df["rain_mm"].astype(float)))
        et0_by_date = dict(zip(df["date"], df["et0_mm"].astype(float)))

    all_dates = list(rain_by_date.keys())
    min_year = min(all_dates).year
    max_year = max(all_dates).year

    factors: list[float] = []
    for yr in range(min_year, max_year + 1):
        if yr == sowing_date.year:
            continue
        hist_sow = _safe_year_date(yr, sowing_date.month, sowing_date.day)
        hist_harv = hist_sow + timedelta(days=cycle_days)
        if hist_harv > as_of_date:
            continue

        window_dates = [hist_sow + timedelta(days=i) for i in range(cycle_days + 1)]
        if not all(d in rain_by_date for d in window_dates):
            continue

        rains = [rain_by_date[d] for d in window_dates]
        et0s = [et0_by_date[d] for d in window_dates]
        if any(np.isnan(x) for x in rains) or any(np.isnan(x) for x in et0s):
            continue

        sub = pd.DataFrame({"date": window_dates, "rain_mm": rains, "et0_mm": et0s})
        wb = run_water_balance(sub, hist_sow, cycle_days=cycle_days, cfg=cfg)
        factors.append(yield_factor(wb, cfg=cfg))

    if not factors:
        raise ValueError("No hay campañas históricas completas para normalizar por climatología.")
    mean_factor = float(np.mean(factors))
    if mean_factor <= 0.0:
        raise ValueError("El factor climatológico medio (F_clim) resultó <= 0.")

    set_cached_f_clim(
        sowing_date, cycle_days, awc_mm, agro_h, clim_h, mean_factor, cache_dir=cache_dir
    )
    return mean_factor


def build_harvest_curve(
    lots: list[LotInput],
    history_df: pd.DataFrame,
    as_of_date: date,
    cfg: AgronomyConfig | None = None,
    k: int = 5,
    use_all_years: bool = False,
    zone_id: str = "default",
    cache_dir: Path | None = None,
) -> HarvestCurveResult:
    """Agrupa lotes por fecha de siembra y construye la curva semanal en 3 escenarios."""
    params = cfg or load_agronomy_params()
    if not lots:
        return HarvestCurveResult(
            weeks=[],
            meta=HarvestCurveMeta(
                as_of_date=as_of_date,
                campaign_class="normal",
                analog_years=[],
                lots_data_origin=[],
                assumptions=["sin_lotes"],
            ),
        )

    df_hist = history_df.copy()
    df_hist["date"] = pd.to_datetime(df_hist["date"]).dt.date
    # Anti-fuga: solo clima observado <= as_of_date
    df_obs = df_hist[df_hist["date"] <= as_of_date].sort_values("date").drop_duplicates(subset=["date"])

    agro_h = compute_agronomy_hash(params)
    clim_h = compute_climate_hash(df_obs)
    lots_h = compute_lots_hash(lots)
    lru_key = f"{zone_id}|{as_of_date.isoformat()}|{lots_h}|{agro_h}|{clim_h}|{k}|{use_all_years}"

    cached_curve = get_cached_curve(lru_key)
    if cached_curve is not None:
        return cached_curve

    CACHE_STATS["curve_computes"] += 1

    rain_by_date = dict(zip(df_obs["date"], df_obs["rain_mm"].astype(float)))
    et0_by_date = dict(zip(df_obs["date"], df_obs["et0_mm"].astype(float)))

    # Agrupar lotes por (sowing_date, cycle_days) para calcular una vez por grupo
    groups: dict[tuple[date, int], list[LotInput]] = defaultdict(list)
    for lot in lots:
        cyc = lot.cycle_days if lot.cycle_days is not None else params.crop.default_cycle_days
        groups[(lot.sowing_date, cyc)].append(lot)

    week_buckets: dict[date, dict] = {}
    group_classes: list[tuple[float, CampaignClass]] = []
    analog_years_set: set[int] = set()

    for (sow_date, cyc), grp_lots in groups.items():
        grp_ha = sum(l.hectares for l in grp_lots)
        harvest_date = sow_date + timedelta(days=cyc)
        observed = harvest_date <= as_of_date

        f_clim = compute_climatology_factor(
            df_obs,
            sow_date,
            cyc,
            as_of_date,
            params,
            agronomy_hash=agro_h,
            climate_hash=clim_h,
            cache_dir=cache_dir,
            rain_by_date=rain_by_date,
            et0_by_date=et0_by_date,
        )

        if observed:
            wb_obs = run_water_balance(df_obs, sow_date, cycle_days=cyc, cfg=params, end_date=harvest_date)
            yf = yield_factor(wb_obs, cfg=params)
            factors = {"dry": yf, "normal": yf, "wet": yf}
            risk_res = lot_risk(wb_obs, min(as_of_date, harvest_date), cfg=params)
            st_info = stage_for(sow_date, cyc, as_of_date, cfg=params)
            analog_res = analyze_analogs(
                df_obs, sow_date, cyc, as_of_date, k=k, use_all_years=use_all_years
            )
        else:
            analog_res = analyze_analogs(
                df_obs, sow_date, cyc, as_of_date, k=k, use_all_years=use_all_years
            )
            obs_slice = df_obs[(df_obs["date"] >= sow_date) & (df_obs["date"] <= as_of_date)][
                ["date", "rain_mm", "et0_mm"]
            ]
            wb_obs = run_water_balance(obs_slice, sow_date, cycle_days=cyc, cfg=params, end_date=as_of_date)
            risk_res = lot_risk(wb_obs, as_of_date, cfg=params)
            st_info = stage_for(sow_date, cyc, as_of_date, cfg=params)

            factors = {}
            for scen in ("dry", "normal", "wet"):
                sc_series = analog_res.scenarios[scen]
                fut_df = pd.DataFrame(
                    {
                        "date": sc_series.dates,
                        "rain_mm": sc_series.rain_mm,
                        "et0_mm": sc_series.et0_mm,
                    }
                )
                full_clim = pd.concat([obs_slice, fut_df], ignore_index=True)
                wb_full = run_water_balance(full_clim, sow_date, cycle_days=cyc, cfg=params)
                factors[scen] = yield_factor(wb_full, cfg=params)

        group_classes.append((grp_ha, analog_res.campaign_class))
        analog_years_set.update(a.sowing_year for a in analog_res.analogs)

        base_y = params.crop.base_yield_t_ha
        cap_y = MAX_YIELD_MULTIPLIER * base_y
        t_dry = grp_ha * min(cap_y, base_y * (factors["dry"] / f_clim))
        t_norm = grp_ha * min(cap_y, base_y * (factors["normal"] / f_clim))
        t_wet = grp_ha * min(cap_y, base_y * (factors["wet"] / f_clim))

        week_start = harvest_date - timedelta(days=harvest_date.weekday())
        if week_start not in week_buckets:
            week_buckets[week_start] = {
                "ha_harvest": 0.0,
                "tons_dry": 0.0,
                "tons_normal": 0.0,
                "tons_wet": 0.0,
                "stage_ha": defaultdict(float),
                "high_risk_ha": 0.0,
                "all_observed": True,
            }

        b = week_buckets[week_start]
        b["ha_harvest"] += grp_ha
        b["tons_dry"] += t_dry
        b["tons_normal"] += t_norm
        b["tons_wet"] += t_wet
        stage_label = st_info.stage_id or "pre_sowing"
        b["stage_ha"][stage_label] += grp_ha
        if risk_res.level == "red":
            b["high_risk_ha"] += grp_ha
        if not observed:
            b["all_observed"] = False

    weeks: list[HarvestWeekEntry] = []
    for wk_start in sorted(week_buckets.keys()):
        b = week_buckets[wk_start]
        iso_yr, iso_wk, _ = wk_start.isocalendar()
        dom_stage = max(b["stage_ha"].items(), key=lambda kv: kv[1])[0]
        pct_high = (b["high_risk_ha"] / b["ha_harvest"] * 100.0) if b["ha_harvest"] > 0 else 0.0
        weeks.append(
            HarvestWeekEntry(
                week_start=wk_start,
                iso_week=f"{iso_yr}-W{iso_wk:02d}",
                ha_harvest=round(b["ha_harvest"], 4),
                tons_dry=round(b["tons_dry"], 4),
                tons_normal=round(b["tons_normal"], 4),
                tons_wet=round(b["tons_wet"], 4),
                dominant_stage=dom_stage,
                pct_ha_high_risk=round(pct_high, 2),
                observed=b["all_observed"],
            )
        )

    class_weights: dict[CampaignClass, float] = {"dry": 0.0, "normal": 0.0, "wet": 0.0}
    for ha, cls in group_classes:
        class_weights[cls] += ha
    dominant_class = max(class_weights.items(), key=lambda kv: kv[1])[0]

    origins = sorted({l.data_origin for l in lots})
    result = HarvestCurveResult(
        weeks=weeks,
        meta=HarvestCurveMeta(
            as_of_date=as_of_date,
            campaign_class=dominant_class,
            analog_years=sorted(analog_years_set),
            yield_basis="relative_to_climatology",
            assumption=True,
            lots_data_origin=origins,
            assumptions=[
                "base_yield_t_ha=2.36 (rendimiento observado 2025-2026 usado como referencia relativa)",
                f"tope_productividad={MAX_YIELD_MULTIPLIER}x base_yield_t_ha",
                "ciclo_por_defecto_si_no_especificado",
            ],
        ),
    )
    set_cached_curve(lru_key, result)
    return result
