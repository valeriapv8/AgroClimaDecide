"""Precalcula y guarda en disco F_clim para toda la ventana de siembra de config/seed.yaml.

Uso:
    .venv\\Scripts\\python.exe scripts/prewarm.py
"""

import asyncio
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.services.climate.open_meteo import OpenMeteoProvider  # noqa: E402
from app.services.engine.cache import (  # noqa: E402
    compute_agronomy_hash,
    compute_climate_hash,
    f_clim_cache_size_bytes,
)
from app.services.engine.harvest_curve import compute_climatology_factor  # noqa: E402
from app.services.engine.params import load_agronomy_params  # noqa: E402
from app.settings import CONFIG_DIR, load_zones_config  # noqa: E402


async def run_prewarm() -> tuple[int, float, int]:
    """Ejecuta el prewarm de F_clim y devuelve (combinaciones, segundos, bytes_en_disco)."""
    t0 = time.perf_counter()
    cfg = load_agronomy_params()
    zones = load_zones_config()
    sj = zones["zones"]["san_julian"]
    lat = float(sj["center"]["lat"])
    lon = float(sj["center"]["lon"])

    with (CONFIG_DIR / "seed.yaml").open("r", encoding="utf-8") as fh:
        seed_cfg = yaml.safe_load(fh)

    sw = seed_cfg["sowing_window"]
    start_sow = date(2025, int(sw["start_month"]), int(sw["start_day"]))
    end_sow = date(2025, int(sw["end_month"]), int(sw["end_day"]))
    cycle_variants = [int(v["days"]) for v in seed_cfg["cycle_variants"]]

    om = OpenMeteoProvider(offline_mode=True)
    df_clim = await om.get_daily(lat, lon, date(1981, 1, 1), date(2026, 11, 24))
    df_clim["date"] = df_clim["date"]
    as_of = max(df_clim["date"])

    agro_h = compute_agronomy_hash(cfg)
    clim_h = compute_climate_hash(df_clim)
    rain_by_date = dict(zip(df_clim["date"], df_clim["rain_mm"].astype(float)))
    et0_by_date = dict(zip(df_clim["date"], df_clim["et0_mm"].astype(float)))

    count = 0
    cur = start_sow
    while cur <= end_sow:
        for cyc in cycle_variants:
            compute_climatology_factor(
                df_clim,
                cur,
                cyc,
                as_of,
                cfg,
                agronomy_hash=agro_h,
                climate_hash=clim_h,
                rain_by_date=rain_by_date,
                et0_by_date=et0_by_date,
            )
            count += 1
        cur += timedelta(days=1)

    elapsed = time.perf_counter() - t0
    size_bytes = f_clim_cache_size_bytes()
    return count, elapsed, size_bytes


if __name__ == "__main__":
    n_comb, secs, sz = asyncio.run(run_prewarm())
    print(f"Prewarm completado: {n_comb} combinaciones en {secs:.3f} s | Caché en disco: {sz / 1024:.1f} KB")
