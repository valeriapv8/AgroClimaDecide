"""Motor de escenarios contrafactuales con deltas precalculados (Claude nunca calcula).

Soporta tres tipos de cambio sobre la campaña:
- `sowing_shift_days`: desplaza la fecha de siembra de todos los lotes. Si la nueva
  siembra cae después de `as_of_date`, todo el ciclo se evalúa con clima de los
  escenarios análogos (sin datos observados posteriores a `as_of_date`).
- `rain_pct`: escala en `(1 + rain_pct / 100)` la lluvia futura (posterior a `as_of_date`).
- `dry_days`: fija en `0.0 mm` la lluvia de los `N` días posteriores a `as_of_date`.
"""

from collections import defaultdict
from datetime import date, timedelta

import numpy as np
import pandas as pd
from pydantic import BaseModel

from app.services.engine.analogs import _safe_year_date, analyze_analogs
from app.services.engine.harvest_curve import (
    MAX_YIELD_MULTIPLIER,
    HarvestCurveMeta,
    HarvestCurveResult,
    HarvestWeekEntry,
    LotInput,
    build_harvest_curve,
    compute_climatology_factor,
)
from app.services.engine.params import AgronomyConfig, load_agronomy_params
from app.services.engine.phenology import stage_for
from app.services.engine.risk import lot_risk, zone_risk_summary
from app.services.engine.water_balance import run_water_balance
from app.services.engine.yield_model import yield_factor


class ScenarioChange(BaseModel):
    """Cambios contrafactuales solicitados para comparar contra el escenario base."""

    sowing_shift_days: int | None = None
    rain_pct: float | None = None
    dry_days: int | None = None


class WeeklyDelta(BaseModel):
    week_start: date
    iso_week: str
    delta_tons_dry: float
    delta_tons_normal: float
    delta_tons_wet: float


class TotalDelta(BaseModel):
    base: float
    simulated: float
    delta: float
    delta_pct: float


class ScenarioDeltas(BaseModel):
    weekly: list[WeeklyDelta]
    total_tons_dry: TotalDelta
    total_tons_normal: TotalDelta
    total_tons_wet: TotalDelta
    peak_week_base: str | None
    peak_week_simulated: str | None
    peak_week_shift_weeks: int
    pct_ha_high_risk_as_of_base: float
    pct_ha_high_risk_as_of_simulated: float
    pct_ha_high_risk_delta_pp: float


class ScenarioCompareResult(BaseModel):
    base: HarvestCurveResult
    simulated: HarvestCurveResult
    deltas: ScenarioDeltas


def _pct_high_risk_as_of(
    lots: list[LotInput],
    df_obs: pd.DataFrame,
    as_of_date: date,
    cfg: AgronomyConfig,
) -> float:
    """Calcula el porcentaje de hectáreas en riesgo rojo al corte `as_of_date`."""
    if not lots:
        return 0.0
    groups: dict[tuple[date, int], float] = defaultdict(float)
    for l in lots:
        cyc = l.cycle_days if l.cycle_days is not None else cfg.crop.default_cycle_days
        groups[(l.sowing_date, cyc)] += l.hectares

    items = []
    for (sow_date, cyc), ha in groups.items():
        if sow_date > as_of_date:
            # Siembra aún no ocurrida a as_of_date: sin estrés observado
            items.append({"hectares": ha, "level": "green"})
            continue
        harvest_date = sow_date + timedelta(days=cyc)
        end_d = min(as_of_date, harvest_date)
        wb = run_water_balance(df_obs, sow_date, cycle_days=cyc, cfg=cfg, end_date=end_d)
        r = lot_risk(wb, end_d, cfg=cfg)
        items.append({"hectares": ha, "level": r.level})

    return zone_risk_summary(items).pct_red


def _apply_future_rain_mods(
    dates: list[date],
    rains: list[float],
    as_of_date: date,
    rain_pct: float | None,
    dry_days: int | None,
) -> list[float]:
    """Aplica `rain_pct` y `dry_days` únicamente sobre días posteriores a `as_of_date`."""
    out = []
    dry_cutoff = as_of_date + timedelta(days=dry_days) if (dry_days and dry_days > 0) else None
    scale = (1.0 + rain_pct / 100.0) if rain_pct is not None else 1.0
    scale = max(0.0, scale)

    for d, r in zip(dates, rains):
        val = float(r)
        if d > as_of_date:
            val = max(0.0, val * scale)
            if dry_cutoff is not None and d <= dry_cutoff:
                val = 0.0
        out.append(val)
    return out


