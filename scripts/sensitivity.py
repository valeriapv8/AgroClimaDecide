"""Análisis de sensibilidad offline (AWC, Ky, fuente climática y agregación de lluvia).

Uso:
    .venv\\Scripts\\python.exe scripts/sensitivity.py
"""

import asyncio
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.services.climate.nasa_power import NasaPowerProvider  # noqa: E402
from app.services.climate.open_meteo import OpenMeteoProvider  # noqa: E402
from app.services.engine.analogs import _safe_year_date, analyze_analogs  # noqa: E402
from app.services.engine.et0_hargreaves import fill_et0_with_hargreaves  # noqa: E402
from app.services.engine.harvest_curve import LotInput, build_harvest_curve  # noqa: E402
from app.services.engine.params import AgronomyConfig, load_agronomy_params  # noqa: E402
from app.services.engine.phenology import stage_calendar  # noqa: E402
from app.services.engine.water_balance import run_water_balance  # noqa: E402
from app.services.engine.yield_model import yield_factor  # noqa: E402
from app.settings import load_zones_config  # noqa: E402


def _historical_rank(
    df_clim: pd.DataFrame,
    sowing_date: date,
    cycle_days: int,
    as_of_date: date,
    awc_mm: float,
    cfg: AgronomyConfig,
) -> tuple[float, float, int, int]:
    """Calcula yield_factor de la campaña hasta as_of_date y su percentil histórico."""
    df = df_clim.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date

    wb_cur = run_water_balance(
        df, sowing_date, cycle_days=cycle_days, awc_mm=awc_mm, cfg=cfg, end_date=as_of_date
    )
    yf_cur = yield_factor(wb_cur, cfg=cfg)

    elapsed_days = (as_of_date - sowing_date).days
    min_yr = min(df["date"]).year
    max_yr = max(df["date"]).year
    hist_factors: list[float] = []

    for yr in range(min_yr, max_yr + 1):
        if yr == sowing_date.year:
            continue
        hs = _safe_year_date(yr, sowing_date.month, sowing_date.day)
        he = hs + timedelta(days=elapsed_days)
        if he > as_of_date:
            continue
        sub = df[(df["date"] >= hs) & (df["date"] <= he)]
        if len(sub) != elapsed_days + 1 or sub["rain_mm"].isna().any() or sub["et0_mm"].isna().any():
            continue
        wb_h = run_water_balance(sub, hs, cycle_days=cycle_days, awc_mm=awc_mm, cfg=cfg, end_date=he)
        hist_factors.append(yield_factor(wb_h, cfg=cfg))

    below = sum(1 for f in hist_factors if f <= yf_cur)
    pct = (below / len(hist_factors) * 100.0) if hist_factors else 0.0
    rank = sorted(hist_factors + [yf_cur]).index(yf_cur) + 1
    return yf_cur, pct, rank, len(hist_factors)


def _scale_reproductive_ky(cfg: AgronomyConfig, factor: float) -> AgronomyConfig:
    mod = cfg.model_copy(deep=True)
    for st in mod.phenology.stages:
        if st.id in ("R1-R2", "R3-R4", "R5-R6"):
            st.ky = round(st.ky * factor, 4)
    return mod


def _aggregated_rain_corr(
    df_om: pd.DataFrame,
    df_np: pd.DataFrame,
    start: date,
    end: date,
    freq_days: int,
) -> float:
    a = df_om.copy()
    b = df_np.copy()
    a["date"] = pd.to_datetime(a["date"]).dt.date
    b["date"] = pd.to_datetime(b["date"]).dt.date
    m = pd.merge(
        a[(a["date"] >= start) & (a["date"] <= end)][["date", "rain_mm"]],
        b[(b["date"] >= start) & (b["date"] <= end)][["date", "rain_mm"]],
        on="date",
        suffixes=("_om", "_np"),
    ).sort_values("date")
    m["bucket"] = np.arange(len(m)) // freq_days
    agg = m.groupby("bucket")[["rain_mm_om", "rain_mm_np"]].sum()
    return float(agg["rain_mm_om"].corr(agg["rain_mm_np"]))


