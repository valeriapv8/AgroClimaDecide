"""Pruebas de caché de climatología (F_clim), caché LRU de curva e invalidación por YAML."""

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from app.services.engine.cache import CACHE_STATS, reset_cache_stats
from app.services.engine.harvest_curve import LotInput, build_harvest_curve
from app.services.engine.params import load_agronomy_params


def _synthetic_history() -> pd.DataFrame:
    rows = []
    for yr in range(2018, 2025):
        cur = date(yr, 10, 1)
        end = date(yr + 1, 5, 1)
        while cur <= end:
            rows.append(
                {
                    "date": cur,
                    "rain_mm": 3.8,
                    "t_max_c": 31.0,
                    "t_min_c": 21.0,
                    "et0_mm": 4.5,
                    "soil_wetness_root": np.nan,
                }
            )
            cur += timedelta(days=1)
    return pd.DataFrame(rows)


def test_cache_hits_and_yaml_invalidation(tmp_path: Path):
    reset_cache_stats()
    cfg = load_agronomy_params()
    hist = _synthetic_history()
    lots = [LotInput(lot_id=1, hectares=50.0, sowing_date=date(2023, 11, 15))]
    as_of = date(2024, 1, 15)

    res1 = build_harvest_curve(lots, hist, as_of_date=as_of, cfg=cfg, cache_dir=tmp_path)
    assert CACHE_STATS["f_clim_computes"] == 1
    assert CACHE_STATS["curve_computes"] == 1

    # Segunda llamada idéntica: no recalcula ni F_clim ni curva
    res2 = build_harvest_curve(lots, hist, as_of_date=as_of, cfg=cfg, cache_dir=tmp_path)
    assert CACHE_STATS["f_clim_computes"] == 1
    assert CACHE_STATS["curve_computes"] == 1
    assert res1.weeks == res2.weeks

    # Cambiar un parámetro del YAML invalida ambas cachés
    cfg_mod = cfg.model_copy(deep=True)
    cfg_mod.soil.available_water_capacity_mm = 120.0
    build_harvest_curve(lots, hist, as_of_date=as_of, cfg=cfg_mod, cache_dir=tmp_path)
    assert CACHE_STATS["f_clim_computes"] == 2
    assert CACHE_STATS["curve_computes"] == 2