def _simulate_shifted_or_modified_curve(
    lots: list[LotInput],
    orig_lots: list[LotInput],
    df_obs: pd.DataFrame,
    as_of_date: date,
    change: ScenarioChange,
    cfg: AgronomyConfig,
    k: int = 5,
) -> HarvestCurveResult:
    """Evalúa lotes desplazados o con modificaciones de lluvia futura."""
    rain_by_date = dict(zip(df_obs["date"], df_obs["rain_mm"].astype(float)))
    et0_by_date = dict(zip(df_obs["date"], df_obs["et0_mm"].astype(float)))

    groups: dict[tuple[date, int, date], list[LotInput]] = defaultdict(list)
    for lot, orig in zip(lots, orig_lots):
        cyc = lot.cycle_days if lot.cycle_days is not None else cfg.crop.default_cycle_days
        groups[(lot.sowing_date, cyc, orig.sowing_date)].append(lot)

    week_buckets: dict[date, dict] = {}
    analog_years_set: set[int] = set()
    class_weights = {"dry": 0.0, "normal": 0.0, "wet": 0.0}

    for (sow_date, cyc, orig_sow), grp_lots in groups.items():
        grp_ha = sum(l.hectares for l in grp_lots)
        harvest_date = sow_date + timedelta(days=cyc)
        observed = harvest_date <= as_of_date

        f_clim = compute_climatology_factor(
            df_obs,
            sow_date,
            cyc,
            as_of_date,
            cfg,
            rain_by_date=rain_by_date,
            et0_by_date=et0_by_date,
        )

        # Análogos referenciados a la ventana observada (si sow_date > as_of_date, se usa orig_sow)
        ref_sow = orig_sow if sow_date > as_of_date else sow_date
        analog_res = analyze_analogs(df_obs, ref_sow, cyc, as_of_date, k=k)
        class_weights[analog_res.campaign_class] += grp_ha
        analog_years_set.update(a.sowing_year for a in analog_res.analogs)

        if observed:
            wb_obs = run_water_balance(df_obs, sow_date, cycle_days=cyc, cfg=cfg, end_date=harvest_date)
            yf = yield_factor(wb_obs, cfg=cfg)
            factors = {"dry": yf, "normal": yf, "wet": yf}
            risk_res = lot_risk(wb_obs, harvest_date, cfg=cfg)
            st_info = stage_for(sow_date, cyc, as_of_date, cfg=cfg)
        elif sow_date > as_of_date:
            # Siembra posterior a as_of_date: todo el ciclo viene del año análogo correspondiente
            st_info = stage_for(sow_date, cyc, as_of_date, cfg=cfg)
            risk_res = None
            factors = {}
            full_dates = [sow_date + timedelta(days=i) for i in range(cyc + 1)]
            year_offset = sow_date.year - orig_sow.year
            for scen in ("dry", "normal", "wet"):
                analog_yr = analog_res.scenarios[scen].analog_sowing_year
                hist_sow = _safe_year_date(analog_yr + year_offset, sow_date.month, sow_date.day)
                hist_dates = [hist_sow + timedelta(days=i) for i in range(cyc + 1)]
                raw_rains = [rain_by_date.get(d, 0.0) for d in hist_dates]
                raw_et0s = [et0_by_date.get(d, 4.0) for d in hist_dates]
                mod_rains = _apply_future_rain_mods(
                    full_dates, raw_rains, as_of_date, change.rain_pct, change.dry_days
                )
                full_clim = pd.DataFrame(
                    {"date": full_dates, "rain_mm": mod_rains, "et0_mm": raw_et0s}
                )
                wb_full = run_water_balance(full_clim, sow_date, cycle_days=cyc, cfg=cfg)
                factors[scen] = yield_factor(wb_full, cfg=cfg)
        else:
            obs_slice = df_obs[(df_obs["date"] >= sow_date) & (df_obs["date"] <= as_of_date)][
                ["date", "rain_mm", "et0_mm"]
            ]
            wb_obs = run_water_balance(obs_slice, sow_date, cycle_days=cyc, cfg=cfg, end_date=as_of_date)
            risk_res = lot_risk(wb_obs, as_of_date, cfg=cfg)
            st_info = stage_for(sow_date, cyc, as_of_date, cfg=cfg)

            factors = {}
            for scen in ("dry", "normal", "wet"):
                sc_series = analog_res.scenarios[scen]
                mod_rains = _apply_future_rain_mods(
                    sc_series.dates, sc_series.rain_mm, as_of_date, change.rain_pct, change.dry_days
                )
                fut_df = pd.DataFrame(
                    {"date": sc_series.dates, "rain_mm": mod_rains, "et0_mm": sc_series.et0_mm}
                )
                full_clim = pd.concat([obs_slice, fut_df], ignore_index=True)
                wb_full = run_water_balance(full_clim, sow_date, cycle_days=cyc, cfg=cfg)
                factors[scen] = yield_factor(wb_full, cfg=cfg)

        base_y = cfg.crop.base_yield_t_ha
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
        b["stage_ha"][st_info.stage_id or "pre_sowing"] += grp_ha
        if risk_res is not None and risk_res.level == "red":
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

    dominant_class = max(class_weights.items(), key=lambda kv: kv[1])[0]
    origins = sorted({l.data_origin for l in lots})
    return HarvestCurveResult(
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
            ],
        ),
    )