async def main() -> None:
    cfg = load_agronomy_params()
    zones = load_zones_config()
    sj = zones["zones"]["san_julian"]
    lat = float(sj["center"]["lat"])
    lon = float(sj["center"]["lon"])

    sowing = date(2023, 11, 15)
    as_of = date(2024, 2, 15)
    cycle = cfg.crop.default_cycle_days

    om_prov = OpenMeteoProvider(offline_mode=True)
    np_prov = NasaPowerProvider(offline_mode=True)

    df_om = await om_prov.get_daily(lat, lon, date(1981, 1, 1), date(2026, 11, 24))
    df_np_raw = await np_prov.get_daily(lat, lon, date(1981, 1, 1), date(2026, 11, 24))
    # NASA POWER no entrega ET0: usar aproximación Hargreaves
    df_np = fill_et0_with_hargreaves(df_np_raw, lat)

    cal = stage_calendar(sowing, cycle, cfg)
    analogs_res = analyze_analogs(df_om, sowing, cycle, as_of, k=5)

    rows: list[dict] = []
    # Base
    yf_base, pct_base, rank_base, n_hist = _historical_rank(
        df_om, sowing, cycle, as_of, cfg.soil.available_water_capacity_mm, cfg
    )
    rows.append(
        {
            "Experimento": "Base (Open-Meteo, AWC=100, Ky=100%)",
            "yield_factor": round(yf_base, 4),
            "Delta_vs_base_%": 0.0,
            "Percentil_hist_%": round(pct_base, 1),
            "Posicion": f"{rank_base}/{n_hist + 1}",
        }
    )

    # Sensibilidad AWC
    for awc in cfg.soil.awc_sensitivity_mm:
        if awc == cfg.soil.available_water_capacity_mm:
            continue
        yf, pct, rk, nh = _historical_rank(df_om, sowing, cycle, as_of, awc, cfg)
        rows.append(
            {
                "Experimento": f"AWC = {awc:.0f} mm",
                "yield_factor": round(yf, 4),
                "Delta_vs_base_%": round((yf - yf_base) / yf_base * 100.0, 2),
                "Percentil_hist_%": round(pct, 1),
                "Posicion": f"{rk}/{nh + 1}",
            }
        )

    # Sensibilidad Ky R1-R6 (±20 %)
    for label, mult in (("Ky R1-R6 (-20%)", 0.8), ("Ky R1-R6 (+20%)", 1.2)):
        cfg_mod = _scale_reproductive_ky(cfg, mult)
        yf, pct, rk, nh = _historical_rank(
            df_om, sowing, cycle, as_of, cfg.soil.available_water_capacity_mm, cfg_mod
        )
        rows.append(
            {
                "Experimento": label,
                "yield_factor": round(yf, 4),
                "Delta_vs_base_%": round((yf - yf_base) / yf_base * 100.0, 2),
                "Percentil_hist_%": round(pct, 1),
                "Posicion": f"{rk}/{nh + 1}",
            }
        )

    # Fuente climática: NASA POWER + Hargreaves ET0
    yf_np, pct_np, rk_np, nh_np = _historical_rank(
        df_np, sowing, cycle, as_of, cfg.soil.available_water_capacity_mm, cfg
    )
    rows.append(
        {
            "Experimento": "Fuente: NASA POWER + ET0 Hargreaves (aprox.)",
            "yield_factor": round(yf_np, 4),
            "Delta_vs_base_%": round((yf_np - yf_base) / yf_base * 100.0, 2),
            "Percentil_hist_%": round(pct_np, 1),
            "Posicion": f"{rk_np}/{nh_np + 1}",
        }
    )

    sens_df = pd.DataFrame(rows)

    # Correlación agregada en 2023-10-01..2024-04-30 y en toda la serie 1981..2024
    c_1d = _aggregated_rain_corr(df_om, df_np_raw, date(2023, 10, 1), date(2024, 4, 30), 1)
    c_7d = _aggregated_rain_corr(df_om, df_np_raw, date(2023, 10, 1), date(2024, 4, 30), 7)
    c_10d = _aggregated_rain_corr(df_om, df_np_raw, date(2023, 10, 1), date(2024, 4, 30), 10)

    # Benchmark con 200 lotes sintéticos en memoria
    rng = np.random.default_rng(42)
    synthetic_lots = [
        LotInput(
            lot_id=i + 1,
            hectares=float(rng.integers(20, 120)),
            sowing_date=date(2023, 11, 1) + timedelta(days=int(rng.integers(0, 40))),
            data_origin="simulated",
        )
        for i in range(200)
    ]
    t0 = time.perf_counter()
    hc_res = build_harvest_curve(synthetic_lots, df_om, as_of_date=as_of, cfg=cfg)
    elapsed_s = time.perf_counter() - t0

    # Formatear tabla Markdown sin dependencias externas (tabulate)
    headers = list(sens_df.columns)
    table_lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for _, r in sens_df.iterrows():
        table_lines.append("| " + " | ".join(str(r[h]) for h in headers) + " |")

    md_lines = [
        "# Análisis de Sensibilidad – AgroClima Decide",
        "",
        f"- **Caso de referencia:** San Julián (`{lat}, {lon}`), siembra `{sowing}`, ciclo `{cycle}` días, corte `as_of_date = {as_of}`.",
        f"- **Clasificación de campaña (`as_of_date`):** `{analogs_res.campaign_class}` (lluvia observada: `{analogs_res.observed_rain_mm:.2f} mm`, Q33=`{analogs_res.tercile_q33_mm:.2f}`, Q67=`{analogs_res.tercile_q67_mm:.2f}`).",
        "- **Años análogos (k=5):** " + ", ".join(f"{a.sowing_year} (RMSE={a.rmse_mm:.1f} mm)" for a in analogs_res.analogs),
        "",
        "## Tabla de sensibilidad (`yield_factor` observado hasta `as_of_date`)",
        "",
        *table_lines,
        "",
        "## Correlación de lluvia Open-Meteo vs. NASA POWER (2023-10-01 a 2024-04-30)",
        "",
        f"- **Diaria (1 día):** `{c_1d:.4f}`",
        f"- **Acumulada 7 días:** `{c_7d:.4f}`",
        f"- **Acumulada 10 días:** `{c_10d:.4f}`",
        "",
        "## Calendario de etapas (caso de referencia)",
        "",
    ]
    for entry in cal:
        md_lines.append(f"- `{entry.stage_id}`: `{entry.start_date}` → `{entry.end_date}` (Kc={entry.kc}, Ky={entry.ky})")

    md_lines.extend(
        [
            "",
            "## Rendimiento computacional (curva de cosecha)",
            "",
            f"- **200 lotes sintéticos (agrupados por fecha de siembra):** `{elapsed_s:.3f} s` (`{len(hc_res.weeks)}` semanas).",
        ]
    )

    out_path = BASE_DIR / "docs" / "sensitivity.md"
    out_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(sens_df.to_string(index=False))
    print(f"\nCORR_1D={c_1d:.4f} CORR_7D={c_7d:.4f} CORR_10D={c_10d:.4f}")
    print(f"CAMPAIGN_CLASS={analogs_res.campaign_class}")
    print(f"ANALOGS={[(a.sowing_year, a.rmse_mm) for a in analogs_res.analogs]}")
    print(f"BENCHMARK_200_LOTS_SEC={elapsed_s:.3f}")
    print("CALENDAR:")
    for entry in cal:
        print(f"  {entry.stage_id}: {entry.start_date} -> {entry.end_date}")


if __name__ == "__main__":
    asyncio.run(main())