def _total_delta(base_val: float, sim_val: float) -> TotalDelta:
    d = sim_val - base_val
    dp = (d / base_val * 100.0) if base_val > 0 else 0.0
    return TotalDelta(
        base=round(base_val, 4),
        simulated=round(sim_val, 4),
        delta=round(d, 4),
        delta_pct=round(dp, 2),
    )


def compare(
    lots: list[LotInput],
    history_df: pd.DataFrame,
    as_of_date: date,
    change: ScenarioChange,
    cfg: AgronomyConfig | None = None,
    zone_id: str = "default",
    k: int = 5,
) -> ScenarioCompareResult:
    """Ejecuta el motor base y el simulado y devuelve ambos más deltas precalculados."""
    params = cfg or load_agronomy_params()
    df_hist = history_df.copy()
    df_hist["date"] = pd.to_datetime(df_hist["date"]).dt.date
    df_obs = df_hist[df_hist["date"] <= as_of_date].sort_values("date").drop_duplicates(subset=["date"])

    base_res = build_harvest_curve(
        lots, df_obs, as_of_date=as_of_date, cfg=params, k=k, zone_id=zone_id
    )

    shift = change.sowing_shift_days or 0
    has_rain_mod = (change.rain_pct is not None and change.rain_pct != 0.0) or (
        change.dry_days is not None and change.dry_days > 0
    )

    if shift == 0 and not has_rain_mod:
        sim_lots = lots
        sim_res = base_res
    else:
        sim_lots = [
            l.model_copy(update={"sowing_date": l.sowing_date + timedelta(days=shift)})
            for l in lots
        ]
        sim_res = _simulate_shifted_or_modified_curve(
            sim_lots, lots, df_obs, as_of_date, change, params, k=k
        )

    base_map = {w.week_start: w for w in base_res.weeks}
    sim_map = {w.week_start: w for w in sim_res.weeks}
    all_weeks = sorted(set(base_map.keys()) | set(sim_map.keys()))

    weekly_deltas: list[WeeklyDelta] = []
    for wk in all_weeks:
        bw = base_map.get(wk)
        sw = sim_map.get(wk)
        iso_yr, iso_wk, _ = wk.isocalendar()
        weekly_deltas.append(
            WeeklyDelta(
                week_start=wk,
                iso_week=f"{iso_yr}-W{iso_wk:02d}",
                delta_tons_dry=round((sw.tons_dry if sw else 0.0) - (bw.tons_dry if bw else 0.0), 4),
                delta_tons_normal=round((sw.tons_normal if sw else 0.0) - (bw.tons_normal if bw else 0.0), 4),
                delta_tons_wet=round((sw.tons_wet if sw else 0.0) - (bw.tons_wet if bw else 0.0), 4),
            )
        )

    tot_dry = _total_delta(sum(w.tons_dry for w in base_res.weeks), sum(w.tons_dry for w in sim_res.weeks))
    tot_norm = _total_delta(sum(w.tons_normal for w in base_res.weeks), sum(w.tons_normal for w in sim_res.weeks))
    tot_wet = _total_delta(sum(w.tons_wet for w in base_res.weeks), sum(w.tons_wet for w in sim_res.weeks))

    peak_base_w = max(base_res.weeks, key=lambda w: w.tons_normal, default=None)
    peak_sim_w = max(sim_res.weeks, key=lambda w: w.tons_normal, default=None)
    shift_weeks = (
        round((peak_sim_w.week_start - peak_base_w.week_start).days / 7)
        if (peak_base_w and peak_sim_w)
        else 0
    )

    hr_base = _pct_high_risk_as_of(lots, df_obs, as_of_date, params)
    hr_sim = _pct_high_risk_as_of(sim_lots, df_obs, as_of_date, params)

    return ScenarioCompareResult(
        base=base_res,
        simulated=sim_res,
        deltas=ScenarioDeltas(
            weekly=weekly_deltas,
            total_tons_dry=tot_dry,
            total_tons_normal=tot_norm,
            total_tons_wet=tot_wet,
            peak_week_base=peak_base_w.iso_week if peak_base_w else None,
            peak_week_simulated=peak_sim_w.iso_week if peak_sim_w else None,
            peak_week_shift_weeks=shift_weeks,
            pct_ha_high_risk_as_of_base=round(hr_base, 2),
            pct_ha_high_risk_as_of_simulated=round(hr_sim, 2),
            pct_ha_high_risk_delta_pp=round(hr_sim - hr_base, 2),
        ),
    )
